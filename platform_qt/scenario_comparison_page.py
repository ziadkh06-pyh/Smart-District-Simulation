"""Read-only numerical comparison of saved demand-scenario results."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import theme
from ._bundle import load_platform_module
from .scenario_definitions import (
    BASE_ROUTE_SCENARIO_ID,
    SCENARIOS,
    build_scenario_configuration,
)

_run_store = load_platform_module("run_store")
_run_results = load_platform_module("run_results")

_COMPARABLE_METRICS = (
    ("car_mean_speed_mps", "Average car speed (at end)", "m/s", "higher"),
    ("car_mean_wait_s", "Average car waiting (at end)", "s", "lower"),
    ("peak_waiting_queue", "Peak passenger queue", "passengers", "lower"),
    ("completed_total", "Passengers completed", "passengers", None),
    ("avg_passenger_journey_s", "Average passenger journey", "s", "lower"),
    ("avg_passenger_boarding_wait_s", "Average wait per boarding", "s", "lower"),
    ("boardings_B1", "B1 passenger boardings", "boardings", None),
    ("boardings_B2", "B2 passenger boardings", "boardings", None),
    ("boardings_B3", "B3 passenger boardings", "boardings", None),
)


def _numeric(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _metrics_for_record(record: Any) -> dict[str, float | None]:
    raw = dict(getattr(record, "available_metrics", {}) or {})
    metadata = dict(getattr(record, "metadata", {}) or {})
    summary = metadata.get("passenger_summary") or {}
    view = _run_results.build_run_view(record)
    service = view.get("passenger_service") or {}
    journey = service.get("journey_s") or {}
    bus_perf = view.get("bus_performance") or {}
    lines = {str(row.get("line")): row for row in bus_perf.get("lines", ())}

    metrics = {key: _numeric(raw.get(key)) for key, _label, _unit, _direction in _COMPARABLE_METRICS}
    metrics["completed_total"] = _numeric(summary.get("completed_total"))
    metrics["avg_passenger_journey_s"] = _numeric(journey.get("mean"))
    metrics["avg_passenger_boarding_wait_s"] = _numeric(service.get("avg_wait_per_boarding_s"))
    for line in ("B1", "B2", "B3"):
        metrics[f"boardings_{line}"] = _numeric(lines.get(line, {}).get("boardings"))
    return metrics


class ScenarioComparisonPage(QWidget):
    """Select and compare eligible completed runs saved by this application."""

    SCENARIO_CHOICES = ("F3", "HIGH_PASSENGER_DEMAND", "HIGH_CAR_DEMAND")

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        percentage_provider: Callable[[str], int] | None = None,
        store_factory: Callable[[], Any] | None = None,
    ) -> None:
        super().__init__(parent)
        # Kept as a source-compatible argument for shell callers from the
        # previous version. Eligibility comes from each saved run itself.
        self._percentage_provider = percentage_provider or (lambda _scenario: 50)
        self._store_factory = store_factory or _run_store.RunStore
        self._eligible_by_id: dict[str, Any] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)
        title = QLabel("Scenario Comparison")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        intro = QLabel("Compare saved completed results. This screen only reads the run store; it never starts or reruns a simulation.")
        intro.setObjectName("PageSubtitle")
        intro.setWordWrap(True)
        root.addWidget(intro)

        select_row = QHBoxLayout()
        self.scenario_a_combo = QComboBox()
        self.scenario_b_combo = QComboBox()
        for combo in (self.scenario_a_combo, self.scenario_b_combo):
            combo.addItem("Select a completed run…", None)
        select_row.addWidget(QLabel("Completed run A"))
        select_row.addWidget(self.scenario_a_combo)
        select_row.addSpacing(14)
        select_row.addWidget(QLabel("Completed run B"))
        select_row.addWidget(self.scenario_b_combo)
        self.refresh_button = QPushButton("Compare saved runs")
        self.refresh_button.setObjectName("PrimaryButton")
        select_row.addWidget(self.refresh_button)
        select_row.addStretch(1)
        root.addLayout(select_row)

        self.status_label = QLabel("Select scenarios and compare their latest completed matching runs.")
        self.status_label.setObjectName("CaptionText")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        table_frame = QFrame()
        table_frame.setObjectName("Card")
        table_layout = QVBoxLayout(table_frame)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels((
            "KPI", "Run A", "Run B",
            "Absolute difference", "Difference vs A", "Better",
        ))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        table_layout.addWidget(self.table)
        root.addWidget(table_frame, stretch=1)

        self.refresh_button.clicked.connect(self.refresh_comparison)
        self.scenario_a_combo.currentIndexChanged.connect(self._compare_selected)
        self.scenario_b_combo.currentIndexChanged.connect(self._compare_selected)
        self.refresh_comparison()

    @staticmethod
    def _is_eligible(record: Any) -> bool:
        """Accept only completed Level 5 runs whose saved identity and
        fingerprint agree with a configuration the current app can execute."""
        if getattr(record, "completion_status", None) != "completed":
            return False
        scenario_id = getattr(record, "scenario_id", None)
        if scenario_id not in SCENARIOS:
            return False
        try:
            config = dict(getattr(record, "run_configuration", {}) or {})
            percent = config.get("increase_percent")
            duration = config.get("simulation_duration_s")
            profile_id = config.get("profile_id")
            if isinstance(percent, bool) or not isinstance(percent, int):
                return False
            if isinstance(duration, bool) or not isinstance(duration, (int, float)):
                return False
            if not float(duration).is_integer():
                return False
            if config.get("scenario_id") != scenario_id:
                return False
            if config.get("base_route_scenario_id") != BASE_ROUTE_SCENARIO_ID:
                return False
            if config.get("passengers_enabled") is not True:
                return False
            if profile_id != "j2_accepted_v5":
                return False
            if duration <= 0 or (scenario_id == "F3" and percent != 0):
                return False
            expected_config = build_scenario_configuration(
                scenario_id, percent, profile_id=profile_id, end_s=int(duration)
            )
            if config.get("configuration_fingerprint") != expected_config["configuration_fingerprint"]:
                return False
            if config.get("demand_axis") != expected_config["demand_axis"]:
                return False
            pax = dict(config.get("passenger_demand") or {})
            expected_pax = expected_config["passenger_demand"]
            if pax.get("mode") != expected_pax["mode"] or pax.get("profile") != expected_pax["profile"]:
                return False
            if dict(pax.get("rates_per_min") or {}) != expected_pax["rates_per_min"]:
                return False
            cars = dict(config.get("car_demand") or {})
            expected_cars = expected_config["car_demand"]
            if cars.get("baseline_vehicle_count") != expected_cars["baseline_vehicle_count"]:
                return False
            if cars.get("added_vehicle_count") != expected_cars["added_vehicle_count"]:
                return False
            if scenario_id == "HIGH_CAR_DEMAND":
                expected_car_hash = expected_config["baseline_assets_sha256"]["cars"]
                if cars.get("source_sha256") != expected_car_hash:
                    return False
            return True
        except (KeyError, TypeError, ValueError, OSError):
            return False

    def _run_label(self, record: Any) -> str:
        config = dict(record.run_configuration or {})
        scenario_id = str(record.scenario_id)
        percent = int(config.get("increase_percent", 0))
        started = str(getattr(record, "started_at_utc", "") or "")
        short_id = str(record.run_id)[:8]
        return f"{SCENARIOS[scenario_id]['label']} (+{percent}%) · {started} · {short_id}"

    @staticmethod
    def _fmt(value: float | None, unit: str) -> str:
        if value is None:
            return "—"
        display = f"{value:,.2f}" if not value.is_integer() else f"{int(value):,}"
        return f"{display} {unit}".rstrip()

    @staticmethod
    def _better(a: float | None, b: float | None, direction: str | None,
                label_a: str, label_b: str) -> str:
        if direction is None or a is None or b is None:
            return "—"
        if a == b:
            return "Tie"
        b_is_better = b > a if direction == "higher" else b < a
        return label_b if b_is_better else label_a

    def refresh_comparison(self, *_args: Any) -> None:
        previous_a = self.scenario_a_combo.currentData()
        previous_b = self.scenario_b_combo.currentData()
        try:
            records = self._store_factory().list_runs(level_id="level5", status="completed")
        except Exception as exc:
            self._eligible_by_id = {}
            for combo in (self.scenario_a_combo, self.scenario_b_combo):
                combo.blockSignals(True)
                combo.clear()
                combo.addItem("Saved runs unavailable", None)
                combo.blockSignals(False)
            self.status_label.setText(
                f"Could not read saved runs ({type(exc).__name__}: {exc}). "
                "Check the run-store file and try refreshing again."
            )
            self.table.setRowCount(0)
            return
        eligible = [record for record in records if self._is_eligible(record)]
        self._eligible_by_id = {str(record.run_id): record for record in eligible}
        combos = (self.scenario_a_combo, self.scenario_b_combo)
        previous = (previous_a, previous_b)
        for combo, selected_id in zip(combos, previous):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Select a completed run…", None)
            for record in eligible:
                combo.addItem(self._run_label(record), str(record.run_id))
            index = combo.findData(selected_id) if selected_id else -1
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.blockSignals(False)
        # With two or more runs, preselect two different latest completed runs.
        if eligible:
            if self.scenario_a_combo.currentIndex() == 0:
                self.scenario_a_combo.setCurrentIndex(1)
            if len(eligible) > 1 and self.scenario_b_combo.currentIndex() == 0:
                alternate = next(
                    (i for i, record in enumerate(eligible, start=1)
                     if str(record.run_id) != self.scenario_a_combo.currentData()),
                    0,
                )
                self.scenario_b_combo.setCurrentIndex(alternate)
        self._compare_selected()

    def _compare_selected(self, *_args: Any) -> None:
        run_a = self.scenario_a_combo.currentData()
        run_b = self.scenario_b_combo.currentData()
        record_a = self._eligible_by_id.get(str(run_a)) if run_a else None
        record_b = self._eligible_by_id.get(str(run_b)) if run_b else None
        if record_a is None or record_b is None:
            self.status_label.setText(
                "No eligible completed runs are selected. Complete a Normal Day, "
                "High Passenger Demand, or High Car Demand run first. "
                "Failed, stopped, incomplete, stale, and incompatible runs are excluded."
            )
            self.table.setRowCount(0)
            return
        if record_a.run_id == record_b.run_id:
            self.status_label.setText("Select two different completed runs to compare.")
            self.table.setRowCount(0)
            return
        try:
            metrics_a = _metrics_for_record(record_a)
            metrics_b = _metrics_for_record(record_b)
        except Exception as exc:
            self.status_label.setText(
                f"Could not load saved KPI data ({type(exc).__name__}: {exc}). "
                "Refresh the saved-run list or inspect the run record."
            )
            self.table.setRowCount(0)
            return
        config_a = dict(record_a.run_configuration or {})
        config_b = dict(record_b.run_configuration or {})
        scenario_a, scenario_b = record_a.scenario_id, record_b.scenario_id
        label_a = f"{SCENARIOS[scenario_a]['label']} (+{config_a.get('increase_percent', 0)}%)"
        label_b = f"{SCENARIOS[scenario_b]['label']} (+{config_b.get('increase_percent', 0)}%)"
        self.status_label.setText(
            f"A: {label_a} · run {record_a.run_id[:8]}    |    "
            f"B: {label_b} · run {record_b.run_id[:8]}"
        )
        headers = ["KPI", label_a, label_b, "Absolute difference", "Difference vs A", "Better"]
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(_COMPARABLE_METRICS))
        for row, (key, label, unit, direction) in enumerate(_COMPARABLE_METRICS):
            a, b = metrics_a.get(key), metrics_b.get(key)
            values = [self._fmt(a, unit), self._fmt(b, unit)]
            if a is None or b is None:
                absolute = percentage = "—"
            else:
                absolute = self._fmt(abs(b - a), unit)
                percentage = f"{abs(b - a) / abs(a) * 100.0:.2f}%" if a != 0 else "—"
            cells = (label, *values, absolute, percentage, self._better(a, b, direction, label_a, label_b))
            for column, value in enumerate(cells):
                item = QTableWidgetItem(value)
                if column > 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, column, item)
        self.table.resizeColumnsToContents()
