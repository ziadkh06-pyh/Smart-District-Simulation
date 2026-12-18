"""Hardened 7-state J2 rear-clearance supervisor (V5-B1.4, V5-B0 parity).

Monitors both:
- P1 (R14_J3_J2 -> R05_J2_J5 / R13_J2_J1, B3 left turn) during phase 2 all-red
- P3 (R13_J1_J2 -> R05_J2_J5 / R14_J2_J3, B2 right turn) during phase 8 all-red

Guarantees:
- Guarded TraCI reads/writes with recoverable all-red fallback vs immediate
  connection-loss logging & re-raise (never commands a dead socket).
- Preserves last_known_phase across transient read failures.
- Post-write phase readback verification after every setPhase/setPhaseDuration.
- Positive bus commitment tracking (det_J2_app_R14 + lane checks) for multiple buses.
- Explicit S6_STALL_SAFE_HOLD with bus_id, location, duration, reason (no auto-release).
- Actual TraCI vehicle length with conservative 18.0 m fallback on unavailable length.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any


SAFE_REAR_CLEARANCE_M = 3.0
CONSERVATIVE_BUS_LENGTH_M = 18.0
DEFAULT_STALL_THRESHOLD_S = 15

# Phase indices in J2's 9-phase (53 s) protected 3-phase program
J2_P1_GREEN_IDX = 0
J2_P1_YELLOW_IDX = 1
J2_P1_ALLRED_IDX = 2
J2_P2_GREEN_IDX = 3
J2_P3_GREEN_IDX = 6
J2_P3_YELLOW_IDX = 7
J2_P3_ALLRED_IDX = 8

J2_P1_NOMINAL_AR_S = 3
J2_P3_NOMINAL_AR_S = 2

P1_APPROACH_LANE = "R14_J3_J2_0"
P1_INTERNAL_LANES = (":J2_0_0", ":J2_1_0")
P1_EXIT_LANES = ("R05_J2_J5_0", "R13_J2_J1_0")

P3_APPROACH_LANE = "R13_J1_J2_0"
P3_INTERNAL_LANES = (":J2_4_0", ":J2_5_0")
P3_EXIT_LANES = ("R05_J2_J5_0", "R14_J2_J3_0")
P3_APPROACH_ZONE_M = 45.0


def _is_connection_loss(traci_mod: Any, exc: BaseException) -> bool:
    fatal_cls = getattr(traci_mod, "FatalTraCIError", None)
    if isinstance(fatal_cls, type) and isinstance(exc, fatal_cls):
        return True
    if isinstance(exc, (ConnectionError, BrokenPipeError, EOFError, OSError)):
        return True
    return "fataltraci" in type(exc).__name__.lower()


@dataclass
class J2ClearanceSupervisor:
    traci_mod: Any
    tls_id: str = "J2"
    det_app_id: str = "det_J2_app_R14"
    det_exit_id: str = "det_J2_exit_R05"
    stall_threshold_s: int = DEFAULT_STALL_THRESHOLD_S

    fsm_state: str = "S0_NORMAL_CYCLE"
    last_known_phase: int = -1
    ar_elapsed: int = 0
    t_hold: int = 0
    connection_lost: bool = False

    committed_p1: set[str] = field(default_factory=set)
    committed_p3: set[str] = field(default_factory=set)
    stall_logged_cycles: set[tuple[int, str]] = field(default_factory=set)
    cycle_id: int = 0

    skipped_transitions: int = 0
    unsafe_releases: int = 0
    holds_triggered: int = 0
    max_hold_s: int = 0
    clean_releases: int = 0
    p1_releases: int = 0
    p3_releases: int = 0
    stall_safe_holds: int = 0
    sensor_fault_holds: int = 0
    traci_read_faults: int = 0
    traci_command_faults: int = 0
    traci_verify_faults: int = 0
    traci_connection_losses: int = 0
    min_rear_at_release_m: float | None = None
    events: list[dict[str, Any]] = field(default_factory=list)

    def _log(self, sim_t: float, event: str, **kw: Any) -> None:
        self.events.append({"t": sim_t, "junction": self.tls_id, "event": event, **kw})

    def _handle_conn_loss(self, sim_t: float, where: str, exc: BaseException) -> None:
        self.connection_lost = True
        self.traci_connection_losses += 1
        self.fsm_state = "S5_TRACI_FAULT_HOLD"
        self._log(sim_t, "TRACI_CONNECTION_LOSS", where=where, error=f"{type(exc).__name__}: {exc}")

    def _safe_hold_allred(self, sim_t: float, ar_phase_idx: int, reason: str) -> str:
        """Attempt bounded hold in all-red with readback verification."""
        tl = self.traci_mod.trafficlight
        try:
            tl.setPhase(self.tls_id, ar_phase_idx)
            tl.setPhaseDuration(self.tls_id, 5.0)
            readback = int(tl.getPhase(self.tls_id))
            ryg = str(tl.getRedYellowGreenState(self.tls_id))
        except Exception as exc:
            if _is_connection_loss(self.traci_mod, exc):
                self._handle_conn_loss(sim_t, "hold_allred", exc)
                raise
            self.traci_command_faults += 1
            self.fsm_state = "S5_TRACI_FAULT_HOLD"
            self._log(sim_t, "TRACI_COMMAND_FAULT", reason=reason, error=str(exc))
            return self.fsm_state

        if readback != ar_phase_idx or any(c in ("G", "g", "y", "Y") for c in ryg):
            self.traci_verify_faults += 1
            self.fsm_state = "S5_TRACI_FAULT_HOLD"
            self._log(sim_t, "TRACI_VERIFY_FAULT", expected=ar_phase_idx, actual=readback, ryg=ryg, reason=reason)
            return self.fsm_state

        self.last_known_phase = readback
        return self.fsm_state

    def _get_bus_length_safe(self, sim_t: float, vid: str) -> float:
        veh_api = self.traci_mod.vehicle
        try:
            length = float(veh_api.getLength(vid))
            if not math.isfinite(length) or length <= 0.0:
                raise ValueError(f"Invalid length {length}")
            return length
        except Exception as exc:
            if _is_connection_loss(self.traci_mod, exc):
                self._handle_conn_loss(sim_t, "getLength", exc)
                raise
            self.traci_read_faults += 1
            self._log(sim_t, "LENGTH_FALLBACK_CONSERVATIVE", bus_id=vid, fallback_m=CONSERVATIVE_BUS_LENGTH_M, error=str(exc))
            return CONSERVATIVE_BUS_LENGTH_M

    def _safe_is_bus(self, sim_t: float, vid: str) -> tuple[bool, bool]:
        """Return (is_bus, read_error)."""
        try:
            return str(self.traci_mod.vehicle.getTypeID(vid)) == "smart_bus", False
        except Exception as exc:
            if _is_connection_loss(self.traci_mod, exc):
                self._handle_conn_loss(sim_t, "getTypeID", exc)
                raise
            self.traci_read_faults += 1
            self._log(sim_t, "VEHICLE_READ_FAULT", bus_id=vid, error=str(exc))
            return False, True

    def _prune_positively_cleared(
        self,
        sim_t: float,
        *,
        exit_lanes: tuple[str, ...],
        committed: set[str],
    ) -> bool:
        """Prune committed buses ONLY when positively observed on exit_lanes with rear >= 3.0 m."""
        if not committed:
            return False
        lane_api = self.traci_mod.lane
        veh_api = self.traci_mod.vehicle
        sensor_fault = False
        for el in exit_lanes:
            try:
                vids = list(lane_api.getLastStepVehicleIDs(el))
            except Exception as exc:
                if _is_connection_loss(self.traci_mod, exc):
                    self._handle_conn_loss(sim_t, "prune_exit_lane_read", exc)
                    raise
                sensor_fault = True
                self.traci_read_faults += 1
                continue
            for vid in vids:
                sid = str(vid)
                if sid not in committed:
                    continue
                is_bus, err = self._safe_is_bus(sim_t, sid)
                if err:
                    sensor_fault = True
                    continue
                if not is_bus:
                    continue
                try:
                    front_pos = float(veh_api.getLanePosition(sid))
                    if not math.isfinite(front_pos) or front_pos < 0.0:
                        raise ValueError(f"Invalid lane pos {front_pos}")
                except Exception as exc:
                    if _is_connection_loss(self.traci_mod, exc):
                        self._handle_conn_loss(sim_t, "prune_getLanePosition", exc)
                        raise
                    sensor_fault = True
                    self.traci_read_faults += 1
                    continue
                vlen = self._get_bus_length_safe(sim_t, sid)
                if front_pos - vlen >= SAFE_REAR_CLEARANCE_M:
                    committed.discard(sid)
        return sensor_fault

    def _update_commitments(self, sim_t: float, ph: int) -> bool:
        """Track approaching buses on P1 (det_J2_app_R14) and P3 (R13_J1_J2_0). Returns True on sensor fault."""
        la = self.traci_mod.lanearea
        lane_api = self.traci_mod.lane
        veh_api = self.traci_mod.vehicle
        sensor_fault = False

        # P1 commitment via det_J2_app_R14
        if ph in (J2_P1_GREEN_IDX, J2_P1_YELLOW_IDX, J2_P1_ALLRED_IDX):
            try:
                app_n = int(la.getLastStepVehicleNumber(self.det_app_id))
                if app_n < 0:
                    raise ValueError(f"Negative detector count {app_n}")
                det_ids = list(la.getLastStepVehicleIDs(self.det_app_id))
                for vid in det_ids:
                    is_bus, err = self._safe_is_bus(sim_t, vid)
                    if err:
                        sensor_fault = True
                    elif is_bus:
                        self.committed_p1.add(str(vid))
                # Consistency check: if count > 0 but IDs empty, treat as delayed/inconsistent detector
                if app_n > 0 and not det_ids:
                    sensor_fault = True
                    self._log(sim_t, "DETECTOR_INCONSISTENT", det=self.det_app_id, count=app_n)
            except Exception as exc:
                if _is_connection_loss(self.traci_mod, exc):
                    self._handle_conn_loss(sim_t, "det_app_read", exc)
                    raise
                sensor_fault = True
                self.traci_read_faults += 1
                self._log(sim_t, "DETECTOR_READ_FAULT", det=self.det_app_id, error=str(exc))

            # Also latch any smart_bus already inside P1 internal lanes
            for il in P1_INTERNAL_LANES:
                try:
                    for vid in lane_api.getLastStepVehicleIDs(il):
                        is_bus, err = self._safe_is_bus(sim_t, vid)
                        if err:
                            sensor_fault = True
                        elif is_bus:
                            self.committed_p1.add(str(vid))
                except Exception as exc:
                    if _is_connection_loss(self.traci_mod, exc):
                        self._handle_conn_loss(sim_t, "p1_internal_read", exc)
                        raise
                    sensor_fault = True
                    self.traci_read_faults += 1

        # P3 commitment via R13_J1_J2_0 approach zone + internal lanes (B2 right turn)
        if ph in (J2_P3_GREEN_IDX, J2_P3_YELLOW_IDX, J2_P3_ALLRED_IDX):
            try:
                lane_len = float(lane_api.getLength(P3_APPROACH_LANE))
                for vid in lane_api.getLastStepVehicleIDs(P3_APPROACH_LANE):
                    is_bus, err = self._safe_is_bus(sim_t, vid)
                    if err:
                        sensor_fault = True
                    elif is_bus:
                        pos = float(veh_api.getLanePosition(vid))
                        if pos >= lane_len - P3_APPROACH_ZONE_M:
                            self.committed_p3.add(str(vid))
            except Exception as exc:
                if _is_connection_loss(self.traci_mod, exc):
                    self._handle_conn_loss(sim_t, "p3_approach_read", exc)
                    raise
                sensor_fault = True
                self.traci_read_faults += 1
                self._log(sim_t, "P3_APPROACH_READ_FAULT", error=str(exc))

            for il in P3_INTERNAL_LANES:
                try:
                    for vid in lane_api.getLastStepVehicleIDs(il):
                        is_bus, err = self._safe_is_bus(sim_t, vid)
                        if err:
                            sensor_fault = True
                        elif is_bus:
                            self.committed_p3.add(str(vid))
                except Exception as exc:
                    if _is_connection_loss(self.traci_mod, exc):
                        self._handle_conn_loss(sim_t, "p3_internal_read", exc)
                        raise
                    sensor_fault = True
                    self.traci_read_faults += 1

        return sensor_fault

    def _evaluate_allred_clearance(
        self,
        sim_t: float,
        *,
        approach_lane: str,
        internal_lanes: tuple[str, ...],
        exit_lanes: tuple[str, ...],
        committed: set[str],
        check_exit_det: bool,
    ) -> tuple[bool, bool, float | None, str | None, str | None]:
        """Return (blocking, sensor_fault, min_rear_m, blocking_bus_id, blocking_loc)."""
        lane_api = self.traci_mod.lane
        veh_api = self.traci_mod.vehicle
        la_api = self.traci_mod.lanearea
        sensor_fault = False

        # 1. Check exit detector (P1)
        if check_exit_det:
            try:
                exit_n = int(la_api.getLastStepVehicleNumber(self.det_exit_id))
                if exit_n < 0:
                    raise ValueError(f"Negative exit det count {exit_n}")
                if exit_n > 0:
                    return True, False, 0.0, "det_exit_occ", self.det_exit_id
            except Exception as exc:
                if _is_connection_loss(self.traci_mod, exc):
                    self._handle_conn_loss(sim_t, "det_exit_read", exc)
                    raise
                sensor_fault = True
                self.traci_read_faults += 1
                self._log(sim_t, "DETECTOR_READ_FAULT", det=self.det_exit_id, error=str(exc))

        # 2. Check internal lanes
        internal_buses: dict[str, str] = {}
        for il in internal_lanes:
            try:
                for vid in lane_api.getLastStepVehicleIDs(il):
                    is_bus, err = self._safe_is_bus(sim_t, vid)
                    if err:
                        sensor_fault = True
                    elif is_bus:
                        internal_buses[str(vid)] = il
            except Exception as exc:
                if _is_connection_loss(self.traci_mod, exc):
                    self._handle_conn_loss(sim_t, "internal_lane_read", exc)
                    raise
                sensor_fault = True
                self.traci_read_faults += 1

        if internal_buses:
            bid, loc = next(iter(internal_buses.items()))
            return True, sensor_fault, -1.0, bid, loc

        # 3. Check approach lane (if a committed bus stopped safely before stop line, it did not enter J2)
        approach_buses: set[str] = set()
        try:
            for vid in lane_api.getLastStepVehicleIDs(approach_lane):
                is_bus, err = self._safe_is_bus(sim_t, vid)
                if err:
                    sensor_fault = True
                elif is_bus:
                    approach_buses.add(str(vid))
        except Exception as exc:
            if _is_connection_loss(self.traci_mod, exc):
                self._handle_conn_loss(sim_t, "approach_lane_read", exc)
                raise
            sensor_fault = True
            self.traci_read_faults += 1

        # 4. Check exit lanes with actual vehicle length
        exit_bus_rear: dict[str, tuple[float, str]] = {}
        min_rear: float | None = None
        for el in exit_lanes:
            try:
                for vid in lane_api.getLastStepVehicleIDs(el):
                    is_bus, err = self._safe_is_bus(sim_t, vid)
                    if err:
                        sensor_fault = True
                        continue
                    if not is_bus:
                        continue
                    try:
                        front_pos = float(veh_api.getLanePosition(vid))
                    except Exception as exc:
                        if _is_connection_loss(self.traci_mod, exc):
                            self._handle_conn_loss(sim_t, "getLanePosition", exc)
                            raise
                        sensor_fault = True
                        self.traci_read_faults += 1
                        continue
                    vlen = self._get_bus_length_safe(sim_t, vid)
                    rear_pos = front_pos - vlen
                    exit_bus_rear[str(vid)] = (rear_pos, el)
                    if min_rear is None or rear_pos < min_rear:
                        min_rear = rear_pos
            except Exception as exc:
                if _is_connection_loss(self.traci_mod, exc):
                    self._handle_conn_loss(sim_t, "exit_lane_read", exc)
                    raise
                sensor_fault = True
                self.traci_read_faults += 1

        # Any exit-lane bus still short of SAFE_REAR_CLEARANCE_M?
        for bid, (rear_pos, el) in exit_bus_rear.items():
            if rear_pos < SAFE_REAR_CLEARANCE_M:
                return True, sensor_fault, rear_pos, bid, el

        # 5. Reconcile every committed bus independently:
        #    - cleared if positively observed on exit_lanes with rear >= 3.0m
        #    - released from commitment if still behind stop line on approach_lane
        #    - UNVERIFIED (must hold!) if missing from approach, internal, and exit lanes!
        for bid in list(committed):
            if bid in exit_bus_rear and exit_bus_rear[bid][0] >= SAFE_REAR_CLEARANCE_M:
                committed.discard(bid)
            elif bid in approach_buses:
                # Bus stopped on approach behind stop line; did not enter junction
                committed.discard(bid)
            else:
                # Committed bus disappeared / unverified -> fail-safe hold!
                sensor_fault = True
                self._log(sim_t, "COMMITTED_BUS_UNVERIFIED", bus_id=bid)
                return True, True, None, bid, "UNVERIFIED_MISSING"

        if sensor_fault:
            return True, True, min_rear, None, "SENSOR_FAULT"

        return False, False, min_rear, None, None

    def step(self, sim_t: float) -> str:
        tl = self.traci_mod.trafficlight
        try:
            ph = int(tl.getPhase(self.tls_id))
        except Exception as exc:
            if _is_connection_loss(self.traci_mod, exc):
                self._handle_conn_loss(sim_t, "getPhase", exc)
                raise
            self.traci_read_faults += 1
            self.fsm_state = "S5_TRACI_FAULT_HOLD"
            self._log(sim_t, "TRACI_READ_FAULT", where="getPhase", last_known_phase=self.last_known_phase, error=str(exc))
            if self.last_known_phase in (J2_P1_ALLRED_IDX, J2_P3_ALLRED_IDX):
                return self._safe_hold_allred(sim_t, self.last_known_phase, "getPhase_failed_in_allred")
            return self.fsm_state

        # Audit transition & update last_known_phase
        if self.last_known_phase != -1 and ph != self.last_known_phase:
            expected = (self.last_known_phase + 1) % 9
            if ph != expected:
                self.skipped_transitions += 1
            if ph == J2_P1_GREEN_IDX:
                self.cycle_id += 1
        self.last_known_phase = ph

        sensor_fault = self._update_commitments(sim_t, ph)

        # Non-allred phases: positively prune any committed bus that already cleared exit_lanes
        if ph not in (J2_P1_ALLRED_IDX, J2_P3_ALLRED_IDX):
            if ph in (J2_P1_GREEN_IDX, J2_P1_YELLOW_IDX):
                self._prune_positively_cleared(sim_t, exit_lanes=P1_EXIT_LANES, committed=self.committed_p1)
            elif ph in (J2_P3_GREEN_IDX, J2_P3_YELLOW_IDX):
                self._prune_positively_cleared(sim_t, exit_lanes=P3_EXIT_LANES, committed=self.committed_p3)
            self.ar_elapsed = 0
            self.t_hold = 0
            if (ph in (J2_P1_GREEN_IDX, J2_P1_YELLOW_IDX) and self.committed_p1) or (
                ph in (J2_P3_GREEN_IDX, J2_P3_YELLOW_IDX) and self.committed_p3
            ):
                self.fsm_state = "S1_BUS_APPROACH"
            else:
                self.fsm_state = "S0_NORMAL_CYCLE"
            return self.fsm_state

        # Supervised all-red phase (P1 phase 2 or P3 phase 8)
        is_p1 = ph == J2_P1_ALLRED_IDX
        nominal_ar = J2_P1_NOMINAL_AR_S if is_p1 else J2_P3_NOMINAL_AR_S
        next_green = J2_P2_GREEN_IDX if is_p1 else J2_P1_GREEN_IDX

        self.ar_elapsed += 1
        blocking, eval_fault, min_rear, blk_bus, blk_loc = self._evaluate_allred_clearance(
            sim_t,
            approach_lane=P1_APPROACH_LANE if is_p1 else P3_APPROACH_LANE,
            internal_lanes=P1_INTERNAL_LANES if is_p1 else P3_INTERNAL_LANES,
            exit_lanes=P1_EXIT_LANES if is_p1 else P3_EXIT_LANES,
            committed=self.committed_p1 if is_p1 else self.committed_p3,
            check_exit_det=is_p1,
        )
        any_fault = sensor_fault or eval_fault

        if self.ar_elapsed < nominal_ar:
            self.fsm_state = "S2_NOMINAL_ALLRED"
            return self._safe_hold_allred(sim_t, ph, "nominal_allred")

        if any_fault:
            self.sensor_fault_holds += 1
            self.t_hold += 1
            if self.t_hold > self.max_hold_s:
                self.max_hold_s = self.t_hold
            self.fsm_state = "S4_SENSOR_FAULT_HOLD"
            return self._safe_hold_allred(sim_t, ph, "sensor_or_unverified_bus_fault")

        if blocking:
            if self.t_hold == 0:
                self.holds_triggered += 1
                self._log(sim_t, "HOLD_START", phase=ph, bus_id=blk_bus, location=blk_loc, min_rear_m=min_rear)
            self.t_hold += 1
            if self.t_hold > self.max_hold_s:
                self.max_hold_s = self.t_hold

            if self.t_hold >= self.stall_threshold_s:
                self.fsm_state = "S6_STALL_SAFE_HOLD"
                key = (self.cycle_id, str(blk_bus))
                if key not in self.stall_logged_cycles:
                    self.stall_logged_cycles.add(key)
                    self.stall_safe_holds += 1
                    self._log(
                        sim_t,
                        "STALL_SAFE_HOLD",
                        bus_id=blk_bus,
                        location=blk_loc,
                        duration_s=self.t_hold,
                        reason="bus_stalled_before_rear_clearance",
                    )
            else:
                self.fsm_state = "S3_CLEARANCE_HOLD"
            return self._safe_hold_allred(sim_t, ph, self.fsm_state)

        # Positively verified clear -> command next green & verify readback
        if min_rear is not None:
            if self.min_rear_at_release_m is None or min_rear < self.min_rear_at_release_m:
                self.min_rear_at_release_m = round(min_rear, 3)
            if min_rear < SAFE_REAR_CLEARANCE_M:
                self.unsafe_releases += 1

        try:
            tl.setPhase(self.tls_id, next_green)
            readback = int(tl.getPhase(self.tls_id))
        except Exception as exc:
            if _is_connection_loss(self.traci_mod, exc):
                self._handle_conn_loss(sim_t, "release_setPhase", exc)
                raise
            self.traci_command_faults += 1
            self.fsm_state = "S5_TRACI_FAULT_HOLD"
            self._log(sim_t, "TRACI_COMMAND_FAULT", where="release_setPhase", error=str(exc))
            return self._safe_hold_allred(sim_t, ph, "release_failed")

        if readback != next_green:
            self.traci_verify_faults += 1
            self.fsm_state = "S5_TRACI_FAULT_HOLD"
            self._log(sim_t, "TRACI_VERIFY_FAULT", expected=next_green, actual=readback)
            return self._safe_hold_allred(sim_t, ph, "release_verify_failed")

        self.last_known_phase = readback
        self.clean_releases += 1
        if is_p1:
            self.p1_releases += 1
        else:
            self.p3_releases += 1
        self.ar_elapsed = 0
        self.t_hold = 0
        self.fsm_state = "S0_NORMAL_CYCLE"
        return "RELEASED_P2" if is_p1 else "RELEASED_P1"

    def summary(self) -> dict[str, Any]:
        return {
            "fsm_state": self.fsm_state,
            "clean_releases": self.clean_releases,
            "p1_releases": self.p1_releases,
            "p3_releases": self.p3_releases,
            "holds_triggered": self.holds_triggered,
            "max_hold_s": self.max_hold_s,
            "stall_safe_holds": self.stall_safe_holds,
            "sensor_fault_holds": self.sensor_fault_holds,
            "traci_read_faults": self.traci_read_faults,
            "traci_command_faults": self.traci_command_faults,
            "traci_verify_faults": self.traci_verify_faults,
            "traci_connection_losses": self.traci_connection_losses,
            "unsafe_releases": self.unsafe_releases,
            "skipped_transitions": self.skipped_transitions,
            "min_rear_at_release_m": self.min_rear_at_release_m,
        }
