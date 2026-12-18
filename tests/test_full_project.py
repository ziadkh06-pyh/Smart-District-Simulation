def test_export_results_creates_six_deterministic_files(tmp_path):
    from integration.export_results import export_results

    simulation_output = {
        "events": [],
        "passengers": [
            {"passenger_id": "P002"},
            {"passenger_id": "P001"},
        ],
        "positions": [],
        "queues": [],
        "segment_traversals": [],
    }

    metrics = {
        "avg_waiting_time": 5.0,
        "load_factor": 0.5,
    }

    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"

    export_results(simulation_output, metrics, str(first_dir))
    export_results(simulation_output, metrics, str(second_dir))

    expected_files = [
        "simulation_output.json",
        "metrics_summary.json",
        "passengers.csv",
        "positions.csv",
        "queues.csv",
        "segment_traversals.csv",
    ]

    for filename in expected_files:
        first_file = first_dir / filename
        second_file = second_dir / filename

        assert first_file.exists()
        assert second_file.exists()
        assert first_file.read_bytes() == second_file.read_bytes()


def test_full_metrics_and_baseline_comparison():
    import pytest
    from analysis.metrics import compare_to_baseline, compute_full_metrics

    output = {
        "passengers": [{
            "status": "completed",
            "arrival_time_min": 0.0,
            "boarding_time_min": 1.0,
            "alighting_time_min": 5.0,
        }],
        "events": [
            {"event_type": "bus_departure", "stop_id": "ST01", "direction": "outbound",
             "time_min": 0.0, "capacity": 10, "passenger_count": 5},
            {"event_type": "bus_departure", "stop_id": "ST01", "direction": "outbound",
             "time_min": 10.0, "capacity": 10, "passenger_count": 6},
            {"event_type": "bus_departure", "stop_id": "ST01", "direction": "outbound",
             "time_min": 30.0, "capacity": 10, "passenger_count": 7},
        ],
        "queues": [{"total_queue_count": 3}, {"total_queue_count": 5}],
        "segment_traversals": [{"total_time_min": 3.0, "scheduled_time_min": 2.0}],
    }
    metrics = compute_full_metrics(output)
    assert len(metrics) == 17
    assert metrics["avg_in_vehicle_time_min"] == 4.0
    assert metrics["avg_bus_delay_min"] == 1.0
    assert metrics["headway_cv"] == pytest.approx(1 / 3)
    assert metrics["load_factor"] == pytest.approx(0.6)
    assert metrics["avg_passenger_queue"] == 4.0

    comparison = compare_to_baseline(
        {"value": 2.0, "empty": None, "zero": 0.0},
        {"value": 1.0, "empty": 3.0, "zero": 0.0},
    )
    assert comparison["value"] == {"delta": 1.0, "pct_change": 100.0}
    assert comparison["empty"] == {"delta": None, "pct_change": None}
    assert comparison["zero"] == {"delta": 0.0, "pct_change": None}


