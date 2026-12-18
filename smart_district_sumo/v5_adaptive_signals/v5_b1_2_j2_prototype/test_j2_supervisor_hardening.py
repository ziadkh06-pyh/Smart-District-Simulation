"""13-case unit & fault-injection test suite for hardened J2ClearanceSupervisor (V5-B1.4)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROTO_DIR = Path(__file__).resolve().parent
if str(PROTO_DIR) not in sys.path:
    sys.path.insert(0, str(PROTO_DIR))

from j2_clearance_supervisor import (  # noqa: E402
    CONSERVATIVE_BUS_LENGTH_M,
    J2_P1_ALLRED_IDX,
    J2_P1_GREEN_IDX,
    J2_P1_YELLOW_IDX,
    J2_P2_GREEN_IDX,
    J2_P3_ALLRED_IDX,
    J2_P3_GREEN_IDX,
    J2_P3_YELLOW_IDX,
    J2ClearanceSupervisor,
)


class MockTraCIException(Exception):
    pass


class MockFatalTraCIError(Exception):
    pass


PHASE_RYG = {
    0: "GGrrrr",
    1: "yyrrrr",
    2: "rrrrrr",
    3: "rrGGrr",
    4: "rryyrr",
    5: "rrrrrr",
    6: "rrrrGG",
    7: "rrrryy",
    8: "rrrrrr",
}


class MockTraCI:
    TraCIException = MockTraCIException
    FatalTraCIError = MockFatalTraCIError

    def __init__(self) -> None:
        self.phase: int = 0
        self.lane_vehs: dict[str, list[str]] = {}
        self.lane_lens: dict[str, float] = {"R13_J1_J2_0": 335.59}
        self.veh_types: dict[str, str] = {}
        self.veh_pos: dict[str, float] = {}
        self.veh_len: dict[str, float] = {}
        self.det_n: dict[str, int] = {"det_J2_app_R14": 0, "det_J2_exit_R05": 0}
        self.det_ids: dict[str, list[str]] = {"det_J2_app_R14": [], "det_J2_exit_R05": []}

        # Fault-injection flags
        self.fail_det_app: Exception | None = None
        self.fail_get_type: set[str] = set()
        self.fail_get_len: set[str] = set()
        self.fail_get_phase: Exception | None = None
        self.fail_set_phase: Exception | None = None
        self.stuck_phase_readback: int | None = None
        self.override_ryg: str | None = None
        self.set_phase_calls: list[int] = []

        self.trafficlight = self
        self.lane = self
        self.vehicle = self
        self.lanearea = self

    def getPhase(self, _tls: str) -> int:
        if self.fail_get_phase is not None:
            raise self.fail_get_phase
        if self.stuck_phase_readback is not None:
            return self.stuck_phase_readback
        return self.phase

    def getRedYellowGreenState(self, _tls: str) -> str:
        if self.override_ryg is not None:
            return self.override_ryg
        return PHASE_RYG.get(self.phase, "rrrrrr")

    def setPhase(self, _tls: str, ph: int) -> None:
        self.set_phase_calls.append(ph)
        if self.fail_set_phase is not None:
            raise self.fail_set_phase
        self.phase = ph

    def setPhaseDuration(self, _tls: str, _dur: float) -> None:
        pass

    def getLastStepVehicleIDs(self, obj_id: str) -> list[str]:
        if obj_id in self.det_ids:
            if obj_id == "det_J2_app_R14" and self.fail_det_app is not None:
                raise self.fail_det_app
            return list(self.det_ids[obj_id])
        return list(self.lane_vehs.get(obj_id, []))

    def getLastStepVehicleNumber(self, det_id: str) -> int:
        if det_id == "det_J2_app_R14" and self.fail_det_app is not None:
            raise self.fail_det_app
        return self.det_n.get(det_id, 0)

    def getLength(self, obj_id: str) -> float:
        if obj_id in self.lane_lens:
            return self.lane_lens[obj_id]
        if obj_id in self.fail_get_len:
            raise MockTraCIException("length unavailable")
        return self.veh_len.get(obj_id, 12.0)

    def getTypeID(self, vid: str) -> str:
        if vid in self.fail_get_type:
            raise MockTraCIException(f"vehicle {vid} disappeared")
        return self.veh_types[vid]

    def getLanePosition(self, vid: str) -> float:
        return self.veh_pos[vid]


class TestJ2SupervisorHardening(unittest.TestCase):
    def _make(self, stall_threshold_s: int = 5):
        m = MockTraCI()
        sup = J2ClearanceSupervisor(m, stall_threshold_s=stall_threshold_s)
        return m, sup

    def test_01_normal_clearance(self) -> None:
        m, sup = self._make()
        m.veh_types["B3_1"] = "smart_bus"
        m.veh_len["B3_1"] = 12.0
        # P1 green -> bus detected on approach
        m.phase = J2_P1_GREEN_IDX
        m.det_n["det_J2_app_R14"] = 1
        m.det_ids["det_J2_app_R14"] = ["B3_1"]
        self.assertEqual(sup.step(1.0), "S1_BUS_APPROACH")
        # P1 all-red -> bus already cleared R05_J2_J5_0 with rear = 20 - 12 = 8.0m >= 3.0m
        m.phase = J2_P1_ALLRED_IDX
        m.det_n["det_J2_app_R14"] = 0
        m.det_ids["det_J2_app_R14"] = []
        m.lane_vehs["R05_J2_J5_0"] = ["B3_1"]
        m.veh_pos["B3_1"] = 20.0
        self.assertEqual(sup.step(2.0), "S2_NOMINAL_ALLRED")
        self.assertEqual(sup.step(3.0), "S2_NOMINAL_ALLRED")
        self.assertEqual(sup.step(4.0), "RELEASED_P2")
        self.assertEqual(m.phase, J2_P2_GREEN_IDX)
        self.assertEqual(sup.p1_releases, 1)
        self.assertEqual(sup.unsafe_releases, 0)

    def test_02_late_yellow_bus_entry(self) -> None:
        m, sup = self._make()
        m.veh_types["B3_1"] = "smart_bus"
        m.phase = J2_P1_YELLOW_IDX
        m.det_n["det_J2_app_R14"] = 1
        m.det_ids["det_J2_app_R14"] = ["B3_1"]
        self.assertEqual(sup.step(10.0), "S1_BUS_APPROACH")
        # Enters :J2_1_0 at all-red start
        m.phase = J2_P1_ALLRED_IDX
        m.det_n["det_J2_app_R14"] = 0
        m.det_ids["det_J2_app_R14"] = []
        m.lane_vehs[":J2_1_0"] = ["B3_1"]
        for t in (11.0, 12.0):
            sup.step(t)
        # Step 3 of all-red: still inside :J2_1_0 -> MUST hold, no P2 green!
        self.assertEqual(sup.step(13.0), "S3_CLEARANCE_HOLD")
        self.assertEqual(m.phase, J2_P1_ALLRED_IDX)
        self.assertEqual(sup.holds_triggered, 1)

    def test_03_active_clearance_hold_then_release(self) -> None:
        m, sup = self._make()
        m.veh_types["B3_1"] = "smart_bus"
        m.phase = J2_P1_ALLRED_IDX
        m.lane_vehs["R05_J2_J5_0"] = ["B3_1"]
        m.veh_pos["B3_1"] = 13.5  # rear = 1.5m < 3.0m
        sup.step(1.0)
        sup.step(2.0)
        self.assertEqual(sup.step(3.0), "S3_CLEARANCE_HOLD")
        self.assertEqual(m.phase, J2_P1_ALLRED_IDX)
        m.veh_pos["B3_1"] = 15.5  # rear = 3.5m >= 3.0m
        self.assertEqual(sup.step(4.0), "RELEASED_P2")
        self.assertEqual(m.phase, J2_P2_GREEN_IDX)

    def test_04_bus_stalled_inside_j2(self) -> None:
        m, sup = self._make(stall_threshold_s=3)
        m.veh_types["B3_1"] = "smart_bus"
        m.phase = J2_P1_ALLRED_IDX
        m.lane_vehs[":J2_1_0"] = ["B3_1"]
        for t in range(1, 10):
            st = sup.step(float(t))
            self.assertEqual(m.phase, J2_P1_ALLRED_IDX)
        self.assertEqual(st, "S6_STALL_SAFE_HOLD")
        self.assertEqual(sup.stall_safe_holds, 1)
        self.assertEqual(sup.clean_releases, 0)
        stall_ev = [e for e in sup.events if e["event"] == "STALL_SAFE_HOLD"][0]
        self.assertEqual(stall_ev["bus_id"], "B3_1")
        self.assertEqual(stall_ev["location"], ":J2_1_0")

    def test_05_bus_stalled_before_rear_clearance(self) -> None:
        m, sup = self._make(stall_threshold_s=3)
        m.veh_types["B3_2"] = "smart_bus"
        m.phase = J2_P1_ALLRED_IDX
        m.lane_vehs["R05_J2_J5_0"] = ["B3_2"]
        m.veh_pos["B3_2"] = 14.0  # rear = 2.0m < 3.0m
        for t in range(1, 8):
            st = sup.step(float(t))
            self.assertEqual(m.phase, J2_P1_ALLRED_IDX)
        self.assertEqual(st, "S6_STALL_SAFE_HOLD")
        stall_ev = [e for e in sup.events if e["event"] == "STALL_SAFE_HOLD"][0]
        self.assertEqual(stall_ev["bus_id"], "B3_2")
        self.assertEqual(stall_ev["location"], "R05_J2_J5_0")

    def test_06_missing_approach_detector(self) -> None:
        m, sup = self._make()
        m.phase = J2_P1_ALLRED_IDX
        m.fail_det_app = MockTraCIException("detector det_J2_app_R14 missing")
        sup.step(1.0)
        sup.step(2.0)
        self.assertEqual(sup.step(3.0), "S4_SENSOR_FAULT_HOLD")
        self.assertEqual(m.phase, J2_P1_ALLRED_IDX)
        self.assertGreater(sup.sensor_fault_holds, 0)

    def test_07_delayed_inconsistent_detector_data(self) -> None:
        m, sup = self._make()
        m.phase = J2_P1_ALLRED_IDX
        # Count says 1 vehicle, but IDs list is empty (delayed/inconsistent)
        m.det_n["det_J2_app_R14"] = 1
        m.det_ids["det_J2_app_R14"] = []
        sup.step(1.0)
        sup.step(2.0)
        self.assertEqual(sup.step(3.0), "S4_SENSOR_FAULT_HOLD")
        self.assertEqual(m.phase, J2_P1_ALLRED_IDX)

    def test_08_multiple_buses_independent_clearance(self) -> None:
        m, sup = self._make()
        for b in ("B3_1", "B3_2"):
            m.veh_types[b] = "smart_bus"
            m.veh_len[b] = 12.0
        m.phase = J2_P1_GREEN_IDX
        m.det_n["det_J2_app_R14"] = 2
        m.det_ids["det_J2_app_R14"] = ["B3_1", "B3_2"]
        sup.step(1.0)
        self.assertEqual(sup.committed_p1, {"B3_1", "B3_2"})

        m.phase = J2_P1_ALLRED_IDX
        m.det_n["det_J2_app_R14"] = 0
        m.det_ids["det_J2_app_R14"] = []
        # B3_1 cleared (pos=30 -> rear=18m), B3_2 still short (pos=13 -> rear=1m)
        m.lane_vehs["R05_J2_J5_0"] = ["B3_1", "B3_2"]
        m.veh_pos["B3_1"] = 30.0
        m.veh_pos["B3_2"] = 13.0
        sup.step(2.0)
        sup.step(3.0)
        self.assertEqual(sup.step(4.0), "S3_CLEARANCE_HOLD")
        self.assertEqual(m.phase, J2_P1_ALLRED_IDX)
        # Now B3_2 clears (pos=16 -> rear=4m)
        m.veh_pos["B3_2"] = 16.0
        self.assertEqual(sup.step(5.0), "RELEASED_P2")
        self.assertEqual(m.phase, J2_P2_GREEN_IDX)

    def test_09_vehicle_disappearing_during_traci_read(self) -> None:
        m, sup = self._make()
        m.veh_types["B3_1"] = "smart_bus"
        m.phase = J2_P1_GREEN_IDX
        m.det_n["det_J2_app_R14"] = 1
        m.det_ids["det_J2_app_R14"] = ["B3_1"]
        sup.step(1.0)
        # Bus vanishes completely from all lanes in all-red -> must NOT release!
        m.phase = J2_P1_ALLRED_IDX
        m.det_n["det_J2_app_R14"] = 0
        m.det_ids["det_J2_app_R14"] = []
        sup.step(2.0)
        sup.step(3.0)
        self.assertEqual(sup.step(4.0), "S4_SENSOR_FAULT_HOLD")
        self.assertEqual(m.phase, J2_P1_ALLRED_IDX)

    def test_10_traci_connection_loss_logs_and_reraises(self) -> None:
        m, sup = self._make()
        m.phase = J2_P1_ALLRED_IDX
        sup.step(1.0)
        calls_before = len(m.set_phase_calls)
        m.fail_get_phase = MockFatalTraCIError("socket closed")
        with self.assertRaises(MockFatalTraCIError):
            sup.step(2.0)
        self.assertTrue(sup.connection_lost)
        self.assertEqual(sup.traci_connection_losses, 1)
        # Must NOT attempt setPhase through dead connection
        self.assertEqual(len(m.set_phase_calls), calls_before)
        # Must preserve last_known_phase
        self.assertEqual(sup.last_known_phase, J2_P1_ALLRED_IDX)

    def test_11_failed_phase_write_and_readback(self) -> None:
        m, sup = self._make()
        m.phase = J2_P1_ALLRED_IDX
        sup.step(1.0)
        sup.step(2.0)
        # Simulate readback mismatch on release
        m.stuck_phase_readback = J2_P1_ALLRED_IDX
        st = sup.step(3.0)
        self.assertEqual(st, "S5_TRACI_FAULT_HOLD")
        self.assertGreater(sup.traci_verify_faults, 0)
        self.assertEqual(sup.clean_releases, 0)

        # Simulate command exception on release
        m2, sup2 = self._make()
        m2.phase = J2_P1_ALLRED_IDX
        sup2.step(1.0)
        sup2.step(2.0)
        m2.fail_set_phase = MockTraCIException("TLS write error")
        st2 = sup2.step(3.0)
        self.assertEqual(st2, "S5_TRACI_FAULT_HOLD")
        self.assertGreater(sup2.traci_command_faults, 0)
        self.assertEqual(sup2.clean_releases, 0)

    def test_12_p3_late_yellow_b2_entry_and_clearance(self) -> None:
        m, sup = self._make()
        m.veh_types["B2_1"] = "smart_bus"
        m.veh_len["B2_1"] = 12.0
        m.phase = J2_P3_YELLOW_IDX
        m.lane_vehs["R13_J1_J2_0"] = ["B2_1"]
        m.veh_pos["B2_1"] = 320.0  # within 45m of 335.59m stop line
        self.assertEqual(sup.step(10.0), "S1_BUS_APPROACH")
        self.assertIn("B2_1", sup.committed_p3)

        # P3 all-red (phase 8): B2_1 inside :J2_4_0 -> holds!
        m.phase = J2_P3_ALLRED_IDX
        m.lane_vehs["R13_J1_J2_0"] = []
        m.lane_vehs[":J2_4_0"] = ["B2_1"]
        sup.step(11.0)
        self.assertEqual(sup.step(12.0), "S3_CLEARANCE_HOLD")
        self.assertEqual(m.phase, J2_P3_ALLRED_IDX)

        # B2_1 exits onto R05_J2_J5_0 with rear >= 3.0m -> releases to P1 (phase 0)
        m.lane_vehs[":J2_4_0"] = []
        m.lane_vehs["R05_J2_J5_0"] = ["B2_1"]
        m.veh_pos["B2_1"] = 16.0
        self.assertEqual(sup.step(13.0), "RELEASED_P1")
        self.assertEqual(m.phase, J2_P1_GREEN_IDX)
        self.assertEqual(sup.p3_releases, 1)

    def test_13_variable_bus_lengths_and_conservative_fallback(self) -> None:
        # 18m articulated bus at pos=19.0 -> rear = 1.0m < 3.0m -> MUST hold
        m, sup = self._make()
        m.veh_types["B3_ARTIC"] = "smart_bus"
        m.veh_len["B3_ARTIC"] = 18.0
        m.phase = J2_P1_ALLRED_IDX
        m.lane_vehs["R05_J2_J5_0"] = ["B3_ARTIC"]
        m.veh_pos["B3_ARTIC"] = 19.0
        sup.step(1.0)
        sup.step(2.0)
        self.assertEqual(sup.step(3.0), "S3_CLEARANCE_HOLD")
        m.veh_pos["B3_ARTIC"] = 21.5  # rear = 3.5m >= 3.0m
        self.assertEqual(sup.step(4.0), "RELEASED_P2")

        # Unavailable length -> falls back conservatively to 18.0m
        m2, sup2 = self._make()
        m2.veh_types["B3_UNK"] = "smart_bus"
        m2.fail_get_len.add("B3_UNK")
        m2.phase = J2_P1_ALLRED_IDX
        m2.lane_vehs["R05_J2_J5_0"] = ["B3_UNK"]
        m2.veh_pos["B3_UNK"] = 17.0  # would pass for 12m, but fails conservative 18m fallback!
        sup2.step(1.0)
        sup2.step(2.0)
        self.assertEqual(sup2.step(3.0), "S3_CLEARANCE_HOLD")
        m2.veh_pos["B3_UNK"] = CONSERVATIVE_BUS_LENGTH_M + 3.5
        self.assertEqual(sup2.step(4.0), "RELEASED_P2")

    def test_14_f1_stale_commitment_pruned_only_when_positively_cleared(self) -> None:
        # Case A (P1): B3_1 commits in green, positively clears R05_J2_J5_0 during yellow,
        # then exits R05_J2_J5_0 completely before all-red -> pruned cleanly, no deadlock!
        m, sup = self._make()
        m.veh_types["B3_1"] = "smart_bus"
        m.veh_len["B3_1"] = 12.0
        m.phase = J2_P1_GREEN_IDX
        m.det_n["det_J2_app_R14"] = 1
        m.det_ids["det_J2_app_R14"] = ["B3_1"]
        sup.step(1.0)
        self.assertIn("B3_1", sup.committed_p1)

        # Still short of 3.0m rear clearance during yellow (pos=14 -> rear=2.0m) -> MUST NOT prune
        m.phase = J2_P1_YELLOW_IDX
        m.det_n["det_J2_app_R14"] = 0
        m.det_ids["det_J2_app_R14"] = []
        m.lane_vehs["R05_J2_J5_0"] = ["B3_1"]
        m.veh_pos["B3_1"] = 14.0
        sup.step(2.0)
        self.assertIn("B3_1", sup.committed_p1)

        # Positively observed at pos=16.0 (rear=4.0m >= 3.0m) during yellow -> pruned!
        m.veh_pos["B3_1"] = 16.0
        sup.step(3.0)
        self.assertNotIn("B3_1", sup.committed_p1)

        # Leaves R05_J2_J5_0 before all-red begins -> all-red releases cleanly without deadlock
        m.lane_vehs["R05_J2_J5_0"] = []
        m.phase = J2_P1_ALLRED_IDX
        sup.step(4.0)
        sup.step(5.0)
        self.assertEqual(sup.step(6.0), "RELEASED_P2")
        self.assertEqual(m.phase, J2_P2_GREEN_IDX)

        # Case B (P3): B2_1 commits in P3 green, positively clears R05_J2_J5_0 during P3 yellow,
        # then leaves before P3 all-red -> releases cleanly to P1!
        m2, sup2 = self._make()
        m2.veh_types["B2_1"] = "smart_bus"
        m2.veh_len["B2_1"] = 12.0
        m2.phase = J2_P3_GREEN_IDX
        m2.lane_vehs["R13_J1_J2_0"] = ["B2_1"]
        m2.veh_pos["B2_1"] = 320.0
        sup2.step(1.0)
        self.assertIn("B2_1", sup2.committed_p3)
        m2.phase = J2_P3_YELLOW_IDX
        m2.lane_vehs["R13_J1_J2_0"] = []
        m2.lane_vehs["R05_J2_J5_0"] = ["B2_1"]
        m2.veh_pos["B2_1"] = 18.0  # rear = 6.0m >= 3.0m
        sup2.step(2.0)
        self.assertNotIn("B2_1", sup2.committed_p3)
        m2.lane_vehs["R05_J2_J5_0"] = []
        m2.phase = J2_P3_ALLRED_IDX
        sup2.step(3.0)
        self.assertEqual(sup2.step(4.0), "RELEASED_P1")
        self.assertEqual(m2.phase, J2_P1_GREEN_IDX)

    def test_15_f2_ryg_mismatch_during_safe_hold_allred(self) -> None:
        m, sup = self._make()
        m.phase = J2_P1_ALLRED_IDX
        # Inject dangerous RYG showing green while phase index claims all-red
        m.override_ryg = "GGrrrr"
        st = sup.step(1.0)
        self.assertEqual(st, "S5_TRACI_FAULT_HOLD")
        self.assertGreater(sup.traci_verify_faults, 0)
        self.assertEqual(sup.clean_releases, 0)
        self.assertEqual(m.phase, J2_P1_ALLRED_IDX)

    def test_16_f2_mid_step_get_type_traci_exception(self) -> None:
        m, sup = self._make()
        m.veh_types["B3_1"] = "smart_bus"
        m.phase = J2_P1_ALLRED_IDX
        m.lane_vehs["R05_J2_J5_0"] = ["B3_1"]
        m.veh_pos["B3_1"] = 25.0
        # Inject mid-step TraCIException on getTypeID
        m.fail_get_type.add("B3_1")
        sup.step(1.0)
        sup.step(2.0)
        st = sup.step(3.0)
        self.assertEqual(st, "S4_SENSOR_FAULT_HOLD")
        self.assertGreater(sup.traci_read_faults, 0)
        self.assertEqual(m.phase, J2_P1_ALLRED_IDX)
        self.assertEqual(sup.clean_releases, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
