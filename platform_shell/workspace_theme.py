"""Dark Graphite Engineering UI unification for embedded Levels 1–4 workspaces.

Applies the platform's Dark Graphite palette, typography, single-row Scenario
/ Deterministic Baseline bar, collapsible ``Scenario Settings`` drawer,
minimal zoom + ``Fit View`` controls, and mounts ``UnifiedLiveDashboard``
without modifying ``visualization/urban_app.py`` or ``visualization/urban_renderer.py``.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any

from .design_system import FONTS, Hairline, PALETTE
from .live_dashboard import UnifiedLiveDashboard


_LEGACY_UI_BG = "#0f172a"
_LEGACY_BAR_BG = "#1e293b"
_LEGACY_TOOLBAR_BG = "#263348"
_LEGACY_BTN_BG = "#334155"
_LEGACY_BTN_ALT_BG = "#475569"
_LEGACY_GREEN = "#10b981"
_LEGACY_BLUE = "#0ea5e9"
_LEGACY_METRICS_FG = "#93c5fd"


def apply_dark_graphite_to_urban_app(app: Any) -> UnifiedLiveDashboard:
    """Restyle UrbanVisualizationApp chrome and mount the unified side dashboard."""
    container: tk.Misc = app.container
    canvas: tk.Canvas = app.canvas
    p = PALETTE

    try:
        container.configure(bg=p["canvas"])
    except tk.TclError:
        pass

    def _style_widget(widget: tk.Misc) -> None:
        if widget is canvas:
            return

        wclass = widget.winfo_class()

        if wclass == "Frame":
            cur_bg = str(widget.cget("bg")).lower()
            if cur_bg == _LEGACY_UI_BG:
                widget.configure(bg=p["canvas"])
            elif cur_bg == _LEGACY_BAR_BG:
                widget.configure(bg=p["topbar"])
            elif cur_bg == _LEGACY_TOOLBAR_BG:
                widget.configure(bg=p["surface"])

        elif wclass == "Label":
            cur_bg = str(widget.cget("bg")).lower()
            cur_fg = str(widget.cget("fg")).lower()
            textvar = str(widget.cget("textvariable"))

            if cur_bg == _LEGACY_BTN_BG:
                widget.configure(
                    bg=p["neutral_bg"],
                    fg=p["ink_secondary"],
                    font=FONTS["mono_sm"],
                    highlightthickness=1,
                    highlightbackground=p["border"],
                )
            elif cur_fg == _LEGACY_METRICS_FG or (textvar and textvar == str(app.metrics_var)):
                widget.configure(
                    bg=p["surface_recessed"],
                    fg=p["accent_text"],
                    font=FONTS["mono_sm"],
                )
            else:
                if cur_bg == _LEGACY_BAR_BG:
                    widget.configure(bg=p["topbar"])
                elif cur_bg == _LEGACY_TOOLBAR_BG:
                    widget.configure(bg=p["surface"])
                elif cur_bg == _LEGACY_UI_BG:
                    widget.configure(bg=p["canvas"])

                if cur_fg == "#f8fafc":
                    widget.configure(fg=p["ink"])
                elif cur_fg == "#cbd5e1":
                    widget.configure(fg=p["ink_secondary"])
                elif cur_fg == "#94a3b8":
                    widget.configure(fg=p["ink_muted"])

        elif wclass == "Button":
            cur_bg = str(widget.cget("bg")).lower()
            state = str(widget.cget("state"))
            if widget is getattr(app, "run_btn", None) or cur_bg == _LEGACY_GREEN:
                if state == "disabled":
                    widget.configure(
                        bg=p["surface_recessed"],
                        fg=p["ink_faint"],
                        disabledforeground=p["ink_faint"],
                        activebackground=p["surface_recessed"],
                        activeforeground=p["ink_faint"],
                        highlightthickness=1,
                        highlightbackground=p["border_subtle"],
                    )
                else:
                    widget.configure(
                        bg=p["accent"],
                        fg=p["accent_fg"],
                        activebackground=p["accent_hover"],
                        activeforeground=p["accent_fg"],
                        disabledforeground=p["ink_faint"],
                        highlightthickness=0,
                    )
            elif widget is getattr(app, "start_btn", None) or cur_bg == _LEGACY_BLUE:
                widget.configure(
                    bg=p["accent"],
                    fg=p["accent_fg"],
                    activebackground=p["accent_hover"],
                    activeforeground=p["accent_fg"],
                    disabledforeground=p["ink_faint"],
                    highlightthickness=0,
                )
            elif cur_bg in (_LEGACY_BTN_BG, _LEGACY_BTN_ALT_BG):
                widget.configure(
                    bg=p["surface_elevated"],
                    fg=p["ink"],
                    activebackground="#34414F",
                    activeforeground=p["ink"],
                    disabledforeground=p["ink_faint"],
                    highlightthickness=1,
                    highlightbackground=p["border"],
                )

        elif wclass == "Spinbox":
            widget.configure(
                bg=p["surface_recessed"],
                fg=p["ink"],
                insertbackground=p["ink"],
                buttonbackground=p["surface_elevated"],
                disabledbackground=p["surface_recessed"],
                disabledforeground=p["ink_faint"],
                readonlybackground=p["surface_recessed"],
                relief="flat",
                highlightthickness=1,
                highlightbackground=p["border"],
            )

        for child in widget.winfo_children():
            _style_widget(child)

    _style_widget(container)

    # container.pack_slaves() order from UrbanVisualizationApp._build_ui():
    # [0]=header, [1]=config, [2]=viewport_bar, [3]=canvas_wrap, [4]=bottom
    slaves = list(container.pack_slaves())
    config_host = slaves[1] if len(slaves) >= 2 else None
    viewport_bar = slaves[2] if len(slaves) >= 3 else None
    canvas_wrap = canvas.master
    bottom = slaves[-1] if slaves else None

    # Hide legacy viewport_bar (removes redundant ← → pan & duplicate Reset View);
    # compact Zoom (- / 100% / +) + Fit View are placed inline in the unified bar.
    if viewport_bar is not None and viewport_bar is not canvas_wrap:
        viewport_bar.pack_forget()

    is_level4 = getattr(app, "layout_mode", "straight") == "x_junction"
    if config_host is not None:
        config_host.configure(bg=p["surface"], padx=12, pady=5)
        green_frame = getattr(app, "green_frame", None)
        if is_level4 and green_frame is not None:
            green_frame.pack_forget()

        row_one = getattr(app, "config_row_one", None)
        row_two = getattr(app, "config_row_two", None)
        if row_one is not None and row_two is not None:
            if is_level4:
                row_one.pack_forget()
                row_two.pack_forget()
                _build_level4_unified_bar(config_host, app)
            else:
                _build_corridor_unified_bar(config_host, app, row_one, row_two)

    if bottom is not None and bottom is not canvas_wrap:
        for child in bottom.winfo_children():
            for leaf in child.winfo_children():
                if leaf.winfo_class() == "Label" and str(leaf.cget("textvariable")) == str(app.metrics_var):
                    child.pack_forget()
                    break
        canvas_wrap.pack_forget()
        bottom.pack_forget()
        bottom.pack(side="bottom", fill="x")

    dash_mode = "x_junction" if is_level4 else "corridor"
    dashboard = UnifiedLiveDashboard(container, mode=dash_mode)
    dashboard.pack(side="right", fill="y")
    Hairline(container, orient="vertical", color=p["border"]).pack(side="right", fill="y")
    canvas_wrap.pack(side="left", fill="both", expand=True)

    dashboard.attach_urban_app(app)
    # The platform page creates the observer before its initial engine call.
    # Standalone theme mounts still get an observer for subsequent reruns.
    persistence = getattr(app, "run_lifecycle_observer", None)
    if persistence is None:
        from .urban_run_persistence import UrbanRunPersistence

        persistence = UrbanRunPersistence()
    persistence.attach(app)
    container.bind(
        "<Configure>",
        lambda e: dashboard.adapt_to_available_width(e.width) if dashboard.winfo_exists() else None,
        add="+",
    )
    return dashboard


def _pack_compact_viewport(parent: tk.Misc, app: Any) -> None:
    """Pack compact Zoom (- / 100% / +) and single Fit View button."""
    p = PALETTE
    cam = tk.Frame(parent, bg=p["surface"])
    cam.pack(side="right")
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
    tk.Button(cam, text="−", command=lambda: app._zoom_step(1 / 1.3), **btn_cfg).pack(side="left", padx=(0, 2))
    tk.Label(cam, textvariable=app.zoom_var, bg=p["surface"], fg=p["ink_secondary"], font=FONTS["mono_sm"], width=5).pack(
        side="left"
    )
    tk.Button(cam, text="+", command=lambda: app._zoom_step(1.3), **btn_cfg).pack(side="left", padx=(2, 6))
    tk.Button(cam, text="Fit View", command=app._reset_camera, **btn_cfg).pack(side="left")


def _build_corridor_unified_bar(
    config_host: tk.Misc,
    app: Any,
    row_one: tk.Frame,
    row_two: tk.Frame,
) -> None:
    """Single-row Scenario Bar + collapsible Scenario Settings for Levels 1–3."""
    p = PALETTE
    row_one.pack_forget()
    row_two.pack_forget()

    # Main single-row Scenario Bar
    bar = tk.Frame(config_host, bg=p["surface"], pady=1)
    bar.pack(fill="x")

    tk.Label(bar, text="Scenario:", bg=p["surface"], fg=p["ink_muted"], font=FONTS["caption"]).pack(
        side="left", padx=(0, 6)
    )
    # Reparent-free: move scenario_combo into row_one? Wait — scenario_combo's master is row_one,
    # so we create a synced ttk.Combobox in `bar` bound to the exact same `app.scenario_label_var`
    # and `app._on_scenario_selected`!
    scen_combo = ttk.Combobox(
        bar,
        textvariable=app.scenario_label_var,
        state="readonly",
        values=list(app.scenario_combo.cget("values")),
        width=26,
    )
    scen_combo.pack(side="left", padx=(0, 10))
    scen_combo.bind("<<ComboboxSelected>>", app._on_scenario_selected)

    overrides_open = {"value": False}
    drawer = tk.Frame(
        config_host,
        bg=p["surface_recessed"],
        highlightthickness=1,
        highlightbackground=p["border_subtle"],
        padx=10,
        pady=6,
    )

    toggle_btn = tk.Button(
        bar,
        text="Scenario Settings ▸",
        bg=p["surface_elevated"],
        fg=p["ink_secondary"],
        activebackground="#34414F",
        activeforeground=p["ink"],
        relief="flat",
        highlightthickness=1,
        highlightbackground=p["border"],
        font=FONTS["caption"],
        padx=9,
        pady=2,
        cursor="hand2",
    )

    def _toggle_overrides() -> None:
        if overrides_open["value"]:
            drawer.pack_forget()
            overrides_open["value"] = False
            toggle_btn.configure(text="Scenario Settings ▸")
        else:
            drawer.pack(fill="x", pady=(6, 0))
            overrides_open["value"] = True
            toggle_btn.configure(text="Scenario Settings ▾")

    toggle_btn.configure(command=_toggle_overrides)
    toggle_btn.pack(side="left")
    _pack_compact_viewport(bar, app)

    # Populate collapsible Scenario Settings drawer with the existing override controls
    # bound to app's real IntVar/DoubleVar and app._start_rerun().
    lbl_cfg = dict(bg=p["surface_recessed"], fg=p["ink_muted"], font=FONTS["caption"])
    spin_cfg = dict(
        bg=p["surface"],
        fg=p["ink"],
        insertbackground=p["ink"],
        buttonbackground=p["surface_elevated"],
        relief="flat",
        highlightthickness=1,
        highlightbackground=p["border"],
        font=FONTS["mono_sm"],
    )
    tk.Label(drawer, text="Traffic (vehicles/hour):", **lbl_cfg).pack(side="left", padx=(0, 4))
    tk.Spinbox(drawer, from_=0, to=1000, increment=40, textvariable=app.traffic_vol_var, width=5, **spin_cfg).pack(
        side="left", padx=(0, 10)
    )
    tk.Label(drawer, text="Buses:", **lbl_cfg).pack(side="left", padx=(0, 4))
    tk.Spinbox(drawer, from_=2, to=12, textvariable=app.bus_count_var, width=3, **spin_cfg).pack(
        side="left", padx=(0, 10)
    )
    tk.Label(drawer, text="Bus Speed (km/h):", **lbl_cfg).pack(side="left", padx=(0, 4))
    tk.Spinbox(drawer, from_=15, to=60, increment=5, textvariable=app.bus_speed_var, width=4, **spin_cfg).pack(
        side="left", padx=(0, 10)
    )
    tk.Label(drawer, text="Green Ratio:", **lbl_cfg).pack(side="left", padx=(0, 4))
    green_spin = tk.Spinbox(
        drawer, from_=0.20, to=0.80, increment=0.05, format="%.2f", textvariable=app.green_ratio_var, width=5, **spin_cfg
    )
    green_spin.pack(side="left", padx=(0, 12))
    apply_btn = tk.Button(
        drawer,
        text="Apply & Run",
        command=app._start_rerun,
        bg=p["accent"],
        fg=p["accent_fg"],
        activebackground=p["accent_hover"],
        activeforeground=p["accent_fg"],
        relief="flat",
        font=FONTS["button"],
        padx=10,
        pady=2,
        cursor="hand2",
    )
    apply_btn.pack(side="left")

    # Expose references for testing / inspection without touching urban_app.py
    app._overrides_drawer = drawer
    app._overrides_toggle_btn = toggle_btn
    app._overrides_apply_btn = apply_btn
    app._overrides_green_spin = green_spin


def _build_level4_unified_bar(config_host: tk.Misc, app: Any) -> None:
    """Single-row Deterministic Baseline bar + compact viewport controls for Level 4."""
    from visualization.level4_network import (
        CRUISE_SPEED_KMH,
        LEVEL4_FLEET,
        LEVEL4_ROUTES,
        LEVEL4_STOPS,
        SIGNAL_CYCLE_SEC,
    )

    p = PALETTE
    l4_sim = getattr(getattr(app, "session", None), "level4_sim", None)
    horizon_min = int(round(l4_sim.horizon_min)) if l4_sim is not None else 180
    speed_kmh = int(round(CRUISE_SPEED_KMH))
    route_names = "–".join((sorted(LEVEL4_ROUTES)[0], sorted(LEVEL4_ROUTES)[-1]))
    summary = (
        f"Deterministic Baseline  ·  {len(LEVEL4_ROUTES)} Routes ({route_names})  ·  "
        f"{len(LEVEL4_STOPS)} Stops  ·  {len(LEVEL4_FLEET)} Buses @ {speed_kmh} km/h  ·  "
        f"{int(SIGNAL_CYCLE_SEC)}-second signal cycle  ·  {horizon_min} min"
    )

    bar = tk.Frame(config_host, bg=p["surface"], pady=1)
    bar.pack(fill="x")
    tk.Label(
        bar,
        text="Fixed Timetable",
        bg=p["pending_bg"],
        fg=p["pending_fg"],
        font=FONTS["mono_xs"],
        padx=8,
        pady=2,
        highlightthickness=1,
        highlightbackground=p["amber_border"],
    ).pack(side="left", padx=(0, 10))
    tk.Label(
        bar,
        text=summary,
        bg=p["surface"],
        fg=p["ink_secondary"],
        font=FONTS["caption"],
        anchor="w",
    ).pack(side="left", fill="x", expand=True)
    _pack_compact_viewport(bar, app)


__all__ = ["apply_dark_graphite_to_urban_app"]
