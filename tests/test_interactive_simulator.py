"""Focused tests for Interactive Simulator decision-support logic."""

import json
import unittest
from pathlib import Path

from road_simulator_app import (
    BaselineManager,
    _build_inputs,
    _constrain_display_traffic,
    build_comparison_rows,
    build_run_snapshot,
    compute_parameter_diff,
    generate_impact_explanation,
)


def _sample_settings(**overrides) -> dict:
    base = {
        "road_layout": "شارع حضري بإشارات متعددة",
        "traffic_volume_veh_per_hour": 600,
        "displayed_car_count": 16,
        "dedicated_bus_lane": False,
        "capacity_veh_per_hour": 650,
        "bus_count": 6,
        "bus_speed_kmh": 30,
        "signal_count": 4,
        "green_percent": 50,
        "demand_rate_per_min": 0.12,
        "seed": 142,
        "duration_min": 180.0,
        "departure_schedule_min": [0, 0, 10, 10, 20, 20],
    }
    base.update(overrides)
    return base


def _sample_output(bus_count: int = 6, departures: int = 18) -> dict:
    return {
        "metadata": {"duration_min": 180.0},
        "buses": [{"bus_id": f"B{i + 1:02d}"} for i in range(bus_count)],
        "events": [{"event_type": "bus_departure"} for _ in range(departures)],
    }


def _sample_metrics(**overrides) -> dict:
    base = {
        "arrived_passengers": 40,
        "completed_passengers": 36,
        "waiting_passengers": 4,
        "avg_waiting_time_min": 5.0,
        "avg_journey_time_min": 28.0,
        "avg_bus_delay_min": 0.40,
        "load_factor": 0.25,
    }
    base.update(overrides)
    return base


