"""Transactional, versioned local persistence for Unified Platform run records.

The application SQLite file is created under
``outputs/application_runs/run_store.sqlite3``. Tests should override it with
``SMART_DISTRICT_RUN_STORE_PATH`` or pass a temporary path. Each
operation uses a short transaction; terminal records are immutable so duplicate
shutdown callbacks cannot replace a saved result. A new process marks older
process-owned ``running`` records as interrupted during startup.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import uuid
from typing import Any, Iterator, Literal

from .contracts import RunRecord, RunStatus


SCHEMA_VERSION = 1
STORE_PATH_ENV = "SMART_DISTRICT_RUN_STORE_PATH"
DEFAULT_STORE_PATH = Path(__file__).resolve().parents[1] / "outputs" / "application_runs" / "run_store.sqlite3"
TerminalStatus = Literal["completed", "stopped", "failed"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime | None = None) -> str:
    return (value or utc_now()).astimezone(timezone.utc).isoformat(timespec="milliseconds")


def _duration_between(started: str | None, ended: str) -> float | None:
    """Compute elapsed seconds only when both timestamps parse and are ordered."""
    if not started:
        return None
    try:
        delta = (datetime.fromisoformat(ended) - datetime.fromisoformat(started)).total_seconds()
    except (TypeError, ValueError):
        return None
    return delta if delta >= 0 else None


def metric_states(metrics: dict[str, Any], *, state: str = "available") -> dict[str, str]:
    """Return explicit availability states, preserving real zeros and ``None``."""
    return {key: ("unavailable" if value is None else state) for key, value in metrics.items()}


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        return value
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "__dataclass_fields__"):
        return _jsonable(asdict(value))
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    raise TypeError(f"Run record contains unsupported value {type(value).__name__}")


def _record_from_json(payload: str) -> RunRecord:
    raw = json.loads(payload)
    raw["artifact_references"] = tuple(raw.get("artifact_references", ()))
    return RunRecord(**raw)


class RunStore:
    """Small API for creating, finalizing, listing, and loading persisted runs."""

    def __init__(self, path: str | Path | None = None, *, recover_orphans: bool = True) -> None:
        configured_path = path if path is not None else os.environ.get(STORE_PATH_ENV)
        self.path = Path(configured_path) if configured_path is not None else DEFAULT_STORE_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()
        if recover_orphans:
            self.recover_orphaned_runs()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA synchronous=FULL")
            yield conn
        finally:
            conn.close()

    def _initialize(self) -> None:
        with self._connection() as conn:
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"Run store schema {version} is newer than supported schema {SCHEMA_VERSION}"
                )
            if version == 0:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    conn.execute(
                        "CREATE TABLE runs ("
                        "run_id TEXT PRIMARY KEY, level_id TEXT NOT NULL, scenario_id TEXT, "
                        "completion_status TEXT NOT NULL, started_at_utc TEXT, ended_at_utc TEXT, "
                        "record_json TEXT NOT NULL)"
                    )
                    conn.execute(
                        "CREATE INDEX runs_level_status_started "
                        "ON runs(level_id, completion_status, started_at_utc DESC)"
                    )
                    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
                    conn.commit()
                except BaseException:
                    conn.rollback()
                    raise

    @staticmethod
    def _encode(record: RunRecord) -> str:
        return json.dumps(_jsonable(asdict(record)), ensure_ascii=False, allow_nan=False, separators=(",", ":"))

    def create_run(
        self,
        level_id: str,
        *,
        scenario_id: str | None = None,
        run_configuration: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        provenance: dict[str, Any] | None = None,
    ) -> RunRecord:
        """Insert a unique running record and return it."""
        run_id = str(uuid.uuid4())
        started = iso_utc()
        record = RunRecord(
            run_id=run_id,
            level_id=level_id,
            scenario_id=scenario_id,
            completion_status="running",
            run_configuration=_jsonable(run_configuration or {}),
            metadata=_jsonable(metadata or {}),
            provenance=_jsonable({**(provenance or {}), "process_id": os.getpid()}),
            started_at_utc=started,
        )
        self.save_run(record)
        return record

    def save_run(self, record: RunRecord) -> RunRecord:
        """Insert once or advance a running record; never replace a terminal run."""
        payload = self._encode(record)
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                existing = conn.execute("SELECT * FROM runs WHERE run_id=?", (record.run_id,)).fetchone()
                if existing is None:
                    conn.execute(
                        "INSERT INTO runs(run_id,level_id,scenario_id,completion_status,started_at_utc,ended_at_utc,record_json) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (record.run_id, record.level_id, record.scenario_id, record.completion_status,
                         record.started_at_utc, record.ended_at_utc, payload),
                    )
                    conn.commit()
                    return record
                current = _record_from_json(existing["record_json"])
                if current.completion_status != "running":
                    conn.commit()
                    return current
                conn.execute(
                    "UPDATE runs SET level_id=?,scenario_id=?,completion_status=?,started_at_utc=?,ended_at_utc=?,record_json=? WHERE run_id=?",
                    (record.level_id, record.scenario_id, record.completion_status, record.started_at_utc,
                     record.ended_at_utc, payload, record.run_id),
                )
                conn.commit()
                return record
            except BaseException:
                conn.rollback()
                raise

    def finish_run(
        self,
        run_id: str,
        status: TerminalStatus,
        *,
        available_metrics: dict[str, Any] | None = None,
        metric_status: dict[str, str] | None = None,
        metadata: dict[str, Any] | None = None,
        run_configuration: dict[str, Any] | None = None,
        artifact_references: tuple[str, ...] | None = None,
        ended_at_utc: str | None = None,
        duration_s: float | None = None,
    ) -> RunRecord:
        """Finalize a run once; repeated terminal calls return the first result."""
        ended = ended_at_utc or iso_utc()
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
                if row is None:
                    raise KeyError(f"Unknown run ID {run_id!r}")
                current = _record_from_json(row["record_json"])
                if current.completion_status != "running":
                    conn.commit()
                    return current
                if duration_s is None:
                    duration_s = _duration_between(current.started_at_utc, ended)
                record = RunRecord(
                    run_id=current.run_id,
                    level_id=current.level_id,
                    scenario_id=current.scenario_id,
                    completion_status=status,
                    run_configuration=(
                        _jsonable(run_configuration)
                        if run_configuration is not None
                        else current.run_configuration
                    ),
                    metadata=_jsonable({**dict(current.metadata), **(metadata or {})}),
                    available_metrics=_jsonable(available_metrics or {}),
                    artifact_references=artifact_references if artifact_references is not None else current.artifact_references,
                    provenance=current.provenance,
                    compatibility=current.compatibility,
                    started_at_utc=current.started_at_utc,
                    ended_at_utc=ended,
                    duration_s=duration_s,
                    metric_status=_jsonable(metric_status or {}),
                )
                conn.execute(
                    "UPDATE runs SET completion_status=?,ended_at_utc=?,record_json=? WHERE run_id=? AND completion_status='running'",
                    (status, ended, self._encode(record), run_id),
                )
                conn.commit()
                return record
            except BaseException:
                conn.rollback()
                raise

    def get_run(self, run_id: str) -> RunRecord | None:
        with self._connection() as conn:
            row = conn.execute("SELECT record_json FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return _record_from_json(row["record_json"]) if row else None

    def list_runs(
        self,
        *,
        level_id: str | None = None,
        status: RunStatus | None = None,
        limit: int | None = None,
    ) -> list[RunRecord]:
        """List newest saved runs, optionally filtered by level and final status."""
        clauses: list[str] = []
        params: list[Any] = []
        if level_id is not None:
            clauses.append("level_id=?")
            params.append(level_id)
        if status is not None:
            clauses.append("completion_status=?")
            params.append(status)
        sql = "SELECT record_json FROM runs"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY started_at_utc DESC, run_id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(max(0, int(limit)))
        with self._connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_record_from_json(row["record_json"]) for row in rows]

    def recover_orphaned_runs(self) -> int:
        """Mark other-process running rows interrupted after a desktop restart."""
        recovered = 0
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                rows = conn.execute("SELECT run_id,record_json FROM runs WHERE completion_status='running'").fetchall()
                for row in rows:
                    current = _record_from_json(row["record_json"])
                    if current.provenance.get("process_id") in (None, os.getpid()):
                        continue
                    ended = iso_utc()
                    invalid = {key: "invalid_incomplete" for key in current.available_metrics}
                    duration = _duration_between(current.started_at_utc, ended)
                    record = RunRecord(
                        run_id=current.run_id, level_id=current.level_id, scenario_id=current.scenario_id,
                        completion_status="stopped", run_configuration=current.run_configuration,
                        metadata={**dict(current.metadata), "termination_reason": "application_restart"},
                        available_metrics=current.available_metrics, artifact_references=current.artifact_references,
                        provenance=current.provenance, compatibility=current.compatibility,
                        started_at_utc=current.started_at_utc, ended_at_utc=ended, duration_s=duration,
                        metric_status={**dict(current.metric_status), **invalid},
                    )
                    conn.execute(
                        "UPDATE runs SET completion_status='stopped',ended_at_utc=?,record_json=? WHERE run_id=?",
                        (ended, self._encode(record), current.run_id),
                    )
                    recovered += 1
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
        return recovered

