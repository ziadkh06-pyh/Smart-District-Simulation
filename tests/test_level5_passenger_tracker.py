"""Unit tests for Stage P2.1 standalone Level 5 PassengerTracker & personinfo parser.

Runs completely without SUMO, TraCI, or Tkinter.
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_DIR = Path(__file__).resolve().parents[1]
VIEWER_DIR = PROJECT_DIR / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
if str(VIEWER_DIR) not in sys.path:
    sys.path.insert(0, str(VIEWER_DIR))

from sumo_passenger_tracker import (
    PassengerState,
    PassengerStepObservation,
    PassengerTracker,
    parse_personinfo_xml,
)


P1_SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<tripinfos>
    <personinfo id="pax_B1_001" depart="8.00" type="DEFAULT_PEDTYPE" speedFactor="1.07" duration="216.00" waitingTime="135.00" timeLoss="19.87" traveltime="81.00">
        <walk depart="8.00" departPos="17.00" arrival="26.00" arrivalPos="42.50" duration="18.00" routeLength="25.50" timeLoss="0.88" maxSpeed="1.49" waitingTime="0.00"/>
        <ride waitingTime="135.00" vehicle="B1_1" depart="161.00" arrival="211.00" arrivalPos="165.00" duration="50.00" routeLength="327.95" timeLoss="18.09"/>
        <walk depart="211.00" departPos="165.00" arrival="224.00" arrivalPos="183.00" duration="13.00" routeLength="18.00" timeLoss="0.91" maxSpeed="1.49" waitingTime="0.00"/>
    </personinfo>
    <personinfo id="pax_B1_011" depart="153.00" type="DEFAULT_PEDTYPE" speedFactor="1.07" duration="134.00" waitingTime="65.00" timeLoss="4.20" traveltime="69.00">
        <walk depart="153.00" departPos="132.00" arrival="171.00" arrivalPos="157.50" duration="18.00" routeLength="25.50" timeLoss="0.78" maxSpeed="1.48" waitingTime="0.00"/>
        <ride waitingTime="65.00" vehicle="B1_1" depart="236.00" arrival="274.00" arrivalPos="220.00" duration="38.00" routeLength="373.23" timeLoss="2.57"/>
        <walk depart="274.00" departPos="220.00" arrival="287.00" arrivalPos="238.00" duration="13.00" routeLength="18.00" timeLoss="0.85" maxSpeed="1.48" waitingTime="0.00"/>
    </personinfo>
</tripinfos>
"""


