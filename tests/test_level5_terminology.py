from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

from platform_shell.level5_terminology import (
    LEVEL5_SCENARIO_LABELS,
    scenario_display_label,
    scenario_id_from_display,
)
from visualization.urban_app import UrbanVisualizationApp


def test_level5_scenario_display_preserves_worker_ids() -> None:
    assert LEVEL5_SCENARIO_LABELS == {
        "S1": "S1 — Low Traffic Input",
        "S2": "S2 — Normal Traffic Input",
        "S3": "S3 — Peak Traffic Input",
        "S4": "S4 — Oversaturated Traffic Input",
        "F3": "Normal Day — Full-Day Traffic & Transit",
        "HIGH_PASSENGER_DEMAND": "High Passenger Demand",
        "HIGH_CAR_DEMAND": "High Car Demand",
    }
    for scenario_id, label in LEVEL5_SCENARIO_LABELS.items():
        assert scenario_display_label(scenario_id) == label
        assert scenario_id_from_display(label, "S3") == scenario_id
    assert scenario_id_from_display("unknown display value", "S2") == "S2"


def test_standalone_viewer_selection_stores_original_scenario_id() -> None:
    viewer_dir = (
        Path(__file__).resolve().parents[1]
        / "smart_district_sumo"
        / "v5_adaptive_signals"
        / "v5_2d_viewer"
    )
    sys.path.insert(0, str(viewer_dir))
    try:
        viewer_module = importlib.import_module("smart_district_2d_viewer")
        app = viewer_module.SmartDistrict2DViewerApp.__new__(viewer_module.SmartDistrict2DViewerApp)
        app.scenario_display_var = SimpleNamespace(get=lambda: "S4 — Oversaturated Traffic Input")
        class FakeVar:
            value = "S1"

            def get(self) -> str:
                return self.value

            def set(self, value: str) -> None:
                self.value = value

        app.scenario_var = FakeVar()
        app._on_scenario_selected()
        assert app.scenario_var.value == "S4"
    finally:
        sys.path.remove(str(viewer_dir))


def test_level4_dashboard_wording_keeps_passenger_demand_not_simulated() -> None:
    class Value:
        text = ""

        def set(self, text: str) -> None:
            self.text = text

    level4 = SimpleNamespace(
        summary_metrics=lambda _time: {
            "route_status": {
                "R1": {"in_transit": 1, "dwelling": 0},
                "R2": {"in_transit": 0, "dwelling": 0},
                "R3": {"in_transit": 0, "dwelling": 0},
            },
            "route_headways": {route: {"jct_avg": None} for route in ("R1", "R2", "R3")},
            "avg_signal_wait_s": None,
            "min_layover_min": None,
            "active_buses": 1,
            "total_buses": 6,
            "layover_buses": 5,
            "departed_trips_by_time": 1,
            "completed_trips": 0,
        }
    )
    app = SimpleNamespace(
        layout_mode="x_junction",
        session=SimpleNamespace(level4_sim=level4),
        metrics_var=Value(),
    )
    UrbanVisualizationApp._update_metrics_summary(app, 0.0)
    assert "Passenger Demand Not Simulated" in app.metrics_var.text
    assert "Minimum Completed Terminal Layover (min)" in app.metrics_var.text
    assert "Passenger Count" not in app.metrics_var.text
