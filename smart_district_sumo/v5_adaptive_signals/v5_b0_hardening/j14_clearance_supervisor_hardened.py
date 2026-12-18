"""Hardened TraCI 1 Hz supervisory clearance controller for J14 (V5-B0).

Isolated hardened successor to v4_3_16_j14_hybrid_e4j/j14_clearance_supervisor.py:
- Guards every TraCI read, command, and post-command verification call.
- Separates connection loss from transient TraCI exceptions (fail-closed, no
  release authorization on stale/missing data, no command claims over dead sockets).
- Logs every distinct B3 bus commitment per cycle exactly once.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


REAR_CLEARANCE_M = 3.00
P1_GREEN_PHASE = 0
P1_YELLOW_PHASE = 1
P1_ALLRED_PHASE = 2
P2_GREEN_PHASE = 3
BASE_P1_ALLRED_S = 3
MAX_EXTRA_HOLD_S = 15
STALL_SPEED_MPS = 0.2
STALL_TRIGGER_STEPS = 8
HOLD_DURATION_PAD_S = 10.0

J14_INTERNAL_LANE = ":J14_3_0"
J14_APPROACH_LANE = "R19_J13_J14_0"
J14_EXIT_LANE = "R12_J14_J10_0"
DET_APPROACH_ID = "det_J14_app_R19"
DET_EXIT_ID = "det_J14_exit_R12"
BUS_VTYPE = "smart_bus"


@dataclass
class FaultInjectionConfig:
    """Optional fault-injection hooks for isolated verification tests only."""

    force_exit_det_stuck_occ: bool = False
    force_exit_det_stuck_clear: bool = False
    inject_traci_fault_on_ar_step: int | None = None
    traci_fault_remaining_steps: int = 0


@dataclass
class SupervisorSnapshot:
    sim_time: float
    tls_phase_before: int
    tls_ryg_before: str
    tls_phase_after: int
    tls_ryg_after: str
    fsm_state: str
    ar_elapsed: int
    t_hold: int
    bus_in_internal: bool
    bus_rear_unverified: bool
    min_rear_r12: float | None
    det_app_occ: int
    det_exit_occ: int
    release_cmd: bool
    fault_flag: str


@dataclass
class J14ClearanceSupervisor:
    """Hardened seven-state J14 clearance supervisor operating at 1 Hz over TraCI."""

    traci_mod: Any
    tls_id: str = "J14"
    fault_cfg: FaultInjectionConfig = field(default_factory=FaultInjectionConfig)
    trace_rows: list[list[Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)

    fsm_state: str = "S0_NORMAL_CYCLE"
    in_p1_allred: bool = False
    ar_elapsed: int = 0
    stall_steps: int = 0
    b3_committed_cycle: bool = False
    sensor_stuck_fault_cycle: bool = False
    connection_lost: bool = False
    cycle_id: int = 0
    prev_phase_seen: int = -1
    last_known_phase: int = -1
    committed_buses_in_cycle: set[str] = field(default_factory=set)

    stats: dict[str, int] = field(
        default_factory=lambda: {
            "p1_cycles": 0,
            "b3_commitments": 0,
            "holds_triggered": 0,
            "max_hold_s": 0,
            "clean_releases": 0,
            "detector_fault_fallbacks": 0,
            "stall_safe_holds": 0,
            "traci_read_faults": 0,
            "traci_command_faults": 0,
            "traci_verify_faults": 0,
            "traci_connection_losses": 0,
            "unsafe_release_attempts_blocked": 0,
        }
    )

    def _is_connection_error(self, exc: Exception) -> bool:
        fatal_cls = getattr(self.traci_mod, "FatalTraCIError", None)
        if isinstance(fatal_cls, type) and isinstance(exc, fatal_cls):
            return True
        if isinstance(exc, (ConnectionError, BrokenPipeError, EOFError, OSError)):
            return True
        return "connection" in type(exc).__name__.lower()

    def _log_event(self, sim_t: float, kind: str, **details: Any) -> None:
        self.events.append({
            "t": sim_t,
            "cycle": self.cycle_id,
            "junction": self.tls_id,
            "event": kind,
            **details,
        })

    def _reset_cycle_flags(self) -> None:
        self.in_p1_allred = False
        self.ar_elapsed = 0
        self.stall_steps = 0
        self.b3_committed_cycle = False
        self.sensor_stuck_fault_cycle = False
        self.committed_buses_in_cycle.clear()

    def _record_fault(
        self,
        sim_t: float,
        fault_type: str,
        call_name: str,
        exc: Exception,
        recovery_state: str,
    ) -> str:
        is_conn = self._is_connection_error(exc)
        if is_conn:
            self.connection_lost = True
            self.stats["traci_connection_losses"] += 1
            actual_type = "TRACI_CONNECTION_LOST"
            actual_recovery = "CLIENT_DISCONNECTED_ABORT_REQUIRED"
        else:
            actual_type = fault_type
            actual_recovery = recovery_state
            if fault_type == "TRACI_READ_FAULT":
                self.stats["traci_read_faults"] += 1
            elif fault_type == "TRACI_COMMAND_FAULT":
                self.stats["traci_command_faults"] += 1
            elif fault_type == "TRACI_VERIFY_FAULT":
                self.stats["traci_verify_faults"] += 1

        self._log_event(
            sim_t,
            actual_type,
            fault_type=actual_type,
            call=call_name,
            error=str(exc),
            error_class=type(exc).__name__,
            recovery_state=actual_recovery,
        )
        return f"{actual_type}:{type(exc).__name__}"

    def _read_sensors(self, ar_step_probe: int) -> tuple[bool, bool, float | None, list[str], float | None, int, int]:
        """Read direct TraCI lane occupancy, vehicle rear positions, and E2 detectors."""
        if self.fault_cfg.inject_traci_fault_on_ar_step is not None:
            if ar_step_probe == self.fault_cfg.inject_traci_fault_on_ar_step:
                self.fault_cfg.traci_fault_remaining_steps = max(
                    self.fault_cfg.traci_fault_remaining_steps, 1
                )
        if self.fault_cfg.traci_fault_remaining_steps > 0:
            self.fault_cfg.traci_fault_remaining_steps -= 1
            raise self.traci_mod.TraCIException("Injected TraCI read fault")

        ln = self.traci_mod.lane
        veh = self.traci_mod.vehicle
        la = self.traci_mod.lanearea

        int_buses: list[str] = []
        speeds: list[float] = []
        for vid in ln.getLastStepVehicleIDs(J14_INTERNAL_LANE):
            if veh.getTypeID(vid) == BUS_VTYPE:
                int_buses.append(vid)
                speeds.append(veh.getSpeed(vid))

        min_rear: float | None = None
        exit_unverified = False
        for vid in ln.getLastStepVehicleIDs(J14_EXIT_LANE):
            if veh.getTypeID(vid) == BUS_VTYPE:
                rear_pos = veh.getLanePosition(vid) - veh.getLength(vid)
                if min_rear is None or rear_pos < min_rear:
                    min_rear = rear_pos
                if rear_pos < REAR_CLEARANCE_M:
                    exit_unverified = True
                    speeds.append(veh.getSpeed(vid))

        det_app_occ = int(la.getLastStepVehicleNumber(DET_APPROACH_ID))
        det_exit_occ = int(la.getLastStepVehicleNumber(DET_EXIT_ID))
        if self.fault_cfg.force_exit_det_stuck_occ:
            det_exit_occ = 1
        elif self.fault_cfg.force_exit_det_stuck_clear:
            det_exit_occ = 0

        bus_in_int = len(int_buses) > 0
        min_spd = min(speeds) if speeds else None
        return bus_in_int, exit_unverified, min_rear, int_buses, min_spd, det_app_occ, det_exit_occ

    def _safe_verify_tls_state(self, sim_t: float, context: str) -> tuple[int, str, str]:
        """Guarded post-command/post-hold TLS state readback."""
        tl = self.traci_mod.trafficlight
        try:
            ph = int(tl.getPhase(self.tls_id))
            ryg = str(tl.getRedYellowGreenState(self.tls_id))
            return ph, ryg, ""
        except Exception as exc:
            if self._is_connection_error(exc):
                raise
            flag = self._record_fault(sim_t, "TRACI_VERIFY_FAULT", f"verify_{context}", exc, "S6_STALL_SAFE_HOLD")
            return -1, "UNKNOWN", flag

    def _safe_hold_allred(self, sim_t: float, force_set_phase: bool = False) -> tuple[int, str, str]:
        """Attempt fail-closed all-red hold when connection is alive; propagate connection loss."""
        if self.connection_lost:
            raise ConnectionError("TraCI connection already lost")
        tl = self.traci_mod.trafficlight
        try:
            if force_set_phase:
                tl.setPhase(self.tls_id, P1_ALLRED_PHASE)
            tl.setPhaseDuration(self.tls_id, HOLD_DURATION_PAD_S)
        except Exception as exc:
            if self._is_connection_error(exc):
                raise
            flag = self._record_fault(sim_t, "TRACI_COMMAND_FAULT", "hold_p1_allred", exc, "S6_STALL_SAFE_HOLD")
            return -1, "UNKNOWN", flag
        return self._safe_verify_tls_state(sim_t, "hold_p1_allred")

    def _try_release_p2(self, sim_t: float) -> tuple[bool, int, str, str]:
        """Execute guarded setPhase(P2) + post-command verification; propagate connection loss."""
        if self.connection_lost:
            raise ConnectionError("TraCI connection already lost")
        tl = self.traci_mod.trafficlight
        try:
            tl.setPhase(self.tls_id, P2_GREEN_PHASE)
        except Exception as exc:
            if self._is_connection_error(exc):
                raise
            self.fsm_state = "S6_STALL_SAFE_HOLD"
            flag = self._record_fault(sim_t, "TRACI_COMMAND_FAULT", "setPhase_P2", exc, "S6_STALL_SAFE_HOLD")
            _ph, _ryg, _ = self._safe_hold_allred(sim_t, force_set_phase=False)
            return False, _ph, _ryg, flag

        ph_after, ryg_after, vflag = self._safe_verify_tls_state(sim_t, "after_setPhase_P2")
        if vflag:
            self.fsm_state = "S6_STALL_SAFE_HOLD"
            return False, ph_after, ryg_after, vflag
        if ph_after != P2_GREEN_PHASE:
            self.fsm_state = "S6_STALL_SAFE_HOLD"
            err = RuntimeError(f"Expected phase {P2_GREEN_PHASE}, observed {ph_after}")
            flag = self._record_fault(sim_t, "TRACI_VERIFY_FAULT", "phase_mismatch_after_setPhase", err, "S6_STALL_SAFE_HOLD")
            return False, ph_after, ryg_after, flag
        return True, ph_after, ryg_after, ""

    def _append_trace_and_snapshot(
        self,
        sim_t: float,
        phase_before: int,
        ryg_before: str,
        phase_after: int,
        ryg_after: str,
        t_hold: int,
        bus_in_int: bool,
        exit_unverified: bool,
        min_rear: float | None,
        det_app_occ: int,
        det_exit_occ: int,
        release_cmd: bool,
        fault_flag: str,
    ) -> SupervisorSnapshot:
        self.prev_phase_seen = phase_after
        if phase_after >= 0:
            self.last_known_phase = phase_after
        elif phase_before >= 0:
            self.last_known_phase = phase_before
        self.trace_rows.append([
            int(sim_t),
            phase_before,
            ryg_before,
            phase_after,
            ryg_after,
            self.fsm_state,
            self.ar_elapsed,
            t_hold,
            int(bus_in_int) if phase_before >= 0 and not fault_flag.startswith("TRACI_") else -1,
            int(exit_unverified) if phase_before >= 0 and not fault_flag.startswith("TRACI_") else -1,
            "" if min_rear is None else f"{min_rear:.3f}",
            det_app_occ,
            det_exit_occ,
            int(release_cmd),
            fault_flag,
        ])
        return SupervisorSnapshot(
            sim_t,
            phase_before,
            ryg_before,
            phase_after,
            ryg_after,
            self.fsm_state,
            self.ar_elapsed,
            t_hold,
            bus_in_int,
            exit_unverified,
            min_rear,
            det_app_occ,
            det_exit_occ,
            release_cmd,
            fault_flag,
        )

    def _handle_connection_loss(
        self,
        sim_t: float,
        call_name: str,
        exc: Exception,
        phase_before: int,
        ryg_before: str,
        t_hold: int,
    ) -> None:
        self.fsm_state = "S6_STALL_SAFE_HOLD"
        flag = self._record_fault(sim_t, "TRACI_CONNECTION_LOST", call_name, exc, "CLIENT_DISCONNECTED_ABORT_REQUIRED")
        self._append_trace_and_snapshot(
            sim_t, phase_before, ryg_before, -1, "UNKNOWN",
            t_hold, True, True, None, -1, -1, False, flag,
        )
        raise exc

    def step(self, sim_t: float) -> SupervisorSnapshot:
        """Evaluate post-step J14 state and enforce clearance hold or safe release."""
        if self.connection_lost:
            raise ConnectionError("TraCI connection already marked lost; runner must abort.")
        tl = self.traci_mod.trafficlight
        phase_before = -1
        ryg_before = "UNKNOWN"

        try:
            phase_before = int(tl.getPhase(self.tls_id))
            ryg_before = str(tl.getRedYellowGreenState(self.tls_id))
        except Exception as exc:
            in_ar = self.in_p1_allred
            if in_ar:
                self.ar_elapsed += 1
            t_hold = max(0, self.ar_elapsed - BASE_P1_ALLRED_S) if in_ar else 0
            if self._is_connection_error(exc):
                self._handle_connection_loss(sim_t, "getPhase_or_getRYG", exc, phase_before, ryg_before, t_hold)
            self.fsm_state = "S6_STALL_SAFE_HOLD"
            flag = self._record_fault(sim_t, "TRACI_READ_FAULT", "getPhase_or_getRYG", exc, "S6_STALL_SAFE_HOLD")
            ph_after, ryg_after = (-1, "UNKNOWN")
            if in_ar:
                try:
                    ph_after, ryg_after, _ = self._safe_hold_allred(sim_t, force_set_phase=True)
                except Exception as inner_exc:
                    if self._is_connection_error(inner_exc):
                        self._handle_connection_loss(sim_t, "hold_p1_allred", inner_exc, phase_before, ryg_before, t_hold)
                    raise
            return self._append_trace_and_snapshot(
                sim_t, phase_before, ryg_before, ph_after, ryg_after,
                t_hold, True, True, None, -1, -1, False, flag,
            )

        if phase_before == P1_GREEN_PHASE and self.last_known_phase != P1_GREEN_PHASE:
            self.cycle_id += 1
            self.stats["p1_cycles"] += 1
            self._reset_cycle_flags()
            self.fsm_state = "S0_NORMAL_CYCLE"

        ar_probe = (self.ar_elapsed + 1) if (self.in_p1_allred or phase_before == P1_ALLRED_PHASE) else 0
        fault_flag = ""
        release_cmd = False

        try:
            (
                bus_in_int,
                exit_unverified,
                min_rear,
                int_buses,
                min_spd,
                det_app_occ,
                det_exit_occ,
            ) = self._read_sensors(ar_probe)
        except Exception as exc:
            in_ar = phase_before == P1_ALLRED_PHASE or self.in_p1_allred
            if in_ar:
                self.in_p1_allred = True
                self.ar_elapsed += 1
                t_hold = max(0, self.ar_elapsed - BASE_P1_ALLRED_S)
            else:
                t_hold = 0
            if self._is_connection_error(exc):
                self._handle_connection_loss(sim_t, "read_sensors", exc, phase_before, ryg_before, t_hold)
            self.fsm_state = "S6_STALL_SAFE_HOLD"
            flag = self._record_fault(sim_t, "TRACI_READ_FAULT", "read_sensors", exc, "S6_STALL_SAFE_HOLD")
            if in_ar:
                try:
                    ph_after, ryg_after, _ = self._safe_hold_allred(sim_t, force_set_phase=True)
                except Exception as inner_exc:
                    if self._is_connection_error(inner_exc):
                        self._handle_connection_loss(sim_t, "hold_p1_allred", inner_exc, phase_before, ryg_before, t_hold)
                    raise
            else:
                ph_after, ryg_after = phase_before, ryg_before
            return self._append_trace_and_snapshot(
                sim_t, phase_before, ryg_before, ph_after, ryg_after,
                t_hold, True, True, None, -1, -1, False, flag,
            )

        # Log every distinct B3 bus committing during this P1 cycle exactly once
        for bid in int_buses:
            self.b3_committed_cycle = True
            if bid not in self.committed_buses_in_cycle:
                self.committed_buses_in_cycle.add(bid)
                self.stats["b3_commitments"] += 1
                self._log_event(
                    sim_t,
                    "B3_COMMITTED",
                    bus_id=bid,
                    tls_phase=phase_before,
                    ryg=ryg_before,
                )

        physical_occ = bus_in_int or exit_unverified

        if phase_before in (P1_GREEN_PHASE, P1_YELLOW_PHASE):
            self.in_p1_allred = False
            self.ar_elapsed = 0
            if physical_occ or self.b3_committed_cycle:
                self.fsm_state = "S2_B3_COMMITTED"
            elif det_app_occ > 0:
                self.fsm_state = "S1_B3_APPROACHING"
            else:
                self.fsm_state = "S0_NORMAL_CYCLE"
            t_hold = 0
            phase_after, ryg_after = phase_before, ryg_before

        elif phase_before == P1_ALLRED_PHASE:
            try:
                if not self.in_p1_allred:
                    self.in_p1_allred = True
                    self.ar_elapsed = 1
                    self.stall_steps = 0
                    if physical_occ:
                        self.fsm_state = "S2_B3_COMMITTED"
                    elif det_app_occ > 0 or det_exit_occ > 0:
                        self.fsm_state = "S3_CLEARANCE_HOLD"
                    t_hold = 0
                    phase_after, ryg_after, hold_flag = self._safe_hold_allred(sim_t, force_set_phase=False)
                    if hold_flag:
                        fault_flag = hold_flag
                else:
                    self.ar_elapsed += 1
                    t_hold = max(0, self.ar_elapsed - BASE_P1_ALLRED_S)

                    if physical_occ and min_spd is not None and min_spd < STALL_SPEED_MPS:
                        self.stall_steps += 1
                    else:
                        self.stall_steps = 0

                    if self.ar_elapsed < BASE_P1_ALLRED_S:
                        if physical_occ or det_exit_occ > 0:
                            self.fsm_state = "S3_CLEARANCE_HOLD"
                        phase_after, ryg_after, hold_flag = self._safe_hold_allred(sim_t, force_set_phase=False)
                        if hold_flag:
                            fault_flag = hold_flag
                    else:
                        zone_phys_clear = (not bus_in_int) and (not exit_unverified)
                        exit_det_clear = det_exit_occ == 0

                        if zone_phys_clear and (exit_det_clear or self.sensor_stuck_fault_cycle):
                            ok, phase_after, ryg_after, cmd_flag = self._try_release_p2(sim_t)
                            if ok:
                                self.fsm_state = "S4_REAR_CLEAR_RELEASE"
                                release_cmd = True
                                self.in_p1_allred = False
                                self.stats["clean_releases"] += 1
                                self._log_event(
                                    sim_t,
                                    "P2_RELEASED",
                                    ar_elapsed=self.ar_elapsed,
                                    t_hold=t_hold,
                                    min_rear_r12=min_rear,
                                    det_exit_occ=det_exit_occ,
                                    fault_fallback=self.sensor_stuck_fault_cycle,
                                )
                            else:
                                fault_flag = cmd_flag
                        elif t_hold >= MAX_EXTRA_HOLD_S and zone_phys_clear and not exit_det_clear:
                            ok, phase_after, ryg_after, cmd_flag = self._try_release_p2(sim_t)
                            if ok:
                                self.sensor_stuck_fault_cycle = True
                                self.fsm_state = "S5_DETECTOR_FAULT_FALLBACK"
                                self.stats["detector_fault_fallbacks"] += 1
                                fault_flag = "E2_EXIT_STUCK_OCCUPIED_FALLBACK"
                                release_cmd = True
                                self.in_p1_allred = False
                                self._log_event(
                                    sim_t,
                                    "DETECTOR_FAULT_FALLBACK_RELEASE",
                                    ar_elapsed=self.ar_elapsed,
                                    t_hold=t_hold,
                                    min_rear_r12=min_rear,
                                    det_exit_occ=det_exit_occ,
                                )
                            else:
                                fault_flag = cmd_flag
                        else:
                            if self.ar_elapsed == BASE_P1_ALLRED_S:
                                self.stats["holds_triggered"] += 1
                                if physical_occ or (not exit_det_clear):
                                    self.stats["unsafe_release_attempts_blocked"] += 1
                                self._log_event(
                                    sim_t,
                                    "CLEARANCE_HOLD_EXTENDED",
                                    bus_in_int=bus_in_int,
                                    exit_unverified=exit_unverified,
                                    min_rear_r12=min_rear,
                                    det_exit_occ=det_exit_occ,
                                )
                            next_hold = t_hold + 1
                            if next_hold > self.stats["max_hold_s"]:
                                self.stats["max_hold_s"] = next_hold

                            if physical_occ and (t_hold >= MAX_EXTRA_HOLD_S or self.stall_steps >= STALL_TRIGGER_STEPS):
                                if self.fsm_state != "S6_STALL_SAFE_HOLD":
                                    self.stats["stall_safe_holds"] += 1
                                    self._log_event(
                                        sim_t,
                                        "CRITICAL_STALL_SAFE_HOLD",
                                        ar_elapsed=self.ar_elapsed,
                                        t_hold=t_hold,
                                        stall_steps=self.stall_steps,
                                        min_rear_r12=min_rear,
                                    )
                                self.fsm_state = "S6_STALL_SAFE_HOLD"
                                fault_flag = "PHYSICAL_STALL_SAFE_HOLD"
                            else:
                                self.fsm_state = "S3_CLEARANCE_HOLD"

                            phase_after, ryg_after, hold_flag = self._safe_hold_allred(sim_t, force_set_phase=False)
                            if hold_flag:
                                fault_flag = hold_flag
            except Exception as exc:
                if self._is_connection_error(exc):
                    self._handle_connection_loss(
                        sim_t, "p1_allred_command_or_verify", exc, phase_before, ryg_before,
                        max(0, self.ar_elapsed - BASE_P1_ALLRED_S),
                    )
                raise
        else:
            self.fsm_state = "S0_NORMAL_CYCLE"
            self.in_p1_allred = False
            self.ar_elapsed = 0
            t_hold = 0
            phase_after, ryg_after = phase_before, ryg_before

        return self._append_trace_and_snapshot(
            sim_t,
            phase_before,
            ryg_before,
            phase_after,
            ryg_after,
            t_hold,
            bus_in_int,
            exit_unverified,
            min_rear,
            det_app_occ,
            det_exit_occ,
            release_cmd,
            fault_flag,
        )

    def write_artifacts(self, out_dir: Path) -> None:
        trace_path = out_dir / "j14_fsm_trace.csv"
        with trace_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow([
                "t",
                "phase_before",
                "ryg_before",
                "phase_after",
                "ryg_after",
                "fsm_state",
                "ar_elapsed",
                "t_hold",
                "bus_in_int",
                "bus_rear_lt_3m",
                "min_rear_r12_m",
                "det_app_occ",
                "det_exit_occ",
                "release_cmd",
                "fault_flag",
            ])
            w.writerows(self.trace_rows)

        events_path = out_dir / "j14_events.json"
        events_path.write_text(
            json.dumps({"stats": self.stats, "events": self.events}, indent=2),
            encoding="utf-8",
        )
