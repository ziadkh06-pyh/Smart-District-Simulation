"""Focused integration unit tests for Stage P2.2 sumo_live_worker passenger integration.

Does NOT launch SUMO/TraCI. Uses lightweight fake TraCI connections and temp XML files.
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

PROJECT_DIR = Path(__file__).resolve().parents[1]
VIEWER_DIR = PROJECT_DIR / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
if str(VIEWER_DIR) not in sys.path:
    sys.path.insert(0, str(VIEWER_DIR))

from sumo_live_worker import (
    SumoLiveController,
    build_sumo_command,
    collect_passenger_observation,
    extract_live_snapshot,
    validate_passenger_route_xml,
    _SimCounters,
)
from sumo_passenger_demand import (
    DEFAULT_PASSENGER_COUNT,
    generate_passenger_route_xml,
    is_passenger_demand_compatible,
)
from sumo_passenger_tracker import PassengerTracker


class _FakeConn:
    def __init__(
        self,
        *,
        with_person_id_list: bool = True,
        fail_busstop: bool = False,
        bus_occ: int = 1,
        bus_pids: tuple[str, ...] = ("p2",),
        waiting_bs01: tuple[str, ...] = ("p1",),
        departed: tuple[str, ...] = ("p1", "p2"),
        arrived: tuple[str, ...] = (),
        active: tuple[str, ...] = ("p1", "p2"),
    ) -> None:
        self._fail_busstop = fail_busstop
        self.vehicle = SimpleNamespace(
            getIDList=lambda: ["car_1", "B1_1"],
            getTypeID=lambda vid: "smart_bus" if vid.startswith("B") else "private_car",
            getPosition=lambda vid: (100.0, 200.0),
            getAngle=lambda vid: 90.0,
            getSpeed=lambda vid: 8.5,
            getWaitingTime=lambda vid: 0.0,
            getPersonNumber=lambda vid: bus_occ,
        )
        if with_person_id_list:
            self.vehicle.getPersonIDList = lambda vid: list(bus_pids)

        self.trafficlight = SimpleNamespace(
            getRedYellowGreenState=lambda tid: "GGG",
            getPhase=lambda tid: 0,
        )
        self.simulation = SimpleNamespace(
            getDepartedNumber=lambda: 0,
            getArrivedNumber=lambda: 0,
            getStartingTeleportNumber=lambda: 0,
            getCollidingVehiclesNumber=lambda: 0,
            getDepartedPersonIDList=lambda: list(departed),
            getArrivedPersonIDList=lambda: list(arrived),
        )
        self.person = SimpleNamespace(getIDList=lambda: list(active))

        def _bs_pids(sid: str) -> list[str]:
            if self._fail_busstop:
                raise RuntimeError("simulated busstop TraCI error")
            return list(waiting_bs01) if sid == "BS01" else []

        self.busstop = SimpleNamespace(getPersonIDs=_bs_pids)


class Level5PassengerWorkerIntegrationTests(unittest.TestCase):
    def test_disabled_mode_preserves_vehicle_only_command_and_snapshot(self) -> None:
        cmd = build_sumo_command(scenario="S1", seed=42, end_s=60)
        self.assertNotIn("--pedestrian.model", cmd)
        rf = cmd[cmd.index("--route-files") + 1]
        self.assertEqual(len(rf.split(",")), 2)

        conn = _FakeConn()
        snap = extract_live_snapshot(10.0, conn, SimpleNamespace(fsm_state="S0_NORMAL_CYCLE"))
        self.assertIsNone(snap.passengers)
        self.assertIsNone(snap.passenger_error)
        self.assertEqual(snap.active_cars, 1)
        self.assertEqual(snap.active_buses, 1)

    def test_vehicle_class_departure_and_arrival_counters_use_actual_ids(self) -> None:
        conn = _FakeConn()
        conn.simulation.getDepartedIDList = lambda: ["car_2", "B1_1"]
        conn.simulation.getArrivedIDList = lambda: ["car_3", "B2_2"]
        counters = _SimCounters()
        snap = extract_live_snapshot(
            10.0,
            conn,
            SimpleNamespace(fsm_state="S0_NORMAL_CYCLE"),
            counters=counters,
        )
        self.assertEqual(snap.car_departures, 1)
        self.assertEqual(snap.bus_departures, 1)
        self.assertEqual(snap.car_arrivals, 1)
        self.assertEqual(snap.bus_arrivals, 1)

    def test_enabled_mode_validates_missing_and_invalid_passenger_xml(self) -> None:
        with self.assertRaises(ValueError):
            build_sumo_command(scenario="S1", enable_passengers=True, passenger_route_xml=None)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            missing = tdir / "does_not_exist.rou.xml"
            with self.assertRaises(FileNotFoundError):
                validate_passenger_route_xml(missing)

            empty_routes = tdir / "empty.rou.xml"
            empty_routes.write_text("<routes></routes>", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_passenger_route_xml(empty_routes)

            bad_xml = tdir / "bad.rou.xml"
            bad_xml.write_text("<routes><person", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_passenger_route_xml(bad_xml)

            valid = tdir / "valid.rou.xml"
            valid.write_text('<routes><person id="p1" depart="1.0"><walk edges="E1"/></person></routes>', encoding="utf-8")
            cmd = build_sumo_command(scenario="S1", enable_passengers=True, passenger_route_xml=valid)
            self.assertIn("--pedestrian.model", cmd)
            self.assertEqual(cmd[cmd.index("--pedestrian.model") + 1], "nonInteracting")
            self.assertIn(str(valid), cmd[cmd.index("--route-files") + 1])
            with tempfile.TemporaryDirectory() as run_tmp:
                run_cmd = build_sumo_command(
                    scenario="S1",
                    end_s=900,
                    run_dir=Path(run_tmp),
                    enable_passengers=True,
                    passenger_route_xml=valid,
                )
                self.assertIn("--personinfo-output", run_cmd)
                self.assertEqual(
                    run_cmd[run_cmd.index("--personinfo-output") + 1],
                    str(Path(run_tmp) / "personinfo.xml"),
                )

            off_cmd = build_sumo_command(scenario="S1", end_s=900, enable_passengers=False)
            off_routes = off_cmd[off_cmd.index("--route-files") + 1].split(",")
            self.assertEqual(len(off_routes), 2)
            self.assertNotIn("--personinfo-output", off_cmd)

            # Controller start() also fails fast on missing XML before spawning thread
            ctrl = SumoLiveController(scenario="S1", enable_passengers=True, passenger_route_xml=missing)
            with self.assertRaises(FileNotFoundError):
                ctrl.start()
            self.assertFalse(ctrl.is_running)

    def test_enabled_snapshot_publication_with_verified_person_ids(self) -> None:
        tracker = PassengerTracker()
        conn = _FakeConn(with_person_id_list=True)
        snap = extract_live_snapshot(
            15.0,
            conn,
            SimpleNamespace(fsm_state="S0_NORMAL_CYCLE"),
            passenger_tracker=tracker,
            stop_ids=("BS01", "BS02"),
        )
        self.assertIsNotNone(snap.passengers)
        assert snap.passengers is not None
        self.assertIsNone(snap.passenger_error)
        self.assertEqual(snap.passengers.waiting_pax, 1)
        self.assertEqual(snap.passengers.onboard_pax, 1)
        self.assertEqual(snap.passengers.known_onboard_pax, 1)
        self.assertEqual(snap.passengers.unknown_onboard_pax, 0)
        self.assertEqual(snap.passengers.walking_pax, 0)
        self.assertTrue(snap.passengers.reconciliation_complete)

    def test_unsupported_getPersonIDList_falls_back_to_aggregate_occupancy(self) -> None:
        tracker = PassengerTracker()
        conn = _FakeConn(with_person_id_list=False, bus_occ=1)
        snap = extract_live_snapshot(
            15.0,
            conn,
            SimpleNamespace(fsm_state="S0_NORMAL_CYCLE"),
            passenger_tracker=tracker,
            stop_ids=("BS01",),
        )
        self.assertIsNotNone(snap.passengers)
        assert snap.passengers is not None
        self.assertIsNone(snap.passenger_error)
        self.assertEqual(snap.passengers.onboard_pax, 1)
        self.assertEqual(snap.passengers.known_onboard_pax, 0)
        self.assertEqual(snap.passengers.unknown_onboard_pax, 1)
        self.assertTrue(snap.passengers.reconciliation_complete)

    def test_passenger_query_failure_is_isolated_and_preserves_vehicles(self) -> None:
        tracker = PassengerTracker()
        conn = _FakeConn(fail_busstop=True)
        snap = extract_live_snapshot(
            20.0,
            conn,
            SimpleNamespace(fsm_state="S0_NORMAL_CYCLE"),
            passenger_tracker=tracker,
            stop_ids=("BS01",),
        )
        # Vehicle telemetry stays intact!
        self.assertEqual(snap.active_cars, 1)
        self.assertEqual(snap.active_buses, 1)
        # Error recorded & unavailable waiting channel stays None (never fake 0)
        self.assertIsNotNone(snap.passenger_error)
        self.assertIn("busstop.getPersonIDs", snap.passenger_error or "")
        self.assertIsNotNone(snap.passengers)
        assert snap.passengers is not None
        self.assertIsNone(snap.passengers.waiting_pax)
        self.assertFalse(snap.passengers.reconciliation_complete)

    def test_tracker_exception_is_isolated_without_crashing_snapshot(self) -> None:
        class _BrokenTracker:
            def update(self, _obs):
                raise RuntimeError("boom")

        conn = _FakeConn()
        snap = extract_live_snapshot(
            25.0,
            conn,
            SimpleNamespace(fsm_state="S0_NORMAL_CYCLE"),
            passenger_tracker=_BrokenTracker(),  # type: ignore[arg-type]
            stop_ids=("BS01",),
        )
        self.assertEqual(snap.active_cars, 1)
        self.assertIsNone(snap.passengers)
        self.assertIn("passenger_tracker_error:boom", snap.passenger_error or "")

    def test_clean_shutdown_finalizes_unfinished_passengers_without_fabricating_completion(self) -> None:
        tracker = PassengerTracker()
        conn = _FakeConn(departed=("p1", "p2"), arrived=(), active=("p1", "p2"), waiting_bs01=("p1",), bus_occ=1)
        extract_live_snapshot(
            30.0,
            conn,
            SimpleNamespace(fsm_state="S0_NORMAL_CYCLE"),
            passenger_tracker=tracker,
            stop_ids=("BS01",),
        )
        summary = tracker.finalize()
        self.assertEqual(summary.completed_total, 0)
        self.assertEqual(summary.still_waiting_at_end, 1)
        self.assertEqual(summary.still_onboard_at_end, 1)
        self.assertEqual(summary.still_walking_at_end, 0)
        self.assertTrue(summary.reconciliation_complete)

    def test_deterministic_demand_generation_and_configurable_count(self) -> None:
        from network_profiles import get_network_profile

        prof = get_network_profile("j2_accepted_v5")
        with tempfile.TemporaryDirectory() as td:
            p1, meta1 = generate_passenger_route_xml(
                prof, output_path=Path(td) / "a.rou.xml", passenger_count=DEFAULT_PASSENGER_COUNT, seed=42, scenario="S1"
            )
            p2, meta2 = generate_passenger_route_xml(
                prof, output_path=Path(td) / "b.rou.xml", passenger_count=DEFAULT_PASSENGER_COUNT, seed=42, scenario="S1"
            )
            self.assertEqual(p1.read_text(encoding="utf-8"), p2.read_text(encoding="utf-8"))
            self.assertEqual(meta1["total_passengers"], 100)
            self.assertEqual(meta2["by_line"], {"B1": 40, "B2": 40, "B3": 20})

            p3, meta3 = generate_passenger_route_xml(
                prof, output_path=Path(td) / "c.rou.xml", passenger_count=25, seed=42, scenario="S1"
            )
            self.assertTrue(p3.is_file())
            self.assertEqual(meta3["total_passengers"], 25)
            self.assertEqual(sum(meta3["by_line"].values()), 25)

    def test_unsupported_scenario_and_invalid_count_fail_before_sumo(self) -> None:
        from network_profiles import get_network_profile

        prof = get_network_profile("j2_accepted_v5")
        ok, msg = is_passenger_demand_compatible(prof, "S99")
        self.assertFalse(ok)
        self.assertIn("Unsupported scenario", msg)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                generate_passenger_route_xml(
                    prof, output_path=Path(td) / "bad.rou.xml", passenger_count=10, seed=42, scenario="S99"
                )
            with self.assertRaises(ValueError):
                generate_passenger_route_xml(
                    prof, output_path=Path(td) / "zero.rou.xml", passenger_count=0, seed=42, scenario="S1"
                )


if __name__ == "__main__":
    unittest.main()
