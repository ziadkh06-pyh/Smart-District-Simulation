"""Demand-scenario and saved comparison tests; never launch SUMO/TraCI."""

from __future__ import annotations

import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
INPUTS = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_visual_preview" / "inputs"
for _path in (str(ROOT), str(VIEWER_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from PySide6.QtWidgets import QApplication  # noqa: E402

from platform_qt.live_production import make_production_controller_factory  # noqa: E402
from platform_qt.scenario_comparison_page import ScenarioComparisonPage  # noqa: E402
from platform_qt.scenario_definitions import build_scenario_configuration  # noqa: E402
from platform_qt._bundle import load_platform_module  # noqa: E402

RunStore = load_platform_module("run_store").RunStore


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


def test_scenario_configs_are_independent_and_fingerprint_changes():
    pax = build_scenario_configuration("HIGH_PASSENGER_DEMAND", 50)
    car = build_scenario_configuration("HIGH_CAR_DEMAND", 50)
    baseline = build_scenario_configuration("F3", 0)

    assert pax["base_route_scenario_id"] == car["base_route_scenario_id"] == baseline["base_route_scenario_id"] == "F3"
    assert pax["passenger_demand"]["rates_per_min"] == {"B1": 3.0, "B2": 3.0, "B3": 1.5}
    assert pax["car_demand"]["added_vehicle_count"] == 0
    assert car["passenger_demand"]["rates_per_min"] == baseline["passenger_demand"]["rates_per_min"]
    assert car["car_demand"]["baseline_vehicle_count"] == 1515
    assert car["car_demand"]["added_vehicle_count"] == 758
    assert pax["configuration_fingerprint"] != build_scenario_configuration("HIGH_PASSENGER_DEMAND", 75)["configuration_fingerprint"]


@pytest.mark.parametrize(
    ("scenario", "percent", "expected_rates", "expected_extra"),
    [
        ("F3", 0, {"B1": 2.0, "B2": 2.0, "B3": 1.0}, False),
        ("HIGH_PASSENGER_DEMAND", 50, {"B1": 3.0, "B2": 3.0, "B3": 1.5}, False),
        ("HIGH_CAR_DEMAND", 50, {"B1": 2.0, "B2": 2.0, "B3": 1.0}, True),
    ],
)
def test_production_factory_keeps_f3_routes_and_applies_only_selected_axis(
    tmp_path, monkeypatch, scenario, percent, expected_rates, expected_extra,
):
    import platform_qt.live_production as production
    import fullday_demand

    profile = SimpleNamespace(profile_id="j2_accepted_v5")

    class DemandConfig:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class FakeDemandModule:
        ContinuousDemandConfig = DemandConfig

        @staticmethod
        def effective_passenger_profile(base_scenario, requested):
            assert base_scenario == "F3"
            return "fullday_pax"

        @staticmethod
        def generate_continuous_passenger_route_xml(_profile, *, output_path, config, simulation_end_s, scenario, bus_routes_xml):
            assert scenario == "F3"
            assert config.profile == "fullday_pax"
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text("<routes />", encoding="utf-8")
            return output_path, {"total_passengers": 123, "seed": config.seed}

    class FakeWorker:
        RUN_OUTPUTS_ROOT = tmp_path / "run_outputs"
        PREVIEW_INPUTS_DIR = INPUTS

        @staticmethod
        def bus_routes_path_for_scenario(scenario):
            assert scenario == "F3"
            return INPUTS / "bus_routes_fullday.rou.xml"

        @staticmethod
        def SumoLiveController(**kwargs):
            return SimpleNamespace(**kwargs)

    modules = {
        "network_profiles": SimpleNamespace(
            DEFAULT_PROFILE_ID="j2_accepted_v5",
            get_network_profile=lambda _pid: profile,
        ),
        "sumo_passenger_demand": FakeDemandModule,
        "sumo_live_worker": FakeWorker,
        "fullday_demand": fullday_demand,
    }
    monkeypatch.setattr(production, "load_viewer_module", lambda name: modules[name])
    shared = {}
    controller = make_production_controller_factory(
        scenario=scenario,
        scenario_config={"increase_percent": percent},
        shared=shared,
    )()

    assert controller.scenario == "F3"
    assert controller.profile_id == "j2_accepted_v5"
    assert controller.enable_passengers is True
    assert shared["rates_per_min"] == expected_rates
    assert (controller.car_demand_route_xml is not None) is expected_extra
    if expected_extra:
        added = ET.parse(controller.car_demand_route_xml).getroot().findall("vehicle")
        assert len(added) == 758
        assert Path(shared["effective_run_configuration"]["car_demand"]["source_file"]) == INPUTS / "routes_F3_fullday.rou.xml"
    assert shared["effective_run_configuration"]["configuration_fingerprint"]
    assert Path(shared["run_directory"]).exists()


def _saved_run(store, scenario_id, percent, *, status="completed", speed=10.0, wait=20.0, completed=40):
    config = build_scenario_configuration(scenario_id, percent)
    config["passengers_enabled"] = True
    if scenario_id == "HIGH_CAR_DEMAND":
        config["car_demand"]["source_sha256"] = config["baseline_assets_sha256"]["cars"]
    record = store.create_run(
        "level5", scenario_id=scenario_id, run_configuration=config,
        metadata={"passenger_summary": {"completed_total": completed}},
    )
    return store.finish_run(
        record.run_id, status,
        available_metrics={"car_mean_speed_mps": speed, "car_mean_wait_s": wait, "peak_waiting_queue": 6},
    )


def test_numeric_comparison_reads_latest_completed_matching_saved_runs(tmp_path, qapp):
    store = RunStore(tmp_path / "runs.sqlite3")
    passenger = _saved_run(store, "HIGH_PASSENGER_DEMAND", 50, speed=10, wait=20, completed=80)
    car = _saved_run(store, "HIGH_CAR_DEMAND", 50, speed=12, wait=15, completed=60)
    page = ScenarioComparisonPage(
        store_factory=lambda: store,
    )
    page.scenario_a_combo.setCurrentIndex(page.scenario_a_combo.findData(passenger.run_id))
    page.scenario_b_combo.setCurrentIndex(page.scenario_b_combo.findData(car.run_id))

    assert page.table.rowCount() == 9
    assert page.table.item(0, 1).text() == "10 m/s"
    assert page.table.item(0, 2).text() == "12 m/s"
    assert page.table.item(0, 3).text() == "2 m/s"
    assert page.table.item(0, 4).text() == "20.00%"
    assert page.table.item(0, 5).text() == "High Car Demand (+50%)"
    completed_row = next(r for r in range(page.table.rowCount()) if page.table.item(r, 0).text() == "Passengers completed")
    assert page.table.item(completed_row, 5).text() == "—"
    assert page.status_label.text().startswith("A:")


def test_comparison_refresh_lists_new_completed_runs_and_all_three_scenarios(tmp_path, qapp):
    store = RunStore(tmp_path / "runs.sqlite3")
    first = _saved_run(store, "F3", 0)
    page = ScenarioComparisonPage(store_factory=lambda: store)
    assert page.table.rowCount() == 0
    second = _saved_run(store, "HIGH_PASSENGER_DEMAND", 50)
    page.refresh_comparison()
    assert page.scenario_a_combo.count() == 3  # prompt + both saved completed runs
    assert page.scenario_a_combo.findData(first.run_id) > 0
    assert page.scenario_a_combo.findData(second.run_id) > 0
    assert "Run A" not in page.status_label.text()


def test_comparison_excludes_failed_and_stale_configurations(tmp_path, qapp):
    store = RunStore(tmp_path / "runs.sqlite3")
    _saved_run(store, "HIGH_PASSENGER_DEMAND", 50, status="failed")
    _saved_run(store, "HIGH_CAR_DEMAND", 50)
    stale_config = build_scenario_configuration("HIGH_PASSENGER_DEMAND", 50)
    stale_config["configuration_fingerprint"] = "stale-fingerprint"
    stale = store.create_run("level5", scenario_id="HIGH_PASSENGER_DEMAND", run_configuration=stale_config)
    store.finish_run(stale.run_id, "completed", available_metrics={"car_mean_speed_mps": 99})
    page = ScenarioComparisonPage(store_factory=lambda: store)

    assert page.scenario_a_combo.count() == 2  # prompt + compatible High Car run only
    assert page.table.rowCount() == 0
    assert "run first" in page.status_label.text().lower()
    assert "stale" in page.status_label.text().lower()
