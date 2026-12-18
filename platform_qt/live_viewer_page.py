"""Qt live-viewer page (Phase 4, Stage 4) — standalone, not shell-integrated.

Wraps the accepted ``LiveMapWidget`` renderer and ``LiveControllerBridge``
with Start/Pause/Resume/Stop, playback-speed selection, the virtual
clock/environment display (Stage-1 helpers, driven by the same snapshot
time as the map palette), a compact statistics panel (snapshot fields
only), layer toggles for layers the renderer actually supports, and
camera Fit/Zoom buttons. Stage 4 runs exclusively on injected fake
controllers; the page visibly labels fake mode. No SUMO/TraCI import,
no RunStore, no shell wiring (Stage 5).
"""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ._bundle import load_viewer_module
from ._bundle import load_platform_module
from . import theme
from .live_bridge import BridgeState, LiveControllerBridge
from .live_renderer import LiveMapWidget

_clock = load_viewer_module("sumo_viewer_clock")
_ROUTE_COLORS = load_platform_module("transit_data").ROUTE_COLORS
# Shared formatter (single source in run_results; never duplicate it).
format_minutes = load_platform_module("run_results").format_minutes

SPEED_LABELS = ("1x", "2x", "5x", "10x")

# Stage 4.1 Blue & Ivory chrome palette (viewer-local only; the global
# Phase 1-3 theme and all map/environment palettes are untouched).
DEEP_BLUE = "#173B63"
PRIMARY_BLUE = "#3478B8"
PRIMARY_BLUE_HOVER = "#4A8CC9"
LIGHT_BLUE = "#DCE8F2"
IVORY = "#F4F0E6"
GRAPHITE = "#252D38"
GRAPHITE_HOVER = "#2E3B4D"
GRAPHITE_BORDER = "#465666"
TEXT_MUTED_ON_DARK = "#9FB3C8"

_VIEWER_STYLE = f"""
QFrame#Card {{
    background: {GRAPHITE}; border: 1px solid {GRAPHITE_BORDER}; border-radius: 8px;
}}
QPushButton#PrimaryButton {{
    background: {PRIMARY_BLUE}; color: {IVORY};
    border: 1px solid {DEEP_BLUE}; border-radius: 6px;
    padding: 8px 18px; font-size: 13px; font-weight: 700;
}}
QPushButton#PrimaryButton:hover {{ background: {PRIMARY_BLUE_HOVER}; }}
QPushButton#PrimaryButton:pressed {{ background: {DEEP_BLUE}; color: {IVORY}; }}
QPushButton#PrimaryButton:focus {{ border: 2px solid {LIGHT_BLUE}; outline: none; }}
QPushButton#PrimaryButton:disabled {{
    background: {GRAPHITE}; color: {TEXT_MUTED_ON_DARK}; border: 1px solid {GRAPHITE_BORDER};
}}
QPushButton#SecondaryButton {{
    background: {GRAPHITE}; color: {IVORY};
    border: 1px solid {GRAPHITE_BORDER}; border-radius: 6px;
    padding: 8px 16px; font-size: 13px; font-weight: 700;
}}
QPushButton#SecondaryButton:hover {{
    background: {GRAPHITE_HOVER}; border: 1px solid {PRIMARY_BLUE};
}}
QPushButton#SecondaryButton:pressed {{
    background: {PRIMARY_BLUE}; color: {IVORY}; border: 1px solid {DEEP_BLUE};
}}
QPushButton#SecondaryButton:focus {{ border: 2px solid {LIGHT_BLUE}; outline: none; }}
QPushButton#SecondaryButton[active="true"] {{
    background: {PRIMARY_BLUE}; color: {IVORY}; border: 1px solid {DEEP_BLUE};
}}
QPushButton#SecondaryButton[active="true"]:hover {{ background: {PRIMARY_BLUE_HOVER}; }}
QPushButton#SecondaryButton:disabled {{
    background: transparent; color: {TEXT_MUTED_ON_DARK}; border: 1px solid {GRAPHITE_BORDER};
}}
QComboBox {{
    background: {GRAPHITE}; color: {IVORY};
    border: 1px solid {GRAPHITE_BORDER}; border-radius: 6px; padding: 6px 10px;
}}
QComboBox:hover {{ background: {GRAPHITE_HOVER}; border: 1px solid {PRIMARY_BLUE}; }}
QComboBox:focus {{ border: 2px solid {LIGHT_BLUE}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {GRAPHITE}; color: {IVORY};
    selection-background-color: {PRIMARY_BLUE}; selection-color: {IVORY};
    border: 1px solid {GRAPHITE_BORDER};
}}
QCheckBox {{ color: {IVORY}; spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid {PRIMARY_BLUE}; background: {GRAPHITE};
}}
QCheckBox::indicator:hover {{ background: {GRAPHITE_HOVER}; }}
QCheckBox::indicator:checked {{
    background: {PRIMARY_BLUE}; border: 1px solid {LIGHT_BLUE};
}}
QCheckBox::indicator:focus {{ border: 2px solid {LIGHT_BLUE}; }}
QLabel#Pill {{
    background: {DEEP_BLUE}; color: {IVORY};
    border: 1px solid {PRIMARY_BLUE}; border-radius: 8px; padding: 2px 10px;
    font-size: 11px; font-weight: 700;
}}
"""