class TestInteractiveSimulatorDecisionSupport(unittest.TestCase):
    def test_first_run_auto_pins_and_subsequent_runs_preserve_baseline(self):
        mgr = BaselineManager()
        snap1 = build_run_snapshot(
            "interactive_001", 1, _sample_settings(), _sample_output(6, 18), _sample_metrics()
        )
        snap2 = build_run_snapshot(
            "interactive_002",
            2,
            _sample_settings(bus_count=8, departure_schedule_min=[0, 0, 10, 10, 20, 20, 30, 30]),
            _sample_output(8, 24),
            _sample_metrics(avg_waiting_time_min=4.5),
        )

        self.assertTrue(mgr.record_successful_run(snap1))
        self.assertEqual(mgr.baseline, snap1)
        self.assertEqual(mgr.latest, snap1)

        self.assertFalse(mgr.record_successful_run(snap2))
        self.assertEqual(mgr.baseline, snap1)
        self.assertEqual(mgr.latest, snap2)

    def test_explicit_baseline_replacement_and_reset(self):
        mgr = BaselineManager()
        snap1 = build_run_snapshot(
            "interactive_001", 1, _sample_settings(), _sample_output(6, 18), _sample_metrics()
        )
        snap2 = build_run_snapshot(
            "interactive_002", 2, _sample_settings(bus_count=8), _sample_output(8, 24), _sample_metrics()
        )
        mgr.record_successful_run(snap1)
        mgr.record_successful_run(snap2)

        promoted = mgr.pin_latest_as_baseline()
        self.assertEqual(promoted, snap2)
        self.assertEqual(mgr.baseline, snap2)

        mgr.reset_baseline()
        self.assertIsNone(mgr.baseline)

    def test_parameter_diff_and_fairness_warnings(self):
        base = _sample_settings()
        exp_clean = _sample_settings(bus_count=8)
        diff_clean = compute_parameter_diff(base, exp_clean)
        self.assertEqual([c["key"] for c in diff_clean["changed"]], ["bus_count"])
        self.assertEqual(diff_clean["fairness_warnings"], [])

        exp_unfair = _sample_settings(demand_rate_per_min=0.24, seed=999, duration_min=120.0)
        diff_unfair = compute_parameter_diff(base, exp_unfair)
        self.assertEqual(len(diff_unfair["fairness_warnings"]), 3)

    def test_comparison_rows_zero_baseline_missing_and_directions(self):
        snap_b = build_run_snapshot(
            "interactive_001",
            1,
            _sample_settings(),
            _sample_output(6, 18),
            _sample_metrics(
                waiting_passengers=0,
                completed_passengers=30,
                avg_waiting_time_min=6.0,
                avg_bus_delay_min=None,
            ),
        )
        snap_e = build_run_snapshot(
            "interactive_002",
            2,
            _sample_settings(bus_count=8),
            _sample_output(8, 24),
            _sample_metrics(
                waiting_passengers=2,
                completed_passengers=35,
                avg_waiting_time_min=4.5,
                avg_bus_delay_min=0.35,
            ),
        )
        rows = {row["key"]: row for row in build_comparison_rows(snap_b, snap_e)}

        # Zero baseline avoids division by zero and marks waiting increase as regression
        self.assertIsNone(rows["waiting_passengers"]["pct_change"])
        self.assertIn("0", rows["waiting_passengers"]["pct_text"])
        self.assertEqual(rows["waiting_passengers"]["status"], "regressed")

        # Higher completed passengers = improved; lower waiting time = improved
        self.assertEqual(rows["completed_passengers"]["status"], "improved")
        self.assertAlmostEqual(rows["avg_waiting_time_min"]["diff"], -1.5)
        self.assertAlmostEqual(rows["avg_waiting_time_min"]["pct_change"], -25.0)
        self.assertEqual(rows["avg_waiting_time_min"]["status"], "improved")

        # Missing baseline metric stays unavailable, never fabricated
        self.assertEqual(rows["avg_bus_delay_min"]["status"], "unavailable")
        self.assertEqual(rows["avg_bus_delay_min"]["diff_text"], "غير متاح")

    def test_impact_explanation_grounded_in_actual_differences(self):
        snap_b = build_run_snapshot(
            "interactive_001", 1, _sample_settings(bus_count=6), _sample_output(6, 18), _sample_metrics()
        )
        snap_e = build_run_snapshot(
            "interactive_002",
            2,
            _sample_settings(bus_count=8, departure_schedule_min=[0, 0, 10, 10, 20, 20, 30, 30]),
            _sample_output(8, 24),
            _sample_metrics(avg_waiting_time_min=5.0, load_factor=0.19),
        )
        pdiff = compute_parameter_diff(snap_b.settings, snap_e.settings)
        rows = build_comparison_rows(snap_b, snap_e)
        explanation = generate_impact_explanation(snap_b, snap_e, pdiff, rows)

        self.assertIn("6", explanation)
        self.assertIn("8", explanation)
        self.assertIn("18", explanation)
        self.assertIn("24", explanation)
        self.assertIn("دون تغيير", explanation)

    def test_dedicated_bus_lane_visual_constraint_and_inputs_preserved(self):
        cars = [
            {"vehicle_key": "car:0", "vehicle_type": "car", "direction": "outbound", "distance_km": 4.0}
        ]
        buses_shared = [
            {"vehicle_key": "bus:B01", "vehicle_type": "bus", "direction": "outbound", "distance_km": 4.1, "status": "in_transit"}
        ]
        _constrain_display_traffic(cars, buses_shared, {}, separate_bus_lane=False)
        self.assertTrue(cars[0]["waiting_behind_vehicle"])

        cars_sep = [
            {"vehicle_key": "car:0", "vehicle_type": "car", "direction": "outbound", "distance_km": 4.0}
        ]
        buses_sep = [
            {"vehicle_key": "bus:B01", "vehicle_type": "bus", "direction": "outbound", "distance_km": 4.1, "status": "in_transit"}
        ]
        _constrain_display_traffic(cars_sep, buses_sep, {}, separate_bus_lane=True)
        self.assertFalse(cars_sep[0]["waiting_behind_vehicle"])

        cfg, rd = _build_inputs(6, 600, 4, 50, True, 0.12)
        self.assertEqual(rd["segments"][0]["outbound_capacity"], 850)
        self.assertEqual(rd["signal_control"], "phase")
        self.assertEqual(cfg["fleet"]["departure_schedule_min"], [0, 0, 10, 10, 20, 20])


if __name__ == "__main__":
    unittest.main()
