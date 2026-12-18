"""Read-only numerical comparison of saved demand-scenario results."""

from __future__ import annotations

from typing import Any, Callable
import copy
import hashlib

from PySide6.QtCore import Qt, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGraphicsDropShadowEffect, QToolButton
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QGridLayout,
    QHeaderView,
    QSizePolicy,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ._bundle import load_platform_module
from .scenario_definitions import (
    BASE_ROUTE_SCENARIO_ID,
    SCENARIOS,
    baseline_inputs,
    build_scenario_configuration,
    configuration_fingerprint,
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


def _has_compatible_asset_fingerprint(
    config: dict[str, Any], expected_config: dict[str, Any]
) -> bool:
    """Accept historical LF/CRLF-only differences for the stops XML asset.

    The XML bytes are identical apart from line endings. All other baseline
    asset hashes and the full configuration fingerprint must still match.
    """
    recorded_assets = config.get("baseline_assets_sha256")
    expected_assets = expected_config.get("baseline_assets_sha256")
    if not isinstance(recorded_assets, dict) or not isinstance(expected_assets, dict):
        return False
    if set(recorded_assets) != set(expected_assets):
        return False
    if any(
        recorded_assets.get(key) != expected_assets.get(key)
        for key in expected_assets
        if key != "stops"
    ):
        return False

    try:
        stop_bytes = baseline_inputs()["stops"].read_bytes()
    except OSError:
        return False
    normalized = stop_bytes.replace(b"\r\n", b"\n")
    lf_hash = hashlib.sha256(normalized).hexdigest()
    crlf_hash = hashlib.sha256(normalized.replace(b"\n", b"\r\n")).hexdigest()
    recorded_stop_hash = recorded_assets.get("stops")
    if recorded_stop_hash not in {lf_hash, crlf_hash}:
        return False

    legacy_expected = copy.deepcopy(expected_config)
    legacy_expected["baseline_assets_sha256"]["stops"] = recorded_stop_hash
    return (
        config.get("configuration_fingerprint")
        == configuration_fingerprint(legacy_expected)
    )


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


class _HoverMetricCard(QFrame):
    """Lightweight KPI card with a restrained native Qt hover response."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("MetricCard")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._shadow = QGraphicsDropShadowEffect(self)
        self._shadow.setBlurRadius(7)
        self._shadow.setOffset(0, 1)
        self._shadow.setColor(QColor(30, 62, 88, 48))
        self.setGraphicsEffect(self._shadow)
        self._animation = QPropertyAnimation(self._shadow, b"blurRadius", self)
        self._animation.setDuration(170)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def enterEvent(self, event: Any) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._shadow.blurRadius())
        self._animation.setEndValue(17.0)
        self._animation.start()
        self.setProperty("hovered", True)
        self.style().unpolish(self)
        self.style().polish(self)
        super().enterEvent(event)

    def leaveEvent(self, event: Any) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._shadow.blurRadius())
        self._animation.setEndValue(7.0)
        self._animation.start()
        self.setProperty("hovered", False)
        self.style().unpolish(self)
        self.style().polish(self)
        super().leaveEvent(event)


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
        self.setObjectName("ScenarioComparisonPage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setStyleSheet("""
            QWidget#ScenarioComparisonPage {
                background: #F1EFE7;
                color: #20364B;
            }
            QWidget#ScenarioComparisonPage QLabel { background: transparent; color: #263D52; }
            QLabel#PageTitle { color: #173B5E; font-size: 24px; font-weight: 750; }
            QLabel#PageSubtitle { color: #657789; font-size: 12px; }
            QLabel#SectionHeading { color: #173B5E; font-size: 15px; font-weight: 700; padding-top: 2px; }
            QLabel#SmallCaption { color: #718194; font-size: 10px; }
            QFrame#ComparisonPanel, QFrame#MetricCard {
                background: #FBFAF6;
                border: 1px solid #D8DDE0;
                border-radius: 9px;
            }
            QFrame#MetricCard {
                border: 1px solid #D8DDE0;
                border-top: 4px solid #397FAF;
                border-radius: 10px;
                background: #FBFAF6;
            }
            QFrame#MetricCard[hovered="true"] {
                border: 1px solid #78A9C9;
                border-top: 4px solid #286D9F;
                background: #FFFFFF;
            }
            QLabel#MetricEyebrow { color: #64788B; font-size: 10px; font-weight: 750; }
            QLabel#MetricValue { color: #173B5E; font-size: 19px; font-weight: 800; }
            QLabel#MetricDelta {
                color: #526A7D; font-size: 10px; font-weight: 700;
                background: #EEF2F4; border-radius: 5px; padding: 4px 7px;
            }
            QLabel#MetricDelta[state="good"] {
                color: #187447; background: #E5F3EA;
            }
            QLabel#MetricDelta[state="bad"] {
                color: #B33B3B; background: #F9E9E7;
            }
            QLabel#MetricDelta[state="neutral"] {
                color: #426782; background: #EAF1F5;
            }
            QToolButton#DisclosureButton {
                color: #286D9F; background: transparent; border: 0;
                padding: 7px 2px; font-weight: 700; text-align: left;
            }
            QToolButton#DisclosureButton:hover { color: #174E78; }
            QLabel#RunAHeading { color: #2F79AC; font-weight: 750; }
            QLabel#RunBHeading { color: #173B5E; font-weight: 750; }
            QComboBox {
                background: #FFFFFF; color: #20364B;
                border: 1px solid #C8D1D8; border-radius: 6px;
                padding: 7px 9px; min-height: 20px;
            }
            QComboBox:focus { border: 2px solid #4389B8; }
            QComboBox QAbstractItemView {
                background: #FFFFFF; color: #20364B;
                selection-background-color: #DCEAF4; selection-color: #173B5E;
            }
            QPushButton#PrimaryButton {
                background: #286D9F; color: #FFFFFF; border: 0;
                border-radius: 6px; padding: 9px 15px; font-weight: 700;
            }
            QPushButton#PrimaryButton:hover { background: #1E5B88; }
            QTableWidget#ComparisonTable {
                background: #FFFFFF; alternate-background-color: #F3F6F7;
                color: #263D52; border: 1px solid #D8DDE0;
                border-radius: 7px; gridline-color: #E3E7E9;
                selection-background-color: #E1EDF5; selection-color: #173B5E;
            }
            QTableWidget#ComparisonTable::item { padding: 6px 7px; }
            QHeaderView::section {
                background: #E8EDF0; color: #294B68; border: 0;
                border-right: 1px solid #D6DEE3; border-bottom: 1px solid #D6DEE3;
                padding: 8px 6px; font-weight: 700;
            }
        """)
        # Kept as a source-compatible argument for shell callers.
        self._percentage_provider = percentage_provider or (lambda _scenario: 50)
        self._store_factory = store_factory or _run_store.RunStore
        self._eligible_by_id: dict[str, Any] = {}
        self._refresh_fingerprint: tuple | None = None
        self._stopped_run_count = 0
        self._completed_run_count = 0
        self._metric_cards: dict[str, tuple[QLabel, QLabel]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 13, 20, 14)
        root.setSpacing(8)

        title = QLabel("Scenario Comparison")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        intro = QLabel("Compare completed simulation runs side by side. Saved results are read-only; no simulation is started or rerun here.")
        intro.setObjectName("PageSubtitle")
        intro.setWordWrap(True)
        root.addWidget(intro)

        selector_panel = QFrame()
        selector_panel.setObjectName("ComparisonPanel")
        selector_layout = QGridLayout(selector_panel)
        selector_layout.setContentsMargins(14, 12, 14, 12)
        selector_layout.setHorizontalSpacing(12)
        selector_layout.setVerticalSpacing(7)
        label_a = QLabel("SCENARIO A")
        label_a.setObjectName("RunAHeading")
        label_b = QLabel("SCENARIO B")
        label_b.setObjectName("RunBHeading")
        self.scenario_a_combo = QComboBox()
        self.scenario_b_combo = QComboBox()
        self.scenario_a_combo.addItem("Select a completed run…", None)
        self.scenario_b_combo.addItem("Select a completed run…", None)
        self.refresh_button = QPushButton("Compare runs")
        self.refresh_button.setObjectName("PrimaryButton")
        selector_layout.addWidget(label_a, 0, 0)
        selector_layout.addWidget(label_b, 0, 1)
        selector_layout.addWidget(self.scenario_a_combo, 1, 0)
        selector_layout.addWidget(self.scenario_b_combo, 1, 1)
        selector_layout.addWidget(self.refresh_button, 1, 2)
        selector_layout.setColumnStretch(0, 1)
        selector_layout.setColumnStretch(1, 1)
        root.addWidget(selector_panel)

        self.status_label = QLabel("Select two completed runs to compare their results.")
        self.status_label.setObjectName("SmallCaption")
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        section = QLabel("At a glance")
        section.setObjectName("SectionHeading")
        root.addWidget(section)
        cards_panel = QWidget()
        cards_grid = QGridLayout(cards_panel)
        cards_grid.setContentsMargins(0, 0, 0, 0)
        cards_grid.setSpacing(10)
        card_metrics = (
            ("car_mean_speed_mps", "AVERAGE CAR SPEED"),
            ("car_mean_wait_s", "AVERAGE CAR WAIT"),
            ("peak_waiting_queue", "PEAK PASSENGER QUEUE"),
            ("completed_total", "PASSENGERS COMPLETED"),
            ("avg_passenger_journey_s", "AVERAGE PASSENGER JOURNEY"),
            ("avg_passenger_boarding_wait_s", "AVERAGE WAIT PER BOARDING"),
        )
        for index, (key, caption) in enumerate(card_metrics):
            card = _HoverMetricCard()
            card.setMinimumHeight(116)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 13, 16, 13)
            card_layout.setSpacing(8)
            eyebrow = QLabel(caption)
            eyebrow.setObjectName("MetricEyebrow")
            value = QLabel("—")
            value.setObjectName("MetricValue")
            value.setWordWrap(False)
            delta = QLabel("Complete two runs to see the comparison")
            delta.setObjectName("MetricDelta")
            delta.setWordWrap(True)
            delta.setProperty("state", "neutral")
            card_layout.addWidget(eyebrow)
            card_layout.addWidget(value)
            card_layout.addWidget(delta)
            row, column = divmod(index, 3)
            cards_grid.addWidget(card, row, column)
            cards_grid.setColumnStretch(column, 1)
            self._metric_cards[key] = (value, delta)
        cards_grid.setVerticalSpacing(12)
        root.addWidget(cards_panel)

        # Keep the legacy table object available for callers/tests, but remove
        # the redundant visible table and bus-line disclosure from the dashboard.
        self.table = QTableWidget(0, 6, self)
        self.table.setObjectName("ComparisonTable")
        self.table.hide()
        root.addStretch(1)

        self.refresh_button.clicked.connect(self.refresh_comparison)
        self.scenario_a_combo.currentIndexChanged.connect(self._compare_selected)
        self.scenario_b_combo.currentIndexChanged.connect(self._compare_selected)
        self.refresh_comparison()

    @staticmethod
    def _display_metric(value: float | None, unit: str) -> str:
        if value is None:
            return "Unavailable"
        shown = f"{value:,.2f}" if not value.is_integer() else f"{int(value):,}"
        return f"{shown} {unit}".strip()

    def _update_metric_cards(self, metrics_a: dict[str, float | None], metrics_b: dict[str, float | None]) -> None:
        units = {
            "car_mean_speed_mps": "m/s",
            "car_mean_wait_s": "s",
            "peak_waiting_queue": "people",
            "completed_total": "people",
            "avg_passenger_journey_s": "s",
            "avg_passenger_boarding_wait_s": "s",
        }
        directions = {
            "car_mean_speed_mps": "higher",
            "car_mean_wait_s": "lower",
            "peak_waiting_queue": "lower",
            "avg_passenger_journey_s": "lower",
            "avg_passenger_boarding_wait_s": "lower",
        }
        for key, (value_label, delta_label) in self._metric_cards.items():
            a, b = metrics_a.get(key), metrics_b.get(key)
            if a is None or b is None:
                value_label.setText("Unavailable")
                delta_label.setText("A: —   |   B: —")
                state = "neutral"
            else:
                value_label.setText(
                    f"{self._display_metric(a, units[key])}  →  {self._display_metric(b, units[key])}"
                )
                if key == "completed_total":
                    delta_label.setText(f"Service volume: {b - a:+,.0f} people · not a quality score")
                    state = "neutral"
                elif a == b:
                    delta_label.setText("No change between runs")
                    state = "neutral"
                else:
                    change = abs(b - a) / abs(a) * 100.0 if a else None
                    direction = directions[key]
                    improved = b > a if direction == "higher" else b < a
                    pct = f"{change:.1f}%" if change is not None else "change from zero"
                    delta_label.setText(
                        f"{'Improved' if improved else 'Worsened'} by {pct} in B"
                    )
                    state = "good" if improved else "bad"
            delta_label.setProperty("state", state)
            delta_label.style().unpolish(delta_label)
            delta_label.style().polish(delta_label)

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
                if not _has_compatible_asset_fingerprint(config, expected_config):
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
            records = self._store_factory().list_runs(level_id="level5")
        except Exception as exc:
            self._eligible_by_id = {}
            self._refresh_fingerprint = None
            self._stopped_run_count = 0
            self._completed_run_count = 0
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
        completed_records = [
            record for record in records
            if getattr(record, "completion_status", None) == "completed"
        ]
        self._completed_run_count = len(completed_records)
        eligible = [record for record in completed_records if self._is_eligible(record)]
        self._stopped_run_count = sum(
            getattr(record, "completion_status", None) == "stopped" for record in records
        )
        # Include status transitions in the fingerprint so the empty-state
        # explanation refreshes when a run changes status.
        fingerprint = tuple(
            (str(record.run_id), str(getattr(record, "completion_status", "")))
            for record in records
        )
        if fingerprint == self._refresh_fingerprint:
            return  # nothing changed since the last rebuild; keep the table
        self._refresh_fingerprint = fingerprint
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
            if not self._eligible_by_id and self._stopped_run_count:
                self.status_label.setText(
                    f"No completed runs are available. Found {self._stopped_run_count} "
                    "manually stopped run(s); they are excluded because their results "
                    "may be partial. Let a scenario finish naturally, then refresh."
                )
            elif not self._eligible_by_id and self._completed_run_count:
                self.status_label.setText(
                    f"Found {self._completed_run_count} completed run(s), but none match "
                    "the currently accepted scenario configuration and network assets. "
                    "Refresh after checking the run's configuration compatibility."
                )
            else:
                self.status_label.setText(
                    "No eligible completed runs are selected. Complete a Normal Day, "
                    "High Passenger Demand, or High Car Demand run first. "
                    "Failed, stopped, incomplete, stale, and incompatible runs are excluded."
                )
            self.table.setRowCount(0)
            for value_label, delta_label in self._metric_cards.values():
                value_label.setText("—")
                delta_label.setText("Select two completed runs")
            return
        if record_a.run_id == record_b.run_id:
            self.status_label.setText("Choose two different completed runs to compare.")
            self.table.setRowCount(0)
            for value_label, delta_label in self._metric_cards.values():
                value_label.setText("—")
                delta_label.setText("Select two different runs")
            return
        try:
            metrics_a = _metrics_for_record(record_a)
            metrics_b = _metrics_for_record(record_b)
        except Exception as exc:
            self.status_label.setText(
                f"Could not load saved result data ({type(exc).__name__}: {exc}). "
                "Refresh the saved-run list or inspect the run record."
            )
            self.table.setRowCount(0)
            return
        config_a = dict(record_a.run_configuration or {})
        config_b = dict(record_b.run_configuration or {})
        scenario_a, scenario_b = record_a.scenario_id, record_b.scenario_id
        label_a = f"{SCENARIOS[scenario_a]['label']} (+{config_a.get('increase_percent', 0)}%)"
        label_b = f"{SCENARIOS[scenario_b]['label']} (+{config_b.get('increase_percent', 0)}%)"
        started_a = str(getattr(record_a, "started_at_utc", "") or "")[:16].replace("T", " ")
        started_b = str(getattr(record_b, "started_at_utc", "") or "")[:16].replace("T", " ")
        self.status_label.setText(
            f"A: {label_a} · {started_a} · {str(record_a.run_id)[:8]}     |     "
            f"B: {label_b} · {started_b} · {str(record_b.run_id)[:8]}"
        )
        self._update_metric_cards(metrics_a, metrics_b)
        # Retain the legacy table data model for compatibility, but it is hidden
        # from the simplified dashboard. The six cards are the primary comparison.
        detail_metrics = _COMPARABLE_METRICS
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            ["Metric", "Scenario A", "Scenario B", "Difference", "Change", "Better result"]
        )
        self.table.setRowCount(len(detail_metrics))

        for row, (key, label, unit, direction) in enumerate(detail_metrics):
            a, b = metrics_a.get(key), metrics_b.get(key)

            difference = (
                self._fmt(abs(b - a), unit)
                if a is not None and b is not None
                else "?"
            )

            if direction is None or a is None or b is None:
                change = "?"
            elif a == 0:
                change = "0.00%" if b == 0 else "?"
            else:
                change = f"{abs((b - a) / a) * 100:.2f}%"

            result = self._better(a, b, direction, label_a, label_b)
            cells = (
                label,
                self._fmt(a, unit),
                self._fmt(b, unit),
                difference,
                change,
                result,
            )

            for column, cell_text in enumerate(cells):
                self.table.setItem(row, column, QTableWidgetItem(cell_text))
