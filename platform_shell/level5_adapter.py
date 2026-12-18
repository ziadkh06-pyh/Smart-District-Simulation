"""Embedding adapter for the existing Level 5 SUMO/TraCI 2D viewer (Phase 4).

Mounts the unmodified ``SmartDistrict2DViewerApp`` inside the unified platform
window using ``EmbeddedViewerHost(tk.Frame)``, preserving the real SUMO network
renderer, TraCI worker, and telemetry variables while presenting unified Dark
Graphite controls (2 responsive rows that never clip) and a redesigned Live
Telemetry & Statistics dashboard.

No protected SUMO network, route, signal, bus stop, controller, worker, or
viewer files are modified.
"""

from __future__ import annotations

from pathlib import Path
from dataclasses import asdict, dataclass, is_dataclass, replace
import json
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
from typing import Any, Callable
import xml.etree.ElementTree as ET

from .design_system import FONTS, Hairline, PALETTE
from .live_dashboard import UnifiedLiveDashboard
from .level5_terminology import (
    profile_display_label,
    profile_id_from_display,
    scenario_display_label,
    scenario_id_from_display,
)
from .tooltips import attach_tooltip
from .run_store import RunStore, metric_states


ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"

HOST_BG = PALETTE["canvas"]
BUS_ROUTE_TO_LINE = {
    "route_B1_RT": "B1",
    "route_B2_Loop": "B2",
    "route_B3_Loop": "B3",
}
BUS_LINE_IDS = ("B1", "B2", "B3")

_SHUTDOWN_LOCK = threading.Lock()
_PENDING_SHUTDOWNS: list[threading.Thread] = []


@dataclass(frozen=True)
class _ActiveLevel5Run:
    run_id: str
    passengers_enabled: bool
    configured_passenger_count: int | None
    passenger_demand_count: int | None
    run_configuration_json: str
    passenger_demand_json: str | None = None


def _prune_locked() -> None:
    _PENDING_SHUTDOWNS[:] = [t for t in _PENDING_SHUTDOWNS if t.is_alive()]


def pending_shutdowns() -> list[threading.Thread]:
    """Return background controller-shutdown threads that are still alive."""
    with _SHUTDOWN_LOCK:
        _prune_locked()
        return list(_PENDING_SHUTDOWNS)


def has_pending_shutdown() -> bool:
    return bool(pending_shutdowns())


def wait_for_pending_shutdowns(timeout_s: float = 15.0) -> bool:
    """Join outstanding Level 5 shutdowns (used on application exit)."""
    deadline = time.perf_counter() + max(0.0, timeout_s)
    for thread in pending_shutdowns():
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            break
        thread.join(timeout=remaining)
    return not has_pending_shutdown()


def _controller_active(ctrl: Any) -> bool:
    if ctrl is None:
        return False
    try:
        if ctrl.is_running:
            return True
    except Exception:
        pass
    thread = getattr(ctrl, "_thread", None)
    return bool(thread is not None and thread.is_alive())


def shutdown_controller_async(ctrl: Any, join_timeout_s: float = 12.0) -> threading.Thread:
    """Run the viewer controller's own ``stop()`` (event + join) off the Tk thread."""

    def _run() -> None:
        try:
            ctrl.stop(join_timeout_s=join_timeout_s)
        except TypeError:
            ctrl.stop()
        except Exception:
            pass

    thread = threading.Thread(target=_run, name="level5-shutdown", daemon=True)
    with _SHUTDOWN_LOCK:
        _prune_locked()
        _PENDING_SHUTDOWNS.append(thread)
    thread.start()
    return thread


def _ensure_viewer_import_path() -> None:
    for path in (str(ROOT), str(VIEWER_DIR)):
        if path not in sys.path:
            sys.path.insert(0, path)


class EmbeddedViewerHost(tk.Frame):
    """Frame that stands in for a Tk root when the viewer is embedded."""

    def __init__(self, master: tk.Misc, **kwargs: Any) -> None:
        kwargs.setdefault("background", HOST_BG)
        kwargs.setdefault("highlightthickness", 0)
        kwargs.setdefault("bd", 0)
        super().__init__(master, **kwargs)
        self.wm_requests: list[tuple[str, tuple[Any, ...]]] = []
        self.close_handler: Callable[[], None] | None = None

    def title(self, *args: Any) -> str:
        self.wm_requests.append(("title", args))
        return ""

    def geometry(self, *args: Any) -> str:
        self.wm_requests.append(("geometry", args))
        return ""

    def minsize(self, *args: Any) -> tuple[int, int]:
        self.wm_requests.append(("minsize", args))
        return (0, 0)

    def protocol(self, name: str | None = None, func: Callable[[], None] | None = None) -> str:
        self.wm_requests.append(("protocol", (name,)))
        if name == "WM_DELETE_WINDOW" and func is not None:
            self.close_handler = func
        return ""


