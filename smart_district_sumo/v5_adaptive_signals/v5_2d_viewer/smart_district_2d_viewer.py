"""Isolated 2D Smart District SUMO Network Viewer (V5-VISUAL-02 + V5-VISUAL-03).

Displays the cached static Smart District SUMO network and streams live
vehicle positions, headings, bus identities, traffic-light states, and
J14 hybrid supervisor states from supervised SUMO/TraCI.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import secrets
import sys
from typing import Any

try:
    import tkinter as tk
    from tkinter import ttk
except ModuleNotFoundError:  # pragma: no cover
    tk = None  # type: ignore[assignment]
    ttk = None  # type: ignore[assignment]

VIEWER_DIR = Path(__file__).resolve().parent
V5_ROOT = VIEWER_DIR.parent
PROJECT_ROOT = V5_ROOT.parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(VIEWER_DIR) not in sys.path:
    sys.path.insert(0, str(VIEWER_DIR))

from visualization.urban_model import ViewportTransform  # noqa: E402
from platform_shell.level5_terminology import (
    scenario_display_label,
    scenario_id_from_display,
)  # noqa: E402
from platform_shell.tooltips import attach_tooltip  # noqa: E402

from network_profiles import (  # noqa: E402
    DEFAULT_PROFILE_ID,
    NETWORK_PROFILES,
    get_network_profile,
)
from sumo_live_worker import (  # noqa: E402
    RUN_OUTPUTS_ROOT,
    SCENARIO_FILES,
    SPEED_STEP_DELAYS_S,
    LiveSimulationSnapshot,
    SumoLiveController,
    bus_routes_path_for_scenario,
    validate_passenger_route_xml,
)
from sumo_network_parser import SmartDistrictNetwork, parse_smart_district_network  # noqa: E402
from sumo_viewer_clock import (  # noqa: E402
    ENV_ICON_COLORS as _ENV_ICON_COLORS,
    environment_state as _clock_environment_state,
    environment_text as _clock_environment_text,
    virtual_clock_text as _clock_virtual_clock_text,
)
from sumo_network_renderer import SumoNetworkRenderer, VIEWER_PALETTE  # noqa: E402
from sumo_passenger_demand import (  # noqa: E402
    DEFAULT_PASSENGER_COUNT,
    ContinuousDemandConfig,
    effective_passenger_profile,
    generate_continuous_passenger_route_xml,
    generate_passenger_route_xml,
)


_DEFAULT_PROF = get_network_profile(DEFAULT_PROFILE_ID)
DEFAULT_NET_XML = _DEFAULT_PROF.net_xml
DEFAULT_STOPS_XML = _DEFAULT_PROF.stops_xml

UI_BG = "#0f172a"
BAR_BG = "#1e293b"
TOOLBAR_BG = "#0f172a"
FG_PRIMARY = "#f8fafc"
FG_MUTED = "#94a3b8"


class SmartDistrict2DViewerApp:
    """Tkinter application displaying the static network and live SUMO traffic."""

    def __init__(
        self,
        root: Any,
        network: SmartDistrictNetwork,
        *,
        profile_id: str = DEFAULT_PROFILE_ID,
        initial_scenario: str = "S3",
        initial_seed: int = 42,
        initial_speed: str = "2x",
        end_s: int = 7200,
        enable_passengers: bool = False,
        passenger_count: int = DEFAULT_PASSENGER_COUNT,
        passenger_route_xml: Path | None = None,
        demand_config: ContinuousDemandConfig | None = None,
    ) -> None:
        self.root = root
        self.network = network
        # Locked to Smart Signals (j2_accepted_v5): the profile_id argument is
        # retained for API compatibility but no longer selectable in the UI.
        self.profile = get_network_profile(DEFAULT_PROFILE_ID)
        self.initial_seed = int(initial_seed)
        self.end_s = int(end_s)
        self._passenger_route_xml: Path | None = Path(passenger_route_xml) if passenger_route_xml is not None else None
        self._demand_config: ContinuousDemandConfig = demand_config or ContinuousDemandConfig(
            seed=self.initial_seed
        )
        self._generated_passenger_meta: dict[str, Any] | None = None

        self.root.title(f"Smart District — Level 5 Traffic Viewer ({self.profile.profile_id})")
        self.root.geometry("1500x880")
        self.root.minsize(1140, 660)
        self.root.configure(bg=UI_BG)

        self.camera = ViewportTransform(
            world_min_x=network.world_min_x,
            world_max_x=network.world_max_x,
            world_min_y=network.world_min_y,
            world_max_y=network.world_max_y,
            canvas_width=1140.0,
            canvas_height=690.0,
        )
        self.camera.min_zoom = 0.85
        self.camera.max_zoom = 20.0

        self.profile_var = tk.StringVar(value=self.profile.profile_id)
        self.scenario_var = tk.StringVar(value=initial_scenario if initial_scenario in SCENARIO_FILES else "S3")
        self.scenario_display_var = tk.StringVar(
            value=scenario_display_label(self.scenario_var.get())
        )
        self.speed_var = tk.StringVar(value=initial_speed if initial_speed in SPEED_STEP_DELAYS_S else "2x")
        self.zoom_var = tk.StringVar(value="1.00x")
        self.cursor_var = tk.StringVar(value="SUMO: (---, ---)")
        self.sim_time_var = tk.StringVar(value="t = 0.0 s")
        self.counts_var = tk.StringVar(value="Cars: 0  |  Buses: 0")
        self.j14_var = tk.StringVar(value="J14 FSM: IDLE")
        self.status_var = tk.StringVar(value="Ready")

        # Live Statistics Panel variables
        self.stat_profile_var = tk.StringVar(value=self.profile.label)
        self.stat_time_var = tk.StringVar(value="0.0 s")
        self.clock_var = tk.StringVar(value="06:00 AM")
        self.clock_env_var = tk.StringVar(value="\u2600 Day")
        self.clock_icon_var = tk.StringVar(value="\u2600")
        self.clock_env_label_var = tk.StringVar(value="Day")
        self._env_icon_label: Any = None
        self.stat_throughput_var = tk.StringVar(value="0 / 0")
        self.stat_active_var = tk.StringVar(value="0 / 0")
        self.stat_safety_var = tk.StringVar(value="0 / 0")
        self.stat_speed_var = tk.StringVar(value="— m/s")
        self.stat_wait_var = tk.StringVar(value="— s")
        self.stat_b1_var = tk.StringVar(value="0 | —")
        self.stat_b2_var = tk.StringVar(value="0 | —")
        self.stat_b3_var = tk.StringVar(value="0 | —")
        self.stat_j2_var = tk.StringVar(value="IDLE (rel=0, hold=0)")
        self.stat_j14_var = tk.StringVar(value="IDLE (hold=0, blk=0)")
        self.stat_j5_var = tk.StringVar(value="Adaptive" if self.profile.enable_j5_j10 else "Fixed-Time")
        self.stat_j10_var = tk.StringVar(value="Adaptive" if self.profile.enable_j5_j10 else "Fixed-Time")

        self.labels_var = tk.BooleanVar(value=True)
        self.station_names_var = tk.BooleanVar(value=True)
        self.arrows_var = tk.BooleanVar(value=True)
        self.internal_var = tk.BooleanVar(value=True)
        self.env_var = tk.BooleanVar(value=True)
        # Passenger demand is part of every live run; the UI no longer offers
        # a passenger-off mode.
        self.passengers_var = tk.BooleanVar(value=True)
        self.passenger_count_var = tk.IntVar(value=int(passenger_count))
        self.passengers_chk: Any = None
        # Continuous-demand controls (P2.5.29): bound by the unified
        # adapter chrome; read at Start into a ContinuousDemandConfig.
        _dc = self._demand_config
        self.demand_start_var = tk.DoubleVar(value=float(_dc.demand_start_s))
        self.demand_end_var = tk.DoubleVar(
            value=float(_dc.demand_end_s) if _dc.demand_end_s is not None else 0.0
        )
        self.demand_seed_var = tk.IntVar(value=int(_dc.seed))
        self._prepared_passenger_demand_seed: int | None = None
        self._last_passenger_demand_seed: int | None = None
        self.demand_profile_var = tk.StringVar(value=str(_dc.profile))
        self.demand_rate_vars: dict[str, tk.DoubleVar] = {
            line: tk.DoubleVar(value=float(_dc.rates_per_min.get(line, 0.0)))
            for line in ("B1", "B2", "B3")
        }

        self._drag_last: tuple[float, float] | None = None
        self._user_adjusted_view: bool = False
        self._controller: SumoLiveController | None = None
        self._last_rendered_t: float = -1.0
        self._last_snapshot: LiveSimulationSnapshot | None = None
        self._poll_job: str | None = None
        self._view_redraw_job: str | None = None
        self._view_redraw_delay_ms = 90
        self._camera_transform_job: str | None = None
        self._camera_transform_delay_ms = 33
        self._deferred_dynamic_job: str | None = None
        self._camera_transform_state: tuple[float, float, float, float, float] | None = None

        self._build_ui()
        self.renderer = SumoNetworkRenderer(self.canvas, self.network, self.camera)
        self.renderer.prepare_dynamic_layer()
        self._camera_transform_state = self._camera_view_state()
        self.fit_network()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self) -> None:
        # Row 1: Header
        header = tk.Frame(self.root, bg=BAR_BG, height=42)
        header.pack(fill="x")
        header.pack_propagate(False)

        tk.Label(
            header,
            text="Smart District — 2D Live SUMO Viewer",
            bg=BAR_BG,
            fg=FG_PRIMARY,
            font=("Segoe UI", 12, "bold"),
            padx=14,
        ).pack(side="left", fill="y")

        self.header_summary_var = tk.StringVar(
            value=(
                f"{self.profile.profile_id}  |  "
                f"{len(self.network.logical_junction_ids)} Junctions  |  "
                f"{len(self.network.logical_road_ids)} Roads  |  "
                f"{len(self.network.roundabouts)} Roundabouts  |  "
                f"{len(self.network.bus_stops)} Bus Stops"
            )
        )
        # No header summary pill: header_summary_var is maintained for
        # compatibility but bound to no widget.

        # Row 2: Live Playback & Camera Toolbar
        toolbar = tk.Frame(self.root, bg=TOOLBAR_BG, padx=12, pady=6)
        toolbar.pack(fill="x")

        # No network selector: locked to Smart Signals (see __init__).
        # profile_combo stays None; enable/disable sites guard for None.
        self.profile_combo = None

        # No scenario selector: the scenario arrives via initial_scenario
        # (Scenario Center in the shell; --scenario for standalone CLI).
        # scenario_combo stays None; enable/disable sites guard for None.
        self.scenario_combo = None

        self.start_btn = tk.Button(
            toolbar,
            text="Start",
            command=self.start_simulation,
            bg="#10b981",
            fg="white",
            activebackground="#059669",
            activeforeground="white",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=2,
            cursor="hand2",
        )
        self.start_btn.pack(side="left", padx=2)

        self.pause_btn = tk.Button(
            toolbar,
            text="Pause",
            command=self.toggle_pause,
            bg="#0ea5e9",
            fg="white",
            activebackground="#0284c7",
            activeforeground="white",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=2,
            state="disabled",
            cursor="hand2",
        )
        self.pause_btn.pack(side="left", padx=2)

        self.stop_btn = tk.Button(
            toolbar,
            text="Stop",
            command=self.stop_simulation,
            bg="#ef4444",
            fg="white",
            activebackground="#dc2626",
            activeforeground="white",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=2,
            state="disabled",
            cursor="hand2",
        )
        self.stop_btn.pack(side="left", padx=(2, 10))

        pacing_label = tk.Label(toolbar, text="Simulation Pacing:", bg=TOOLBAR_BG, fg=FG_MUTED, font=("Segoe UI", 9, "bold"))
        pacing_label.pack(
            side="left", padx=(0, 4)
        )
        attach_tooltip(
            pacing_label,
            "Controls the delay between simulation steps; does not change the simulated step size.",
        )
        self.speed_combo = ttk.Combobox(
            toolbar,
            textvariable=self.speed_var,
            state="readonly",
            values=list(SPEED_STEP_DELAYS_S.keys()),
            width=5,
        )
        self.speed_combo.pack(side="left", padx=(0, 12))
        self.speed_combo.bind("<<ComboboxSelected>>", self._on_speed_changed)

        chk_cfg = dict(
            bg=TOOLBAR_BG,
            fg=FG_PRIMARY,
            selectcolor=BAR_BG,
            activebackground=TOOLBAR_BG,
            activeforeground=FG_PRIMARY,
            font=("Segoe UI", 8),
            cursor="hand2",
        )
        tk.Checkbutton(toolbar, text="Labels", variable=self.labels_var, command=self._on_layer_toggle, **chk_cfg).pack(
            side="left", padx=(0, 6)
        )
        tk.Checkbutton(toolbar, text="Station Names", variable=self.station_names_var, command=self._on_layer_toggle, **chk_cfg).pack(
            side="left", padx=(0, 6)
        )
        tk.Checkbutton(toolbar, text="Arrows", variable=self.arrows_var, command=self._on_layer_toggle, **chk_cfg).pack(
            side="left", padx=(0, 6)
        )
        tk.Checkbutton(
            toolbar, text="Internal", variable=self.internal_var, command=self._on_layer_toggle, **chk_cfg
        ).pack(side="left", padx=(0, 6))
        tk.Checkbutton(
            toolbar, text="Urban Env", variable=self.env_var, command=self._on_layer_toggle, **chk_cfg
        ).pack(side="left", padx=(0, 10))

        cam_frame = tk.Frame(toolbar, bg=TOOLBAR_BG)
        cam_frame.pack(side="right")
        btn_cfg = dict(
            bg="#334155",
            fg=FG_PRIMARY,
            activebackground="#475569",
            activeforeground="white",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=7,
            pady=2,
            cursor="hand2",
        )
        tk.Button(cam_frame, text="◀", command=lambda: self._pan_step(140, 0), **btn_cfg).pack(side="left", padx=2)
        tk.Button(cam_frame, text="▶", command=lambda: self._pan_step(-140, 0), **btn_cfg).pack(side="left", padx=2)
        tk.Button(cam_frame, text="▲", command=lambda: self._pan_step(0, 140), **btn_cfg).pack(side="left", padx=2)
        tk.Button(cam_frame, text="▼", command=lambda: self._pan_step(0, -140), **btn_cfg).pack(side="left", padx=2)
        tk.Button(cam_frame, text="−", command=lambda: self._zoom_step(1 / 1.25), **btn_cfg).pack(side="left", padx=2)
        tk.Label(cam_frame, textvariable=self.zoom_var, bg=TOOLBAR_BG, fg=FG_MUTED, font=("Consolas", 9), width=6).pack(
            side="left"
        )
        tk.Button(cam_frame, text="+", command=lambda: self._zoom_step(1.25), **btn_cfg).pack(side="left", padx=2)
        tk.Button(cam_frame, text="Fit", command=self.fit_network, **btn_cfg).pack(side="left", padx=(6, 2))
        tk.Button(cam_frame, text="Reset", command=self.fit_network, **btn_cfg).pack(side="left", padx=(2, 0))

        # Row 3: Dominant Top-Down 2D Canvas + Integrated Live Statistics Panel
        main_area = tk.Frame(self.root, bg=UI_BG)
        main_area.pack(fill="both", expand=True)

        canvas_wrap = tk.Frame(main_area, bg=UI_BG, padx=8, pady=4)
        canvas_wrap.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(canvas_wrap, bg=VIEWER_PALETTE["ground"], highlightthickness=0, cursor="fleur")
        self.canvas.pack(fill="both", expand=True)

        self.stats_panel = tk.Frame(
            main_area,
            bg=BAR_BG,
            width=285,
            highlightbackground="#334155",
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        self.stats_panel.pack(side="right", fill="y", padx=(0, 8), pady=4)
        self.stats_panel.pack_propagate(False)
        self._build_live_stats_panel(self.stats_panel)

        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<ButtonPress-1>", self._on_drag_start)
        self.canvas.bind("<B1-Motion>", self._on_drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_drag_end)
        self.canvas.bind("<Motion>", self._on_mouse_move)
        self.canvas.bind("<MouseWheel>", self._on_mouse_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._zoom_at(1.2, e.x, e.y))
        self.canvas.bind("<Button-5>", lambda e: self._zoom_at(1 / 1.2, e.x, e.y))

        # Row 4: Live Telemetry & Legend Bar
        footer = tk.Frame(self.root, bg=BAR_BG, padx=12, pady=8)
        footer.pack(fill="x")

        tk.Label(footer, textvariable=self.sim_time_var, bg=BAR_BG, fg="#f8fafc", font=("Consolas", 10, "bold")).pack(
            side="left", padx=(0, 14)
        )
        tk.Label(footer, textvariable=self.clock_var, bg=BAR_BG, fg="#fbbf24", font=("Consolas", 10, "bold")).pack(
            side="left", padx=(0, 6)
        )
        self._env_icon_label = tk.Label(
            footer, textvariable=self.clock_icon_var, bg=BAR_BG, fg="#FFD54A",
            font=("Segoe UI", 10, "bold"),
        )
        self._env_icon_label.pack(side="left", padx=(0, 3))
        tk.Label(footer, textvariable=self.clock_env_label_var, bg=BAR_BG, fg="#FFFFFF", font=("Segoe UI", 10, "bold")).pack(
            side="left", padx=(0, 14)
        )
        tk.Label(footer, textvariable=self.counts_var, bg=BAR_BG, fg="#e2e8f0", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(0, 14)
        )
        tk.Label(footer, textvariable=self.j14_var, bg=BAR_BG, fg="#38bdf8", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(0, 14)
        )
        tk.Label(footer, textvariable=self.cursor_var, bg=BAR_BG, fg=FG_MUTED, font=("Consolas", 8)).pack(
            side="left", padx=(0, 12)
        )
        tk.Label(footer, textvariable=self.status_var, bg=BAR_BG, fg="#22c55e", font=("Segoe UI", 9, "bold")).pack(
            side="right"
        )

    # ── Live SUMO Playback Controls ───────────────────────────────────────────

    def _on_scenario_selected(self, _event: Any = None) -> None:
        """Keep the user-facing scenario name separate from the worker ID."""
        self.scenario_var.set(scenario_id_from_display(self.scenario_display_var.get(), self.scenario_var.get()))

    def prepare_passenger_demand_seed(self) -> int:
        """Choose a fresh, recordable seed for the next generated passenger cohort."""
        seed = secrets.randbelow(2_147_483_648)
        while seed == self._last_passenger_demand_seed:
            seed = secrets.randbelow(2_147_483_648)
        self._last_passenger_demand_seed = seed
        self._prepared_passenger_demand_seed = seed
        self.demand_seed_var.set(seed)
        return seed

    def start_simulation(self) -> None:
        if self._controller is not None and self._controller.is_running:
            return

        self._last_rendered_t = -1.0
        self._last_snapshot = None
        self._set_clock_displays(0.0)
        self._generated_passenger_meta = None
        self.renderer.clear_dynamic_layer()

        pax_enabled = bool(self.passengers_var.get())
        scenario = self.scenario_var.get()
        if pax_enabled:
            try:
                if self._passenger_route_xml is not None:
                    pax_xml = validate_passenger_route_xml(self._passenger_route_xml)
                    run_dir = None
                else:
                    if self._prepared_passenger_demand_seed is None:
                        self.prepare_passenger_demand_seed()
                    demand_seed = self._prepared_passenger_demand_seed
                    self._prepared_passenger_demand_seed = None
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                    run_dir = RUN_OUTPUTS_ROOT / f"{self.profile.profile_id}_{scenario}_seed{self.initial_seed}_{ts}"
                    _dc = self._demand_config
                    _end_raw = float(self.demand_end_var.get())
                    continuous_config = ContinuousDemandConfig(
                        enabled=True,
                        seed=int(demand_seed),
                        demand_start_s=float(self.demand_start_var.get()),
                        demand_end_s=(None if _end_raw <= 0 else _end_raw),
                        rates_per_min={
                            line: float(var.get())
                            for line, var in self.demand_rate_vars.items()
                        },
                        profile=effective_passenger_profile(
                            scenario, str(self.demand_profile_var.get() or "flat")
                        ),
                        respect_service_cutoffs=False,
                        stop_weights=_dc.stop_weights,
                        walk_allowance_s=_dc.walk_allowance_s,
                        estimation_margin_s=_dc.estimation_margin_s,
                        estimate_factor_hi=_dc.estimate_factor_hi,
                        max_passengers=_dc.max_passengers,
                    )
                    self._active_demand_config = continuous_config
                    pax_xml, self._generated_passenger_meta = (
                        generate_continuous_passenger_route_xml(
                            self.profile,
                            output_path=run_dir / "passengers_demand.rou.xml",
                            config=continuous_config,
                            simulation_end_s=self.end_s,
                            scenario=scenario,
                            bus_routes_xml=bus_routes_path_for_scenario(scenario),
                        )
                    )
                ctrl = SumoLiveController(
                    profile_id=self.profile.profile_id,
                    scenario=scenario,
                    seed=self.initial_seed,
                    end_s=self.end_s,
                    speed_label=self.speed_var.get(),
                    run_dir=run_dir,
                    enable_passengers=True,
                    passenger_route_xml=pax_xml,
                )
                ctrl.start()
            except Exception as exc:
                self._controller = None
                self.status_var.set(f"Error: {exc}")
                return
        else:
            ctrl = SumoLiveController(
                profile_id=self.profile.profile_id,
                scenario=scenario,
                seed=self.initial_seed,
                end_s=self.end_s,
                speed_label=self.speed_var.get(),
                enable_passengers=False,
                passenger_route_xml=None,
            )
            ctrl.start()

        self._controller = ctrl
        self.start_btn.config(state="disabled")
        if self.profile_combo is not None:
            self.profile_combo.config(state="disabled")
        if self.scenario_combo is not None:
            self.scenario_combo.config(state="disabled")
        if self.passengers_chk is not None:
            self.passengers_chk.config(state="disabled")
        self.pause_btn.config(state="normal", text="Pause")
        self.stop_btn.config(state="normal")
        self.status_var.set("Starting SUMO...")
        self._schedule_poll()

    def toggle_pause(self) -> None:
        if self._controller is None or not self._controller.is_running:
            return
        if self._controller.is_paused:
            self._controller.resume()
            self.pause_btn.config(text="Pause")
            self.status_var.set("Running")
        else:
            self._controller.pause()
            self.pause_btn.config(text="Resume")
            self.status_var.set("Paused")

    def stop_simulation(self) -> None:
        if self._poll_job is not None:
            self.root.after_cancel(self._poll_job)
            self._poll_job = None
        if self._controller is not None:
            self._controller.stop()
        self._last_snapshot = None
        self.start_btn.config(state="normal")
        if self.profile_combo is not None:
            self.profile_combo.config(state="readonly")
        if self.scenario_combo is not None:
            self.scenario_combo.config(state="readonly")
        if self.passengers_chk is not None:
            self.passengers_chk.config(state="normal")
        self.pause_btn.config(state="disabled", text="Pause")
        self.stop_btn.config(state="disabled")
        self.status_var.set("Stopped")

    def _on_speed_changed(self, _event: Any = None) -> None:
        if self._controller is not None:
            self._controller.set_speed_label(self.speed_var.get())

    def _schedule_poll(self) -> None:
        self._poll_job = self.root.after(40, self._poll_live_frame)

    def _poll_live_frame(self) -> None:
        ctrl = self._controller
        if ctrl is None:
            return

        snap = ctrl.get_latest_snapshot()
        if snap is not None and (
            snap.sim_time_s != self._last_rendered_t or snap.finished or snap.error_msg is not None
        ):
            self._last_rendered_t = snap.sim_time_s
            self._last_snapshot = snap
            if self._interaction_active() and not snap.finished and snap.error_msg is None:
                # Perf: don't redraw dynamic items mid pan/zoom (thread
                # contention + double-transform); render buffered latest
                # once interaction settles (see _schedule_deferred_dynamic).
                self._schedule_deferred_dynamic()
            else:
                self._apply_snapshot(snap)

        if snap is not None and snap.finished:
            self.start_btn.config(state="normal")
            if self.profile_combo is not None:
                self.profile_combo.config(state="readonly")
            if self.scenario_combo is not None:
                self.scenario_combo.config(state="readonly")
            if self.passengers_chk is not None:
                self.passengers_chk.config(state="normal")
            self.pause_btn.config(state="disabled", text="Pause")
            self.stop_btn.config(state="disabled")
            self._poll_job = None
            return

        if ctrl.is_running:
            self._schedule_poll()
        else:
            self._poll_job = None

    def _interaction_active(self) -> bool:
        return self._drag_last is not None or self._view_redraw_job is not None

    def _cancel_deferred_dynamic(self) -> None:
        if self._deferred_dynamic_job is not None:
            try:
                self.root.after_cancel(self._deferred_dynamic_job)
            except tk.TclError:
                pass
            self._deferred_dynamic_job = None

    def _schedule_deferred_dynamic(self) -> None:
        self._cancel_deferred_dynamic()
        self._deferred_dynamic_job = self.root.after(50, self._render_deferred_dynamic)

    def _render_deferred_dynamic(self) -> None:
        self._deferred_dynamic_job = None
        if self._interaction_active():
            self._schedule_deferred_dynamic()
            return
        if self._last_snapshot is not None:
            self._apply_snapshot(self._last_snapshot)

    def _build_live_stats_panel(self, parent: Any) -> None:
        tk.Label(
            parent,
            text="Live Statistics",
            bg=BAR_BG,
            fg=FG_PRIMARY,
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 2))
        tk.Label(
            parent,
            textvariable=self.stat_profile_var,
            bg=BAR_BG,
            fg="#38bdf8",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
            wraplength=255,
            justify="left",
        ).pack(fill="x", pady=(0, 8))

        def _section(title: str) -> None:
            tk.Label(
                parent,
                text=title,
                bg=BAR_BG,
                fg="#94a3b8",
                font=("Segoe UI", 8, "bold"),
                anchor="w",
            ).pack(fill="x", pady=(6, 2))

        def _row(label: str, var: Any, val_fg: str = FG_PRIMARY) -> None:
            row = tk.Frame(parent, bg=BAR_BG)
            row.pack(fill="x", pady=1)
            tk.Label(row, text=label, bg=BAR_BG, fg=FG_MUTED, font=("Segoe UI", 8), anchor="w").pack(side="left")
            tk.Label(row, textvariable=var, bg=BAR_BG, fg=val_fg, font=("Consolas", 8, "bold"), anchor="e").pack(
                side="right"
            )

        _section("Simulation and Traffic")
        _row("Simulation Time", self.stat_time_var)
        _row("Virtual Time", self.clock_var, "#fbbf24")
        _row("Vehicles Inserted / Arrived", self.stat_throughput_var)
        _row("Cars / Buses in Network", self.stat_active_var)
        _row("Collisions / Teleports", self.stat_safety_var, "#22c55e")

        _section("Traffic Performance")
        _row("Average Car Speed (m/s)", self.stat_speed_var)
        _row("Average Car Waiting Time (s)", self.stat_wait_var)

        _section("Bus Lines (Active Buses | Speed)")
        _row("Bus Line B1", self.stat_b1_var, "#f59e0b")
        _row("Bus Line B2", self.stat_b2_var, "#06b6d4")
        _row("Bus Line B3", self.stat_b3_var, "#d946ef")

        _section("Signal Controllers")
        _row("J2 Clearance Supervisor", self.stat_j2_var, "#38bdf8")
        _row("J14 Clearance Supervisor", self.stat_j14_var, "#38bdf8")
        _row("J5 Signal Control", self.stat_j5_var, "#a7f3d0")
        _row("J10 Signal Control", self.stat_j10_var, "#a7f3d0")

    def _on_profile_selected(self, _event: Any = None) -> None:
        if self._controller is not None and self._controller.is_running:
            return
        prof = get_network_profile(self.profile_var.get())
        self.profile = prof
        self.network = parse_smart_district_network(prof.net_xml, prof.stops_xml)
        self.camera.world_min_x = self.network.world_min_x
        self.camera.world_max_x = self.network.world_max_x
        self.camera.world_min_y = self.network.world_min_y
        self.camera.world_max_y = self.network.world_max_y
        self.renderer.network = self.network
        self.stat_profile_var.set(prof.label)
        self.header_summary_var.set(
            f"{prof.profile_id}  |  "
            f"{len(self.network.logical_junction_ids)} Junctions  |  "
            f"{len(self.network.logical_road_ids)} Roads  |  "
            f"{len(self.network.roundabouts)} Roundabouts  |  "
            f"{len(self.network.bus_stops)} Bus Stops"
        )
        self.fit_network()

    def _virtual_clock_text(self, sim_time_s: float) -> str:
        """Map simulation seconds onto the virtual day 06:00–22:00.

        Display-only compressed clock: sim 0 → 06:00, sim end_s → 22:00,
        linear in sim_time_s (simulation semantics and recorded sim seconds
        are unchanged). Pause freezes sim_time_s, so the clock freezes too.
        Delegates to the framework-independent sumo_viewer_clock helper.
        """
        return _clock_virtual_clock_text(sim_time_s, float(self.end_s))

    # Environment icon glyphs and their natural colours (text stays white).
    ENV_ICON_COLORS = _ENV_ICON_COLORS

    def _environment_state(self, sim_time_s: float) -> tuple[str, str, str]:
        """(icon glyph, word, icon colour) from the same virtual clock
        fraction as the palette (06:00–<17:00 Day, 17:00–<19:30 Sunset,
        then Night). Delegates to sumo_viewer_clock."""
        return _clock_environment_state(sim_time_s, float(self.end_s))

    def _environment_text(self, sim_time_s: float) -> str:
        return _clock_environment_text(sim_time_s, float(self.end_s))

    def _set_clock_displays(self, sim_time_s: float) -> None:
        """Update clock + environment icon/label together from one snapshot
        time (pause freezes sim_time_s, so all three stay synchronized).
        The icon takes its natural state colour; the word stays white."""
        self.clock_var.set(self._virtual_clock_text(sim_time_s))
        glyph, word, color = self._environment_state(sim_time_s)
        self.clock_env_var.set(f"{glyph} {word}")
        self.clock_icon_var.set(glyph)
        self.clock_env_label_var.set(word)
        if self._env_icon_label is not None:
            try:
                self._env_icon_label.configure(fg=color)
            except tk.TclError:
                pass

    def _apply_snapshot(self, snap: LiveSimulationSnapshot) -> None:
        self.sim_time_var.set(f"t = {snap.sim_time_s:.1f} s")
        self._set_clock_displays(snap.sim_time_s)
        # Day/sunset/night palette: redraw the static scene only when the
        # renderer's environment bucket actually changes (not per step).
        if self.renderer.set_virtual_time(snap.sim_time_s, self.end_s):
            self.redraw_static(redraw_dynamic=False)
        self.counts_var.set(f"Cars: {snap.active_cars}  |  Buses: {snap.active_buses}")
        self.j14_var.set(f"J14 FSM: {snap.j14_fsm_state}")
        self.status_var.set(snap.status_text if snap.error_msg is None else f"Error: {snap.error_msg[:60]}")

        self.stat_time_var.set(f"{snap.sim_time_s:.1f} s")
        self.stat_throughput_var.set(f"{snap.inserted_total} / {snap.arrived_total}")
        self.stat_active_var.set(f"{snap.active_cars} / {snap.active_buses}")
        self.stat_safety_var.set(f"{snap.collisions_total} / {snap.teleports_total}")
        self.stat_speed_var.set(f"{snap.car_mean_speed_mps:.2f} m/s" if snap.car_mean_speed_mps is not None else "— m/s")
        self.stat_wait_var.set(f"{snap.car_mean_wait_s:.2f} s" if snap.car_mean_wait_s is not None else "— s")

        def _fmt_bus(line: str) -> str:
            cnt, spd = snap.bus_line_status.get(line, (0, None))
            return f"{cnt} | {spd:.1f} m/s" if spd is not None else f"{cnt} | —"

        self.stat_b1_var.set(_fmt_bus("B1"))
        self.stat_b2_var.set(_fmt_bus("B2"))
        self.stat_b3_var.set(_fmt_bus("B3"))
        self.stat_j2_var.set(
            f"{snap.j2_fsm_state.replace('S0_NORMAL_CYCLE', 'NORMAL')} (r={snap.j2_clean_releases}, h={snap.j2_holds_triggered})"
            if snap.j2_fsm_state != "N/A"
            else "N/A (Unprotected)"
        )
        self.stat_j14_var.set(
            f"{snap.j14_fsm_state.replace('S0_NORMAL_CYCLE', 'NORMAL')} (h={snap.j14_holds_triggered}, b={snap.j14_unsafe_blocked})"
        )
        self.stat_j5_var.set(snap.j5_mode)
        self.stat_j10_var.set(snap.j10_mode)
        self.renderer.render_dynamic_frame(snap)

    def on_close(self) -> None:
        self._cancel_view_redraw()
        self._cancel_camera_transform()
        self._cancel_deferred_dynamic()
        self.stop_simulation()
        self.root.destroy()

    # ── Static Layer & Camera ─────────────────────────────────────────────────

    def _cancel_view_redraw(self) -> bool:
        had_pending = self._view_redraw_job is not None
        if had_pending:
            try:
                self.root.after_cancel(self._view_redraw_job)
            except tk.TclError:
                pass
            self._view_redraw_job = None
        return had_pending

    def _camera_view_state(self) -> tuple[float, float, float, float, float]:
        return (
            float(self.camera.canvas_width),
            float(self.camera.canvas_height),
            float(self.camera.scale),
            float(self.camera.pan_x),
            float(self.camera.pan_y),
        )

    def _cancel_camera_transform(self) -> bool:
        had_pending = self._camera_transform_job is not None
        if had_pending:
            try:
                self.root.after_cancel(self._camera_transform_job)
            except tk.TclError:
                pass
            self._camera_transform_job = None
        return had_pending

    def _schedule_camera_transform(self) -> None:
        if self._camera_transform_job is None:
            self._camera_transform_job = self.root.after(
                self._camera_transform_delay_ms, self._flush_camera_transform
            )

    def _flush_camera_transform(self) -> None:
        self._camera_transform_job = None
        previous = self._camera_transform_state
        current = self._camera_view_state()
        if previous is None:
            self._camera_transform_state = current
            return

        old_width, old_height, old_scale, old_pan_x, old_pan_y = previous
        new_width, new_height, new_scale, new_pan_x, new_pan_y = current
        ratio = new_scale / old_scale if old_scale > 0.0 else 1.0
        dx = new_width * 0.5 - old_width * 0.5 + new_pan_x - old_pan_x * ratio
        dy = new_height * 0.5 - old_height * 0.5 + new_pan_y - old_pan_y * ratio
        if ratio != 1.0 or dx != 0.0 or dy != 0.0:
            self.renderer.transform_world_layers(old_width * 0.5, old_height * 0.5, ratio, dx, dy)
        self._camera_transform_state = current

    def _schedule_view_redraw(self) -> None:
        self._cancel_view_redraw()
        self._view_redraw_job = self.root.after(self._view_redraw_delay_ms, self._flush_view_redraw)

    def _flush_view_redraw(self) -> None:
        self._view_redraw_job = None
        self._cancel_deferred_dynamic()
        self.redraw_static()

    def redraw_static(self, *, redraw_dynamic: bool = True) -> None:
        self._cancel_view_redraw()
        self._cancel_camera_transform()
        self.zoom_var.set(f"{self.camera.zoom:.2f}x")
        self.renderer.draw_static_scene()
        self._camera_transform_state = self._camera_view_state()
        if redraw_dynamic and self._last_snapshot is not None:
            self.renderer.render_dynamic_frame(self._last_snapshot)

    def fit_network(self) -> None:
        self._user_adjusted_view = False
        self.camera.reset_view()
        self.redraw_static()

    def focus_world_point(self, wx: float, wy: float, zoom: float = 4.5) -> None:
        """Center camera on a world point at the requested zoom level."""
        self._user_adjusted_view = True
        self.camera.zoom = min(self.camera.max_zoom, max(self.camera.min_zoom, float(zoom)))
        self.camera.pan_x = -(wx - self.camera.world_center_x) * self.camera.scale
        self.camera.pan_y = -(wy - self.camera.world_center_y) * self.camera.scale
        self.camera._clamp_pan()
        self.redraw_static()

    def _on_layer_toggle(self) -> None:
        pending_camera_redraw = self._view_redraw_job is not None
        self.renderer.set_options(
            show_labels=self.labels_var.get(),
            show_station_names=self.station_names_var.get(),
            show_arrows=self.arrows_var.get(),
            show_internal=self.internal_var.get(),
            show_env=self.env_var.get(),
        )
        self.redraw_static(redraw_dynamic=pending_camera_redraw)

    def _on_canvas_resize(self, event: Any) -> None:
        self.camera.resize(event.width, event.height)
        if not self._user_adjusted_view:
            self.camera.reset_view()
        self._schedule_camera_transform()
        self._schedule_view_redraw()

    def _on_drag_start(self, event: Any) -> None:
        self._drag_last = (float(event.x), float(event.y))

    def _on_drag_move(self, event: Any) -> None:
        if self._drag_last is None:
            return
        dx = float(event.x) - self._drag_last[0]
        dy = float(event.y) - self._drag_last[1]
        self._drag_last = (float(event.x), float(event.y))
        self._user_adjusted_view = True
        old_pan_x, old_pan_y = self.camera.pan_x, self.camera.pan_y
        self.camera.pan_by(dx, dy)
        if self.camera.pan_x != old_pan_x or self.camera.pan_y != old_pan_y:
            self._schedule_camera_transform()

    def _on_drag_end(self, _event: Any) -> None:
        self._drag_last = None
        if self._camera_transform_job is not None:
            self._cancel_camera_transform()
            self._flush_camera_transform()
        # Render the latest buffered frame once pan interaction settles.
        if self._last_snapshot is not None:
            self._schedule_deferred_dynamic()

    def _on_mouse_move(self, event: Any) -> None:
        wx, wy = self.camera.screen_to_world(float(event.x), float(event.y))
        self.cursor_var.set(f"SUMO: ({wx:.1f}, {-wy:.1f}) m")

    def _on_mouse_wheel(self, event: Any) -> None:
        factor = 1.18 if getattr(event, "delta", 0) > 0 else (1.0 / 1.18)
        self._zoom_at(factor, float(event.x), float(event.y))

    def _zoom_at(self, factor: float, sx: float, sy: float) -> None:
        self._user_adjusted_view = True
        self.camera.zoom_at(factor, sx, sy)
        self._schedule_camera_transform()
        self.zoom_var.set(f"{self.camera.zoom:.2f}x")
        self._schedule_view_redraw()

    def _zoom_step(self, factor: float) -> None:
        self._zoom_at(factor, self.camera.canvas_width * 0.5, self.camera.canvas_height * 0.5)

    def _pan_step(self, dx: float, dy: float) -> None:
        self._user_adjusted_view = True
        old_pan_x, old_pan_y = self.camera.pan_x, self.camera.pan_y
        self.camera.pan_by(dx, dy)
        if self.camera.pan_x != old_pan_x or self.camera.pan_y != old_pan_y:
            self._schedule_camera_transform()


def capture_window_screenshot(root: Any, out_path: Path, widget: Any | None = None) -> None:
    """Render Tkinter window (or widget) cleanly to PNG."""
    import ctypes
    from PIL import ImageGrab

    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

    root.attributes("-topmost", True)
    root.lift()
    root.focus_force()
    root.update_idletasks()
    root.update()
    root.after(250)
    root.update()

    target = widget if widget is not None else root
    x0 = target.winfo_rootx()
    y0 = target.winfo_rooty()
    x1 = x0 + target.winfo_width()
    y1 = y0 + target.winfo_height()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = ImageGrab.grab(bbox=(x0, y0, x1, y1), all_screens=True)
    img.save(out_path)


def run_demo_and_capture(
    app: SmartDistrict2DViewerApp,
    target_sim_s: float,
    out_path: Path,
    closeup_path: Path | None = None,
    stats_path: Path | None = None,
    urban_path: Path | None = None,
    timeout_s: float = 60.0,
) -> LiveSimulationSnapshot:
    """Start live SUMO demo, exercise speed/pause/resume/pan/zoom, capture screenshots, and stop."""
    import time as _time

    app.start_simulation()
    paused_once = False
    resumed_once = False
    deadline = _time.perf_counter() + timeout_s
    while _time.perf_counter() < deadline:
        app.root.update()
        snap = app._last_snapshot
        if snap is not None and not paused_once and snap.sim_time_s >= min(30.0, target_sim_s * 0.4):
            paused_once = True
            app.toggle_pause()
            app.speed_var.set("4x")
            app._on_speed_changed()
            app.root.update()
            app.toggle_pause()
            resumed_once = True
        if snap is not None and snap.sim_time_s >= target_sim_s and resumed_once:
            if app._controller is not None and not app._controller.is_paused:
                app.toggle_pause()
            app.fit_network()
            capture_window_screenshot(app.root, out_path)
            if stats_path is not None:
                capture_window_screenshot(app.root, stats_path, widget=app.stats_panel)
            if closeup_path is not None:
                j2 = app.network.junction_by_id.get("J2")
                target_wx = j2.wx if j2 is not None else 500.0
                target_wy = j2.wy if j2 is not None else -570.0
                buses = [v for v in snap.vehicles if v.is_bus]
                if buses:
                    target_wx, target_wy = buses[0].wx, buses[0].wy
                app.focus_world_point(target_wx, target_wy, zoom=3.6)
                app._pan_step(24.0, -12.0)
                capture_window_screenshot(app.root, closeup_path)
            if urban_path is not None:
                # Focus on central urban district between J5, J6, J9, J10
                j5 = app.network.junction_by_id.get("J5")
                j10 = app.network.junction_by_id.get("J10")
                if j5 is not None and j10 is not None:
                    app.focus_world_point(0.5 * (j5.wx + j10.wx), 0.5 * (j5.wy + j10.wy), zoom=2.6)
                else:
                    app.focus_world_point(720.0, -480.0, zoom=2.6)
                capture_window_screenshot(app.root, urban_path)
            app.stop_simulation()
            return snap
        if snap is not None and snap.error_msg is not None:
            raise RuntimeError(f"Live demo failed: {snap.error_msg}")
        _time.sleep(0.03)
    app.stop_simulation()
    raise TimeoutError(f"Live demo did not reach t={target_sim_s}s within {timeout_s}s")


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart District 2D Live SUMO Viewer")
    parser.add_argument("--profile", choices=list(NETWORK_PROFILES.keys()), default=DEFAULT_PROFILE_ID)
    parser.add_argument("--net", type=Path, default=None, help="Optional override path to SUMO .net.xml")
    parser.add_argument("--stops", type=Path, default=None, help="Optional override path to busStops.add.xml")
    parser.add_argument("--scenario", choices=list(SCENARIO_FILES.keys()), default="S3")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--speed", choices=list(SPEED_STEP_DELAYS_S.keys()), default="Max")
    parser.add_argument("--end", type=int, default=7200)
    parser.add_argument("--auto-start", action="store_true", help="Start SUMO immediately on launch")
    parser.add_argument("--screenshot", type=Path, default=None, help="Save static screenshot PNG and exit")
    parser.add_argument("--demo-screenshot", type=Path, default=None, help="Run live demo to --demo-at and save PNG")
    parser.add_argument("--demo-closeup", type=Path, default=None, help="Optional close-up PNG during --demo-screenshot")
    parser.add_argument("--demo-stats", type=Path, default=None, help="Optional Live Statistics panel PNG")
    parser.add_argument("--demo-urban", type=Path, default=None, help="Optional urban district PNG")
    parser.add_argument("--demo-at", type=float, default=300.0, help="Target sim seconds for --demo-screenshot")
    args = parser.parse_args()

    if tk is None:
        raise RuntimeError("Tkinter is required to run SmartDistrict2DViewerApp.")

    prof = get_network_profile(args.profile)
    net_path = args.net if args.net is not None else prof.net_xml
    stops_path = args.stops if args.stops is not None else prof.stops_xml
    network = parse_smart_district_network(net_path, stops_path)
    root = tk.Tk()
    app = SmartDistrict2DViewerApp(
        root,
        network,
        profile_id=prof.profile_id,
        initial_scenario=args.scenario,
        initial_seed=args.seed,
        initial_speed=args.speed,
        end_s=args.end,
    )

    if args.screenshot is not None:
        capture_window_screenshot(root, args.screenshot)
        root.destroy()
        return

    if args.demo_screenshot is not None:
        run_demo_and_capture(
            app,
            args.demo_at,
            args.demo_screenshot,
            closeup_path=args.demo_closeup,
            stats_path=args.demo_stats,
            urban_path=args.demo_urban,
        )
        root.destroy()
        return

    if args.auto_start:
        root.after(100, app.start_simulation)

    root.mainloop()


if __name__ == "__main__":
    main()
