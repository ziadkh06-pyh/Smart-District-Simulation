"""Isolated V5-A full-feature J5/J10 adaptive controller (V5-B1 pilot + conditional bus extension).

Imports immutable V5-B1 specs and helpers read-only; never modifies J3 or J14.
Tracks phase durations, wait bounds, bus extensions, spillback cutoffs,
fallbacks, and transition integrity for full-matrix safety auditing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import sys
from typing import Any

V5_ROOT = Path(__file__).resolve().parent.parent
PILOT_DIR = V5_ROOT / "v5_b1_pilot"
if str(PILOT_DIR) not in sys.path:
    sys.path.insert(0, str(PILOT_DIR))

from j5_j10_adaptive_pilot import (  # noqa: E402
    GAP_OUT_S,
    GREEN_PHASES,
    J10_SPECS,
    J5_SPECS,
    MAX_WAIT_S,
    PHASE_PAD_S,
    SPILLBACK_OCC_PCT,
    PhaseSpec,
    _is_connection_error,
)


BUS_EXT_MAX_S = 10


@dataclass
class V5AJunctionController:
    """V5-A deterministic 1 Hz adaptive controller for J5 or J10 with conditional bus extension."""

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
    prio_used_cycle: dict[int, bool] = field(default_factory=lambda: {g: False for g in GREEN_PHASES})

    # Telemetry & safety-audit counters
    phase_seconds: dict[int, int] = field(default_factory=lambda: {i: 0 for i in range(12)})
    max_wait_observed: dict[int, int] = field(default_factory=lambda: {g: 0 for g in GREEN_PHASES})
    decision_counts: dict[str, int] = field(
        default_factory=lambda: {
            "SPILLBACK": 0,
            "OVERDUE": 0,
            "GAP_OUT": 0,
            "MAX_OUT": 0,
            "BUS_EXT_STEPS": 0,
            "BUS_EXT_GRANTS": 0,
            "FALLBACKS": 0,
        }
    )
    prev_phase: int = -1
    skipped_transitions: int = 0
    events: list[dict[str, Any]] = field(default_factory=list)

    def _log(self, sim_t: float, event_type: str, **kw: Any) -> None:
        self.events.append({"t": sim_t, "junction": self.tls_id, "event": event_type, **kw})

    def _read_phase_metrics(self) -> tuple[dict[int, tuple[int, float]], dict[int, float], dict[int, bool]]:
        la = self.traci_mod.lanearea
        veh = self.traci_mod.vehicle
        app_info: dict[int, tuple[int, float]] = {}
        exit_occ: dict[int, float] = {}
        bus_req: dict[int, bool] = {}

        for g, sp in self.specs.items():
            cnt = 0
            jam = 0.0
            has_bus = False
            for d in sp.app_detectors:
                cnt += int(la.getLastStepVehicleNumber(d))
                jam += float(la.getJamLengthMeters(d))
                if not has_bus:
                    for vid in la.getLastStepVehicleIDs(d):
                        if str(veh.getTypeID(vid)) == "smart_bus":
                            has_bus = True
                            break
            app_info[g] = (cnt, jam)
            bus_req[g] = has_bus
            exit_occ[g] = max((float(la.getLastStepOccupancy(d)) for d in sp.exit_detectors), default=0.0)
        return app_info, exit_occ, bus_req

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
                    if self.wait_timers[g] > self.max_wait_observed[g]:
                        self.max_wait_observed[g] = self.wait_timers[g]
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

    def _audit_transition(self, ph: int) -> None:
        if self.prev_phase != -1 and ph != self.prev_phase:
            prev_owner = (self.prev_phase // 3) * 3
            sp = self.specs[prev_owner]
            # Allowed transitions: green -> yellow, yellow -> allred, allred -> any green
            if self.prev_phase == sp.green_idx and ph != sp.yellow_idx:
                self.skipped_transitions += 1
            elif self.prev_phase == sp.yellow_idx and ph != sp.allred_idx:
                self.skipped_transitions += 1
            elif self.prev_phase == sp.allred_idx and ph not in GREEN_PHASES:
                self.skipped_transitions += 1
        self.prev_phase = ph
        if ph in self.phase_seconds:
            self.phase_seconds[ph] += 1

    def step(self, sim_t: float) -> str:
        if self.fixed_fallback:
            return self.fsm_state

        tl = self.traci_mod.trafficlight
        try:
            ph = int(tl.getPhase(self.tls_id))
            self._audit_transition(ph)
            app_info, exit_occ, bus_req = self._read_phase_metrics()
        except Exception as exc:
            if _is_connection_error(self.traci_mod, exc):
                raise
            self._enter_fixed_fallback(sim_t, "READ_FAULT", exc)
            return self.fsm_state

        owner = (ph // 3) * 3
        spec = self.specs[owner]

        try:
            if ph == spec.green_idx:
                if self.active_green != ph or self.fsm_state in ("YELLOW_CLEARANCE", "ALL_RED_CLEARANCE"):
                    self.active_green = ph
                    self.phase_elapsed = 1
                    self.empty_steps = 0
                    self.prio_used_cycle[ph] = False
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
                bus_active = bus_req[ph]
                gap_out = (self.empty_steps >= GAP_OUT_S) and (not bus_active)

                # Conditional bus extension up to +10s when no spillback & no overdue phase
                can_extend_bus = bus_active and (not overdue_waiting) and (not spillback)
                hard_max = spec.g_max + (BUS_EXT_MAX_S if can_extend_bus else 0)
                max_out = self.phase_elapsed >= hard_max

                if spillback or overdue_waiting or gap_out or max_out:
                    reason = (
                        "SPILLBACK" if spillback
                        else "OVERDUE" if overdue_waiting
                        else "GAP_OUT" if gap_out
                        else "MAX_OUT"
                    )
                    self.decision_counts[reason] += 1
                    tl.setPhase(self.tls_id, spec.yellow_idx)
                    self.fsm_state = "YELLOW_CLEARANCE"
                    self.phase_elapsed = 0
                    self._log(sim_t, "TRIGGER_YELLOW", from_green=ph, reason=reason)
                elif self.phase_elapsed >= spec.g_max and can_extend_bus:
                    if not self.prio_used_cycle[ph]:
                        self.prio_used_cycle[ph] = True
                        self.decision_counts["BUS_EXT_GRANTS"] += 1
                        self._log(sim_t, "BUS_EXT_GRANT", green=ph)
                    self.decision_counts["BUS_EXT_STEPS"] += 1
                    self.fsm_state = "BUS_PRIORITY_EXTEND"
                    tl.setPhaseDuration(self.tls_id, PHASE_PAD_S)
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
        self.decision_counts["FALLBACKS"] += 1
        self._log(sim_t, "FAULT_SAFE_FALLBACK", kind=kind, error=str(exc))
        try:
            self.traci_mod.trafficlight.setProgram(self.tls_id, "0")
        except Exception as inner:
            if _is_connection_error(self.traci_mod, inner):
                raise inner from exc

    def summary(self) -> dict[str, Any]:
        total_s = max(1, sum(self.phase_seconds.values()))
        green_s = sum(self.phase_seconds[g] for g in GREEN_PHASES)
        return {
            "fixed_fallback": self.fixed_fallback,
            "skipped_transitions": self.skipped_transitions,
            "max_wait_s": max(self.max_wait_observed.values(), default=0),
            "max_wait_by_phase": dict(self.max_wait_observed),
            "green_utilization_pct": round(100.0 * green_s / total_s, 2),
            "phase_seconds": dict(self.phase_seconds),
            "decisions": dict(self.decision_counts),
        }


class V5AJ5J10Supervisor:
    """Coordinating wrapper managing J5 and J10 alongside protected J14."""

    def __init__(self, traci_mod: Any) -> None:
        self.j5 = V5AJunctionController(traci_mod, "J5", J5_SPECS)
        self.j10 = V5AJunctionController(traci_mod, "J10", J10_SPECS)

    def step(self, sim_t: float) -> dict[str, str]:
        return {
            "J5": self.j5.step(sim_t),
            "J10": self.j10.step(sim_t),
        }

    def summary(self) -> dict[str, Any]:
        return {"J5": self.j5.summary(), "J10": self.j10.summary()}
