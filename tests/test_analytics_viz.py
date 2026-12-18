import json
from analytics_viz.level4_charts import (
    plot_level4_signal_analysis,
    plot_level4_trip_timeline,
    plot_level4_headways,
    plot_level4_route_performance,
)

from analytics_viz.charts import (
    plot_operational_summary,
    plot_route_comparison,
)


def test_signal_analysis_empty_data():
    result = plot_level4_signal_analysis([], [])
    assert result.available is False
    assert result.figure is None


def test_trip_timeline_empty_data():
    result = plot_level4_trip_timeline([])
    assert result.available is False
    assert result.figure is None


def test_headways_empty_data():
    result = plot_level4_headways([])
    assert result.available is False
    assert result.figure is None


def test_route_performance_empty_data():
    result = plot_level4_route_performance([])
    assert result.available is False
    assert result.figure is None


def test_route_comparison_empty_data():
    result = plot_route_comparison([], level_mode="L1")
    assert result.available is False
    assert result.figure is None


def test_operational_summary_empty_data():
    result = plot_operational_summary([], level_mode="L1")
    assert result.available is False
    assert result.figure is None


def test_operational_summary_percentages():
    data = [
        {
            "travel_time_min": 60,
            "signal_delay_min": 20,
            "dwell_time_min": 20,
        }
    ]

    result = plot_operational_summary(data, level_mode="L1")

    assert result.available is True
    assert result.figure is not None

    import matplotlib.pyplot as plt
    plt.close(result.figure)


def test_level4_operational_summary():
    data = [
        {
            "dep_time_min": 0,
            "term_arr_min": 10,
            "signal_wait_min": 2,
            "actual_layover_min": 3,
            "stops_count": 4,
        }
    ]

    result = plot_operational_summary(data, level_mode="L4")

    assert result.available is True
    assert result.figure is not None

    import matplotlib.pyplot as plt
    plt.close(result.figure)
    import json
from pathlib import Path
from analytics_viz.loaders import _read_json, _read_csv


def test_read_json(tmp_path):
    file_path = tmp_path / "test.json"
    file_path.write_text(
        json.dumps({"buses": 5}),
        encoding="utf-8",
    )

    result = _read_json(file_path)

    assert result["buses"] == 5
def test_read_csv(tmp_path):
    file_path = tmp_path / "test.csv"
    file_path.write_text(
        "bus_id,speed\nB1,40\nB2,50\n",
        encoding="utf-8",
    )

    result = _read_csv(file_path)

    assert len(result) == 2
    assert result[0]["bus_id"] == "B1"
    assert result[0]["speed"] == 40


def test_level4_route_performance_with_data():
    import matplotlib.pyplot as plt
    from analytics_viz.level4_charts import plot_level4_route_performance

    trips = [
        {
            "route_id": route,
            "dep_time_min": 0,
            "term_arr_min": 20,
            "jct_enter_min": 5,
            "signal_wait_min": 1.5,
            "actual_layover_min": 4,
        }
        for route in ["R1", "R2", "R3"]
    ]

    result = plot_level4_route_performance(trips)

    assert result.available is True
    assert result.figure is not None
    assert len(result.figure.axes) == 4

    assert "_trip_duration" not in trips[0]

    plt.close(result.figure)
def test_legacy_kpi_cards_with_data():
    from analytics_viz.kpis import build_legacy_kpi_cards

    metrics = {
        "avg_waiting_time_min": 5,
        "completed_passengers": 10,
    }
    baseline = {
        "avg_waiting_time_min": 4,
    }
    breakdown = {
        "avg_signal_delay_s": 12,
    }

    cards = build_legacy_kpi_cards(metrics, breakdown, baseline)
    by_id = {card.kpi_id: card for card in cards}

    assert len(cards) == 9
    assert by_id["avg_waiting_time_min"].available is True
    assert by_id["avg_waiting_time_min"].raw_value == 5
    assert by_id["avg_waiting_time_min"].delta_display == "+25.0% vs S0"
    assert by_id["avg_signal_delay_s"].raw_value == 12
    assert by_id["avg_journey_time_min"].available is False


