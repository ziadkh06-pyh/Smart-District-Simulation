"""Phase 4 Stage 5: production shell integration tests (fakes only, no SUMO)."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
for _p in (str(ROOT), str(VIEWER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from platform_qt._bundle import load_viewer_module, load_platform_module  # noqa: E402
from platform_qt.live_fake_preview import FakePreviewController, make_fake_preview_factory  # noqa: E402
from platform_qt.live_recorder import Level5RunRecorder  # noqa: E402
from platform_qt.live_viewer_page import LiveViewerPage  # noqa: E402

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


def _pump(qapp, cond, timeout_s=6.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    qapp.processEvents()
    return bool(cond())


def _window(qapp, tmp_path, monkeypatch):
    from platform_qt.shell import SmartDistrictQtWindow

    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "runs.sqlite3"))
    win = SmartDistrictQtWindow()
    win.resize(1326, 800)
    win.show()
    qapp.processEvents()
    return win


def _close(win, qapp):
    page = getattr(win, "live_page", None)
    if page is not None and page.bridge.is_active:
        page.bridge.request_stop()
        _pump(qapp, lambda: page.state in ("COMPLETED", "STOPPED", "ERROR"))
    win.close()
    win.deleteLater()
    qapp.processEvents()


def test_scenario_center_launch_navigates_to_single_live_page(qapp, tmp_path, monkeypatch):
    win = _window(qapp, tmp_path, monkeypatch)
    try:
        from types import SimpleNamespace

        class ImmediateController:
            is_running = False
            snapshot = SimpleNamespace(finished=True)

            def start(self):
                pass

            def get_latest_snapshot(self):
                return self.snapshot

            def stop(self, _timeout_s):
                return SimpleNamespace(terminated_verified=True)

        page = win._ensure_live_page()
        page._recorder = None
        page.set_controller_factory(ImmediateController, fake_mode=False)
        win.simulation_page.show_scenario_center()
        qapp.processEvents()
        win.simulation_page.center.launch_button.click()
        qapp.processEvents()
        page.bridge._poll()
        assert win.current_page_id == "live"
        page1 = win.live_page
        assert page1 is not None
        assert page1.scenario_id == "F3"
        assert "Normal Day" in page1.scenario_label.text()
        # navigating away and back reuses the same instance
        win.navigate("home"); qapp.processEvents()
        win.simulation_page.center.launch_button.click()
        qapp.processEvents()
        page.bridge._poll()
        assert win.live_page is page1
        assert win.current_page_id == "live"
    finally:
        _close(win, qapp)


def test_production_factory_injected_without_starting_sumo(qapp, tmp_path, monkeypatch):
    win = _window(qapp, tmp_path, monkeypatch)
    try:
        win._open_live_viewer("F3")
        qapp.processEvents()
        page = win.live_page
        assert page is not None
        assert page._fake_mode is False
        assert page._factory_builder is not None
        # factory was NOT called: no controller, no worker thread spawned by page
        assert page.bridge._controller is None
        assert page.state == "IDLE"
        import threading

        assert threading.active_count() == 1
    finally:
        _close(win, qapp)


def _fake_page(qapp, network, tmp_path, monkeypatch, *, mode="run"):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "runs.sqlite3"))
    store = run_store_mod.RunStore(recover_orphans=False)
    recorder = Level5RunRecorder(store)
    factory = make_fake_preview_factory(
        network, end_s=100000.0, sim_s_per_tick=25.0, tick_s=0.005,
    ) if mode == "run" else (lambda: FakePreviewController(network, end_s=100000.0, mode="error", sim_s_per_tick=25.0, tick_s=0.005))
    page = LiveViewerPage(network, factory, recorder=recorder, fake_mode=True, end_s=100.0)
    page.resize(1326, 800)
    page.show()
    qapp.processEvents()
    return page, recorder


def test_fake_lifecycle_persists_once_and_emits_finalized(qapp, network, tmp_path, monkeypatch):
    page, recorder = _fake_page(qapp, network, tmp_path, monkeypatch)
    finals = []
    page.run_finalized.connect(finals.append)
    try:
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        page.pause_btn.click()
        assert _pump(qapp, lambda: page.state == "PAUSED")
        page.pause_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        page.stop_btn.click()
        assert _pump(qapp, lambda: page.state == "STOPPED")
        assert len(finals) == 1
        rec = run_store_mod.RunStore(recover_orphans=False).get_run(finals[0])
        assert rec is not None and rec.completion_status == "stopped"
        assert rec.metric_status.get("sim_time_s") == "invalid_incomplete"
        # repeated stop does not re-finalize
        page.stop_btn.click(); qapp.processEvents()
        assert len(finals) == 1
    finally:
        if page.bridge.is_active:
            page.bridge.request_stop()
            _pump(qapp, lambda: page.state in ("COMPLETED", "STOPPED", "ERROR"))
        page.close(); page.deleteLater(); qapp.processEvents()


def test_error_persists_failed_and_no_finalized_navigation(qapp, network, tmp_path, monkeypatch):
    page, recorder = _fake_page(qapp, network, tmp_path, monkeypatch, mode="error")
    finals = []
    page.run_finalized.connect(finals.append)
    try:
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "ERROR")
        assert finals == []  # failed runs never emit finalized-navigation
        assert page.status_label.text().startswith("Error:")
        recs = run_store_mod.RunStore(recover_orphans=False).list_runs()
        assert len(recs) == 1 and recs[0].completion_status == "failed"
    finally:
        page.close(); page.deleteLater(); qapp.processEvents()


def test_persistence_failure_blocks_navigation(qapp, network, tmp_path, monkeypatch):
    class BadStore:
        def create_run(self, *a, **k):
            raise RuntimeError("disk full")

    recorder = Level5RunRecorder(BadStore())
    page = LiveViewerPage(network, make_fake_preview_factory(network, tick_s=0.005),
                          recorder=recorder, fake_mode=True, end_s=100.0)
    page.resize(1100, 700); page.show(); qapp.processEvents()
    page.start_btn.click(); qapp.processEvents()
    assert page.state == "ERROR" or "Error" in page.status_label.text()
    assert page.bridge._controller is None  # never started
    page.close(); page.deleteLater(); qapp.processEvents()


def test_shell_results_navigation_after_mocked_finalization(qapp, tmp_path, monkeypatch, network):
    win = _window(qapp, tmp_path, monkeypatch)
    try:
        win._open_live_viewer("F3")
        qapp.processEvents()
        page = win.live_page
        # swap in fake factory + tmp-isolated recorder (same store path env)
        store = run_store_mod.RunStore(recover_orphans=False)
        page._recorder = Level5RunRecorder(store)
        page.set_controller_factory(
            make_fake_preview_factory(network, end_s=100.0, sim_s_per_tick=25.0, tick_s=0.005),
            fake_mode=True,
        )
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        page.stop_btn.click()
        assert _pump(qapp, lambda: win.current_page_id == "analytics")
        texts = [w.text() for w in win.results_page.findChildren(type(page.start_btn))]
        assert "Stopped — Partial" in " ".join(texts) or win.results_page._current_view is not None
    finally:
        _close(win, qapp)


def test_transit_show_in_live_view_focuses_stop(qapp, tmp_path, monkeypatch):
    win = _window(qapp, tmp_path, monkeypatch)
    try:
        win.navigate("transit")
        qapp.processEvents()
        win.transit_page.select_stop("BS03")
        qapp.processEvents()
        btn = next((b for b in win.transit_page.findChildren(QPushButton) if b.text() == "Show in Live View"), None)
        assert btn is not None
        btn.click()
        qapp.processEvents()
        assert win.current_page_id == "live"
        page = win.live_page
        assert page.map_widget._selected_stop_id == "BS03"
        bs = next(s for s in page.map_widget.network.bus_stops if s.stop_id == "BS03")
        sx, sy = page.map_widget.world_to_screen(bs.wx, bs.wy)
        assert abs(sx - page.map_widget.width() / 2) < 60
    finally:
        _close(win, qapp)


def test_app_close_with_pending_worker_stops_safely(qapp, tmp_path, monkeypatch, network):
    win = _window(qapp, tmp_path, monkeypatch)
    win._open_live_viewer("F3")
    qapp.processEvents()
    page = win.live_page
    store = run_store_mod.RunStore(recover_orphans=False)
    page._recorder = Level5RunRecorder(store)
    fake_holder = {}

    def factory():
        c = FakePreviewController(network, end_s=100.0, sim_s_per_tick=25.0, tick_s=0.005)
        fake_holder["c"] = c
        return c

    page.set_controller_factory(factory, fake_mode=True)
    page.start_btn.click()
    assert _pump(qapp, lambda: page.state == "RUNNING")
    win.close()  # closeEvent: request_stop + bounded wait_until_idle
    qapp.processEvents()
    assert page.state in ("STOPPED", "ERROR")
    thread = fake_holder["c"]._thread
    assert thread is None or not thread.is_alive()


def test_fake_preview_isolation_from_production_page(qapp, network):
    from platform_qt.live_production import make_production_controller_factory

    prod_factory = make_production_controller_factory(scenario="F3", shared={})
    assert callable(prod_factory)
    # creating the factory constructs nothing (no controller, no threads)
    import threading

    assert threading.active_count() == 1
    fake_page = LiveViewerPage(network, make_fake_preview_factory(network), fake_mode=True)
    fake_page.resize(900, 600); fake_page.show(); qapp.processEvents()
    texts = [w.text() for w in fake_page.findChildren(type(fake_page.start_btn))]
    from PySide6.QtWidgets import QLabel

    assert any("Preview Mode — No Simulation Running" in w.text() for w in fake_page.findChildren(QLabel))
    assert fake_page.bridge._controller is None
    fake_page.close(); fake_page.deleteLater(); qapp.processEvents()
