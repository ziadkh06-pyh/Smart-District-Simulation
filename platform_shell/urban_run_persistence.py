"""Explicit persistence observer for Levels 1–4 application lifecycles."""

from __future__ import annotations

from typing import Any
import uuid

from analysis.metrics import compute_full_metrics

from .run_store import RunStore, iso_utc, metric_states


def _level4_metrics(app: Any, time_min: float | None = None) -> dict[str, Any]:
    session = getattr(app, "session", None)
    sim = getattr(session, "level4_sim", None)
    if sim is None:
        return {}
    at_time = float(sim.horizon_min) if time_min is None else min(float(sim.horizon_min), max(0.0, time_min))
    metrics = dict(sim.summary_metrics(at_time))
    # These placeholders are explicitly unavailable in the deterministic model.
    metrics.pop("avg_waiting_time_min", None)
    metrics.pop("avg_journey_time_min", None)
    metrics.pop("completed_passengers", None)
    return metrics


class UrbanRunPersistence:
    """Store engine run boundaries and Level 4 deterministic playback runs.

    The engine observer methods are called immediately before and after the
    actual ``run_simulation`` function call, including the asynchronous worker.
    """

    def __init__(self, store: RunStore | None = None) -> None:
        self.app: Any = None
        try:
            self.store = store or RunStore()
            self._store_error: str | None = None
        except Exception as exc:
            self.store = None
            self._store_error = str(exc)
        self._active_runs: dict[str, dict[str, Any]] = {}
        self._level4_run_id: str | None = None
        # P2.6.1-R: exact-run navigation after Stop/natural completion.
        self.last_finished_run_id: str | None = None
        self.on_run_finished: Any = None  # Callable[[str, str], None] | None

    def attach(self, app: Any) -> None:
        """Attach after app construction for lifecycle shutdown/error reporting."""
        self.app = app
        app.run_lifecycle_observer = self
        app._platform_run_persistence = self
        if self._store_error:
            self._show_error(self._store_error)

    def _show_error(self, error: str) -> None:
        if self.app is None:
            self._store_error = error
            return
        var = getattr(self.app, "source_var", None) or getattr(self.app, "status_var", None)
        if var is not None:
            try:
                var.set(f"Run persistence failed: {error}")
            except Exception:
                pass

    def start_engine_run(
        self,
        *,
        level_id: str,
        scenario_id: str,
        configuration: dict[str, Any],
        engine_run_id: str,
        seed: int,
    ) -> str | None:
        """Create a record immediately before entering the engine call."""
        if self.store is None:
            return None
        try:
            record = self.store.create_run(
                level_id,
                scenario_id=scenario_id,
                run_configuration=configuration,
                metadata={"engine_run_id": engine_run_id, "seed": seed},
                provenance={"engine": "simulation.engine.run_simulation"},
            )
        except Exception as exc:
            self._show_error(str(exc))
            return None
        self._active_runs[record.run_id] = {"level_id": level_id}
        return record.run_id

    def complete_engine_run(self, run_id: str | None, output: dict[str, Any]) -> None:
        if run_id is None or run_id not in self._active_runs:
            return
        ended = iso_utc()
        metadata = dict(self._engine_metadata(output))
        try:
            metrics = compute_full_metrics(output)
        except Exception as exc:
            # Match UrbanSession's existing behavior: a valid engine result is
            # still completed when KPI extraction is unavailable.
            metrics = {}
            metadata["metrics_unavailable_reason"] = f"{type(exc).__name__}: {exc}"
        # P2.6.1-W (D-4): additive per-stop waiting capture from genuine
        # passenger event times (nested payload; no schema/behaviour change).
        try:
            from .run_results import compute_l13_passenger_service

            metrics = {**metrics, "passenger_service": compute_l13_passenger_service(output)}
        except Exception as exc:
            metadata["passenger_service_unavailable_reason"] = f"{type(exc).__name__}: {exc}"
        self._finish(run_id, "completed", metrics, metadata, ended_at_utc=ended)

    def fail_engine_run(self, run_id: str | None, error: BaseException) -> None:
        if run_id is None or run_id not in self._active_runs:
            return
        ended = iso_utc()
        self._finish(
            run_id,
            "failed",
            {},
            {"termination_reason": "engine_exception", "error_type": type(error).__name__, "error": str(error)},
            ended_at_utc=ended,
        )

    @staticmethod
    def _engine_metadata(output: dict[str, Any]) -> dict[str, Any]:
        meta = output.get("metadata", {})
        return {
            "engine_run_id": meta.get("run_id"),
            "engine_random_seed": meta.get("random_seed"),
        } if isinstance(meta, dict) else {}

    def _finish(
        self,
        run_id: str,
        status: str,
        metrics: dict[str, Any],
        metadata: dict[str, Any],
        *,
        ended_at_utc: str,
        invalid: str | None = None,
    ) -> None:
        # Remove first so UI and worker callbacks cannot finalize the same run twice.
        context = self._active_runs.pop(run_id, None)
        if context is None:
            return
        states = metric_states(metrics)
        if invalid:
            states = {key: invalid for key in metrics}
        if self.store is None:
            return
        try:
            self.store.finish_run(
                run_id,
                status,  # type: ignore[arg-type]
                available_metrics=metrics,
                metric_status=states,
                metadata=metadata,
                ended_at_utc=ended_at_utc,
            )
        except Exception as exc:
            self._show_error(str(exc))
            return
        self.last_finished_run_id = run_id

    def _invoke_finished_callback(self, run_id: str, status: str) -> None:
        callback = getattr(self, "on_run_finished", None)
        if callback is not None:
            try:
                callback(run_id, status)
            except Exception:
                pass

    def notify_playback_finished(self, app: Any) -> str | None:
        """Invoke the post-stop Results callback for the last finished run.

        Used by Levels 1-3 at first playback horizon reach (their record
        completed at engine time) — never invoked from workspace-close
        paths, so closing the app cannot trigger Results navigation.
        """
        run_id = self.last_finished_run_id
        if run_id is not None:
            self._invoke_finished_callback(run_id, "completed")
        return run_id

    def finalize_level4_stopped(self, app: Any) -> str | None:
        """Finalize the active Level 4 playback run as stopped (Stop action).

        Distinct from playback Reset, which retains its semantics and
        never finalizes. Returns the finished run ID (or None if no
        playback record is active) and invokes the Results callback.
        """
        run_id = self._level4_run_id
        if run_id is None or self.store is None:
            return None
        self._level4_run_id = None
        ended = iso_utc()
        try:
            at_time = float(app.time_var.get())
        except Exception:
            at_time = None
        self._finish(
            run_id,
            "stopped",
            _level4_metrics(app, at_time),
            {"termination_reason": "user_stop"},
            ended_at_utc=ended,
            invalid="invalid_incomplete",
        )
        if self.last_finished_run_id == run_id:
            self._invoke_finished_callback(run_id, "stopped")
            return run_id
        return None

    def start_level4(self, app: Any) -> None:
        """Begin a deterministic Level 4 playback record at the native Start event."""
        if self._level4_run_id is not None or self.store is None:
            return
        sim = app.session.level4_sim
        try:
            record = self.store.create_run(
                "x_junction",
                run_configuration={
                    "horizon_min": float(sim.horizon_min),
                    "dedicated_bus_lane": False,
                    "model": "deterministic_timetable",
                },
                metadata={"source": "level4_deterministic_playback"},
                provenance={"engine": "Level4NetworkSimulation"},
            )
        except Exception as exc:
            self._show_error(str(exc))
            return
        self._level4_run_id = record.run_id
        self._active_runs[record.run_id] = {"level_id": "x_junction", "level4": True}

    def complete_level4(self, app: Any) -> None:
        run_id = self._level4_run_id
        if run_id is None:
            return
        self._level4_run_id = None
        ended = iso_utc()
        self._finish(run_id, "completed", _level4_metrics(app), {"termination_reason": "horizon_reached"}, ended_at_utc=ended)
        if self.last_finished_run_id == run_id:
            self._invoke_finished_callback(run_id, "completed")

    def stop_open_runs(self, reason: str = "workspace_closed") -> None:
        """Finalize active work as stopped when the application view closes."""
        now = iso_utc()
        for run_id, context in list(self._active_runs.items()):
            metrics: dict[str, Any] = {}
            if context.get("level4") and self.app is not None:
                try:
                    metrics = _level4_metrics(self.app, float(self.app.time_var.get()))
                except Exception:
                    metrics = {}
                if self._level4_run_id == run_id:
                    self._level4_run_id = None
            self._finish(
                run_id,
                "stopped",
                metrics,
                {"termination_reason": reason},
                ended_at_utc=now,
                invalid="invalid_incomplete",
            )