class Level5WorkspaceAdapter:
    """Mounts the existing Level 5 viewer with unified Dark Graphite chrome."""

    START_RETRY_MS = 250
    SHUTDOWN_WATCH_MS = 200

    def __init__(
        self,
        container: tk.Misc,
        *,
        on_back_to_levels: Callable[[], None] | None = None,
        profile_id: str | None = None,
        initial_scenario: str = "S3",
        initial_speed: str = "2x",
        initial_seed: int = 42,
        end_s: int = 7200,
        enable_passengers: bool = False,
        passenger_count: int | None = None,
        passenger_route_xml: Path | None = None,
    ) -> None:
        self.container = container
        self._on_back_to_levels = on_back_to_levels
        self.profile_id = profile_id
        self.initial_scenario = initial_scenario
        self.initial_speed = initial_speed
        self.initial_seed = int(initial_seed)
        self.end_s = int(end_s)
        self.enable_passengers = bool(enable_passengers)
        self.passenger_count = passenger_count
        self.passenger_route_xml = Path(passenger_route_xml) if passenger_route_xml is not None else None
        self.host: EmbeddedViewerHost | None = None
        self.app: Any = None
        self.network: Any = None
        self.stats_panel: tk.Frame | None = None
        self.mount_elapsed_s: float | None = None
        self._start_retry_job: str | None = None
        self._watch_job: str | None = None
        self._dash_traces: list[tuple[tk.StringVar, str]] = []
        self._closed = False
        try:
            self._run_store: RunStore | None = RunStore()
            self._run_store_error: str | None = None
        except Exception as exc:
            self._run_store = None
            self._run_store_error = str(exc)
        self._active_run: _ActiveLevel5Run | None = None
        # P2.6.1-R: exact-run Results navigation after Stop/completion.
        self._passenger_series: list = []
        self.last_finished_run_id: str | None = None
        self.on_run_finished: Any = None  # Callable[[str, str], None] | None

    # ── Mount ────────────────────────────────────────────────────────────
    def mount(self) -> Any:
        """Import, parse, and embed the unmodified viewer with Dark Graphite UI."""
        t0 = time.perf_counter()
        _ensure_viewer_import_path()
        import smart_district_2d_viewer as viewer_mod  # noqa: WPS433 (lazy by design)
        from network_profiles import DEFAULT_PROFILE_ID, NETWORK_PROFILES, get_network_profile
        from sumo_live_worker import SCENARIO_FILES, SPEED_STEP_DELAYS_S
        from sumo_network_parser import parse_smart_district_network
        from sumo_passenger_demand import DEFAULT_PASSENGER_COUNT

        # Locked to Smart Signals (j2_accepted_v5): no user-facing network
        # choice. Other profiles remain on disk untouched, just not selectable.
        profile = get_network_profile(DEFAULT_PROFILE_ID)
        self.profile_id = profile.profile_id
        self.network = parse_smart_district_network(profile.net_xml, profile.stops_xml)

        pax_count = int(self.passenger_count) if self.passenger_count is not None else DEFAULT_PASSENGER_COUNT
        self.host = EmbeddedViewerHost(self.container)
        self.host.pack(fill="both", expand=True)
        self.app = viewer_mod.SmartDistrict2DViewerApp(
            self.host,
            self.network,
            profile_id=profile.profile_id,
            initial_scenario=self.initial_scenario,
            initial_seed=self.initial_seed,
            initial_speed=self.initial_speed,
            end_s=self.end_s,
            enable_passengers=self.enable_passengers,
            passenger_count=pax_count,
            passenger_route_xml=self.passenger_route_xml,
        )
        self._build_unified_chrome(
            profile_keys=list(NETWORK_PROFILES.keys()),
            scenario_keys=list(SCENARIO_FILES.keys()),
            speed_keys=list(SPEED_STEP_DELAYS_S.keys()),
        )
        # Replace the viewer's internal-ID header summary with the
        # user-facing profile label (counts unchanged).
        self.app.header_summary_var.set(
            f"{profile_display_label(self.profile_id)}  |  "
            f"{len(self.network.logical_junction_ids)} Junctions  |  "
            f"{len(self.network.logical_road_ids)} Roads  |  "
            f"{len(self.network.roundabouts)} Roundabouts  |  "
            f"{len(self.network.bus_stops)} Bus Stops"
        )
        self.mount_elapsed_s = round(time.perf_counter() - t0, 3)
        return self.app

    def _build_unified_chrome(
        self,
        *,
        profile_keys: list[str],
        scenario_keys: list[str],
        speed_keys: list[str],
    ) -> None:
        """Replace standalone viewer chrome with responsive Dark Graphite UI.

        Preserves ``app.canvas`` and ``app.renderer`` completely untouched;
        unpacks the old standalone header/toolbar/stats/footer frames and builds
        unified Dark Graphite controls + redesigned telemetry dashboard bound
        directly to the viewer's real Tk variables and methods.
        """
        assert self.host is not None and self.app is not None
        app = self.app
        p = PALETTE

        # Unpack standalone frames without destroying them (canvas lives inside main_area).
        standalone_children = list(self.host.pack_slaves())
        # standalone_children order in SmartDistrict2DViewerApp._build_ui():
        # [0]=header, [1]=toolbar, [2]=main_area (contains canvas_wrap + stats_panel), [3]=footer
        if len(standalone_children) >= 4:
            old_header, old_toolbar, main_area, old_footer = standalone_children[:4]
            old_header.pack_forget()
            old_toolbar.pack_forget()
            old_footer.pack_forget()
            app.stats_panel.pack_forget()
            main_area.configure(bg=p["canvas"])
            for child in main_area.winfo_children():
                if child is not app.stats_panel:
                    child.configure(bg=p["canvas"], padx=6, pady=6)
        else:
            main_area = None

        self.host.configure(bg=p["canvas"])

        # ── 1. Unified Top Header Bar ─────────────────────────────────────
        header = tk.Frame(self.host, bg=p["topbar"], height=40)
        header.pack(fill="x", before=main_area) if main_area is not None else header.pack(fill="x")
        header.pack_propagate(False)

        if self._on_back_to_levels is not None:
            tk.Button(
                header,
                text="← Levels",
                command=self._on_back_to_levels,
                bg=p["surface_elevated"],
                fg=p["ink"],
                activebackground="#34414F",
                activeforeground=p["ink"],
                relief="flat",
                highlightthickness=1,
                highlightbackground=p["border"],
                font=FONTS["button"],
                padx=10,
                pady=2,
                cursor="hand2",
            ).pack(side="left", padx=(10, 10), pady=6)

        tk.Label(
            header,
            text="Level 5 — Smart District Traffic Network",
            bg=p["topbar"],
            fg=p["ink"],
            font=("Segoe UI", 11, "bold"),
        ).pack(side="left", padx=(2, 0))

        # No header summary/profile pill: technical counts and profile names
        # are not shown. app.header_summary_var is still maintained for
        # compatibility but is bound to no widget.

        Hairline(self.host, color=p["border"]).pack(fill="x", before=main_area) if main_area is not None else None

        # ── 2. Control Row 1: Profile, Scenario, Playback, Speed, Status ──
        ctrl_row = tk.Frame(self.host, bg=p["surface"], padx=12, pady=6)
        ctrl_row.pack(fill="x", before=main_area) if main_area is not None else ctrl_row.pack(fill="x")

        # No Network selector: the network is locked to Smart Signals
        # (see mount()); app.profile_var stays at that stable profile ID and
        # app.profile_combo remains None (viewer guards handle that).
        app.profile_display_var = tk.StringVar(
            master=ctrl_row, value=profile_display_label(app.profile_var.get())
        )
        app.profile_combo = None

        # No scenario selector in the visualization: the scenario is chosen
        # in the Scenario Center and arrives via initial_scenario. The
        # viewer's own scenario_display_var remains bound to its (hidden)
        # standalone combo widget; scenario_combo stays None here.
        app.scenario_combo = None

        start_btn = tk.Button(
            ctrl_row,
            text="Start",
            command=self.start,
            bg=p["accent"],
            fg=p["accent_fg"],
            activebackground=p["accent_hover"],
            activeforeground=p["accent_fg"],
            disabledforeground=p["ink_faint"],
            relief="flat",
            font=FONTS["button"],
            padx=12,
            pady=3,
            cursor="hand2",
        )
        start_btn.pack(side="left", padx=(0, 4))
        app.start_btn = start_btn

        pause_btn = tk.Button(
            ctrl_row,
            text="Pause",
            command=self.toggle_pause,
            bg=p["surface_elevated"],
            fg=p["ink"],
            activebackground="#34414F",
            activeforeground=p["ink"],
            disabledforeground=p["ink_faint"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=p["border"],
            font=FONTS["button"],
            padx=10,
            pady=2,
            state="disabled",
            cursor="hand2",
        )
        pause_btn.pack(side="left", padx=(0, 4))
        app.pause_btn = pause_btn

        stop_btn = tk.Button(
            ctrl_row,
            text="Stop",
            command=self.stop,
            bg="#362226",
            fg="#F87171",
            activebackground="#4A2B31",
            activeforeground="#FCA5A5",
            disabledforeground=p["ink_faint"],
            relief="flat",
            highlightthickness=1,
            highlightbackground="#573239",
            font=FONTS["button"],
            padx=10,
            pady=2,
            state="disabled",
            cursor="hand2",
        )
        stop_btn.pack(side="left", padx=(0, 12))
        app.stop_btn = stop_btn

        pacing_label = tk.Label(ctrl_row, text="Step speed:", bg=p["surface"], fg=p["ink_muted"], font=FONTS["caption"])
        pacing_label.pack(
            side="left", padx=(0, 5)
        )
        attach_tooltip(
            pacing_label,
            "Controls the delay between simulation steps; does not change the simulated step size.",
        )
        speed_combo = ttk.Combobox(
            ctrl_row,
            textvariable=app.speed_var,
            state="readonly",
            values=speed_keys,
            width=5,
        )
        speed_combo.pack(side="left", padx=(0, 10))
        speed_combo.bind("<<ComboboxSelected>>", app._on_speed_changed)
        app.speed_combo = speed_combo

        tk.Label(
            ctrl_row, textvariable=app.clock_var, bg=p["surface"],
            fg=p["ink"], font=("Consolas", 11, "bold"),
        ).pack(side="left", padx=(0, 6))
        _env_unit = tk.Frame(ctrl_row, bg=p["surface"])
        _env_unit.pack(side="left", padx=(0, 10))
        _env_icon_lbl = tk.Label(
            _env_unit, textvariable=app.clock_icon_var, bg=p["surface"],
            fg="#FFD54A", font=("Segoe UI", 11, "bold"),
        )
        _env_icon_lbl.pack(side="left", padx=(0, 3))
        tk.Label(
            _env_unit, textvariable=app.clock_env_label_var, bg=p["surface"],
            fg="#FFFFFF", font=("Segoe UI", 11, "bold"),
        ).pack(side="left")

        def _sync_env_icon_color(*_args: Any) -> None:
            if _env_icon_lbl.winfo_exists():
                _env_icon_lbl.configure(
                    fg=getattr(app, "ENV_ICON_COLORS", {}).get(app.clock_icon_var.get(), "#FFFFFF")
                )

        self._dash_traces.append(
            (app.clock_icon_var, app.clock_icon_var.trace_add("write", _sync_env_icon_color))
        )
        _sync_env_icon_color()

        def _passenger_mode_text() -> str:
            if app.passengers_var.get():
                if hasattr(app, "demand_rate_vars"):
                    return "Passengers: On (continuous demand)"
                return f"Passengers: On ({int(app.passenger_count_var.get())} passengers)"
            return "Passengers: Off"

        pax_mode_var = tk.StringVar(master=ctrl_row, value=_passenger_mode_text())
        app.passenger_mode_label_var = pax_mode_var

        def _refresh_passenger_mode_label(*_args: Any) -> None:
            pax_mode_var.set(_passenger_mode_text())

        # No visible passenger status label (passenger generation stays
        # enabled internally and automatic). app.passengers_chk remains
        # None; the viewer guards every use. passenger_mode_label_var is
        # still maintained for compatibility but bound to no widget.
        app.passengers_chk = None
        self._dash_traces.append((app.passengers_var, app.passengers_var.trace_add("write", _refresh_passenger_mode_label)))
        self._dash_traces.append((app.passenger_count_var, app.passenger_count_var.trace_add("write", _refresh_passenger_mode_label)))

        # Passenger demand is fully automatic: rates/profile/window keep
        # their validated defaults (app.demand_*_var, set by the viewer) and
        # the seed is randomized per run (prepare_passenger_demand_seed at
        # Start); the actual values are recorded in the run record. No
        # manual demand controls are shown.
        self._demand_row = None

        # Operational status is shown once, in the Live Monitor pill;
        # the duplicate control-row status label was removed (P2.5.22).

        # ── 3. Control Row 2: Map Layers + Camera Viewport (Zero Clipping) ─
        view_row = tk.Frame(self.host, bg=p["topbar"], padx=12, pady=4)
        view_row.pack(fill="x", before=main_area) if main_area is not None else view_row.pack(fill="x")

        tk.Label(view_row, text="LAYERS", bg=p["topbar"], fg=p["ink_muted"], font=FONTS["overline"]).pack(
            side="left", padx=(0, 8)
        )
        chk_cfg = dict(
            bg=p["topbar"],
            fg=p["ink_secondary"],
            selectcolor=p["surface_recessed"],
            activebackground=p["topbar"],
            activeforeground=p["ink"],
            font=FONTS["caption"],
            cursor="hand2",
        )
        for text, var in (
            ("Labels", app.labels_var),
            ("Station Names", app.station_names_var),
            ("Arrows", app.arrows_var),
            ("Connector roads", app.internal_var),
            ("Buildings & parks", app.env_var),
        ):
            tk.Checkbutton(view_row, text=text, variable=var, command=app._on_layer_toggle, **chk_cfg).pack(
                side="left", padx=(0, 8)
            )

        cam = tk.Frame(view_row, bg=p["topbar"])
        cam.pack(side="right")
        tk.Label(cam, text="Map view", bg=p["topbar"], fg=p["ink_muted"], font=FONTS["overline"]).pack(
            side="left", padx=(0, 8)
        )
        btn_cfg = dict(
            bg=p["surface_elevated"],
            fg=p["ink"],
            activebackground="#34414F",
            activeforeground=p["ink"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=p["border"],
            font=FONTS["button"],
            padx=7,
            pady=1,
            cursor="hand2",
        )
        tk.Button(cam, text="−", command=lambda: app._zoom_step(1 / 1.25), **btn_cfg).pack(side="left", padx=(0, 2))
        tk.Label(cam, textvariable=app.zoom_var, bg=p["topbar"], fg=p["ink_secondary"], font=FONTS["mono_sm"], width=6).pack(
            side="left"
        )
        tk.Button(cam, text="+", command=lambda: app._zoom_step(1.25), **btn_cfg).pack(side="left", padx=(2, 6))
        tk.Button(cam, text="Fit View", command=app.fit_network, **btn_cfg).pack(side="left")

        Hairline(self.host, color=p["border"]).pack(fill="x", before=main_area) if main_area is not None else None

        # ── 4. Unified Dark Graphite Live Telemetry Dashboard ─────────────
        if main_area is not None:
            Hairline(main_area, orient="vertical", color=p["border"]).pack(side="right", fill="y")
            self.stats_panel = UnifiedLiveDashboard(
                main_area,
                mode="level5",
                external_vars={
                    "sim_time": app.stat_time_var,
                },
            )
            self.stats_panel.pack(side="right", fill="y")
            self._bind_level5_dashboard_traces()
            main_area.bind(
                "<Configure>",
                lambda e: self.stats_panel.adapt_to_available_width(e.width)
                if self.stats_panel is not None
                else None,
                add="+",
            )

        # ── 5. Slim Dark Graphite Footer Bar ──────────────────────────────
        Hairline(self.host, color=p["border"]).pack(fill="x")
        footer = tk.Frame(self.host, bg=p["topbar"], padx=12, pady=6)
        footer.pack(fill="x")
        tk.Label(footer, text="Time", bg=p["topbar"], fg=p["ink"], font=FONTS["mono_bold"]).pack(
            side="left", padx=(0, 4)
        )
        tk.Label(footer, textvariable=app.stat_time_var, bg=p["topbar"], fg=p["ink"], font=FONTS["mono_bold"]).pack(
            side="left", padx=(0, 14)
        )
        # Duplicated vehicle counts removed from the footer (P2.5.25);
        # the Live Monitor tiles own those values. Telemetry unchanged.
        # Cursor-coordinate readout removed (developer readout, P2.5.22).

    @staticmethod
    def _load_bus_schedule() -> dict[str, tuple[float, ...]]:
        """Read scheduled departure times (s) per bus line from the Level 5 route XML."""
        route_xml = (
            ROOT
            / "smart_district_sumo"
            / "v5_adaptive_signals"
            / "v5_visual_preview"
            / "inputs"
            / "bus_routes_e4j_p0.rou.xml"
        )
        schedule: dict[str, list[float]] = {"B1": [], "B2": [], "B3": []}
        if not route_xml.is_file():
            return {k: tuple(v) for k, v in schedule.items()}
        try:
            tree = ET.parse(route_xml)
            for veh in tree.getroot().findall("vehicle"):
                vid = str(veh.attrib.get("id", ""))
                line = vid[:2]
                if line in schedule:
                    schedule[line].append(float(veh.attrib.get("depart", "0")))
        except Exception:
            pass
        return {k: tuple(sorted(v)) for k, v in schedule.items()}

    @staticmethod
    def _load_bus_line_mapping(route_xml: Path | None = None) -> dict[str, str]:
        """Map configured vehicle IDs through their actual route references."""
        route_xml = (
            Path(route_xml)
            if route_xml is not None
            else ROOT
            / "smart_district_sumo"
            / "v5_adaptive_signals"
            / "v5_visual_preview"
            / "inputs"
            / "bus_routes_e4j_p0.rou.xml"
        )
        if not route_xml.is_file():
            return {}
        try:
            root = ET.parse(route_xml).getroot()
            configured_routes = {str(route.attrib.get("id", "")) for route in root.findall("route")}
            return {
                str(vehicle.attrib["id"]): BUS_ROUTE_TO_LINE[route_id]
                for vehicle in root.findall("vehicle")
                if (route_id := str(vehicle.attrib.get("route", ""))) in configured_routes
                and route_id in BUS_ROUTE_TO_LINE
                and vehicle.attrib.get("id")
            }
        except Exception:
            return {}

    @classmethod
    def _aggregate_onboard_by_line(
        cls,
        onboard_by_bus: dict[str, int] | None,
        onboard_total: int | None,
        vehicle_line_map: dict[str, str] | None,
        data_quality_notes: tuple[str, ...] = (),
    ) -> dict[str, int] | None:
        """Aggregate only complete, route-confirmed per-vehicle occupancy."""
        if onboard_by_bus is None or not vehicle_line_map:
            return None
        incomplete_prefixes = (
            "duplicate_onboard_person:",
            "non_active_onboard_person:",
            "negative_bus_occupancy:",
            "occupancy_less_than_known_ids:",
        )
        if any(note.startswith(incomplete_prefixes) for note in data_quality_notes):
            return None

        line_totals = {line: 0 for line in BUS_LINE_IDS}
        observed_total = 0
        for vehicle_id, raw_count in onboard_by_bus.items():
            count = int(raw_count)
            if count < 0:
                return None
            observed_total += count
            line = vehicle_line_map.get(str(vehicle_id))
            if line not in line_totals:
                # A nonzero vehicle with no confirmed route mapping makes each
                # line total incomplete; never guess from the vehicle ID text.
                if count > 0:
                    return None
                continue
            line_totals[line] += count

        if onboard_total is not None and observed_total != int(onboard_total):
            return None
        return line_totals

    @staticmethod
    def _format_top_stops(
        waiting_by_stop: dict[str, int] | None,
        expected_total: int | None = None,
    ) -> str:
        if waiting_by_stop is None:
            return "—"
        nonzero = sorted(
            ((sid, int(cnt)) for sid, cnt in waiting_by_stop.items() if int(cnt) > 0),
            key=lambda kv: (-kv[1], kv[0]),
        )
        queue_total = sum(cnt for _, cnt in nonzero)
        lines = (
            [f"Stop {sid} — {cnt} waiting" for sid, cnt in nonzero]
            if nonzero
            else ["No passengers waiting"]
        )
        if expected_total is not None and int(expected_total) != queue_total:
            lines.append(f"Stop total: {queue_total} · Dashboard total: {int(expected_total)} (mismatch)")
        else:
            lines.append(f"Total waiting: {queue_total}")
        return "\n".join(lines)

    @staticmethod
    def _format_bus_occupancy(pax: Any) -> str:
        onboard_by_bus = getattr(pax, "onboard_by_bus", None)
        onboard_pax = getattr(pax, "onboard_pax", None)

        if onboard_by_bus is None:
            if onboard_pax is None:
                return "—"
            if int(onboard_pax) == 0:
                return "No passengers onboard\nTotal onboard: 0"
            # A total without a per-bus map cannot safely be attributed.
            return f"Per-bus counts unavailable\nTotal onboard: {int(onboard_pax)}"

        bus_counts = [(str(bid), int(cnt)) for bid, cnt in onboard_by_bus.items()]
        bus_total = sum(max(0, cnt) for _, cnt in bus_counts)
        nonzero = sorted(
            ((bid, cnt) for bid, cnt in bus_counts if cnt > 0),
            key=lambda kv: (-kv[1], kv[0]),
        )
        lines = (
            [f"Bus {bid} — {cnt} onboard" for bid, cnt in nonzero]
            if nonzero
            else ["No passengers onboard"]
        )
        if onboard_pax is not None and int(onboard_pax) != bus_total:
            lines.append(f"Bus total: {bus_total} · Dashboard total: {int(onboard_pax)} (mismatch)")
        else:
            lines.append(f"Total onboard: {bus_total}")
        return "\n".join(lines)

    @classmethod
    def _sync_passenger_panel(
        cls,
        dash: UnifiedLiveDashboard,
        snap: Any,
        *,
        passenger_mode_enabled: bool | None = None,
        sim_error: bool = False,
    ) -> None:
        """Bind P2.2 LivePassengerSnapshot safely (handles disabled & legacy snapshots)."""
        pax = getattr(snap, "passengers", None) if snap is not None else None
        pax_err = getattr(snap, "passenger_error", None) if snap is not None else None

        if pax is None:
            for key in ("pax_waiting", "pax_onboard"):
                dash.set_value(key, "—")
            if pax_err or (sim_error and passenger_mode_enabled):
                dash.set_level5_passenger_view(
                    enabled_with_data=False,
                    badge_text="● Data unavailable",
                    badge_tone="error",
                    message_text="Passenger telemetry unavailable",
                )
            elif passenger_mode_enabled and snap is None:
                dash.set_level5_passenger_view(
                    enabled_with_data=False,
                    badge_text="● Ready",
                    badge_tone="ok",
                    message_text="Passengers are on; start the simulation",
                )
            else:
                dash.set_level5_passenger_view(
                    enabled_with_data=False,
                    badge_text="● Passengers off",
                    badge_tone="muted",
                    message_text="Passengers are off",
                )
            return

        if pax_err:
            badge_text, badge_tone = "● Passenger data unavailable", "error"
        elif not getattr(pax, "reconciliation_complete", False):
            badge_text, badge_tone = "● Counts incomplete", "warn"
        else:
            badge_text, badge_tone = "● Passenger counts reconciled", "ok"

        dash.set_level5_passenger_view(
            enabled_with_data=True,
            badge_text=badge_text,
            badge_tone=badge_tone,
        )

        def _confirmed_total(total: Any, breakdown: Any) -> int | None:
            if pax_err or total is None or not isinstance(breakdown, dict):
                return None
            try:
                values = [int(value) for value in breakdown.values()]
                expected = int(total)
            except (TypeError, ValueError):
                return None
            if expected < 0 or any(value < 0 for value in values):
                return None
            observed_sum = sum(values)
            return observed_sum if observed_sum == expected else None

        waiting_total = _confirmed_total(
            getattr(pax, "waiting_pax", None), getattr(pax, "waiting_by_stop", None)
        )
        onboard_total = _confirmed_total(
            getattr(pax, "onboard_pax", None), getattr(pax, "onboard_by_bus", None)
        )
        dash.set_value("pax_waiting", str(waiting_total) if waiting_total is not None else "—")
        dash.set_value("pax_onboard", str(onboard_total) if onboard_total is not None else "—")

    @staticmethod
    def _format_live_signal_status(app: Any, snap: Any) -> str:
        """Summarize current live signal operational state in plain English (no debug counters)."""
        if snap is None:
            prof = getattr(app, "profile", None)
            if prof is not None:
                return "Ready · Adaptive" if getattr(prof, "enable_j5_j10", False) else "Ready · Fixed-Time"
            return "Idle"
        j14 = str(getattr(snap, "j14_fsm_state", ""))
        j2 = str(getattr(snap, "j2_fsm_state", ""))
        if "FAULT" in j14 or "FAULT" in j2:
            return "Fault Halted"
        if "HOLD" in j14:
            return "Holding at J14"
        if "HOLD" in j2:
            return "Holding at J2"
        j5 = str(getattr(snap, "j5_mode", ""))
        mode = "Adaptive" if j5.startswith("Adaptive") else "Fixed-Time"
        return f"Normal · {mode}"

    def _bind_level5_dashboard_traces(self) -> None:
        """Translate Level 5 viewer snapshot & StringVars into live-only dashboard fields."""
        if self.app is None or self.stats_panel is None:
            return
        app = self.app
        dash = self.stats_panel
        bus_schedule = self._load_bus_schedule()

        def _parse_bus_var(raw: str) -> tuple[int, str | None]:
            if "|" not in raw:
                return 0, None
            left, right = raw.split("|", 1)
            try:
                cnt = int(left.strip())
            except ValueError:
                cnt = 0
            spd_txt = right.strip()
            return cnt, (None if spd_txt in ("—", "", "None") else spd_txt)

        def _sync(*_args: Any) -> None:
            if self._closed or self.stats_panel is None:
                return
            scenario_var = getattr(app, "scenario_var", None)
            scenario_id = str(scenario_var.get()) if scenario_var is not None else "S3"
            dash.set_value("subtitle", scenario_display_label(scenario_id))
            profile_var = getattr(app, "stat_profile_var", None)
            dash.set_value("profile_label", str(profile_var.get()) if profile_var is not None else "—")
            st = app.status_var.get().strip().lower()
            if self._active_run and "completed" in st:
                self._finish_level5("completed")
            elif self._active_run and st.startswith("error"):
                self._finish_level5("failed")
            if st.startswith("error"):
                dash.set_operational_state("ERROR")
            elif "starting" in st:
                dash.set_operational_state("STARTING")
            elif "running" in st:
                dash.set_operational_state("RUNNING")
            elif "paused" in st:
                dash.set_operational_state("PAUSED")
            elif "completed" in st:
                dash.set_operational_state("FINISHED")
            elif "stopped" in st or "stopping" in st:
                dash.set_operational_state("STOPPED")
            else:
                dash.set_operational_state("READY")

            snap = getattr(app, "_last_snapshot", None)

            # P2.6.1-S: bounded in-memory passenger series for the post-stop
            # Results charts (display-only capture; tracker semantics unchanged).
            _series = getattr(self, "_passenger_series", None)
            if _series is not None and snap is not None:
                _pax = getattr(snap, "passengers", None)
                if _pax is not None:
                    _t = float(snap.sim_time_s)
                    if not _series or _series[-1][0] != _t:
                        _series.append((
                            _t, _pax.waiting_pax, _pax.onboard_pax,
                            _pax.departed_total, _pax.completed_total,
                        ))
                        if len(_series) > 4000:
                            del _series[:1000]

            if snap is not None:
                dash.set_value("active_cars", str(int(snap.active_cars)))
                dash.set_value("active_buses", str(int(snap.active_buses)))

                # Stopped vehicles computed strictly from real snapshot vehicles
                if snap.vehicles:
                    stopped = sum(1 for v in snap.vehicles if float(v.speed_mps) < 0.3)
                    dash.set_value("stopped_vehicles", str(stopped))
                elif int(snap.active_cars) == 0 and int(snap.active_buses) == 0:
                    dash.set_value("stopped_vehicles", "0")
                else:
                    dash.set_value("stopped_vehicles", "—")

                # Instantaneous average car speed (never 0 when unavailable)
                car_spd = getattr(snap, "car_mean_speed_mps", None)
                dash.set_value("car_speed", f"{car_spd:.2f} m/s" if car_spd is not None else "—")

                # Instantaneous average bus speed across active snapshot buses
                bus_spds = [float(v.speed_mps) for v in snap.vehicles if getattr(v, "is_bus", False)]
                if bus_spds:
                    dash.set_value("bus_speed", f"{sum(bus_spds) / len(bus_spds):.2f} m/s")
                else:
                    weighted_sum = 0.0
                    weighted_cnt = 0
                    for cnt_b, spd_b in (getattr(snap, "bus_line_status", None) or {}).values():
                        if cnt_b > 0 and spd_b is not None:
                            weighted_sum += float(spd_b) * int(cnt_b)
                            weighted_cnt += int(cnt_b)
                    dash.set_value(
                        "bus_speed",
                        f"{weighted_sum / weighted_cnt:.2f} m/s" if weighted_cnt > 0 else "—",
                    )
            else:
                dash.set_value("active_cars", "—")
                dash.set_value("active_buses", "—")
                dash.set_value("stopped_vehicles", "—")
                dash.set_value("car_speed", "—")
                dash.set_value("bus_speed", "—")

            sim_t: float | None = float(snap.sim_time_s) if snap is not None else None
            for line, var, key in (
                ("B1", app.stat_b1_var, "b1"),
                ("B2", app.stat_b2_var, "b2"),
                ("B3", app.stat_b3_var, "b3"),
            ):
                cnt, spd_txt = _parse_bus_var(var.get())
                sched = bus_schedule.get(line, ())
                if cnt > 0:
                    # spd_txt is the line's instantaneous mean speed (e.g.
                    # "0.0 m/s" when its buses are stopped), not a journey average.
                    dash.set_value(key, f"{cnt} active · {spd_txt}" if spd_txt else f"{cnt} active · —")
                else:
                    # No active buses on this line: show the next scheduled
                    # departure from the route file, never an invented state.
                    next_dep = next(
                        (dep for dep in sched if sim_t is None or dep >= sim_t),
                        None,
                    )
                    dash.set_value(key, f"Next departure {int(next_dep)} s" if next_dep is not None else "—")

            dash.set_value("signal_status", self._format_live_signal_status(app, snap))
            pax_var = getattr(app, "passengers_var", None)
            pax_on = bool(pax_var.get()) if pax_var is not None else False
            self._sync_passenger_panel(
                dash,
                snap,
                passenger_mode_enabled=pax_on,
                sim_error=st.startswith("error"),
            )

        _sync()
        trace_vars = [
            app.status_var,
            app.stat_time_var,
            app.stat_active_var,
            app.scenario_var,
            app.stat_profile_var,
            app.stat_b1_var,
            app.stat_b2_var,
            app.stat_b3_var,
            app.stat_j2_var,
            app.stat_j14_var,
            app.stat_j5_var,
        ]
        if hasattr(app, "passengers_var"):
            trace_vars.append(app.passengers_var)
        for var in trace_vars:
            tid = var.trace_add("write", _sync)
            self._dash_traces.append((var, tid))

    def _on_profile_selected(self, event: Any = None) -> None:
        """Delegate profile change and synchronize profile-dependent supervisor labels."""
        if self.app is None:
            return
        self.app._on_profile_selected(event)
        prof = self.app.profile
        self.profile_id = prof.profile_id
        # Fix: SmartDistrict2DViewerApp._on_profile_selected() does not refresh
        # these three initial supervisor mode readouts when switching profiles.
        self.app.stat_j5_var.set("Adaptive" if prof.enable_j5_j10 else "Fixed-Time")
        self.app.stat_j10_var.set("Adaptive" if prof.enable_j5_j10 else "Fixed-Time")
        self.app.stat_j2_var.set("IDLE (rel=0, hold=0)" if prof.enable_j2 else "N/A (Unprotected)")
        # Keep the user-facing profile label and header summary in sync
        # (the viewer itself still works with the stable profile ID).
        display_var = getattr(self.app, "profile_display_var", None)
        if display_var is not None:
            display_var.set(profile_display_label(prof.profile_id))
        network = getattr(self.app, "network", None)
        if network is not None:
            self.app.header_summary_var.set(
                f"{profile_display_label(prof.profile_id)}  |  "
                f"{len(network.logical_junction_ids)} Junctions  |  "
                f"{len(network.logical_road_ids)} Roads  |  "
                f"{len(network.roundabouts)} Roundabouts  |  "
                f"{len(network.bus_stops)} Bus Stops"
            )

    # ── Lifecycle ────────────────────────────────────────────────────────
    @property
    def controller(self) -> Any:
        return getattr(self.app, "_controller", None) if self.app is not None else None

    @property
    def is_running(self) -> bool:
        return _controller_active(self.controller)

    @property
    def is_paused(self) -> bool:
        ctrl = self.controller
        return bool(ctrl is not None and getattr(ctrl, "is_paused", False))

    def start(self) -> bool:
        """Start a live run via the viewer, unless a previous run is still shutting down."""
        if self._closed or self.app is None:
            return False
        if self.is_running:
            return False
        self._cancel_job("_start_retry_job")
        if has_pending_shutdown():
            self.app.status_var.set("Waiting for previous SUMO run to shut down…")
            self.app.start_btn.config(state="disabled")
            self._start_retry_job = self.host.after(self.START_RETRY_MS, self.start)
            return False
        self.app.start_btn.config(state="normal")
        self._passenger_series = []
        pax_var = getattr(self.app, "passengers_var", None)
        pax_count_var = getattr(self.app, "passenger_count_var", None)
        passengers_enabled = bool(pax_var.get()) if pax_var is not None else self.enable_passengers
        if (
            passengers_enabled
            and self.passenger_route_xml is None
            and hasattr(self.app, "demand_rate_vars")
        ):
            # Prepare the seed before creating the run record so the exact
            # randomized demand seed is persisted with this run.
            prepare_seed = getattr(self.app, "prepare_passenger_demand_seed", None)
            if callable(prepare_seed):
                prepare_seed()
        configured_count = int(pax_count_var.get()) if pax_count_var is not None else self.passenger_count
        scenario_id = str(self.app.scenario_var.get())
        try:
            from sumo_passenger_demand import effective_passenger_profile as _effective_pax_profile
        except Exception:  # viewer dir not yet on path at import time
            def _effective_pax_profile(_scenario: str, _requested: str) -> str:
                return "fullday_pax" if _scenario == "F3" else _requested
        profile_id = str(getattr(getattr(self.app, "profile", None), "profile_id", self.profile_id))
        config = {
            "profile_id": profile_id,
            "scenario_id": scenario_id,
            "seed": self.initial_seed,
            "simulation_duration_s": self.end_s,
            "speed": str(self.app.speed_var.get()),
            "passengers_enabled": passengers_enabled,
            "configured_passenger_count": configured_count if passengers_enabled else None,
            "passenger_demand_count": configured_count if passengers_enabled and self.passenger_route_xml is None else None,
        }
        if passengers_enabled and hasattr(self.app, "demand_rate_vars"):
            _end_raw = float(self.app.demand_end_var.get())
            config["passenger_demand"] = {
                "mode": "continuous_v1",
                "seed": int(self.app.demand_seed_var.get()),
                "demand_start_s": float(self.app.demand_start_var.get()),
                "demand_end_s": None if _end_raw <= 0 else _end_raw,
                "rates_per_min": {
                    line: float(var.get())
                    for line, var in self.app.demand_rate_vars.items()
                },
                "profile": _effective_pax_profile(scenario_id, str(self.app.demand_profile_var.get() or "flat")),
                "respect_service_cutoffs": False,
            }
            # Generated total is unknown until generation at Start; it is
            # recorded from the generation metadata after launch (existing
            # _active_run replacement path), not guessed here.
            config["passenger_demand_count"] = None
        persistence_error: str | None = None
        try:
            if self._run_store is None:
                raise RuntimeError(self._run_store_error or "run store unavailable")
            rec = self._run_store.create_run(
                "level5",
                scenario_id=scenario_id,
                run_configuration=config,
                metadata={
                    "passenger_mode": "ON" if passengers_enabled else "OFF",
                    "configured_passenger_count": configured_count if passengers_enabled else None,
                },
                provenance={"engine": "SUMO/TraCI", "adapter": "Level5WorkspaceAdapter"},
            )
            self._active_run = _ActiveLevel5Run(
                run_id=rec.run_id,
                passengers_enabled=passengers_enabled,
                configured_passenger_count=configured_count if passengers_enabled else None,
                passenger_demand_count=config.get("passenger_demand_count"),
                run_configuration_json=json.dumps(config, sort_keys=True),
            )
        except Exception as exc:
            persistence_error = str(exc)
        try:
            self.app.start_simulation()
        except Exception as exc:
            self._finish_level5("failed", termination_reason="start_exception")
            self.app.status_var.set(f"Error: {exc}")
            return False
        if persistence_error:
            self.app.status_var.set(f"Run persistence failed; simulation started unsaved: {persistence_error}")
        elif self._active_run is not None and passengers_enabled:
            generated = getattr(self.app, "_generated_passenger_meta", None)
            if isinstance(generated, dict):
                self._active_run = replace(
                    self._active_run,
                    passenger_demand_count=generated.get("total_passengers", self._active_run.passenger_demand_count),
                    passenger_demand_json=json.dumps(generated, sort_keys=True),
                )
        status = str(self.app.status_var.get()).lower()
        if status.startswith("error"):
            self._finish_level5("failed")
        return True

    def toggle_pause(self) -> None:
        if self.app is not None:
            self.app.toggle_pause()

    def pause(self) -> None:
        if self.is_running and not self.is_paused:
            self.toggle_pause()

    def resume(self) -> None:
        if self.is_running and self.is_paused:
            self.toggle_pause()

    def stop(self) -> None:
        """Stop the live run without blocking the Tk event loop."""
        if self.app is None:
            return
        # Preserve a visible runtime failure across the stop path: the
        # viewer stop sets a generic "Stopped", which must not erase it.
        _err_status = str(self.app.status_var.get())
        _had_error = _err_status.strip().lower().startswith("error")
        ctrl = self.controller
        if _controller_active(ctrl):
            shutdown_controller_async(ctrl)
            self.app._controller = None
            self.app.stop_simulation()
            self.app._controller = ctrl
            self.app.status_var.set(_err_status if _had_error else "Stopping SUMO…")
            self._schedule_shutdown_watch()
        else:
            self.app.stop_simulation()
            if _had_error:
                self.app.status_var.set(_err_status)
            elif self._active_run:
                self._finish_level5("stopped")

    def reset_view(self) -> None:
        if self.app is not None:
            self.app.fit_network()

    def cleanup(self) -> None:
        """Cancel viewer callbacks, hand off any live run, and destroy the mount."""
        if self._closed:
            return
        self._closed = True
        for var, tid in self._dash_traces:
            try:
                var.trace_remove("write", tid)
            except tk.TclError:
                pass
        self._dash_traces.clear()
        self._cancel_job("_start_retry_job")
        self._cancel_job("_watch_job")
        app = self.app
        if app is not None:
            poll = getattr(app, "_poll_job", None)
            if poll is not None and self.host is not None:
                try:
                    self.host.after_cancel(poll)
                except tk.TclError:
                    pass
                app._poll_job = None
            for name in ("_cancel_view_redraw", "_cancel_camera_transform"):
                fn = getattr(app, name, None)
                if fn is not None:
                    try:
                        fn()
                    except tk.TclError:
                        pass
            ctrl = getattr(app, "_controller", None)
            app._controller = None
            run_context = self._active_run
            self._active_run = None
            if _controller_active(ctrl):
                shutdown_thread = shutdown_controller_async(ctrl)
                if run_context is not None:
                    threading.Thread(
                        target=self._finish_after_shutdown,
                        args=(shutdown_thread, ctrl, run_context),
                        name="level5-run-persist",
                        daemon=True,
                    ).start()
            elif run_context is not None:
                self._finalize_level5("stopped", run_context, controller=ctrl, termination_reason="workspace_closed")
        if self.host is not None:
            try:
                self.host.destroy()
            except tk.TclError:
                pass
        self.host = None
        self.app = None
        self.stats_panel = None

    # ── Internals ────────────────────────────────────────────────────────
    def _schedule_shutdown_watch(self) -> None:
        self._cancel_job("_watch_job")
        if self.host is not None:
            self._watch_job = self.host.after(self.SHUTDOWN_WATCH_MS, self._watch_shutdown)

    def _watch_shutdown(self) -> None:
        self._watch_job = None
        if self._closed or self.app is None:
            return
        if has_pending_shutdown():
            self._schedule_shutdown_watch()
            return
        ctrl = self.controller
        cleanup = getattr(ctrl, "last_cleanup", None) if ctrl is not None else None
        if str(self.app.status_var.get()).strip().lower().startswith("error"):
            # Preserve the visible runtime failure; the run record keeps its
            # existing terminal classification (failed stays failed).
            pass
        elif cleanup is not None and not getattr(cleanup, "terminated_verified", True):
            self.app.status_var.set("Stopped — SUMO cleanup not verified")
        else:
            self.app.status_var.set("Stopped")
        if self._active_run:
            self._finish_level5("stopped")

    def _finish_after_shutdown(
        self, shutdown_thread: threading.Thread, ctrl: Any, context: _ActiveLevel5Run
    ) -> None:
        shutdown_thread.join()
        self._finalize_level5("stopped", context, termination_reason="workspace_closed", controller=ctrl)

    def _finish_level5(
        self, status: str, *, termination_reason: str | None = None, controller: Any = None
    ) -> None:
        """Save one terminal Level 5 summary; duplicate callbacks are harmless.

        This is the ONLY path that invokes ``on_run_finished`` (post-stop
        Results navigation, P2.6.1-R): workspace-close finalisation goes
        through ``_finalize_level5`` directly and never triggers it.
        """
        context = self._active_run
        if context is None:
            return
        self._active_run = None
        self.last_finished_run_id = context.run_id
        self._finalize_level5(status, context, termination_reason=termination_reason, controller=controller)
        if status in ("completed", "stopped"):
            callback = getattr(self, "on_run_finished", None)
            if callback is not None:
                try:
                    callback(context.run_id, status)
                except Exception:
                    pass

    def _finalize_level5(
        self,
        status: str,
        context: _ActiveLevel5Run,
        *,
        termination_reason: str | None = None,
        controller: Any = None,
    ) -> None:
        """Finalize from the immutable selected-run snapshot, even after UI teardown."""
        run_id = context.run_id
        ctrl = controller if controller is not None else self.controller
        metrics_obj = getattr(ctrl, "run_metrics", None) if ctrl is not None else None
        metrics = dict(metrics_obj) if isinstance(metrics_obj, dict) else {}
        result = getattr(ctrl, "last_run_result", None) if ctrl is not None else None
        if result is not None:
            for key in ("sim_time_reached", "steps_executed", "run_elapsed_s"):
                value = getattr(result, key, None)
                if value is not None:
                    metrics[key] = value
        snap = getattr(self.app, "_last_snapshot", None) if self.app is not None else None
        if snap is None and ctrl is not None:
            get_snapshot = getattr(ctrl, "get_latest_snapshot", None)
            if callable(get_snapshot):
                try:
                    snap = get_snapshot()
                except Exception:
                    snap = None
        if snap is not None:
            for key in (
                "sim_time_s", "inserted_total", "arrived_total", "collisions_total",
                "teleports_total", "active_cars", "active_buses", "car_mean_speed_mps",
                "car_mean_wait_s",
            ):
                value = getattr(snap, key, None)
                if value is not None:
                    metrics[key] = value
        pax = getattr(ctrl, "last_passenger_summary", None) if ctrl is not None else None
        pax_data = asdict(pax) if pax is not None and is_dataclass(pax) else (dict(pax) if isinstance(pax, dict) else None)
        app = self.app
        run_config = json.loads(context.run_configuration_json)
        passengers_on = bool(run_config["passengers_enabled"])
        metadata: dict[str, Any] = {
            "passenger_mode": "ON" if passengers_on else "OFF",
            "configured_passenger_count": context.configured_passenger_count,
        }
        if context.passenger_demand_count is not None:
            metadata["passenger_demand_count"] = context.passenger_demand_count
        if pax_data is not None and passengers_on:
            metadata["passenger_summary"] = pax_data
        if context.passenger_demand_json is not None and passengers_on:
            metadata["passenger_demand"] = json.loads(context.passenger_demand_json)
        if termination_reason:
            metadata["termination_reason"] = termination_reason
        if ctrl is not None:
            cleanup = getattr(ctrl, "last_cleanup", None)
            if cleanup is not None:
                metadata["cleanup"] = asdict(cleanup) if is_dataclass(cleanup) else str(cleanup)
            run_dir = getattr(ctrl, "run_dir", None)
            if run_dir:
                metadata["run_directory"] = str(run_dir)
        if status == "completed":
            states = metric_states(metrics)
        else:
            states = {key: ("invalid_failed" if status == "failed" else "invalid_incomplete") for key in metrics}
        if not passengers_on:
            for key in ("passenger_query_overhead_s", "tracker_overhead_s", "peak_waiting_queue", "peak_bus_occupancy"):
                if key in states:
                    states[key] = "not_collected"
        if self._run_store is None:
            if app is not None and not self._closed:
                app.status_var.set(f"Run persistence failed: {self._run_store_error or 'run store unavailable'}")
            return
        try:
            self._run_store.finish_run(run_id, status, available_metrics=metrics, metric_status=states,
                                       metadata=metadata)  # type: ignore[arg-type]
        except Exception as exc:
            if app is not None and not self._closed:
                app.status_var.set(f"Run persistence failed: {exc}")

    def _cancel_job(self, attr: str) -> None:
        job = getattr(self, attr)
        if job is not None and self.host is not None:
            try:
                self.host.after_cancel(job)
            except tk.TclError:
                pass
        setattr(self, attr, None)


__all__ = [
    "EmbeddedViewerHost",
    "Level5WorkspaceAdapter",
    "has_pending_shutdown",
    "pending_shutdowns",
    "shutdown_controller_async",
    "wait_for_pending_shutdowns",
]
