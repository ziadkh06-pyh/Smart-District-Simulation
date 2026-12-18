"""Interactive Tkinter application for Urban Visualization V1.

Provides:
- Real simulation controls (Scenario S0-S5, Traffic Volume, Bus Count, Bus Speed,
  and Green Ratio shown only when signals exist)
- Start / Pause / Resume / Restart playback, playback speed, and timeline scrub
- Zoom (+ / - / mouse wheel / Fit) and Pan (drag / buttons)
- Live simulation metrics readout clearly separated from visual-only car traffic
"""

from __future__ import annotations

import json
from pathlib import Path
import queue
import threading
from typing import Any

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except ModuleNotFoundError:  # pragma: no cover - headless fallback
    tk = None  # type: ignore[assignment]
    messagebox = None  # type: ignore[assignment]
    ttk = None  # type: ignore[assignment]

from analysis.metrics import compute_full_metrics
from visualization.urban_model import (
    LEVEL_LABELS,
    PROFILE_DIR,
    SCENARIO_LABELS,
    BusTrackInterpolator,
    QueueTrackInterpolator,
    SideRoadTrafficController,
    UrbanCorridorModel,
    ViewportTransform,
    VisualTrafficController,
    XJunctionTrafficController,
    build_urban_simulation_inputs,
    compute_operational_breakdown,
    expand_bidirectional_signals,
    load_scenario_defaults,
)
from visualization.urban_renderer import CAR_COLORS, PALETTE as RENDER_PALETTE, UrbanCorridorRenderer


UI_BG = "#0f172a"
BAR_BG = "#1e293b"
TOOLBAR_BG = "#263348"
FG_PRIMARY = "#f8fafc"
FG_MUTED = "#cbd5e1"


def load_or_run_urban_simulation(
    input_json: Path | None = None,
    *,
    scenario_id: str = "S0",
    traffic_volume: int | None = None,
    bus_count: int | None = None,
    bus_speed_kmh: float | None = None,
    green_ratio: float | None = None,
    use_phase_signals: bool = True,
    lifecycle_observer: Any | None = None,
    level_id: str = "straight",
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], str]:
    """Load a recorded SimulationOutput JSON or run the real simulation engine."""
    if input_json is not None:
        output = json.loads(input_json.read_text(encoding="utf-8"))
        route_data = json.loads((PROFILE_DIR / "route_data.json").read_text(encoding="utf-8"))
        meta = output.get("metadata", {})
        inter = meta.get("interactive_settings", {})
        scen = str(meta.get("scenario_id", "S0"))
        if scen in SCENARIO_LABELS:
            _, scen_route, _ = build_urban_simulation_inputs(scen, use_phase_signals=False)
            route_data = scen_route
        if inter.get("signal_control") == "phase":
            route_data["signal_control"] = "phase"
        elif any("waiting_at_signal" in p for p in output.get("positions", [])[:20]):
            route_data["signal_control"] = "phase"

        expanded = expand_bidirectional_signals(route_data.get("signals", []))
        has_signals = len(expanded) > 0
        seg0 = route_data["segments"][0]
        ui_meta = {
            "scenario_id": scen if scen in SCENARIO_LABELS else "S0",
            "bus_count": int(meta.get("fleet_size", len(output.get("buses", [])) or 6)),
            "bus_speed_kmh": float(inter.get("bus_speed_kmh", 30.0)),
            "traffic_volume": int(inter.get("traffic_volume_veh_per_hour_direction", round(float(seg0["outbound_volume"])))),
            "capacity": int(round(float(seg0["outbound_capacity"]))),
            "green_ratio": float(inter.get("green_ratio", expanded[0]["green_ratio"])) if has_signals else None,
            "has_signals": has_signals,
            "dedicated_bus_lane": scen in ("S2", "S5") or float(seg0["outbound_capacity"]) >= 1000.0,
            "phase_controlled": route_data.get("signal_control") == "phase",
        }
        return output, route_data, ui_meta, f"Replay: {input_json.name}"

    config, route_data, ui_meta = build_urban_simulation_inputs(
        scenario_id,
        traffic_volume=traffic_volume,
        bus_count=bus_count,
        bus_speed_kmh=bus_speed_kmh,
        green_ratio=green_ratio,
        use_phase_signals=use_phase_signals,
    )
    from simulation.engine import run_simulation

    engine_run_id = f"urban_v1_{scenario_id}"
    seed = int(config["simulation"]["base_seed"])
    output = _run_engine_with_lifecycle(
        run_simulation,
        config=config,
        route_data=route_data,
        scenario_id=scenario_id,
        run_id=engine_run_id,
        random_seed=seed,
        lifecycle_observer=lifecycle_observer,
        level_id=level_id,
    )
    label = (
        f"{scenario_id} Live | {ui_meta['bus_count']} buses, "
        f"{ui_meta['bus_speed_kmh']:.0f} km/h, {ui_meta['traffic_volume']} vehicles/hour/direction"
    )
    return output, route_data, ui_meta, label


def _run_engine_with_lifecycle(
    run_simulation: Any,
    *,
    config: dict[str, Any],
    route_data: dict[str, Any],
    scenario_id: str,
    run_id: str,
    random_seed: int,
    lifecycle_observer: Any | None,
    level_id: str,
) -> dict[str, Any]:
    """Notify persistence at the actual call boundary without changing engine inputs."""
    persisted_id = None
    if lifecycle_observer is not None:
        try:
            persisted_id = lifecycle_observer.start_engine_run(
                level_id=level_id,
                scenario_id=scenario_id,
                configuration=config,
                engine_run_id=run_id,
                seed=random_seed,
            )
        except Exception:
            # Persistence must not prevent the simulation from running.
            persisted_id = None
    try:
        output = run_simulation(
            config=config,
            route_data=route_data,
            scenario_id=scenario_id,
            run_id=run_id,
            random_seed=random_seed,
        )
    except Exception as exc:
        if lifecycle_observer is not None:
            try:
                lifecycle_observer.fail_engine_run(persisted_id, exc)
            except Exception:
                pass
        raise
    if lifecycle_observer is not None:
        try:
            lifecycle_observer.complete_engine_run(persisted_id, output)
        except Exception:
            pass
    return output


