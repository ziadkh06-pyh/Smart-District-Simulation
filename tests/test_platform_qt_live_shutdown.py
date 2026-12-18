"""Phase 4 Stage 5.1: shutdown safety hardening tests (doubles only)."""

from __future__ import annotations

import os
import sys
import threading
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

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QCloseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from platform_qt._bundle import load_platform_module, load_viewer_module  # noqa: E402
from platform_qt.live_bridge import BridgeState, LiveControllerBridge  # noqa: E402
from platform_qt.live_fake_preview import FakePreviewController  # noqa: E402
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


class BlockingStopController(FakePreviewController):
    """Fake whose stop() blocks until released (watcher-thread only)."""

    def __init__(self, network, **kw):
        super().__init__(network, tick_s=0.005, **kw)
        self.release = threading.Event()
        self.stop_calls = 0

    def stop(self, join_timeout_s=8.0):
        self.stop_calls += 1
        self.release.wait(timeout=30.0)
        return super().stop(join_timeout_s)


class DeferredDeathController(FakePreviewController):
    """stop() returns at once (cleanup unverified) while worker lingers."""

    def stop(self, join_timeout_s=8.0):
        # worker keeps running briefly, then dies on its own
        def _die():
            time.sleep(2.0)
            self._stop_event.set()
            self._pause_event.clear()

        threading.Thread(target=_die, daemon=True).start()
        return type("C", (), {"terminated_verified": False})()


def test_worker_stops_before_timeout(qapp, network):
    terminals = []
    bridge = LiveControllerBridge(on_terminal=terminals.append, poll_ms=10, shutdown_timeout_s=5.0)
    bridge.start(lambda: FakePreviewController(network, tick_s=0.005))
    assert _pump(qapp, lambda: bridge.state == BridgeState.RUNNING)
    assert bridge.request_stop() is True
    assert _pump(qapp, lambda: bridge.state == BridgeState.STOPPED)
    assert not bridge.worker_alive
    assert len(terminals) == 1


def test_deferred_death_publishes_error_only_after_worker_dead(qapp, network):
    terminals = []
    bridge = LiveControllerBridge(on_terminal=terminals.append, poll_ms=10, shutdown_timeout_s=5.0)
    fake = DeferredDeathController(network)
    bridge.start(lambda: fake)
    assert _pump(qapp, lambda: bridge.state == BridgeState.RUNNING)
    assert bridge.request_stop() is True
    # stop() already returned (watcher done) but worker still alive:
    assert _pump(qapp, lambda: bridge._watcher_done)
    assert fake.is_running
    assert bridge.state == BridgeState.STOPPING
    assert terminals == []  # deferred: nothing published while alive
    assert bridge.start(lambda: FakePreviewController(network)) is False
    assert _pump(qapp, lambda: bridge.state == BridgeState.ERROR)
    assert len(terminals) == 1 and terminals[0].outcome == "ERROR"
    assert not bridge.worker_alive


def test_shell_close_deferred_while_worker_alive_then_auto_closes(qapp, tmp_path, monkeypatch, network):
    from platform_qt.shell import SmartDistrictQtWindow

    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "runs.sqlite3"))
    win = SmartDistrictQtWindow()
    win.resize(1326, 800)
    win.show()
    qapp.processEvents()
    win._open_live_viewer("F3")
    qapp.processEvents()
    page = win.live_page
    page.bridge._shutdown_timeout_s = 0.3
    win.shutdown_wait_s = 1.0  # bounded wait for this test
    store = run_store_mod.RunStore(recover_orphans=False)
    finish_calls = []
    orig_finish = store.finish_run

    def counting_finish(*a, **k):
        finish_calls.append(1)
        return orig_finish(*a, **k)

    store.finish_run = counting_finish  # type: ignore[assignment]
    page._recorder = Level5RunRecorder(store)
    page.set_controller_factory(lambda: BlockingStopController(network, end_s=100000.0), fake_mode=True)
    # need the blocking instance reference: capture via factory wrapper
    holder = {}
    base_factory = page._factory

    def factory():
        c = base_factory()
        holder["c"] = c
        return c

    page.set_controller_factory(factory, fake_mode=True)
    page.start_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.RUNNING)
    fake = holder["c"]
    # release the blocked stop shortly after the deferred-close path starts
    QTimer.singleShot(1600, fake.release.set)
    win.close()
    qapp.processEvents()
    # close was deferred: window still open, pending visible, no finalization yet
    assert win.isVisible()
    assert "Stopping… waiting for the simulation to finish" in page.status_label.text()
    assert finish_calls == []
    # repeated close while pending is an idempotent ignore
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert not ev.isAccepted()
    # after release + confirmed termination the retry closes automatically
    assert _pump(qapp, lambda: not win.isVisible(), timeout_s=8.0)
    assert len(finish_calls) == 1  # exactly-once persistence
    assert not fake.is_running
    assert not page.bridge.worker_alive


def test_repeated_stop_and_close_idempotent(qapp, network):
    terminals = []
    bridge = LiveControllerBridge(on_terminal=terminals.append, poll_ms=10)
    bridge.start(lambda: FakePreviewController(network, tick_s=0.005))
    assert _pump(qapp, lambda: bridge.state == BridgeState.RUNNING)
    assert bridge.request_stop() is True
    assert bridge.request_stop() is False
    assert bridge.request_stop() is False
    assert _pump(qapp, lambda: bridge.state == BridgeState.STOPPED)
    assert len(terminals) == 1
    assert bridge.request_stop() is False
    qapp.processEvents()
    assert len(terminals) == 1
