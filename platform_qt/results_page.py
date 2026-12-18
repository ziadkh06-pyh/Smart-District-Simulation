"""Run Results dashboard (PySide6 port, Phase 3).

Consumes the shared, Tk-free view-model from
``platform_shell.run_results`` (loaded through the bundle package stub so
``tkinter`` is never imported) and the persisted ``RunStore`` records.
All KPI/selectivity semantics come from the shared model verbatim:
missing values stay Unavailable, genuine zeros stay zero, L4 passenger
metrics stay Not simulated, and stopped runs stay visibly partial.
Phase 3.1/3.2: technical Traffic/Safety groups, traffic-flow line,
per-bus detail rows, Passenger Peaks, Technical Overheads, Passenger
Accounting, and the provenance block are not rendered in the visible
dashboard (their data remains in the record and exports).
Artefact-derived
charts use the run's own persisted artefacts; no finish-captured extras
exist in Qt yet (live viewer is a later phase), so no time-series is
fabricated when they are absent.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import theme
from ._bundle import load_platform_module
from .results_charts import ColumnHistogram, HBarChart, SeriesChart, StackedBarChart
from .transit_page import ROUTE_COLORS, station_display_name

_run_results = load_platform_module("run_results")
_run_store = load_platform_module("run_store")
_registry = load_platform_module("registry")

build_run_view = _run_results.build_run_view
classify_record = _run_results.classify_record
scenario_label = _run_results.scenario_label
passenger_hero_values = _run_results.passenger_hero_values
format_minutes = _run_results.format_minutes
stop_waiting_rows = _run_results.stop_waiting_rows
waiting_histogram_bins = _run_results.waiting_histogram_bins
journey_histogram_bins = _run_results.journey_histogram_bins
concise_findings = _run_results.concise_findings

BUS_LINE_COLORS = dict(ROUTE_COLORS)

_STATUS_TEXT = {
    "valid_completed": "Completed",
    "partial_stopped": "Stopped — Partial",
    "failed": "Failed",
    "running": "In Progress",
    "artifact_excluded": "Excluded Artefact",
}


def prepare_stop_rows(svc: dict | None, *, is_l5: bool) -> list[tuple[str, float, int]]:
    """(display_name, mean_min, n) rows; L5 eligibility n>=3 applied."""
    rows = [(sid, mean_min, n) for sid, mean_min, n in stop_waiting_rows(svc)]
    if is_l5:
        rows = [r for r in rows if r[2] >= 3]
    return [(station_display_name(sid), mean_min, n) for sid, mean_min, n in rows]


def journey_breakdown_segments(hero: dict[str, Any]) -> list[tuple[str, float, str, int]] | None:
    """Stacked-bar segments for the average journey, or None if incomplete."""
    wait_s, veh_s, walk_s = hero.get("avg_wait_s"), hero.get("avg_in_vehicle_s"), hero.get("avg_walking_s")
    if wait_s is None or veh_s is None or walk_s is None:
        return None
    parts = [
        ("Waiting", float(wait_s), theme.AMBER_TEXT),
        ("On the bus", float(veh_s), theme.ACCENT),
        ("Walking", float(walk_s), theme.WALK),
    ]
    total = sum(v for _l, v, _c in parts)
    journey_s = hero.get("avg_journey_s")
    if journey_s is not None and float(journey_s) - total > 5:
        parts.append(("Other", float(journey_s) - total, theme.INK_FAINT))
        total = sum(v for _l, v, _c in parts)
    if total <= 0:
        return None
    return [(label, value, color, round(100.0 * value / total)) for label, value, color in parts]


class ResultsPage(QWidget):
    """Run Results page (Qt port of AnalyticsDashboardPage)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._store_error: str | None = None
        self._records: list = []
        self._record_by_index: dict[int, Any] = {}
        self._view_cache: dict[str, Any] = {}
        self._browse_visible = False
        self._stop_chart_expanded = False
        self._current_record = None
        self._current_view: dict[str, Any] | None = None
        self._error_display_active = False  # Stage 5.3-D: preserve show_run_error state

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 10, 18, 10)
        root.setSpacing(8)

        title_row = QHBoxLayout()
        title = QLabel("Run Results")
        title.setObjectName("PageTitle")
        title_row.addWidget(title)
        subtitle = QLabel("Post-run results from persisted run records. Live values never appear here.")
        subtitle.setObjectName("CaptionText")
        title_row.addWidget(subtitle)
        title_row.addStretch(1)
        self._browse_btn = QPushButton("Browse historical runs")
        self._browse_btn.setObjectName("SecondaryButton")
        self._browse_btn.clicked.connect(self._toggle_browse)
        title_row.addWidget(self._browse_btn)
        root.addLayout(title_row)

        split = QHBoxLayout()
        # Browse surface (secondary, hidden by default — mirrors Tk)
        self._list_panel = QFrame()
        self._list_panel.setObjectName("Card")
        lp = QVBoxLayout(self._list_panel)
        lp.setContentsMargins(10, 10, 10, 10)
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Simulation:"))
        self._level_ids = [lvl.level_id for lvl in _registry.LEVELS]
        self._filter_combo = QComboBox()
        self._filter_combo.addItems(["All simulations"] + [lvl.display_name for lvl in _registry.LEVELS])
        self._filter_combo.currentIndexChanged.connect(lambda _i: self._refresh_list())
        filter_row.addWidget(self._filter_combo)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("SecondaryButton")
        refresh_btn.clicked.connect(lambda _c=False: self._refresh_list(force=True))
        filter_row.addWidget(refresh_btn)
        lp.addLayout(filter_row)
        self._run_list = QListWidget()
        self._run_list.setObjectName("RunList")
        self._run_list.currentRowChanged.connect(self._on_list_select)
        lp.addWidget(self._run_list)
        self._list_panel.setVisible(False)
        split.addWidget(self._list_panel)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._detail_body = QWidget()
        self._detail_layout = QVBoxLayout(self._detail_body)
        self._detail_layout.setContentsMargins(2, 2, 2, 2)
        self._detail_layout.setSpacing(12)
        self._scroll.setWidget(self._detail_body)
        split.addWidget(self._scroll, stretch=1)
        root.addLayout(split, stretch=1)

        self._refresh_list()

    # ── data ───────────────────────────────────────────────────────────────
    def _load_records(self) -> list:
        try:
            store = _run_store.RunStore()
            self._store_error = None
            return store.list_runs()
        except Exception as exc:  # store unavailable: honest empty state
            self._store_error = str(exc)
            return []

    def _selected_level_id(self) -> str | None:
        idx = self._filter_combo.currentIndex()
        return self._level_ids[idx - 1] if idx > 0 else None

    def refresh(self) -> None:
        self._refresh_list(force=True)

    def showEvent(self, event: Any) -> None:  # noqa: N802
        super().showEvent(event)
        self._refresh_list()

    def _refresh_list(self, force: bool = False) -> None:
        # Stage 5.3-D: an active render-error display survives the
        # automatic showEvent refresh; explicit Refresh/browse clears it.
        if self._error_display_active and not force:
            return
        self._error_display_active = False
        self._view_cache = {}
        self._records = self._load_records()
        level_id = self._selected_level_id()
        self._run_list.blockSignals(True)
        self._run_list.clear()
        self._record_by_index = {}
        idx = 0
        for record in self._records:
            if level_id is not None and record.level_id != level_id:
                continue
            info = classify_record(record)
            suffix = " · artefact" if info["classification"] == "artifact_excluded" else ""
            self._run_list.addItem(
                f"{record.level_id} · {scenario_label(record)} · {record.completion_status}{suffix}"
            )
            self._record_by_index[idx] = record
            idx += 1
        self._run_list.blockSignals(False)
        if self._record_by_index:
            self._run_list.setCurrentRow(0)
            self._show_record(self._record_by_index[0])
        else:
            self._show_empty()

    @staticmethod
    def _set_button_active(button: QPushButton, active: bool) -> None:
        """Persistent filled-accent indication for toggle buttons."""
        button.setProperty("active", "true" if active else "false")
        button.style().unpolish(button)
        button.style().polish(button)

    def _toggle_browse(self) -> None:
        self._browse_visible = not self._browse_visible
        self._list_panel.setVisible(self._browse_visible)
        self._browse_btn.setText("Hide historical runs" if self._browse_visible else "Browse historical runs")
        self._set_button_active(self._browse_btn, self._browse_visible)

    def _on_list_select(self, row: int) -> None:
        record = self._record_by_index.get(row)
        if record is not None:
            self._show_record(record)

    def show_run(self, run_id: str) -> None:
        """Open Results for one exact persisted run (mirrors Tk show_run)."""
        self._error_display_active = False
        if self._browse_visible:
            self._toggle_browse()
        try:
            record = _run_store.RunStore().get_run(run_id)
        except Exception as exc:
            self._store_error = str(exc)
            record = None
        if record is None:
            self._clear_detail()
            self._add_detail_label(
                f"Run record {run_id} could not be loaded from the run store. "
                "It may have been created in a different store location."
            )
            return
        self._show_record(record)

    def show_run_error(self, run_id: str, error_text: str) -> None:
        """Visible error state when a persisted run cannot be rendered.

        The record itself was saved successfully (Stage 5.3-D); this keeps
        it reachable via Browse historical runs and never pretends the
        run was not persisted.
        """
        if self._browse_visible:
            self._toggle_browse()
        self._error_display_active = True
        self._clear_detail()
        self._current_record = None
        self._current_view = None
        self._add_detail_label(
            f"Run {run_id} was saved successfully, but its dashboard could not be displayed.\n"
            f"Display error: {error_text}\n"
            "The persisted record is available via Browse historical runs.",
            size=13,
        )

    # ── detail helpers ─────────────────────────────────────────────────────
    def _clear_detail(self) -> None:
        def _clear_layout(layout) -> None:
            while layout.count() > 0:
                item = layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()
                child = item.layout()
                if child is not None:
                    _clear_layout(child)

        _clear_layout(self._detail_layout)

    def _add_detail_label(self, text: str, *, size: int = 13, bold: bool = False, muted: bool = False, name: str = "") -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"font-size: {size}px;" + (" font-weight: 700;" if bold else ""))
        if muted:
            lbl.setObjectName("CaptionText")
        elif name:
            lbl.setObjectName(name)
        self._detail_layout.addWidget(lbl)
        return lbl

    def _section_title(self, text: str) -> QLabel:
        return self._add_detail_label(text, size=15, bold=True)

    def _show_empty(self) -> None:
        self._clear_detail()
        self._current_record = None
        self._current_view = None
        if self._store_error:
            text = f"Run store unavailable: {self._store_error}"
        else:
            text = "No recorded runs yet. Complete a simulation, then return here to inspect its persisted results."
        self._add_detail_label(text)

    def _view_for(self, record) -> dict[str, Any]:
        cached = self._view_cache.get(record.run_id)
        if cached is None:
            cached = build_run_view(record)
            self._view_cache[record.run_id] = cached
        return cached

    # ── main render ────────────────────────────────────────────────────────
    def _show_record(self, record, *, _keep_stop_expanded: bool = False) -> None:
        self._error_display_active = False
        view = self._view_for(record)
        self._current_record = record
        self._current_view = view
        if not _keep_stop_expanded:
            self._stop_chart_expanded = False
        self._clear_detail()

        # Header
        header = QFrame()
        self._polish_card(header, bg=theme.SURFACE)
        hl = QVBoxLayout(header)
        hl.setContentsMargins(18, 8, 18, 8)
        top_row = QHBoxLayout()
        title = QLabel("Simulation Results")
        title.setObjectName("PageTitle")
        top_row.addWidget(title)
        top_row.addStretch(1)
        pill = QLabel(_STATUS_TEXT.get(view["classification"], view["status"]))
        pill.setObjectName("Pill")
        top_row.addWidget(pill)
        hl.addLayout(top_row)
        hl.addWidget(QLabel(self._header_line(record, view)))
        self._detail_layout.addWidget(header)

        if view["classification"] == "artifact_excluded":
            self._add_notice(
                "This record is excluded from analytics: it is a Level 4 mount artefact "
                "(SimPy engine run stored under the Level 4 level), not a deterministic "
                "timetable result. The record itself is preserved unchanged in the store."
            )
            self._detail_layout.addStretch(1)
            return

        is_l4 = view["level_id"] == "x_junction"
        svc = view.get("passenger_service")
        chart_shown = False
        hero: dict[str, Any] | None = None
        if is_l4:
            self._show_l4_hero(view)
            self._add_notice(
                "Passenger demand and passenger-service metrics: Not simulated. "
                "Level 4 is a deterministic timetable/junction model; the metrics "
                "above are genuine timetable results for this record."
            )
            self._add_detail_label(
                "No per-trip chart available for this record: signal-waiting-per-trip "
                "detail is captured only during the just-finished run; timetable "
                "aggregates are listed below.",
                size=11, muted=True,
            )
        else:
            hero = passenger_hero_values(view, svc)
            self._show_passenger_hero(view, hero)
            if view["level_id"] == "level5":
                chart_shown = self._show_journey_breakdown(view, hero) or chart_shown
                chart_shown = self._show_bus_charts(view) or chart_shown
                chart_shown = self._show_stop_waiting_chart(view, svc) or chart_shown
                chart_shown = self._show_artifact_series(record, include_passenger=True, include_vehicles=False) or chart_shown
            else:
                chart_shown = self._show_stop_waiting_chart(view, svc) or chart_shown
                chart_shown = self._show_waiting_distribution(svc) or chart_shown
                chart_shown = self._show_bus_charts(view) or chart_shown
                chart_shown = self._show_journey_histogram(svc, hero) or chart_shown
            if not chart_shown:
                self._add_detail_label(
                    "No analytical chart available for this record: individual passenger "
                    "observations/series were neither captured for this run nor stored "
                    "as run artefacts. Aggregate values are under Technical Details below.",
                    size=11, muted=True,
                )

        if view["level_id"] != "level5":
            self._show_findings(view, svc if not is_l4 else None)

        self._show_technical_details(record, view, is_l4, svc=svc, hero=hero)

        actions = QHBoxLayout()
        json_btn = QPushButton("Export record (JSON)")
        json_btn.setObjectName("SecondaryButton")
        json_btn.clicked.connect(lambda: self._export(record, view, kind="json"))
        actions.addWidget(json_btn)
        csv_btn = QPushButton("Export metrics (CSV)")
        csv_btn.setObjectName("SecondaryButton")
        csv_btn.clicked.connect(lambda: self._export(record, view, kind="csv"))
        actions.addWidget(csv_btn)
        actions.addStretch(1)
        self._detail_layout.addLayout(actions)
        self._detail_layout.addStretch(1)

    def _header_line(self, record, view: dict) -> str:
        metrics_all = record.available_metrics or {}
        cfg_all = record.run_configuration or {}
        if view["level_id"] == "level5" and view["classification"] in ("partial_stopped", "valid_completed"):
            reached = metrics_all.get("sim_time_s")
            configured = cfg_all.get("simulation_duration_s")
            if isinstance(reached, (int, float)) and isinstance(configured, (int, float)) and float(configured) > 0:
                val = float(configured) / 60.0
                cfg_min = f"{val:.0f}" if val.is_integer() else f"{val:.1f}"
                if view["classification"] == "partial_stopped":
                    return f"{view['scenario_label']} · Stopped at {float(reached) / 60.0:.1f} of {cfg_min} min"
                return f"{view['scenario_label']} · Completed ({cfg_min} min)"
        seed_text = "—" if view["seed"] is None else str(view["seed"])
        if view["level_id"] == "level5":
            reached = metrics_all.get("sim_time_s")
            configured = cfg_all.get("simulation_duration_s")
            if isinstance(reached, (int, float)) and isinstance(configured, (int, float)) and float(configured) > 0:
                duration_text = (
                    f"Simulation time {reached:,.0f} s of {configured:,} s configured "
                    f"({100.0 * float(reached) / float(configured):.1f}% coverage)"
                )
            else:
                duration_text = f"Simulation duration {configured if configured is not None else '—'} s configured"
        elif view["level_id"] == "x_junction":
            duration_text = f"Horizon {(cfg_all.get('horizon_min') or '—')} min"
        else:
            duration_text = f"Duration {(cfg_all.get('simulation') or {}).get('duration_min', '—')} min"
        return (
            f"{view['level_name']} · {view['scenario_label']} · Seed {seed_text} · "
            f"{duration_text} · Started {(view['started_at_utc'] or '—')[:19]}"
        )

    # ── Phase 3.1 visual polish ────────────────────────────────────────────
    @staticmethod
    def _card_style(bg: str) -> str:
        return (
            f"QFrame#HeroCard {{ background: {bg}; "
            f"border: 1px solid {theme.BORDER}; border-radius: 10px; }}"
        )

    def _polish_card(self, frame: QFrame, *, bg: str = theme.SURFACE_ELEVATED) -> QFrame:
        """Subtle shadow + tonal background + restrained hover feedback."""
        frame.setObjectName("HeroCard")
        frame.setProperty("baseBg", bg)
        frame.setStyleSheet(self._card_style(bg))
        frame.setMouseTracking(True)
        frame.installEventFilter(self)
        shadow = QGraphicsDropShadowEffect(frame)
        shadow.setBlurRadius(12)
        shadow.setOffset(0, 2)
        shadow.setColor(QColor(0, 0, 0, 90))
        frame.setGraphicsEffect(shadow)
        return frame

    def eventFilter(self, obj: Any, event: Any) -> bool:  # noqa: N802
        target = obj if hasattr(obj, "objectName") else None
        if target is not None and target.objectName() == "HeroCard":
            base = str(target.property("baseBg") or theme.SURFACE_ELEVATED)
            if event.type() == QEvent.Type.Enter:
                target.setStyleSheet(self._card_style(theme.SURFACE_HOVER))
            elif event.type() == QEvent.Type.Leave:
                target.setStyleSheet(self._card_style(base))
            elif event.type() == QEvent.Type.MouseButtonPress:
                # subtle pressed tonal response (cards remain non-actions)
                target.setStyleSheet(self._card_style(theme.SURFACE_RECESSED))
            elif event.type() == QEvent.Type.MouseButtonRelease:
                target.setStyleSheet(self._card_style(theme.SURFACE_HOVER))
        return super().eventFilter(obj, event)

    def _add_notice(self, text: str) -> None:
        lbl = QLabel(text)
        lbl.setObjectName("Notice")
        lbl.setWordWrap(True)
        self._detail_layout.addWidget(lbl)

    # ── hero ───────────────────────────────────────────────────────────────
    def _hero_cards_widget(self, cells: list[tuple[str, str, str, str]], *, prominent_first: bool, l5: bool) -> None:
        row = QHBoxLayout()
        for i, (label, value, sub, color) in enumerate(cells):
            cell = QFrame()
            self._polish_card(cell)
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(16, 12, 16, 12)
            if l5:
                strip = QFrame()
                strip.setFixedHeight(4)
                strip.setStyleSheet(f"background: {color};")
                cl.addWidget(strip)
            lab = QLabel(label)
            lab.setStyleSheet(f"font-size: 9px; font-weight: 700; color: {color if (prominent_first and i == 0) else theme.INK_MUTED};")
            cl.addWidget(lab)
            size = (38 if i == 0 else 30) if l5 else (34 if i == 0 else 26)
            val = QLabel(value)
            val.setStyleSheet(
                f"font-size: {size}px; font-weight: 700; color: {theme.INK_FAINT if value == 'Unavailable' else color};"
            )
            cl.addWidget(val)
            sub_lbl = QLabel(sub)
            sub_lbl.setWordWrap(True)
            sub_lbl.setObjectName("CaptionText")
            cl.addWidget(sub_lbl)
            row.addWidget(cell, stretch=1)
        self._detail_layout.addLayout(row)
        if not l5:
            pass

    def _show_passenger_hero(self, view: dict, hero: dict[str, Any]) -> None:
        is_l5 = view["level_id"] == "level5"
        eligible = hero["eligible"]
        n_text = f"n={eligible} completed journeys" if eligible is not None else "completed journeys"
        source_tag = {
            "passenger_service": "individual passenger records",
            "persisted record average": "persisted record average",
            "tracker completed average": "tracker completed-passenger average",
        }.get(str(hero["avg_wait_source"]), "")
        comp, dep = hero["completed"], hero["departed"]
        comp_value = f"{comp} / {dep}" if (comp is not None and dep is not None) else "Unavailable"
        if is_l5:
            over = f"over {eligible} passengers" if eligible is not None else "over completed passengers"
            rate = hero["completion_rate_pct"]
            comp_sub = f"{rate:g}% of departed passengers" if rate is not None else "passengers who departed"
            cells = [
                ("AVG WAITING TIME", format_minutes(hero["avg_wait_s"]), f"Average {over}", theme.AMBER_TEXT),
                ("AVG JOURNEY DURATION", format_minutes(hero["avg_journey_s"]), f"Door to door, average {over}", "#60A5FA"),
                ("95% WAIT UNDER", format_minutes(hero["p95_wait_s"]), "95% of passengers waited less than this", theme.AMBER_TEXT),
                ("COMPLETED JOURNEYS", comp_value, comp_sub, "#60A5FA"),
            ]
            self._hero_cards_widget(cells, prominent_first=True, l5=True)
        else:
            comp_sub = "passenger cohort (≠ duration coverage)"
            if hero["completion_rate_pct"] is not None:
                comp_sub = f"derived cohort rate {hero['completion_rate_pct']:.1f}%"
            cells = [
                ("AVERAGE PASSENGER WAITING TIME", format_minutes(hero["avg_wait_s"]),
                 f"Mean total waiting before boarding · {n_text}" + (f" · {source_tag}" if source_tag else ""), theme.AMBER),
                ("COMPLETED PASSENGER JOURNEYS", comp_value, comp_sub, theme.ACCENT),
                ("AVERAGE PASSENGER JOURNEY DURATION", format_minutes(hero["avg_journey_s"]),
                 f"Mean door-to-door · {n_text}", "#60A5FA"),
                ("95TH-PERCENTILE WAITING TIME", format_minutes(hero["p95_wait_s"]),
                 f"95th percentile total waiting · {n_text}", theme.AMBER),
            ]
            self._hero_cards_widget(cells, prominent_first=True, l5=False)
            parts: list[str] = []
            if hero["median_wait_s"] is not None:
                parts.append(f"Median waiting {format_minutes(hero['median_wait_s'])}")
            if hero["max_wait_s"] is not None:
                parts.append(f"Longest waiting {format_minutes(hero['max_wait_s'])}")
            if hero["journey_p95_s"] is not None:
                parts.append(f"Journey p95 {format_minutes(hero['journey_p95_s'])}")
            if hero["avg_in_vehicle_s"] is not None:
                parts.append(f"Avg in-vehicle {format_minutes(hero['avg_in_vehicle_s'])}")
            if hero["avg_walking_s"] is not None:
                parts.append(f"Avg walking {format_minutes(hero['avg_walking_s'])} (L5 artefacts)")
            if hero["peak_queue"] is not None:
                parts.append(f"Peak waiting queue {hero['peak_queue']:,.0f} passengers (supporting)")
            if parts:
                self._add_detail_label("  ·  ".join(parts), size=11, muted=True)

    def _show_l4_hero(self, view: dict) -> None:
        cards = {c["key"]: c for g in view["groups"] for c in g["cards"]}

        def disp(key: str) -> str:
            c = cards.get(key)
            return c["display"] if c and c.get("raw") is not None else "Unavailable"

        done, total = disp("completed_trips"), disp("departed_trips_by_time")
        cells = [
            ("COMPLETED BUS TRIPS", f"{done} / {total}" if total != "Unavailable" else done, "trips completed of departed by horizon", theme.ACCENT),
            ("AVERAGE SIGNAL WAITING TIME", disp("avg_signal_wait_s"), "per eligible junction entry", theme.ACCENT),
            ("MINIMUM COMPLETED LAYOVER", disp("min_layover_min"), "completed layovers", theme.ACCENT),
            ("COMPLETED LAYOVERS", disp("completed_layover_count"), "layovers completed in horizon", theme.ACCENT),
        ]
        self._hero_cards_widget(cells, prominent_first=False, l5=False)

    # ── charts ─────────────────────────────────────────────────────────────
    def _show_journey_breakdown(self, view: dict, hero: dict[str, Any]) -> bool:
        if view["level_id"] != "level5":
            return False
        segments = journey_breakdown_segments(hero)
        if not segments:
            return False
        self._section_title("Journey Breakdown")
        chart = StackedBarChart()
        chart.set_data(segments)
        self._detail_layout.addWidget(chart)
        return True

    def _show_stop_waiting_chart(self, view: dict, svc: dict | None) -> bool:
        is_l5 = view["level_id"] == "level5"
        rows_all = prepare_stop_rows(svc, is_l5=is_l5)
        if is_l5 and not rows_all:
            return False
        if not rows_all:
            self._section_title("Average Waiting Time by Bus Stop")
            self._add_detail_label(
                "Unavailable for this record: per-stop waiting observations were not "
                "captured or stored for this run (hero averages above use whatever "
                "verified source exists). No stop chart is fabricated from queue sizes.",
                size=11, muted=True,
            )
            return False
        title_text = ("Waiting Time by Stop" if self._stop_chart_expanded else "Longest Waiting Stops") if is_l5 else (
            "Average Waiting Time by Bus Stop" if self._stop_chart_expanded else "Top 5 Longest Passenger Waiting Stops"
        )
        title_row = QHBoxLayout()
        title_row.addWidget(QLabel(f"<b>{title_text}</b>"))
        title_row.addStretch(1)
        toggle = QPushButton("Show Top 5 Only" if self._stop_chart_expanded else "View All Stops")
        toggle.setObjectName("SecondaryButton")
        self._set_button_active(toggle, self._stop_chart_expanded)
        toggle.clicked.connect(self._toggle_stop_chart)
        title_row.addWidget(toggle)
        self._detail_layout.addLayout(title_row)
        self._stop_toggle_btn = toggle
        self._stop_title_label = title_row.itemAt(0).widget()

        if is_l5:
            subtitle = "Average wait before boarding · stops with 3+ passengers"
        else:
            note = (
                f"All {len(rows_all)} stops with valid observations, worst first. "
                if self._stop_chart_expanded
                else f"Showing the 5 highest of {len(rows_all)} stops with valid observations. "
            )
            if len(rows_all) < 5:
                note = f"Only {len(rows_all)} stop(s) have valid observations for this run, so fewer than five rows are shown. "
            src = "engine passenger records captured at run completion"
            subtitle = (
                f"{note}Average waiting time before boarding (minutes) · completed journeys · "
                f"Source: {src}. Stops with n ≤ 2 are low-sample."
            )
        self._add_detail_label(subtitle, size=11, muted=True)
        rows = rows_all if self._stop_chart_expanded else rows_all[:5]
        chart_rows = []
        for name, mean_min, n in rows:
            display = f"{mean_min:.1f} min · {n} passengers" if is_l5 else f"{mean_min:.1f} min · n={n}" + (" · low sample" if n <= 2 else "")
            chart_rows.append((name, mean_min, display, theme.AMBER_TEXT if is_l5 else theme.AMBER))
        chart = HBarChart()
        chart.set_data(
            chart_rows,
            x_title="" if is_l5 else "Average waiting time (minutes)",
            hide_axis=is_l5,
            default_color=theme.AMBER_TEXT if is_l5 else theme.AMBER,
        )
        # Keep value scale in minutes (rows already minutes); hide_axis for L5
        self._detail_layout.addWidget(chart)
        return True

    def _toggle_stop_chart(self) -> None:
        self._stop_chart_expanded = not self._stop_chart_expanded
        record, view = self._current_record, self._current_view
        if record is not None and view is not None:
            self._show_record(record, _keep_stop_expanded=True)

    def _show_waiting_distribution(self, svc: dict | None) -> bool:
        obs = (svc or {}).get("waiting_observations_s") or []
        if not obs:
            return False
        bins = waiting_histogram_bins([float(v) for v in obs])
        total = sum(c for _l, c, _p in bins)
        self._section_title("Passenger Waiting-Time Distribution")
        self._add_detail_label(
            f"Total passenger waiting time per completed journey (individual observations, n={total}). "
            "Bins sum to the eligible completed population.",
            size=11, muted=True,
        )
        chart = ColumnHistogram()
        chart.set_data(
            [(label, count, f"{count} · {pct:.1f}%") for label, count, pct in bins],
            x_title="Total passenger waiting time (minutes)",
            y_title="Completed passengers (count)",
            color=theme.AMBER,
        )
        self._detail_layout.addWidget(chart)
        return True

    def _show_journey_histogram(self, svc: dict | None, hero: dict[str, Any]) -> bool:
        obs = (svc or {}).get("journey_observations_s") or []
        if not obs:
            return False
        bins = journey_histogram_bins([float(v) for v in obs])
        self._section_title("Passenger Journey Duration")
        comp_parts = []
        if hero["avg_wait_s"] is not None:
            comp_parts.append(f"waiting {format_minutes(hero['avg_wait_s'])}")
        if hero["avg_in_vehicle_s"] is not None:
            comp_parts.append(f"in-vehicle {format_minutes(hero['avg_in_vehicle_s'])}")
        if hero["avg_walking_s"] is not None:
            comp_parts.append(f"walking {format_minutes(hero['avg_walking_s'])}")
        comp_text = (" Mean components (completed journeys): " + " · ".join(comp_parts) + "." if comp_parts else "")
        self._add_detail_label(
            f"Door-to-door journey duration for completed journeys (n={len(obs)}). "
            f"Journey duration includes waiting and in-vehicle time.{comp_text}",
            size=11, muted=True,
        )
        chart = ColumnHistogram()
        chart.set_data(
            [(label, count, str(count)) for label, count in bins],
            x_title="Journey duration (minutes)",
            y_title="Completed journeys (count)",
            color="#60A5FA",
        )
        self._detail_layout.addWidget(chart)
        return True

    def _bus_detail_rows(self, parent_layout: QVBoxLayout, perf: dict) -> None:
        bus_rows = sorted(perf["buses"], key=lambda b: (-int(b["boardings"]), b["bus_id"]))
        for entry in bus_rows:
            speed, ride, psec, trip = entry.get("avg_speed_kmh"), entry.get("avg_ride_duration_s"), entry.get("passenger_seconds"), entry.get("trip_duration_s")
            text = (
                f"{entry['bus_id']}  ·  Boardings {entry['boardings']}"
                + (f"  ·  Passenger-seconds {psec:,.0f} s" if isinstance(psec, (int, float)) else "")
                + (f"  ·  Avg ride {ride:.0f} s" if isinstance(ride, (int, float)) else "")
                + (f"  ·  Trip {trip:.0f} s" if isinstance(trip, (int, float)) else "")
                + (f"  ·  Avg trip speed {speed:.1f} km/h" if isinstance(speed, (int, float)) else "")
            )
            lbl = QLabel(text)
            lbl.setWordWrap(True)
            lbl.setObjectName("CaptionText")
            parent_layout.addWidget(lbl)

    def _show_bus_charts(self, view: dict) -> bool:
        perf = view.get("bus_performance")
        if not perf:
            return False
        if view["level_id"] == "level5":
            self._section_title("Passengers per Bus Line")
            chart = HBarChart()
            chart.set_data(
                [(str(e["line"]), int(e["boardings"]), f"{int(e['boardings'])}", BUS_LINE_COLORS.get(str(e["line"]), theme.ACCENT)) for e in perf["lines"]],
                x_title=" ", hide_axis=True,
            )
            self._detail_layout.addWidget(chart)
            return True
        self._section_title("Bus and Bus-Line Performance")
        self._add_detail_label(
            "Cumulative passenger boardings from SUMO ride stages (run artefacts). "
            "Shares are of total recorded boarding events (not passenger completion). "
            "Passenger-seconds = Σ ride durations per bus (seconds), secondary; "
            "no utilization percentage is shown.",
            size=11, muted=True,
        )
        line_bars = [(f"Line {e['line']}", int(e["boardings"])) for e in perf["lines"]]
        total_b = sum(v for _l, v in line_bars)
        colors = [theme.ACCENT, "#2E8C7A", "#63CDB4"]
        chart = HBarChart()
        chart.set_data(
            [
                (label, value, f"{value} · {100.0 * value / total_b:.0f}%" if total_b > 0 else f"{value}", colors[i] if i < len(colors) else theme.ACCENT)
                for i, (label, value) in enumerate(line_bars)
            ],
            x_title="Boardings (passengers) · share of total boardings",
        )
        self._detail_layout.addWidget(chart)
        bus_rows_sorted = sorted(perf["buses"], key=lambda b: (-int(b["boardings"]), b["bus_id"]))
        chart2 = HBarChart()
        chart2.set_data(
            [(str(b["bus_id"]), int(b["boardings"]), f"{int(b['boardings'])}", None) for b in bus_rows_sorted],
            x_title="Boardings (passengers)",
        )
        self._detail_layout.addWidget(chart2)
        zeros = [str(b["bus_id"]) for b in bus_rows_sorted if int(b["boardings"]) == 0]
        if zeros:
            self._add_detail_label(
                f"Zero boardings in evidence: {', '.join(zeros)} stopped in service but boarded "
                "no passenger in this run. Zero boardings alone is not classified as a defect.",
                size=11,
            )
        # Phase 3.1: per-bus detail rows are not shown in the visible
        # dashboard (data retained in record/exports; see _bus_detail_rows).
        return True

    def _show_artifact_series(self, record, *, include_passenger: bool, include_vehicles: bool) -> bool:
        """Historical artefact charts (personinfo intervals / summary.xml)."""
        run_dir_raw = (record.metadata or {}).get("run_directory")
        if not run_dir_raw:
            return False
        run_dir = Path(str(run_dir_raw))
        shown = False
        if include_passenger and (run_dir / "personinfo.xml").is_file():
            try:
                waiting, onboard = _run_results.passenger_series_from_personinfo(run_dir / "personinfo.xml")
                if len(waiting) >= 2:
                    self._section_title("Passengers Waiting and On Board")
                    chart = SeriesChart()
                    chart.set_data([(waiting, theme.AMBER_TEXT, "Waiting"), (onboard, theme.ACCENT, "Onboard")], y_title="Passengers", line_width=3)
                    self._detail_layout.addWidget(chart)
                    shown = True
            except Exception:
                pass
        if include_vehicles and (run_dir / "summary.xml").is_file():
            try:
                import xml.etree.ElementTree as ET

                steps = []
                for step in ET.parse(run_dir / "summary.xml").getroot().findall("step"):
                    loaded = float(step.attrib.get("loaded", 0) or 0)
                    arrived = float(step.attrib.get("arrived", 0) or 0)
                    steps.append((float(step.attrib.get("time", 0) or 0), loaded - arrived))
                if len(steps) > 600:
                    stride = (len(steps) + 599) // 600
                    steps = steps[::stride]
                if len(steps) >= 2:
                    self._section_title("Vehicles in Network Over Time")
                    chart = SeriesChart()
                    chart.set_data([(steps, "#60A5FA", "Vehicles")], y_title="Vehicles")
                    self._detail_layout.addWidget(chart)
                    shown = True
            except Exception:
                pass
        return shown

    # ── findings / technical details ───────────────────────────────────────
    def _show_findings(self, view: dict, svc: dict | None) -> None:
        findings = concise_findings(view, svc)
        if not findings:
            return
        self._section_title("Key Findings")
        colors = {"teal": theme.ACCENT, "amber": theme.AMBER, "muted": theme.INK_MUTED}
        for key, text in findings:
            row = QHBoxLayout()
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {colors.get(key, theme.INK_MUTED)};")
            row.addWidget(dot)
            lbl = QLabel(text)
            lbl.setWordWrap(True)
            row.addWidget(lbl, stretch=1)
            self._detail_layout.addLayout(row)

    def _traffic_flow_line(self, view: dict) -> str | None:
        m = {c["key"]: c.get("raw") for g in view["groups"] for c in g["cards"]}
        ins, arr, cars, buses_v = m.get("inserted_total"), m.get("arrived_total"), m.get("active_cars"), m.get("active_buses")
        if not all(isinstance(v, (int, float)) for v in (ins, arr, cars, buses_v)):
            return None
        if float(ins) != float(arr) + float(cars) + float(buses_v):
            return None
        return (
            f"{ins:,.0f} vehicles inserted  →  {arr:,.0f} arrived  +  "
            f"{cars:,.0f} cars remaining  +  {buses_v:,.0f} buses remaining"
            "   ·   conservation verified for this record (inserted = arrived + in network at stop)"
        )

    def _show_technical_details(self, record, view: dict, is_l4: bool, *, svc: dict | None, hero: dict | None) -> None:
        toggle = QPushButton("Technical Details ▸")
        toggle.setObjectName("SecondaryButton")
        panel = QFrame()
        panel.setObjectName("Card")
        inner = QVBoxLayout(panel)
        inner.setContentsMargins(16, 10, 16, 10)
        panel.setVisible(False)

        def _toggle() -> None:
            visible = toggle.property("active") != "true"
            panel.setVisible(visible)
            toggle.setText("Technical Details ▾" if visible else "Technical Details ▸")
            self._set_button_active(toggle, visible)

        toggle.clicked.connect(_toggle)
        self._detail_layout.addWidget(toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        self._detail_layout.addWidget(panel)

        if view["level_id"] == "level5":
            run_dir_raw = (record.metadata or {}).get("run_directory")
            if run_dir_raw:
                # Artifact sub-charts inside Technical Details (like Tk)
                saved_layout = self._detail_layout
                # temporarily redirect chart appends into inner panel
                try:
                    self._detail_layout = inner  # type: ignore[assignment]
                    self._show_artifact_series(record, include_passenger=False, include_vehicles=True)
                    if svc is not None:
                        self._show_waiting_distribution(svc)
                    if svc is not None and hero is not None:
                        self._show_journey_histogram(svc, hero)
                finally:
                    self._detail_layout = saved_layout
            # Phase 3.1: per-bus detail rows and the traffic-flow
            # conservation line are hidden from the visible dashboard;
            # their source data remains in the record and in exports.

        # Phase 3.1/3.2: Traffic, Safety, Passenger Peaks, Technical
        # Overheads, and Passenger Accounting groups are not rendered in
        # the visible dashboard. Their cards remain in the view-model,
        # the persisted record, and JSON/CSV exports unchanged.
        _HIDDEN_GROUPS = (
            "Traffic",
            "Safety",
            "Passenger Peaks",
            "Technical Overheads",
            "Passenger Accounting",
        )
        for group in view["groups"]:
            if group["title"] in _HIDDEN_GROUPS:
                continue
            title = group["title"]
            head = QLabel(title.upper())
            head.setObjectName("CaptionText")
            inner.addWidget(head)
            for card in group["cards"]:
                row = QHBoxLayout()
                lab = QLabel(card["label"])
                lab.setWordWrap(True)
                row.addWidget(lab, stretch=1)
                val = QLabel(card["display"])
                val.setStyleSheet(f"font-weight: 700; color: {theme.INK_FAINT if card['state'] == 'unavailable' else theme.INK};")
                row.addWidget(val)
                if card.get("note") and card["state"] != "invalid_incomplete":
                    note = QLabel(f"· {card['note']}")
                    note.setWordWrap(True)
                    note.setObjectName("CaptionText")
                    row.addWidget(note)
                inner.addLayout(row)

        # Phase 3.2: provenance/run-ID/wall-duration/config block is not
        # rendered in the visible dashboard (data retained in record).

    # ── export ─────────────────────────────────────────────────────────────
    def _export(self, record, view: dict, *, kind: str) -> None:
        if kind == "json":
            target, _ = QFileDialog.getSaveFileName(
                self, "Export record (JSON)", f"run_{record.run_id[:8]}.json", "JSON (*.json)"
            )
            if target:
                _run_results.export_record_json(record, Path(target))
        else:
            target, _ = QFileDialog.getSaveFileName(
                self, "Export metrics (CSV)", f"run_{record.run_id[:8]}_metrics.csv", "CSV (*.csv)"
            )
            if target:
                _run_results.export_metrics_csv(record, view, Path(target))