class UrbanSession:
    """Headless session state for Urban Visualization (Levels 1 & 2)."""

    def __init__(
        self,
        simulation_output: dict[str, Any],
        route_data: dict[str, Any],
        ui_meta: dict[str, Any],
        source_label: str = "Live Run",
        *,
        layout_mode: str = "straight",
    ) -> None:
        self.layout_mode: str = layout_mode if layout_mode in LEVEL_LABELS else "straight"
        self.simulation_output: dict[str, Any] = simulation_output
        self.route_data: dict[str, Any] = route_data
        self.ui_meta: dict[str, Any] = dict(ui_meta)
        self.source_label: str = source_label
        self.phase_controlled: bool = False
        self.corridor: UrbanCorridorModel
        self.bus_interp: BusTrackInterpolator
        self.queue_interp: QueueTrackInterpolator
        self.traffic: VisualTrafficController
        self.metrics: dict[str, Any] = {}
        self.breakdown: dict[str, float | None] = {}
        self.baseline_s0_metrics: dict[str, Any] | None = None
        self.current_time_min: float = 0.0
        self.is_playing: bool = False
        self.has_started: bool = False
        self.apply_result(simulation_output, route_data, ui_meta, source_label)

    def apply_result(
        self,
        simulation_output: dict[str, Any],
        route_data: dict[str, Any],
        ui_meta: dict[str, Any],
        source_label: str,
    ) -> None:
        """Refresh all dependent visualization state and reset playback to t=0.0."""
        self.simulation_output = simulation_output
        self.route_data = route_data
        self.ui_meta = dict(ui_meta)
        self.source_label = source_label
        self.phase_controlled = bool(ui_meta.get("phase_controlled", False))

        self.corridor = UrbanCorridorModel(route_data, layout_mode=self.layout_mode)
        if self.layout_mode == "x_junction":
            from visualization.level4_network import Level4NetworkSimulation

            self.level4_sim: Level4NetworkSimulation | None = Level4NetworkSimulation(
                horizon_min=180.0,
                dedicated_bus_lane=False,
            )
            self.bus_interp = self.level4_sim
            self.level4_metrics: dict[str, Any] = self.level4_sim.summary_metrics(0.0)
            self.metrics = {}
            self.breakdown = {}
            self.baseline_s0_metrics = None
            self.source_label = "Level 4 Deterministic Baseline (12 Stops, R1–R3, 6 Buses)"
        else:
            self.level4_sim = None
            self.level4_metrics = {}
            self.bus_interp = BusTrackInterpolator(
                simulation_output, self.corridor, phase_controlled=self.phase_controlled
            )
            try:
                self.metrics = compute_full_metrics(simulation_output)
            except Exception:
                self.metrics = {}
            self.breakdown = compute_operational_breakdown(simulation_output)
            if ui_meta.get("scenario_id") == "S0" and self.baseline_s0_metrics is None:
                self.baseline_s0_metrics = dict(self.metrics)

        self.queue_interp = QueueTrackInterpolator(simulation_output)
        self.traffic = VisualTrafficController(
            self.corridor,
            traffic_volume=float(ui_meta.get("traffic_volume", 320)),
            dedicated_bus_lane=bool(ui_meta.get("dedicated_bus_lane", False)),
            phase_controlled=self.phase_controlled,
        )
        self.side_traffic = SideRoadTrafficController(
            self.corridor,
            traffic_volume=float(ui_meta.get("traffic_volume", 320)),
            dedicated_bus_lane=bool(ui_meta.get("dedicated_bus_lane", False)),
            phase_controlled=self.phase_controlled,
        )
        self.x_traffic = XJunctionTrafficController(
            self.corridor,
            traffic_volume=float(ui_meta.get("traffic_volume", 320)),
            dedicated_bus_lane=bool(ui_meta.get("dedicated_bus_lane", False)),
            phase_controlled=self.phase_controlled,
        )

        self.is_playing = False
        self.has_started = False
        self.current_time_min = 0.0
        self.traffic.reset()
        if self.layout_mode == "x_junction":
            self.traffic.cars = []
        self.side_traffic.reset()
        self.x_traffic.reset()

    def select_scenario(self, scenario_id: str) -> None:
        """Run and load the official scenario (S0-S5) and reset playback state."""
        if self.layout_mode == "x_junction":
            return
        output, route_data, ui_meta, label = load_or_run_urban_simulation(
            scenario_id=scenario_id,
            use_phase_signals=True,
        )
        self.apply_result(output, route_data, ui_meta, label)


