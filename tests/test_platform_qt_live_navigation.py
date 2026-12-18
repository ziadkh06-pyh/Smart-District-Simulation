"""Live Viewer <-> Dashboard pause/resume navigation tests (fakes only)."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
for _p in (str(ROOT), str(VIEWER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtWidgets import QApplication  # noqa: E402

from platform_qt._bundle import load_platform_module, load_viewer_module  # noqa: E402
from platform_qt.live_fake_preview import make_fake_preview_factory  # noqa: E402
from platform_qt.live_recorder import Level5RunRecorder  # noqa: E402

profiles = load_viewer_module("network_profiles")
parser = load_viewer_module("sumo_network_parser")
run_store_mod = load_platform_module("run_store")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


@pytest.fixture(scope="module")
def network():
    prof = profiles.get_network_profile("j2_accepted_v5")
    return parser.parse_smart_district_network(prof.net_xml, prof.stops_xml)


def _pump(qapp, cond, timeout_s=8.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    qapp.processEvents()
    return bool(cond())


def _open_live(win, qapp, network, tmp_path, monkeypatch, *, end_s=100000.0):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "runs.sqlite3"))
    win._open_live_viewer("F3")
    qapp.processEvents()
    page = win.live_page
    store = run_store_mod.RunStore(recover_orphans=False)
    page._recorder = Level5RunRecorder(store)
    holder = {}
    base = make_fake_preview_factory(network, end_s=end_s, sim_s_per_tick=25.0, tick_s=0.005)

    def factory():
        c = base()
        holder["c"] = c
        return c

    page.set_controller_factory(factory, fake_mode=True)
    return page, holder, store


def test_go_to_dashboard_pauses_same_session_and_back_resumes(qapp, tmp_path, monkeypatch, network):
    from platform_qt.shell import SmartDistrictQtWindow

    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "runs2.sqlite3"))
    win = SmartDistrictQtWindow()
    win.resize(1326, 800); win.show(); qapp.processEvents()
    try:
        page, holder, store = _open_live(win, qapp, network, tmp_path, monkeypatch)
        assert not page.go_dashboard_btn.isEnabled()  # idle: cannot go
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        fake = holder["c"]
        assert _pump(qapp, lambda: page.bridge._last_snapshot is not None)
        assert page.go_dashboard_btn.isEnabled()
        # Go to Dashboard
        page.go_dashboard_btn.click()
        qapp.processEvents()
        assert win.current_page_id == "analytics"
        assert page.state == "PAUSED"
        assert page.bridge._controller is fake  # same session preserved
        assert fake.is_running and fake.is_paused
        # simulation time frozen once pause takes effect between steps
        time.sleep(0.2); qapp.processEvents()
        t1 = page.bridge._last_snapshot.sim_time_s if page.bridge._last_snapshot else None
        time.sleep(0.3); qapp.processEvents()
        t2 = page.bridge._last_snapshot.sim_time_s if page.bridge._last_snapshot else None
        assert t1 == t2 and t1 is not None
        # provisional view visible with back control
        assert win.results_page._back_btn.isVisible()
        payload = page.provisional_payload()
        assert payload["status_text"] == "In Progress — Provisional"
        assert payload["view"]["hero"][3]["value"].endswith("s")  # sim time cell
        # exactly one (still running) record, no duplicate/finalized record
        recs = store.list_runs(level_id="level5")
        assert len(recs) == 1 and recs[0].completion_status == "running"
        # Back to Live Visualization resumes the SAME session
        win.results_page._back_btn.click()
        qapp.processEvents()
        assert win.current_page_id == "live"
        assert _pump(qapp, lambda: page.state == "RUNNING")
        assert page.bridge._controller is fake
        assert _pump(qapp, lambda: (page.bridge._last_snapshot or object()).sim_time_s > t2)
        assert len(store.list_runs(level_id="level5")) == 1  # no duplicate record
        # Explicit Stop still finalizes and navigates to Results
        page.stop_btn.click()
        assert _pump(qapp, lambda: win.current_page_id == "analytics")
        recs = store.list_runs(level_id="level5")
        assert len(recs) == 1 and recs[0].completion_status == "stopped"
    finally:
        if win.live_page and win.live_page.bridge.is_active:
            win.live_page.bridge.request_stop()
            _pump(qapp, lambda: win.live_page.state in ("COMPLETED", "STOPPED", "ERROR"))
        win.close(); win.deleteLater(); qapp.processEvents()


def test_natural_completion_after_resume_finalizes(qapp, tmp_path, monkeypatch, network):
    from platform_qt.shell import SmartDistrictQtWindow

    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "runs3.sqlite3"))
    win = SmartDistrictQtWindow()
    win.resize(1326, 800); win.show(); qapp.processEvents()
    try:
        page, holder, store = _open_live(win, qapp, network, tmp_path, monkeypatch, end_s=150.0)
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        page.go_dashboard_btn.click()
        qapp.processEvents()
        assert win.current_page_id == "analytics" and page.state == "PAUSED"
        win.results_page._back_btn.click()
        qapp.processEvents()
        assert _pump(qapp, lambda: page.state == "COMPLETED", timeout_s=10.0)
        recs = store.list_runs(level_id="level5")
        assert len(recs) == 1 and recs[0].completion_status == "completed"
    finally:
        if win.live_page and win.live_page.bridge.is_active:
            win.live_page.bridge.request_stop()
            _pump(qapp, lambda: win.live_page.state in ("COMPLETED", "STOPPED", "ERROR"))
        win.close(); win.deleteLater(); qapp.processEvents()


def test_provisional_payload_formatter_available_missing_and_zero(qapp, network):
    """Regression: provisional_payload must not NameError on format_minutes
    (shared helper from run_results), and zero stays zero."""
    from types import SimpleNamespace

    from platform_qt.live_viewer_page import LiveViewerPage

    page = LiveViewerPage(network, make_fake_preview_factory(network, tick_s=0.01), fake_mode=True)
    page.resize(1100, 700); page.show()
    try:
        pax = SimpleNamespace(live_avg_wait_s=120.0, completed_avg_journey_s=600.0,
                              departed_total=4, completed_total=0, waiting_pax=0,
                              onboard_pax=2, walking_pax=1)
        snap = SimpleNamespace(sim_time_s=60.0, passengers=pax, active_cars=0, active_buses=1,
                               car_mean_speed_mps=None, car_mean_wait_s=0.0, walking_persons=())
        page.bridge._last_snapshot = snap
        payload = page.provisional_payload()
        hero = {c["label"]: c["value"] for c in payload["view"]["hero"]}
        assert hero["Average Passenger Waiting Time"] == "2.0 min"
        assert hero["Average Journey Duration"] == "10.0 min"
        assert hero["Completed Journeys"] == "0 of 4"  # genuine zero completed
        stats = {s["label"]: s["value"] for s in payload["view"]["passenger_stats"]}
        assert stats["Waiting at Stops (now)"] == "0"
        traffic = {s["label"]: s["value"] for s in payload["view"]["traffic_stats"]}
        assert traffic["Average Car Speed"] == "Unavailable"
        assert traffic["Average Car Waiting Time"] == "0.00 s"
        # missing passenger snapshot entirely -> Unavailable, no exception
        page.bridge._last_snapshot = SimpleNamespace(
            sim_time_s=5.0, passengers=None, active_cars=1, active_buses=0,
            car_mean_speed_mps=3.0, car_mean_wait_s=None, walking_persons=None)
        payload2 = page.provisional_payload()
        hero2 = {c["label"]: c["value"] for c in payload2["view"]["hero"]}
        assert hero2["Average Passenger Waiting Time"] == "Unavailable"
    finally:
        page.close(); page.deleteLater(); qapp.processEvents()


def test_provisional_missing_and_zero_semantics(qapp, network):
    from platform_qt.live_viewer_page import LiveViewerPage

    page = LiveViewerPage(network, make_fake_preview_factory(network, tick_s=0.005), fake_mode=True)
    page.resize(1100, 700); page.show()
    try:
        payload = page.provisional_payload()
        # no snapshot yet -> unavailable, not zero
        pax = {s["label"]: s["value"] for s in payload["view"]["passenger_stats"]}
        assert pax["Waiting at Stops (now)"] == "Unavailable"
        traffic = {s["label"]: s["value"] for s in payload["view"]["traffic_stats"]}
        assert traffic["Active Cars (now)"] == "Unavailable"
    finally:
        page.close(); page.deleteLater(); qapp.processEvents()


def test_provisional_dashboard_uses_accumulated_tracker_wait_data(qapp, network):
    from types import SimpleNamespace

    from platform_qt.live_viewer_page import LiveViewerPage
    from platform_qt.results_hybrid_page import HybridResultsPage

    tracker_mod = load_viewer_module("sumo_passenger_tracker")
    tracker = tracker_mod.PassengerTracker()

    def finish_group(ids, *, start_s, wait_s):
        tracker.update(tracker_mod.PassengerStepObservation(
            sim_time_s=start_s,
            departed_person_ids=tuple(ids), arrived_person_ids=(), active_person_ids=tuple(ids),
            waiting_by_stop={"BS03": tuple(ids)}, bus_occupancy_counts={"B1_1": 0},
            onboard_by_bus={"B1_1": ()},
        ))
        board_s = start_s + wait_s
        tracker.update(tracker_mod.PassengerStepObservation(
            sim_time_s=board_s, departed_person_ids=(), arrived_person_ids=(), active_person_ids=tuple(ids),
            waiting_by_stop={"BS03": ()}, bus_occupancy_counts={"B1_1": len(ids)},
            onboard_by_bus={"B1_1": tuple(ids)},
        ))
        tracker.update(tracker_mod.PassengerStepObservation(
            sim_time_s=board_s + 120.0, departed_person_ids=(), arrived_person_ids=tuple(ids),
            active_person_ids=(), waiting_by_stop={"BS03": ()}, bus_occupancy_counts={"B1_1": 0},
            onboard_by_bus={"B1_1": ()},
        ))

    page = LiveViewerPage(network, make_fake_preview_factory(network), fake_mode=True)
    hybrid = HybridResultsPage(allow_webengine=False)
    page.resize(1100, 700); page.show()
    hybrid.resize(1100, 700); hybrid.show()
    qapp.processEvents()
    try:
        finish_group(("p0", "p1", "p2"), start_s=0.0, wait_s=0.0)
        # Subsequent live observations extend the same tracker, as they do
        # when the worker resumes after the Dashboard pause.
        finish_group(("p3",), start_s=300.0, wait_s=180.0)
        live_passenger_snapshot = tracker.last_snapshot
        assert sorted(live_passenger_snapshot.completed_wait_observations_s) == [0.0, 0.0, 0.0, 180.0]
        assert live_passenger_snapshot.per_stop_waiting_s["BS03"]["n"] == 4

        page.bridge._last_snapshot = SimpleNamespace(
            sim_time_s=600.0, passengers=live_passenger_snapshot, active_cars=0,
            active_buses=1, car_mean_speed_mps=0.0, car_mean_wait_s=0.0,
            walking_persons=(), vehicles=(), inserted_total=4, arrived_total=4,
        )
        provisional = page.provisional_payload()
        view = provisional["view"]
        assert sum(bucket["count"] for bucket in view["waiting_hist"]) == 4
        assert view["waiting_hist"][0]["count"] == 3  # observed zero waits stay in the 0–2 min bin
        assert view["stop_rows"] == [{
            "name": "El Gamea", "mean_min": 0.75, "n": 4,
            "display": "0.8 min · 4 passengers",
            "basis": "Verified boarding waits observed so far (provisional).",
        }]

        hybrid.show_provisional(provisional)
        rendered_payload = hybrid._build_payload_for_current()
        rendered_view = rendered_payload["view"]
        assert rendered_view["waiting_hist"] == view["waiting_hist"]
        assert rendered_view["stop_rows"] == view["stop_rows"]
        assert "Provisional" in rendered_payload["status_text"]
    finally:
        page.close(); page.deleteLater()
        hybrid.close(); hybrid.deleteLater(); qapp.processEvents()


def test_provisional_wait_sections_stay_unavailable_without_observations(qapp, network):
    from types import SimpleNamespace

    from platform_qt.live_viewer_page import LiveViewerPage

    page = LiveViewerPage(network, make_fake_preview_factory(network), fake_mode=True)
    page.bridge._last_snapshot = SimpleNamespace(
        sim_time_s=25.0,
        passengers=SimpleNamespace(
            completed_wait_observations_s=(), per_stop_waiting_s={},
            departed_total=0, completed_total=0, waiting_pax=0, onboard_pax=0,
            walking_pax=0, live_avg_wait_s=None, completed_avg_journey_s=None,
        ),
        active_cars=0, active_buses=0, car_mean_speed_mps=None,
        car_mean_wait_s=None, walking_persons=(),
    )
    try:
        view = page.provisional_payload()["view"]
        assert "waiting_hist" not in view
        assert "stop_rows" not in view
        assert "No verified completed-passenger" in view["waiting_hist_unavailable_text"]
        assert "not available" in view["stop_waiting_unavailable_text"]
    finally:
        page.close(); page.deleteLater(); qapp.processEvents()