class LiveViewerPage(QWidget):
    """Standalone live-viewer page driven by an injected controller factory."""

    run_finalized = Signal(str)  # run_id, after successful persistence (completed/stopped)
    go_to_dashboard = Signal()  # pause same session + navigate (shell-owned)

    def __init__(
        self,
        network: Any,
        controller_factory: Callable[[], Any] | None = None,
        *,
        parent: QWidget | None = None,
        fake_mode: bool = True,
        end_s: float = 7200.0,
        recorder: Any | None = None,
        factory_builder: Callable[[str, Callable[[], str], dict[str, Any]], Callable[[], Any]] | None = None,
        scenario: str = "F3",
    ) -> None:
        super().__init__(parent)
        self.setStyleSheet(_VIEWER_STYLE)
        self._factory = controller_factory
        self._factory_builder = factory_builder
        self._recorder = recorder
        self._scenario = str(scenario)
        self._scenario_config: dict[str, Any] = {"scenario_id": self._scenario, "increase_percent": 0}
        self._fake_mode = bool(fake_mode)
        self._end_s = float(end_s)
        self._last_terminal_detail = ""
        self._paused_for_dashboard = False

        self.bridge = LiveControllerBridge(self, on_terminal=self._handle_terminal_persistence)
        self.bridge.snapshot_ready.connect(self._on_snapshot)
        self.bridge.state_changed.connect(lambda _s: self._refresh_controls())
        self.bridge.terminal.connect(self._on_terminal)
        self.bridge.shutdown_pending.connect(lambda _d: self.show_shutdown_pending())

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        # ── toolbar ────────────────────────────────────────────────────────
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        if self._fake_mode:
            badge = QLabel("Preview Mode — No Simulation Running")
            badge.setObjectName("Pill")  # styled by _VIEWER_STYLE (Blue & Ivory)
            toolbar.addWidget(badge)
        self.scenario_label = QLabel(self._scenario_label_text())
        self.scenario_label.setObjectName("CaptionText")
        toolbar.addWidget(self.scenario_label)
        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("PrimaryButton")
        self.start_btn.clicked.connect(self._on_start)
        toolbar.addWidget(self.start_btn)
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setObjectName("SecondaryButton")
        self.pause_btn.clicked.connect(self._on_pause_resume)
        toolbar.addWidget(self.pause_btn)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("SecondaryButton")
        self.stop_btn.clicked.connect(self.bridge.request_stop)
        toolbar.addWidget(self.stop_btn)
        self.go_dashboard_btn = QPushButton("View Run Results")
        self.go_dashboard_btn.setObjectName("SecondaryButton")
        self.go_dashboard_btn.clicked.connect(self._on_go_to_dashboard)
        toolbar.addWidget(self.go_dashboard_btn)
        toolbar.addWidget(QLabel("Speed"))
        self.speed_combo = QComboBox()
        self.speed_combo.addItems(SPEED_LABELS)
        self.speed_combo.setCurrentText("2x")
        self.speed_combo.currentTextChanged.connect(self._on_speed)
        toolbar.addWidget(self.speed_combo)
        toolbar.addStretch(1)
        self.clock_label = QLabel("06:00 AM")
        self.clock_label.setStyleSheet(f"font-family: Consolas; font-size: 15px; font-weight: 700; color: {IVORY};")
        self.clock_label.setMinimumWidth(78)  # stable width: no neighbor jitter
        toolbar.addWidget(self.clock_label)
        self.env_icon_label = QLabel("\u2600")
        self.env_icon_label.setStyleSheet("font-size: 16px; font-weight: 700; color: #FFD54A;")
        toolbar.addWidget(self.env_icon_label)
        self.env_label = QLabel("Day")
        self.env_label.setStyleSheet("font-size: 13px; font-weight: 700;")
        self.env_label.setMinimumWidth(54)  # Day/Sunset/Night share one width
        toolbar.addWidget(self.env_label)
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {LIGHT_BLUE};")
        self.status_label.setMinimumWidth(76)
        toolbar.addWidget(self.status_label)
        root.addLayout(toolbar)

        # ── main split: map + stats ────────────────────────────────────────
        split = QHBoxLayout()
        split.setSpacing(10)
        self.map_widget = LiveMapWidget(network)
        # Build the decorative city layout in the background while the user
        # is still on this page, so the first map paint (Run) does not freeze
        # the UI thread for the full layout-build duration.
        self.map_widget.warm_urban_env_async()
        split.addWidget(self.map_widget, stretch=1)

        side = QVBoxLayout()
        side.setSpacing(10)
        stats_frame = QFrame()
        stats_frame.setObjectName("Card")
        stats_layout = QVBoxLayout(stats_frame)
        stats_layout.setContentsMargins(16, 14, 16, 14)
        stats_layout.setSpacing(10)
        title = QLabel("Live Statistics")
        title.setObjectName("SectionTitle")
        stats_layout.addWidget(title)

        # Passenger KPIs are sourced from the controller's instantaneous
        # passenger snapshot; unavailable observations stay explicitly blank.
        passenger_heading = QLabel("Passengers")
        passenger_heading.setObjectName("SectionTitle")
        stats_layout.addWidget(passenger_heading)
        passenger_total_row = QHBoxLayout()
        passenger_total_name = QLabel("Total Passengers")
        passenger_total_name.setObjectName("CaptionText")
        passenger_total_name.setStyleSheet("font-size: 14px; font-weight: 700;")
        passenger_total_row.addWidget(passenger_total_name)
        passenger_total_row.addStretch(1)
        self.passenger_total_label = QLabel("—")
        self.passenger_total_label.setObjectName("PassengerTotal")
        self.passenger_total_label.setStyleSheet(
            f"font-size: 24px; font-weight: 800; color: {LIGHT_BLUE};"
        )
        self.passenger_total_row = passenger_total_row
        passenger_total_row.addWidget(self.passenger_total_label)
        stats_layout.addLayout(passenger_total_row)

        self._passenger_labels: dict[str, QLabel] = {}
        for key, label in (("waiting", "Waiting at Stops"), ("onboard", "Onboard Buses")):
            row = QHBoxLayout()
            name = QLabel(label)
            name.setObjectName("CaptionText")
            row.addWidget(name)
            row.addStretch(1)
            value = QLabel("—")
            value.setStyleSheet("font-weight: 700;")
            value.setMinimumWidth(84)
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            row.addWidget(value)
            stats_layout.addLayout(row)
            self._passenger_labels[key] = value

        stats_layout.addSpacing(6)
        line_heading = QLabel("Active Buses by Line")
        line_heading.setObjectName("SectionTitle")
        stats_layout.addWidget(line_heading)
        self._bus_line_labels: dict[str, QLabel] = {}
        for line in ("B1", "B2", "B3"):
            row = QHBoxLayout()
            name = QLabel(f"Line {line[1:]}")
            name.setStyleSheet(f"font-weight: 700; color: {_ROUTE_COLORS[line]};")
            row.addWidget(name)
            row.addStretch(1)
            value = QLabel("—")
            value.setStyleSheet("font-weight: 700;")
            value.setMinimumWidth(84)
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            row.addWidget(value)
            stats_layout.addLayout(row)
            self._bus_line_labels[line] = value

        stats_layout.addSpacing(6)
        self._stat_labels: dict[str, QLabel] = {}
        for key, label in (
            ("sim_time", "Simulation time"),
            ("cars", "Active cars"),
            ("buses", "Active buses"),
            ("walking", "Walking persons"),
            ("throughput", "Trips Started / Finished"),
            ("car_speed", "Mean car speed"),
            ("car_wait", "Mean car wait"),
        ):
            row = QHBoxLayout()
            name = QLabel(label)
            name.setObjectName("CaptionText")
            row.addWidget(name)
            row.addStretch(1)
            value = QLabel("—")
            value.setStyleSheet("font-weight: 700;")
            value.setMinimumWidth(84)  # stable numeric column width
            value.setAlignment(Qt.AlignmentFlag.AlignRight)
            row.addWidget(value)
            stats_layout.addLayout(row)
            self._stat_labels[key] = value
        side.addWidget(stats_frame)

        layers_frame = QFrame()
        layers_frame.setObjectName("Card")
        layers_layout = QVBoxLayout(layers_frame)
        layers_layout.setContentsMargins(16, 14, 16, 14)
        layers_layout.setSpacing(8)
        layers_layout.addWidget(QLabel("Layers"))
        self._layer_checks: dict[str, QCheckBox] = {}
        for key, label in (
            ("labels", "Labels"),
            ("station_names", "Station Names"),
            ("arrows", "Arrows"),
            ("internal", "Internal lanes"),
            ("env", "Urban environment"),
        ):
            chk = QCheckBox(label)
            chk.setChecked(True)
            chk.toggled.connect(lambda _v, k=key: self._on_layer_toggle(k))
            layers_layout.addWidget(chk)
            self._layer_checks[key] = chk
        side.addWidget(layers_frame)
        side.addStretch(1)
        split.addLayout(side)
        root.addLayout(split, stretch=1)

        # ── bottom row: camera actions + sim-time readout ──────────────────
        bottom = QHBoxLayout()
        self.sim_time_label = QLabel("Simulation Time: 0.0 s")
        self.sim_time_label.setStyleSheet("font-family: Consolas; font-weight: 700;")
        self.sim_time_label.setMinimumWidth(120)
        bottom.addWidget(self.sim_time_label)
        bottom.addStretch(1)
        for text, slot in (
            ("Fit", self.map_widget.fit_network),
            ("Zoom Out", lambda: self._zoom(1 / 1.25)),
            ("Zoom In", lambda: self._zoom(1.25)),
        ):
            btn = QPushButton(text)
            btn.setObjectName("SecondaryButton")
            btn.clicked.connect(slot)
            bottom.addWidget(btn)
        root.addLayout(bottom)

        self._refresh_controls()
        self._set_clock_displays(0.0)

    # ── public API (Stage 5 wiring hooks) ──────────────────────────────────
    @property
    def state(self) -> str:
        return self.bridge.state

    def set_controller_factory(self, factory: Callable[[], Any], *, fake_mode: bool | None = None) -> None:
        if self.bridge.is_active:
            return
        self._factory = factory
        self._factory_builder = None
        if fake_mode is not None:
            self._fake_mode = bool(fake_mode)

    def _scenario_label_text(self) -> str:
        try:
            from ._bundle import load_platform_module

            return load_platform_module("level5_terminology").scenario_display_label(self._scenario)
        except Exception:
            return self._scenario

    def set_scenario(self, scenario_id: str, increase_percent: int = 0) -> None:
        """Preserve the Scenario Center selection (no in-viewer selector)."""
        if self.bridge.is_active:
            return
        self._scenario = str(scenario_id)
        self._scenario_config = {
            "scenario_id": self._scenario,
            "increase_percent": int(increase_percent),
        }
        self.scenario_label.setText(self._scenario_label_text())

    @property
    def scenario_id(self) -> str:
        return self._scenario

    def _make_controller(self) -> Any:
        if self._factory_builder is not None:
            builder = self._factory_builder(
                self._scenario, lambda: self.speed_combo.currentText(), dict(self._scenario_config)
            )
            return builder()
        assert self._factory is not None
        return self._factory()

    def focus_world_point(self, wx: float, wy: float, zoom: float = 4.5) -> None:
        self.map_widget.focus_world_point(float(wx), float(wy), zoom=float(zoom))

    def focus_stop(self, stop_id: str, zoom: float = 4.5) -> None:
        for bs in self.map_widget.network.bus_stops:
            if bs.stop_id == stop_id:
                self.map_widget.select_stop(stop_id)
                self.focus_world_point(bs.wx, bs.wy, zoom=zoom)
                return

    # ── actions ────────────────────────────────────────────────────────────
    def _on_start(self) -> None:
        if self._recorder is not None:
            run_id = self._recorder.begin(
                scenario=self._scenario,
                speed_label=self.speed_combo.currentText(),
                end_s=self._end_s,
                scenario_config=dict(self._scenario_config),
            )
            if run_id is None:
                err = getattr(self._recorder, "last_error", None) or "run record creation failed"
                self.status_label.setText(f"Error: {err}")
                return
        if self.bridge.start(self._make_controller):
            self.status_label.setText("Running")

    def _handle_terminal_persistence(self, outcome: Any) -> None:
        """Bridge on_terminal callback: persist exactly once, then navigate."""
        if self._recorder is None:
            return
        run_id = getattr(self._recorder, "active_run_id", None)
        self.status_label.setText("Finalizing results…")
        ok = self._recorder.finalize(outcome)
        if not ok:
            err = getattr(self._recorder, "last_error", None) or "persistence failed"
            self.status_label.setText(f"Error: persistence failed: {err}")
            return
        if run_id and getattr(outcome, "outcome", "") in ("COMPLETED", "STOPPED"):
            self.status_label.setText("Saved — opening Results…")
            self.run_finalized.emit(run_id)
        elif getattr(outcome, "outcome", "") == "ERROR":
            detail = getattr(outcome, "error", None) or self._last_terminal_detail
            self.status_label.setText(f"Error: {detail}" if detail else "Error")

    def _on_go_to_dashboard(self) -> None:
        """Pause the SAME session (no stop/finalize) and let the shell navigate."""
        if self.bridge.state == BridgeState.RUNNING:
            self.bridge.pause()
        if self.bridge.state in (BridgeState.RUNNING, BridgeState.PAUSED):
            self._paused_for_dashboard = True
            self.go_to_dashboard.emit()

    def resume_from_dashboard(self) -> None:
        """Resume the exact paused session (same controller/worker)."""
        self._paused_for_dashboard = False
        if self.bridge.state == BridgeState.PAUSED:
            self.bridge.resume()

    def provisional_payload(self) -> dict[str, Any]:
        """Live provisional dashboard payload from the current snapshot only.

        Values come verbatim from the last published snapshot and the
        controller's run_metrics; absent fields stay Unavailable.
        """
        from .results_hybrid_page import (
            _CLOCK_SPAN_S,
            _CLOCK_START_S,
            prepare_stop_rows,
            waiting_histogram_bins,
        )

        prov = self.bridge.provisional_metrics()
        snap = prov.get("snapshot")
        run_metrics = prov.get("run_metrics") or {}
        pax = getattr(snap, "passengers", None) if snap is not None else None

        def _fmt_min(v):
            return format_minutes(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else "Unavailable"

        def _cnt(v):
            return f"{int(v):,}" if isinstance(v, (int, float)) and not isinstance(v, bool) else "Unavailable"

        sim_time = float(getattr(snap, "sim_time_s", 0.0) or 0.0) if snap is not None else 0.0
        departed = getattr(pax, "departed_total", None) if pax is not None else None
        completed = getattr(pax, "completed_total", None) if pax is not None else None
        comp_value = (
            f"{int(completed)} of {int(departed)}"
            if isinstance(completed, (int, float)) and isinstance(departed, (int, float))
            else "Unavailable"
        )
        hero = [
            {"label": "Average Passenger Waiting Time", "value": _fmt_min(getattr(pax, "live_avg_wait_s", None) if pax is not None else None),
             "sub": "live mean so far (provisional)", "color": "#173B63"},
            {"label": "Average Journey Duration", "value": _fmt_min(getattr(pax, "completed_avg_journey_s", None) if pax is not None else None),
             "sub": "completed journeys so far (provisional)", "color": "#3478B8"},
            {"label": "Completed Journeys", "value": comp_value,
             "sub": "completed of departed so far (provisional)", "color": "#173B63"},
            {"label": "Simulation Time", "value": f"{sim_time:.1f} s",
             "sub": "paused at this simulation time", "color": "#3478B8"},
        ]
        passenger_stats = [
            {"label": "Departed Passengers", "value": _cnt(departed), "sub": "cumulative entered simulation so far"},
            {"label": "Waiting at Stops (now)", "value": _cnt(getattr(pax, "waiting_pax", None) if pax is not None else None), "sub": "currently waiting (live snapshot)"},
            {"label": "Onboard Buses (now)", "value": _cnt(getattr(pax, "onboard_pax", None) if pax is not None else None), "sub": "currently onboard (live snapshot)"},
            {"label": "Walking Persons (now)", "value": _cnt(len(getattr(snap, "walking_persons", ()) or ()) if snap is not None and getattr(snap, "walking_persons", None) is not None else None), "sub": "currently walking (live snapshot)"},
        ]
        spd = getattr(snap, "car_mean_speed_mps", None) if snap is not None else None
        wait = getattr(snap, "car_mean_wait_s", None) if snap is not None else None
        traffic_stats = [
            {"label": "Active Cars (now)", "value": _cnt(getattr(snap, "active_cars", None) if snap is not None else None), "sub": "currently in network"},
            {"label": "Active Buses (now)", "value": _cnt(getattr(snap, "active_buses", None) if snap is not None else None), "sub": "currently in network"},
            {"label": "Average Car Speed", "value": f"{spd:.2f} m/s" if isinstance(spd, (int, float)) else "Unavailable", "sub": "cars only, live snapshot"},
            {"label": "Average Car Waiting Time", "value": f"{wait:.2f} s" if isinstance(wait, (int, float)) else "Unavailable", "sub": "cars only, live snapshot"},
        ]
        pct = None
        if isinstance(completed, (int, float)) and isinstance(departed, (int, float)) and float(departed) > 0:
            pct = round(100.0 * float(completed) / float(departed), 1)
        reliability = {
            "completion_pct": pct,
            "text": (
                f"Provisional snapshot at {sim_time:.1f} s — simulation paused. "
                "Final results are recorded when the run completes or is stopped."
            ),
        }
        provisional_view: dict[str, Any] = {
            "title": "Simulation Results",
            "line": f"{self._scenario_label_text()} · In Progress — Provisional Results (paused at {sim_time:.1f} s)",
            "notice": "Provisional results — live snapshot while the simulation is paused. "
                      "These values are incomplete and are not final exported results.",
            "hero": hero,
            "passenger_stats": passenger_stats,
            "traffic_stats": traffic_stats,
            "reliability": reliability,
            "groups": [],
            "provenance": "",
        }

        # The worker's PassengerTracker accumulates only verified waits. The
        # live snapshot owns immutable copies; use the same Python formatters
        # and eligibility rules as the completed-run dashboard.
        waiting_observations = getattr(pax, "completed_wait_observations_s", None) if pax is not None else None
        if isinstance(waiting_observations, (tuple, list)) and waiting_observations:
            bins = waiting_histogram_bins([float(value) for value in waiting_observations])
            provisional_view["waiting_hist"] = [
                {"label": label, "count": count, "top": f"{count} · {pct:.1f}%"}
                for label, count, pct in bins
            ]
            provisional_view["waiting_hist_axis"] = (
                "Cumulative waiting time (minutes) · completed passengers with verified waits (count)"
            )
            provisional_view["hist_max"] = max(1, max((count for _label, count, _pct in bins), default=0))
        else:
            provisional_view["waiting_hist_unavailable_text"] = (
                "No verified completed-passenger waiting observations are available in this provisional snapshot."
            )

        per_stop_waiting = getattr(pax, "per_stop_waiting_s", None) if pax is not None else None
        stop_source = {"per_stop_waiting_s": per_stop_waiting} if isinstance(per_stop_waiting, dict) else None
        stop_rows = prepare_stop_rows(stop_source, is_l5=True)
        if stop_rows:
            provisional_view["stop_rows"] = [
                {
                    "name": name,
                    "mean_min": mean_min,
                    "n": n,
                    "display": f"{mean_min:.1f} min · {n} passengers",
                    "basis": "Verified boarding waits observed so far (provisional).",
                }
                for name, mean_min, n in stop_rows
            ]
            provisional_view["stop_subtitle"] = (
                "Average wait before boarding · verified boardings observed so far · "
                "stops with at least 3 observations"
            )
        elif isinstance(per_stop_waiting, dict) and per_stop_waiting:
            provisional_view["stop_waiting_unavailable_text"] = (
                "Verified waits exist, but each stop needs at least 3 observations before a row is shown."
            )
        else:
            provisional_view["stop_waiting_unavailable_text"] = (
                "Verified per-stop waiting observations are not available in this provisional snapshot."
            )
        return {
            "status_text": "In Progress — Provisional",
            "status_class": "",
            "selected_run_id": None,
            "clock": {"start_s": _CLOCK_START_S, "span_s": _CLOCK_SPAN_S, "end_s": float(self._end_s)},
            "view": provisional_view,
        }

    def _on_pause_resume(self) -> None:
        if self.bridge.state == BridgeState.PAUSED:
            self.bridge.resume()
        elif self.bridge.state == BridgeState.RUNNING:
            self.bridge.pause()

    def _on_speed(self, label: str) -> None:
        self.bridge.set_speed(label)

    def _zoom(self, factor: float) -> None:
        self.map_widget.zoom_center(float(factor))

    def _on_layer_toggle(self, key: str) -> None:
        checked = self._layer_checks[key].isChecked()
        mapping = {
            "labels": {"show_labels": checked},
            "station_names": {"show_station_names": checked},
            "arrows": {"show_arrows": checked},
            "internal": {"show_internal": checked},
            "env": {"show_env": checked},
        }
        self.map_widget.set_options(**mapping[key])

    # ── snapshot-driven updates (clock + stats from the same snapshot) ─────
    @staticmethod
    def _set_text_if_changed(label: QLabel, text: str) -> None:
        """Set label text only when it actually changes.

        Snapshot handling runs at simulation rate; re-setting identical
        strings forces needless layout/polish work in Qt. Values and
        formatting are unchanged — only redundant updates are skipped.
        """
        if label.text() != text:
            label.setText(text)

    def _set_clock_displays(self, sim_time_s: float) -> None:
        self._set_text_if_changed(
            self.clock_label, _clock.virtual_clock_text(sim_time_s, self._end_s)
        )
        glyph, word, color = _clock.environment_state(sim_time_s, self._end_s)
        # Glyph/colour are a pure function of the Day/Sunset/Night word, so
        # an unchanged word means the icon and its stylesheet are unchanged.
        if self.env_label.text() != word:
            self.env_icon_label.setText(glyph)
            self.env_icon_label.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {color};")
            self.env_label.setText(word)

    def _on_snapshot(self, snap: Any) -> None:
        self.map_widget.set_snapshot(snap)
        sim_time = float(getattr(snap, "sim_time_s", 0.0) or 0.0)
        self.map_widget.set_virtual_time(sim_time, self._end_s)
        self._set_clock_displays(sim_time)
        self._set_text_if_changed(self.sim_time_label, f"Simulation Time: {sim_time:.1f} s")
        self._set_text_if_changed(self._stat_labels["sim_time"], f"{sim_time:.1f} s")
        cars = getattr(snap, "active_cars", None)
        self._set_text_if_changed(self._stat_labels["cars"], f"{cars}" if isinstance(cars, int) else "—")
        buses = getattr(snap, "active_buses", None)
        self._set_text_if_changed(self._stat_labels["buses"], f"{buses}" if isinstance(buses, int) else "—")
        walking = getattr(snap, "walking_persons", None)
        self._set_text_if_changed(self._stat_labels["walking"], f"{len(walking)}" if walking is not None else "—")
        ins, arr = getattr(snap, "inserted_total", None), getattr(snap, "arrived_total", None)
        self._set_text_if_changed(self._stat_labels["throughput"], f"{ins} / {arr}" if isinstance(ins, int) and isinstance(arr, int) else "—")
        spd = getattr(snap, "car_mean_speed_mps", None)
        self._set_text_if_changed(self._stat_labels["car_speed"], f"{spd:.2f} m/s" if isinstance(spd, (int, float)) else "—")
        wait = getattr(snap, "car_mean_wait_s", None)
        self._set_text_if_changed(self._stat_labels["car_wait"], f"{wait:.2f} s" if isinstance(wait, (int, float)) else "—")

        passengers = getattr(snap, "passengers", None)
        waiting = getattr(passengers, "waiting_pax", None) if passengers is not None else None
        onboard = getattr(passengers, "onboard_pax", None) if passengers is not None else None
        waiting = waiting if isinstance(waiting, int) and not isinstance(waiting, bool) and waiting >= 0 else None
        onboard = onboard if isinstance(onboard, int) and not isinstance(onboard, bool) and onboard >= 0 else None
        self._set_text_if_changed(self._passenger_labels["waiting"], str(waiting) if waiting is not None else "—")
        self._set_text_if_changed(self._passenger_labels["onboard"], str(onboard) if onboard is not None else "—")
        self._set_text_if_changed(self.passenger_total_label, str(waiting + onboard) if waiting is not None and onboard is not None else "—")

        vehicles = getattr(snap, "vehicles", None)
        if vehicles is None:
            for value in self._bus_line_labels.values():
                self._set_text_if_changed(value, "—")
        else:
            counts = {line: 0 for line in self._bus_line_labels}
            for vehicle in vehicles:
                if not getattr(vehicle, "is_bus", False):
                    continue
                vehicle_id = str(getattr(vehicle, "veh_id", ""))
                for line in counts:
                    if vehicle_id.startswith(f"{line}_"):
                        counts[line] += 1
                        break
            for line, count in counts.items():
                self._set_text_if_changed(self._bus_line_labels[line], str(count))

    def show_shutdown_pending(self) -> None:
        """Visible shutdown-pending state (worker still terminating)."""
        self.status_label.setText("Stopping… waiting for the simulation to finish")

    def _on_terminal(self, outcome: str, detail: str) -> None:
        self._last_terminal_detail = detail
        self._refresh_controls()
        if outcome == BridgeState.ERROR:
            self.status_label.setText(f"Error: {detail}" if detail else "Error")
        elif outcome == BridgeState.COMPLETED:
            self.status_label.setText("Completed")
        else:
            self.status_label.setText("Stopped")

    def _refresh_controls(self) -> None:
        st = self.bridge.state
        self.start_btn.setEnabled(st in (BridgeState.IDLE, BridgeState.COMPLETED,
                                         BridgeState.STOPPED, BridgeState.ERROR))
        self.pause_btn.setEnabled(st in (BridgeState.RUNNING, BridgeState.PAUSED))
        self.pause_btn.setText("Resume" if st == BridgeState.PAUSED else "Pause")
        self.stop_btn.setEnabled(st in (BridgeState.STARTING, BridgeState.RUNNING, BridgeState.PAUSED))
        self.go_dashboard_btn.setEnabled(st in (BridgeState.RUNNING, BridgeState.PAUSED))
        if st == BridgeState.RUNNING:
            self.status_label.setText("Running")
        elif st == BridgeState.PAUSED:
            self.status_label.setText("Paused")
        elif st == BridgeState.STARTING:
            self.status_label.setText("Starting…")
        elif st == BridgeState.STOPPING:
            self.status_label.setText("Stopping…")
        elif st == BridgeState.IDLE:
            self.status_label.setText("Ready")
        # terminal states set their text in _on_terminal; keep it stable here