def test_scenario_runner_full_pipeline_with_task2_profile(tmp_path):
    import csv
    import json
    from pathlib import Path

    from integration.export_results import export_results
    from scenarios.runner import run_scenarios

    profile = Path(__file__).resolve().parents[1] / "data" / "assumption_profile"
    config = json.loads((profile / "baseline_config.json").read_text(encoding="utf-8"))
    route_data = json.loads((profile / "route_data.json").read_text(encoding="utf-8"))
    deltas = json.loads((profile / "scenario_parameters.json").read_text(encoding="utf-8"))
    config_before = json.loads(json.dumps(config))
    route_before = json.loads(json.dumps(route_data))
    deltas_before = json.loads(json.dumps(deltas))

    results = run_scenarios(config, route_data, deltas, num_repeats=2, base_seed=142)

    assert set(results) == {"scenarios", "comparisons"}
    assert set(results["scenarios"]) == {"S0", "S1", "S2", "S3", "S4", "S5"}
    assert set(results["comparisons"]) == {"S1", "S2", "S3", "S4", "S5"}
    for scenario in results["scenarios"].values():
        assert len(scenario["runs"]) == 2
        assert [run["random_seed"] for run in scenario["runs"]] == [142, 143]
        assert len(scenario["runs"][0]["metrics"]) == 17
        assert set(scenario["summary"]) == set(scenario["runs"][0]["metrics"])
    assert len(results["scenarios"]["S0"]["runs"][0]["simulation_output"]["positions"]) == 2166
    assert len(results["scenarios"]["S3"]["runs"][0]["simulation_output"]["positions"]) == 2888
    assert config == config_before
    assert route_data == route_before
    assert deltas == deltas_before

    baseline_run = results["scenarios"]["S0"]["runs"][0]
    first_dir = tmp_path / "export-a"
    second_dir = tmp_path / "export-b"
    first_files = export_results(
        baseline_run["simulation_output"], baseline_run["metrics"], str(first_dir)
    )
    second_files = export_results(
        baseline_run["simulation_output"], baseline_run["metrics"], str(second_dir)
    )
    assert set(first_files) == {
        "simulation_output", "metrics_summary", "passengers", "positions",
        "queues", "segment_traversals",
    }
    for key in first_files:
        assert Path(first_files[key]).read_bytes() == Path(second_files[key]).read_bytes()
    with Path(first_files["positions"]).open(encoding="utf-8", newline="") as stream:
        assert len(list(csv.DictReader(stream))) == 2166
    with Path(first_files["queues"]).open(encoding="utf-8", newline="") as stream:
        assert len(list(csv.DictReader(stream))) == 7220


def test_visualization_apis(tmp_path):
    import json
    from pathlib import Path

    import matplotlib
    matplotlib.use("Agg")

    from simulation import run_simulation
    from visualization.bus_animation import animate_buses
    from visualization.route_view import plot_route

    profile = Path(__file__).resolve().parents[1] / "data" / "assumption_profile"
    config = json.loads((profile / "baseline_config.json").read_text(encoding="utf-8"))
    route_data = json.loads((profile / "route_data.json").read_text(encoding="utf-8"))
    output = run_simulation(config, route_data, "S0", "visualization", 142)
    figure = plot_route(config, route_data, output["positions"], 0.0)
    assert figure is not None

    animation_rows = [
        row for row in output["positions"]
        if row["bus_id"] == "B01" and row["time_min"] in (0.0, 0.5)
    ]
    gif_path = animate_buses(
        config, route_data, animation_rows, str(tmp_path / "buses.gif")
    )
    assert Path(gif_path).is_file()
    assert Path(gif_path).stat().st_size > 0


def test_runner_enforces_s5_rule_rejects_mixed_wrappers_and_matches_legacy():
    import copy
    import json
    from pathlib import Path
    import pytest

    from models import APPROVED_S5_CONFLICT_RULE, PENDING_APPROVAL_SENTINEL
    from scenarios.runner import run_scenarios

    profile = Path(__file__).resolve().parents[1] / "data" / "assumption_profile"
    config = json.loads((profile / "baseline_config.json").read_text(encoding="utf-8"))
    route_data = json.loads((profile / "route_data.json").read_text(encoding="utf-8"))
    wrapped = json.loads((profile / "scenario_parameters.json").read_text(encoding="utf-8"))

    # Missing, pending, and unsupported S5 rules must fail before simulation
    missing_rule = copy.deepcopy(wrapped)
    missing_rule["scenarios"]["S5"].pop("conflict_resolution_rule")
    with pytest.raises(ValueError):
        run_scenarios(config, route_data, missing_rule, num_repeats=1, base_seed=142)

    pending_rule = copy.deepcopy(wrapped)
    pending_rule["scenarios"]["S5"]["conflict_resolution_rule"] = PENDING_APPROVAL_SENTINEL
    with pytest.raises(ValueError):
        run_scenarios(config, route_data, pending_rule, num_repeats=1, base_seed=142)

    bad_rule = copy.deepcopy(wrapped)
    bad_rule["scenarios"]["S5"]["conflict_resolution_rule"] = "first_wins"
    with pytest.raises(ValueError):
        run_scenarios(config, route_data, bad_rule, num_repeats=1, base_seed=142)

    # Mixed wrapper format must fail with ValueError
    mixed = copy.deepcopy(wrapped)
    mixed["S1"] = {"fleet": {"fleet_size": 7}}
    with pytest.raises(ValueError):
        run_scenarios(config, route_data, mixed, num_repeats=1, base_seed=142)

    # Legacy direct format and canonical wrapped format produce equivalent results
    legacy = {
        scenario_id: copy.deepcopy(wrapped["scenarios"][scenario_id]["deltas"])
        for scenario_id in ("S0", "S1", "S2", "S3", "S4")
    }
    legacy["S5"] = {
        "compose_from": ["S1", "S2", "S3", "S4"],
        "conflict_resolution_rule": APPROVED_S5_CONFLICT_RULE,
    }

    wrapped_res = run_scenarios(config, route_data, wrapped, num_repeats=1, base_seed=142)
    legacy_res = run_scenarios(config, route_data, legacy, num_repeats=1, base_seed=142)
    assert wrapped_res["comparisons"] == legacy_res["comparisons"]
    for sid in ("S0", "S1", "S2", "S3", "S4", "S5"):
        assert wrapped_res["scenarios"][sid]["summary"] == legacy_res["scenarios"][sid]["summary"]


