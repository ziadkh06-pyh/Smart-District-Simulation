"""Phase 4 Stage 2: Qt live-controller bridge tests (fake controllers only).

Structurally, these tests cannot create a real controller: the bridge
module imports no viewer/worker module at all (verified by subprocess
test), and every run is started through an injected factory that
builds :class:`FakeController`. No SUMO/TraCI is touched.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtWidgets import QApplication  # noqa: E402

from platform_qt.live_bridge import BridgeState, LiveControllerBridge  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


@dataclass(frozen=True)
class FakeVehicle:
    veh_id: str
    wx: float = 0.0
    wy: float = 0.0


@dataclass(frozen=True)
class FakeSnapshot:
    sim_time_s: float
    finished: bool = False
    error_msg: str | None = None
    status_text: str = "Running"
    vehicles: tuple = ()
    tls_states: dict = field(default_factory=dict)


@dataclass
class FakeCleanup:
    terminated_verified: bool = True


class FakeController:
    """Duck-typed controller double. No TraCI, no subprocess."""

    def __init__(self, *, mode="run", cleanup_verified=True, stop_blocks=False):
        self.mode = mode
        self.cleanup_verified = cleanup_verified
        self.stop_blocks = stop_blocks
        self._lock = threading.Lock()
        self._snap: FakeSnapshot | None = None
        self._running = False
        self._paused = threading.Event()
        self._stop_event = threading.Event()
        self._release = threading.Event()
        self._thread: threading.Thread | None = None
        self.pause_calls = 0
        self.resume_calls = 0
        self.stop_calls = 0
        self.stop_thread_names: list[str] = []
        self.last_cleanup: FakeCleanup | None = None
        self.snapshots_published = 0

    # controller interface used by the bridge
    @property
    def is_running(self):
        with self._lock:
            return self._running

    @property
    def is_paused(self):
        return self._paused.is_set()

    def get_latest_snapshot(self):
        with self._lock:
            return self._snap

    def _publish(self, snap):
        with self._lock:
            self._snap = snap
            self.snapshots_published += 1

    def start(self):
        if self.mode == "start_raises":
            raise RuntimeError("fake startup boom")
        with self._lock:
            self._running = True
        self._thread = threading.Thread(target=self._run, name="fake-worker", daemon=True)
        self._thread.start()

    def _run(self):
        t = 0.0
        while not self._stop_event.is_set():
            if self._paused.is_set():
                time.sleep(0.005)
                continue
            t += 1.0
            if self.mode == "error" and t >= 3:
                self._publish(FakeSnapshot(t, finished=True, error_msg="FakeWorkerError: boom",
                                           status_text="Error"))
                break
            self._publish(FakeSnapshot(t, tls_states={"J2": {"ryg": "G"}}))
            if self.mode == "complete" and t >= 5:
                self._publish(FakeSnapshot(t, finished=True, status_text="Completed"))
                break
            time.sleep(0.005)
        with self._lock:
            self._running = False
        self.last_cleanup = FakeCleanup(self.cleanup_verified)

    def pause(self):
        self.pause_calls += 1
        self._paused.set()

    def resume(self):
        self.resume_calls += 1
        self._paused.clear()

    def stop(self, join_timeout_s=8.0):
        self.stop_calls += 1
        self.stop_thread_names.append(threading.current_thread().name)
        if self.stop_blocks:
            self._release.wait(timeout=10.0)
        self._stop_event.set()
        self._paused.clear()
        if self._thread is not None:
            self._thread.join(timeout=max(join_timeout_s, 0.1))
        alive = self._thread.is_alive() if self._thread else False
        self.last_cleanup = FakeCleanup(self.cleanup_verified and not alive)
        return self.last_cleanup

    def release_stop(self):
        self._release.set()

    def worker_alive(self):
        return bool(self._thread and self._thread.is_alive())


def _pump_until(qapp, cond, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    qapp.processEvents()
    return bool(cond())


def _bridge(qapp, **kw):
    terminals = []
    snaps = []
    bridge = LiveControllerBridge(on_terminal=terminals.append, poll_ms=10, **kw)
    bridge.snapshot_ready.connect(snaps.append)
    return bridge, terminals, snaps


def test_successful_startup_and_snapshot_delivery(qapp):
    bridge, terminals, snaps = _bridge(qapp)
    fake = FakeController()
    assert bridge.start(lambda: fake) is True
    assert bridge.state == BridgeState.RUNNING
    assert _pump_until(qapp, lambda: len(snaps) >= 3)
    assert [s.sim_time_s for s in snaps] == sorted(s.sim_time_s for s in snaps)
    assert bridge.request_stop() is True
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.STOPPED)
    assert terminals and terminals[0].outcome == BridgeState.STOPPED


def test_startup_failure_factory_and_controller(qapp):
    bridge, terminals, _snaps = _bridge(qapp)

    def bad_factory():
        raise RuntimeError("no controller")

    assert bridge.start(bad_factory) is False
    assert bridge.state == BridgeState.ERROR
    # persistence callback fires once with ERROR (recorder decides; with a
    # begun record this finalizes it failed instead of leaving it running)
    assert len(terminals) == 1 and terminals[0].outcome == BridgeState.ERROR

    fake = FakeController(mode="start_raises")
    assert bridge.start(lambda: fake) is False
    assert bridge.state == BridgeState.ERROR
    assert len(terminals) == 2 and terminals[1].outcome == BridgeState.ERROR
    assert "boom" in (terminals[1].error or "")

    # a new run may start after the failed attempt fully terminated
    good = FakeController()
    assert bridge.start(lambda: good) is True
    assert bridge.request_stop() is True
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.STOPPED)


def test_double_start_rejected(qapp):
    bridge, _t, _s = _bridge(qapp)
    fake = FakeController()
    calls = []
    assert bridge.start(lambda: fake) is True
    assert bridge.start(lambda: calls.append(1) or FakeController()) is False
    assert calls == []
    bridge.request_stop()
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.STOPPED)


def test_pause_resume_repeated_idempotent(qapp):
    bridge, _t, _s = _bridge(qapp)
    fake = FakeController()
    assert bridge.start(lambda: fake) is True
    assert bridge.pause() is True and bridge.state == BridgeState.PAUSED
    n = fake.pause_calls
    assert bridge.pause() is True  # repeated: deterministic no-op
    assert fake.pause_calls == n
    assert bridge.resume() is True and bridge.state == BridgeState.RUNNING
    n = fake.resume_calls
    assert bridge.resume() is True
    assert fake.resume_calls == n
    bridge.request_stop()
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.STOPPED)
    # pause/resume in terminal state are rejected safely
    assert bridge.pause() is False and bridge.resume() is False


def test_stop_while_running_repeated_stop_idempotent_and_no_worker_left(qapp):
    bridge, terminals, _s = _bridge(qapp)
    fake = FakeController()
    bridge.start(lambda: fake)
    main_name = threading.current_thread().name
    assert bridge.request_stop() is True
    assert bridge.state == BridgeState.STOPPING
    assert bridge.request_stop() is False  # repeated stop: no-op
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.STOPPED)
    assert fake.stop_calls == 1
    assert fake.stop_thread_names and fake.stop_thread_names[0] != main_name
    assert not fake.worker_alive()
    assert len(terminals) == 1


def test_completion_without_manual_stop_exactly_once(qapp):
    bridge, terminals, _s = _bridge(qapp)
    fake = FakeController(mode="complete")
    bridge.start(lambda: fake)
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.COMPLETED)
    assert len(terminals) == 1 and terminals[0].outcome == "COMPLETED"
    assert terminals[0].cleanup_verified is True
    # late stop request does not re-trigger terminal/persistence
    assert bridge.request_stop() is False
    qapp.processEvents()
    assert len(terminals) == 1


def test_worker_error_publishes_error_once_with_detail(qapp):
    bridge, terminals, _s = _bridge(qapp)
    fake = FakeController(mode="error")
    bridge.start(lambda: fake)
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.ERROR)
    assert len(terminals) == 1
    assert "FakeWorkerError" in (terminals[0].error or "")


def test_cleanup_failure_is_error_not_stopped(qapp):
    bridge, terminals, _s = _bridge(qapp)
    fake = FakeController(cleanup_verified=False)
    bridge.start(lambda: fake)
    assert bridge.request_stop() is True
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.ERROR)
    assert terminals[0].outcome == "ERROR"
    assert terminals[0].cleanup_verified is False
    assert not fake.worker_alive()


def test_shutdown_timeout_pends_without_terminal_until_worker_dies(qapp):
    # Stage 5.1: timeout is never proof of termination. While the worker
    # lives, no terminal outcome (and no persistence) may be published;
    # shutdown-pending is announced and monitoring continues. Only once
    # the worker actually terminates does exactly one terminal resolve.
    bridge, terminals, _s = _bridge(qapp, shutdown_timeout_s=0.3)
    pending = []
    bridge.shutdown_pending.connect(pending.append)
    fake = FakeController(stop_blocks=True)
    bridge.start(lambda: fake)
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.RUNNING)
    assert bridge.request_stop() is True
    assert _pump_until(qapp, lambda: len(pending) == 1, timeout_s=6.0)
    assert bridge.state == BridgeState.STOPPING
    assert bridge.worker_alive is True
    assert terminals == []  # nothing published while worker alive
    assert bridge.start(lambda: FakeController()) is False  # no start over live worker
    fake.release_stop()
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.STOPPED)
    assert len(terminals) == 1 and terminals[0].outcome == "STOPPED"
    assert not fake.worker_alive()
    assert not bridge.worker_alive


def test_start_rejected_while_stopping_and_event_loop_responsive(qapp):
    bridge, terminals, snaps = _bridge(qapp, shutdown_timeout_s=5.0)
    fake = FakeController(stop_blocks=True)
    bridge.start(lambda: fake)
    assert _pump_until(qapp, lambda: len(snaps) >= 2)
    assert bridge.request_stop() is True
    assert bridge.state == BridgeState.STOPPING
    called = []
    assert bridge.start(lambda: called.append(1) or FakeController()) is False
    assert called == []
    # event loop stays responsive while stop is blocked on the watcher
    before = len(snaps)
    for _ in range(30):
        qapp.processEvents()
        time.sleep(0.01)
    assert len(snaps) > before  # polling continued during shutdown
    assert bridge.state == BridgeState.STOPPING
    fake.release_stop()
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.STOPPED)
    assert len(terminals) == 1
    assert not fake.worker_alive()


def test_snapshot_immutability_and_nested_dict_read_only(qapp):
    bridge, _t, snaps = _bridge(qapp)
    fake = FakeController()
    bridge.start(lambda: fake)
    assert _pump_until(qapp, lambda: len(snaps) >= 1)
    snap = snaps[0]
    before = dict(snap.tls_states)
    with pytest.raises(Exception):
        snap.sim_time_s = 999.0
    # delivering/reading the snapshot through the bridge mutates nothing
    assert dict(snap.tls_states) == before
    bridge.request_stop()
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.STOPPED)
    assert dict(snap.tls_states) == before


def test_terminal_signal_exactly_once(qapp):
    bridge, terminals, _s = _bridge(qapp)
    sig = []
    bridge.terminal.connect(lambda o, d: sig.append(o))
    fake = FakeController(mode="complete")
    bridge.start(lambda: fake)
    assert _pump_until(qapp, lambda: bridge.state == BridgeState.COMPLETED)
    bridge.request_stop(); bridge.pause(); bridge.resume()
    qapp.processEvents()
    assert sig == ["COMPLETED"]
    assert len(terminals) == 1


def test_bridge_imports_no_production_worker_subprocess():
    code = (
        "import sys; sys.path.insert(0, r'" + str(ROOT) + "'); "
        "import platform_qt.live_bridge; "
        "assert 'sumo_live_worker' not in sys.modules; "
        "assert 'tkinter' not in sys.modules; "
        "assert 'traci' not in sys.modules; "
        "print('BRIDGE_CLEAN')"
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=120,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "BRIDGE_CLEAN" in result.stdout
