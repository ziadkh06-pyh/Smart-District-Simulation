"""Qt worker bridge for the live simulation viewer (Phase 4, Stage 2).

Owns exactly one simulation controller at a time and delivers its
published snapshots to the Qt UI thread through signals. The bridge
never imports or constructs a real controller, never touches TraCI,
and never calls a blocking join on the UI thread: stop/shutdown runs
on a dedicated watcher thread and reports back through a queued Qt
invocation.

Thread ownership (unchanged from the Tk app, verified in Stage 0):
the controller's own worker thread exclusively owns the SUMO process
and TraCI connection. The only controller methods the bridge calls
from the UI thread are the ones that are lock/event-guarded by design
in the controller: ``get_latest_snapshot()`` (lock), ``is_running`` /
``last_cleanup`` (lock), ``pause()``/``resume()`` (``threading.Event``
set/clear) and ``is_paused``. ``start()`` is called once at launch
(it only spawns the worker thread) and ``stop()`` (which joins) is
only ever called from the bridge's shutdown watcher thread.

State machine (legal transitions):

    IDLE      --start-->            STARTING
    STARTING  --controller.start ok-> RUNNING
    STARTING  --failure-->          ERROR (terminal)
    RUNNING   --pause-->            PAUSED
    PAUSED    --resume-->           RUNNING
    RUNNING|PAUSED|STARTING --stop--> STOPPING
    STOPPING  --watcher ok-->       STOPPED (terminal)
    STOPPING  --timeout/unverified/exc--> ERROR (terminal)
    RUNNING   --snapshot finished, cleanup verified--> COMPLETED (terminal)
    RUNNING   --snapshot error / cleanup unverified--> ERROR (terminal)
    terminal  --start (after cleanup finished)--> STARTING (new run token)

Repeated pause/resume/stop requests in a state where they are already
in effect are deterministic no-ops. ``start()`` while STARTING/RUNNING/
PAUSED/STOPPING is rejected. Exactly one terminal outcome is published
per run (signal + injected persistence callback, each at most once).

Persistence boundary: the bridge knows nothing about RunStore. An
injected ``on_terminal`` callback receives a ``TerminalOutcome`` once
per run that had a controller. Stage 5 will wire that callback to the
existing adapter finalization logic (metrics merge from controller
snapshot + ``run_metrics`` + passenger summary, `RunStore.finish_run`,
then Results navigation for completed/stopped only).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer, Signal


class BridgeState:
    IDLE = "IDLE"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    STOPPING = "STOPPING"
    COMPLETED = "COMPLETED"
    STOPPED = "STOPPED"
    ERROR = "ERROR"


TERMINAL_STATES = (BridgeState.COMPLETED, BridgeState.STOPPED, BridgeState.ERROR)


@dataclass(frozen=True)
class TerminalOutcome:
    """Exactly-once terminal result for one run (persistence boundary)."""

    outcome: str  # COMPLETED | STOPPED | ERROR
    snapshot: Any | None
    cleanup_verified: bool | None
    error: str | None
    run_seq: int
    controller: Any | None = None  # set at publication for the recorder boundary


class LiveControllerBridge(QObject):
    """Lifecycle bridge for exactly one injected simulation controller."""

    state_changed = Signal(str)
    snapshot_ready = Signal(object)
    terminal = Signal(str, str)  # (outcome, detail)
    # Emitted from the watcher thread; queued automatically to the
    # bridge's (UI) thread because the receiver lives there.
    _watcher_finished = Signal(int, object, object)
    # Stage 5.1: emitted once when the stop bound passes while the
    # worker is still alive. No terminal state is published yet.
    shutdown_pending = Signal(str)

    # ~60 Hz polling: the worker publishes a snapshot per simulation step
    # (every ~14 ms wall at 5x); latest-wins identity dedup in _poll keeps
    # consumption lossless at 1x while avoiding multi-second vehicle jumps
    # at higher speeds that a 40 ms poll caused (measured: 3 sim-s/frame).
    _POLL_MS = 16

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        on_terminal: Callable[[TerminalOutcome], None] | None = None,
        shutdown_timeout_s: float = 8.0,
        poll_ms: int = _POLL_MS,
    ) -> None:
        super().__init__(parent)
        self._on_terminal = on_terminal
        self._shutdown_timeout_s = float(shutdown_timeout_s)
        self._state = BridgeState.IDLE
        self._controller: Any | None = None
        self._run_seq = 0
        self._stop_requested = False
        self._terminal_published = False
        self._watcher: threading.Thread | None = None
        self._watcher_done = False
        self._stop_deadline: float | None = None
        self._last_snapshot: Any | None = None
        self._last_cleanup: Any | None = None
        self._shutdown_pending_announced = False
        self._deferred_outcome: TerminalOutcome | None = None
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(poll_ms)
        self._poll_timer.timeout.connect(self._poll)
        self._watcher_finished.connect(self._finish_stop)

    # ── introspection ──────────────────────────────────────────────────────
    @property
    def state(self) -> str:
        return self._state

    @property
    def worker_alive(self) -> bool:
        """True while the shutdown watcher or the controller worker lives.

        This is the ONLY authoritative liveness check for closing the
        application: a published terminal state may never be treated as
        proof of termination while this is True (Stage 5.1).
        """
        if self._watcher is not None and self._watcher.is_alive():
            return True
        controller = self._controller
        if controller is not None:
            try:
                return bool(controller.is_running)
            except Exception:
                return False
        return False

    @property
    def is_active(self) -> bool:
        return self._state in (
            BridgeState.STARTING,
            BridgeState.RUNNING,
            BridgeState.PAUSED,
            BridgeState.STOPPING,
        )

    def _set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.state_changed.emit(state)

    # ── lifecycle ──────────────────────────────────────────────────────────
    def start(self, controller_factory: Callable[[], Any]) -> bool:
        """Start a new run via an injected factory. False = rejected."""
        if self.is_active:
            return False
        if self.worker_alive:
            return False  # never start over a still-living previous worker
        self._shutdown_pending_announced = False
        self._deferred_outcome = None
        self._run_seq += 1
        seq = self._run_seq
        self._stop_requested = False
        self._terminal_published = False
        self._watcher = None
        self._watcher_done = False
        self._stop_deadline = None
        self._last_snapshot = None
        self._last_cleanup = None
        self._set_state(BridgeState.STARTING)
        try:
            controller = controller_factory()
        except Exception as exc:
            # persist=True: if a recorder already began a record, its
            # callback finalizes it as failed instead of leaving it running.
            self._publish_terminal(
                TerminalOutcome(BridgeState.ERROR, None, None, f"{type(exc).__name__}: {exc}", seq),
                persist=True,
            )
            return False
        self._controller = controller
        try:
            controller.start()
        except Exception as exc:
            self._controller = None
            self._publish_terminal(
                TerminalOutcome(BridgeState.ERROR, None, None, f"{type(exc).__name__}: {exc}", seq),
                persist=True,
            )
            return False
        self._set_state(BridgeState.RUNNING)
        self._poll_timer.start()
        return True

    def provisional_metrics(self) -> dict[str, Any]:
        """Best-effort live snapshot/metrics for the provisional dashboard.

        Read-only: last published snapshot + controller run_metrics, both
        lock-guarded in the controller. Missing pieces stay absent (the
        dashboard renders them Unavailable — nothing is fabricated).
        """
        out: dict[str, Any] = {"snapshot": self._last_snapshot}
        controller = self._controller
        if controller is not None:
            try:
                rm = controller.run_metrics
                if isinstance(rm, dict):
                    out["run_metrics"] = rm
            except Exception:
                pass
            try:
                if self._last_snapshot is None:
                    out["snapshot"] = controller.get_latest_snapshot()
            except Exception:
                pass
        return out

    def pause(self) -> bool:
        """RUNNING -> PAUSED. Repeated calls are deterministic no-ops."""
        if self._state == BridgeState.PAUSED:
            return True
        if self._state != BridgeState.RUNNING or self._controller is None:
            return False
        self._controller.pause()  # threading.Event set — UI-thread safe by design
        self._set_state(BridgeState.PAUSED)
        return True

    _SPEED_LABELS = ("1x", "2x", "5x", "10x")

    def set_speed(self, label: str) -> bool:
        """Forward a playback-speed label to the controller if supported.

        The real controller's ``set_speed_label`` is lock-guarded and only
        changes wall-clock pacing (step length/semantics unchanged, per
        the worker's own ``SPEED_STEP_DELAYS_S``). Unknown labels and
        controllers without the method are rejected/no-op.
        """
        if label not in self._SPEED_LABELS:
            return False
        controller = self._controller
        if controller is None:
            return False
        setter = getattr(controller, "set_speed_label", None)
        if not callable(setter):
            return False
        setter(label)
        return True

    def resume(self) -> bool:
        """PAUSED -> RUNNING. Repeated calls are deterministic no-ops."""
        if self._state == BridgeState.RUNNING:
            return True
        if self._state != BridgeState.PAUSED or self._controller is None:
            return False
        self._controller.resume()  # threading.Event clear — UI-thread safe by design
        self._set_state(BridgeState.RUNNING)
        return True

    def request_stop(self) -> bool:
        """Asynchronous stop: joins only on the watcher thread."""
        if self._state in (BridgeState.IDLE,) or self._state in TERMINAL_STATES:
            return False
        if self._state == BridgeState.STOPPING:
            return False  # idempotent
        if self._controller is None:
            return False
        self._stop_requested = True
        self._set_state(BridgeState.STOPPING)
        self._stop_deadline = time.monotonic() + self._shutdown_timeout_s + 2.0
        seq = self._run_seq
        controller = self._controller
        timeout_s = self._shutdown_timeout_s

        def _watch() -> None:
            cleanup = None
            exc: Exception | None = None
            try:
                # Positional on purpose (Stage 5.3-D.1): the production
                # controller signature is stop(join_timeout_s=8.0); passing
                # timeout= raised TypeError before the body ever ran.
                cleanup = controller.stop(timeout_s)
            except Exception as err:  # controller stop raised
                exc = err
            self._watcher_done = True
            self._watcher_finished.emit(seq, cleanup, exc)

        self._watcher = threading.Thread(target=_watch, name="live-bridge-stop-watcher", daemon=True)
        self._watcher.start()
        return True

    # Slot handler: invoked (queued) from the watcher thread via signal.
    def _finish_stop(self, seq: int, cleanup: Any, exc: BaseException | None) -> None:
        if seq != self._run_seq or self._terminal_published:
            return

        # The queued signal can reach the UI thread just before the
        # watcher thread returns. Join it before publishing terminal state
        # so worker_alive is authoritative immediately after STOPPED/ERROR.
        watcher = self._watcher
        if watcher is not None and watcher is not threading.current_thread():
            watcher.join()

        self._last_cleanup = cleanup
        if exc is not None:
            outcome = TerminalOutcome(
                BridgeState.ERROR, self._last_snapshot, False,
                f"{type(exc).__name__}: {exc}", seq,
            )
        elif cleanup is not None and getattr(cleanup, "terminated_verified", True) is False:
            outcome = TerminalOutcome(
                BridgeState.ERROR, self._last_snapshot, False,
                "cleanup not verified", seq,
            )
        else:
            verified = bool(getattr(cleanup, "terminated_verified", True)) if cleanup is not None else None
            outcome = TerminalOutcome(BridgeState.STOPPED, self._last_snapshot, verified, None, seq)
        # Stage 5.1: whatever the watcher reported, no terminal outcome
        # may be published while the worker is still alive. Defer and
        # keep monitoring; _poll publishes only once is_running is False
        # (refreshing cleanup_verified from the controller at that point).
        still_running = False
        if self._controller is not None:
            try:
                still_running = bool(self._controller.is_running)
            except Exception:
                still_running = False
        if still_running:
            if outcome.outcome != BridgeState.ERROR:
                outcome = TerminalOutcome(
                    BridgeState.ERROR, outcome.snapshot, False,
                    "shutdown timeout: worker still running after stop bound", seq,
                )
            self._deferred_outcome = outcome
            if not self._shutdown_pending_announced:
                self._shutdown_pending_announced = True
                self.shutdown_pending.emit("worker still terminating after stop bound")
            return
        self._publish_terminal(outcome, persist=True)

    def wait_until_idle(self, timeout_s: float = 15.0) -> bool:
        """Bounded app-shutdown helper: pumps the event loop (never a raw
        blocking join on the UI thread) until a terminal state or timeout.
        Intended only for window-close paths; returns True if terminal."""
        from PySide6.QtWidgets import QApplication

        deadline = time.monotonic() + float(timeout_s)
        app = QApplication.instance()
        while self._state not in TERMINAL_STATES and self._state != BridgeState.IDLE:
            if time.monotonic() > deadline:
                return False
            if app is not None:
                app.processEvents()
            time.sleep(0.01)
        return self._state in TERMINAL_STATES

    # ── polling / terminal publication ─────────────────────────────────────
    def _poll(self) -> None:
        if self._terminal_published:
            return
        # Deferred outcome (watcher returned while worker still alive):
        # publish only once the worker has actually terminated.
        if self._deferred_outcome is not None:
            ctrl = self._controller
            alive = True
            try:
                alive = bool(ctrl.is_running) if ctrl is not None else False
            except Exception:
                alive = False
            if not alive:
                outcome = self._deferred_outcome
                self._deferred_outcome = None
                cleanup = getattr(ctrl, "last_cleanup", None) if ctrl is not None else None
                if cleanup is not None:
                    import dataclasses

                    outcome = dataclasses.replace(
                        outcome,
                        cleanup_verified=bool(getattr(cleanup, "terminated_verified", outcome.cleanup_verified)),
                        snapshot=self._last_snapshot or outcome.snapshot,
                    )
                self._publish_terminal(outcome, persist=True)
            return
        # Shutdown timeout watchdog (checked on the UI timer; the watcher
        # thread may still be blocked inside controller.stop()). Stage 5.1:
        # expiry is NOT proof of termination — announce shutdown-pending
        # once and keep monitoring; no terminal state is published while
        # the worker lives.
        if (
            self._state == BridgeState.STOPPING
            and self._stop_deadline is not None
            and not self._watcher_done
            and not self._shutdown_pending_announced
            and time.monotonic() > self._stop_deadline
        ):
            self._shutdown_pending_announced = True
            self.shutdown_pending.emit(
                "shutdown timeout: worker still terminating (monitoring continues)"
            )
            return
        controller = self._controller
        if controller is None:
            return
        try:
            snap = controller.get_latest_snapshot()
        except Exception as exc:
            self._publish_terminal(
                TerminalOutcome(BridgeState.ERROR, self._last_snapshot, False,
                                f"{type(exc).__name__}: {exc}", self._run_seq),
                persist=True,
            )
            return
        if snap is not None and snap is not self._last_snapshot:
            self._last_snapshot = snap
            self.snapshot_ready.emit(snap)  # read-only: never mutated here
        if snap is not None and getattr(snap, "finished", False) and not self._stop_requested:
            # Natural completion/error: finalize only once the worker is
            # no longer running (cleanup metadata is then available).
            try:
                running = bool(controller.is_running)
            except Exception:
                running = False
            if not running:
                cleanup = getattr(controller, "last_cleanup", None)
                self._last_cleanup = cleanup
                error_msg = getattr(snap, "error_msg", None)
                if error_msg:
                    outcome = TerminalOutcome(BridgeState.ERROR, snap, None, str(error_msg), self._run_seq)
                elif cleanup is not None and getattr(cleanup, "terminated_verified", True) is False:
                    outcome = TerminalOutcome(BridgeState.ERROR, snap, False, "cleanup not verified", self._run_seq)
                else:
                    verified = bool(getattr(cleanup, "terminated_verified", True)) if cleanup is not None else None
                    outcome = TerminalOutcome(BridgeState.COMPLETED, snap, verified, None, self._run_seq)
                self._publish_terminal(outcome, persist=True)

    def _publish_terminal(self, outcome: TerminalOutcome, *, persist: bool) -> None:
        if self._terminal_published:
            return  # exactly-once guarantee
        self._terminal_published = True
        if outcome.controller is None and self._controller is not None:
            import dataclasses

            outcome = dataclasses.replace(outcome, controller=self._controller)
        self._poll_timer.stop()
        self._set_state(outcome.outcome)
        self.terminal.emit(outcome.outcome, outcome.error or "")
        if persist and self._on_terminal is not None:
            self._on_terminal(outcome)
        # Release the controller reference; a new start() is rejected
        # while a shutdown watcher is still alive (checked in start()).
        self._controller = None

    def cleanup(self) -> None:
        """Stop polling and release references (does not force-join)."""
        self._poll_timer.stop()
        if self.is_active:
            self.request_stop()