def test_runner_helpers_deep_copy_s5_and_summary():
    import pytest
    from scenarios.runner import (
        _apply_overrides,
        _merge_s5_overrides,
        _summarize_runs,
    )

    baseline = {"fleet": {"fleet_size": 6}}
    updated = _apply_overrides(baseline, {"fleet": {"fleet_size": 8}})
    assert baseline["fleet"]["fleet_size"] == 6
    assert updated["fleet"]["fleet_size"] == 8

    deltas = {
        "S1": {"fleet": {"fleet_size": 8}},
        "S2": {"fleet": {"fleet_size": 8}},
    }
    assert _merge_s5_overrides(deltas) == {"fleet": {"fleet_size": 8}}

    conflicting = {
        "S1": {"fleet": {"fleet_size": 8}},
        "S2": {"fleet": {"fleet_size": 10}},
    }
    with pytest.raises(ValueError):
        _merge_s5_overrides(conflicting)

    runs = [
        {"metrics": {"waiting_time": 10.0}},
        {"metrics": {"waiting_time": 20.0}},
    ]
    result = _summarize_runs(runs)
    assert result["waiting_time"]["mean"] == 15.0
    assert result["waiting_time"]["min"] == 10.0
    assert result["waiting_time"]["max"] == 20.0
    assert result["waiting_time"]["count"] == 2
    assert result["waiting_time"]["std"] == pytest.approx(7.0710678)

    none_runs = [
        {"metrics": {"waiting_time": None}},
        {"metrics": {"waiting_time": None}},
    ]
    none_result = _summarize_runs(none_runs)
    assert none_result["waiting_time"]["mean"] is None
    assert none_result["waiting_time"]["std"] is None
    assert none_result["waiting_time"]["count"] == 0


def test_s3_and_s5_8bus_uniform_dispatch_spacing() -> None:
    import json
    from pathlib import Path
    from analysis.metrics import compute_full_metrics
    from models import apply_scenario_deltas
    from simulation.engine import run_simulation

    prof = Path(__file__).resolve().parents[1] / "data" / "assumption_profile"
    base_cfg = json.loads((prof / "baseline_config.json").read_text(encoding="utf-8"))
    base_route = json.loads((prof / "route_data.json").read_text(encoding="utf-8"))
    scen_params = json.loads((prof / "scenario_parameters.json").read_text(encoding="utf-8"))

    cfg_s0, rd_s0 = apply_scenario_deltas(base_cfg, base_route, scen_params, "S0")
    out_s0 = run_simulation(config=cfg_s0, route_data=rd_s0, scenario_id="S0", run_id="S0_142", random_seed=142)
    m_s0 = compute_full_metrics(out_s0)

    for sid in ("S3", "S5"):
        cfg, rd = apply_scenario_deltas(base_cfg, base_route, scen_params, sid)
        assert cfg["fleet"]["fleet_size"] == 8
        assert cfg["fleet"]["departure_schedule_min"] == [0, 10, 20, 30, 0, 10, 20, 30]
        out = run_simulation(config=cfg, route_data=rd, scenario_id=sid, run_id=f"{sid}_142", random_seed=142)
        m = compute_full_metrics(out)
        assert m["headway_cv"] < 0.15
        assert m["avg_waiting_time_min"] < m_s0["avg_waiting_time_min"]
