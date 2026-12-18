"""Phase 4 Stage 5.3-D: Stop -> persistence -> Results reliability tests."""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
for _p in (str(ROOT), str(VIEWER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from platform_qt._bundle import load_platform_module, load_viewer_module  # noqa: E402
from platform_qt.live_bridge import TerminalOutcome  # noqa: E402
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


def _pump(qapp, cond, timeout_s=8.0):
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
    win.resize(1326, 800); win.show(); qapp.processEvents()
    win._open_live_viewer("F3"); qapp.processEvents()
    return win


def _swap_fake(win, qapp, network, tmp_path, factory=None):
    store = run_store_mod.RunStore(recover_orphans=False)
    recorder = Level5RunRecorder(store)
    page = win.live_page
    page._recorder = recorder
    page.set_controller_factory(
        factory or make_fake_preview_factory(network, end_s=100000.0, sim_s_per_tick=25.0, tick_s=0.005),
        fake_mode=True,
    )
    return page, recorder


def test_show_run_raises_after_persistence_still_navigates_with_error(qapp, tmp_path, monkeypatch, network):
    win = _window(qapp, tmp_path, monkeypatch)
    try:
        page, recorder = _swap_fake(win, qapp, network, tmp_path)
        orig_show = win.results_page.show_run

        def boom(run_id):
            raise RuntimeError("render boom")

        win.results_page.show_run = boom  # type: ignore[assignment]
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        page.stop_btn.click()
        assert _pump(qapp, lambda: win.current_page_id == "analytics")
        assert win._last_finalized_run_id
        rec = run_store_mod.RunStore(recover_orphans=False).get_run(win._last_finalized_run_id)
        assert rec is not None and rec.completion_status == "stopped"  # persisted despite render failure
        texts = " ".join(w.text() for w in win.results_page.findChildren(QLabel))
        assert "could not be displayed" in texts and "render boom" in texts
        win.results_page.show_run = orig_show  # type: ignore[assignment]
    finally:
        if win.live_page and win.live_page.bridge.is_active:
            win.live_page.bridge.request_stop()
            _pump(qapp, lambda: win.live_page.state in ("COMPLETED", "STOPPED", "ERROR"))
        win.close(); win.deleteLater(); qapp.processEvents()


@dataclass
class _WeirdSummary:
    departed_total: int = 7
    mystery: object = None


@dataclass
class _WeirdCleanup:
    terminated_verified: bool = True
    odd: object = None


class _WeirdController:
    run_metrics = {"sim_time_s": 12.0, "peak": float("nan")}
    last_run_result = None
    run_dir = Path("somewhere/run")
    is_running = False

    def __init__(self):
        self.last_passenger_summary = _WeirdSummary(mystery=object())
        self.last_cleanup = _WeirdCleanup(odd=object())


def test_recorder_sanitizes_nonserializable_metadata_without_loss(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "runs.sqlite3"))
    store = run_store_mod.RunStore(recover_orphans=False)
    shared = {"passenger_demand": {"total_passengers": 3, "weird": {1, 2}, "obj": object()}}
    recorder = Level5RunRecorder(store, shared=shared)
    run_id = recorder.begin(scenario="F3")
    assert run_id
    outcome = TerminalOutcome("STOPPED", None, True, None, 1, controller=_WeirdController())
    assert recorder.finalize(outcome) is True
    rec = store.get_run(run_id)
    assert rec is not None and rec.completion_status == "stopped"
    summary = rec.metadata.get("passenger_summary") or {}
    assert summary.get("departed_total") == 7
    assert isinstance(summary.get("mystery"), str) and "object object at" in summary["mystery"]
    demand = rec.metadata.get("passenger_demand") or {}
    assert demand.get("total_passengers") == 3
    assert isinstance(demand.get("obj"), str)  # preserved as visible text, not dropped
    assert rec.metadata.get("run_directory") == str(Path("somewhere/run"))
    # exactly once: second finalize is a no-op for the same outcome
    assert recorder.finalize(outcome) is False
    again = store.get_run(run_id)
    assert again.completion_status == "stopped"


def test_persistence_failure_no_false_navigation(qapp, tmp_path, monkeypatch, network):
    win = _window(qapp, tmp_path, monkeypatch)
    try:
        page, recorder = _swap_fake(win, qapp, network, tmp_path)

        class BadStore:
            def create_run(self, *a, **k):
                class R:
                    run_id = "bad-1"
                return R()

            def finish_run(self, *a, **k):
                raise RuntimeError("disk full")

        page._recorder = Level5RunRecorder(BadStore())
        finals = []
        page.run_finalized.connect(finals.append)
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        page.stop_btn.click()
        assert _pump(qapp, lambda: page.state == "STOPPED")
        qapp.processEvents()
        assert finals == []  # persistence failed -> no successful-saved navigation
        assert win.current_page_id == "live"
        assert "persistence failed" in page.status_label.text()
        assert " Saved" not in page.status_label.text()
    finally:
        win.close(); win.deleteLater(); qapp.processEvents()


def test_successful_stop_opens_correct_run_in_results(qapp, tmp_path, monkeypatch, network):
    win = _window(qapp, tmp_path, monkeypatch)
    try:
        page, recorder = _swap_fake(win, qapp, network, tmp_path)
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        assert "Saved" not in page.status_label.text()
        page.stop_btn.click()
        assert _pump(qapp, lambda: win.current_page_id == "analytics")
        assert win.results_page._current_view is not None
        assert win.results_page._current_view["run_id"] == win._last_finalized_run_id
        assert win.results_page._current_view["classification"] == "partial_stopped"
    finally:
        win.close(); win.deleteLater(); qapp.processEvents()


class _BlockingStopController(FakePreviewController):
    def __init__(self, network, **kw):
        super().__init__(network, tick_s=0.005, **kw)
        self.release = threading.Event()

    def stop(self, join_timeout_s=8.0):
        self.release.wait(timeout=30.0)
        return super().stop(join_timeout_s)


def test_production_stop_signature_contract_import_only(qapp):
    """Bridge positional stop() must bind to the REAL controller signature.

    Imports SumoLiveController (library import only): constructs no
    instance, creates no thread, initializes no TraCI connection.
    """
    import inspect
    import threading

    before = threading.active_count()
    worker = load_viewer_module("sumo_live_worker")
    assert threading.active_count() == before
    sig = inspect.signature(worker.SumoLiveController.stop)
    params = [p for p in sig.parameters.values() if p.name != "self"]
    assert params and params[0].name == "join_timeout_s"
    # positional call used by LiveBridge binds cleanly...
    sig.bind(None, 1.5)
    # ...while the old keyword form raises TypeError (the incident)
    with pytest.raises(TypeError):
        sig.bind(None, timeout=1.5)
    assert threading.active_count() == before


def test_e2e_fake_stop_body_reached_and_restart_accepted(qapp, tmp_path, monkeypatch, network):
    """End-to-end with a production-signature fake: stop body executes,
    worker terminates before terminal, finalize once, Results opens,
    and a subsequent Start is accepted after genuine cleanup."""
    win = _window(qapp, tmp_path, monkeypatch)
    try:
        page, recorder = _swap_fake(win, qapp, network, tmp_path)
        holder = {}
        base = make_fake_preview_factory(network, end_s=100000.0, sim_s_per_tick=25.0, tick_s=0.005)

        def factory():
            c = base()
            holder["c"] = c
            return c

        page.set_controller_factory(factory, fake_mode=True)
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        fake = holder["c"]
        page.stop_btn.click()
        assert _pump(qapp, lambda: win.current_page_id == "analytics")
        # stop BODY executed (event set, worker thread joined/died)
        assert fake._stop_event.is_set()
        assert not fake.is_running
        assert fake._thread is None or not fake._thread.is_alive()
        first_run = win._last_finalized_run_id
        assert first_run
        rec = run_store_mod.RunStore(recover_orphans=False).get_run(first_run)
        assert rec is not None and rec.completion_status == "stopped"
        # subsequent Start accepted after genuine cleanup
        win.navigate("live"); qapp.processEvents()
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        page.stop_btn.click()
        assert _pump(qapp, lambda: win.current_page_id == "analytics")
        assert win._last_finalized_run_id != first_run
    finally:
        if win.live_page and win.live_page.bridge.is_active:
            win.live_page.bridge.request_stop()
            _pump(qapp, lambda: win.live_page.state in ("COMPLETED", "STOPPED", "ERROR"))
        win.close(); win.deleteLater(); qapp.processEvents()


def test_slow_cleanup_pending_visible_no_terminal_until_dead(qapp, tmp_path, monkeypatch, network):
    win = _window(qapp, tmp_path, monkeypatch)
    try:
        page, recorder = _swap_fake(win, qapp, network, tmp_path)
        page.bridge._shutdown_timeout_s = 0.3
        holder = {}

        def factory():
            c = _BlockingStopController(network, end_s=100000.0)
            holder["c"] = c
            return c

        page.set_controller_factory(factory, fake_mode=True)
        finals = []
        page.run_finalized.connect(finals.append)
        page.start_btn.click()
        assert _pump(qapp, lambda: page.state == "RUNNING")
        page.stop_btn.click()
        assert _pump(qapp, lambda: "Stopping… waiting for the simulation to finish" in page.status_label.text())
        assert page.state == "STOPPING"
        assert finals == []  # nothing persisted/navigated while worker alive
        assert page.bridge.worker_alive
        holder["c"].release.set()
        assert _pump(qapp, lambda: win.current_page_id == "analytics")
        assert len(finals) == 1
        assert not holder["c"].is_running
    finally:
        c = holder.get("c") if "holder" in dir() else None
        win.close(); win.deleteLater(); qapp.processEvents()
