"""Reports & Export: export a completed saved run's results to CSV.

Read-only over the run store: listing and exporting never alter saved runs.
Only metrics that actually exist in the selected record are exported;
unavailable values are written as empty fields, never as zeroes.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtWidgets import QComboBox

from . import theme  # noqa: F401  (style object names come from the app theme)
from ._bundle import load_platform_module
from .scenario_comparison_page import _COMPARABLE_METRICS, _metrics_for_record
from .scenario_definitions import SCENARIOS

_run_store = load_platform_module("run_store")

CSV_METADATA_COLUMNS = (
    "Run ID",
    "Scenario",
    "Status",
    "Started (UTC)",
    "Ended (UTC)",
    "Duration (s)",
)


def csv_columns() -> list[str]:
    """Stable, human-readable CSV headings for a run export."""
    return list(CSV_METADATA_COLUMNS) + [label for _key, label, _unit, _dir in _COMPARABLE_METRICS]


def _format_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return f"{value:.10g}"
    return str(value)


def _scenario_label(record: Any) -> str:
    scenario_id = getattr(record, "scenario_id", None)
    if scenario_id and scenario_id in SCENARIOS:
        return str(SCENARIOS[scenario_id]["label"])
    return str(scenario_id or "")


def _record_metrics(record: Any) -> dict[str, float | None]:
    """Comparable metrics for a record, reusing the comparison extraction.

    Falls back to the record's raw numeric metrics if the derived view
    cannot be built for this record, so an export never invents values.
    """
    try:
        return _metrics_for_record(record)
    except Exception:
        raw = dict(getattr(record, "available_metrics", {}) or {})
        fallback: dict[str, float | None] = {}
        for key, _label, _unit, _dir in _COMPARABLE_METRICS:
            value = raw.get(key)
            fallback[key] = float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        summary = (getattr(record, "metadata", {}) or {}).get("passenger_summary") or {}
        completed = summary.get("completed_total") if isinstance(summary, dict) else None
        fallback["completed_total"] = (
            float(completed) if isinstance(completed, (int, float)) and not isinstance(completed, bool) else None
        )
        return fallback


def export_run_to_csv(record: Any, path: str | Path, *, overwrite: bool = False) -> Path:
    """Write one saved run (metadata + available metrics) to ``path`` as CSV.

    Raises ValueError when no record is given, FileExistsError when the
    destination exists and ``overwrite`` is False, and propagates OSError
    from the filesystem. Missing metric values become empty fields.
    """
    if record is None:
        raise ValueError("No saved run selected for export.")
    destination = Path(path)
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite existing file: {destination.name}")
    metrics = _record_metrics(record)
    status = str(getattr(record, "completion_status", "") or "")
    row: list[Any] = [
        str(getattr(record, "run_id", "") or ""),
        _scenario_label(record),
        status[:1].upper() + status[1:] if status else "",
        str(getattr(record, "started_at_utc", "") or ""),
        str(getattr(record, "ended_at_utc", "") or ""),
        _format_value(getattr(record, "duration_s", None)),
    ]
    row.extend(_format_value(metrics.get(key)) for key, _label, _unit, _dir in _COMPARABLE_METRICS)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(csv_columns())
        writer.writerow(row)
    return destination


class ReportsExportPage(QWidget):
    """Choose a completed saved run and export its results to CSV."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        store_factory: Callable[[], Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self._store_factory = store_factory or _run_store.RunStore
        self._records: list[Any] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(12)

        title = QLabel("Reports & Export")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        subtitle = QLabel(
            "Export the results of a completed saved run to a CSV file. "
            "This page only reads saved runs; it never starts a simulation."
        )
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        select_row = QHBoxLayout()
        select_row.addWidget(QLabel("Completed run"))
        self.run_combo = QComboBox()
        select_row.addWidget(self.run_combo, stretch=1)
        self.refresh_button = QPushButton("Refresh list")
        self.refresh_button.setObjectName("SecondaryButton")
        self.refresh_button.clicked.connect(self.refresh_runs)
        select_row.addWidget(self.refresh_button)
        layout.addLayout(select_row)

        self.export_button = QPushButton("Export CSV…")
        self.export_button.setObjectName("PrimaryButton")
        self.export_button.clicked.connect(self.export_selected)
        layout.addWidget(self.export_button, alignment=Qt.AlignmentFlag.AlignLeft)

        self.status_label = QLabel("")
        self.status_label.setObjectName("BodyText")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)
        layout.addStretch(1)

        self.refresh_runs()

    # -- data -------------------------------------------------------------
    def refresh_runs(self) -> None:
        self._records = []
        self.run_combo.clear()
        try:
            records = self._store_factory().list_runs(status="completed")
        except Exception as exc:
            self.run_combo.addItem("No completed runs available", None)
            self.export_button.setEnabled(False)
            self.status_label.setText(
                f"Could not load saved runs ({type(exc).__name__}: {exc})."
            )
            return
        self._records = list(records)
        if not self._records:
            self.run_combo.addItem("No completed runs saved yet", None)
            self.export_button.setEnabled(False)
            self.status_label.setText(
                "No completed runs are available to export yet. "
                "Run a simulation to completion first."
            )
            return
        for record in self._records:
            started = str(getattr(record, "started_at_utc", "") or "")[:10]
            label = _scenario_label(record) or "Saved run"
            suffix = f" · {started}" if started else ""
            self.run_combo.addItem(f"{label}{suffix}", str(getattr(record, "run_id", "")))
        self.export_button.setEnabled(True)
        self.status_label.setText("")

    def selected_record(self) -> Any | None:
        run_id = self.run_combo.currentData()
        if run_id is None:
            return None
        for record in self._records:
            if str(getattr(record, "run_id", "")) == str(run_id):
                return record
        return None

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh_runs()

    # -- export -------------------------------------------------------------
    def export_selected(self) -> bool:
        record = self.selected_record()
        if record is None:
            self.status_label.setText("No completed run is available to export.")
            return False
        scenario_id = str(getattr(record, "scenario_id", "") or "run").lower()
        run_short = str(getattr(record, "run_id", ""))[:8] or "run"
        suggested = f"smart-district-{scenario_id}-{run_short}.csv"
        path, _filter = QFileDialog.getSaveFileName(
            self, "Export run results", suggested, "CSV files (*.csv)"
        )
        if not path:
            self.status_label.setText("Export cancelled.")
            return False
        try:
            # The native dialog has already confirmed any overwrite with the
            # user; pass that confirmation through explicitly.
            exported = export_run_to_csv(record, path, overwrite=True)
        except (OSError, ValueError) as exc:
            self.status_label.setText(f"Export failed: {exc}")
            return False
        self.status_label.setText(f"Exported to {exported.name}")
        return True
