"""Unit and contract tests for TASK-2: Transportation Models & Data."""

import copy
import inspect
import json
import math
import unittest
from pathlib import Path

from models import (
    APPROVED_S5_CONFLICT_RULE,
    PENDING_APPROVAL_SENTINEL,
    PendingConfigurationError,
    apply_scenario_deltas,
    bpr_travel_time,
    cumulative_stop_distances,
    cycle_time,
    dwell_time,
    expected_waiting_time,
    fleet_size,
    get_next_stop,
    signal_delay,
    validate_runtime_config,
)


def _make_valid_runtime_config() -> dict:
    """Returns a complete, valid synthetic runtime config fixture for testing."""
    return {
        "simulation": {
            "duration_min": 180.0,
            "sampling_interval_min": 0.5,
            "base_seed": 142,
            "num_repeats": 10,
        },
        "fleet": {
            "fleet_size": 6,
            "bus_capacity": 80,
            "operating_speed_kmh": 30.0,
            "terminal_layover_min": 10.0,
            "initial_positions": [0, 0, 0, 19, 19, 19],
            "departure_schedule_min": [0.0, 10.0, 20.0, 0.0, 10.0, 20.0],
        },
        "dwell": {
            "base_dwell_s": 25.0,
            "boarding_time_per_passenger_s": 3.0,
            "alighting_time_per_passenger_s": 2.0,
            "door_count": 2,
        },
        "demand": {
            "arrival_rates_per_min": {"ST01": {"outbound": 0.5}},
            "arrival_distribution": "poisson",
            "od_matrix": {"ST01": {"ST20": 1.0}},
            "terminal_boarding_policy": "at_departure",
        },
    }


def _make_valid_route_data() -> dict:
    """Returns a complete, valid synthetic route_data fixture for testing."""
    stops = [
        {"stop_index": i, "stop_id": f"ST{i + 1:02d}", "name": f"Stop {i + 1}"}
        for i in range(20)
    ]
    segments = [
        {
            "segment_index": i,
            "from_stop_id": f"ST{i + 1:02d}",
            "to_stop_id": f"ST{i + 2:02d}",
            "distance_km": 10.0 / 19.0,
            "outbound_volume": 400.0,
            "outbound_capacity": 800.0,
            "inbound_volume": 350.0,
            "inbound_capacity": 800.0,
        }
        for i in range(19)
    ]
    signals = [
        {
            "segment_index": 3,
            "direction": "outbound",
            "cycle_min": 1.5,
            "green_ratio": 0.5,
            "saturation_ratio": 0.6,
        }
    ]
    return {
        "route_id": "R01",
        "number_of_stops": 20,
        "total_distance_km": 10.0,
        "stops": stops,
        "segments": segments,
        "signals": signals,
    }


def _make_valid_scenario_deltas() -> dict:
    """Returns a non-conflicting synthetic scenario_parameters fixture."""
    return {
        "apply_order_for_s5": ["S1", "S2", "S3", "S4"],
        "scenarios": {
            "S0": {"name": "Baseline", "deltas": {}},
            "S1": {
                "name": "Signal Priority",
                "deltas": {"route_data": {"signal_priority_factor": 0.8}},
            },
            "S2": {
                "name": "Dedicated Bus Lane",
                "deltas": {"fleet": {"operating_speed_kmh": 36.0}},
            },
            "S3": {
                "name": "Increased Bus Fleet",
                "deltas": {"fleet": {"fleet_size": 8}},
            },
            "S4": {
                "name": "Electronic Payment",
                "deltas": {"dwell": {"boarding_time_per_passenger_s": 1.5}},
            },
            "S5": {
                "name": "Combined S1-S4",
                "compose_from": ["S1", "S2", "S3", "S4"],
                "conflict_resolution_rule": APPROVED_S5_CONFLICT_RULE,
            },
        },
    }