def test_level4_kpi_cards_with_data():
    from analytics_viz.kpis import build_level4_kpi_cards

    metrics = {
        "active_buses": 4,
        "total_buses": 6,
        "completed_trips": 8,
        "avg_signal_wait_s": 15,
    }

    cards = build_level4_kpi_cards(metrics, scope="so_far")
    by_id = {card.kpi_id: card for card in cards}

    assert len(cards) == 10
    assert by_id["active_buses"].raw_value == 4
    assert by_id["active_buses"].available is True
    assert by_id["total_buses"].raw_value == 6

    assert by_id["avg_waiting_time_min"].available is False
    assert by_id["avg_waiting_time_min"].value_display == "N/A"
    assert by_id["completed_passengers"].value_display == "N/A"
def test_load_legacy_bundle(tmp_path):
    import json
    from analytics_viz.loaders import load_legacy_bundle

    (tmp_path / "simulation_output.json").write_text(
        json.dumps({"passengers": [], "events": []}),
        encoding="utf-8",
    )
    (tmp_path / "metrics_summary.json").write_text(
        json.dumps({"completed_passengers": 10}),
        encoding="utf-8",
    )

    for name in [
        "passengers.csv",
        "positions.csv",
        "queues.csv",
        "segment_traversals.csv",
    ]:
        (tmp_path / name).write_text("id,value\n1,5\n", encoding="utf-8")

    result = load_legacy_bundle(str(tmp_path))
    assert result["level_mode"] == "legacy"
    assert result["metrics"]["completed_passengers"] == 10
    assert len(result["passengers"]) == 1


def test_load_level4_bundle(tmp_path):
    import json
    from analytics_viz.loaders import load_level4_bundle

    (tmp_path / "level4_simulation_output.json").write_text(
        json.dumps({}), encoding="utf-8"
    )
    (tmp_path / "level4_metrics_summary.json").write_text(
        json.dumps({"completed_trips": 5}), encoding="utf-8"
    )

    for name in [
        "level4_routes_stops.csv",
        "level4_trips.csv",
        "level4_headways.csv",
        "level4_signal_phases.csv",
    ]:
        (tmp_path / name).write_text("id,value\n1,5\n", encoding="utf-8")

    result = load_level4_bundle(str(tmp_path))
    assert result["level_mode"] == "level4"
    assert result["metrics"]["completed_trips"] == 5
    assert len(result["trips"]) == 1


def test_normalize_level4_run():
    from analytics_viz.loaders import normalize_level4_run

    class FakeSimulation:
        def summary_metrics(self, time_min):
            return {"completed_trips": 3}

    result = normalize_level4_run(FakeSimulation(), time_min=30)

    assert result["level_mode"] == "level4"
    assert result["scope"] == "so_far"
    assert result["time_min"] == 30
    assert result["metrics"]["completed_trips"] == 3
    assert result["passengers"] == []
def test_scenario_comparison_with_data():
    import matplotlib.pyplot as plt
    from analytics_viz.charts import plot_scenario_comparison

    data = {
        "S0": {"avg_waiting_time_min": 10},
        "S1": {"avg_waiting_time_min": 8},
        "S2": {"avg_waiting_time_min": 6},
    }

    result = plot_scenario_comparison(data, "avg_waiting_time_min")

    assert result.available is True
    assert result.figure is not None
    assert len(result.figure.axes) == 1
    plt.close(result.figure)


def test_scenario_comparison_rejects_level4():
    from analytics_viz.charts import plot_scenario_comparison

    result = plot_scenario_comparison(
        {"level_mode": "level4"},
        "avg_waiting_time_min",
    )

    assert result.available is False
