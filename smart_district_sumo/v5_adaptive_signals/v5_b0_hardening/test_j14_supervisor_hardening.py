"""Focused hardening & E4-J regression test suite for V5-B0 (zero SUMO execution)."""

from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from typing import Any

from j14_clearance_supervisor_hardened import (
    DET_APPROACH_ID,
    DET_EXIT_ID,
    J14_EXIT_LANE,
    J14_INTERNAL_LANE,
    J14ClearanceSupervisor,
)


PHASE_SEQ = [
    (14, "rrGGrr"),  # 0: P1 G
    (4, "rryyrr"),   # 1: P1 Y
    (3, "rrrrrr"),   # 2: P1 AR
    (10, "GGrrrr"),  # 3: P2 G
    (3, "yyrrrr"),   # 4: P2 Y
    (2, "rrrrrr"),   # 5: P2 AR
    (9, "rrrrGG"),   # 6: P3 G
    (3, "rrrryy"),   # 7: P3 Y
    (2, "rrrrrr"),   # 8: P3 AR
]


class MockTraCIException(Exception):
    pass


class MockFatalTraCIError(Exception):
    pass


@dataclass
class MockBus:
    vid: str
    lane: str
    pos: float
    speed: float = 7.5
    length: float = 12.0
    vtype: str = "smart_bus"


@dataclass
class MockTraCI:
    TraCIException = MockTraCIException
    FatalTraCIError = MockFatalTraCIError

    phase: int = 0
    phase_timer: int = 0
    phase_duration_override: float | None = None
    buses: list[MockBus] = field(default_factory=list)
    det_app_override: int | None = None
    det_exit_override: int | None = None
    calls: list[str] = field(default_factory=list)

    # Scheduled one-shot exceptions by call name
    fail_plan: dict[str, list[Exception]] = field(default_factory=dict)
    ignore_set_phase: bool = False

    def __post_init__(self):
        self.trafficlight = _MockTL(self)
        self.lane = _MockLane(self)
        self.vehicle = _MockVeh(self)
        self.lanearea = _MockLA(self)

    def _maybe_fail(self, key: str) -> None:
        q = self.fail_plan.get(key)
        if q:
            exc = q.pop(0)
            if exc is not None:
                raise exc

    def step_clock(self) -> None:
        """Advance static TLS clock cleanly by 1 second (mirrors SUMO phase transitions)."""
        self.phase_timer += 1
        limit = self.phase_duration_override if self.phase_duration_override is not None else PHASE_SEQ[self.phase][0]
        if self.phase_timer >= limit:
            self.phase = (self.phase + 1) % len(PHASE_SEQ)
            self.phase_timer = 0
            self.phase_duration_override = None


class _MockTL:
    def __init__(self, root: MockTraCI):
        self.r = root

    def getPhase(self, tls_id: str) -> int:
        self.r.calls.append("getPhase")
        self.r._maybe_fail("getPhase")
        return self.r.phase

    def getRedYellowGreenState(self, tls_id: str) -> str:
        self.r.calls.append("getRedYellowGreenState")
        self.r._maybe_fail("getRedYellowGreenState")
        return PHASE_SEQ[self.r.phase][1]

    def setPhase(self, tls_id: str, ph: int) -> None:
        self.r.calls.append(f"setPhase:{ph}")
        self.r._maybe_fail("setPhase")
        if self.r.ignore_set_phase:
            return
        self.r.phase = ph
        self.r.phase_timer = 0
        self.r.phase_duration_override = None

    def setPhaseDuration(self, tls_id: str, dur: float) -> None:
        self.r.calls.append(f"setPhaseDuration:{dur}")
        self.r._maybe_fail("setPhaseDuration")
        self.r.phase_duration_override = float(dur) + self.r.phase_timer


class _MockLane:
    def __init__(self, root: MockTraCI):
        self.r = root

    def getLastStepVehicleIDs(self, lane_id: str) -> list[str]:
        self.r._maybe_fail("getLastStepVehicleIDs")
        return [b.vid for b in self.r.buses if b.lane == lane_id]


