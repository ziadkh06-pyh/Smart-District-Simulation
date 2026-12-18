"""Minimal Dark Graphite live-state monitor for Levels 1–5 (Phase B1).

Answers one question only: "What is happening in the simulation right now?"

Compact width (240 px default, adapting down to 220 px on smaller windows) so
the simulation visualization remains the dominant workspace.

Consistent two-section layout across all five levels:
  - LIVE NOW: simulation time and essential instantaneous KPIs.
  - OPERATIONAL STATUS: compact current-state breakdown of fleet, traffic,
    bus lines, or signals.

Contains ZERO full-run averages, ZERO cumulative/historical totals, ZERO raw
controller debug counters, and ZERO fabricated metrics. Unavailable values
always render as ``—``. Full-run analytics in ``app.session.metrics`` and
``app.session.simulation_output`` remain untouched for Phase B2.
"""

from __future__ import annotations

import tkinter as tk
from typing import Any

from .design_system import FONTS, PALETTE
from .tooltips import attach_tooltip


STATE_TONES: dict[str, tuple[str, str, str]] = {
    "READY": (PALETTE["neutral_bg"], PALETTE["ink_secondary"], PALETTE["neutral_border"]),
    "PLAYING": (PALETTE["ready_bg"], PALETTE["ready_fg"], PALETTE["accent_border"]),
    "RUNNING": (PALETTE["ready_bg"], PALETTE["ready_fg"], PALETTE["accent_border"]),
    "STARTING": (PALETTE["pending_bg"], PALETTE["pending_fg"], PALETTE["amber_border"]),
    "PAUSED": (PALETTE["pending_bg"], PALETTE["pending_fg"], PALETTE["amber_border"]),
    "FINISHED": (PALETTE["neutral_bg"], PALETTE["accent_text"], PALETTE["accent_border"]),
    "STOPPED": (PALETTE["neutral_bg"], PALETTE["ink_muted"], PALETTE["neutral_border"]),
    "ERROR": ("#362226", "#F87171", "#573239"),
}