def test_passenger_waiting_distribution_with_data():
    import matplotlib.pyplot as plt
    from analytics_viz.charts import plot_passenger_waiting_distribution

    passengers = [
        {"arrival_time_min": 0, "boarding_time_min": 5},
        {"arrival_time_min": 2, "boarding_time_min": 8},
        {"arrival_time_min": 4, "boarding_time_min": None},
    ]

    metrics = {"avg_waiting_time_min": 5.5}

    result = plot_passenger_waiting_distribution(passengers, metrics)

    assert result.available is True
    assert result.figure is not None
def test_journey_time_analysis_with_data():
    import matplotlib.pyplot as plt
    from analytics_viz.charts import plot_journey_time_analysis

    passengers = [
        {
            "status": "completed",
            "arrival_time_min": 0,
            "boarding_time_min": 5,
            "alighting_time_min": 20,
        },
        {
            "status": "completed",
            "arrival_time_min": 2,
            "boarding_time_min": 7,
            "alighting_time_min": 25,
        },
    ]

    metrics = {
        "avg_waiting_time_min": 5,
        "avg_in_vehicle_time_min": 16.5,
        "avg_journey_time_min": 20,
        "p95_journey_time_min": 23,
    }

    result = plot_journey_time_analysis(passengers, metrics)

    assert result.available is True
    assert result.figure is not None
    assert len(result.figure.axes) == 2
    plt.close(result.figure)
def test_passenger_completion_with_data():
    import matplotlib.pyplot as plt
    from analytics_viz.charts import plot_passenger_completion

    metrics = {
        "arrived_passengers": 100,
        "boarded_passengers": 80,
        "completed_passengers": 60,
        "waiting_passengers": 15,
        "unboarded_passengers": 5,
    }

    result = plot_passenger_completion(metrics)

    assert result.available is True
    assert result.figure is not None
    assert len(result.figure.axes) == 2

    title = result.figure.axes[1].get_title()
    assert "60.0%" in title
    plt.close(result.figure)
def test_bus_delay_by_segment_with_data():
    import matplotlib.pyplot as plt
    from analytics_viz.charts import plot_bus_delay_by_segment

    segment_traversals = [
        {
            "segment_index": 1,
            "total_time_min": 15,
            "scheduled_time_min": 10,
            "signal_delay_min": 2,
        },
        {
            "segment_index": 1,
            "total_time_min": 13,
            "scheduled_time_min": 10,
            "signal_delay_min": 1,
        },
        {
            "segment_index": 2,
            "total_time_min": 14,
            "scheduled_time_min": 10,
            "signal_delay_min": 3,
        },
    ]

    result = plot_bus_delay_by_segment(segment_traversals)

    assert result.available is True
    assert result.figure is not None
    assert len(result.figure.axes) == 1

    ax = result.figure.axes[0]
    assert len(ax.patches) == 4

    plt.close(result.figure)
def test_route_comparison_with_data():
    import matplotlib.pyplot as plt
    from analytics_viz.charts import plot_route_comparison

    records = [
        {
            "route_id": "R1",
            "status": "completed",
            "journey_time_min": 20,
            "waiting_time_min": 5,
            "delay_min": 2,
        },
        {
            "route_id": "R1",
            "status": "completed",
            "journey_time_min": 30,
            "waiting_time_min": 7,
            "delay_min": 4,
        },
        {
            "route_id": "R2",
            "status": "waiting",
            "journey_time_min": 25,
            "waiting_time_min": 8,
            "delay_min": 3,
        },
    ]

    result = plot_route_comparison(records, level_mode="legacy")

    assert result.available is True
    assert result.figure is not None
    assert len(result.figure.axes) == 3

    journey_bars = result.figure.axes[0].patches
    assert journey_bars[0].get_height() == 25
    assert journey_bars[1].get_height() == 25

    plt.close(result.figure)