class _MockVeh:
    def __init__(self, root: MockTraCI):
        self.r = root

    def _find(self, vid: str) -> MockBus:
        for b in self.r.buses:
            if b.vid == vid:
                return b
        raise MockTraCIException(f"Unknown vehicle {vid}")

    def getTypeID(self, vid: str) -> str:
        return self._find(vid).vtype

    def getSpeed(self, vid: str) -> float:
        return self._find(vid).speed

    def getLanePosition(self, vid: str) -> float:
        return self._find(vid).pos

    def getLength(self, vid: str) -> float:
        return self._find(vid).length


class _MockLA:
    def __init__(self, root: MockTraCI):
        self.r = root

    def getLastStepVehicleNumber(self, det_id: str) -> int:
        self.r._maybe_fail("getLastStepVehicleNumber")
        if det_id == DET_APPROACH_ID:
            if self.r.det_app_override is not None:
                return self.r.det_app_override
            return sum(
                1 for b in self.r.buses
                if b.lane == "R19_J13_J14_0" and b.vtype == "smart_bus" and b.pos >= 440.0
            )
        if det_id == DET_EXIT_ID:
            if self.r.det_exit_override is not None:
                return self.r.det_exit_override
            return sum(
                1 for b in self.r.buses
                if b.lane == J14_EXIT_LANE and b.vtype == "smart_bus" and (b.pos - b.length) <= 3.0 and b.pos >= 0.0
            )
        return 0


def advance_to_allred(mock: MockTraCI, sup: J14ClearanceSupervisor, stop_t: int = 20) -> None:
    for t in range(1, stop_t + 1):
        mock.step_clock() if t > 1 else None
        sup.step(float(t))