class PassengerTrackerTests(unittest.TestCase):
    def test_01_02_departure_and_walking_observation(self) -> None:
        tr = PassengerTracker()
        snap = tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1", "p2"),
                arrived_person_ids=(),
                active_person_ids=("p1", "p2"),
                waiting_by_stop={"BS01": ()},
                bus_occupancy_counts={"B1_1": 0},
                walking_person_ids=("p1", "p2"),
            )
        )
        self.assertEqual(snap.departed_total, 2)
        self.assertEqual(snap.walking_pax, 2)
        self.assertEqual(snap.waiting_pax, 0)
        self.assertEqual(snap.onboard_pax, 0)
        self.assertEqual(snap.completed_total, 0)
        self.assertTrue(snap.reconciliation_complete)
        self.assertEqual(tr.records["p1"].state, PassengerState.WALKING_TO_STOP)

    def test_03_04_05_stop_arrival_waiting_updates_and_leaving_queue_without_inventing_boarding(self) -> None:
        tr = PassengerTracker()
        tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1",),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ()},
                bus_occupancy_counts={"B1_1": 0},
            )
        )
        s2 = tr.update(
            PassengerStepObservation(
                sim_time_s=25.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ("p1",)},
                bus_occupancy_counts={"B1_1": 0},
            )
        )
        self.assertEqual(s2.waiting_pax, 1)
        self.assertEqual(s2.waiting_by_stop, {"BS01": 1})
        self.assertEqual(tr.records["p1"].state, PassengerState.WAITING_AT_STOP)
        self.assertEqual(tr.records["p1"].wait_start_time_s, 25.0)

        # Passenger leaves queue while aggregate bus occupancy increases to 1 (no individual IDs supplied)
        s3 = tr.update(
            PassengerStepObservation(
                sim_time_s=60.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ()},
                bus_occupancy_counts={"B1_1": 1},
            )
        )
        self.assertEqual(s3.waiting_pax, 0)
        self.assertEqual(s3.onboard_pax, 1)
        self.assertEqual(s3.known_onboard_pax, 0)
        self.assertEqual(s3.unknown_onboard_pax, 1)
        self.assertEqual(s3.walking_pax, 0)
        self.assertTrue(s3.reconciliation_complete)
        # Critical rule: MUST NOT invent individual bus_id or boarding_time_s!
        self.assertEqual(tr.records["p1"].state, PassengerState.UNKNOWN)
        self.assertIsNone(tr.records["p1"].bus_id)
        self.assertIsNone(tr.records["p1"].boarding_time_s)

    def test_06_07_08_09_verified_individual_boarding_alighting_and_completion(self) -> None:
        tr = PassengerTracker()
        tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1",),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ()},
                onboard_by_bus={"B1_1": ()},
            )
        )
        tr.update(
            PassengerStepObservation(
                sim_time_s=20.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ("p1",)},
                onboard_by_bus={"B1_1": ()},
            )
        )
        # Authoritative individual boarding at t=50s
        s_board = tr.update(
            PassengerStepObservation(
                sim_time_s=50.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ()},
                onboard_by_bus={"B1_1": ("p1",)},
                bus_occupancy_counts={"B1_1": 1},
            )
        )
        self.assertEqual(s_board.onboard_pax, 1)
        self.assertEqual(s_board.known_onboard_pax, 1)
        self.assertEqual(s_board.unknown_onboard_pax, 0)
        self.assertEqual(tr.records["p1"].state, PassengerState.ONBOARD_BUS)
        self.assertEqual(tr.records["p1"].bus_id, "B1_1")
        self.assertEqual(tr.records["p1"].boarding_time_s, 50.0)
        self.assertEqual(tr.records["p1"].verified_wait_duration_s, 30.0)

        # Authoritative individual alighting at t=110s -> WALKING_EGRESS
        s_alight = tr.update(
            PassengerStepObservation(
                sim_time_s=110.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ()},
                onboard_by_bus={"B1_1": ()},
                bus_occupancy_counts={"B1_1": 0},
            )
        )
        self.assertEqual(s_alight.onboard_pax, 0)
        self.assertEqual(s_alight.walking_pax, 1)
        self.assertEqual(tr.records["p1"].state, PassengerState.WALKING_EGRESS)
        self.assertEqual(tr.records["p1"].alighting_time_s, 110.0)

        # Authoritative arrival/completion at t=125s
        s_done = tr.update(
            PassengerStepObservation(
                sim_time_s=125.0,
                departed_person_ids=(),
                arrived_person_ids=("p1",),
                active_person_ids=(),
                waiting_by_stop={"BS01": ()},
                onboard_by_bus={"B1_1": ()},
                bus_occupancy_counts={"B1_1": 0},
            )
        )
        self.assertEqual(s_done.completed_total, 1)
        self.assertEqual(s_done.active_pax, 0)
        self.assertEqual(s_done.completed_avg_journey_s, 115.0)  # 125 - 10
        self.assertEqual(s_done.completed_avg_wait_s, 30.0)      # 50 - 20
        self.assertTrue(s_done.reconciliation_complete)

    def test_10_explicit_failed_and_silent_disappearance(self) -> None:
        tr = PassengerTracker()
        tr.update(
            PassengerStepObservation(
                sim_time_s=5.0,
                departed_person_ids=("p1", "p2"),
                arrived_person_ids=(),
                active_person_ids=("p1", "p2"),
                waiting_by_stop={"BS01": ()},
                bus_occupancy_counts={},
            )
        )
        snap = tr.update(
            PassengerStepObservation(
                sim_time_s=15.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=(),
                waiting_by_stop={"BS01": ()},
                bus_occupancy_counts={},
                failed_removed_events={"p1": "route_error"},
            )
        )
        self.assertEqual(snap.failed_removed_total, 2)
        self.assertEqual(snap.completed_total, 0)
        self.assertEqual(tr.records["p1"].failure_reason, "route_error")
        self.assertEqual(tr.records["p2"].failure_reason, "disappeared_without_arrival")
        self.assertTrue(snap.reconciliation_complete)

    def test_11_12_13_shutdown_finalization_preserves_waiting_walking_and_aggregate_onboard(self) -> None:
        tr = PassengerTracker()
        tr.update(
            PassengerStepObservation(
                sim_time_s=100.0,
                departed_person_ids=("p1", "p2", "p3"),
                arrived_person_ids=(),
                active_person_ids=("p1", "p2", "p3"),
                waiting_by_stop={"BS01": ("p1",)},
                bus_occupancy_counts={"B1_1": 1},  # aggregate onboard without ID
            )
        )
        summary = tr.finalize()
        self.assertEqual(summary.departed_total, 3)
        self.assertEqual(summary.completed_total, 0)
        self.assertEqual(summary.still_waiting_at_end, 1)
        self.assertEqual(summary.still_onboard_at_end, 1)
        self.assertEqual(summary.still_walking_at_end, 1)
        self.assertTrue(summary.reconciliation_complete)

    def test_14_15_16_no_double_counting_and_duplicate_events(self) -> None:
        tr = PassengerTracker()
        s1 = tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1", "p1", "p2"),
                arrived_person_ids=(),
                active_person_ids=("p1", "p2"),
                # p1 appears in both waiting and onboard on transition tick + aggregate occupancy=2
                waiting_by_stop={"BS01": ("p1",)},
                onboard_by_bus={"B1_1": ("p1",)},
                bus_occupancy_counts={"B1_1": 2},
            )
        )
        self.assertEqual(s1.departed_total, 2)
        self.assertEqual(s1.waiting_pax, 0)  # onboard took precedence -> no double count
        self.assertEqual(s1.known_onboard_pax, 1)
        self.assertEqual(s1.unknown_onboard_pax, 1)
        self.assertEqual(s1.onboard_pax, 2)  # NOT 3!
        self.assertTrue(any("duplicate_departure:p1" in n for n in s1.data_quality_notes))

        # Duplicate arrival
        s2 = tr.update(
            PassengerStepObservation(
                sim_time_s=30.0,
                departed_person_ids=(),
                arrived_person_ids=("p1", "p1"),
                active_person_ids=("p2",),
                waiting_by_stop={},
                bus_occupancy_counts={"B1_1": 1},
            )
        )
        self.assertEqual(s2.completed_total, 1)
        self.assertTrue(any("duplicate_arrival:p1" in n for n in s2.data_quality_notes))

    def test_17_18_19_20_21_out_of_order_missing_unknown_vs_zero_and_incomplete_reconciliation(self) -> None:
        tr = PassengerTracker()
        # Missing observations -> None (NOT 0!) and reconciliation_complete=False
        s_missing = tr.update(PassengerStepObservation(sim_time_s=10.0))
        self.assertIsNone(s_missing.departed_total)
        self.assertIsNone(s_missing.waiting_pax)
        self.assertIsNone(s_missing.onboard_pax)
        self.assertIsNone(s_missing.walking_pax)
        self.assertFalse(s_missing.reconciliation_complete)

        # Known zero observations -> 0 (NOT None!) and reconciliation_complete=True
        s_zero = tr.update(
            PassengerStepObservation(
                sim_time_s=20.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=(),
                waiting_by_stop={"BS01": ()},
                bus_occupancy_counts={"B1_1": 0},
            )
        )
        self.assertEqual(s_zero.departed_total, 0)
        self.assertEqual(s_zero.waiting_pax, 0)
        self.assertEqual(s_zero.onboard_pax, 0)
        self.assertEqual(s_zero.walking_pax, 0)
        self.assertTrue(s_zero.reconciliation_complete)

        # Out-of-order timestamp (t=15 < 20)
        s_ooo = tr.update(PassengerStepObservation(sim_time_s=15.0, departed_person_ids=("p_bad",)))
        self.assertFalse(s_ooo.reconciliation_complete)
        self.assertTrue(any("out_of_order_timestamp" in n for n in s_ooo.data_quality_notes))
        self.assertNotIn("p_bad", tr.records)

        # Out-of-order arrival without prior departure -> completed_avg_journey_s MUST stay None
        s_arr = tr.update(
            PassengerStepObservation(
                sim_time_s=25.0,
                departed_person_ids=(),
                arrived_person_ids=("p_ghost",),
                active_person_ids=(),
                waiting_by_stop={},
                bus_occupancy_counts={},
            )
        )
        self.assertEqual(s_arr.completed_total, 1)
        self.assertIsNone(s_arr.completed_avg_journey_s)
        self.assertFalse(s_arr.reconciliation_complete)

    def test_22_23_live_waiting_time_and_journey_time(self) -> None:
        tr = PassengerTracker()
        tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1", "p2"),
                arrived_person_ids=(),
                active_person_ids=("p1", "p2"),
                waiting_by_stop={"BS01": ("p1",)},
                bus_occupancy_counts={},
            )
        )
        s2 = tr.update(
            PassengerStepObservation(
                sim_time_s=40.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1", "p2"),
                waiting_by_stop={"BS01": ("p1", "p2")},
                bus_occupancy_counts={},
            )
        )
        # p1 waited 30s (40-10), p2 waited 0s (40-40) -> avg=15.0, max=30.0
        self.assertEqual(s2.live_avg_wait_s, 15.0)
        self.assertEqual(s2.live_max_wait_s, 30.0)

    def test_24_25_26_27_personinfo_xml_parser(self) -> None:
        # 24. Valid P1 sample
        res = parse_personinfo_xml(P1_SAMPLE_XML)
        self.assertEqual(len(res.records), 2)
        self.assertEqual(res.incomplete_count, 0)
        self.assertEqual(res.duplicate_ids, ())
        self.assertEqual(res.parse_errors, ())
        r0 = res.records[0]
        self.assertEqual(r0.person_id, "pax_B1_001")
        self.assertEqual(r0.depart_s, 8.0)
        self.assertEqual(r0.arrival_s, 224.0)
        self.assertEqual(r0.duration_s, 216.0)
        self.assertEqual(r0.waiting_time_s, 135.0)
        self.assertEqual(len(r0.walk_stages), 2)
        self.assertEqual(len(r0.ride_stages), 1)
        self.assertEqual(r0.ride_stages[0].vehicle_id, "B1_1")
        self.assertTrue(r0.completed)

        # 25. Missing optional fields & incomplete journey (vehicle="NULL")
        inc_xml = """<tripinfos>
            <personinfo id="p_inc" depart="10.00">
                <ride waitingTime="50.00" vehicle="NULL" depart="-1" arrival="-1" duration="-1"/>
            </personinfo>
        </tripinfos>"""
        res_inc = parse_personinfo_xml(inc_xml)
        self.assertEqual(len(res_inc.records), 1)
        self.assertFalse(res_inc.records[0].completed)
        self.assertEqual(res_inc.incomplete_count, 1)
        self.assertIsNone(res_inc.records[0].arrival_s)
        self.assertIsNone(res_inc.records[0].duration_s)

        # 26. Malformed / truncated / empty XML
        self.assertTrue(parse_personinfo_xml("").parse_errors)
        self.assertTrue(parse_personinfo_xml("<tripinfos><personinfo id='x'").parse_errors)

        # 27. Duplicate personinfo records
        dup_xml = """<tripinfos>
            <personinfo id="p_dup" depart="1.0" duration="10.0"><walk depart="1.0" arrival="11.0" duration="10.0"/></personinfo>
            <personinfo id="p_dup" depart="1.0" duration="10.0"><walk depart="1.0" arrival="11.0" duration="10.0"/></personinfo>
        </tripinfos>"""
        res_dup = parse_personinfo_xml(dup_xml)
        self.assertEqual(len(res_dup.records), 1)
        self.assertEqual(res_dup.duplicate_ids, ("p_dup",))

    def test_28_parameterized_scale_100_500_1000_conservation(self) -> None:
        for n in (100, 500, 1000):
            with self.subTest(n=n):
                tr = PassengerTracker()
                all_ids = tuple(f"pax_{i:04d}" for i in range(n))
                # Step 1: all depart & walk
                s1 = tr.update(
                    PassengerStepObservation(
                        sim_time_s=1.0,
                        departed_person_ids=all_ids,
                        arrived_person_ids=(),
                        active_person_ids=all_ids,
                        waiting_by_stop={f"BS{k:02d}": () for k in range(1, 24)},
                        bus_occupancy_counts={"B1_1": 0, "B2_1": 0, "B3_1": 0},
                    )
                )
                self.assertTrue(s1.reconciliation_complete)
                self.assertEqual(s1.walking_pax, n)

                # Step 2: 50% waiting across 23 stops, 30% onboard (aggregate), 20% walking
                n_wait = n // 2
                n_board = int(n * 0.3)
                wait_map: dict[str, list[str]] = {f"BS{k:02d}": [] for k in range(1, 24)}
                for idx in range(n_wait):
                    wait_map[f"BS{(idx % 23) + 1:02d}"].append(all_ids[idx])
                s2 = tr.update(
                    PassengerStepObservation(
                        sim_time_s=20.0,
                        departed_person_ids=(),
                        arrived_person_ids=(),
                        active_person_ids=all_ids,
                        waiting_by_stop={k: tuple(v) for k, v in wait_map.items()},
                        bus_occupancy_counts={
                            "B1_1": n_board // 3,
                            "B2_1": n_board // 3,
                            "B3_1": n_board - 2 * (n_board // 3),
                        },
                    )
                )
                self.assertTrue(s2.reconciliation_complete)
                self.assertEqual(s2.waiting_pax, n_wait)
                self.assertEqual(s2.onboard_pax, n_board)
                self.assertEqual(s2.walking_pax, n - n_wait - n_board)

                # Step 3: 40% complete
                n_done = int(n * 0.4)
                done_ids = all_ids[:n_done]
                rem_ids = all_ids[n_done:]
                s3 = tr.update(
                    PassengerStepObservation(
                        sim_time_s=120.0,
                        departed_person_ids=(),
                        arrived_person_ids=done_ids,
                        active_person_ids=rem_ids,
                        waiting_by_stop={f"BS{k:02d}": () for k in range(1, 24)},
                        bus_occupancy_counts={"B1_1": 0, "B2_1": 0, "B3_1": 0},
                    )
                )
                self.assertTrue(s3.reconciliation_complete)
                self.assertEqual(s3.completed_total, n_done)
                self.assertEqual(s3.walking_pax, len(rem_ids))

    def test_29_complete_step_followed_by_missing_departure_or_arrival_channel(self) -> None:
        tr = PassengerTracker()
        s1 = tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1",),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ()},
                bus_occupancy_counts={"B1_1": 0},
            )
        )
        self.assertTrue(s1.reconciliation_complete)

        # Step 2: departed_person_ids unavailable (None)
        s2 = tr.update(
            PassengerStepObservation(
                sim_time_s=20.0,
                departed_person_ids=None,
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ("p1",)},
                bus_occupancy_counts={"B1_1": 0},
            )
        )
        self.assertFalse(s2.reconciliation_complete)

        # Step 3: arrived_person_ids unavailable (None)
        s3 = tr.update(
            PassengerStepObservation(
                sim_time_s=30.0,
                departed_person_ids=(),
                arrived_person_ids=None,
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ("p1",)},
                bus_occupancy_counts={"B1_1": 0},
            )
        )
        self.assertFalse(s3.reconciliation_complete)

    def test_stop_queue_and_per_bus_maps_sum_to_their_category_totals(self) -> None:
        tr = PassengerTracker()
        snap = tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1", "p2", "p3", "p4", "p5", "p6"),
                arrived_person_ids=(),
                active_person_ids=("p1", "p2", "p3", "p4", "p5", "p6"),
                waiting_by_stop={"BS01": ("p1", "p2"), "BS03": ("p3",)},
                onboard_by_bus={"B1_1": ("p4", "p5"), "B2_1": ("p6",)},
                bus_occupancy_counts={"B1_1": 2, "B2_1": 1},
            )
        )
        self.assertEqual(sum(snap.waiting_by_stop.values()), snap.waiting_pax)
        self.assertEqual(sum(snap.onboard_by_bus.values()), snap.onboard_pax)
        self.assertEqual(snap.waiting_pax, 3)
        self.assertEqual(snap.onboard_pax, 3)
        self.assertTrue(snap.reconciliation_complete)

    def test_30_aggregate_occupancy_lower_than_known_onboard_count(self) -> None:
        tr = PassengerTracker()
        snap = tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1", "p2"),
                arrived_person_ids=(),
                active_person_ids=("p1", "p2"),
                waiting_by_stop={},
                onboard_by_bus={"B1_1": ("p1", "p2")},
                bus_occupancy_counts={"B1_1": 1},  # contradicts 2 known onboard IDs
            )
        )
        self.assertFalse(snap.reconciliation_complete)
        self.assertTrue(any("occupancy_less_than_known_ids:B1_1" in n for n in snap.data_quality_notes))

    def test_31_negative_aggregate_occupancy(self) -> None:
        tr = PassengerTracker()
        snap = tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1",),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={},
                bus_occupancy_counts={"B1_1": -3},
            )
        )
        self.assertFalse(snap.reconciliation_complete)
        self.assertTrue(any("negative_bus_occupancy:B1_1" in n for n in snap.data_quality_notes))

    def test_32_waiting_passenger_absent_from_active_population(self) -> None:
        tr = PassengerTracker()
        snap = tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1",),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ("p_ghost",)},  # not in active_person_ids
                bus_occupancy_counts={},
            )
        )
        self.assertEqual(snap.waiting_pax, 0)  # unregistered ID must NOT be counted
        self.assertFalse(snap.reconciliation_complete)
        self.assertTrue(any("non_active_waiting_person:p_ghost" in n for n in snap.data_quality_notes))

    def test_33_same_passenger_failed_and_arrived_in_same_step(self) -> None:
        tr = PassengerTracker()
        tr.update(
            PassengerStepObservation(
                sim_time_s=5.0,
                departed_person_ids=("p1",),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={},
                bus_occupancy_counts={},
            )
        )
        snap = tr.update(
            PassengerStepObservation(
                sim_time_s=15.0,
                departed_person_ids=(),
                arrived_person_ids=("p1",),
                active_person_ids=(),
                waiting_by_stop={},
                bus_occupancy_counts={},
                failed_removed_events={"p1": "teleported_out"},
            )
        )
        self.assertFalse(snap.reconciliation_complete)
        self.assertTrue(any("conflicting_terminal_event:p1" in n for n in snap.data_quality_notes))
        # Deterministic: remains FAILED_OR_REMOVED, never silently promoted to COMPLETED
        self.assertEqual(tr.records["p1"].state, PassengerState.FAILED_OR_REMOVED)
        self.assertEqual(snap.completed_total, 0)
        self.assertEqual(snap.failed_removed_total, 1)

    def test_34_negative_walking_residual_produces_none_and_incomplete_reconciliation(self) -> None:
        tr = PassengerTracker()
        snap = tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=("p1",),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ("p1",)},
                bus_occupancy_counts={"B1_1": 2},  # active=1 < waiting(1) + onboard(2)
            )
        )
        self.assertIsNone(snap.walking_pax)
        self.assertFalse(snap.reconciliation_complete)
        self.assertTrue(any("inconsistent_active_residual" in n for n in snap.data_quality_notes))

    def test_35_multi_stop_transfer_preserves_and_accumulates_verified_wait(self) -> None:
        tr = PassengerTracker()
        # Depart at t=0
        tr.update(
            PassengerStepObservation(
                sim_time_s=0.0,
                departed_person_ids=("p1",),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": (), "BS03": ()},
                onboard_by_bus={"B1_1": (), "B2_1": ()},
            )
        )
        # Wait at BS01 starting at t=10
        tr.update(
            PassengerStepObservation(
                sim_time_s=10.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": ("p1",), "BS03": ()},
                onboard_by_bus={"B1_1": (), "B2_1": ()},
            )
        )
        # Board B1_1 at t=35 -> first verified wait = 25s
        tr.update(
            PassengerStepObservation(
                sim_time_s=35.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": (), "BS03": ()},
                onboard_by_bus={"B1_1": ("p1",), "B2_1": ()},
            )
        )
        self.assertEqual(tr.records["p1"].verified_wait_duration_s, 25.0)

        # Alight at t=70 and wait for transfer at BS03 at t=75
        tr.update(
            PassengerStepObservation(
                sim_time_s=70.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": (), "BS03": ()},
                onboard_by_bus={"B1_1": (), "B2_1": ()},
            )
        )
        s_wait2 = tr.update(
            PassengerStepObservation(
                sim_time_s=75.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": (), "BS03": ("p1",)},
                onboard_by_bus={"B1_1": (), "B2_1": ()},
            )
        )
        self.assertEqual(tr.records["p1"].current_stop_id, "BS03")
        self.assertEqual(tr.records["p1"].wait_start_time_s, 75.0)
        self.assertEqual(tr.records["p1"].verified_wait_duration_s, 25.0)
        self.assertEqual(s_wait2.live_avg_wait_s, 0.0)

        # Check live wait at t=95 -> 20s on second leg, first leg wait still preserved (25s)
        s_wait2b = tr.update(
            PassengerStepObservation(
                sim_time_s=95.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": (), "BS03": ("p1",)},
                onboard_by_bus={"B1_1": (), "B2_1": ()},
            )
        )
        self.assertEqual(s_wait2b.live_avg_wait_s, 20.0)
        self.assertEqual(tr.records["p1"].verified_wait_duration_s, 25.0)

        # Board B2_1 at t=115 -> second wait = 40s, cumulative verified wait = 25 + 40 = 65s
        tr.update(
            PassengerStepObservation(
                sim_time_s=115.0,
                departed_person_ids=(),
                arrived_person_ids=(),
                active_person_ids=("p1",),
                waiting_by_stop={"BS01": (), "BS03": ()},
                onboard_by_bus={"B1_1": (), "B2_1": ("p1",)},
            )
        )
        self.assertEqual(tr.records["p1"].verified_wait_duration_s, 65.0)

        # Complete journey at t=160 -> completed_avg_wait_s = 65.0, completed_avg_journey_s = 160.0
        s_done = tr.update(
            PassengerStepObservation(
                sim_time_s=160.0,
                departed_person_ids=(),
                arrived_person_ids=("p1",),
                active_person_ids=(),
                waiting_by_stop={"BS01": (), "BS03": ()},
                onboard_by_bus={"B1_1": (), "B2_1": ()},
            )
        )
        self.assertTrue(s_done.reconciliation_complete)
        self.assertEqual(s_done.completed_avg_wait_s, 65.0)
        self.assertEqual(s_done.completed_avg_journey_s, 160.0)


if __name__ == "__main__":
    unittest.main()
