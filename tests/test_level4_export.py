import csv
import json
from pathlib import Path
import sys

import pytest

from visualization.level4_export import (
    LEVEL4_CSV_COLUMNS,
    LEVEL4_SCHEMA_VERSION,
    LEVEL4_SIMULATION_LEVEL,
    export_level4_results,
)
from visualization.level4_network import Level4NetworkSimulation


def test_level4_export_creates_six_deterministic_files_and_roundtrips(tmp_path: Path) -> None:
    sim = Level4NetworkSimulation(horizon_min=180.0)
    ts = "2026-12-07T00:00:00+00:00"

    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"
    files_a = export_level4_results(sim, str(dir_a), generated_at_utc=ts)
    files_b = export_level4_results(sim, str(dir_b), generated_at_utc=ts)

    expected_keys = {
        "level4_simulation_output",
        "level4_metrics_summary",
        "level4_routes_stops",
        "level4_trips",
        "level4_headways",
        "level4_signal_phases",
    }
    assert set(files_a.keys()) == expected_keys
    assert set(files_b.keys()) == expected_keys

    # Byte-for-byte determinism across runs
    for key in expected_keys:
        assert Path(files_a[key]).read_text(encoding="utf-8") == Path(files_b[key]).read_text(encoding="utf-8")

    # JSON schema, metadata, and round-trip consistency
    sim_json = json.loads(Path(files_a["level4_simulation_output"]).read_text(encoding="utf-8"))
    met_json = json.loads(Path(files_a["level4_metrics_summary"]).read_text(encoding="utf-8"))

    assert sim_json["schema_version"] == LEVEL4_SCHEMA_VERSION
    assert sim_json["simulation_level"] == LEVEL4_SIMULATION_LEVEL
    assert sim_json["horizon_min"] == 180.0
    assert sim_json["generated_at_utc"] == ts
    assert len(sim_json["stops"]) == 12
    assert set(sim_json["routes"].keys()) == {"R1", "R2", "R3"}
    assert len(sim_json["fleet"]) == 6
    assert len(sim_json["signal_phases"]) == 4
    assert len(sim_json["trips"]) == len(sim.trip_records)

    assert met_json["schema_version"] == LEVEL4_SCHEMA_VERSION
    assert met_json["simulation_level"] == LEVEL4_SIMULATION_LEVEL
    assert met_json["metric_scope"] == "full_run"
    assert met_json["horizon_min"] == 180.0
    assert met_json["generated_at_utc"] == ts

    expected_full = sim.summary_metrics(180.0)
    ops = met_json["fleet_and_operations"]
    assert ops["total_buses"] == expected_full["total_buses"]
    assert ops["completed_trips"] == expected_full["completed_trips"]
    assert ops["avg_signal_wait_s"] == expected_full["avg_signal_wait_s"]
    assert ops["min_layover_min"] == expected_full["min_layover_min"]

    # Passenger metrics must be explicitly unavailable (never fabricated)
    pax = met_json["passenger_metrics"]
    assert pax["status"] == "unavailable"
    assert pax["avg_waiting_time_min"] is None
    assert pax["avg_journey_time_min"] is None
    assert pax["completed_passengers"] is None

    # CSV round-trip checks
    with Path(files_a["level4_routes_stops"]).open("r", encoding="utf-8", newline="") as f:
        rs_rows = list(csv.DictReader(f))
        assert f.seek(0) == 0
    assert len(rs_rows) == 36  # 3 routes * 2 directions * 6 stops

    with Path(files_a["level4_trips"]).open("r", encoding="utf-8", newline="") as f:
        trip_rows = list(csv.DictReader(f))
    assert len(trip_rows) == len(sim.trip_records)
    assert list(trip_rows[0].keys()) == LEVEL4_CSV_COLUMNS["level4_trips"]
    # Boundary trips without a subsequent departure must serialize None layover as ""
    assert any(r["actual_layover_min"] == "" for r in trip_rows)

    with Path(files_a["level4_headways"]).open("r", encoding="utf-8", newline="") as f:
        hw_rows = list(csv.DictReader(f))
    assert len(hw_rows) == 6  # 3 routes * 2 directions
    r3_ob = next(r for r in hw_rows if r["route_id"] == "R3" and r["direction"] == "outbound")
    assert float(r3_ob["jct_min"]) == pytest.approx(24.09, abs=1e-2)
    assert float(r3_ob["jct_max"]) == pytest.approx(25.91, abs=1e-2)

    with Path(files_a["level4_signal_phases"]).open("r", encoding="utf-8", newline="") as f:
        sig_rows = list(csv.DictReader(f))
    assert len(sig_rows) == 4


def test_level4_export_handles_short_horizon_optional_nones_and_errors(tmp_path: Path) -> None:
    # Short 10-min horizon: < 2 crossings, so headway min/max/avg and min_layover_min are None
    short_sim = Level4NetworkSimulation(horizon_min=10.0)
    files = export_level4_results(short_sim, str(tmp_path / "short"), generated_at_utc="2026-12-07T00:00:00+00:00")
    met = json.loads(Path(files["level4_metrics_summary"]).read_text(encoding="utf-8"))
    assert met["fleet_and_operations"]["min_layover_min"] is None

    with Path(files["level4_headways"]).open("r", encoding="utf-8", newline="") as f:
        hw_rows = list(csv.DictReader(f))
    assert all(r["jct_avg"] == "" for r in hw_rows)

    with pytest.raises(TypeError):
        export_level4_results("not_a_sim", str(tmp_path))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        export_level4_results(short_sim, 123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        export_level4_results(short_sim, "   ")

    # Exporter module must remain independent of Tkinter and UI modules
    import ast

    tree = ast.parse(Path("visualization/level4_export.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert "tkinter" not in imported
    assert "visualization.urban_app" not in imported
    assert "visualization.urban_renderer" not in imported