def test_level4_signal_analysis_with_data_and_cutoff():
    import matplotlib.pyplot as plt
    from analytics_viz.level4_charts import plot_level4_signal_analysis

    trips = [
        {
            "bus_id": "B1",
            "route_id": "R1",
            "direction": "North",
            "jct_enter_min": 5,
            "signal_wait_min": 0.5,
        },
        {
            "bus_id": "B2",
            "route_id": "R2",
            "direction": "South",
            "jct_enter_min": 15,
            "signal_wait_min": 1,
        },
    ]

    signal_phases = [
        {"phase_name": "Phase 1", "start_sec": 0, "end_sec": 30},
        {"phase_name": "Phase 2", "start_sec": 30, "end_sec": 60},
        {"phase_name": "Phase 3", "start_sec": 60, "end_sec": 90},
        {"phase_name": "Phase 4", "start_sec": 90, "end_sec": 120},
    ]

    result = plot_level4_signal_analysis(
        trips,
        signal_phases,
        max_time_min=10,
    )

    assert result.available is True
    assert result.figure is not None
    assert len(result.figure.axes) == 2

    bus_labels = [
        label.get_text()
        for label in result.figure.axes[1].get_yticklabels()
    ]

    assert any("B1" in label for label in bus_labels)
    assert not any("B2" in label for label in bus_labels)

    plt.close(result.figure)

def test_level4_trip_timeline_with_cutoff():
    import matplotlib.pyplot as plt
    from analytics_viz.level4_charts import plot_level4_trip_timeline

    trips = [
        {
            "bus_id": "B01",
            "dep_time_min": 5,
            "term_arr_min": 20,
            "jct_enter_min": 8,
            "jct_exit_min": 10,
            "actual_layover_min": 5,
        },
        {
            "bus_id": "B02",
            "dep_time_min": 15,
            "term_arr_min": 25,
        },
    ]

    result = plot_level4_trip_timeline(
        trips,
        max_time_min=10,
    )

    assert result.available is True
    assert result.figure is not None
    assert len(result.figure.axes) == 1

    ax = result.figure.axes[0]
    assert ax.get_xlim() == (0, 10)

    plt.close(result.figure)


def test_real_engine_layout_modes_and_level4_operational_summary(tmp_path):
    import json
    from pathlib import Path
    import matplotlib.pyplot as plt
    from analytics_viz import charts, loaders
    from analysis.metrics import compute_full_metrics
    from models import apply_scenario_deltas
    from simulation.engine import run_simulation
    from visualization.level4_export import export_level4_results
    from visualization.level4_network import Level4NetworkSimulation
    from visualization.urban_model import compute_operational_breakdown

    prof = Path(__file__).resolve().parents[1] / "data" / "assumption_profile"
    bcfg = json.loads((prof / "baseline_config.json").read_text(encoding="utf-8"))
    brt = json.loads((prof / "route_data.json").read_text(encoding="utf-8"))
    sp = json.loads((prof / "scenario_parameters.json").read_text(encoding="utf-8"))
    cfg, rd = apply_scenario_deltas(bcfg, brt, sp, "S0")
    out = run_simulation(config=cfg, route_data=rd, scenario_id="S0", run_id="S0_142", random_seed=142)
    bd = compute_operational_breakdown(out)

    # Legacy real layout_mode ("straight") works for both route_comparison & operational_summary
    res_rt = charts.plot_route_comparison(out["segment_traversals"], level_mode="straight")
    assert res_rt.available is True and res_rt.figure is not None
    plt.close(res_rt.figure)

    res_ops_leg = charts.plot_operational_summary(
        {"segment_traversals": out["segment_traversals"], "breakdown": bd},
        level_mode="straight",
    )
    assert res_ops_leg.available is True and res_ops_leg.figure is not None
    plt.close(res_ops_leg.figure)

    # Level 4 real exported trips ("x_junction") work without stops_count column and without double-counting
    sim4 = Level4NetworkSimulation(horizon_min=180.0)
    export_level4_results(sim4, str(tmp_path / "l4"), generated_at_utc="2026-12-08T00:00:00+00:00")
    l4b = loaders.load_level4_bundle(str(tmp_path / "l4"))
    res_ops_l4 = charts.plot_operational_summary(l4b["trips"], level_mode="x_junction")
    assert res_ops_l4.available is True and res_ops_l4.figure is not None
    plt.close(res_ops_l4.figure)