class UrbanVisualizationApp:
    """Main Tkinter application for Top-Down 2D Urban Corridor Visualization."""

    def __init__(
        self,
        root: Any,
        simulation_output: dict[str, Any],
        route_data: dict[str, Any],
        ui_meta: dict[str, Any],
        source_label: str = "Live Run",
        *,
        layout_mode: str = "straight",
        container: Any | None = None,
        on_back_to_levels: Any | None = None,
        run_lifecycle_observer: Any | None = None,
    ) -> None:
        if tk is None or ttk is None or messagebox is None:
            raise RuntimeError("Tkinter is required to launch UrbanVisualizationApp.")
        self.root = root
        self.container = container if container is not None else root
        self.on_back_to_levels = on_back_to_levels
        self.run_lifecycle_observer = run_lifecycle_observer
        self.layout_mode = layout_mode if layout_mode in LEVEL_LABELS else "straight"

        level_title = LEVEL_LABELS[self.layout_mode]
        self.root.title(f"Urban Bus Corridor Simulation — {level_title}")
        if container is None:
            self.root.geometry("1340x780")
            self.root.minsize(1060, 640)
            self.root.configure(bg=UI_BG)

        self.session = UrbanSession(
            simulation_output, route_data, ui_meta, source_label, layout_mode=self.layout_mode
        )
        self.simulation_output = self.session.simulation_output
        self.route_data = self.session.route_data
        self.ui_meta = self.session.ui_meta
        self.corridor = self.session.corridor
        self.camera = ViewportTransform(
            self.corridor.world_min_x,
            self.corridor.world_max_x,
            self.corridor.world_min_y,
            self.corridor.world_max_y,
        )
        self.phase_controlled = self.session.phase_controlled
        self.bus_interp = self.session.bus_interp
        self.queue_interp = self.session.queue_interp
        self.traffic = self.session.traffic
        self.side_traffic = self.session.side_traffic
        self.x_traffic = self.session.x_traffic
        self.renderer: UrbanCorridorRenderer | None = None

        # Control variables
        init_scen = str(ui_meta.get("scenario_id", "S0"))
        self.scenario_label_var = tk.StringVar(value=SCENARIO_LABELS.get(init_scen, SCENARIO_LABELS["S0"]))
        self.traffic_vol_var = tk.IntVar(value=int(ui_meta.get("traffic_volume", 320)))
        self.bus_count_var = tk.IntVar(value=int(ui_meta.get("bus_count", 6)))
        self.bus_speed_var = tk.IntVar(value=int(round(float(ui_meta.get("bus_speed_kmh", 30.0)))))
        self.green_ratio_var = tk.DoubleVar(value=float(ui_meta.get("green_ratio") or 0.50))

        self.source_var = tk.StringVar(value=source_label)
        self.metrics_var = tk.StringVar(value="")
        self.speed_var = tk.StringVar(value="1x")
        self.zoom_var = tk.StringVar(value="100%")
        self.time_var = tk.DoubleVar(value=0.0)
        self.clock_var = tk.StringVar(value=f"0.00 / {self.bus_interp.duration_min:.1f} min")

        self.is_playing = False
        self.has_started = False
        self._scrubbing = False
        self._after_id: str | None = None
        self._drag_last: tuple[float, float] | None = None
        self._run_queue: queue.Queue = queue.Queue()
        self._run_seq: int = 0
        self._poll_after_id: str | None = None
        self._lifecycle_active: bool = True
        self._finish_notified: bool = False  # P2.6.1-R: first-horizon auto-open guard

        self._build_ui()
        self._sync_signal_control_visibility()
        self._update_metrics_summary()
        self._rebuild_renderer()
        self._apply_wide_corridor_fit()
        self.zoom_var.set(f"{int(round(self.camera.zoom * 100))}%")
        self._render_frame(0.0)

    def _selected_scenario_id(self) -> str:
        chosen = self.scenario_label_var.get()
        for sid, label in SCENARIO_LABELS.items():
            if label == chosen:
                return sid
        return "S0"

    def _build_ui(self) -> None:
        """Build responsive configuration, viewport, and playback work areas."""
        header = tk.Frame(self.container, bg=BAR_BG, height=40)
        header.pack(fill="x")
        header.pack_propagate(False)
        if self.on_back_to_levels is not None:
            self.back_btn = tk.Button(header, text="← Levels", command=self._handle_back_to_levels,
                bg="#334155", fg=FG_PRIMARY, activebackground="#475569", activeforeground="white",
                relief="flat", font=("Segoe UI", 9, "bold"), padx=10, pady=2, cursor="hand2")
            self.back_btn.pack(side="left", padx=(10, 4), pady=7)
        else:
            self.back_btn = None
        tk.Label(header, text=f"Urban Bus Corridor — {LEVEL_LABELS[self.layout_mode]}",
            bg=BAR_BG, fg=FG_PRIMARY, font=("Segoe UI", 12, "bold"), padx=12).pack(side="left", fill="y")
        # Configuration summary is shown once, in the Live Monitor subtitle;
        # the duplicate header source pill was removed (P2.5.22).
        # (self.source_var is retained: persistence/error reporting uses it.)

        # Two configuration rows prevent settings from competing with camera actions.
        config = tk.Frame(self.container, bg=TOOLBAR_BG, padx=12, pady=5)
        config.pack(fill="x")
        self.config_row_one = tk.Frame(config, bg=TOOLBAR_BG)
        self.config_row_one.pack(fill="x", pady=(0, 3))
        self.config_row_two = tk.Frame(config, bg=TOOLBAR_BG)
        self.config_row_two.pack(fill="x")
        def label(parent: tk.Misc, text: str) -> None:
            tk.Label(parent, text=text, bg=TOOLBAR_BG, fg=FG_MUTED,
                font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))

        label(self.config_row_one, "Scenario:")
        self.scenario_combo = ttk.Combobox(self.config_row_one, textvariable=self.scenario_label_var,
            state="readonly", values=list(SCENARIO_LABELS.values()), width=25)
        self.scenario_combo.pack(side="left", padx=(0, 14))
        self.scenario_combo.bind("<<ComboboxSelected>>", self._on_scenario_selected)
        label(self.config_row_one, "Traffic (vehicles/hour):")
        self.traffic_spin = tk.Spinbox(self.config_row_one, from_=0, to=1000, increment=40,
            textvariable=self.traffic_vol_var, width=6, font=("Segoe UI", 9))
        self.traffic_spin.pack(side="left", padx=(0, 14))
        label(self.config_row_one, "Buses:")
        self.bus_spin = tk.Spinbox(self.config_row_one, from_=2, to=12,
            textvariable=self.bus_count_var, width=4, font=("Segoe UI", 9))
        self.bus_spin.pack(side="left", padx=(0, 8))

        label(self.config_row_two, "Bus Speed (km/h):")
        self.speed_spin = tk.Spinbox(self.config_row_two, from_=15, to=60, increment=5,
            textvariable=self.bus_speed_var, width=5, font=("Segoe UI", 9))
        self.speed_spin.pack(side="left", padx=(0, 14))
        self.green_frame = tk.Frame(self.config_row_two, bg=TOOLBAR_BG)
        label(self.green_frame, "Signal Green Ratio:")
        self.green_spin = tk.Spinbox(self.green_frame, from_=0.20, to=0.80, increment=0.05,
            format="%.2f", textvariable=self.green_ratio_var, width=5, font=("Segoe UI", 9))
        self.green_spin.pack(side="left")
        self.green_frame.pack(side="left", padx=(0, 14))
        self.run_btn = tk.Button(self.config_row_two, text="Run Simulation", command=self._start_rerun,
            bg="#10b981", fg="white", activebackground="#059669", activeforeground="white",
            relief="flat", font=("Segoe UI", 9, "bold"), padx=12, pady=4, cursor="hand2")
        self.run_btn.pack(side="left")

        viewport_bar = tk.Frame(self.container, bg=BAR_BG, padx=10, pady=4)
        viewport_bar.pack(fill="x")
        tk.Label(viewport_bar, text="VIEWPORT", bg=BAR_BG, fg=FG_MUTED,
            font=("Segoe UI", 8, "bold")).pack(side="left", padx=(2, 10))
        btn_cfg = dict(bg="#334155", fg=FG_PRIMARY, activebackground="#475569", activeforeground="white",
            relief="flat", font=("Segoe UI", 9, "bold"), padx=8, pady=3, cursor="hand2")
        tk.Button(viewport_bar, text="←", command=lambda: self._pan_step(160, 0), **btn_cfg).pack(side="left", padx=2)
        tk.Button(viewport_bar, text="→", command=lambda: self._pan_step(-160, 0), **btn_cfg).pack(side="left", padx=2)
        tk.Button(viewport_bar, text="−", command=lambda: self._zoom_step(1 / 1.3), **btn_cfg).pack(side="left", padx=(8, 2))
        tk.Label(viewport_bar, textvariable=self.zoom_var, bg=BAR_BG, fg=FG_MUTED,
            font=("Consolas", 9), width=6).pack(side="left")
        tk.Button(viewport_bar, text="+", command=lambda: self._zoom_step(1.3), **btn_cfg).pack(side="left", padx=2)
        tk.Button(viewport_bar, text="Fit to Screen", command=self._reset_camera, **btn_cfg).pack(side="left", padx=(8, 3))
        tk.Button(viewport_bar, text="Reset View", command=self._reset_camera, **btn_cfg).pack(side="left", padx=3)

        canvas_wrap = tk.Frame(self.container, bg=UI_BG, padx=6, pady=4)
        canvas_wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(canvas_wrap, bg=RENDER_PALETTE["ground"], highlightthickness=0, cursor="fleur")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<ButtonPress-1>", self._on_drag_start)
        self.canvas.bind("<B1-Motion>", self._on_drag_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_drag_end)
        self.canvas.bind("<MouseWheel>", self._on_mouse_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._on_mouse_wheel_linux(e, 1.2))
        self.canvas.bind("<Button-5>", lambda e: self._on_mouse_wheel_linux(e, 1 / 1.2))

        bottom = tk.Frame(self.container, bg=BAR_BG, padx=10, pady=5)
        bottom.pack(fill="x")
        ctrl = tk.Frame(bottom, bg=BAR_BG)
        ctrl.pack(fill="x")
        self.start_btn = tk.Button(ctrl, text="Start", command=self._start_or_resume, bg="#0ea5e9", fg="white",
            activebackground="#0284c7", activeforeground="white", relief="flat", font=("Segoe UI", 9, "bold"),
            width=8, cursor="hand2")
        self.start_btn.pack(side="left", padx=(0, 5))
        self.pause_btn = tk.Button(ctrl, text="Pause", command=self._pause, bg="#475569", fg=FG_PRIMARY,
            activebackground="#64748b", activeforeground="white", relief="flat", font=("Segoe UI", 9, "bold"),
            width=7, state="disabled", cursor="hand2")
        self.pause_btn.pack(side="left", padx=(0, 5))
        tk.Button(ctrl, text="Reset to start", command=self._restart, bg="#475569", fg=FG_PRIMARY,
            activebackground="#64748b", activeforeground="white", relief="flat", font=("Segoe UI", 9, "bold"),
            padx=8, cursor="hand2").pack(side="left", padx=(0, 5))
        self.stop_btn = tk.Button(ctrl, text="Stop", command=self._stop_and_view_results, bg="#475569", fg=FG_PRIMARY,
            activebackground="#64748b", activeforeground="white", relief="flat", font=("Segoe UI", 9, "bold"),
            padx=8, cursor="hand2")
        self.stop_btn.pack(side="left", padx=(0, 10))
        tk.Label(ctrl, text="Playback speed:", bg=BAR_BG, fg=FG_MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(0, 4))
        ttk.Combobox(ctrl, textvariable=self.speed_var, state="readonly", values=("0.5x", "1x", "2x", "4x"),
            width=5).pack(side="left", padx=(0, 10))
        self.timeline = ttk.Scale(ctrl, from_=0.0, to=self.bus_interp.duration_min, orient="horizontal",
            variable=self.time_var, command=self._on_scrub)
        self.timeline.pack(side="left", fill="x", expand=True, padx=(0, 10))
        tk.Label(ctrl, textvariable=self.clock_var, bg=BAR_BG, fg=FG_PRIMARY, font=("Consolas", 10, "bold"),
            width=18, anchor="e").pack(side="right")
        metrics_row = tk.Frame(bottom, bg=BAR_BG, pady=2)
        metrics_row.pack(fill="x")
        tk.Label(metrics_row, textvariable=self.metrics_var, bg=BAR_BG, fg="#93c5fd",
            font=("Consolas", 8, "bold"), anchor="w", justify="left", wraplength=1380).pack(side="left", fill="x")
        legend = tk.Frame(bottom, bg=BAR_BG, pady=1)
        legend.pack(fill="x")
        stop_legend = "Bus Stop (12 Stops / 24 Bays)" if self.layout_mode == "x_junction" else "Bus Stop (ST01–ST20)"
        items = [(RENDER_PALETTE["bus_transit"], "Bus (In Transit)"),
            (RENDER_PALETTE["bus_dwelling"], "Bus Dwelling at Stop"),
            (RENDER_PALETTE["bus_layover"], "Terminal Layover"), (RENDER_PALETTE["signal_red"], "Red Signal Wait"),
            (CAR_COLORS[0], "Car (Visual-Only, Not Simulated)"), (RENDER_PALETTE["stop_shelter"], stop_legend)]
        # Level 4 simulates no passengers and draws no queues; omit its item.
        if self.layout_mode != "x_junction":
            items.append(("#facc15", "Waiting Passengers"))
        for color, text in items:
            chip = tk.Frame(legend, bg=BAR_BG)
            chip.pack(side="left", padx=(0, 8))
            tk.Label(chip, text="■", fg=color, bg=BAR_BG, font=("Segoe UI", 8)).pack(side="left", padx=(0, 2))
            tk.Label(chip, text=text, fg=FG_MUTED, bg=BAR_BG, font=("Segoe UI", 7)).pack(side="left")

    def _sync_signal_control_visibility(self) -> None:
        if self.layout_mode == "x_junction":
            self.scenario_combo.config(state="disabled")
            self.scenario_label_var.set("Deterministic Baseline (S0–S5 N/A)")
            self.source_var.set(self.session.source_label)
            self.bus_count_var.set(6)
            self.bus_speed_var.set(30)
            self.traffic_spin.config(state="disabled")
            self.bus_spin.config(state="disabled")
            self.speed_spin.config(state="disabled")
            self.run_btn.config(state="disabled")
            if self.green_frame.winfo_ismapped():
                self.green_frame.pack_forget()
            return

        self.scenario_combo.config(state="readonly")
        self.traffic_spin.config(state="normal")
        self.bus_spin.config(state="normal")
        self.speed_spin.config(state="normal")
        self.run_btn.config(state="normal")
        has_signals = bool(self.ui_meta.get("has_signals", False))
        if has_signals:
            if not self.green_frame.winfo_ismapped():
                self.green_frame.pack(side="left", padx=(0, 10), before=self.run_btn)
            self.green_spin.config(state="normal")
        else:
            if self.green_frame.winfo_ismapped():
                self.green_frame.pack_forget()

    def _update_metrics_summary(self, time_min: float = 0.0) -> None:
        if self.layout_mode == "x_junction" and self.session.level4_sim is not None:
            l4 = self.session.level4_sim.summary_metrics(time_min)
            rs = l4["route_status"]
            r_str = " ".join(
                f"{rid}:{rs[rid]['in_transit'] + rs[rid]['dwelling']}/2"
                for rid in ("R1", "R2", "R3")
            )
            hws = l4["route_headways"]
            hw_str = "/".join(
                f"{hws[rid]['jct_avg']:.1f}m" if hws[rid].get("jct_avg") is not None else "N/A"
                for rid in ("R1", "R2", "R3")
            )
            sig_s = f"{l4['avg_signal_wait_s']:.1f}s" if l4.get("avg_signal_wait_s") is not None else "N/A"
            min_lay = f"{l4['min_layover_min']:.2f}" if l4.get("min_layover_min") is not None else "Unavailable"
            self.metrics_var.set(
                f"Level 4 Deterministic Timetable Model · Passenger Demand Not Simulated\n"
                f"Current: Buses in Service {l4['active_buses']} of {l4['total_buses']} ({r_str}); "
                f"Buses Idle at Terminals {l4['layover_buses']}\n"
                f"By this time: Departures {l4['departed_trips_by_time']}; Completed Trips {l4['completed_trips']}; "
                f"Average Junction Headway (min), R1/R2/R3: {hw_str}; "
                f"Mean Signal Waiting for Trips Reaching Junction (s): {sig_s}; "
                f"Minimum Completed Terminal Layover (min): {min_lay}"
            )
            return

        m = self.session.metrics
        if not m:
            self.metrics_var.set("Simulation Metrics: unavailable")
            return
        bd = self.session.breakdown
        wait = f"{m['avg_waiting_time_min']:.2f} min" if m.get("avg_waiting_time_min") is not None else "Unavailable"
        jrny = f"{m['avg_journey_time_min']:.2f} min" if m.get("avg_journey_time_min") is not None else "Unavailable"
        delay = f"{m['avg_bus_delay_min']:.3f} min/segment" if m.get("avg_bus_delay_min") is not None else "Unavailable"
        sig_s = f"{bd['avg_signal_delay_s']:.1f} s" if bd.get("avg_signal_delay_s") is not None else "Unavailable"
        dwell_s = f"{bd['avg_dwell_s']:.1f} s" if bd.get("avg_dwell_s") is not None else "Unavailable"
        comp = m.get("completed_passengers", 0)

        sid = str(self.ui_meta.get("scenario_id", "S0"))
        green_pct = (
            f"{int(round(float(self.ui_meta['green_ratio']) * 100))}%"
            if self.ui_meta.get("green_ratio") is not None
            else "n/a"
        )
        lane_mode = "Dedicated Bus Lane" if self.ui_meta.get("dedicated_bus_lane") else "Mixed Traffic"
        board_s = self.ui_meta.get("boarding_s", 3.0)
        alight_s = self.ui_meta.get("alighting_s", 2.0)

        delta_str = ""
        base = self.session.baseline_s0_metrics
        if sid != "S0" and base and base.get("avg_bus_delay_min") and m.get("avg_bus_delay_min") is not None:
            d_pct = ((m["avg_bus_delay_min"] - base["avg_bus_delay_min"]) / base["avg_bus_delay_min"]) * 100.0
            w_pct = ((m["avg_waiting_time_min"] - base["avg_waiting_time_min"]) / base["avg_waiting_time_min"]) * 100.0
            delta_str = f"  |  Change from baseline (S0): bus delay {d_pct:+.0f}%, passenger wait {w_pct:+.0f}%"

        dwell_text = (
            f"Faster boarding & alighting (proxy for electronic payment): Boarding {board_s:.1f}s/passenger, "
            f"Alighting {alight_s:.1f}s/passenger (payment transactions are not simulated)"
            if sid == "S4"
            else f"Boarding Time per Passenger: {board_s:.1f}s | Alighting Time per Passenger: {alight_s:.1f}s"
        )
        capacity = self.ui_meta.get("capacity")
        capacity_text = (
            f"Segment Capacity: {capacity} vehicles/hour/direction (illustrative)"
            if capacity is not None
            else "Segment Capacity: unavailable"
        )
        self.metrics_var.set(
            f"Scenario {sid} | {lane_mode} | {capacity_text} | Signal Green Time {green_pct}\n"
            f"{dwell_text}\n"
            f"Average Passenger Wait: {wait} | Average Passenger Journey: {jrny} | "
            f"Average Added Travel Time per Segment: {delay} | Average Signal Waiting Time: {sig_s} | "
            f"Average Stop Dwell: {dwell_s} | Passengers Completed: {comp}{delta_str}"
        )

    def _on_scenario_selected(self, _event: Any = None) -> None:
        if self.layout_mode == "x_junction":
            return
        sid = self._selected_scenario_id()
        self.select_scenario(sid, synchronous=False)

    def select_scenario(self, scenario_id: str, *, synchronous: bool = False) -> None:
        """Select a scenario (S0-S5), sync defaults, and execute/load its actual simulation."""
        if not self._lifecycle_active:
            return
        if self.layout_mode == "x_junction":
            return
        if scenario_id not in SCENARIO_LABELS:
            raise ValueError(f"Unknown scenario_id: {scenario_id!r}")
        self._pause()
        self.scenario_label_var.set(SCENARIO_LABELS[scenario_id])
        defaults = load_scenario_defaults(scenario_id)
        self.traffic_vol_var.set(defaults["traffic_volume"])
        self.bus_count_var.set(defaults["bus_count"])
        self.bus_speed_var.set(int(round(defaults["bus_speed_kmh"])))
        if defaults["has_signals"]:
            self.green_ratio_var.set(round(float(defaults["green_ratio"]), 2))
        self.ui_meta["has_signals"] = defaults["has_signals"]
        self._sync_signal_control_visibility()

        config, route_data, ui_meta = build_urban_simulation_inputs(
            scenario_id,
            use_phase_signals=True,
        )
        if synchronous:
            from simulation.engine import run_simulation

            output = _run_engine_with_lifecycle(
                run_simulation,
                config=config,
                route_data=route_data,
                scenario_id=scenario_id,
                run_id=f"urban_v1_{scenario_id}",
                random_seed=int(config["simulation"]["base_seed"]),
                lifecycle_observer=self.run_lifecycle_observer,
                level_id=self.layout_mode,
            )
            label = (
                f"{scenario_id} Live | {ui_meta['bus_count']} buses, "
                f"{ui_meta['bus_speed_kmh']:.0f} km/h, {ui_meta['traffic_volume']} vehicles/hour/direction"
            )
            self._apply_simulation_result(output, route_data, ui_meta, label, auto_play=False)
        else:
            self._launch_simulation_worker(scenario_id, config, route_data, ui_meta, auto_play=False)

    def _start_rerun(self) -> None:
        self._pause()
        try:
            sid = self._selected_scenario_id()
            vol = int(self.traffic_vol_var.get())
            buses = int(self.bus_count_var.get())
            speed = float(self.bus_speed_var.get())
            green = float(self.green_ratio_var.get()) if self.ui_meta.get("has_signals", True) else None
            config, route_data, ui_meta = build_urban_simulation_inputs(
                sid,
                traffic_volume=vol,
                bus_count=buses,
                bus_speed_kmh=speed,
                green_ratio=green,
                use_phase_signals=True,
            )
        except Exception as exc:
            messagebox.showerror("Invalid Simulation Settings", str(exc))
            return

        self._launch_simulation_worker(sid, config, route_data, ui_meta, auto_play=True)

    def _launch_simulation_worker(
        self,
        sid: str,
        config: dict[str, Any],
        route_data: dict[str, Any],
        ui_meta: dict[str, Any],
        *,
        auto_play: bool = False,
    ) -> None:
        if not self._lifecycle_active:
            return
        self._run_seq += 1
        seq = self._run_seq
        self.run_btn.config(state="disabled", text="Running...")
        self.source_var.set(f"Running {sid}...")

        def worker() -> None:
            try:
                from simulation.engine import run_simulation

                output = _run_engine_with_lifecycle(
                    run_simulation,
                    config=config,
                    route_data=route_data,
                    scenario_id=sid,
                    run_id=f"urban_v1_{sid}",
                    random_seed=int(config["simulation"]["base_seed"]),
                    lifecycle_observer=self.run_lifecycle_observer,
                    level_id=self.layout_mode,
                )
                label = (
                    f"{sid} Live | {ui_meta['bus_count']} buses, "
                    f"{ui_meta['bus_speed_kmh']:.0f} km/h, {ui_meta['traffic_volume']} vehicles/hour/direction"
                )
                self._run_queue.put((seq, output, route_data, ui_meta, label, auto_play, None))
            except Exception as exc:
                self._run_queue.put((seq, None, None, None, None, False, exc))

        threading.Thread(target=worker, daemon=True).start()
        if self._poll_after_id is None:
            self._poll_after_id = self.root.after(60, self._poll_rerun)

    def _poll_rerun(self) -> None:
        self._poll_after_id = None
        if not self._lifecycle_active:
            while True:
                try:
                    self._run_queue.get_nowait()
                except queue.Empty:
                    break
            return
        latest_item = None
        while True:
            try:
                latest_item = self._run_queue.get_nowait()
            except queue.Empty:
                break

        if latest_item is None:
            self._poll_after_id = self.root.after(60, self._poll_rerun)
            return

        seq, output, route_data, ui_meta, label, auto_play, err = latest_item
        if seq != self._run_seq:
            # A newer scenario/run request is in flight; keep polling for it
            self._poll_after_id = self.root.after(60, self._poll_rerun)
            return

        self.run_btn.config(state="normal", text="Run Simulation")
        if err is not None:
            self.source_var.set("Simulation failed")
            messagebox.showerror("Simulation Error", str(err))
            return

        self._apply_simulation_result(output, route_data, ui_meta, label, auto_play=auto_play)

    def _apply_simulation_result(
        self,
        output: dict[str, Any],
        route_data: dict[str, Any],
        ui_meta: dict[str, Any],
        label: str,
        *,
        auto_play: bool = False,
    ) -> None:
        """Refresh all visualization state from a new simulation run and reset playback."""
        self._pause()
        self._finish_notified = False
        self.session.apply_result(output, route_data, ui_meta, label)
        self.simulation_output = self.session.simulation_output
        self.route_data = self.session.route_data
        self.ui_meta = self.session.ui_meta
        self.phase_controlled = self.session.phase_controlled
        self.corridor = self.session.corridor
        self.camera.world_min_x = self.corridor.world_min_x
        self.camera.world_max_x = self.corridor.world_max_x
        self.camera.world_min_y = self.corridor.world_min_y
        self.camera.world_max_y = self.corridor.world_max_y
        self.bus_interp = self.session.bus_interp
        self.queue_interp = self.session.queue_interp
        self.traffic = self.session.traffic
        self.side_traffic = self.session.side_traffic
        self.x_traffic = self.session.x_traffic

        self.timeline.configure(to=self.bus_interp.duration_min)
        self.source_var.set(label)
        self._sync_signal_control_visibility()
        self._update_metrics_summary()
        self._rebuild_renderer()

        # Reset playback & timeline to t = 0.0, then start playing if requested (Run button)
        self.has_started = False
        self.start_btn.config(state="normal", text="Start")
        self.pause_btn.config(state="disabled")
        self._set_time(0.0)
        if auto_play:
            self._start_or_resume()

    def _rebuild_renderer(self) -> None:
        # The camera must match the real drawable area. A virtual minimum larger
        # than the Canvas made fit-to-screen crop long corridor layouts.
        w = max(1, self.canvas.winfo_width())
        h = max(1, self.canvas.winfo_height())
        self.camera.resize(w, h)
        self.renderer = UrbanCorridorRenderer(
            self.canvas,
            self.corridor,
            self.camera,
            dedicated_bus_lane=bool(self.ui_meta.get("dedicated_bus_lane", False)),
            phase_controlled=self.phase_controlled,
        )
        self.renderer.draw_static_scene()
        self.zoom_var.set(f"{int(round(self.camera.zoom * 100))}%")

    def _on_canvas_resize(self, _event: Any = None) -> None:
        self._rebuild_renderer()
        # Maintain wide-corridor fit framing across resizes while the
        # user is still at fit zoom (initial mapping may report 1x1).
        if self.camera.zoom == 1.0:
            self._apply_wide_corridor_fit()
            self.zoom_var.set(f"{int(round(self.camera.zoom * 100))}%")
        self._render_frame(self.time_var.get())

    def _on_drag_start(self, event: Any) -> None:
        self._drag_last = (float(event.x), float(event.y))

    def _on_drag_move(self, event: Any) -> None:
        if self._drag_last is None:
            return
        dx = float(event.x) - self._drag_last[0]
        dy = float(event.y) - self._drag_last[1]
        self._drag_last = (float(event.x), float(event.y))
        self.camera.pan_by(dx, dy)
        if self.renderer is not None:
            self.renderer.draw_static_scene()
            self._render_frame(self.time_var.get())

    def _on_drag_end(self, _event: Any = None) -> None:
        self._drag_last = None

    def _on_mouse_wheel(self, event: Any) -> None:
        factor = 1.18 if event.delta > 0 else (1.0 / 1.18)
        self.camera.zoom_at(factor, float(event.x), float(event.y))
        self.zoom_var.set(f"{int(round(self.camera.zoom * 100))}%")
        if self.renderer is not None:
            self.renderer.draw_static_scene()
            self._render_frame(self.time_var.get())

    def _on_mouse_wheel_linux(self, event: Any, factor: float) -> None:
        self.camera.zoom_at(factor, float(event.x), float(event.y))
        self.zoom_var.set(f"{int(round(self.camera.zoom * 100))}%")
        if self.renderer is not None:
            self.renderer.draw_static_scene()
            self._render_frame(self.time_var.get())

    def _zoom_step(self, factor: float) -> None:
        self.camera.zoom_at(factor)
        self.zoom_var.set(f"{int(round(self.camera.zoom * 100))}%")
        if self.renderer is not None:
            self.renderer.draw_static_scene()
            self._render_frame(self.time_var.get())

    def _pan_step(self, dx: float, dy: float) -> None:
        self.camera.pan_by(dx, dy)
        if self.renderer is not None:
            self.renderer.draw_static_scene()
            self._render_frame(self.time_var.get())

    def _apply_wide_corridor_fit(self) -> None:
        """Zoom wide corridor worlds modestly past fit-all for legibility.

        Fit-all leaves a 9:1 corridor as a thin strip using ~25% of the
        canvas height. For wide worlds only, zoom to show ~69% of the
        world width (capped so the full world height still fits, so
        nothing is ever cropped vertically). Compact worlds (L2/L4)
        keep the exact fit-all framing. Geometry/positions unchanged.
        """
        cam = self.camera
        world_w = cam.world_max_x - cam.world_min_x
        world_h = cam.world_max_y - cam.world_min_y
        if world_w <= 0 or world_h <= 0 or world_w / world_h < 2.5:
            return
        if cam.base_scale <= 0:
            return
        height_fit_zoom = ((cam.canvas_height - 24.0) / world_h) / cam.base_scale
        target = min(1.45, height_fit_zoom)
        if target > 1.0:
            cam.zoom = min(cam.max_zoom, max(cam.min_zoom, target))
            cam.pan_x = 0.0
            cam.pan_y = 0.0
            cam._clamp_pan()

    def _reset_camera(self) -> None:
        self.camera.reset_view()
        self._apply_wide_corridor_fit()
        self.zoom_var.set(f"{int(round(self.camera.zoom * 100))}%")
        if self.renderer is not None:
            self.renderer.draw_static_scene()
            self._render_frame(self.time_var.get())

    def _render_frame(self, time_min: float) -> None:
        if self.renderer is None:
            return
        bus_states = self.bus_interp.state_at(time_min)
        side_cars = self.side_traffic.update(time_min, bus_states, self.traffic.cars)
        x_cars = self.x_traffic.update(time_min, bus_states, self.traffic.cars)
        cars = [] if self.corridor.layout_mode == "x_junction" else self.traffic.update(time_min, bus_states, side_cars=side_cars)
        queues = {} if self.corridor.layout_mode == "x_junction" else self.queue_interp.queues_at(time_min)
        self.renderer.render_dynamic_frame(
            time_min, bus_states, cars, queues, side_cars=side_cars, x_cars=x_cars
        )
        self.clock_var.set(f"{time_min:6.2f} / {self.bus_interp.duration_min:.1f} min")
        if self.layout_mode == "x_junction":
            self._update_metrics_summary(time_min)

    def _start_or_resume(self) -> None:
        if self.is_playing:
            return
        if self.layout_mode == "x_junction" and self.run_lifecycle_observer is not None:
            self.run_lifecycle_observer.start_level4(self)
        self.is_playing = True
        self.has_started = True
        self.start_btn.config(state="disabled", text="Resume")
        self.pause_btn.config(state="normal")
        self._tick()

    def _pause(self) -> None:
        self.is_playing = False
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
            self._after_id = None
        self.start_btn.config(state="normal", text="Resume" if self.has_started else "Start")
        self.pause_btn.config(state="disabled")

    def _stop_and_view_results(self) -> None:
        """Stop action (distinct from Reset): finalise + open Results.

        L4 finalises its playback record as stopped; L1-L3 pause playback
        and open Results for their already-completed engine record. The
        navigation itself happens in the finish callback (pages layer),
        after extras are captured — never from workspace-close paths.
        """
        observer = self.run_lifecycle_observer
        self._pause()
        if self.layout_mode == "x_junction":
            finalize = getattr(observer, "finalize_level4_stopped", None)
            if finalize is not None:
                finalize(self)
            return
        notify = getattr(observer, "notify_playback_finished", None)
        if notify is not None:
            notify(self)

    def _restart(self) -> None:
        self._pause()
        self._finish_notified = False
        self.has_started = False
        self.start_btn.config(state="normal", text="Start")
        self.traffic.reset()
        self.side_traffic.reset()
        self.x_traffic.reset()
        self._set_time(0.0)

    def _set_time(self, t: float) -> None:
        clamped = min(self.bus_interp.duration_min, max(0.0, float(t)))
        self._scrubbing = True
        try:
            self.time_var.set(clamped)
        finally:
            self._scrubbing = False
        self._render_frame(clamped)

    def _on_scrub(self, value_str: str) -> None:
        if self._scrubbing:
            return
        if self.is_playing:
            self._pause()
        self._render_frame(float(value_str))

    def _handle_back_to_levels(self) -> None:
        self.cleanup()
        if self.on_back_to_levels is not None:
            self.on_back_to_levels()

    def cleanup(self) -> None:
        """Stop playback and cancel pending timers before switching views."""
        if not self._lifecycle_active:
            return
        if self.run_lifecycle_observer is not None:
            self.run_lifecycle_observer.stop_open_runs("workspace_closed")
        self._lifecycle_active = False
        # Invalidate any worker result already in flight. The existing engine
        # has no cancellation contract, so its result is discarded and cannot
        # schedule or update this inactive page.
        self._run_seq += 1
        self._pause()
        if self._poll_after_id is not None:
            try:
                self.root.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        while True:
            try:
                self._run_queue.get_nowait()
            except queue.Empty:
                break

    def _tick(self) -> None:
        if not self.is_playing:
            return
        speed = float(self.speed_var.get().replace("x", ""))
        next_t = self.time_var.get() + 0.04 * speed
        if next_t > self.bus_interp.duration_min:
            if not self._finish_notified:
                # First horizon reach (P2.6.1-R D1/D2): pause at the end and
                # open Results for this exact run instead of silently looping.
                # complete_level4 / notify invoke the finish callback, which
                # captures extras and navigates BEFORE any cleanup can occur.
                self._finish_notified = True
                if self.layout_mode == "x_junction" and self.run_lifecycle_observer is not None:
                    self.run_lifecycle_observer.complete_level4(self)
                self._pause()
                self._set_time(self.bus_interp.duration_min)
                if self.layout_mode != "x_junction" and self.run_lifecycle_observer is not None:
                    notify = getattr(self.run_lifecycle_observer, "notify_playback_finished", None)
                    if notify is not None:
                        notify(self)
                return
            if self.layout_mode == "x_junction" and self.run_lifecycle_observer is not None:
                self.run_lifecycle_observer.complete_level4(self)
            next_t = 0.0
            self.traffic.reset()
            self.side_traffic.reset()
            self.x_traffic.reset()
        self._set_time(next_t)
        self._after_id = self.root.after(33, self._tick)


