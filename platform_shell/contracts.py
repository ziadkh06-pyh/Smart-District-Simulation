"""Small data contracts shared by future platform workspaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Mapping


RunStatus = Literal["running", "completed", "stopped", "failed", "unknown"]
MetricStatus = Literal[
    "available",
    "unavailable",
    "not_collected",
    "invalid_incomplete",
    "invalid_failed",
]


@dataclass(frozen=True)
class RunRecord:
    """Describes a real run without assuming every engine exposes every field.

    Represents a persisted run summary. Metric values retain their source
    semantics; ``metric_status`` distinguishes unavailable and invalid values.
    """

    run_id: str
    level_id: str
    scenario_id: str | None = None
    completion_status: RunStatus = "unknown"
    run_configuration: Mapping[str, Any] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)
    available_metrics: Mapping[str, Any] = field(default_factory=dict)
    artifact_references: tuple[str, ...] = ()
    provenance: Mapping[str, Any] = field(default_factory=dict)
    compatibility: Mapping[str, Any] = field(default_factory=dict)
    started_at_utc: str | None = None
    ended_at_utc: str | None = None
    duration_s: float | None = None
    metric_status: Mapping[str, MetricStatus | str] = field(default_factory=dict)
