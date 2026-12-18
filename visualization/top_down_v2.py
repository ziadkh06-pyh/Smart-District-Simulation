"""Independent Top-Down 2D Bus Corridor Visualization (V2).

Focused strictly on transportation visualization: road and lane geometry,
clearly visible bus stops (ST01-ST20), bidirectional traffic signals,
traversal-exact bus motion and stopping-reason indicators, clearly labeled
visual-only decorative cars, and a laptop-friendly top control toolbar that
updates actual simulation inputs and reruns the engine on demand.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import queue
import threading
from typing import Any

try:
    import tkinter as tk
    from tkinter import messagebox, ttk
except ModuleNotFoundError:  # pragma: no cover - headless test fallback
    tk = None  # type: ignore[assignment]
    messagebox = None  # type: ignore[assignment]
    ttk = None  # type: ignore[assignment]

from visualization.v2_model import (
    BusFrameState,
    BusTrackInterpolator,
    DecorativeCarState,
    LAYOUT_CAPACITY_VEH_PER_HOUR,
    NUM_SEGMENTS,
    ROUTE_LENGTH_KM,
    RouteGeometry,
    SCHEMATIC_LAYOUTS,
    compute_decorative_cars,
    evaluate_signal_phase,
    expand_bidirectional_signals,
    signal_segment_indices,
)


ROOT = Path(__file__).resolve().parents[1]
PROFILE_DIR = ROOT / "data" / "assumption_profile"

PALETTE = {
    "app_bg": "#0f172a",
    "bar_bg": "#1e293b",
    "toolbar_bg": "#273449",
    "bar_fg": "#f8fafc",
    "muted_fg": "#cbd5e1",
    "canvas_bg": "#dbe4ee",
    "block_fill": "#cbd5e1",
    "block_edge": "#94a3b8",
    "shoulder": "#94a3b8",
    "asphalt": "#2f3640",
    "edge_line": "#f1f5f9",
    "center_line": "#fbbf24",
    "lane_dash": "#cbd5e1",
    "stop_pad": "#475569",
    "stop_shelter": "#0284c7",
    "stop_badge_bg": "#0f172a",
    "stop_badge_fg": "#f8fafc",
    "bus_transit": "#f59e0b",
    "bus_dwelling": "#fb7185",
    "bus_layover": "#14b8a6",
    "bus_finished": "#94a3b8",
    "bus_outline": "#0f172a",
    "bus_glass": "#bae6fd",
    "signal_box": "#0f172a",
    "signal_off": "#334155",
    "signal_red": "#ef4444",
    "signal_amber": "#f59e0b",
    "signal_green": "#22c55e",
    "signal_avg": "#38bdf8",
}

CAR_COLORS = ("#64748b", "#475569", "#5b7c99", "#6b7280")


def build_v2_simulation_inputs(
    layout_key: str,
    bus_count: int,
    signal_count: int,
    traffic_volume: int,
    *,
    use_phase_signals: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build real simulation config and route_data from V2 toolbar controls."""
    if layout_key not in SCHEMATIC_LAYOUTS:
        raise ValueError(f"Unknown schematic layout: {layout_key!r}")
    if not 2 <= int(bus_count) <= 12:
        raise ValueError("Bus count must be between 2 and 12.")
    if not 0 <= int(signal_count) <= 6:
        raise ValueError("Signal count must be between 0 and 6.")
    if not 0 <= int(traffic_volume) <= 1000:
        raise ValueError("Traffic volume must be between 0 and 1000 veh/h/dir.")

    config = json.loads((PROFILE_DIR / "baseline_config.json").read_text(encoding="utf-8"))
    route_data = json.loads((PROFILE_DIR / "route_data.json").read_text(encoding="utf-8"))

    n_buses = int(bus_count)
    config["fleet"]["fleet_size"] = n_buses
    config["fleet"]["initial_positions"] = [0 if i % 2 == 0 else 19 for i in range(n_buses)]
    config["fleet"]["departure_schedule_min"] = [(i // 2) * 10 for i in range(n_buses)]

    capacity = float(LAYOUT_CAPACITY_VEH_PER_HOUR.get(layout_key, 800))
    vol = float(traffic_volume)
    for seg in route_data["segments"]:
        seg["outbound_volume"] = vol
        seg["inbound_volume"] = vol
        seg["outbound_capacity"] = capacity
        seg["inbound_capacity"] = capacity

    route_data["signals"] = [
        {
            "segment_index": seg_idx,
            "direction": direction,
            "cycle_min": 1.5,
            "green_ratio": 0.5,
            "saturation_ratio": 0.45,
        }
        for seg_idx in signal_segment_indices(int(signal_count))
        for direction in ("outbound", "inbound")
    ]
    if use_phase_signals:
        route_data["signal_control"] = "phase"
    return config, route_data


def load_or_run_simulation_output(
    input_json: Path | None = None,
    *,
    layout_key: str = "urban_corridor",
    bus_count: int = 6,
    signal_count: int = 4,
    traffic_volume: int = 320,
    use_phase_signals: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], str, dict[str, int]]:
    """Load an existing SimulationOutput JSON or run the illustrative simulation."""
    if input_json is not None:
        route_data = json.loads((PROFILE_DIR / "route_data.json").read_text(encoding="utf-8"))
        output = json.loads(input_json.read_text(encoding="utf-8"))
        inter = output.get("metadata", {}).get("interactive_settings", {})
        sig_count = int(inter.get("signal_count_per_direction", len(route_data.get("signals", []))))
        green = float(inter.get("green_ratio") or 0.5)
        if inter.get("signal_control") == "phase":
            route_data["signal_control"] = "phase"
            route_data["signals"] = [
                {
                    "segment_index": seg_idx,
                    "direction": direction,
                    "cycle_min": 1.5,
                    "green_ratio": green,
                    "saturation_ratio": 0.45,
                }
                for seg_idx in signal_segment_indices(sig_count)
                for direction in ("outbound", "inbound")
            ]
        else:
            route_data["signals"] = expand_bidirectional_signals(route_data.get("signals", []))

        detected = {
            "bus_count": int(output.get("metadata", {}).get("fleet_size", len(output.get("buses", [])) or 6)),
            "signal_count": sig_count,
            "traffic_volume": int(inter.get("traffic_volume_veh_per_hour_direction", 320)),
        }
        return output, route_data, f"Loaded: {input_json.name}", detected

    config, route_data = build_v2_simulation_inputs(
        layout_key,
        bus_count,
        signal_count,
        traffic_volume,
        use_phase_signals=use_phase_signals,
    )
    from simulation.engine import run_simulation

    output = run_simulation(
        config=config,
        route_data=route_data,
        scenario_id="S0",
        run_id="viz_v2_live",
        random_seed=int(config["simulation"]["base_seed"]),
    )
    params = {
        "bus_count": bus_count,
        "signal_count": signal_count,
        "traffic_volume": traffic_volume,
    }
    return output, route_data, f"Live Run ({bus_count} buses, {signal_count} signals, {traffic_volume} veh/h)", params


class TopDownVisualizationV2:
    """Professional Top-Down 2D Bus Simulation Viewer (V2)."""

    def __init__(
        self,
        root: Any,
        simulation_output: dict[str, Any],
        route_data: dict[str, Any],
        *,
        initial_layout: str = "urban_corridor",
        source_label: str = "Illustrative Simulation",
        initial_params: dict[str, int] | None = None,
        decorative_car_count: int = 12,
    ) -> None:
        if tk is None or ttk is None or messagebox is None:
            raise RuntimeError("Tkinter is required to launch TopDownVisualizationV2.")
        self.root = root
        self.root.title("Bus Corridor Simulation — Top-Down 2D View (V2)")
        self.root.geometry("1280x740")
        self.root.minsize(1024, 620)
        self.root.configure(bg=PALETTE["app_bg"])

        params = initial_params or {"bus_count": 6, "signal_count": 4, "traffic_volume": 320}
        self.simulation_output = simulation_output
        self.route_data = route_data
        self.phase_controlled = route_data.get("signal_control") == "phase"
        self.interpolator = BusTrackInterpolator(simulation_output, phase_controlled=self.phase_controlled)
        self.decorative_car_count = max(0, int(decorative_car_count))

        self.layout_key_var = tk.StringVar(
            value=initial_layout if initial_layout in SCHEMATIC_LAYOUTS else "urban_corridor"
        )
        self.layout_label_var = tk.StringVar(value=SCHEMATIC_LAYOUTS[self.layout_key_var.get()])
        self.bus_count_var = tk.IntVar(value=int(params.get("bus_count", 6)))
        self.signal_count_var = tk.IntVar(value=int(params.get("signal_count", 4)))
        self.traffic_vol_var = tk.IntVar(value=int(params.get("traffic_volume", 320)))
        self.source_var = tk.StringVar(value=source_label)

        self.speed_var = tk.StringVar(value="1x")
        self.time_var = tk.DoubleVar(value=0.0)
        self.clock_text_var = tk.StringVar(value=f"Sim Time: 0.00 / {self.interpolator.duration_min:.1f} min")

        self.is_playing = False
        self._scrubbing = False
        self._after_id: str | None = None
        self._run_queue: queue.Queue = queue.Queue()
        self.signal_items: list[dict[str, Any]] = []
        self.geometry: RouteGeometry | None = None

        self._build_ui()
        self._draw_static_scene()
        self._render_frame(0.0)

    def _build_ui(self) -> None:
        # Row 1: Compact Title Bar
        title_bar = tk.Frame(self.root, bg=PALETTE["bar_bg"], height=40)
        title_bar.pack(fill="x")
        title_bar.pack_propagate(False)

        tk.Label(
            title_bar,
            text="Bus Corridor Simulation — Top-Down 2D View (V2)",
            bg=PALETTE["bar_bg"],
            fg=PALETTE["bar_fg"],
            font=("Segoe UI", 12, "bold"),
            padx=14,
        ).pack(side="left", fill="y")

        tk.Label(
            title_bar,
            textvariable=self.source_var,
            bg="#334155",
            fg="#e2e8f0",
            font=("Segoe UI", 9),
            padx=10,
            pady=2,
        ).pack(side="right", padx=12, pady=8)

        # Row 2: Clearly Visible, Laptop-Friendly Top Control Toolbar
        toolbar = tk.Frame(self.root, bg=PALETTE["toolbar_bg"], padx=12, pady=7)
        toolbar.pack(fill="x")

        tk.Label(toolbar, text="Layout:", bg=PALETTE["toolbar_bg"], fg=PALETTE["muted_fg"], font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.layout_combo = ttk.Combobox(
            toolbar,
            textvariable=self.layout_label_var,
            state="readonly",
            values=list(SCHEMATIC_LAYOUTS.values()),
            width=24,
        )
        self.layout_combo.pack(side="left", padx=(0, 12))
        self.layout_combo.bind("<<ComboboxSelected>>", self._on_layout_selected)

        tk.Label(toolbar, text="Buses:", bg=PALETTE["toolbar_bg"], fg=PALETTE["muted_fg"], font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.bus_spin = tk.Spinbox(toolbar, from_=2, to=12, textvariable=self.bus_count_var, width=4, font=("Segoe UI", 9))
        self.bus_spin.pack(side="left", padx=(0, 12))

        tk.Label(toolbar, text="Signals:", bg=PALETTE["toolbar_bg"], fg=PALETTE["muted_fg"], font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.signal_spin = tk.Spinbox(toolbar, from_=0, to=6, textvariable=self.signal_count_var, width=4, font=("Segoe UI", 9))
        self.signal_spin.pack(side="left", padx=(0, 12))

        tk.Label(toolbar, text="Traffic (veh/h):", bg=PALETTE["toolbar_bg"], fg=PALETTE["muted_fg"], font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.traffic_spin = tk.Spinbox(toolbar, from_=0, to=1000, increment=50, textvariable=self.traffic_vol_var, width=6, font=("Segoe UI", 9))
        self.traffic_spin.pack(side="left", padx=(0, 14))

        self.run_btn = tk.Button(
            toolbar,
            text="Run Simulation",
            command=self._start_rerun,
            bg="#10b981",
            fg="white",
            activebackground="#059669",
            activeforeground="white",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=3,
            cursor="hand2",
        )
        self.run_btn.pack(side="left", padx=(0, 6))

        tk.Button(
            toolbar,
            text="Restart",
            command=self._restart,
            bg="#475569",
            fg="#f8fafc",
            activebackground="#64748b",
            activeforeground="white",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=3,
            cursor="hand2",
        ).pack(side="left")

        # Dominant 2D Road Canvas
        canvas_wrap = tk.Frame(self.root, bg=PALETTE["app_bg"], padx=8, pady=6)
        canvas_wrap.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(canvas_wrap, bg=PALETTE["canvas_bg"], highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_resize)

        # Minimal Bottom Playback & Legend Bar
        bottom = tk.Frame(self.root, bg=PALETTE["bar_bg"], padx=12, pady=7)
        bottom.pack(fill="x")

        ctrl = tk.Frame(bottom, bg=PALETTE["bar_bg"])
        ctrl.pack(fill="x")

        self.play_btn = tk.Button(
            ctrl,
            text="Play",
            command=self._toggle_play,
            bg="#0ea5e9",
            fg="white",
            activebackground="#0284c7",
            activeforeground="white",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            width=8,
            cursor="hand2",
        )
        self.play_btn.pack(side="left", padx=(0, 10))

        tk.Label(ctrl, text="Speed:", bg=PALETTE["bar_bg"], fg=PALETTE["muted_fg"], font=("Segoe UI", 9)).pack(side="left", padx=(0, 4))
        ttk.Combobox(
            ctrl,
            textvariable=self.speed_var,
            state="readonly",
            values=("0.5x", "1x", "2x", "4x"),
            width=5,
        ).pack(side="left", padx=(0, 12))

        self.timeline = ttk.Scale(
            ctrl,
            from_=0.0,
            to=self.interpolator.duration_min,
            orient="horizontal",
            variable=self.time_var,
            command=self._on_scrub,
        )
        self.timeline.pack(side="left", fill="x", expand=True, padx=(0, 12))

        tk.Label(
            ctrl,
            textvariable=self.clock_text_var,
            bg=PALETTE["bar_bg"],
            fg=PALETTE["bar_fg"],
            font=("Consolas", 10, "bold"),
            width=26,
            anchor="e",
        ).pack(side="right")

        legend = tk.Frame(bottom, bg=PALETTE["bar_bg"], pady=3)
        legend.pack(fill="x")
        items = (
            (PALETTE["bus_transit"], "Bus (In Transit)"),
            (PALETTE["bus_dwelling"], "Bus Dwelling at Stop"),
            (PALETTE["bus_layover"], "Terminal Layover"),
            (PALETTE["signal_red"], "Stopped at Red Signal"),
            (CAR_COLORS[0], "Decorative Car (Visual-Only)"),
            (PALETTE["stop_shelter"], "Bus Stop Bay (ST01–ST20)"),
        )
        for color, label in items:
            chip = tk.Frame(legend, bg=PALETTE["bar_bg"])
            chip.pack(side="left", padx=(0, 12))
            tk.Label(chip, text="■", fg=color, bg=PALETTE["bar_bg"], font=("Segoe UI", 9)).pack(side="left", padx=(0, 3))
            tk.Label(chip, text=label, fg=PALETTE["muted_fg"], bg=PALETTE["bar_bg"], font=("Segoe UI", 8)).pack(side="left")

    def _on_layout_selected(self, _event: Any = None) -> None:
        chosen_label = self.layout_label_var.get()
        for key, label in SCHEMATIC_LAYOUTS.items():
            if label == chosen_label:
                self.layout_key_var.set(key)
                break
        self._draw_static_scene()
        self._render_frame(self.time_var.get())

    def _start_rerun(self) -> None:
        self._stop()
        try:
            layout_key = self.layout_key_var.get()
            bus_count = int(self.bus_count_var.get())
            signal_count = int(self.signal_count_var.get())
            traffic_vol = int(self.traffic_vol_var.get())
            config, route_data = build_v2_simulation_inputs(
                layout_key, bus_count, signal_count, traffic_vol, use_phase_signals=True
            )
        except Exception as exc:
            messagebox.showerror("Invalid Settings", str(exc))
            return

        self.run_btn.config(state="disabled", text="Running...")
        self.source_var.set("Running simulation...")

        def worker() -> None:
            try:
                from simulation.engine import run_simulation

                output = run_simulation(
                    config=config,
                    route_data=route_data,
                    scenario_id="S0",
                    run_id="viz_v2_live",
                    random_seed=int(config["simulation"]["base_seed"]),
                )
                label = f"Live Run ({bus_count} buses, {signal_count} signals, {traffic_vol} veh/h)"
                self._run_queue.put((output, route_data, label, None))
            except Exception as exc:
                self._run_queue.put((None, None, None, exc))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(80, self._poll_rerun)

    def _poll_rerun(self) -> None:
        try:
            output, route_data, label, err = self._run_queue.get_nowait()
        except queue.Empty:
            self.root.after(80, self._poll_rerun)
            return

        self.run_btn.config(state="normal", text="Run Simulation")
        if err is not None:
            self.source_var.set("Simulation failed")
            messagebox.showerror("Simulation Error", str(err))
            return

        self.simulation_output = output
        self.route_data = route_data
        self.phase_controlled = route_data.get("signal_control") == "phase"
        self.interpolator = BusTrackInterpolator(output, phase_controlled=self.phase_controlled)
        self.timeline.configure(to=self.interpolator.duration_min)
        self.source_var.set(label)
        self._draw_static_scene()
        self._set_time(0.0)
        self._toggle_play()

    def _on_canvas_resize(self, _event: Any = None) -> None:
        self._draw_static_scene()
        self._render_frame(self.time_var.get())

    def _offset_curve(self, pts: list[tuple[float, float]], offset: float) -> list[tuple[float, float]]:
        out = []
        n = len(pts)
        for i, (x, y) in enumerate(pts):
            x0, y0 = pts[max(0, i - 1)]
            x1, y1 = pts[min(n - 1, i + 1)]
            dx, dy = x1 - x0, y1 - y0
            mag = math.hypot(dx, dy) or 1.0
            out.append((x - offset * dy / mag, y + offset * dx / mag))
        return out

    def _draw_static_scene(self) -> None:
        self.canvas.delete("all")
        self.signal_items = []
        w = max(self.canvas.winfo_width(), 960)
        h = max(self.canvas.winfo_height(), 480)
        geom = RouteGeometry(self.layout_key_var.get(), w, h)
        self.geometry = geom
        flat = lambda pts: [c for pt in pts for c in pt]

        # Restrained architectural backdrop blocks
        for i in range(8):
            bx = 28 + i * (w - 56) / 8
            self.canvas.create_rectangle(bx, 20, bx + 60, h * 0.14, fill=PALETTE["block_fill"], outline=PALETTE["block_edge"], tags="road")
            self.canvas.create_rectangle(bx + 32, h * 0.87, bx + 98, h - 18, fill=PALETTE["block_fill"], outline=PALETTE["block_edge"], tags="road")

        layout = geom.layout_key
        smooth = layout in ("straight", "urban_corridor")

        if layout == "oval":
            cx, cy = w * 0.5, h * 0.52
            rx, ry = min((w - 220.0) * 0.5, 430.0), min((h - 180.0) * 0.5, 210.0)
            self.canvas.create_oval(cx - rx - 48, cy - ry - 48, cx + rx + 48, cy + ry + 48, outline=PALETTE["shoulder"], width=10, tags="road")
            self.canvas.create_oval(cx - rx, cy - ry, cx + rx, cy + ry, outline=PALETTE["asphalt"], width=82, tags="road")
            self.canvas.create_oval(cx - rx + 41, cy - ry + 41, cx + rx - 41, cy + ry - 41, fill=PALETTE["canvas_bg"], outline=PALETTE["edge_line"], width=2, tags="road")
            self.canvas.create_oval(cx - rx - 41, cy - ry - 41, cx + rx + 41, cy + ry + 41, outline=PALETTE["edge_line"], width=2, tags="road")
            self.canvas.create_oval(cx - rx, cy - ry, cx + rx, cy + ry, outline=PALETTE["center_line"], width=3, dash=(16, 10), tags="road")
            self.canvas.create_text(cx, cy, text="10 km Schematic Oval Corridor\n20 Stops (ST01–ST20)", fill="#475569", font=("Segoe UI", 11, "bold"), justify="center", tags="road")
        else:
            center_pts = [geom.center_at(i / 120.0, "outbound") for i in range(121)]
            if layout == "t_junction":
                jx, jy = w * 0.48, h * 0.40
                side = [(74.0, jy), (jx, jy)]
                self.canvas.create_line(*flat(side), fill=PALETTE["shoulder"], width=96, tags="road")
                self.canvas.create_line(*flat(side), fill=PALETTE["asphalt"], width=80, tags="road")
                self.canvas.create_line(74, jy - 40, jx, jy - 40, fill=PALETTE["edge_line"], width=2, tags="road")
                self.canvas.create_line(74, jy + 40, jx, jy + 40, fill=PALETTE["edge_line"], width=2, tags="road")
                self.canvas.create_line(74, jy, jx, jy, fill=PALETTE["center_line"], width=2, dash=(12, 8), tags="road")
                self.canvas.create_text(155, jy - 56, text="Side Street (Visual Context)", fill="#475569", font=("Segoe UI", 8, "bold"), tags="road")

            self.canvas.create_line(*flat(center_pts), fill=PALETTE["shoulder"], width=98, smooth=smooth, tags="road")
            self.canvas.create_line(*flat(center_pts), fill=PALETTE["asphalt"], width=82, smooth=smooth, tags="road")
            for edge_off in (-40, 40):
                self.canvas.create_line(*flat(self._offset_curve(center_pts, edge_off)), fill=PALETTE["edge_line"], width=2, smooth=smooth, tags="road")
            for dash_off in (-20, 20):
                self.canvas.create_line(*flat(self._offset_curve(center_pts, dash_off)), fill=PALETTE["lane_dash"], width=1.5, dash=(10, 10), smooth=smooth, tags="road")
            for ctr_off in (-2, 2):
                self.canvas.create_line(*flat(self._offset_curve(center_pts, ctr_off)), fill=PALETTE["center_line"], width=2, smooth=smooth, tags="road")

        # Direction chevrons
        for direction in ("outbound", "inbound"):
            for frac in (0.18, 0.50, 0.82):
                d_km = frac * ROUTE_LENGTH_KM
                x, y = geom.lane_point(d_km, direction, lane_offset_px=20.0)
                hx, hy = geom.heading_at(d_km, direction)
                nx, ny = -hy, hx
                poly = (x + hx * 11, y + hy * 11, x - hx * 7 + nx * 6, y - hy * 7 + ny * 6, x - hx * 7 - nx * 6, y - hy * 7 - ny * 6)
                self.canvas.create_polygon(*poly, fill="#94a3b8", outline="", tags="road")

        # All 20 Bus Stops (ST01-ST20): clearly visible bus bays connected to each lane
        stops = geom.stop_positions(self.route_data.get("stops"))
        for idx, stop in enumerate(stops):
            is_terminal = idx in (0, 19)
            for lane_key, bay_key in (("outbound_lane", "outbound_bay"), ("inbound_lane", "inbound_bay")):
                lx, ly = stop[lane_key]
                bx, by = stop[bay_key]
                # Curb bay pad connected directly to the lane
                self.canvas.create_line(lx, ly, bx, by, fill="#94a3b8", width=6, tags="road")
                pad_r = 9 if is_terminal else 7
                self.canvas.create_rectangle(bx - pad_r, by - 5, bx + pad_r, by + 5, fill=PALETTE["stop_pad"], outline="#e2e8f0", width=1, tags="road")
                self.canvas.create_oval(bx - 3.5, by - 3.5, bx + 3.5, by + 3.5, fill=PALETTE["stop_shelter"], outline="#ffffff", width=1, tags="road")

            ox, oy = stop["outbound_bay"]
            ix, iy = stop["inbound_bay"]
            if is_terminal or idx % 2 == 0:
                tx, ty = ox, oy - 17
            else:
                tx, ty = ix, iy + 17
            self.canvas.create_rectangle(tx - 18, ty - 8, tx + 18, ty + 8, fill=PALETTE["stop_badge_bg"], outline="#38bdf8" if is_terminal else "", tags="road")
            self.canvas.create_text(tx, ty, text=stop["stop_id"], fill=PALETTE["stop_badge_fg"], font=("Consolas", 7, "bold"), tags="road")

        # Bidirectional Traffic Signals (expands directionless signals to BOTH outbound & inbound)
        expanded_signals = expand_bidirectional_signals(self.route_data.get("signals", []))
        for sig in expanded_signals:
            seg_idx = int(sig["segment_index"])
            direction = str(sig["direction"])
            sig_km = (seg_idx + 0.5) * ROUTE_LENGTH_KM / NUM_SEGMENTS
            sx, sy = geom.lane_point(sig_km, direction, lane_offset_px=20.0)
            hx, hy = geom.heading_at(sig_km, direction)
            nx, ny = -hy, hx
            # Crisp white stop bar right across the lane where the bus stops
            self.canvas.create_line(sx - nx * 16, sy - ny * 16, sx + nx * 16, sy + ny * 16, fill="#ffffff", width=4, tags="road")
            # Signal head mounted right beside the stop bar
            head_x, head_y = geom.lane_point(sig_km, direction, lane_offset_px=56.0)
            self.canvas.create_line(sx, sy, head_x, head_y, fill="#64748b", width=1.5, dash=(3, 3), tags="signal")
            self.canvas.create_rectangle(head_x - 6, head_y - 16, head_x + 6, head_y + 16, fill=PALETTE["signal_box"], outline="#64748b", width=1, tags="signal")
            red_id = self.canvas.create_oval(head_x - 3.5, head_y - 12.5, head_x + 3.5, head_y - 5.5, fill=PALETTE["signal_off"], outline="", tags="signal")
            amb_id = self.canvas.create_oval(head_x - 3.5, head_y - 3.5, head_x + 3.5, head_y + 3.5, fill=PALETTE["signal_off"], outline="", tags="signal")
            grn_id = self.canvas.create_oval(head_x - 3.5, head_y + 5.5, head_x + 3.5, head_y + 12.5, fill=PALETTE["signal_off"], outline="", tags="signal")
            self.signal_items.append({
                "segment_index": seg_idx,
                "direction": direction,
                "cycle_min": float(sig["cycle_min"]),
                "green_ratio": float(sig["green_ratio"]),
                "red_id": red_id,
                "amber_id": amb_id,
                "green_id": grn_id,
            })

        sig_note = "Signal Phase: Live Phase Control" if self.phase_controlled else "Signals: Average Webster Delay"
        self.canvas.create_text(
            14,
            12,
            text=f"{SCHEMATIC_LAYOUTS[layout]}  •  10.0 km Linear Corridor  •  {sig_note}",
            fill="#334155",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
            tags="road",
        )

    def _draw_car(self, car: DecorativeCarState, geom: RouteGeometry) -> None:
        x, y = geom.lane_point(car.distance_km, car.direction, lane_offset_px=20.0)
        hx, hy = geom.heading_at(car.distance_km, car.direction)
        nx, ny = -hy, hx
        fill = CAR_COLORS[car.color_index % len(CAR_COLORS)]
        body = [c for a, b in ((10.5, 4.8), (10.5, -4.8), (-10.5, -4.8), (-10.5, 4.8)) for c in (x + hx * a + nx * b, y + hy * a + ny * b)]
        self.canvas.create_polygon(*body, fill=fill, outline="#1e293b", width=1.2, tags="vehicles")
        front_glass = [c for a, b in ((5.5, 3.6), (5.5, -3.6), (1.5, -3.6), (1.5, 3.6)) for c in (x + hx * a + nx * b, y + hy * a + ny * b)]
        rear_glass = [c for a, b in ((-3.0, 3.4), (-3.0, -3.4), (-6.5, -3.4), (-6.5, 3.4)) for c in (x + hx * a + nx * b, y + hy * a + ny * b)]
        self.canvas.create_polygon(*front_glass, fill="#cbd5e1", outline="", tags="vehicles")
        self.canvas.create_polygon(*rear_glass, fill="#94a3b8", outline="", tags="vehicles")
        for across in (-3.0, 3.0):
            fx, fy = x + hx * 10.2 + nx * across, y + hy * 10.2 + ny * across
            rx, ry = x - hx * 10.2 + nx * across, y - hy * 10.2 + ny * across
            self.canvas.create_oval(fx - 1.2, fy - 1.2, fx + 1.2, fy + 1.2, fill="#fef08a", outline="", tags="vehicles")
            self.canvas.create_oval(rx - 1.2, ry - 1.2, rx + 1.2, ry + 1.2, fill="#ef4444", outline="", tags="vehicles")

    def _draw_bus(self, bus: BusFrameState, geom: RouteGeometry) -> None:
        terminal_parked = bus.status in ("layover", "finished") or (
            bus.status == "dwelling" and bus.current_stop_id in ("ST01", "ST20")
        )
        lane_off = 34.0 if terminal_parked else (28.0 if bus.status == "dwelling" else 20.0)
        x, y = geom.lane_point(bus.distance_km, bus.direction, lane_offset_px=lane_off)
        hx, hy = geom.heading_at(bus.distance_km, bus.direction)
        nx, ny = -hy, hx
        if terminal_parked:
            slot = max(0, (int(bus.bus_id[1:]) - 1) // 2)
            x += hx * slot * 46.0
            y += hy * slot * 46.0

        status_color = {
            "in_transit": PALETTE["bus_transit"],
            "dwelling": PALETTE["bus_dwelling"],
            "layover": PALETTE["bus_layover"],
            "finished": PALETTE["bus_finished"],
        }.get(bus.status, PALETTE["bus_transit"])

        if bus.waiting_at_signal:
            self.canvas.create_oval(x - 25, y - 16, x + 25, y + 16, outline=PALETTE["signal_red"], width=2.8, tags="vehicles")

        for along in (-14.0, 14.0):
            for across in (-9.2, 9.2):
                wx, wy = x + hx * along + nx * across, y + hy * along + ny * across
                self.canvas.create_oval(wx - 2.6, wy - 2.6, wx + 2.6, wy + 2.6, fill="#0f172a", outline="", tags="vehicles")

        body = [c for a, b in ((22.0, 8.8), (22.0, -8.8), (-22.0, -8.8), (-22.0, 8.8)) for c in (x + hx * a + nx * b, y + hy * a + ny * b)]
        self.canvas.create_polygon(*body, fill=status_color, outline=PALETTE["bus_outline"], width=1.8, tags="vehicles")

        windshield = [c for a, b in ((20.2, 7.0), (20.2, -7.0), (14.5, -7.0), (14.5, 7.0)) for c in (x + hx * a + nx * b, y + hy * a + ny * b)]
        self.canvas.create_polygon(*windshield, fill=PALETTE["bus_glass"], outline="#0f172a", width=0.8, tags="vehicles")

        for along in (7.0, -2.0, -11.0):
            pane = [c for a, b in ((along + 3.5, 5.5), (along + 3.5, -5.5), (along - 3.5, -5.5), (along - 3.5, 5.5)) for c in (x + hx * a + nx * b, y + hy * a + ny * b)]
            self.canvas.create_polygon(*pane, fill="#e0f2fe", outline="#64748b", width=0.7, tags="vehicles")

        for across in (-5.0, 5.0):
            fx, fy = x + hx * 21.5 + nx * across, y + hy * 21.5 + ny * across
            rx, ry = x - hx * 21.5 + nx * across, y - hy * 21.5 + ny * across
            self.canvas.create_oval(fx - 1.6, fy - 1.6, fx + 1.6, fy + 1.6, fill="#fef08a", outline="", tags="vehicles")
            self.canvas.create_oval(rx - 1.6, ry - 1.6, rx + 1.6, ry + 1.6, fill="#ef4444", outline="", tags="vehicles")

        # Bus ID & passenger load pill
        badge = f"{bus.bus_id}  {bus.passenger_count}/{bus.capacity}"
        self.canvas.create_rectangle(x - 28, y + 12, x + 28, y + 25, fill="#0f172a", outline="#38bdf8", width=1, tags="vehicles")
        self.canvas.create_text(x, y + 18.5, text=badge, fill="#f8fafc", font=("Consolas", 7, "bold"), tags="vehicles")

        # Clear stopping-reason badge above the bus
        if bus.waiting_at_signal:
            self.canvas.create_rectangle(x - 32, y - 27, x + 32, y - 14, fill="#b91c1c", outline="#fecaca", width=1, tags="vehicles")
            self.canvas.create_text(x, y - 20.5, text="Red Signal", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="vehicles")
        elif bus.status == "dwelling" and bus.current_stop_id:
            self.canvas.create_rectangle(x - 32, y - 27, x + 32, y - 14, fill="#be123c", outline="#fecdd3", width=1, tags="vehicles")
            self.canvas.create_text(x, y - 20.5, text=f"Stop {bus.current_stop_id}", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="vehicles")
        elif bus.status == "layover" and bus.current_stop_id:
            self.canvas.create_rectangle(x - 36, y - 27, x + 36, y - 14, fill="#0f766e", outline="#99f6e4", width=1, tags="vehicles")
            self.canvas.create_text(x, y - 20.5, text=f"Layover {bus.current_stop_id}", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="vehicles")

    def _update_signals(self, time_min: float) -> None:
        for sig in self.signal_items:
            phase = evaluate_signal_phase(
                time_min,
                sig["segment_index"],
                sig["direction"],
                sig["cycle_min"],
                sig["green_ratio"],
                phase_controlled=self.phase_controlled,
            )
            self.canvas.itemconfigure(sig["red_id"], fill=PALETTE["signal_red"] if phase == "red" else PALETTE["signal_off"])
            self.canvas.itemconfigure(sig["amber_id"], fill=PALETTE["signal_amber"] if phase == "amber" else (PALETTE["signal_avg"] if phase == "average_delay" else PALETTE["signal_off"]))
            self.canvas.itemconfigure(sig["green_id"], fill=PALETTE["signal_green"] if phase == "green" else PALETTE["signal_off"])

    def _render_frame(self, time_min: float) -> None:
        if self.geometry is None:
            return
        self.canvas.delete("vehicles")
        self._update_signals(time_min)

        bus_states = self.interpolator.state_at(time_min)
        expanded_sigs = expand_bidirectional_signals(self.route_data.get("signals", []))
        cars = compute_decorative_cars(
            time_min,
            bus_states,
            car_count=self.decorative_car_count,
            signals=expanded_sigs,
            phase_controlled=self.phase_controlled,
        )
        for car in cars:
            self._draw_car(car, self.geometry)
        for bus in bus_states:
            self._draw_bus(bus, self.geometry)

        self.clock_text_var.set(f"Sim Time: {time_min:6.2f} / {self.interpolator.duration_min:.1f} min")

    def _toggle_play(self) -> None:
        if self.is_playing:
            self._stop()
        else:
            self.is_playing = True
            self.play_btn.config(text="Pause")
            self._tick()

    def _stop(self) -> None:
        self.is_playing = False
        self.play_btn.config(text="Play")
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
            self._after_id = None

    def _restart(self) -> None:
        self._stop()
        self._set_time(0.0)

    def _set_time(self, t: float) -> None:
        clamped = min(self.interpolator.duration_min, max(0.0, float(t)))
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
            self._stop()
        self._render_frame(float(value_str))

    def _tick(self) -> None:
        if not self.is_playing:
            return
        speed = float(self.speed_var.get().replace("x", ""))
        next_t = self.time_var.get() + 0.05 * speed
        if next_t > self.interpolator.duration_min:
            next_t = 0.0
        self._set_time(next_t)
        self._after_id = self.root.after(33, self._tick)


def launch_v2(
    input_json: Path | None = None,
    layout: str = "urban_corridor",
    decorative_cars: int = 12,
) -> None:
    """Launch Top-Down 2D Visualization V2."""
    if tk is None:
        raise RuntimeError("Tkinter is required to launch Visualization V2.")
    output, route_data, source_label, params = load_or_run_simulation_output(
        input_json, layout_key=layout
    )
    root = tk.Tk()
    TopDownVisualizationV2(
        root,
        output,
        route_data,
        initial_layout=layout,
        source_label=source_label,
        initial_params=params,
        decorative_car_count=decorative_cars,
    )
    root.mainloop()