class UnifiedLiveDashboard(tk.Frame):
    """Minimal compact Dark Graphite live-state monitor."""

    DEFAULT_WIDTH = 240
    MIN_WIDTH = 220

    def __init__(
        self,
        parent: tk.Misc,
        *,
        mode: str,
        external_vars: dict[str, tk.StringVar] | None = None,
    ) -> None:
        p = PALETTE
        outer_pady = 4 if mode == "level5" else 8
        dashboard_width = 320 if mode == "level5" else self.DEFAULT_WIDTH
        super().__init__(parent, bg=p["topbar"], width=dashboard_width, padx=10, pady=outer_pady)
        self.pack_propagate(False)
        self.mode = mode  # "corridor" (L1-L3), "x_junction" (L4), or "level5" (SUMO)
        self._external_vars = external_vars or {}
        self._owned_vars: dict[str, tk.StringVar] = {}
        self._trace_handles: list[tuple[tk.StringVar, str]] = []
        self._default_width = dashboard_width
        self._min_width = 280 if mode == "level5" else self.MIN_WIDTH
        self._current_width = dashboard_width
        self._state_label: tk.Label | None = None
        self._layout_parent: tk.Misc = self

        if mode == "level5":
            scroll_host = tk.Frame(self, bg=p["topbar"])
            scroll_host.pack(fill="both", expand=True)
            self._scroll_canvas = tk.Canvas(
                scroll_host,
                bg=p["topbar"],
                highlightthickness=0,
                borderwidth=0,
            )
            self._scrollbar = tk.Scrollbar(
                scroll_host,
                orient="vertical",
                command=self._scroll_canvas.yview,
                bg=p["surface_elevated"],
                troughcolor=p["surface_recessed"],
                activebackground=p["border"],
                highlightthickness=0,
                borderwidth=0,
                width=9,
            )
            self._scroll_canvas.configure(yscrollcommand=self._scrollbar.set)
            self._scrollbar.pack(side="right", fill="y")
            self._scroll_canvas.pack(side="left", fill="both", expand=True)
            self._layout_parent = tk.Frame(self._scroll_canvas, bg=p["topbar"])
            self._scroll_window = self._scroll_canvas.create_window(
                (0, 0),
                window=self._layout_parent,
                anchor="nw",
            )
            self._layout_parent.bind("<Configure>", self._update_scroll_region)
            self._scroll_canvas.bind("<Configure>", self._resize_scroll_content)

        self._build_layout()

    def _update_scroll_region(self, _event: Any = None) -> None:
        if self.mode == "level5":
            self._scroll_canvas.configure(scrollregion=self._scroll_canvas.bbox("all"))

    def _resize_scroll_content(self, event: tk.Event) -> None:
        if self.mode == "level5":
            self._scroll_canvas.itemconfigure(self._scroll_window, width=event.width)

    def _var(self, key: str, default: str = "—") -> tk.StringVar:
        if key in self._external_vars:
            return self._external_vars[key]
        if key not in self._owned_vars:
            self._owned_vars[key] = tk.StringVar(master=self, value=default)
        return self._owned_vars[key]

    def set_value(self, key: str, value: str) -> None:
        var = self._owned_vars.get(key) or self._external_vars.get(key)
        if var is not None and var.get() != value:
            var.set(value)

    def set_operational_state(self, state: str) -> None:
        key = state.upper().strip()
        self.set_value("op_state", key)
        if self._state_label is not None:
            bg, fg, border = STATE_TONES.get(key, STATE_TONES["READY"])
            self._state_label.configure(bg=bg, fg=fg, highlightbackground=border)

    def adapt_to_available_width(self, container_width: int) -> None:
        """Keep ~240 px on desktop widths and adapt smoothly down to 220 px."""
        if container_width <= 1:
            return
        if container_width >= 960:
            target = self._default_width
        elif container_width >= 760:
            ratio = 0.30 if self.mode == "level5" else 0.24
            target = max(self._min_width, min(self._default_width, int(container_width * ratio)))
        else:
            target = self._min_width
        if target != self._current_width:
            self._current_width = target
            self.configure(width=target)

    def _build_layout(self) -> None:
        p = PALETTE
        parent = self._layout_parent

        # ── Header ────────────────────────────────────────────────────────
        head = tk.Frame(parent, bg=p["topbar"])
        head.pack(fill="x")
        tk.Label(
            head,
            text="Live Monitor",
            bg=p["topbar"],
            fg=p["ink_muted"],
            font=FONTS["overline"],
            anchor="w",
        ).pack(side="left")

        bg, fg, border = STATE_TONES["READY"]
        self._state_label = tk.Label(
            head,
            textvariable=self._var("op_state", "READY"),
            bg=bg,
            fg=fg,
            font=FONTS["mono_xs"],
            padx=6,
            pady=1,
            highlightthickness=1,
            highlightbackground=border,
        )
        self._state_label.pack(side="right")

        tk.Label(
            parent,
            textvariable=self._var("subtitle", ""),
            bg=p["topbar"],
            fg=p["accent_text"],
            font=FONTS["mono_xs"] if self.mode == "level5" else FONTS["caption"],
            anchor="w",
            wraplength=298 if self.mode == "level5" else 218,
            justify="left",
        ).pack(fill="x", pady=(1, 2) if self.mode == "level5" else (2, 6))

        # ── Section 1: LIVE NOW (Instantaneous 2x2 KPI Grid) ──────────────
        if self.mode != "level5":
            live_hdr = tk.Frame(parent, bg=p["topbar"])
            live_hdr.pack(fill="x", pady=(0, 3))
            tk.Label(live_hdr, text="Right Now", bg=p["topbar"], fg=p["ink_muted"], font=FONTS["overline"]).pack(side="left")

        grid = tk.Frame(parent, bg=p["topbar"])
        grid.pack(fill="x", pady=(0, 1) if self.mode == "level5" else (0, 4))

        if self.mode == "level5":
            tiles = (
                (0, 0, "Simulation Time", "sim_time", p["ink"]),
                (0, 1, "Active Buses", "active_buses", p["accent_text"]),
            )
        elif self.mode == "x_junction":
            tiles = (
                (0, 0, "Simulation Time", "sim_time", p["ink"]),
                (0, 1, "Buses in Service", "active_buses", p["ink"]),
                (1, 0, "Buses Waiting at Signals", "signal_waiting", p["ink_secondary"]),
                (1, 1, "Current Signal Phase", "signal_phase", p["accent_text"]),
            )
        else:
            tiles = (
                (0, 0, "Simulation Time", "sim_time", p["ink"]),
                (0, 1, "Buses in Service", "active_buses", p["ink"]),
                (1, 0, "Passengers Waiting at Stops", "waiting_queue", p["ink_secondary"]),
                (1, 1, "Onboard Passengers", "onboard_pax", p["accent_text"]),
            )

        tile_pady = 2 if self.mode == "level5" else 4
        tile_gap = 2 if self.mode == "level5" else 4
        for r, c, title, key, fg_col in tiles:
            tile = tk.Frame(
                grid,
                bg=p["surface"],
                highlightthickness=1,
                highlightbackground=p["border_subtle"],
                padx=6,
                pady=tile_pady,
            )
            tile.grid(
                row=r,
                column=c,
                sticky="nsew",
                padx=(0, 4 if c == 0 else 0),
                pady=(0, tile_gap if r == 0 else 0),
            )
            tk.Label(tile, text=title, bg=p["surface"], fg=p["ink_muted"], font=FONTS["mono_xs"], anchor="w",
                     wraplength=96, justify="left").pack(
                fill="x"
            )
            tk.Label(
                tile,
                textvariable=self._var(key, "—"),
                bg=p["surface"],
                fg=fg_col,
                font=FONTS["mono_sm"],
                anchor="w",
            ).pack(fill="x", pady=(0 if self.mode == "level5" else 1, 0))
            grid.columnconfigure(c, weight=1, uniform="kpi")

        # ── Section 2: OPERATIONAL STATUS (Current Live State Only) ───────
        footer_var = self._var("footer_note", "")
        if self.mode == "level5":
            self._build_level5_status()
        elif self.mode == "x_junction":
            self._build_level4_status()
        else:
            self._build_corridor_status()

        if self.mode != "level5":
            # Level 4's no-passenger caveat is its most important semantic
            # fact; render it in the pending/amber tone instead of faint grey.
            footer_bg = p["pending_bg"] if self.mode == "x_junction" else p["topbar"]
            footer_fg = p["pending_fg"] if self.mode == "x_junction" else p["ink_faint"]
            tk.Label(
                parent,
                textvariable=footer_var,
                bg=footer_bg,
                fg=footer_fg,
                font=FONTS["mono_xs"],
                anchor="w",
                wraplength=218,
                justify="left",
                padx=4,
                pady=2,
            ).pack(fill="x", side="bottom", pady=6)

    def _section(self, title: str) -> tk.Frame:
        p = PALETTE
        hdr = tk.Frame(self._layout_parent, bg=p["topbar"])
        hdr.pack(fill="x", pady=(2, 0) if self.mode == "level5" else (6, 3))
        tk.Label(hdr, text=title, bg=p["topbar"], fg=p["ink_muted"], font=FONTS["overline"], anchor="w").pack(
            side="left"
        )
        box = tk.Frame(
            self._layout_parent,
            bg=p["surface"],
            highlightthickness=1,
            highlightbackground=p["border_subtle"],
            padx=8,
            pady=2 if self.mode == "level5" else 4,
        )
        box.pack(fill="x")
        return box

    def _row(
        self,
        box: tk.Misc,
        label: str,
        key: str,
        default: str = "—",
        *,
        val_fg: str | None = None,
        dot_color: str | None = None,
        label_wraplength: int = 112,
    ) -> None:
        p = PALETTE
        box_bg = str(box.cget("bg"))
        row = tk.Frame(box, bg=box_bg)
        row.pack(fill="x", pady=0 if self.mode == "level5" else 1)
        if dot_color is not None:
            tk.Label(row, text="●", bg=box_bg, fg=dot_color, font=FONTS["caption"]).pack(side="left", padx=(0, 4))
        tk.Label(row, text=label, bg=box_bg, fg=p["ink_secondary"], font=FONTS["caption"], anchor="w",
                 wraplength=label_wraplength, justify="left").pack(side="left", fill="x", expand=True)
        tk.Label(
            row,
            textvariable=self._var(key, default),
            bg=box_bg,
            fg=val_fg or p["ink"],
            font=FONTS["mono_sm"],
            anchor="e",
            wraplength=168,
            justify="right",
        ).pack(side="right")

    def _build_corridor_status(self) -> None:
        box = self._section("Current Bus Status")
        self._row(box, "Buses Travelling", "in_transit", "0")
        self._row(box, "Buses Stopped at Stops", "dwelling", "0")
        self._row(box, "Buses Waiting at Signals", "at_signal", "0")
        self._row(box, "Buses Idle at Terminals", "at_layover", "0")
        self.set_value("footer_note", "Live state only · Decorative cars excluded.")

    def _build_level4_status(self) -> None:
        p = PALETTE
        box = self._section("Current Bus Status")
        self._row(box, "Buses Travelling", "in_transit", "0")
        self._row(box, "Buses Stopped at Stops", "dwelling", "0")
        self._row(box, "Buses Waiting at Signals", "at_signal", "0")
        self._row(box, "Buses Idle at Terminals", "at_layover", "0")
        self._row(box, "Buses by Route", "route_status", "R1:0 R2:0 R3:0", val_fg=p["accent_text"], label_wraplength=88)
        self.set_value("footer_note", "Deterministic timetable · Passenger Demand Not Simulated.")

    def _build_level5_status(self) -> None:
        p = PALETTE
        parent = self._layout_parent
        # Passenger information comes before the lower-priority traffic details.
        pax_hdr = tk.Frame(parent, bg=p["topbar"])
        pax_hdr.pack(fill="x", pady=(3, 1))
        tk.Label(
            pax_hdr,
            text="Passenger Overview",
            bg=p["topbar"],
            fg=p["ink_muted"],
            font=FONTS["overline"],
            anchor="w",
        ).pack(side="left")

        self._pax_box = tk.Frame(
            parent,
            bg=p["surface"],
            highlightthickness=1,
            highlightbackground=p["border_subtle"],
            padx=6,
            pady=2,
        )
        self._pax_box.pack(fill="x")

        status_row = tk.Frame(self._pax_box, bg=p["surface"])
        status_row.pack(fill="x", pady=(0, 2))
        self._pax_badge = tk.Label(
            status_row,
            textvariable=self._var("pax_badge", "Disabled"),
            bg=p["surface"],
            fg=p["ink_faint"],
            font=FONTS["mono_xs"],
            anchor="w",
        )
        self._pax_badge.pack(side="left")
        attach_tooltip(
            self._pax_badge,
            "Reconciled means observed departures equal walking + waiting + onboard + completed + failed or removed passengers. Walking may be derived as a residual when explicit walking observations are unavailable.",
        )

        # Exactly two persistent aggregate passenger count cards.
        pax_grid = tk.Frame(self._pax_box, bg=p["surface"])
        pax_grid.pack(fill="x", pady=(1, 0))
        pax_tiles = (
            ("Total Waiting Passengers", "pax_waiting", p["ink"]),
            ("Total Onboard Passengers", "pax_onboard", p["accent_text"]),
        )
        self._passenger_total_vars: dict[str, tk.StringVar] = {}
        for c, (title, key, fg_col) in enumerate(pax_tiles):
            cell = tk.Frame(
                pax_grid,
                bg=p["topbar"],
                highlightthickness=1,
                highlightbackground=p["border_subtle"],
                padx=5,
                pady=1,
            )
            cell.grid(row=0, column=c, sticky="nsew", padx=(0, 3 if c == 0 else 0))
            tk.Label(
                cell,
                text=title,
                bg=p["topbar"],
                fg=p["ink_muted"],
                font=FONTS["mono_xs"],
                anchor="w",
                wraplength=130,
                justify="left",
            ).pack(fill="x")
            value_var = self._var(key, "—")
            self._passenger_total_vars[key] = value_var
            tk.Label(
                cell,
                textvariable=value_var,
                bg=p["topbar"],
                fg=fg_col,
                font=FONTS["kpi"],
                anchor="w",
            ).pack(fill="x")
            pax_grid.columnconfigure(c, weight=1, uniform="pax_kpi")

        lines = self._section("Bus Line Operations")
        self._row(lines, "B1", "b1", "—", val_fg=p["amber_text"], dot_color="#E5A34B")
        self._row(lines, "B2", "b2", "—", val_fg="#38BDF8", dot_color="#06B6D4")
        self._row(lines, "B3", "b3", "—", val_fg="#E879F9", dot_color="#D946EF")

    def set_level5_passenger_view(
        self,
        *,
        enabled_with_data: bool,
        badge_text: str,
        badge_tone: str = "muted",
        message_text: str = "",
    ) -> None:
        """Update the passenger status badge without rebuilding the two total cards."""
        if self.mode != "level5":
            return
        p = PALETTE
        tone_fg = {
            "ok": p["accent_text"],
            "warn": p["amber_text"],
            "error": "#F87171",
            "muted": p["ink_faint"],
        }.get(badge_tone, p["ink_faint"])
        self.set_value("pax_badge", badge_text)
        if hasattr(self, "_pax_badge"):
            self._pax_badge.configure(fg=tone_fg)

        if enabled_with_data:
            self.set_value("footer_note", "Live SUMO state · Cars, buses and passengers.")
        else:
            badge_state = badge_text.lower()
            if "passengers off" in badge_state:
                footer = "Live SUMO state · Passengers are off."
            elif "ready" in badge_state:
                footer = "Live SUMO state · Passenger demand is on; awaiting data."
            else:
                footer = "Live SUMO state · Passenger totals unavailable."
            self.set_value("footer_note", footer)

    # ── Data Binders (Strictly Instantaneous Real Sources) ────────────────
    def update_from_urban_app(self, app: Any) -> None:
        """Refresh instantaneous live variables from an UrbanVisualizationApp."""
        time_min = float(app.time_var.get())
        duration_min = float(app.bus_interp.duration_min)
        self.set_value("sim_time", f"{time_min:.1f} / {duration_min:.0f}m")

        if getattr(app, "is_playing", False):
            self.set_operational_state("PLAYING")
        elif getattr(app, "has_started", False) and time_min >= duration_min - 1e-6:
            self.set_operational_state("FINISHED")
        elif getattr(app, "has_started", False):
            self.set_operational_state("PAUSED")
        else:
            self.set_operational_state("READY")

        if self.mode == "x_junction" and app.session.level4_sim is not None:
            from visualization.level4_network import evaluate_level4_signal_phases

            l4 = app.session.level4_sim.summary_metrics(time_min)
            sig = evaluate_level4_signal_phases(time_min)
            phase_short = {
                "EW Through": "EW Green",
                "EW Amber": "EW Amber",
                "R3 E->S Left": "R3 Left",
                "R3 E->S Amber": "R3 Amber",
                "NS + S->E Right": "NS Green",
                "NS + S->E Amber": "NS Amber",
                "All-Pedestrian": "All-Ped",
                "All-Red Clearance": "All-Red",
                "Ped Clearance": "All-Red",
            }.get(sig.phase_name, sig.phase_name)

            self.set_value("subtitle", "Four-Way Junction · 6 Buses, R1–R3")
            self.set_value("active_buses", f"{l4['active_buses']} / {l4['total_buses']}")
            self.set_value("signal_waiting", f"{l4.get('signal_waiting_buses', 0)}")
            self.set_value("signal_phase", phase_short)

            rs = l4["route_status"]
            in_t = sum(rs[r]["in_transit"] for r in ("R1", "R2", "R3"))
            dw = sum(rs[r]["dwelling"] for r in ("R1", "R2", "R3"))
            self.set_value("in_transit", f"{in_t}")
            self.set_value("dwelling", f"{dw}")
            self.set_value("at_signal", f"{l4.get('signal_waiting_buses', 0)}")
            self.set_value("at_layover", f"{l4['layover_buses']}")
            self.set_value(
                "route_status",
                " ".join(f"{r}:{rs[r]['in_transit'] + rs[r]['dwelling']}" for r in ("R1", "R2", "R3")),
            )
            return

        # Levels 1–3 (SimPy corridor — strictly instantaneous state at time_min)
        ui_meta = app.ui_meta or {}
        sid = str(ui_meta.get("scenario_id", "S0"))
        self.set_value("subtitle", f"Scenario {sid} · {app.session.source_label}")

        bus_states = app.bus_interp.state_at(time_min)
        in_t = sum(1 for b in bus_states if b.status == "in_transit")
        dw = sum(1 for b in bus_states if b.status == "dwelling")
        lay = sum(1 for b in bus_states if b.status == "layover")
        sig_w = sum(1 for b in bus_states if b.waiting_at_signal)
        onboard = sum(int(b.passenger_count) for b in bus_states)
        queues = app.queue_interp.queues_at(time_min)
        waiting_q = sum(
            int(q[0]) + int(q[1]) if isinstance(q, (tuple, list)) else int(q.get("total", 0))
            for q in queues.values()
        )

        self.set_value("active_buses", f"{in_t + dw} / {len(bus_states)}")
        self.set_value("waiting_queue", f"{waiting_q}")
        self.set_value("onboard_pax", f"{onboard}")
        self.set_value("in_transit", f"{in_t}")
        self.set_value("dwelling", f"{dw}")
        self.set_value("at_signal", f"{sig_w}")
        self.set_value("at_layover", f"{lay}")

    def attach_urban_app(self, app: Any) -> None:
        """Observe clock_var, source_var, and playback button states cleanly."""
        self.detach()
        self.update_from_urban_app(app)

        def _on_update(*_args: Any) -> None:
            if self.winfo_exists() and getattr(app, "_lifecycle_active", True):
                self.update_from_urban_app(app)

        for var in (app.clock_var, app.source_var):
            tid = var.trace_add("write", _on_update)
            self._trace_handles.append((var, tid))

        for btn_name in ("start_btn", "pause_btn"):
            btn = getattr(app, btn_name, None)
            if btn is not None:
                btn.bind("<ButtonRelease-1>", lambda _e: self.after_idle(_on_update), add="+")

    def detach(self) -> None:
        for var, tid in self._trace_handles:
            try:
                var.trace_remove("write", tid)
            except tk.TclError:
                pass
        self._trace_handles.clear()


__all__ = ["UnifiedLiveDashboard"]
