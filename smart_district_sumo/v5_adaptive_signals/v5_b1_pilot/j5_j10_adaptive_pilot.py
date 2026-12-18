"""Minimal deterministic J5/J10 adaptive pilot controller (V5-B1.0).

Governs J5 and J10 only; leaves J3 (95s, offset=50) and J14 (E4-J supervisor)
completely untouched. Preserves immutable yellow and all-red transitions, enforces
G_min/G_max, 3.0 s gap-out, MaxWait=75 s anti-starvation FIFO, and >80% exit
spillback cutoff. Does NOT implement conditional bus priority.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


GREEN_PHASES = (0, 3, 6, 9)
GAP_OUT_S = 3
MAX_WAIT_S = 75
SPILLBACK_OCC_PCT = 80.0
PHASE_PAD_S = 10.0


@dataclass(frozen=True)
class PhaseSpec:
    green_idx: int
    yellow_idx: int
    allred_idx: int
    g_min: int
    g_max: int
    yellow_dur: int
    allred_dur: int
    app_detectors: tuple[str, ...]
    exit_detectors: tuple[str, ...]


J5_SPECS: dict[int, PhaseSpec] = {
    0: PhaseSpec(0, 1, 2, 10, 40, 4, 2, ("det_J5_app_R01_0", "det_J5_app_R01_1"), ("det_J5_exit_R03_0", "det_J5_exit_R03_1", "det_J5_exit_R05_0", "det_J5_exit_R07_0")),
    3: PhaseSpec(3, 4, 5, 8, 28, 3, 2, ("det_J5_app_R07_0",), ("det_J5_exit_R01_0", "det_J5_exit_R01_1", "det_J5_exit_R03_0", "det_J5_exit_R03_1", "det_J5_exit_R05_0")),
    6: PhaseSpec(6, 7, 8, 10, 40, 4, 2, ("det_J5_app_R03_0", "det_J5_app_R03_1"), ("det_J5_exit_R01_0", "det_J5_exit_R01_1", "det_J5_exit_R05_0", "det_J5_exit_R07_0")),
    9: PhaseSpec(9, 10, 11, 8, 28, 3, 2, ("det_J5_app_R05_0",), ("det_J5_exit_R01_0", "det_J5_exit_R01_1", "det_J5_exit_R03_0", "det_J5_exit_R03_1", "det_J5_exit_R07_0")),
}

J10_SPECS: dict[int, PhaseSpec] = {
    0: PhaseSpec(0, 1, 2, 10, 40, 4, 2, ("det_J10_app_R02_0", "det_J10_app_R02_1"), ("det_J10_exit_R04_0", "det_J10_exit_R04_1", "det_J10_exit_R10_0", "det_J10_exit_R12_0")),
    3: PhaseSpec(3, 4, 5, 8, 28, 3, 2, ("det_J10_app_R10_0",), ("det_J10_exit_R02_0", "det_J10_exit_R02_1", "det_J10_exit_R04_0", "det_J10_exit_R04_1", "det_J10_exit_R12_0")),
    6: PhaseSpec(6, 7, 8, 10, 40, 4, 2, ("det_J10_app_R04_0", "det_J10_app_R04_1"), ("det_J10_exit_R02_0", "det_J10_exit_R02_1", "det_J10_exit_R10_0", "det_J10_exit_R12_0")),
    9: PhaseSpec(9, 10, 11, 8, 28, 3, 2, ("det_J10_app_R12_0",), ("det_J10_exit_R02_0", "det_J10_exit_R02_1", "det_J10_exit_R04_0", "det_J10_exit_R04_1", "det_J10_exit_R10_0")),
}


def _is_connection_error(traci_mod: Any, exc: Exception) -> bool:
    fatal_cls = getattr(traci_mod, "FatalTraCIError", None)
    if isinstance(fatal_cls, type) and isinstance(exc, fatal_cls):
        return True
    if isinstance(exc, (ConnectionError, BrokenPipeError, EOFError, OSError)):
        return True
    return "connection" in type(exc).__name__.lower()


@dataclass
class JunctionAdaptiveController:
    """Single-junction deterministic adaptive controller for 4-phase J5 or J10."""

    traci_mod: Any
    tls_id: str
    specs: dict[int, PhaseSpec]

    fsm_state: str = "MIN_GREEN"
    fixed_fallback: bool = False
    active_green: int = 0
    phase_elapsed: int = 0
    empty_steps: int = 0
    wait_timers: dict[int, int] = field(default_factory=lambda: {g: 0 for g in GREEN_PHASES})
    q_overdue: list[int] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)

    def _log(self, sim_t: float, event_type: str, **kw: Any) -> None:
        self.events.append({"t": sim_t, "junction": self.tls_id, "event": event_type, **kw})

    def _read_phase_metrics(self) -> tuple[dict[int, tuple[int, float]], dict[int, float]]:
        la = self.traci_mod.lanearea
        app_info: dict[int, tuple[int, float]] = {}
        exit_occ: dict[int, float] = {}
        for g, sp in self.specs.items():
            cnt = sum(int(la.getLastStepVehicleNumber(d)) for d in sp.app_detectors)
            jam = sum(float(la.getJamLengthMeters(d)) for d in sp.app_detectors)
            app_info[g] = (cnt, jam)
            exit_occ[g] = max((float(la.getLastStepOccupancy(d)) for d in sp.exit_detectors), default=0.0)
        return app_info, exit_occ

    def _update_waits(self, current_green: int, app_info: dict[int, tuple[int, float]]) -> None:
        for g in GREEN_PHASES:
            if g == current_green:
                self.wait_timers[g] = 0
                if g in self.q_overdue:
                    self.q_overdue.remove(g)
            else:
                cnt, _ = app_info[g]
                if cnt > 0:
                    self.wait_timers[g] += 1
                    if self.wait_timers[g] >= MAX_WAIT_S and g not in self.q_overdue:
                        self.q_overdue.append(g)
                else:
                    self.wait_timers[g] = 0
                    if g in self.q_overdue:
                        self.q_overdue.remove(g)

    def _select_next_green(self, current_green: int, app_info: dict[int, tuple[int, float]]) -> int:
        if self.q_overdue:
            for g in self.q_overdue:
                if g != current_green and app_info[g][0] > 0:
                    return g
        best_g = None
        best_score = -1.0
        for g in GREEN_PHASES:
            if g == current_green:
                continue
            cnt, jam = app_info[g]
            if cnt > 0:
                score = jam + 0.5 * self.wait_timers[g]
                if score > best_score:
                    best_score = score
                    best_g = g
        if best_g is not None:
            return best_g
        return (current_green + 3) % 12

    def step(self, sim_t: float) -> str:
        """Advance adaptive state by 1 s; revert to static programID='0' on recoverable faults."""
        if self.fixed_fallback:
            return self.fsm_state

        tl = self.traci_mod.trafficlight
        try:
            ph = int(tl.getPhase(self.tls_id))
            app_info, exit_occ = self._read_phase_metrics()
        except Exception as exc:
            if _is_connection_error(self.traci_mod, exc):
                raise
            self._enter_fixed_fallback(sim_t, "READ_FAULT", exc)
            return self.fsm_state

        # Map phase -> owning green index
        owner = (ph // 3) * 3
        spec = self.specs[owner]

        try:
            if ph == spec.green_idx:
                if self.active_green != ph or self.fsm_state in ("YELLOW_CLEARANCE", "ALL_RED_CLEARANCE"):
                    self.active_green = ph
                    self.phase_elapsed = 1
                    self.empty_steps = 0
                else:
                    self.phase_elapsed += 1

                self._update_waits(ph, app_info)
                cnt, _ = app_info[ph]
                self.empty_steps = (self.empty_steps + 1) if cnt == 0 else 0

                if self.phase_elapsed < spec.g_min:
                    self.fsm_state = "MIN_GREEN"
                    tl.setPhaseDuration(self.tls_id, PHASE_PAD_S)
                    return self.fsm_state

                spillback = exit_occ[ph] > SPILLBACK_OCC_PCT
                overdue_waiting = any(g != ph and app_info[g][0] > 0 for g in self.q_overdue)
                gap_out = self.empty_steps >= GAP_OUT_S
                max_out = self.phase_elapsed >= spec.g_max

                if spillback or overdue_waiting or gap_out or max_out:
                    if spillback:
                        self.fsm_state = "SPILLBACK_CUTOFF"
                    elif overdue_waiting:
                        self.fsm_state = "STARVATION_SERVICE"
                    else:
                        self.fsm_state = "GAP_OUT_OR_MAX_OUT"
                    tl.setPhase(self.tls_id, spec.yellow_idx)
                    self.fsm_state = "YELLOW_CLEARANCE"
                    self.phase_elapsed = 0
                    self._log(
                        sim_t,
                        "TRIGGER_YELLOW",
                        from_green=ph,
                        yellow_idx=spec.yellow_idx,
                        reason=("SPILLBACK" if spillback else "OVERDUE" if overdue_waiting else "GAP_OUT" if gap_out else "MAX_OUT"),
                    )
                else:
                    self.fsm_state = "EXTEND_GREEN"
                    tl.setPhaseDuration(self.tls_id, PHASE_PAD_S)
                return self.fsm_state

            elif ph == spec.yellow_idx:
                self._update_waits(owner, app_info)
                if self.fsm_state != "YELLOW_CLEARANCE":
                    self.fsm_state = "YELLOW_CLEARANCE"
                    self.phase_elapsed = 1
                else:
                    self.phase_elapsed += 1
                # Let SUMO complete immutable yellow duration automatically
                return self.fsm_state

            elif ph == spec.allred_idx:
                self._update_waits(owner, app_info)
                if self.fsm_state != "ALL_RED_CLEARANCE":
                    self.fsm_state = "ALL_RED_CLEARANCE"
                    self.phase_elapsed = 1
                else:
                    self.phase_elapsed += 1
                if self.phase_elapsed < spec.allred_dur:
                    tl.setPhaseDuration(self.tls_id, PHASE_PAD_S)
                else:
                    nxt = self._select_next_green(owner, app_info)
                    tl.setPhase(self.tls_id, nxt)
                    self.active_green = nxt
                    self.phase_elapsed = 0
                    self.empty_steps = 0
                    self.fsm_state = "MIN_GREEN"
                    self._log(sim_t, "NEXT_GREEN", prev_green=owner, next_green=nxt)
                return self.fsm_state

        except Exception as exc:
            if _is_connection_error(self.traci_mod, exc):
                raise
            self._enter_fixed_fallback(sim_t, "COMMAND_FAULT", exc)
            return self.fsm_state

        return self.fsm_state

    def _enter_fixed_fallback(self, sim_t: float, kind: str, exc: Exception) -> None:
        self.fixed_fallback = True
        self.fsm_state = "FIXED_FALLBACK"
        self._log(sim_t, "FAULT_SAFE_FALLBACK", kind=kind, error=str(exc))
        try:
            self.traci_mod.trafficlight.setProgram(self.tls_id, "0")
        except Exception as inner:
            if _is_connection_error(self.traci_mod, inner):
                raise inner from exc


class J5J10AdaptivePilot:
    """Coordinating wrapper managing J5 and J10 alongside protected J14."""

    def __init__(self, traci_mod: Any):
        self.j5 = JunctionAdaptiveController(traci_mod, "J5", J5_SPECS)
        self.j10 = JunctionAdaptiveController(traci_mod, "J10", J10_SPECS)

    def step(self, sim_t: float) -> dict[str, str]:
        return {
            "J5": self.j5.step(sim_t),
            "J10": self.j10.step(sim_t),
        }
