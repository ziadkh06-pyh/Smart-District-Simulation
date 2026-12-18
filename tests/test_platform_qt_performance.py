"""P3 performance optimizations: snapshot label dedup, single payload build,
and comparison-page dirty checking. All offscreen, no simulation runs.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
for _p in (str(ROOT), str(VIEWER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from platform_qt._bundle import load_viewer_module  # noqa: E402
from platform_qt.live_viewer_page import LiveViewerPage  # noqa: E402
from platform_qt.results_hybrid_page import HybridResultsPage  # noqa: E402
from platform_qt.scenario_comparison_page import ScenarioComparisonPage  # noqa: E402
from platform_qt.scenario_definitions import build_scenario_configuration  # noqa: E402
from platform_shell.run_store import RunStore  # noqa: E402

profiles = load_viewer_module("network_profiles")
parser = load_viewer_module("sumo_network_parser")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


@pytest.fixture(scope="module")
def network():
    prof = profiles.get_network_profile("j2_accepted_v5")
    return parser.parse_smart_district_network(prof.net_xml, prof.stops_xml)


class _CountingLabel(QLabel):
    def __init__(self, text=""):
        super().__init__(text)
        self.set_calls = 0

    def setText(self, text):  # noqa: N802 - Qt override name
        self.set_calls += 1
        super().setText(text)


def test_set_text_if_changed_skips_redundant_updates(qapp):
    label = _CountingLabel()
    LiveViewerPage._set_text_if_changed(label, "42")
    LiveViewerPage._set_text_if_changed(label, "42")
    LiveViewerPage._set_text_if_changed(label, "42")
    assert label.set_calls == 1
    assert label.text() == "42"
    LiveViewerPage._set_text_if_changed(label, "43")
    assert label.set_calls == 2
    assert label.text() == "43"


def test_on_snapshot_repeated_identical_values_stay_correct(qapp, network):
    from platform_qt.live_fake_preview import make_fake_preview_factory

    factory = make_fake_preview_factory(network, sim_s_per_tick=25.0, tick_s=0.01)
    page = LiveViewerPage(network, factory, fake_mode=True)
    page.show()
    qapp.processEvents()
    try:
        snap = SimpleNamespace(
            sim_time_s=3600.0, active_cars=7, active_buses=2, walking_persons=(),
            inserted_total=10, arrived_total=9, car_mean_speed_mps=8.5,
            car_mean_wait_s=3.25, passengers=None, vehicles=(),
        )
        page._on_snapshot(snap)
        first = (
            page.sim_time_label.text(),
            page._stat_labels["cars"].text(),
            page._stat_labels["throughput"].text(),
            page._stat_labels["car_speed"].text(),
        )
        # Identical snapshot again: values preserved exactly, no drift.
        page._on_snapshot(snap)
        second = (
            page.sim_time_label.text(),
            page._stat_labels["cars"].text(),
            page._stat_labels["throughput"].text(),
            page._stat_labels["car_speed"].text(),
        )
        assert first == second
        assert first == ("Simulation Time: 3600.0 s", "7", "10 / 9", "8.50 m/s")
    finally:
        page.close()
        page.deleteLater()
        qapp.processEvents()


def test_hybrid_load_builds_payload_once_and_delivers_twice(qapp):
    page = HybridResultsPage.__new__(HybridResultsPage)
    builds = []
    deliveries = []

    def fake_build():
        builds.append(1)
        return {"runs": []}

    page._build_payload_for_current = fake_build  # type: ignore[method-assign]
    page._deliver_payload_text = deliveries.append  # type: ignore[method-assign]
    page._on_load_finished(True)
    assert len(builds) == 1
    assert len(deliveries) == 1
    # Let the 150 ms retry fire; it must redeliver the identical text.
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and len(deliveries) < 2:
        qapp.processEvents()
        time.sleep(0.01)
    qapp.processEvents()
    assert len(builds) == 1
    assert len(deliveries) == 2
    assert deliveries[0] == deliveries[1]


def _saved_run(store, scenario_id, percent, *, speed=10.0, wait=20.0, completed=40):
    config = build_scenario_configuration(scenario_id, percent)
    config["passengers_enabled"] = True
    if scenario_id == "HIGH_CAR_DEMAND":
        config["car_demand"]["source_sha256"] = config["baseline_assets_sha256"]["cars"]
    record = store.create_run(
        "level5", scenario_id=scenario_id, run_configuration=config,
        metadata={"passenger_summary": {"completed_total": completed}},
    )
    return store.finish_run(
        record.run_id, "completed",
        available_metrics={"car_mean_speed_mps": speed, "car_mean_wait_s": wait, "peak_waiting_queue": 6},
    )


def test_comparison_refresh_skips_rebuild_when_unchanged_but_picks_up_new_runs(tmp_path, qapp):
    store = RunStore(tmp_path / "runs.sqlite3")
    first = _saved_run(store, "HIGH_PASSENGER_DEMAND", 50)
    second = _saved_run(store, "HIGH_CAR_DEMAND", 50)
    page = ScenarioComparisonPage(store_factory=lambda: store)
    qapp.processEvents()
    assert page.table.rowCount() == 9

    item_before = page.table.item(0, 1)
    fingerprint_before = page._refresh_fingerprint
    page.refresh_comparison()
    qapp.processEvents()
    # Unchanged data: no rebuild (same table item objects, same fingerprint).
    assert page._refresh_fingerprint == fingerprint_before
    assert page.table.item(0, 1) is item_before

    # A newly completed run always appears after refresh.
    third = _saved_run(store, "F3", 0)
    page.refresh_comparison()
    qapp.processEvents()
    assert page._refresh_fingerprint != fingerprint_before
    assert page.scenario_a_combo.findData(third.run_id) > 0
    assert page.table.rowCount() == 9
    page.close()
    page.deleteLater()
    qapp.processEvents()