class UrbanLevelLauncher:
    """Top-level window host with Level Selection screen and active simulation view."""

    def __init__(
        self,
        root: Any,
        *,
        input_json: Path | None = None,
        initial_scenario: str = "S0",
        initial_level: str | None = None,
    ) -> None:
        if tk is None:
            raise RuntimeError("Tkinter is required to launch UrbanLevelLauncher.")
        self.root = root
        self.root.title("Urban Bus Corridor Simulation — Level Selection")
        self.root.geometry("1340x780")
        self.root.minsize(1060, 640)
        self.root.configure(bg=UI_BG)

        self.input_json = input_json
        self.initial_scenario = initial_scenario
        self.current_frame: Any | None = None
        self.active_app: UrbanVisualizationApp | None = None
        self.level_buttons: dict[str, Any] = {}

        if initial_level in LEVEL_LABELS:
            self.open_level(initial_level)
        else:
            self.show_level_selection()

    def _clear_view(self) -> None:
        if self.active_app is not None:
            self.active_app.cleanup()
            self.active_app = None
        if self.current_frame is not None:
            self.current_frame.destroy()
            self.current_frame = None

    def show_level_selection(self) -> None:
        """Render the Level Selection screen (Levels 1, 2, and Level 3 Coming Soon)."""
        self._clear_view()
        self.root.title("Urban Bus Corridor Simulation — Level Selection")
        frame = tk.Frame(self.root, bg=UI_BG)
        frame.pack(fill="both", expand=True)
        self.current_frame = frame

        center = tk.Frame(frame, bg=UI_BG)
        center.place(relx=0.5, rely=0.48, anchor="center")

        tk.Label(
            center,
            text="Bus Corridor Urban Simulation",
            bg=UI_BG,
            fg=FG_PRIMARY,
            font=("Segoe UI", 22, "bold"),
        ).pack(pady=(0, 6))
        tk.Label(
            center,
            text="Select a road layout level to launch the 20-stop (10 km) simulation",
            bg=UI_BG,
            fg=FG_MUTED,
            font=("Segoe UI", 11),
        ).pack(pady=(0, 26))

        cards_row = tk.Frame(center, bg=UI_BG)
        cards_row.pack()

        level_specs = (
            (
                "straight",
                "Level 1 — Straight Road",
                "Two-way divided 4-lane straight urban corridor\nwith 20 stops (ST01–ST20) & 4 signalized intersections.",
                True,
                "#0ea5e9",
            ),
            (
                "l_shaped",
                "Level 2 — L-Shaped Road",
                "Two-way divided 4-lane corridor with a 90° turn,\nconnected sidewalks, divider, 20 stops & 4 signals.",
                True,
                "#10b981",
            ),
            (
                "t_junction",
                "Level 3 — T-Junction",
                "Two-way main bus corridor with a connected\nperpendicular side road, signals & turning cars.",
                True,
                "#8b5cf6",
            ),
            (
                "x_junction",
                "Level 4 — X-Junction",
                "Four-way urban intersection with N/S/E/W\napproaches, straight/left/right turns & 4-way signals.",
                True,
                "#f97316",
            ),
        )

        self.level_buttons = {}
        for key, title, desc, enabled, accent in level_specs:
            card = tk.Frame(
                cards_row,
                bg=BAR_BG,
                highlightbackground=accent if enabled else "#334155",
                highlightthickness=2 if enabled else 1,
                padx=18,
                pady=18,
                width=245,
                height=210,
            )
            card.pack(side="left", padx=9)
            card.pack_propagate(False)

            tk.Label(
                card,
                text=title,
                bg=BAR_BG,
                fg=FG_PRIMARY if enabled else "#94a3b8",
                font=("Segoe UI", 12, "bold"),
                anchor="w",
            ).pack(fill="x", pady=(0, 10))
            tk.Label(
                card,
                text=desc,
                bg=BAR_BG,
                fg=FG_MUTED if enabled else "#64748b",
                font=("Segoe UI", 9),
                justify="left",
                anchor="nw",
                wraplength=245,
            ).pack(fill="both", expand=True)

            btn_text = "Launch Level" if enabled else "Coming Soon"
            btn = tk.Button(
                card,
                text=btn_text,
                command=(lambda k=key: self.open_level(k)) if enabled else None,
                state="normal" if enabled else "disabled",
                bg=accent if enabled else "#334155",
                fg="white" if enabled else "#94a3b8",
                activebackground=accent,
                activeforeground="white",
                relief="flat",
                font=("Segoe UI", 10, "bold"),
                pady=6,
                cursor="hand2" if enabled else "arrow",
            )
            btn.pack(fill="x", pady=(10, 0))
            self.level_buttons[key] = btn

    def open_level(self, layout_mode: str) -> None:
        """Load the simulation and open the chosen level layout."""
        if layout_mode not in LEVEL_LABELS:
            raise ValueError(f"Unsupported level layout: {layout_mode!r}")
        self._clear_view()
        container = tk.Frame(self.root, bg=UI_BG)
        container.pack(fill="both", expand=True)
        self.current_frame = container

        output, route_data, ui_meta, label = load_or_run_urban_simulation(
            self.input_json, scenario_id=self.initial_scenario
        )
        self.active_app = UrbanVisualizationApp(
            self.root,
            output,
            route_data,
            ui_meta,
            source_label=label,
            layout_mode=layout_mode,
            container=container,
            on_back_to_levels=self.show_level_selection,
        )


def launch_urban_viz(
    input_json: Path | None = None,
    *,
    scenario_id: str = "S0",
    level: str | None = None,
) -> None:
    """Launch Urban Visualization with Level Selection (or directly to a level)."""
    if tk is None:
        raise RuntimeError("Tkinter is required to launch Urban Visualization.")
    root = tk.Tk()
    UrbanLevelLauncher(
        root,
        input_json=input_json,
        initial_scenario=scenario_id,
        initial_level=level,
    )
    root.mainloop()