class TestTransportModels(unittest.TestCase):

    # =========================
    # 1. BPR Travel Time Tests
    # =========================

    def test_bpr_travel_time(self):
        result = bpr_travel_time(1.0, 400.0, 800.0)
        self.assertAlmostEqual(result, 1.009375)

    def test_bpr_zero_volume_equals_free_flow(self):
        self.assertAlmostEqual(bpr_travel_time(2.5, 0.0, 800.0), 2.5)

    def test_bpr_invalid_input(self):
        with self.assertRaises(ValueError):
            bpr_travel_time(-1.0, 400.0, 800.0)

        with self.assertRaises(ValueError):
            bpr_travel_time(1.0, -400.0, 800.0)

        with self.assertRaises(ValueError):
            bpr_travel_time(1.0, 400.0, 0.0)

        with self.assertRaises(ValueError):
            bpr_travel_time(math.nan, 400.0, 800.0)

        with self.assertRaises(ValueError):
            bpr_travel_time(1.0, math.inf, 800.0)

    def test_bpr_invalid_type(self):
        with self.assertRaises(TypeError):
            bpr_travel_time("1.0", 400.0, 800.0)

        with self.assertRaises(TypeError):
            bpr_travel_time(True, 400.0, 800.0)

    # =========================
    # 2. Signal Delay Tests
    # =========================

    def test_signal_delay(self):
        result = signal_delay(1.5, 0.5, 0.6)
        self.assertAlmostEqual(result, 0.26785714285714285)

    def test_signal_invalid_input(self):
        with self.assertRaises(ValueError):
            signal_delay(0, 0.5, 0.6)

        with self.assertRaises(ValueError):
            signal_delay(1.5, 0, 0.6)

        with self.assertRaises(ValueError):
            signal_delay(1.5, 1.0, 0.6)

        with self.assertRaises(ValueError):
            signal_delay(1.5, 0.5, 1)

        with self.assertRaises(ValueError):
            signal_delay(1.5, 0.5, -0.1)

        with self.assertRaises(ValueError):
            signal_delay(math.nan, 0.5, 0.6)

    def test_signal_invalid_type(self):
        with self.assertRaises(TypeError):
            signal_delay("1.5", 0.5, 0.6)

        with self.assertRaises(TypeError):
            signal_delay(1.5, True, 0.6)

    # =========================
    # 3. Dwell Time Tests
    # =========================

    def test_dwell_time(self):
        result = dwell_time(
            10,
            4,
            base_dwell_min=0.1,
            boarding_time_per_passenger_min=0.02,
            alighting_time_per_passenger_min=0.01,
            door_count=2,
        )
        self.assertAlmostEqual(result, 0.22)

    def test_dwell_zero_passengers_returns_base(self):
        base = 25.0 / 60.0
        result = dwell_time(
            0,
            0,
            base_dwell_min=base,
            boarding_time_per_passenger_min=0.05,
            alighting_time_per_passenger_min=0.03,
            door_count=2,
        )
        self.assertAlmostEqual(result, base)

    def test_dwell_keyword_only_enforcement(self):
        with self.assertRaises(TypeError):
            dwell_time(10, 4, 0.1, 0.02, 0.01, 2)  # type: ignore[misc]

    def test_dwell_invalid_input(self):
        with self.assertRaises(ValueError):
            dwell_time(
                10,
                4,
                base_dwell_min=-0.1,
                boarding_time_per_passenger_min=0.02,
                alighting_time_per_passenger_min=0.01,
                door_count=2,
            )

        with self.assertRaises(ValueError):
            dwell_time(
                -1,
                4,
                base_dwell_min=0.1,
                boarding_time_per_passenger_min=0.02,
                alighting_time_per_passenger_min=0.01,
                door_count=2,
            )

        with self.assertRaises(ValueError):
            dwell_time(
                10,
                4,
                base_dwell_min=0.1,
                boarding_time_per_passenger_min=0.02,
                alighting_time_per_passenger_min=0.01,
                door_count=0,
            )

    def test_dwell_invalid_type(self):
        with self.assertRaises(TypeError):
            dwell_time(
                10.5,  # type: ignore[arg-type]
                4,
                base_dwell_min=0.1,
                boarding_time_per_passenger_min=0.02,
                alighting_time_per_passenger_min=0.01,
                door_count=2,
            )

        with self.assertRaises(TypeError):
            dwell_time(
                10,
                4,
                base_dwell_min=0.1,
                boarding_time_per_passenger_min=0.02,
                alighting_time_per_passenger_min=0.01,
                door_count=True,
            )

    # =========================
    # 4. Expected Waiting Time Tests
    # =========================

    def test_expected_waiting_time(self):
        result = expected_waiting_time(10.0, 0.2)
        self.assertAlmostEqual(result, 5.2)

    def test_expected_waiting_time_regular_headway(self):
        self.assertAlmostEqual(expected_waiting_time(12.0, 0.0), 6.0)
        self.assertAlmostEqual(expected_waiting_time(12.0), 6.0)

    def test_waiting_invalid_input(self):
        with self.assertRaises(ValueError):
            expected_waiting_time(0, 0.2)

        with self.assertRaises(ValueError):
            expected_waiting_time(10, -0.2)

    def test_waiting_invalid_type(self):
        with self.assertRaises(TypeError):
            expected_waiting_time("10", 0.2)  # type: ignore[arg-type]

        with self.assertRaises(TypeError):
            expected_waiting_time(10, True)

    # =========================
    # 5. Cycle Time Tests (B-1)
    # =========================

    def test_cycle_time(self):
        result = cycle_time(20, 10)
        self.assertIsInstance(result, float)
        self.assertAlmostEqual(result, 60.0)

    def test_cycle_time_zero_layover_allowed(self):
        result = cycle_time(20.0, 0.0)
        self.assertIsInstance(result, float)
        self.assertAlmostEqual(result, 40.0)

    def test_cycle_invalid_input(self):
        with self.assertRaises(ValueError):
            cycle_time(0, 10)

        with self.assertRaises(ValueError):
            cycle_time(20, -10)

        with self.assertRaises(ValueError):
            cycle_time(20, math.nan)

    def test_cycle_invalid_type(self):
        with self.assertRaises(TypeError):
            cycle_time("20", 10)  # type: ignore[arg-type]

        with self.assertRaises(TypeError):
            cycle_time(20, True)

    # =========================
    # 6. Fleet Size Tests
    # =========================

    def test_fleet_size(self):
        result = fleet_size(60, 10)
        self.assertEqual(result, 6)

    def test_fleet_size_rounding(self):
        result = fleet_size(55, 10)
        self.assertEqual(result, 6)

    def test_fleet_invalid_input(self):
        with self.assertRaises(ValueError):
            fleet_size(0, 10)

        with self.assertRaises(ValueError):
            fleet_size(60, 0)

        with self.assertRaises(ValueError):
            fleet_size(math.inf, 10)

    def test_fleet_invalid_type(self):
        with self.assertRaises(TypeError):
            fleet_size(True, 10)

        with self.assertRaises(TypeError):
            fleet_size(60, False)

    # =========================
    # 7. Route Tests
    # =========================

    def test_cumulative_stop_distances(self):
        distances = [10 / 19] * 19
        result = cumulative_stop_distances(distances)

        self.assertEqual(len(result), 20)
        self.assertAlmostEqual(result[0], 0.0)
        self.assertAlmostEqual(result[-1], 10.0)

    def test_cumulative_stop_distances_validation(self):
        with self.assertRaises(ValueError):
            cumulative_stop_distances([1.0] * 10)

        with self.assertRaises(ValueError):
            cumulative_stop_distances([0.5] * 19)

        with self.assertRaises(ValueError):
            cumulative_stop_distances([-0.5] + [10.5 / 18] * 18)

        with self.assertRaises(TypeError):
            cumulative_stop_distances([True] + [9.0 / 18] * 18)  # type: ignore[list-item]

    def test_get_next_stop_outbound(self):
        result = get_next_stop(0, "outbound", 20)
        self.assertEqual(result, 1)

    def test_get_next_stop_inbound(self):
        result = get_next_stop(5, "inbound", 20)
        self.assertEqual(result, 4)

    def test_get_next_stop_terminal(self):
        self.assertIsNone(get_next_stop(19, "outbound", 20))
        self.assertIsNone(get_next_stop(0, "inbound", 20))

    def test_get_next_stop_invalid_inputs(self):
        with self.assertRaises(ValueError):
            get_next_stop(0, "northbound", 20)

        with self.assertRaises(ValueError):
            get_next_stop(20, "outbound", 20)

        with self.assertRaises(ValueError):
            get_next_stop(-1, "inbound", 20)

        with self.assertRaises(TypeError):
            get_next_stop(True, "outbound", 20)

    # =========================
    # 8. JSON Schema, Placeholders & Unit Contracts (B-2, B-3, B-4)
    # =========================

    def test_pending_configuration_error(self):
        self.assertTrue(issubclass(PendingConfigurationError, ValueError))

    def test_json_files_valid_and_canonical_sentinel(self):
        project_root = Path(__file__).resolve().parent.parent
        json_files = [
            "baseline_config.json",
            "route_data.json",
            "scenario_parameters.json",
        ]

        for filename in json_files:
            file_path = project_root / "data" / filename
            with self.subTest(filename=filename):
                raw_text = file_path.read_text(encoding="utf-8")
                self.assertNotIn("__PENDING__", raw_text)
                self.assertIn(PENDING_APPROVAL_SENTINEL, raw_text)
                json.loads(raw_text)

    def test_baseline_config_schema_and_dwell_units(self):
        project_root = Path(__file__).resolve().parent.parent
        data = json.loads(
            (project_root / "data" / "baseline_config.json").read_text(encoding="utf-8")
        )

        # B-3: dwell uses _s fields with 25.0s baseline
        self.assertIn("dwell", data)
        self.assertEqual(data["dwell"]["base_dwell_s"], 25.0)
        self.assertEqual(
            data["dwell"]["boarding_time_per_passenger_s"], PENDING_APPROVAL_SENTINEL
        )
        self.assertEqual(
            data["dwell"]["alighting_time_per_passenger_s"], PENDING_APPROVAL_SENTINEL
        )
        self.assertEqual(data["dwell"]["door_count"], PENDING_APPROVAL_SENTINEL)
        self.assertNotIn("base_dwell_min", data["dwell"])

        # B-4: terminal_boarding_policy under demand; arrival_distribution retained; no operations
        self.assertNotIn("operations", data)
        self.assertEqual(
            data["demand"]["arrival_distribution"], PENDING_APPROVAL_SENTINEL
        )
        self.assertEqual(
            data["demand"]["terminal_boarding_policy"], PENDING_APPROVAL_SENTINEL
        )

    def test_route_json_structure(self):
        project_root = Path(__file__).resolve().parent.parent
        data = json.loads(
            (project_root / "data" / "route_data.json").read_text(encoding="utf-8")
        )

        self.assertEqual(data["number_of_stops"], 20)
        self.assertEqual(data["total_distance_km"], 10.0)
        self.assertEqual(len(data["stops"]), 20)
        self.assertEqual(len(data["segments"]), 19)

    # =========================
    # 9. Pre-Run Validation & S5 Scenario Merge Tests (B-5)
    # =========================

    def test_validate_runtime_config_rejects_pending_repo_files(self):
        project_root = Path(__file__).resolve().parent.parent
        baseline = json.loads(
            (project_root / "data" / "baseline_config.json").read_text(encoding="utf-8")
        )
        route_data = json.loads(
            (project_root / "data" / "route_data.json").read_text(encoding="utf-8")
        )
        with self.assertRaises(PendingConfigurationError):
            validate_runtime_config(baseline, route_data)

    def test_validate_runtime_config_converts_dwell_seconds_without_mutation(self):
        cfg = _make_valid_runtime_config()
        rd = _make_valid_route_data()
        cfg_snapshot = copy.deepcopy(cfg)
        rd_snapshot = copy.deepcopy(rd)

        norm_cfg, norm_rd = validate_runtime_config(cfg, rd)

        self.assertEqual(cfg, cfg_snapshot)
        self.assertEqual(rd, rd_snapshot)
        self.assertNotIn("base_dwell_min", cfg["dwell"])
        self.assertAlmostEqual(norm_cfg["dwell"]["base_dwell_min"], 25.0 / 60.0)
        self.assertAlmostEqual(
            norm_cfg["dwell"]["boarding_time_per_passenger_min"], 3.0 / 60.0
        )
        self.assertAlmostEqual(
            norm_cfg["dwell"]["alighting_time_per_passenger_min"], 2.0 / 60.0
        )
        self.assertEqual(norm_rd["route_id"], "R01")

    def test_validate_runtime_config_rejects_none_and_nested_route_data(self):
        cfg = _make_valid_runtime_config()
        rd = _make_valid_route_data()

        cfg_with_none = copy.deepcopy(cfg)
        cfg_with_none["demand"]["od_matrix"] = None
        with self.assertRaises(ValueError):
            validate_runtime_config(cfg_with_none, rd)

        cfg_nested = copy.deepcopy(cfg)
        cfg_nested["route_data"] = rd
        with self.assertRaises(ValueError):
            validate_runtime_config(cfg_nested, rd)

    def test_apply_scenario_deltas_deepcopy_isolation_and_s5_merge(self):
        cfg = _make_valid_runtime_config()
        rd = _make_valid_route_data()
        deltas = _make_valid_scenario_deltas()
        cfg_before = copy.deepcopy(cfg)
        rd_before = copy.deepcopy(rd)

        s3_cfg, s3_rd = apply_scenario_deltas(cfg, rd, deltas, "S3")
        s5_cfg, s5_rd = apply_scenario_deltas(cfg, rd, deltas, "S5")

        # Baseline inputs untouched
        self.assertEqual(cfg, cfg_before)
        self.assertEqual(rd, rd_before)

        # S3 isolated from S5
        self.assertEqual(s3_cfg["fleet"]["fleet_size"], 8)
        self.assertEqual(s3_cfg["fleet"]["operating_speed_kmh"], 30.0)
        self.assertNotIn("signal_priority_factor", s3_rd)

        # S5 applies S1-S4 exactly once
        self.assertEqual(s5_rd["signal_priority_factor"], 0.8)
        self.assertEqual(s5_cfg["fleet"]["operating_speed_kmh"], 36.0)
        self.assertEqual(s5_cfg["fleet"]["fleet_size"], 8)
        self.assertEqual(s5_cfg["dwell"]["boarding_time_per_passenger_s"], 1.5)

    def test_apply_scenario_deltas_s5_conflict_and_duplicate_detection(self):
        cfg = _make_valid_runtime_config()
        rd = _make_valid_route_data()

        # Scalar conflict between S2 and S3 on fleet.operating_speed_kmh
        conflicting = _make_valid_scenario_deltas()
        conflicting["scenarios"]["S3"]["deltas"]["fleet"]["operating_speed_kmh"] = 34.0
        with self.assertRaises(ValueError):
            apply_scenario_deltas(cfg, rd, conflicting, "S5")

        # Duplicate scenario in compose_from must be rejected
        duplicated = _make_valid_scenario_deltas()
        duplicated["scenarios"]["S5"]["compose_from"] = ["S1", "S2", "S3", "S3", "S4"]
        with self.assertRaises(ValueError):
            apply_scenario_deltas(cfg, rd, duplicated, "S5")

        # Pending repo scenario_parameters.json must fail cleanly for S1 and S5
        project_root = Path(__file__).resolve().parent.parent
        repo_deltas = json.loads(
            (project_root / "data" / "scenario_parameters.json").read_text(
                encoding="utf-8"
            )
        )
        with self.assertRaises(PendingConfigurationError):
            apply_scenario_deltas(cfg, rd, repo_deltas, "S1")
        with self.assertRaises(PendingConfigurationError):
            apply_scenario_deltas(cfg, rd, repo_deltas, "S5")

    def test_apply_scenario_deltas_s5_rejects_first_wins_and_last_wins(self):
        cfg = _make_valid_runtime_config()
        rd = _make_valid_route_data()

        for unapproved_rule in ("first_wins", "last_wins"):
            with self.subTest(rule=unapproved_rule):
                conflicting = _make_valid_scenario_deltas()
                conflicting["scenarios"]["S3"]["deltas"]["fleet"][
                    "operating_speed_kmh"
                ] = 34.0
                conflicting["scenarios"]["S5"]["conflict_resolution_rule"] = {
                    "fleet.operating_speed_kmh": unapproved_rule
                }
                with self.assertRaises(ValueError):
                    apply_scenario_deltas(cfg, rd, conflicting, "S5")

    def test_apply_scenario_deltas_s5_detects_prefixed_vs_unprefixed_collision(self):
        cfg = _make_valid_runtime_config()
        rd = _make_valid_route_data()
        cfg_before = copy.deepcopy(cfg)
        rd_before = copy.deepcopy(rd)

        # S2 uses explicit 'config.fleet.fleet_size' while S3 uses 'fleet.fleet_size'
        conflicting = _make_valid_scenario_deltas()
        conflicting["scenarios"]["S2"]["deltas"] = {
            "config": {"fleet": {"fleet_size": 7}}
        }
        conflicting["scenarios"]["S3"]["deltas"] = {"fleet": {"fleet_size": 8}}

        with self.assertRaises(ValueError):
            apply_scenario_deltas(cfg, rd, conflicting, "S5")

        # Deep-copy isolation remains intact even after rejected S5 collision
        self.assertEqual(cfg, cfg_before)
        self.assertEqual(rd, rd_before)

    def test_apply_scenario_deltas_s5_non_conflicting_with_config_prefix(self):
        cfg = _make_valid_runtime_config()
        rd = _make_valid_route_data()
        cfg_before = copy.deepcopy(cfg)
        rd_before = copy.deepcopy(rd)

        deltas = _make_valid_scenario_deltas()
        deltas["scenarios"]["S2"]["deltas"] = {
            "config": {"fleet": {"operating_speed_kmh": 36.0}}
        }

        s5_cfg, s5_rd = apply_scenario_deltas(cfg, rd, deltas, "S5")

        self.assertEqual(cfg, cfg_before)
        self.assertEqual(rd, rd_before)
        self.assertEqual(s5_cfg["fleet"]["operating_speed_kmh"], 36.0)
        self.assertEqual(s5_cfg["fleet"]["fleet_size"], 8)
        self.assertEqual(s5_cfg["dwell"]["boarding_time_per_passenger_s"], 1.5)
        self.assertEqual(s5_rd["signal_priority_factor"], 0.8)

    # =========================
    # 10. Frozen Public API Signature Verification
    # =========================

    def test_frozen_public_api_signatures(self):
        self.assertEqual(
            list(inspect.signature(bpr_travel_time).parameters),
            ["free_flow_time_min", "volume", "capacity", "alpha", "beta"],
        )
        self.assertEqual(
            list(inspect.signature(signal_delay).parameters),
            ["cycle_min", "green_ratio", "saturation_ratio"],
        )
        dwell_params = inspect.signature(dwell_time).parameters
        self.assertEqual(
            list(dwell_params),
            [
                "boarding_count",
                "alighting_count",
                "base_dwell_min",
                "boarding_time_per_passenger_min",
                "alighting_time_per_passenger_min",
                "door_count",
            ],
        )
        self.assertEqual(
            dwell_params["base_dwell_min"].kind, inspect.Parameter.KEYWORD_ONLY
        )
        self.assertEqual(
            list(inspect.signature(expected_waiting_time).parameters),
            ["headway_min", "headway_cv"],
        )
        self.assertEqual(
            list(inspect.signature(cycle_time).parameters),
            ["one_way_time_min", "terminal_layover_min"],
        )
        self.assertEqual(
            list(inspect.signature(fleet_size).parameters),
            ["cycle_time_min", "target_headway_min"],
        )
        self.assertEqual(
            list(inspect.signature(cumulative_stop_distances).parameters),
            ["segment_distances_km"],
        )
        self.assertEqual(
            list(inspect.signature(get_next_stop).parameters),
            ["stop_index", "direction", "number_of_stops"],
        )



    # =========================
    # 11. Phase C3 Approved Contract Alignment Tests
    # =========================

    def test_s4_uses_seconds_based_dwell_keys_and_converts_at_boundary(self):
        project_root = Path(__file__).resolve().parent.parent
        profile = project_root / "data" / "assumption_profile"
        cfg = json.loads((profile / "baseline_config.json").read_text(encoding="utf-8"))
        rd = json.loads((profile / "route_data.json").read_text(encoding="utf-8"))
        deltas = json.loads((profile / "scenario_parameters.json").read_text(encoding="utf-8"))

        s4_deltas = deltas["scenarios"]["S4"]["deltas"]["config"]["dwell"]
        self.assertIn("boarding_time_per_passenger_s", s4_deltas)
        self.assertIn("alighting_time_per_passenger_s", s4_deltas)
        self.assertNotIn("boarding_time_per_passenger_min", s4_deltas)

        s4_cfg, s4_rd = apply_scenario_deltas(cfg, rd, deltas, "S4")
        norm_cfg, _ = validate_runtime_config(s4_cfg, s4_rd)
        self.assertAlmostEqual(
            norm_cfg["dwell"]["boarding_time_per_passenger_min"], 2.0 / 60.0
        )
        self.assertAlmostEqual(
            norm_cfg["dwell"]["alighting_time_per_passenger_min"], 1.5 / 60.0
        )

    def test_terminal_boarding_policy_location_and_abandonment_unsupported(self):
        project_root = Path(__file__).resolve().parent.parent
        for path in (
            project_root / "data" / "baseline_config.json",
            project_root / "data" / "assumption_profile" / "baseline_config.json",
        ):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertIn("terminal_boarding_policy", data["demand"])
            self.assertNotIn("operations", data)
            self.assertNotIn("abandonment", data)
            self.assertNotIn("abandonment", data["demand"])

    def test_optional_intermediate_stop_names_allow_pending_or_absent(self):
        cfg = _make_valid_runtime_config()
        rd_pending_names = _make_valid_route_data()
        for idx in range(1, 19):
            rd_pending_names["stops"][idx]["name"] = PENDING_APPROVAL_SENTINEL
        _, norm_rd = validate_runtime_config(cfg, rd_pending_names)
        self.assertEqual(norm_rd["stops"][1]["stop_id"], "ST02")

        rd_absent_names = _make_valid_route_data()
        for idx in range(1, 19):
            rd_absent_names["stops"][idx].pop("name", None)
        _, norm_rd2 = validate_runtime_config(cfg, rd_absent_names)
        self.assertEqual(len(norm_rd2["stops"]), 20)

    def test_operational_pending_and_strict_stop_segment_validation(self):
        cfg = _make_valid_runtime_config()

        rd_pending_dist = _make_valid_route_data()
        rd_pending_dist["segments"][0]["distance_km"] = PENDING_APPROVAL_SENTINEL
        with self.assertRaises(PendingConfigurationError):
            validate_runtime_config(cfg, rd_pending_dist)

        rd_dup_id = _make_valid_route_data()
        rd_dup_id["stops"][5]["stop_id"] = "ST01"
        with self.assertRaises(ValueError):
            validate_runtime_config(cfg, rd_dup_id)

        rd_bad_index = _make_valid_route_data()
        rd_bad_index["stops"][3]["stop_index"] = 99
        with self.assertRaises(ValueError):
            validate_runtime_config(cfg, rd_bad_index)

        rd_bad_order = _make_valid_route_data()
        rd_bad_order["segments"][2]["to_stop_id"] = "ST19"
        with self.assertRaises(ValueError):
            validate_runtime_config(cfg, rd_bad_order)

    def test_s5_rule_validation_deduplication_and_fixed_order(self):
        cfg = _make_valid_runtime_config()
        rd = _make_valid_route_data()

        # Missing rule -> ValueError
        missing_rule = _make_valid_scenario_deltas()
        missing_rule["scenarios"]["S5"].pop("conflict_resolution_rule")
        with self.assertRaises(ValueError):
            apply_scenario_deltas(cfg, rd, missing_rule, "S5")

        # Pending rule -> PendingConfigurationError
        pending_rule = _make_valid_scenario_deltas()
        pending_rule["scenarios"]["S5"]["conflict_resolution_rule"] = PENDING_APPROVAL_SENTINEL
        with self.assertRaises(PendingConfigurationError):
            apply_scenario_deltas(cfg, rd, pending_rule, "S5")

        # Unsupported rule -> ValueError
        bad_rule = _make_valid_scenario_deltas()
        bad_rule["scenarios"]["S5"]["conflict_resolution_rule"] = "last_wins"
        with self.assertRaises(ValueError):
            apply_scenario_deltas(cfg, rd, bad_rule, "S5")

        # Reversed compose_from order -> ValueError
        bad_order = _make_valid_scenario_deltas()
        bad_order["scenarios"]["S5"]["compose_from"] = ["S4", "S3", "S2", "S1"]
        with self.assertRaises(ValueError):
            apply_scenario_deltas(cfg, rd, bad_order, "S5")

        # Identical overrides across S2 and S3 -> deduplicated cleanly
        identical = _make_valid_scenario_deltas()
        identical["scenarios"]["S2"]["deltas"] = {"fleet": {"operating_speed_kmh": 36.0}}
        identical["scenarios"]["S3"]["deltas"] = {
            "fleet": {"fleet_size": 8, "operating_speed_kmh": 36.0}
        }
        s5_cfg, _ = apply_scenario_deltas(cfg, rd, identical, "S5")
        self.assertEqual(s5_cfg["fleet"]["operating_speed_kmh"], 36.0)
        self.assertEqual(s5_cfg["fleet"]["fleet_size"], 8)

    def test_mixed_scenario_wrapper_rejection_and_legacy_equivalence(self):
        cfg = _make_valid_runtime_config()
        rd = _make_valid_route_data()

        # Top-level mixing 'scenarios' and 'S1'
        mixed_top = _make_valid_scenario_deltas()
        mixed_top["S1"] = {"fleet": {"fleet_size": 9}}
        with self.assertRaises(ValueError):
            apply_scenario_deltas(cfg, rd, mixed_top, "S1")

        # Entry mixing 'deltas' and direct section key
        mixed_entry = _make_valid_scenario_deltas()
        mixed_entry["scenarios"]["S2"]["fleet"] = {"operating_speed_kmh": 35.0}
        with self.assertRaises(ValueError):
            apply_scenario_deltas(cfg, rd, mixed_entry, "S2")

        # Unwrapped entry using 'deltas'
        mixed_unwrapped = {
            "S1": {"deltas": {"fleet": {"fleet_size": 8}}},
            "S5": {"conflict_resolution_rule": APPROVED_S5_CONFLICT_RULE},
        }
        with self.assertRaises(ValueError):
            apply_scenario_deltas(cfg, rd, mixed_unwrapped, "S1")

        # Wrapped vs legacy direct equivalence across S0-S5
        wrapped = _make_valid_scenario_deltas()
        legacy = {
            "S0": {},
            "S1": {"route_data": {"signal_priority_factor": 0.8}},
            "S2": {"fleet": {"operating_speed_kmh": 36.0}},
            "S3": {"fleet": {"fleet_size": 8}},
            "S4": {"dwell": {"boarding_time_per_passenger_s": 1.5}},
            "S5": {
                "compose_from": ["S1", "S2", "S3", "S4"],
                "conflict_resolution_rule": APPROVED_S5_CONFLICT_RULE,
            },
        }
        for sid in ("S0", "S1", "S2", "S3", "S4", "S5"):
            with self.subTest(scenario_id=sid):
                self.assertEqual(
                    apply_scenario_deltas(cfg, rd, wrapped, sid),
                    apply_scenario_deltas(cfg, rd, legacy, sid),
                )


if __name__ == "__main__":
    unittest.main()
