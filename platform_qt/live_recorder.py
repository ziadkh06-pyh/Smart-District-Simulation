"""Run lifecycle recorder for the Qt live viewer (Phase 4, Stage 5).

Mirrors the Tk ``Level5WorkspaceAdapter`` record lifecycle verbatim in
semantics: create the run record at Start, finalize exactly once at
the bridge terminal outcome by merging controller metrics + final
snapshot fields, map states (completed -> available, stopped ->
invalid_incomplete, error/failed -> invalid_failed), and finish the
persisted record. The store is injected (production: the shared
``RunStore`` loaded via the bundle; tests: a tmp-isolated real store
or a fake). No navigation happens here — the viewer page reacts to
``finalize()`` returning True.
"""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from ._bundle import load_platform_module

_run_store = load_platform_module("run_store")
metric_states = _run_store.metric_states

DEFAULT_PROFILE_ID = "j2_accepted_v5"


def _sanitize_for_store(value: Any) -> Any:
    """Make a recorder payload persistable without changing stored meaning.

    Mirrors ``run_store._jsonable`` for supported types (primitives pass
    through untouched, NaN/inf floats -> None, Path -> str, dataclasses ->
    dicts, tuples/sets -> lists). Unknown objects become their ``str()``
    representation — visible in the record, never silently dropped and
    never silently replaced with empty values.
    """
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if value == value and value not in (float("inf"), float("-inf")) else None
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value) and not isinstance(value, type):
        return {str(k): _sanitize_for_store(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): _sanitize_for_store(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_sanitize_for_store(v) for v in value]
    return str(value)


class Level5RunRecorder:
    """Exactly-once RunStore recorder for one live run at a time."""

    def __init__(self, store: Any, *, shared: dict[str, Any] | None = None) -> None:
        self._store = store
        self._shared = shared if shared is not None else {}
        self._run_id: str | None = None
        self._run_configuration: dict[str, Any] | None = None
        self._finalize_attempted = False
        self.last_error: str | None = None

    @property
    def active_run_id(self) -> str | None:
        return self._run_id

    def begin(self, *, scenario: str, speed_label: str = "2x", seed: int = 42,
              end_s: float = 7200.0, scenario_config: dict[str, Any] | None = None) -> str | None:
        """Create the persisted run record. None on failure (no start)."""
        self._finalize_attempted = False
        self.last_error = None
        config = {
            "profile_id": DEFAULT_PROFILE_ID,
            "base_route_scenario_id": "F3",
            "increase_percent": int((scenario_config or {}).get("increase_percent", 0)),
            "passengers_enabled": True,
            "simulation_duration_s": float(end_s),
            "seed": int(seed),
            "speed_label": speed_label,
            "passenger_demand": {
                "mode": "continuous_v1",
                "profile": self._shared.get("effective_profile"),
                "rates_per_min": self._shared.get("rates_per_min"),
                "seed": None,  # filled from generation metadata at finalize if present
            },
            "passenger_demand_count": None,
        }
        try:
            rec = self._store.create_run(
                "level5",
                scenario_id=scenario,
                run_configuration=config,
                metadata={"passenger_mode": "ON", "configured_passenger_count": None},
                provenance={"engine": "SUMO/TraCI", "adapter": "QtLiveViewerPage"},
            )
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            self._run_id = None
            self._run_configuration = None
            return None
        self._run_id = rec.run_id
        self._run_configuration = config
        return self._run_id

    def finalize(self, outcome: Any) -> bool:
        """Persist the terminal outcome exactly once. True on success."""
        if self._run_id is None or self._finalize_attempted:
            return False
        self._finalize_attempted = True
        run_id = self._run_id
        config = dict(self._run_configuration or {})
        status = {"COMPLETED": "completed", "STOPPED": "stopped", "ERROR": "failed"}.get(
            str(getattr(outcome, "outcome", "")), "failed"
        )
        controller = getattr(outcome, "controller", None)
        snap = getattr(outcome, "snapshot", None)
        metrics: dict[str, Any] = {}
        if controller is not None:
            try:
                rm = controller.run_metrics
                if isinstance(rm, dict):
                    metrics.update(rm)
            except Exception:
                pass
            result = getattr(controller, "last_run_result", None)
            if result is not None:
                for key in ("sim_time_reached", "steps_executed", "run_elapsed_s"):
                    value = getattr(result, key, None)
                    if value is not None:
                        metrics[key] = value
        if snap is not None:
            for key in ("sim_time_s", "inserted_total", "arrived_total", "collisions_total",
                        "teleports_total", "active_cars", "active_buses",
                        "car_mean_speed_mps", "car_mean_wait_s"):
                value = getattr(snap, key, None)
                if value is not None:
                    metrics[key] = value
        if status == "completed":
            states = metric_states(metrics)
        elif status == "failed":
            states = {k: "invalid_failed" for k in metrics}
        else:
            states = {k: "invalid_incomplete" for k in metrics}

        metadata: dict[str, Any] = {"passenger_mode": "ON", "configured_passenger_count": None}
        gen = self._shared.get("passenger_demand")
        if isinstance(gen, dict):
            metadata["passenger_demand"] = gen
            if gen.get("total_passengers") is not None:
                metadata["passenger_demand_count"] = gen.get("total_passengers")
        effective_config = self._shared.get("effective_run_configuration")
        if isinstance(effective_config, dict):
            config = {**config, **effective_config}
            metadata["effective_scenario_configuration"] = effective_config
            fingerprint = effective_config.get("configuration_fingerprint")
            if fingerprint:
                metadata["configuration_fingerprint"] = str(fingerprint)
        if controller is not None:
            pax = getattr(controller, "last_passenger_summary", None)
            if pax is not None:
                try:
                    metadata["passenger_summary"] = asdict(pax) if is_dataclass(pax) else dict(pax)  # type: ignore[arg-type]
                except Exception:
                    # Never silently drop the summary: keep a visible form.
                    metadata["passenger_summary"] = str(pax)
            cleanup = getattr(controller, "last_cleanup", None)
            if cleanup is not None:
                metadata["cleanup"] = asdict(cleanup) if is_dataclass(cleanup) else str(cleanup)
            run_dir = getattr(controller, "run_dir", None)
            if run_dir:
                metadata["run_directory"] = str(run_dir)
            if self._shared.get("run_directory"):
                metadata["run_directory"] = str(self._shared["run_directory"])
        if status == "failed" and getattr(outcome, "error", None):
            metadata["termination_reason"] = "runtime_error"
            metadata["error"] = str(outcome.error)
        elif status == "stopped":
            metadata["termination_reason"] = "user_stop"
        try:
            # Defensive serialization at the recorder boundary (Stage 5.3-D):
            # sanitize first so finish_run's stricter _jsonable cannot reject
            # the whole finalization over one unknown-typed field.
            safe_metadata = _sanitize_for_store(metadata)
            safe_metrics = _sanitize_for_store(metrics)
            json.dumps(safe_metadata)  # belt-and-braces: must round-trip now
            self._store.finish_run(
                run_id, status, available_metrics=safe_metrics,
                metric_status=states, metadata=safe_metadata,
                run_configuration=_sanitize_for_store(config),
            )
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            return False
        self._run_id = None
        self._run_configuration = None
        return True


def make_production_recorder(*, shared: dict[str, Any] | None = None) -> Level5RunRecorder:
    """Recorder backed by the shared production RunStore (bundle-loaded)."""
    store = _run_store.RunStore()
    return Level5RunRecorder(store, shared=shared)