class TestJ14SupervisorHardening(unittest.TestCase):
    def test_01_getPhase_transient_failure(self):
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=20)
        # Inject getPhase failure at t=21 (would normally release P2)
        mock.fail_plan["getPhase"] = [MockTraCIException("transient getPhase"), None]
        mock.step_clock()
        snap = sup.step(21.0)
        self.assertFalse(snap.release_cmd)
        self.assertEqual(snap.fsm_state, "S6_STALL_SAFE_HOLD")
        self.assertEqual(sup.stats["traci_read_faults"], 1)
        self.assertEqual(sup.stats["clean_releases"], 0)
        self.assertIn("TRACI_READ_FAULT", snap.fault_flag)

    def test_02_getRedYellowGreenState_transient_failure(self):
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=20)
        mock.fail_plan["getRedYellowGreenState"] = [MockTraCIException("transient getRYG"), None]
        mock.step_clock()
        snap = sup.step(21.0)
        self.assertFalse(snap.release_cmd)
        self.assertEqual(snap.fsm_state, "S6_STALL_SAFE_HOLD")
        self.assertEqual(sup.stats["traci_read_faults"], 1)
        self.assertEqual(sup.events[-1]["junction"], "J14")
        self.assertEqual(sup.events[-1]["call"], "getPhase_or_getRYG")

    def test_03_setPhase_command_failure(self):
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=20)
        mock.fail_plan["setPhase"] = [MockTraCIException("setPhase failed")]
        mock.step_clock()
        snap = sup.step(21.0)
        self.assertFalse(snap.release_cmd)
        self.assertTrue(sup.in_p1_allred)
        self.assertEqual(snap.fsm_state, "S6_STALL_SAFE_HOLD")
        self.assertEqual(sup.stats["traci_command_faults"], 1)
        self.assertEqual(sup.stats["clean_releases"], 0)
        self.assertTrue(any(c.startswith("setPhaseDuration") for c in mock.calls[-5:]))

    def test_04_verify_read_failure_after_setPhase_and_recovery(self):
        # Case A: SUMO stayed on phase 2 while verification read failed; recovers at t=22 -> releases cleanly
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=20)
        mock.ignore_set_phase = True
        mock.fail_plan["getPhase"] = [None, MockTraCIException("verify getPhase failed")]
        mock.step_clock()
        snap = sup.step(21.0)
        self.assertFalse(snap.release_cmd)
        self.assertEqual(snap.fsm_state, "S6_STALL_SAFE_HOLD")
        self.assertEqual(sup.stats["traci_verify_faults"], 1)
        self.assertEqual(snap.tls_phase_after, -1)
        self.assertEqual(snap.tls_ryg_after, "UNKNOWN")
        self.assertIn("TRACI_VERIFY_FAULT", snap.fault_flag)
        # Step t=22 recovers cleanly and verifies P2 release
        mock.ignore_set_phase = False
        mock.step_clock()
        s22 = sup.step(22.0)
        self.assertTrue(s22.release_cmd)
        self.assertEqual(s22.fsm_state, "S4_REAR_CLEAR_RELEASE")
        self.assertEqual(s22.tls_phase_after, 3)

        # Case B: setPhase already switched SUMO to phase 3 before verify threw; t=22 resumes normal P2 cycle
        mock2 = MockTraCI()
        sup2 = J14ClearanceSupervisor(mock2)
        advance_to_allred(mock2, sup2, stop_t=20)
        mock2.fail_plan["getPhase"] = [None, MockTraCIException("verify glitch")]
        mock2.step_clock()
        s21b = sup2.step(21.0)
        self.assertFalse(s21b.release_cmd)
        mock2.step_clock()
        s22b = sup2.step(22.0)
        self.assertEqual(s22b.tls_phase_before, 3)
        self.assertEqual(s22b.fsm_state, "S0_NORMAL_CYCLE")

    def test_05_connection_loss_reraised_and_aborts_cleanly(self):
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=20)
        calls_before = len(mock.calls)
        mock.fail_plan["getPhase"] = [MockFatalTraCIError("socket closed")]
        mock.step_clock()
        with self.assertRaises(MockFatalTraCIError):
            sup.step(21.0)
        calls_during = mock.calls[calls_before:]
        self.assertTrue(sup.connection_lost)
        self.assertEqual(sup.stats["traci_connection_losses"], 1)
        self.assertFalse(any(c.startswith("setPhase") for c in calls_during))
        self.assertEqual(sup.events[-1]["event"], "TRACI_CONNECTION_LOST")
        self.assertEqual(sup.events[-1]["recovery_state"], "CLIENT_DISCONNECTED_ABORT_REQUIRED")
        self.assertEqual(sup.trace_rows[-1][3], -1)
        self.assertEqual(sup.trace_rows[-1][4], "UNKNOWN")
        self.assertEqual(sup.trace_rows[-1][13], 0)
        with self.assertRaises(ConnectionError):
            sup.step(22.0)

    def test_06_recovery_after_transient_read_failure(self):
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=20)
        mock.fail_plan["getPhase"] = [MockTraCIException("blip"), None]
        mock.step_clock()
        s21 = sup.step(21.0)
        self.assertFalse(s21.release_cmd)
        # Healthy step at t=22 -> releases P2 cleanly
        mock.step_clock()
        s22 = sup.step(22.0)
        self.assertTrue(s22.release_cmd)
        self.assertEqual(s22.fsm_state, "S4_REAR_CLEAR_RELEASE")
        self.assertEqual(s22.tls_phase_after, 3)

    def test_07_recovery_after_command_failure(self):
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=20)
        mock.fail_plan["setPhase"] = [MockTraCIException("cmd glitch")]
        mock.step_clock()
        s21 = sup.step(21.0)
        self.assertFalse(s21.release_cmd)
        mock.step_clock()
        s22 = sup.step(22.0)
        self.assertTrue(s22.release_cmd)
        self.assertEqual(s22.tls_phase_after, 3)
        self.assertEqual(sup.stats["clean_releases"], 1)

    def test_08_multi_bus_same_cycle_commitments(self):
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        for t in range(1, 26):
            if t > 1:
                mock.step_clock()
            if t == 10:
                mock.buses = [MockBus("B3_1", J14_INTERNAL_LANE, 5.0)]
            elif t == 12:
                mock.buses = [MockBus("B3_1", J14_EXIT_LANE, 16.0), MockBus("B3_2", J14_INTERNAL_LANE, 4.0)]
            elif t == 22:
                mock.buses = [MockBus("B3_1", J14_EXIT_LANE, 80.0), MockBus("B3_2", J14_EXIT_LANE, 14.5)]  # rear=2.50 < 3.00!
            elif t == 23:
                mock.buses = [MockBus("B3_1", J14_EXIT_LANE, 90.0), MockBus("B3_2", J14_EXIT_LANE, 15.2)]  # rear=3.20 >= 3.00
            snap = sup.step(float(t))
            if t in (21, 22):
                self.assertFalse(snap.release_cmd)
                self.assertEqual(snap.tls_ryg_after, "rrrrrr")
        commits = [e for e in sup.events if e["event"] == "B3_COMMITTED"]
        self.assertEqual([(c["bus_id"], c["cycle"]) for c in commits], [("B3_1", 1), ("B3_2", 1)])
        self.assertEqual(sup.stats["b3_commitments"], 2)
        self.assertTrue(sup.trace_rows[22][13] == 1)  # t=23 released

    def test_09_duplicate_commitment_suppression_same_bus_and_new_cycle(self):
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        for t in range(1, 60):
            if t > 1:
                mock.step_clock()
            if 10 <= t <= 14:
                mock.buses = [MockBus("B3_1", J14_INTERNAL_LANE, float(t - 8))]
            elif 53 <= t <= 56:
                mock.buses = [MockBus("B3_1", J14_INTERNAL_LANE, float(t - 50))]
            else:
                mock.buses = []
            sup.step(float(t))
        commits = [e for e in sup.events if e["event"] == "B3_COMMITTED"]
        self.assertEqual([(c["bus_id"], c["cycle"]) for c in commits], [("B3_1", 1), ("B3_1", 2)])

    def test_10_release_blocked_when_det_clear_or_data_unavailable(self):
        mock = MockTraCI(det_exit_override=0)
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=20)
        # Case A: det_exit == 0 while bus occupies :J14_3_0
        mock.buses = [MockBus("B3_1", J14_INTERNAL_LANE, 10.0)]
        mock.step_clock()
        self.assertFalse(sup.step(21.0).release_cmd)
        # Case B: det_exit == 0 while rear == 2.999 m (< 3.00 m)
        mock.buses = [MockBus("B3_1", J14_EXIT_LANE, 14.999)]
        mock.step_clock()
        self.assertFalse(sup.step(22.0).release_cmd)
        # Case C: sensor read failure even after rear passes 3.00 m
        mock.buses = [MockBus("B3_1", J14_EXIT_LANE, 15.500)]
        mock.fail_plan["getLastStepVehicleNumber"] = [MockTraCIException("det read fail")]
        mock.step_clock()
        self.assertFalse(sup.step(23.0).release_cmd)

    def test_11_e4j_regression_cycle_stall_stuck_occ_and_boundary(self):
        # (a) Nominal 50s cycle parity
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        for t in range(1, 52):
            if t > 1:
                mock.step_clock()
            snap = sup.step(float(t))
        self.assertEqual(snap.tls_phase_before, 0)
        self.assertEqual(sup.stats["p1_cycles"], 2)

        # (b) Stall > 15s holds S6_STALL_SAFE_HOLD indefinitely until clear
        mock_s = MockTraCI()
        sup_s = J14ClearanceSupervisor(mock_s)
        for t in range(1, 45):
            if t > 1:
                mock_s.step_clock()
            if 10 <= t <= 39:
                mock_s.buses = [MockBus("B3_1", J14_INTERNAL_LANE, 6.0, speed=0.0)]
            elif t == 40:
                mock_s.buses = [MockBus("B3_1", J14_EXIT_LANE, 15.0, speed=5.0)]
            snap = sup_s.step(float(t))
            if 21 <= t <= 39:
                self.assertFalse(snap.release_cmd)
                self.assertEqual(snap.tls_ryg_after, "rrrrrr")
        self.assertEqual(sup_s.stats["stall_safe_holds"], 1)
        self.assertTrue(sup_s.trace_rows[39][13] == 1)  # t=40 released cleanly

        # (c) Stuck-occupied detector fallback at t_hold=15s ONLY with direct physical clear
        mock_f = MockTraCI(det_exit_override=1)
        sup_f = J14ClearanceSupervisor(mock_f)
        for t in range(1, 38):
            if t > 1:
                mock_f.step_clock()
            snap = sup_f.step(float(t))
            if 21 <= t <= 35:
                self.assertFalse(snap.release_cmd)
        self.assertEqual(sup_f.stats["detector_fault_fallbacks"], 1)
        self.assertTrue(sup_f.trace_rows[35][13] == 1)  # t=36 fallback release

        # (d) Boundary check: 2.999m denied, 3.000m released
        mock_b = MockTraCI(det_exit_override=0)
        sup_b = J14ClearanceSupervisor(mock_b)
        advance_to_allred(mock_b, sup_b, stop_t=20)
        mock_b.buses = [MockBus("B3_1", J14_EXIT_LANE, 14.999)]
        mock_b.step_clock()
        self.assertFalse(sup_b.step(21.0).release_cmd)
        mock_b.buses = [MockBus("B3_1", J14_EXIT_LANE, 15.000)]
        mock_b.step_clock()
        s22 = sup_b.step(22.0)
        self.assertTrue(s22.release_cmd)
        self.assertAlmostEqual(s22.min_rear_r12, 3.000, places=3)

    def test_12_phase8_to_phase0_transient_fault_resets_cycle(self):
        # Cycle 1: B3_1 commits AND stuck-occupied fallback sets sensor_stuck_fault_cycle=True
        mock = MockTraCI(det_exit_override=1)
        sup = J14ClearanceSupervisor(mock)
        for t in range(1, 50):
            if t > 1:
                mock.step_clock()
            if 10 <= t <= 12:
                mock.buses = [MockBus("B3_1", J14_INTERNAL_LANE, 5.0)]
            else:
                mock.buses = []
            sup.step(float(t))
        self.assertEqual(sup.cycle_id, 1)
        self.assertTrue(sup.sensor_stuck_fault_cycle)
        self.assertIn("B3_1", sup.committed_buses_in_cycle)
        # Note Cycle 1 had 15s hold so cycle took 65s; fast-forward to Phase 8 step before Phase 0
        while not (mock.phase == 8 and mock.phase_timer == 1):
            mock.step_clock()
            sup.step(60.0)
        # Verify last_known_phase == 8, then inject getPhase fault on final Phase 8 step
        self.assertEqual(sup.last_known_phase, 8)
        mock.fail_plan["getPhase"] = [MockTraCIException("transient phase8 glitch"), None]
        mock.step_clock()
        s_fault = sup.step(65.0)
        self.assertFalse(s_fault.release_cmd)
        self.assertEqual(sup.last_known_phase, 8)  # NOT overwritten by -1!
        # Next step enters Phase 0 (Cycle 2): MUST reset all cycle flags and allow B3_1 to re-commit
        mock.step_clock()
        self.assertEqual(mock.phase, 0)
        sup.step(66.0)
        self.assertEqual(sup.cycle_id, 2)
        self.assertFalse(sup.sensor_stuck_fault_cycle)
        self.assertEqual(sup.committed_buses_in_cycle, set())
        mock.buses = [MockBus("B3_1", J14_INTERNAL_LANE, 5.0)]
        mock.step_clock()
        sup.step(67.0)
        commits = [e for e in sup.events if e["event"] == "B3_COMMITTED"]
        self.assertEqual([(c["bus_id"], c["cycle"]) for c in commits], [("B3_1", 1), ("B3_1", 2)])

    def test_13_setPhaseDuration_failure_and_recovery(self):
        mock = MockTraCI()
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=19)
        mock.fail_plan["setPhaseDuration"] = [MockTraCIException("duration write fail")]
        mock.step_clock()
        s20 = sup.step(20.0)
        self.assertFalse(s20.release_cmd)
        self.assertEqual(sup.stats["traci_command_faults"], 1)
        self.assertEqual(sup.events[-1]["call"], "hold_p1_allred")
        # Step t=21 recovers cleanly and releases P2 when clear
        mock.step_clock()
        s21 = sup.step(21.0)
        self.assertTrue(s21.release_cmd)
        self.assertEqual(s21.tls_phase_after, 3)

    def test_14_phase_mismatch_after_setPhase_blocks_release(self):
        mock = MockTraCI(ignore_set_phase=True)
        sup = J14ClearanceSupervisor(mock)
        advance_to_allred(mock, sup, stop_t=20)
        mock.step_clock()
        s21 = sup.step(21.0)
        self.assertFalse(s21.release_cmd)
        self.assertTrue(sup.in_p1_allred)
        self.assertEqual(s21.fsm_state, "S6_STALL_SAFE_HOLD")
        self.assertEqual(sup.stats["traci_verify_faults"], 1)
        self.assertEqual(sup.events[-1]["call"], "phase_mismatch_after_setPhase")
        # Restore SUMO phase switch -> step t=22 succeeds cleanly
        mock.ignore_set_phase = False
        mock.step_clock()
        s22 = sup.step(22.0)
        self.assertTrue(s22.release_cmd)
        self.assertEqual(s22.tls_phase_after, 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
