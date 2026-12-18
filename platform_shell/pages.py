"""Dark Graphite Engineering workspaces for UI B (Phase 2).

Provides the redesigned Home simulation workbench, distinct five-level
Simulation Center preserving the Levels 1–4 mount seam and Level 5 details
boundary, and quiet dark read-only placeholder workspaces.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Any, Callable, Protocol

from .design_system import (
    FONTS,
    Hairline,
    KeyValueRow,
    NoticeStrip,
    PALETTE,
    SectionHeader,
    SpecStrip,
    StatusPill,
    SurfacePanel,
)
from .network_preview import StaticNetworkPreview
from .registry import LEVELS, LevelDefinition


LEVEL_TOPOLOGY_SUMMARY: dict[str, tuple[str, str]] = {
    "straight": ("10.0 km linear · 20 stops · 4 signals", "10.0 km · 20 stops"),
    "l_shaped": ("90° curved corridor · 20 stops · 4 signals", "10.0 km · 90° bend"),
    "t_junction": ("Corridor + side road · 20 stops · 4 signals", "Corridor + T-branch"),
    "x_junction": ("4-way X-junction · 3 routes (R1–R3) · 6 buses", "4-way · 12 stops"),
    "level5": ("14-junction district · 2 roundabouts · SUMO", "14 jcts · 23 stops"),
}

LEVEL_ENGINE_SHORT: dict[str, str] = {
    "straight": "Bus & passenger simulation",
    "l_shaped": "Bus & passenger simulation",
    "t_junction": "Bus & passenger simulation",
    "x_junction": "Deterministic timetable",
    "level5": "Live traffic simulation",
}


# Real bus-line colours from the live view; mirrors BUS_LINE_STYLES body_fill
# in smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_network_renderer.py.
BUS_LINE_COLORS: dict[str, str] = {"B1": "#f59e0b", "B2": "#06b6d4", "B3": "#e879f9"}


class PageLifecycle(Protocol):
    """Minimal page interface used by the central navigator."""

    def on_show(self) -> None: ...

    def on_hide(self) -> None: ...


class WorkspacePage(ttk.Frame):
    def __init__(self, parent: tk.Misc, *, title: str, subtitle: str) -> None:
        super().__init__(parent, style="Workspace.TFrame")
        self.title = title
        self.subtitle = subtitle
        self._mousewheel_suspended = False
        self.canvas = tk.Canvas(self, background=PALETTE["canvas"], borderwidth=0, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.body = ttk.Frame(self.canvas, style="Workspace.TFrame", padding=(24, 18))
        self._body_window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._update_scroll_region)
        self.canvas.bind("<Configure>", self._fit_body_width)
        self.canvas.bind("<Enter>", self._bind_mousewheel)
        self.canvas.bind("<Leave>", self._unbind_mousewheel)

    def _update_scroll_region(self, _event: tk.Event | None = None) -> None:
        # Size the body window to its requested height before measuring, so
        # content added after first mapping (e.g. a tall Results page) is
        # fully reachable by scrolling without requiring a window resize.
        width = max(self.body.winfo_reqwidth(), self.canvas.winfo_width(), 1)
        height = max(self.body.winfo_reqheight(), self.canvas.winfo_height(), 1)
        self.canvas.itemconfigure(self._body_window, width=width, height=height)
        self.canvas.configure(scrollregion=(0, 0, width, height))

    def _fit_body_width(self, event: tk.Event) -> None:
        body_height = max(self.body.winfo_reqheight(), event.height)
        self.canvas.itemconfigure(self._body_window, width=max(1, event.width), height=body_height)

    def _bind_mousewheel(self, _event: tk.Event | None = None) -> None:
        if not self._mousewheel_suspended:
            self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _unbind_mousewheel(self, _event: tk.Event | None = None) -> None:
        self.canvas.unbind_all("<MouseWheel>")

    def _on_mousewheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def suspend_page_scrolling(self) -> None:
        """Let an embedded visualization own wheel input while it is mounted."""
        self._mousewheel_suspended = True
        self.canvas.unbind_all("<MouseWheel>")

    def resume_page_scrolling(self) -> None:
        self._mousewheel_suspended = False
        if self.winfo_ismapped():
            self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def on_show(self) -> None:
        pass

    def on_hide(self) -> None:
        pass


class HomePage(WorkspacePage):
    """Dark Graphite Simulation Workbench with 5-level rail and prominent preview stage."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        open_level: Callable[[LevelDefinition], None],
        open_simulation_center: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title="Home",
            subtitle="Inspect static road geometry and launch a simulation environment.",
        )
        self._open_level = open_level
        self._open_simulation_center = open_simulation_center
        self.selected_level: LevelDefinition = LEVELS[0]
        self._row_widgets: dict[str, dict[str, tk.Widget]] = {}

        self.body.configure(padding=(22, 16))

        # Unified bordered engineering workbench (Left Selector Rail + Right Stage)
        workbench = SurfacePanel(self.body, bg=PALETTE["surface"], border_color=PALETTE["border"])
        workbench.pack(fill="both", expand=True)
        split = workbench.inner

        # Left column: compact 5-level selector rail
        left_col = tk.Frame(split, background=PALETTE["surface_recessed"], width=332)
        left_col.pack(side="left", fill="both")
        left_col.pack_propagate(False)

        left_header = tk.Frame(left_col, background=PALETTE["topbar"], padx=16, pady=10)
        left_header.pack(fill="x")
        tk.Label(
            left_header,
            text="SIMULATION ENVIRONMENTS",
            background=PALETTE["topbar"],
            foreground=PALETTE["ink_muted"],
            font=FONTS["overline"],
        ).pack(side="left")
        tk.Label(
            left_header,
            text="01–05",
            background=PALETTE["topbar"],
            foreground=PALETTE["ink_faint"],
            font=FONTS["mono_sm"],
        ).pack(side="right")
        Hairline(left_col, color=PALETTE["border"]).pack(fill="x")

        for index, level in enumerate(LEVELS):
            self._build_level_row(left_col, index, level)
            if index < len(LEVELS) - 1:
                Hairline(left_col, color=PALETTE["border_subtle"]).pack(fill="x")

        tk.Frame(left_col, background=PALETTE["surface_recessed"]).pack(fill="both", expand=True)
        Hairline(left_col, color=PALETTE["border_subtle"]).pack(fill="x")
        legend = tk.Frame(left_col, background=PALETTE["surface_recessed"], padx=16, pady=10)
        legend.pack(fill="x")
        tk.Label(
            legend,
            text="●",
            background=PALETTE["surface_recessed"],
            foreground=PALETTE["accent"],
            font=FONTS["caption"],
        ).pack(side="left")
        tk.Label(
            legend,
            text="Bus & timetable models (L1–L4)",
            background=PALETTE["surface_recessed"],
            foreground=PALETTE["ink_muted"],
            font=FONTS["caption"],
        ).pack(side="left", padx=(4, 14))
        tk.Label(
            legend,
            text="●",
            background=PALETTE["surface_recessed"],
            foreground=PALETTE["amber"],
            font=FONTS["caption"],
        ).pack(side="left")
        tk.Label(
            legend,
            text="Live traffic simulation (L5)",
            background=PALETTE["surface_recessed"],
            foreground=PALETTE["ink_muted"],
            font=FONTS["caption"],
        ).pack(side="left", padx=(4, 0))

        # Crisp vertical divider between selector rail and active stage
        Hairline(split, orient="vertical", color=PALETTE["border"]).pack(side="left", fill="y")

        # Right column: prominent selected-level stage
        self.inspector = tk.Frame(split, background=PALETTE["surface"], padx=24, pady=18)
        self.inspector.pack(side="left", fill="both", expand=True)

        # Stage header
        insp_head = tk.Frame(self.inspector, background=PALETTE["surface"])
        insp_head.pack(fill="x", pady=(0, 12))
        head_left = tk.Frame(insp_head, background=PALETTE["surface"])
        head_left.pack(side="left", fill="x", expand=True)
        self._insp_code = tk.Label(
            head_left,
            text="",
            background=PALETTE["surface"],
            foreground=PALETTE["accent_text"],
            font=FONTS["overline"],
        )
        self._insp_code.pack(anchor="w")
        self._insp_title = tk.Label(
            head_left,
            text="",
            background=PALETTE["surface"],
            foreground=PALETTE["ink"],
            font=FONTS["heading"],
        )
        self._insp_title.pack(anchor="w", pady=(2, 0))
        # Readiness pill removed (P2.5.25, D3): no static status claims.

        # Prominent dark-CAD static geometry preview
        self.preview = StaticNetworkPreview(
            self.inspector,
            self.selected_level.level_id,
            width=600,
            height=236,
            district_scale=2,
        )
        self.preview.pack(fill="x", pady=(0, 14))

        # 4-column horizontal engineering specification strip
        self._spec_host = tk.Frame(self.inspector, background=PALETTE["surface"])
        self._spec_host.pack(fill="x", pady=(0, 14))

        # Description + Launch bar (pack fixed-width actions first so buttons never clip)
        footer_row = tk.Frame(self.inspector, background=PALETTE["surface"])
        footer_row.pack(fill="x")

        actions = tk.Frame(footer_row, background=PALETTE["surface"])
        actions.pack(side="right", anchor="center")
        self._primary_action = ttk.Button(
            actions,
            text="Open simulation",
            style="Primary.TButton",
            command=self._launch_selected,
            cursor="hand2",
        )
        self._primary_action.pack(side="left")
        if self._open_simulation_center is not None:
            ttk.Button(
                actions,
                text="All levels",
                style="Secondary.TButton",
                command=self._open_simulation_center,
                cursor="hand2",
            ).pack(side="left", padx=(8, 0))

        desc_wrap = tk.Frame(footer_row, background=PALETTE["surface"])
        desc_wrap.pack(side="left", fill="both", expand=True, padx=(0, 14))
        self._insp_desc = tk.Label(
            desc_wrap,
            text="",
            background=PALETTE["surface"],
            foreground=PALETTE["ink_secondary"],
            font=FONTS["body"],
            wraplength=330,
            justify="left",
            anchor="w",
        )
        self._insp_desc.pack(anchor="w", fill="x")
        self._insp_integration = tk.Label(
            desc_wrap,
            text="",
            background=PALETTE["surface"],
            foreground=PALETTE["ink_muted"],
            font=FONTS["mono_sm"],
            anchor="w",
        )
        self._insp_integration.pack(anchor="w", pady=(4, 0))

        # Subtle honesty footer strip
        NoticeStrip(
            self.body,
            "STATIC GEOMETRY PREVIEWS  ·  Road topology only. No simulation engine, vehicle traffic, signal state, or SUMO/TraCI process is active on this screen.",
            tone="info",
            wraplength=980,
        ).pack(fill="x", pady=(12, 0))

        self.select_level(LEVELS[0])

    def _build_level_row(self, parent: tk.Misc, index: int, level: LevelDefinition) -> None:
        base_bg = PALETTE["surface_recessed"]
        row = tk.Frame(parent, background=base_bg, cursor="hand2")
        row.pack(fill="x")

        bar = tk.Frame(row, width=3, background=base_bg, bd=0, highlightthickness=0)
        bar.pack(side="left", fill="y")

        inner = tk.Frame(row, background=base_bg, padx=14, pady=12)
        inner.pack(side="left", fill="both", expand=True)

        top = tk.Frame(inner, background=base_bg)
        top.pack(fill="x")

        code_lbl = tk.Label(
            top,
            text=f"L0{index + 1}",
            background=base_bg,
            foreground=PALETTE["ink_muted"],
            font=FONTS["mono_bold"],
            width=4,
            anchor="w",
        )
        code_lbl.pack(side="left")

        short_name = level.display_name.split(" — ", 1)[-1]
        name_lbl = tk.Label(
            top,
            text=short_name,
            background=base_bg,
            foreground=PALETTE["ink"],
            font=FONTS["item_title"],
            anchor="w",
        )
        name_lbl.pack(side="left", fill="x", expand=True)

        is_pending = level.level_id == "level5"
        dot_lbl = tk.Label(
            top,
            text="●",
            background=base_bg,
            foreground=PALETTE["amber"] if is_pending else PALETTE["accent"],
            font=FONTS["caption"],
        )
        dot_lbl.pack(side="right", padx=(6, 0))

        subtitle = LEVEL_TOPOLOGY_SUMMARY.get(level.level_id, (level.engine_name, ""))[0]
        meta_lbl = tk.Label(
            inner,
            text=subtitle,
            background=base_bg,
            foreground=PALETTE["ink_muted"],
            font=FONTS["caption"],
            anchor="w",
        )
        meta_lbl.pack(fill="x", padx=(34, 0), pady=(3, 0))

        self._row_widgets[level.level_id] = {
            "row": row,
            "bar": bar,
            "inner": inner,
            "top": top,
            "code": code_lbl,
            "name": name_lbl,
            "dot": dot_lbl,
            "meta": meta_lbl,
        }

        for widget in (row, inner, top, code_lbl, name_lbl, dot_lbl, meta_lbl):
            widget.bind("<Button-1>", lambda _e, item=level: self.select_level(item))
            widget.bind("<Double-Button-1>", lambda _e, item=level: self._open_level(item))

    def select_level(self, level: LevelDefinition) -> None:
        """Select a level in the five-level rail and update the prominent stage."""
        self.selected_level = level
        index = LEVELS.index(level)
        for level_id, parts in self._row_widgets.items():
            active = level_id == level.level_id
            is_l5 = level_id == "level5"
            bg = PALETTE["surface_elevated"] if active else PALETTE["surface_recessed"]
            accent_col = PALETTE["amber"] if is_l5 else PALETTE["accent"]
            code_col = (PALETTE["amber_text"] if is_l5 else PALETTE["accent_text"]) if active else PALETTE["ink_muted"]
            for key in ("row", "inner", "top", "name", "dot", "meta"):
                parts[key].configure(background=bg)
            parts["code"].configure(background=bg, foreground=code_col)
            parts["name"].configure(foreground=PALETTE["ink"] if active else PALETTE["ink_secondary"])
            parts["bar"].configure(background=accent_col if active else bg)

        is_sumo = level.level_id == "level5"
        self._insp_code.configure(
            text=f"LEVEL 0{index + 1}  ·  {level.level_id.upper()}",
            foreground=PALETTE["amber_text"] if is_sumo else PALETTE["accent_text"],
        )
        self._insp_title.configure(text=level.display_name.split(" — ", 1)[-1])
        self._insp_desc.configure(text=level.description)
        self._insp_integration.configure(text=f"Status: {level.integration_status}")
        self.preview.set_level(level.level_id)

        for child in self._spec_host.winfo_children():
            child.destroy()

        topo_short = LEVEL_TOPOLOGY_SUMMARY.get(level.level_id, ("", "Network"))[1]
        engine_short = LEVEL_ENGINE_SHORT.get(level.level_id, level.engine_name)
        scenarios_short = (
            f"{level.scenario_ids[0]}–{level.scenario_ids[-1]}"
            if len(level.scenario_ids) > 1
            else "Fixed baseline"
        )
        passengers_short = {
            "x_junction": "Not simulated",
            "level5": "Optional (passenger mode)",
        }.get(level.level_id, "Simulated")
        SpecStrip(
            self._spec_host,
            (
                ("Topology", topo_short, False),
                ("Engine", engine_short, False),
                ("Scenarios", scenarios_short, bool(level.scenario_ids)),
                ("Passengers", passengers_short, False),
            ),
        ).pack(fill="x")

        self._primary_action.configure(text=f"Open Level {index + 1}  →", style="Primary.TButton")

    def _launch_selected(self) -> None:
        self._open_level(self.selected_level)


class SimulationCenterPage(WorkspacePage):
    """Distinct five-level engineering catalog and live mount host for Levels 1–5."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_simulation_mounted: Callable[[], None] | None = None,
        on_simulation_unmounted: Callable[[], None] | None = None,
        on_run_finished_to_results: Callable[[str, dict], None] | None = None,
        on_open_results: Callable[[], None] | None = None,
        on_open_comparison: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title="Simulation Center",
            subtitle="Launch Levels 1–4 (bus simulations / fixed timetable) or Level 5 (live traffic simulation).",
        )
        self.root = self.winfo_toplevel()
        self._on_simulation_mounted = on_simulation_mounted
        self._on_simulation_unmounted = on_simulation_unmounted
        self._on_run_finished_to_results = on_run_finished_to_results
        self._on_open_results = on_open_results
        self._on_open_comparison = on_open_comparison
        self._preserve_for_results = False
        self._return_to_center = False
        self._l5_scenario = "S3"
        self.content = ttk.Frame(self.body, style="Workspace.TFrame")
        self.content.pack(fill="both", expand=True)
        self.selected_level: LevelDefinition | None = None
        self.active_app = None
        self.active_dashboard: Any = None
        self.active_level5_adapter: Any = None
        self.active_level_frame: tk.Frame | None = None
        self._show_level_cards()

    def on_hide(self) -> None:
        # Post-stop Results transition (P2.6.1-R): keep the finished
        # session mounted (hidden) so Back returns to it paused at the
        # end. Cleanup still happens via launch_level/app-close paths.
        if self._preserve_for_results:
            self._preserve_for_results = False
            return
        self._leave_active_level()

    def _handle_run_finished(self, run_id: str, status: str) -> None:
        """Capture extras, preserve session, open Results for this exact run."""
        if status not in ("completed", "stopped"):
            return
        extras = self._capture_extras(run_id)
        if self._on_run_finished_to_results is None:
            return
        self._preserve_for_results = True
        try:
            self._on_run_finished_to_results(run_id, extras)
        except Exception:
            self._preserve_for_results = False

    def _capture_extras(self, run_id: str) -> dict:
        """Capture in-session series/trips/run-dir BEFORE navigation cleanup."""
        try:
            if self.active_level5_adapter is not None:
                ctrl = self.active_level5_adapter.controller
                run_dir = getattr(ctrl, "run_dir", None) if ctrl is not None else None
                return {
                    "kind": "l5",
                    "run_directory": str(run_dir) if run_dir else None,
                    "passenger_series": list(
                        getattr(self.active_level5_adapter, "_passenger_series", []) or []
                    ),
                }
            app = self.active_app
            if app is None:
                return {}
            if getattr(app, "layout_mode", None) == "x_junction":
                sim = getattr(app.session, "level4_sim", None)
                trips = []
                if sim is not None:
                    trips = [
                        {
                            "bus_id": t.bus_id,
                            "route_id": t.route_id,
                            "dep_min": float(t.dep_time_min),
                            "term_arr_min": float(t.term_arr_min),
                            "signal_wait_s": round(float(t.signal_wait_min) * 60.0, 1),
                        }
                        for t in sim.trip_records
                    ]
                return {"kind": "l4", "trips": trips}
            output = getattr(app.session, "simulation_output", None) or {}
            by_time: dict[float, int] = {}
            for q in output.get("queues") or []:
                try:
                    by_time[float(q["time_min"])] = by_time.get(float(q["time_min"]), 0) + int(
                        q.get("total_queue_count") or 0
                    )
                except (KeyError, TypeError, ValueError):
                    continue
            waiting_series = sorted(by_time.items())
            if len(waiting_series) > 360:
                step = (len(waiting_series) + 359) // 360
                waiting_series = waiting_series[::step]
            alights = sorted(
                float(p["alighting_time_min"])
                for p in (output.get("passengers") or [])
                if isinstance(p, dict)
                and p.get("status") == "completed"
                and p.get("alighting_time_min") is not None
            )
            completed_series = [(t, i) for i, t in enumerate(alights, start=1)]
            if len(completed_series) > 360:
                step = (len(completed_series) + 359) // 360
                completed_series = completed_series[::step]
            return {
                "kind": "corridor",
                "waiting_series": waiting_series,
                "completed_series": completed_series,
            }
        except Exception:
            return {}

    def _show_level_cards(self) -> None:
        self.selected_level = None
        for child in self.content.winfo_children():
            child.destroy()

        SectionHeader(
            self.content,
            "Simulation Environments Catalog",
            meta="Choose a simulation level",
        ).pack(fill="x", pady=(0, 12))

        catalog = SurfacePanel(self.content, bg=PALETTE["surface"], border_color=PALETTE["border"])
        catalog.pack(fill="x")
        inner = catalog.inner

        for index, level in enumerate(LEVELS):
            is_pending = level.level_id == "level5"
            row = tk.Frame(inner, background=PALETTE["surface"], padx=18, pady=13)
            row.pack(fill="x")

            thumb = StaticNetworkPreview(
                row,
                level.level_id,
                width=216,
                height=92,
                district_scale=4,
                show_badge=False,
            )
            thumb.pack(side="left", padx=(0, 18))

            info = tk.Frame(row, background=PALETTE["surface"])
            info.pack(side="left", fill="both", expand=True)

            top_meta = tk.Frame(info, background=PALETTE["surface"])
            top_meta.pack(fill="x", pady=(0, 3))
            tk.Label(
                top_meta,
                text=f"L0{index + 1}",
                background=PALETTE["surface"],
                foreground=PALETTE["amber_text"] if is_pending else PALETTE["accent_text"],
                font=FONTS["mono_bold"],
            ).pack(side="left", padx=(0, 8))
            tk.Label(
                top_meta,
                text=level.display_name,
                background=PALETTE["surface"],
                foreground=PALETTE["ink"],
                font=FONTS["item_title"],
            ).pack(side="left")

            tk.Label(
                info,
                text=level.description,
                background=PALETTE["surface"],
                foreground=PALETTE["ink_secondary"],
                font=FONTS["body"],
                wraplength=520,
                justify="left",
                anchor="w",
            ).pack(fill="x", pady=(0, 8))

            tags = tk.Frame(info, background=PALETTE["surface"])
            tags.pack(fill="x")
            topo_short = LEVEL_TOPOLOGY_SUMMARY.get(level.level_id, ("", ""))[1]
            StatusPill(tags, topo_short, tone="neutral").pack(side="left", padx=(0, 6))
            StatusPill(tags, level.engine_name, tone="neutral").pack(side="left", padx=(0, 6))
            # Integration/runability pills removed (P2.5.25, D3).

            action_col = tk.Frame(row, background=PALETTE["surface"])
            action_col.pack(side="right", anchor="center", padx=(16, 0))
            if is_pending:
                ttk.Button(
                    action_col,
                    text="Details",
                    style="Secondary.TButton",
                    command=lambda item=level: self.show_details(item),
                    cursor="hand2",
                ).pack(side="left", padx=(0, 8))
            ttk.Button(
                action_col,
                text="Open level",
                style="Primary.TButton",
                command=lambda item=level: self.launch_level(item),
                cursor="hand2",
            ).pack(side="left")

            if index < len(LEVELS) - 1:
                Hairline(inner, color=PALETTE["border_subtle"]).pack(fill="x")

    def show_details(self, level: LevelDefinition) -> None:
        self.selected_level = level
        for child in self.content.winfo_children():
            child.destroy()

        ttk.Button(
            self.content,
            text="← Back to all levels",
            style="Ghost.TButton",
            command=self._show_level_cards,
            cursor="hand2",
        ).pack(anchor="w", pady=(0, 12))

        panel = SurfacePanel(self.content, bg=PALETTE["surface"], border_color=PALETTE["border"], padx=24, pady=20)
        panel.pack(fill="x")
        body = panel.inner

        head = tk.Frame(body, background=PALETTE["surface"])
        head.pack(fill="x", pady=(0, 10))
        tk.Label(
            head,
            text=level.display_name,
            background=PALETTE["surface"],
            foreground=PALETTE["ink"],
            font=FONTS["heading"],
        ).pack(side="left")
        # Integration pill removed (P2.5.25, D3).

        tk.Label(
            body,
            text=level.description,
            background=PALETTE["surface"],
            foreground=PALETTE["ink_secondary"],
            font=FONTS["body"],
            wraplength=850,
            justify="left",
        ).pack(anchor="w", pady=(0, 14))

        preview = StaticNetworkPreview(body, level.level_id, width=760, height=260, district_scale=2)
        preview.pack(fill="x", pady=(0, 16))

        rows = (
            ("Technical ID (for developers)", level.internal_id, True),
            ("Current engine", level.engine_name, False),
            ("Technical entry point", level.module_name, True),
            (
                "Known scenario IDs",
                ", ".join(level.scenario_ids)
                if level.scenario_ids
                else "Not applicable to the deterministic Level 4 model",
                bool(level.scenario_ids),
            ),
            ("Integration status", level.integration_status, False),
        )
        for idx, (label, value, is_mono) in enumerate(rows):
            KeyValueRow(
                body,
                label,
                value,
                mono_value=is_mono,
                label_width=22,
                wraplength=700,
                show_divider=idx < len(rows) - 1,
            ).pack(fill="x")

        NoticeStrip(
            body,
            "Level 5 embeds the existing SmartDistrict2DViewerApp and SumoLiveController inside the unified platform. SUMO is only started when you press Start inside the workspace.",
            tone="info",
            wraplength=850,
        ).pack(fill="x", pady=(16, 0))

    def _show_scenario_center(self) -> None:
        """Level 5 pre-launch surface: pick a scenario, then launch/results/compare."""
        self._return_to_center = True
        for child in self.content.winfo_children():
            child.destroy()

        def _back_to_levels() -> None:
            self._return_to_center = False
            self._show_level_cards()

        ttk.Button(
            self.content,
            text="← Back to all levels",
            style="Ghost.TButton",
            command=_back_to_levels,
            cursor="hand2",
        ).pack(anchor="w", pady=(0, 12))

        SectionHeader(
            self.content,
            "Scenario Center — Level 5",
            meta="Choose a scenario to run",
        ).pack(fill="x", pady=(0, 12))

        scenarios = (
            ("Normal Day — Full-Day Traffic & Transit", "F3", True,
             "Complete 06:00 AM–10:00 PM operating day: time-varying car and "
             "passenger demand with the validated full-day 111-duty bus schedule."),
            ("Morning Rush", None, False,
             "Planned future scenario — not yet available."),
            ("Evening Rush", None, False,
             "Planned future scenario — not yet available."),
        )
        for title, scenario_id, enabled, desc in scenarios:
            panel = SurfacePanel(self.content, bg=PALETTE["surface"], border_color=PALETTE["border"], padx=20, pady=14)
            panel.pack(fill="x", pady=(0, 10))
            inner = panel.inner
            head = tk.Frame(inner, background=PALETTE["surface"])
            head.pack(fill="x", pady=(0, 6))
            tk.Label(
                head, text=title, background=PALETTE["surface"],
                foreground=PALETTE["ink"] if enabled else PALETTE["ink_muted"],
                font=FONTS["item_title"],
            ).pack(side="left")
            if not enabled:
                StatusPill(head, "Planned", tone="neutral").pack(side="left", padx=(10, 0))
            tk.Label(
                inner, text=desc, background=PALETTE["surface"],
                foreground=PALETTE["ink_secondary"], font=FONTS["body"],
                wraplength=850, justify="left", anchor="w",
            ).pack(fill="x", pady=(0, 10))
            if enabled:
                ttk.Button(
                    inner, text="Launch simulation", style="Primary.TButton",
                    command=lambda sid=scenario_id: self._launch_from_center(sid),
                    cursor="hand2",
                ).pack(anchor="w")
            else:
                ttk.Button(
                    inner, text="Planned", style="Secondary.TButton",
                    state="disabled",
                ).pack(anchor="w")

        nav_row = tk.Frame(self.content, background=PALETTE["canvas"])
        nav_row.pack(fill="x", pady=(4, 0))
        ttk.Button(
            nav_row, text="View Results", style="Secondary.TButton",
            command=lambda: self._on_open_results() if self._on_open_results else None,
            cursor="hand2",
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            nav_row, text="Compare Runs", style="Secondary.TButton",
            command=lambda: self._on_open_comparison() if self._on_open_comparison else None,
            cursor="hand2",
        ).pack(side="left")

    def _launch_from_center(self, scenario_id: str) -> None:
        level = self.selected_level or LEVELS[4]
        self._l5_scenario = scenario_id
        self.launch_level(level, direct=True)

    def launch_level(self, level: LevelDefinition, *, direct: bool = False) -> None:
        """Mount an existing Levels 1–4 or Level 5 visualization inside this page.

        Level 5 normally opens the Scenario Center first; ``direct=True``
        (used by the Transit Explorer focus path) mounts immediately.
        """
        if self.active_app is not None or self.active_level5_adapter is not None:
            self._leave_active_level()

        if level.level_id == "level5" and not direct:
            self.selected_level = level
            self._show_scenario_center()
            return

        self.selected_level = level
        self.suspend_page_scrolling()
        self.canvas.pack_forget()
        self.scrollbar.pack_forget()
        for child in self.content.winfo_children():
            child.destroy()
        self.active_level_frame = tk.Frame(self, bg=PALETTE["canvas"])
        self.active_level_frame.pack(fill="both", expand=True)
        if self._on_simulation_mounted is not None:
            self._on_simulation_mounted()

        if level.level_id == "level5":
            self._mount_level5(level)
            return

        try:
            from visualization.urban_app import UrbanVisualizationApp, load_or_run_urban_simulation
            from .workspace_theme import apply_dark_graphite_to_urban_app
            from .urban_run_persistence import UrbanRunPersistence

            run_persistence = UrbanRunPersistence()
            run_persistence.on_run_finished = getattr(self, "_handle_run_finished", None)
            output, route_data, ui_meta, label = load_or_run_urban_simulation(
                scenario_id="S0",
                lifecycle_observer=run_persistence,
                level_id=level.level_id,
            )
            self.active_app = UrbanVisualizationApp(
                self.root,
                output,
                route_data,
                ui_meta,
                source_label=label,
                layout_mode=level.level_id,
                container=self.active_level_frame,
                on_back_to_levels=self._leave_active_level,
                run_lifecycle_observer=run_persistence,
            )
            self.active_dashboard = apply_dark_graphite_to_urban_app(self.active_app)
            self.root.title("Smart District Mobility Lab | Simulation Center")
        except Exception as exc:
            self.active_app = None
            self._show_mount_error(level, exc)

    def _mount_level5(self, level: LevelDefinition) -> None:
        """Embed the unmodified Level 5 SUMO/TraCI 2D viewer with Dark Graphite chrome."""
        assert self.active_level_frame is not None
        try:
            from .level5_adapter import Level5WorkspaceAdapter

            adapter = Level5WorkspaceAdapter(
                self.active_level_frame,
                on_back_to_levels=self._leave_active_level,
                initial_scenario=getattr(self, "_l5_scenario", "S3") or "S3",
            )
            self._l5_scenario = "S3"
            adapter.on_run_finished = getattr(self, "_handle_run_finished", None)
            self.active_app = adapter.mount()
            self.active_level5_adapter = adapter
            self.root.title("Smart District Mobility Lab | Level 5 SUMO Viewer")
        except Exception as exc:
            self.active_app = None
            self.active_level5_adapter = None
            self._show_mount_error(level, exc)

    def _show_mount_error(self, level: LevelDefinition, exc: Exception) -> None:
        assert self.active_level_frame is not None
        for child in self.active_level_frame.winfo_children():
            child.destroy()
        tk.Label(
            self.active_level_frame,
            text=f"Could not open {level.display_name}: {type(exc).__name__}: {exc}",
            background="#0f172a",
            foreground=PALETTE["ink"],
            font=FONTS["body"],
            wraplength=850,
            justify="left",
        ).pack(anchor="w", padx=24, pady=(24, 12))
        ttk.Button(
            self.active_level_frame,
            text="Back to all levels",
            style="Secondary.TButton",
            command=self._leave_active_level,
        ).pack(anchor="w", padx=24)

    def _leave_active_level(self) -> None:
        """Stop page-owned callbacks, discard the view, and return to level index."""
        if self.active_dashboard is not None:
            self.active_dashboard.detach()
            self.active_dashboard = None
        if self.active_level5_adapter is not None:
            self.active_level5_adapter.cleanup()
            self.active_level5_adapter = None
            self.active_app = None
        elif self.active_app is not None:
            self.active_app.cleanup()
            self.active_app = None
        if self.active_level_frame is not None:
            try:
                self.active_level_frame.destroy()
            except tk.TclError:
                pass
            self.active_level_frame = None
        self.selected_level = None
        if self.winfo_exists():
            for child in self.content.winfo_children():
                try:
                    child.destroy()
                except tk.TclError:
                    pass
            self.resume_page_scrolling()
            self.canvas.pack(side="left", fill="both", expand=True)
            self.scrollbar.pack(side="right", fill="y")
            if getattr(self, "_return_to_center", False):
                self._show_scenario_center()
            else:
                self._show_level_cards()
            self.root.title("Smart District Mobility Lab")
        if self._on_simulation_unmounted is not None:
            self._on_simulation_unmounted()


class AnalyticsDashboardPage(WorkspacePage):
    """Run Results: read-only post-run analytics from persisted RunRecords.

    Values come verbatim from the run store (see run_results.py); nothing
    is recomputed with different semantics and no time-series is faked.
    Internal page id remains "analytics"; display title is Run Results.
    """

    def __init__(self, parent: tk.Misc, *, open_simulation: Callable[[], None] | None = None) -> None:
        super().__init__(
            parent,
            title="Run Results",
            subtitle="Post-run results from persisted run records. Live values never appear here.",
        )
        self._open_simulation = open_simulation
        # Reclaim vertical space so hero KPIs + first chart fit the initial
        # viewport (P2.6.1-X §2); this page only, shared shell untouched.
        self.body.configure(padding=(18, 10))
        self._store_error: str | None = None
        self._records: list = []
        self._record_by_index: dict[int, Any] = {}

        # Slim secondary toolbar: historical controls live in the browse
        # surface below, never above the selected run's results (P2.6.1-U2).
        toolbar = tk.Frame(self.body, background=PALETTE["canvas"], padx=12, pady=2)
        toolbar.pack(fill="x", pady=(0, 2))
        self._browse_btn = ttk.Button(
            toolbar, text="Browse historical runs", style="Secondary.TButton",
            command=self._toggle_browse, cursor="hand2",
        )
        self._browse_btn.pack(side="right")
        # Historical browsing is secondary (P2.6.1-T): picker starts hidden;
        # the exact-run dashboard occupies the full width by default.
        self._browse_visible = False

        split = tk.Frame(self.body, background=PALETTE["canvas"])
        split.pack(fill="both", expand=True)

        list_panel = SurfacePanel(split, bg=PALETTE["surface"], border_color=PALETTE["border"], padx=10, pady=10)
        self._list_panel = list_panel
        # Level filter + Refresh live inside the browse surface (secondary).
        from .registry import LEVELS as _LEVELS

        filter_row = tk.Frame(list_panel.inner, background=PALETTE["surface"])
        filter_row.pack(fill="x", pady=(0, 8))
        tk.Label(
            filter_row, text="Level:", background=PALETTE["surface"],
            foreground=PALETTE["ink_muted"], font=FONTS["caption"],
        ).pack(side="left", padx=(0, 6))
        self._filter_var = tk.StringVar(value="All levels")
        filter_combo = ttk.Combobox(
            filter_row,
            textvariable=self._filter_var,
            state="readonly",
            values=["All levels"] + [level.display_name for level in _LEVELS],
            width=30,
        )
        filter_combo.pack(side="left", padx=(0, 8))
        filter_combo.bind("<<ComboboxSelected>>", lambda _e: self._refresh_list())
        ttk.Button(
            filter_row, text="Refresh", style="Secondary.TButton",
            command=self._refresh_list, cursor="hand2",
        ).pack(side="left")
        self._run_list = tk.Listbox(
            list_panel.inner, height=22, width=64,
            background=PALETTE["surface_recessed"], foreground=PALETTE["ink"],
            selectbackground=PALETTE["surface_selected"], borderwidth=0,
            highlightthickness=0, font=FONTS["mono_sm"],
        )
        self._run_list.pack(side="left", fill="both", expand=True)
        list_scroll = ttk.Scrollbar(list_panel.inner, orient="vertical", command=self._run_list.yview)
        list_scroll.pack(side="right", fill="y")
        self._run_list.configure(yscrollcommand=list_scroll.set)
        self._run_list.bind("<<ListboxSelect>>", lambda _e: self._on_select())

        self._detail = tk.Frame(split, background=PALETTE["canvas"])
        self._detail.pack(side="left", fill="both", expand=True)

        self._refresh_list()

    # ── data ──────────────────────────────────────────────────────────────
    def _load_records(self) -> list:
        try:
            from .run_store import RunStore

            store = RunStore()
            self._store_error = None
            return store.list_runs()
        except Exception as exc:  # store unavailable: show honest empty state
            self._store_error = str(exc)
            return []

    def _selected_level_id(self) -> str | None:
        from .registry import LEVELS as _LEVELS

        label = self._filter_var.get()
        for level in _LEVELS:
            if level.display_name == label:
                return level.level_id
        return None

    def _refresh_list(self) -> None:
        self._records = self._load_records()
        level_id = self._selected_level_id()
        self._run_list.delete(0, tk.END)
        self._record_by_index = {}
        idx = 0
        for record in self._records:
            if level_id is not None and record.level_id != level_id:
                continue
            from .run_results import classify_record, scenario_label

            info = classify_record(record)
            suffix = " · artefact" if info["classification"] == "artifact_excluded" else ""
            label = (
                f"{record.level_id} · {scenario_label(record)} · "
                f"{record.completion_status}{suffix}"
            )
            self._run_list.insert(tk.END, label)
            self._record_by_index[idx] = record
            idx += 1
        if self._record_by_index:
            self._run_list.selection_set(0)
            self._on_select()
        else:
            self._show_empty()

    def on_show(self) -> None:
        self._refresh_list()

    def _toggle_browse(self) -> None:
        if self._browse_visible:
            self._list_panel.pack_forget()
            self._browse_visible = False
            self._browse_btn.configure(text="Browse historical runs")
        else:
            self._list_panel.pack(side="left", fill="y", padx=(0, 12), before=self._detail)
            self._browse_visible = True
            self._browse_btn.configure(text="Hide historical runs")
        self.update_idletasks()
        self._update_scroll_region()

    def show_run(self, run_id: str, extras: dict | None = None) -> None:
        """Open Results for one exact persisted run (post-stop transition).

        Hides the historical picker (secondary workflow) and renders the
        record directly; extras are in-memory captures taken by the live
        page before navigation (P2.6.1-R §5), never persisted data.
        """
        if self._browse_visible:
            self._toggle_browse()
        try:
            from .run_store import RunStore

            record = RunStore().get_run(run_id)
        except Exception as exc:
            self._store_error = str(exc)
            record = None
        if record is None:
            self._clear_detail()
            tk.Label(
                self._detail,
                text=(
                    f"Run record {run_id} could not be loaded from the run store. "
                    "It may have been created in a different store location."
                ),
                background=PALETTE["canvas"], foreground=PALETTE["ink_muted"],
                font=FONTS["body"], wraplength=620, justify="left", anchor="w",
            ).pack(anchor="w", pady=(8, 12))
            return
        self._show_record(record, extras=extras or {})

    # ── detail rendering ──────────────────────────────────────────────────
    def _clear_detail(self) -> None:
        for child in self._detail.winfo_children():
            child.destroy()

    def _show_empty(self) -> None:
        self._clear_detail()
        if self._store_error:
            text = f"Run store unavailable: {self._store_error}"
        else:
            text = "No recorded runs yet. Complete a simulation, then return here to inspect its persisted results."
        tk.Label(
            self._detail, text=text, background=PALETTE["canvas"],
            foreground=PALETTE["ink_muted"], font=FONTS["body"],
            wraplength=620, justify="left", anchor="w",
        ).pack(anchor="w", pady=(8, 12))
        if self._open_simulation is not None:
            ttk.Button(
                self._detail, text="Open Live Simulation", style="Secondary.TButton",
                command=self._open_simulation, cursor="hand2",
            ).pack(anchor="w")

    def _on_select(self) -> None:
        selection = self._run_list.curselection()
        if not selection:
            return
        record = self._record_by_index.get(selection[0])
        if record is not None:
            self._show_record(record)

    def _show_record(self, record, extras: dict | None = None) -> None:
        from .run_results import build_run_view

        view = build_run_view(record)
        extras = extras or {}
        self._clear_detail()
        detail = self._detail

        # ── Header band: title + honest status (two-row grid) ─────────────
        header = tk.Frame(detail, background=PALETTE["surface"], padx=18, pady=8)
        header.pack(fill="x", pady=(0, 8))
        header.columnconfigure(0, weight=1)
        tk.Label(
            header, text="Simulation Results", background=PALETTE["surface"],
            foreground=PALETTE["ink"], font=("Segoe UI", 20, "bold"), anchor="w",
        ).grid(row=0, column=0, sticky="w")
        status_text = {
            "valid_completed": "Completed",
            "partial_stopped": "Stopped — Partial",
            "failed": "Failed",
            "running": "In Progress",
            "artifact_excluded": "Excluded Artefact",
        }.get(view["classification"], view["status"])
        tone = {
            "valid_completed": "ready",
            "partial_stopped": "pending",
            "failed": "error",
            "running": "pending",
            "artifact_excluded": "neutral",
        }.get(view["classification"], "neutral")
        header_right = tk.Frame(header, background=PALETTE["surface"])
        header_right.grid(row=0, column=1, sticky="e")
        if self._open_simulation is not None:
            ttk.Button(
                header_right, text="← Back to Live Simulation", style="Secondary.TButton",
                command=self._open_simulation, cursor="hand2",
            ).pack(side="left", padx=(0, 10))
        StatusPill(header_right, status_text, tone=tone).pack(side="left", anchor="n", pady=(4, 0))

        seed_text = "—" if view["seed"] is None else str(view["seed"])
        metrics_all = record.available_metrics or {}
        cfg_all = record.run_configuration or {}
        if view["level_id"] == "level5":
            reached = metrics_all.get("sim_time_s")
            configured = cfg_all.get("simulation_duration_s")
            duration_text = (
                f"Simulation time {reached:,.0f} s of {configured:,} s configured "
                f"({100.0 * float(reached) / float(configured):.1f}% coverage)"
                if isinstance(reached, (int, float)) and isinstance(configured, (int, float)) and float(configured) > 0
                else f"Simulation duration {configured if configured is not None else '—'} s configured"
            )
        elif view["level_id"] == "x_junction":
            duration_text = f"Horizon {(cfg_all.get('horizon_min') or '—')} min"
        else:
            duration_text = f"Duration {(cfg_all.get('simulation') or {}).get('duration_min', '—')} min"
        # Simplification pass (Level 5 only): ONE plain-language line under
        # the title. Seed/cohort text lives in Technical Details; every
        # other level/classification keeps the one-liner below.
        _l5_line: str | None = None
        if view["level_id"] == "level5" and view["classification"] in ("partial_stopped", "valid_completed"):
            if isinstance(reached, (int, float)) and isinstance(configured, (int, float)) and float(configured) > 0:
                _cfg_min_val = float(configured) / 60.0
                _cfg_min = f"{_cfg_min_val:.0f}" if float(_cfg_min_val).is_integer() else f"{_cfg_min_val:.1f}"
                if view["classification"] == "partial_stopped":
                    _l5_line = f"{view['scenario_label']} · Stopped at {float(reached) / 60.0:.1f} of {_cfg_min} min"
                else:
                    _l5_line = f"{view['scenario_label']} · Completed ({_cfg_min} min)"
        if _l5_line:
            tk.Label(
                header, text=_l5_line, background=PALETTE["surface"],
                foreground=PALETTE["amber_text"] if view["classification"] == "partial_stopped" else PALETTE["ink_secondary"],
                font=FONTS["body"], anchor="w", wraplength=1100, justify="left",
            ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        else:
            tk.Label(
                header,
                text=(
                    f"{view['level_name']} · {view['scenario_label']} · Seed {seed_text} · "
                    f"{duration_text} · Started {(view['started_at_utc'] or '—')[:19]}"
                ),
                background=PALETTE["surface"], foreground=PALETTE["ink_secondary"],
                font=FONTS["body"], anchor="w", wraplength=1100, justify="left",
            ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))

        if view["classification"] == "artifact_excluded":
            NoticeStrip(
                detail,
                "This record is excluded from analytics: it is a Level 4 mount artefact "
                "(SimPy engine run stored under the Level 4 level), not a deterministic "
                "timetable result. The record itself is preserved unchanged in the store.",
                tone="info", wraplength=900,
            ).pack(fill="x", pady=(0, 12))
            self.update_idletasks()
            self._update_scroll_region()
            return

        # ── Passenger-service dashboard (P2.6.1-X, visual redesign Y) ─────
        # First viewport: compact header → editorial hero → Top 5 waiting
        # stops chart. Accounting/traffic/technical detail is collapsed
        # into Technical Details at the bottom (Y §8); nothing is deleted.
        self._stop_chart_expanded = False
        is_l4 = view["level_id"] == "x_junction"
        svc = view.get("passenger_service")
        chart_shown = False
        if is_l4:
            self._show_l4_hero(detail, view)
            NoticeStrip(
                detail,
                "Passenger demand and passenger-service metrics: Not simulated. "
                "Level 4 is a deterministic timetable/junction model; the metrics "
                "above are genuine timetable results for this record.",
                tone="info", wraplength=1100,
            ).pack(fill="x", pady=(0, 8))
            chart_shown = self._show_capture_charts(detail, extras, view)
            if not chart_shown:
                tk.Label(
                    detail,
                    text="No per-trip chart available for this record: signal-waiting-per-trip "
                         "detail is captured only during the just-finished run; timetable "
                         "aggregates are listed below.",
                    background=PALETTE["canvas"], foreground=PALETTE["ink_faint"],
                    font=FONTS["caption"], anchor="w", wraplength=900, justify="left",
                ).pack(anchor="w", pady=(0, 8))
        else:
            hero = self._passenger_hero_values(view, svc)
            self._show_passenger_hero(detail, view, hero)
            if view["level_id"] == "level5":
                # Simplification order (L5): Journey Breakdown -> Passengers
                # per Bus Line -> Longest Waiting Stops -> dynamics.
                # Key Findings are not rendered for Level 5 any more;
                # distribution/journey/vehicles live in Technical Details.
                chart_shown = self._show_journey_breakdown(detail, view, hero) or chart_shown
                chart_shown = self._show_bus_charts(detail, view) or chart_shown
                chart_shown = self._show_stop_waiting_chart(detail, view, svc) or chart_shown
                chart_shown = self._show_capture_charts(detail, extras, view) or chart_shown
            else:
                chart_shown = self._show_stop_waiting_chart(detail, view, svc)
                chart_shown = self._show_waiting_distribution(detail, svc) or chart_shown
                chart_shown = self._show_bus_charts(detail, view) or chart_shown
                chart_shown = self._show_journey_histogram(detail, svc, hero) or chart_shown
                chart_shown = self._show_capture_charts(detail, extras, view) or chart_shown
            if not chart_shown:
                tk.Label(
                    detail,
                    text="No analytical chart available for this record: individual passenger "
                         "observations/series were neither captured for this run nor stored "
                         "as run artefacts. Aggregate values are under Technical Details below.",
                    background=PALETTE["canvas"], foreground=PALETTE["ink_faint"],
                    font=FONTS["caption"], anchor="w", wraplength=900, justify="left",
                ).pack(anchor="w", pady=(0, 8))
        # ── Concise findings: not rendered for Level 5 (simplification pass);
        # levels 1-4 keep the previous tail position here.
        if view["level_id"] != "level5":
            self._show_concise_findings(detail, view, svc if not is_l4 else None)

        # ── Technical Details (collapsed): all secondary groups, safety,
        # traffic reconciliation and provenance. Data preserved, de-emphasised.
        self._show_technical_details(
            detail, view, record, is_l4,
            extras=extras, svc=svc, hero=hero if not is_l4 else None,
        )

        actions = tk.Frame(detail, background=PALETTE["canvas"])
        actions.pack(anchor="w", pady=(8, 12))
        ttk.Button(
            actions, text="Export record (JSON)", style="Secondary.TButton",
            command=lambda: self._export(record, view, kind="json"), cursor="hand2",
        ).pack(side="left", padx=(0, 8))
        ttk.Button(
            actions, text="Export metrics (CSV)", style="Secondary.TButton",
            command=lambda: self._export(record, view, kind="csv"), cursor="hand2",
        ).pack(side="left")
        # Content grew after the page was mapped: resize the scroll window
        # to the full requested height so the bottom is reachable (the body
        # <Configure> event only fires on size changes, not growth of reqheight).
        self.update_idletasks()
        self._update_scroll_region()

    @staticmethod
    # ── P2.6.1-X passenger-service presentation helpers ───────────────────

    @staticmethod
    def _fmt_min(seconds: float | None) -> str:
        from .run_results import format_minutes

        return format_minutes(seconds)

    @staticmethod
    def _passenger_hero_values(view: dict, svc: dict | None) -> dict[str, Any]:
        from .run_results import passenger_hero_values

        return passenger_hero_values(view, svc)

    def _show_passenger_hero(self, detail: tk.Frame, view: dict, hero: dict[str, Any]) -> None:
        frame = tk.Frame(detail, background=PALETTE["canvas"])
        frame.pack(fill="x", pady=(2, 0))
        for col in range(4):
            frame.columnconfigure(col, weight=1, uniform="xhero")
        is_l5 = view["level_id"] == "level5"
        eligible = hero["eligible"]
        n_text = f"n={eligible} completed journeys" if eligible is not None else "completed journeys"
        source_tag = {
            "passenger_service": "individual passenger records",
            "persisted record average": "persisted record average",
            "tracker completed average": "tracker completed-passenger average",
        }.get(str(hero["avg_wait_source"]), "")
        comp = hero["completed"]; dep = hero["departed"]
        comp_value = f"{comp} / {dep}" if (comp is not None and dep is not None) else "Unavailable"
        comp_sub = "passenger cohort (≠ duration coverage)"
        if hero["completion_rate_pct"] is not None:
            comp_sub = f"derived cohort rate {hero['completion_rate_pct']:.1f}%"
        if is_l5:
            # Step-1B (Level 5 only): carded KPIs in new order with exact
            # simplified texts; "55"/"100%" are computed, never hardcoded.
            _over = f"over {eligible} passengers" if eligible is not None else "over completed passengers"
            _rate = hero["completion_rate_pct"]
            _comp_sub_l5 = f"{_rate:g}% of departed passengers" if _rate is not None else "passengers who departed"
            # KPI card colours (owner-specified calm pairs, L5 cards only):
            # waiting pair gold/amber, journey+completed pair calm blue.
            cells = [
                ("AVG WAITING TIME", self._fmt_min(hero["avg_wait_s"]),
                 f"Average {_over}", PALETTE["amber_text"], True),
                ("AVG JOURNEY DURATION", self._fmt_min(hero["avg_journey_s"]),
                 f"Door to door, average {_over}", "#60A5FA", False),
                ("95% WAIT UNDER", self._fmt_min(hero["p95_wait_s"]),
                 "95% of passengers waited less than this", PALETTE["amber_text"], False),
                ("COMPLETED JOURNEYS", comp_value, _comp_sub_l5, "#60A5FA", False),
            ]
        else:
            # Levels 1-3: previous hero presentation unchanged.
            cells = [
                ("AVERAGE PASSENGER WAITING TIME", self._fmt_min(hero["avg_wait_s"]),
                 f"Mean total waiting before boarding · {n_text}" + (f" · {source_tag}" if source_tag else ""), PALETTE["amber"], True),
                ("COMPLETED PASSENGER JOURNEYS", comp_value, comp_sub, PALETTE["accent"], False),
                ("AVERAGE PASSENGER JOURNEY DURATION", self._fmt_min(hero["avg_journey_s"]),
                 f"Mean door-to-door · {n_text}", PALETTE["blue"], False),
                ("95TH-PERCENTILE WAITING TIME", self._fmt_min(hero["p95_wait_s"]),
                 f"95th percentile total waiting · {n_text}", PALETTE["amber"], False),
            ]
        # Semantic colours: waiting amber, completed teal, journey blue.
        _cell_bg = PALETTE["surface"] if is_l5 else PALETTE["canvas"]
        for col, (label, value, sub, color, prominent) in enumerate(cells):
            if is_l5:
                cell = tk.Frame(frame, background=_cell_bg, padx=16, pady=12)
            else:
                cell = tk.Frame(frame, background=_cell_bg)
            cell.grid(row=0, column=col, sticky="nsew", padx=(0, 16 if col < 3 else 0))
            if is_l5:
                tk.Frame(cell, background=color, height=4).pack(fill="x")
            _label_fg = color if prominent else PALETTE["ink_muted"]
            tk.Label(cell, text=label, background=_cell_bg, foreground=_label_fg,
                     font=("Segoe UI", 9, "bold"), wraplength=280, justify="left", anchor="w").pack(anchor="w", pady=(6, 0) if is_l5 else (0, 0))
            _num_size = (38 if prominent else 30) if is_l5 else (34 if prominent else 26)
            _num_font = ("Segoe UI", _num_size, "bold")
            tk.Label(cell, text=value, background=_cell_bg,
                     foreground=color if value != "Unavailable" else PALETTE["ink_faint"],
                     font=_num_font, anchor="w",
                     wraplength=280, justify="left").pack(anchor="w", pady=(1, 0))
            tk.Label(cell, text=sub, background=_cell_bg, foreground=PALETTE["ink_muted"],
                     font=("Segoe UI", 9), wraplength=280, justify="left", anchor="w").pack(anchor="w")
        # Supporting strip (small, secondary): medians/extremes/components/peaks.
        parts: list[str] = []
        if hero["median_wait_s"] is not None:
            parts.append(f"Median waiting {self._fmt_min(hero['median_wait_s'])}")
        if hero["max_wait_s"] is not None:
            parts.append(f"Longest waiting {self._fmt_min(hero['max_wait_s'])}")
        if hero["journey_p95_s"] is not None:
            parts.append(f"Journey p95 {self._fmt_min(hero['journey_p95_s'])}")
        if hero["avg_in_vehicle_s"] is not None:
            parts.append(f"Avg in-vehicle {self._fmt_min(hero['avg_in_vehicle_s'])}")
        if hero["avg_walking_s"] is not None:
            parts.append(f"Avg walking {self._fmt_min(hero['avg_walking_s'])}" + ("" if is_l5 else " (L5 artefacts)"))
        if hero["peak_queue"] is not None:
            parts.append(f"Peak waiting queue {hero['peak_queue']:,.0f} passengers" + ("" if is_l5 else " (supporting)"))
        if parts and not is_l5:
            tk.Label(detail, text="  ·  ".join(parts), background=PALETTE["canvas"],
                     foreground=PALETTE["ink_faint"], font=("Segoe UI", 9), anchor="w",
                     wraplength=1040, justify="left").pack(anchor="w", pady=(4, 0))

    def _show_journey_breakdown(self, detail: tk.Frame, view: dict, hero: dict[str, Any]) -> bool:
        """Level 5 only: one stacked bar showing the average journey split."""
        if view["level_id"] != "level5":
            return False
        wait_s = hero.get("avg_wait_s")
        veh_s = hero.get("avg_in_vehicle_s")
        walk_s = hero.get("avg_walking_s")
        if wait_s is None or veh_s is None or walk_s is None:
            return False
        parts = [
            ("Waiting", float(wait_s), PALETTE["amber_text"]),
            ("On the bus", float(veh_s), PALETTE["accent"]),
            ("Walking", float(walk_s), PALETTE["walk"]),
        ]
        total = sum(v for _l, v, _c in parts)
        journey_s = hero.get("avg_journey_s")
        if journey_s is not None and float(journey_s) - total > 5:
            parts.append(("Other", float(journey_s) - total, PALETTE["ink_faint"]))
            total = sum(v for _l, v, _c in parts)
        if total <= 0:
            return False
        segments = [(label, value, color, round(100.0 * value / total)) for label, value, color in parts]
        self._section_title(detail, "Journey Breakdown").pack(fill="x", pady=(18, 8))
        chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=120)
        chart.pack(fill="x", padx=0, pady=(0, 8))
        chart.bind("<Configure>", lambda e: self._draw_journey_breakdown(chart, segments, e.width, e.height))
        chart.update_idletasks()
        self._draw_journey_breakdown(chart, segments, chart.winfo_width(), chart.winfo_height())
        return True

    @staticmethod
    def _draw_journey_breakdown(canvas: tk.Canvas, segments: list, width: int, height: int) -> None:
        """segments: (label, value_s, colour, percent). Stacked bar + legend."""
        import tkinter.font as tkfont

        canvas.delete("all")
        if width < 320 or not segments:
            return
        total = sum(float(v) for _l, v, _c, _p in segments)
        if total <= 0:
            return
        x0, x1 = 24, width - 24
        y0, bar_h = 18, 44
        gap = 2
        avail = (x1 - x0) - gap * (len(segments) - 1)
        cum = 0.0
        for idx, (label, value, color, pct) in enumerate(segments):
            start = x0 + (cum / total) * avail + idx * gap
            cum += float(value)
            end = x0 + (cum / total) * avail + idx * gap
            if idx == len(segments) - 1:
                end = x1
            canvas.create_rectangle(start, y0, end, y0 + bar_h, fill=color, outline="")
            if end - start >= 70:
                fg = (PALETTE["accent_fg"] if color in (PALETTE["amber"], PALETTE["accent"], PALETTE["wait"], PALETTE["walk"], PALETTE["amber_text"])
                      else PALETTE["ink"])
                canvas.create_text((start + end) / 2, y0 + bar_h / 2, text=f"{pct}%",
                                   anchor="center", fill=fg, font=("Segoe UI", 12, "bold"))
        legend_font = tkfont.Font(font=("Segoe UI", 10))
        lx = x0
        legend_y = 84
        for label, value, color, pct in segments:
            text = f"{label}  {AnalyticsDashboardPage._fmt_min(float(value))}  ·  {pct}%"
            canvas.create_rectangle(lx, legend_y, lx + 10, legend_y + 10, fill=color, outline="")
            canvas.create_text(lx + 16, legend_y + 5, text=text, anchor="w",
                               fill=PALETTE["ink"], font=legend_font)
            lx += 16 + legend_font.measure(text) + 28

    def _show_l4_hero(self, detail: tk.Frame, view: dict) -> None:
        cards = {c["key"]: c for g in view["groups"] for c in g["cards"]}

        def disp(key: str) -> str:
            c = cards.get(key)
            return c["display"] if c and c.get("raw") is not None else "Unavailable"

        done, total = disp("completed_trips"), disp("departed_trips_by_time")
        cells = [
            ("COMPLETED BUS TRIPS", f"{done} / {total}" if total != "Unavailable" else done,
             "trips completed of departed by horizon"),
            ("AVERAGE SIGNAL WAITING TIME", disp("avg_signal_wait_s"), "per eligible junction entry"),
            ("MINIMUM COMPLETED LAYOVER", disp("min_layover_min"), "completed layovers"),
            ("COMPLETED LAYOVERS", disp("completed_layover_count"), "layovers completed in horizon"),
        ]
        frame = tk.Frame(detail, background=PALETTE["canvas"])
        frame.pack(fill="x", pady=(2, 0))
        for col in range(4):
            frame.columnconfigure(col, weight=1, uniform="l4hero")
        for col, (label, value, sub) in enumerate(cells):
            cell = tk.Frame(frame, background=PALETTE["canvas"])
            cell.grid(row=0, column=col, sticky="nsew", padx=(0, 16 if col < 3 else 0))
            tk.Label(cell, text=label, background=PALETTE["canvas"], foreground=PALETTE["ink_muted"],
                     font=FONTS["overline"], wraplength=280, justify="left", anchor="w").pack(anchor="w")
            tk.Label(cell, text=value, background=PALETTE["canvas"],
                     foreground=PALETTE["ink"] if value != "Unavailable" else PALETTE["ink_faint"],
                     font=("Consolas", 22, "bold"), anchor="w", wraplength=280, justify="left").pack(anchor="w", pady=(1, 0))
            tk.Label(cell, text=sub, background=PALETTE["canvas"], foreground=PALETTE["ink_muted"],
                     font=FONTS["caption"], wraplength=280, justify="left", anchor="w").pack(anchor="w")

    @staticmethod
    def _show_accounting_line(detail: tk.Frame, view: dict) -> None:
        flow = view.get("journey_flow") or []
        if not flow:
            return
        bits = []
        for s in flow:
            bits.append(f"{s['label']} {s['value']} ({s['caption']})")
        tk.Label(detail, text="Passenger accounting (secondary):  " + "  ·  ".join(bits),
                 background=PALETTE["canvas"], foreground=PALETTE["ink_faint"],
                 font=FONTS["mono_sm"], anchor="w", wraplength=1040, justify="left").pack(anchor="w", pady=(3, 0))

    @staticmethod
    def _stop_display_name(stop_id: str) -> str:
        from .run_results import stop_display_name

        return stop_display_name(str(stop_id))

    @staticmethod
    def _stop_waiting_rows(svc: dict | None) -> list[tuple[str, float, int]]:
        from .run_results import stop_waiting_rows

        return stop_waiting_rows(svc)

    @staticmethod
    def _top_stop_rows(svc: dict | None, limit: int = 5) -> list[tuple[str, float, int]]:
        from .run_results import top_stop_rows

        return top_stop_rows(svc, limit)

    def _show_stop_waiting_chart(self, detail: tk.Frame, view: dict, svc: dict | None) -> bool:
        is_l5 = view["level_id"] == "level5"
        rows_all = self._stop_waiting_rows(svc)
        if is_l5:
            # Simplification (Level 5 only): only stops with n >= 3 are
            # eligible; if none qualify, render nothing for this section.
            rows_all = [r for r in rows_all if r[2] >= 3]
            if not rows_all:
                return False
        if not rows_all:
            self._section_title(detail, "Average Waiting Time by Bus Stop").pack(fill="x", pady=(14, 2))
            tk.Label(detail, text="Unavailable for this record: per-stop waiting observations were not "
                                  "captured or stored for this run (hero averages above use whatever "
                                  "verified source exists). No stop chart is fabricated from queue sizes.",
                     background=PALETTE["canvas"], foreground=PALETTE["ink_faint"], font=("Segoe UI", 9),
                     anchor="w", wraplength=1040, justify="left").pack(anchor="w", pady=(0, 6))
            return False
        src = "SUMO personinfo/demand run artefacts" if view["level_id"] == "level5" else "engine passenger records captured at run completion"
        title_row = tk.Frame(detail, background=PALETTE["canvas"])
        title_row.pack(fill="x", pady=(18, 8) if is_l5 else (14, 2))
        expanded = bool(getattr(self, "_stop_chart_expanded", False))
        if is_l5:
            title_text = "Waiting Time by Stop" if expanded else "Longest Waiting Stops"
        else:
            title_text = "Average Waiting Time by Bus Stop" if expanded else "Top 5 Longest Passenger Waiting Stops"
        tk.Label(title_row, text=title_text, background=PALETTE["canvas"], foreground=PALETTE["ink"],
                 font=("Segoe UI", 15, "bold"), anchor="w").pack(side="left")
        self._stop_toggle_btn = ttk.Button(
            title_row, text="Show Top 5 Only" if expanded else "View All Stops",
            style="Secondary.TButton", cursor="hand2",
        )
        self._stop_toggle_btn.pack(side="right")
        container = tk.Frame(detail, background=PALETTE["canvas"])
        container.pack(fill="x")

        def _render() -> None:
            for child in container.winfo_children():
                child.destroy()
            rows = rows_all if self._stop_chart_expanded else rows_all[:5]
            if is_l5:
                subtitle = "Average wait before boarding · stops with 3+ passengers"
            else:
                note = (f"All {len(rows_all)} stops with valid observations, worst first. " if self._stop_chart_expanded
                        else f"Showing the 5 highest of {len(rows_all)} stops with valid observations. ")
                if len(rows_all) < 5:
                    note = (f"Only {len(rows_all)} stop(s) have valid observations for this run, so fewer "
                            "than five rows are shown. ")
                subtitle = (f"{note}Average waiting time before boarding (minutes) · "
                            f"completed journeys · Source: {src}. Stops with n ≤ 2 are low-sample.")
            tk.Label(container, text=subtitle,
                     background=PALETTE["canvas"], foreground=PALETTE["ink_muted"], font=("Segoe UI", 9),
                     anchor="w", wraplength=1040, justify="left").pack(anchor="w", pady=(0, 4))
            height = (36 + len(rows) * 40) if is_l5 else (58 + len(rows) * 34)
            chart = tk.Canvas(container, background=PALETTE["surface"], highlightthickness=0, height=height)
            chart.pack(fill="x", padx=0, pady=(0, 8))
            chart.bind("<Configure>", lambda e: self._draw_stop_bars(chart, rows, e.width, e.height, l5_plain=is_l5))
            chart.update_idletasks()
            self._draw_stop_bars(chart, rows, chart.winfo_width(), chart.winfo_height(), l5_plain=is_l5)

        def _toggle() -> None:
            self._stop_chart_expanded = not self._stop_chart_expanded
            self._stop_toggle_btn.configure(
                text="Show Top 5 Only" if self._stop_chart_expanded else "View All Stops")
            _expanded_title = ("Waiting Time by Stop" if is_l5 else "Average Waiting Time by Bus Stop")
            _collapsed_title = ("Longest Waiting Stops" if is_l5 else "Top 5 Longest Passenger Waiting Stops")
            for child in title_row.winfo_children():
                if isinstance(child, tk.Label):
                    child.configure(text=_expanded_title if self._stop_chart_expanded else _collapsed_title)
            _render()
            self.update_idletasks()
            self._update_scroll_region()

        self._stop_toggle_btn.configure(command=_toggle)
        _render()
        return True

    @staticmethod
    def _draw_stop_bars(canvas: tk.Canvas, rows: list[tuple[str, float, int]], width: int, height: int,
                        *, l5_plain: bool = False) -> None:
        canvas.delete("all")
        if width < 360 or not rows:
            y = 12
            for stop, mean_min, n in rows[:40]:
                _txt = f"{mean_min:.1f} min · {n} passengers" if l5_plain else f"{mean_min:.1f} min · n={n}"
                canvas.create_text(10, y, text=f"{AnalyticsDashboardPage._stop_display_name(stop)}  {_txt}", anchor="w",
                                   fill=PALETTE["ink_secondary"], font=("Segoe UI", 10))
                y += 18
            return
        max_v = max(r[1] for r in rows) or 1.0
        left, right = (118, width - 230) if l5_plain else (86, width - 230)
        if l5_plain:
            top, bottom = 14, height - 14
        else:
            top, bottom = 20, height - 38
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            gx = left + frac * (right - left)
            canvas.create_line(gx, top, gx, bottom, fill=PALETTE["border_subtle"])
            if not l5_plain:
                canvas.create_text(gx, bottom + 13, text=f"{max_v * frac:.1f}", anchor="center",
                                   fill=PALETTE["ink_muted"], font=("Segoe UI", 9))
        if not l5_plain:
            canvas.create_text((left + right) / 2, height - 4, text="Average waiting time (minutes)",
                               anchor="center", fill=PALETTE["ink_secondary"], font=("Segoe UI", 9))
        step = (bottom - top) / max(1, len(rows))
        bar_h = min(22, max(8, int(step * 0.55))) if l5_plain else min(17, max(8, int(step * 0.55)))
        for i, (stop, mean_min, n) in enumerate(rows):
            y0 = top + i * step + (step - bar_h) / 2
            low = n <= 2
            # Bar colour encodes waiting magnitude only (always amber);
            # sample reliability is the separate text badge.
            canvas.create_text(left - 9, y0 + bar_h / 2, text=AnalyticsDashboardPage._stop_display_name(stop), anchor="e",
                               fill=PALETTE["ink"], font=("Segoe UI", 10, "bold"))
            bw = (right - left) * (mean_min / max_v) if max_v > 0 else 0
            canvas.create_rectangle(left, y0, left + bw, y0 + bar_h,
                                    fill=PALETTE["amber_text"] if l5_plain else PALETTE["amber"], outline="")
            if l5_plain:
                label = f"{mean_min:.1f} min · {n} passengers"
                label_fill = PALETTE["ink"]
            else:
                label = f"{mean_min:.1f} min · n={n}" + (" · low sample" if low else "")
                label_fill = PALETTE["amber_text"] if low else PALETTE["ink"]
            canvas.create_text(left + bw + 9, y0 + bar_h / 2, text=label, anchor="w",
                               fill=label_fill,
                               font=("Segoe UI", 10, "bold"))

    @staticmethod
    def _waiting_histogram_bins(observations_s: list[float]) -> list[tuple[str, int, float]]:
        from .run_results import waiting_histogram_bins

        return waiting_histogram_bins(observations_s)

    @staticmethod
    def _journey_histogram_bins(observations_s: list[float], buckets: int = 8) -> list[tuple[str, int]]:
        from .run_results import journey_histogram_bins

        return journey_histogram_bins(observations_s, buckets)

    @staticmethod
    def _draw_column_histogram(canvas: tk.Canvas, bars: list[tuple[str, int, str]], width: int, height: int,
                               x_title: str, y_title: str, bar_color: str | None = None) -> None:
        """bars: (x_label, count, top_label). Vertical columns with count axis."""
        canvas.delete("all")
        if width < 320 or not bars:
            return
        max_c = max(b[1] for b in bars) or 1
        left, right, top, bottom = 52, width - 16, 34, height - 52
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            gy = bottom - frac * (bottom - top)
            canvas.create_line(left, gy, right, gy, fill=PALETTE["border_subtle"])
            canvas.create_text(left - 6, gy, text=f"{max_c * frac:.0f}", anchor="e",
                               fill=PALETTE["ink_muted"], font=("Segoe UI", 9))
        canvas.create_line(left, bottom, right, bottom, fill=PALETTE["border_strong"])
        canvas.create_line(left, top, left, bottom, fill=PALETTE["border_strong"])
        slot = (right - left) / len(bars)
        bar_w = min(90, slot * 0.62)
        for i, (label, count, top_label) in enumerate(bars):
            cx = left + slot * i + slot / 2
            bh = (bottom - top) * (count / max_c) if max_c > 0 else 0
            canvas.create_rectangle(cx - bar_w / 2, bottom - bh, cx + bar_w / 2, bottom,
                                    fill=bar_color or PALETTE["accent"], outline="")
            canvas.create_text(cx, bottom - bh - 8, text=top_label, anchor="center",
                               fill=PALETTE["ink"], font=("Segoe UI", 10, "bold"))
            canvas.create_text(cx, bottom + 12, text=label, anchor="center",
                               fill=PALETTE["ink_secondary"], font=("Segoe UI", 9))
        canvas.create_text((left + right) / 2, height - 6, text=x_title, anchor="center",
                           fill=PALETTE["ink_secondary"], font=("Segoe UI", 9))
        if y_title:
            canvas.create_text(12, (top + bottom) / 2, text=y_title, anchor="center", angle=90,
                               fill=PALETTE["ink_secondary"], font=("Segoe UI", 9))

    def _show_waiting_distribution(
        self, detail: tk.Frame, svc: dict | None, *, bg: str | None = None, subtitle: str | None = None
    ) -> bool:
        obs = (svc or {}).get("waiting_observations_s") or []
        if not obs:
            return False
        bins = self._waiting_histogram_bins([float(v) for v in obs])
        total = sum(c for _l, c, _p in bins)
        self._section_title(detail, "Passenger Waiting-Time Distribution", bg=bg).pack(fill="x", pady=(14, 2))
        tk.Label(detail, text=subtitle or (f"Total passenger waiting time per completed journey (individual observations, n={total}). "
                              "Bins sum to the eligible completed population."),
                 background=bg or PALETTE["canvas"], foreground=PALETTE["ink_muted"], font=("Segoe UI", 9),
                 anchor="w", wraplength=1040, justify="left").pack(anchor="w", pady=(0, 4))
        bars = [(label, count, f"{count} · {pct:.1f}%") for label, count, pct in bins]
        chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=230)
        chart.pack(fill="x", pady=(0, 8))
        chart.bind("<Configure>", lambda e: self._draw_column_histogram(
            chart, bars, e.width, e.height,
            "Total passenger waiting time (minutes)", "Completed passengers (count)", bar_color=PALETTE["amber"]))
        chart.update_idletasks()
        self._draw_column_histogram(chart, bars, chart.winfo_width(), chart.winfo_height(),
                                    "Total passenger waiting time (minutes)", "Completed passengers (count)",
                                    bar_color=PALETTE["amber"])
        return True

    def _show_journey_histogram(
        self, detail: tk.Frame, svc: dict | None, hero: dict[str, Any],
        *, bg: str | None = None, subtitle: str | None = None,
    ) -> bool:
        obs = (svc or {}).get("journey_observations_s") or []
        if not obs:
            return False
        bins = self._journey_histogram_bins([float(v) for v in obs])
        bars = [(label, count, str(count)) for label, count in bins]
        self._section_title(detail, "Passenger Journey Duration", bg=bg).pack(fill="x", pady=(14, 2))
        comp_parts = []
        if hero["avg_wait_s"] is not None:
            comp_parts.append(f"waiting {self._fmt_min(hero['avg_wait_s'])}")
        if hero["avg_in_vehicle_s"] is not None:
            comp_parts.append(f"in-vehicle {self._fmt_min(hero['avg_in_vehicle_s'])}")
        if hero["avg_walking_s"] is not None:
            comp_parts.append(f"walking {self._fmt_min(hero['avg_walking_s'])}")
        comp_text = (" Mean components (completed journeys): " + " · ".join(comp_parts) + "."
                     if comp_parts else "")
        tk.Label(detail, text=subtitle or (f"Door-to-door journey duration for completed journeys (n={len(obs)}). "
                              f"Journey duration includes waiting and in-vehicle time.{comp_text}"),
                 background=bg or PALETTE["canvas"], foreground=PALETTE["ink_muted"], font=("Segoe UI", 9),
                 anchor="w", wraplength=1040, justify="left").pack(anchor="w", pady=(0, 4))
        chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=230)
        chart.pack(fill="x", pady=(0, 8))
        chart.bind("<Configure>", lambda e: self._draw_column_histogram(
            chart, bars, e.width, e.height,
            "Journey duration (minutes)", "Completed journeys (count)", bar_color=PALETTE["blue"]))
        chart.update_idletasks()
        self._draw_column_histogram(chart, bars, chart.winfo_width(), chart.winfo_height(),
                                    "Journey duration (minutes)", "Completed journeys (count)",
                                    bar_color=PALETTE["blue"])
        return True

    @staticmethod
    def _draw_count_hbars(canvas: tk.Canvas, bars: list[tuple[str, int]], width: int, height: int,
                          x_title: str, colors: list[str] | None = None,
                          displays: list[str] | None = None, *, hide_axis: bool = False) -> None:
        canvas.delete("all")
        if width < 320 or not bars:
            return
        max_v = max(v for _l, v in bars) or 1
        left, right, top, bottom = 90, width - 70, 14, height - 36
        if not hide_axis:
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                gx = left + frac * (right - left)
                canvas.create_line(gx, top, gx, bottom, fill=PALETTE["border_subtle"])
                canvas.create_text(gx, bottom + 11, text=f"{max_v * frac:.0f}", anchor="center",
                                   fill=PALETTE["ink_muted"], font=("Segoe UI", 9))
            canvas.create_text((left + right) / 2, height - 4, text=x_title, anchor="center",
                               fill=PALETTE["ink_secondary"], font=("Segoe UI", 9))
        step = (bottom - top) / max(1, len(bars))
        bar_h = min(22, max(8, int(step * 0.62))) if hide_axis else min(18, max(8, int(step * 0.58)))
        for i, (label, value) in enumerate(bars):
            y0 = top + i * step + (step - bar_h) / 2
            canvas.create_text(left - 8, y0 + bar_h / 2, text=label, anchor="e",
                               fill=PALETTE["ink"], font=("Segoe UI", 10, "bold"))
            bw = (right - left) * (value / max_v) if max_v > 0 else 0
            fill_color = colors[i] if colors and i < len(colors) else PALETTE["accent"]
            canvas.create_rectangle(left, y0, left + bw, y0 + bar_h, fill=fill_color, outline="")
            display = displays[i] if displays and i < len(displays) else f"{value}"
            canvas.create_text(left + bw + 8, y0 + bar_h / 2, text=display, anchor="w",
                               fill=PALETTE["ink"], font=("Segoe UI", 10, "bold"))

    def _show_bus_detail_rows(self, parent: tk.Frame, perf: dict) -> None:
        """Per-bus boarding rows (used in Technical Details; no warning text)."""
        bus_rows = sorted(perf["buses"], key=lambda b: (-int(b["boardings"]), b["bus_id"]))
        panel = SurfacePanel(parent, bg=PALETTE["surface"], border_color=PALETTE["border"], padx=16, pady=8)
        panel.pack(fill="x", pady=(0, 6))
        for entry in bus_rows:
            speed = entry.get("avg_speed_kmh")
            ride = entry.get("avg_ride_duration_s")
            psec = entry.get("passenger_seconds")
            trip = entry.get("trip_duration_s")
            tk.Label(panel.inner,
                     text=(f"{entry['bus_id']}  ·  Boardings {entry['boardings']}"
                           + (f"  ·  Passenger-seconds {psec:,.0f} s" if isinstance(psec, (int, float)) else "")
                           + (f"  ·  Avg ride {ride:.0f} s" if isinstance(ride, (int, float)) else "")
                           + (f"  ·  Trip {trip:.0f} s" if isinstance(trip, (int, float)) else "")
                           + (f"  ·  Avg trip speed {speed:.1f} km/h" if isinstance(speed, (int, float)) else "")),
                     background=PALETTE["surface"], foreground=PALETTE["ink_secondary"],
                     font=FONTS["body"], anchor="w", wraplength=1100, justify="left").pack(anchor="w", pady=2)

    def _show_bus_charts(self, detail: tk.Frame, view: dict) -> bool:
        perf = view.get("bus_performance")
        if not perf:
            return False
        if view["level_id"] == "level5":
            # Simplification (Level 5 only): one line chart in live-view
            # colours; per-bus detail lives in Technical Details.
            self._section_title(detail, "Passengers per Bus Line").pack(fill="x", pady=(18, 8))
            line_bars = [(str(e["line"]), int(e["boardings"])) for e in perf["lines"]]
            _colors = [BUS_LINE_COLORS.get(label, PALETTE["accent"]) for label, _v in line_bars]
            chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0,
                              height=56 + len(line_bars) * 40)
            chart.pack(fill="x", padx=0, pady=(0, 8))
            chart.bind("<Configure>", lambda e: self._draw_count_hbars(
                chart, line_bars, e.width, e.height, " ", colors=_colors, hide_axis=True))
            chart.update_idletasks()
            self._draw_count_hbars(chart, line_bars, chart.winfo_width(), chart.winfo_height(), " ", colors=_colors, hide_axis=True)
            return True
        self._section_title(detail, "Bus and Bus-Line Performance").pack(fill="x", pady=(14, 2))
        tk.Label(detail, text="Cumulative passenger boardings from SUMO ride stages (run artefacts). "
                              "Shares are of total recorded boarding events (not passenger completion). "
                              "Passenger-seconds = Σ ride durations per bus (seconds), secondary; "
                              "no utilization percentage is shown.",
                 background=PALETTE["canvas"], foreground=PALETTE["ink_muted"], font=("Segoe UI", 9),
                 anchor="w", wraplength=1040, justify="left").pack(anchor="w", pady=(0, 4))
        line_bars = [(f"Line {e['line']}", int(e["boardings"])) for e in perf["lines"]]
        _total_boardings = sum(v for _l, v in line_bars)
        _line_displays = [
            f"{v} · {100.0 * v / _total_boardings:.0f}%" if _total_boardings > 0 else f"{v}"
            for _l, v in line_bars
        ]
        # Teal family, one distinct shade per line (B1/B2/B3 order as recorded).
        _line_colors = [PALETTE["accent"], "#2E8C7A", "#63CDB4"]
        chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=138)
        chart.pack(fill="x", pady=(0, 6))
        chart.bind("<Configure>", lambda e: self._draw_count_hbars(
            chart, line_bars, e.width, e.height,
            "Boardings (passengers) · share of total boardings", colors=_line_colors, displays=_line_displays))
        chart.update_idletasks()
        self._draw_count_hbars(chart, line_bars, chart.winfo_width(), chart.winfo_height(),
                               "Boardings (passengers) · share of total boardings",
                               colors=_line_colors, displays=_line_displays)
        bus_rows = sorted(perf["buses"], key=lambda b: (-int(b["boardings"]), b["bus_id"]))
        bus_bars = [(str(b["bus_id"]), int(b["boardings"])) for b in bus_rows]
        chart2 = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0,
                           height=44 + len(bus_bars) * 26)
        chart2.pack(fill="x", pady=(0, 6))
        chart2.bind("<Configure>", lambda e: self._draw_count_hbars(chart2, bus_bars, e.width, e.height, "Boardings (passengers)"))
        chart2.update_idletasks()
        self._draw_count_hbars(chart2, bus_bars, chart2.winfo_width(), chart2.winfo_height(), "Boardings (passengers)")
        zeros = [str(b["bus_id"]) for b in bus_rows if int(b["boardings"]) == 0]
        if zeros:
            tk.Label(detail, text=f"Zero boardings in evidence: {', '.join(zeros)} stopped in service but boarded "
                                  "no passenger in this run. Zero boardings alone is not classified as a defect.",
                     background=PALETTE["canvas"], foreground=PALETTE["amber_text"], font=("Segoe UI", 9),
                     anchor="w", wraplength=1040, justify="left").pack(anchor="w", pady=(0, 4))
        self._show_bus_detail_rows(detail, perf)
        return True

    def _show_traffic_flow_compact(self, detail: tk.Frame, view: dict, *, heading: bool = True) -> None:
        m = {c["key"]: c.get("raw") for g in view["groups"] for c in g["cards"]}
        ins, arr = m.get("inserted_total"), m.get("arrived_total")
        cars, buses_v = m.get("active_cars"), m.get("active_buses")
        if not all(isinstance(v, (int, float)) for v in (ins, arr, cars, buses_v)):
            return
        if float(ins) != float(arr) + float(cars) + float(buses_v):
            return
        if heading:
            SectionHeader(detail, "Traffic Flow (secondary)").pack(fill="x", pady=(8, 4))
            panel = SurfacePanel(detail, bg=PALETTE["surface"], border_color=PALETTE["border"], padx=16, pady=8)
            panel.pack(fill="x", pady=(0, 6))
            host = panel.inner
        else:
            tk.Label(detail, text="TRAFFIC FLOW (SECONDARY)", background=PALETTE["surface"],
                     foreground=PALETTE["ink_muted"], font=FONTS["overline"], anchor="w").pack(anchor="w", pady=(2, 4))
            host = detail
        tk.Label(host,
                 text=(f"{ins:,.0f} vehicles inserted  →  {arr:,.0f} arrived  +  "
                       f"{cars:,.0f} cars remaining  +  {buses_v:,.0f} buses remaining"
                       "   ·   conservation verified for this record (inserted = arrived + in network at stop)"),
                 background=PALETTE["surface"], foreground=PALETTE["ink_secondary"],
                 font=FONTS["body"], anchor="w", wraplength=1040, justify="left").pack(anchor="w")

    # ── P2.6.1-Y concise findings + collapsed technical details ───────────

    @staticmethod
    def _section_title(parent: tk.Frame, text: str, bg: str | None = None) -> tk.Label:
        """Large section heading for the Results dashboard (Y §3: 19–21 px)."""
        return tk.Label(
            parent, text=text, background=bg or PALETTE["canvas"], foreground=PALETTE["ink"],
            font=("Segoe UI", 15, "bold"), anchor="w", justify="left",
        )

    @staticmethod
    def _concise_findings(view: dict, svc: dict | None) -> list[tuple[str, str]]:
        from .run_results import concise_findings

        return concise_findings(view, svc)

    def _show_concise_findings(self, detail: tk.Frame, view: dict, svc: dict | None) -> None:
        findings = self._concise_findings(view, svc)
        if not findings:
            return
        self._section_title(detail, "Key Findings").pack(fill="x", pady=(14, 6))
        colors = {"teal": PALETTE["accent"], "amber": PALETTE["amber"], "muted": PALETTE["ink_muted"]}
        for key, text in findings:
            row = tk.Frame(detail, background=PALETTE["canvas"])
            row.pack(fill="x", pady=2)
            dot = tk.Canvas(row, background=PALETTE["canvas"], highlightthickness=0, width=12, height=16)
            dot.pack(side="left")
            dot.create_oval(2, 5, 10, 13, fill=colors.get(key, PALETTE["ink_muted"]), outline="")
            tk.Label(row, text=text, background=PALETTE["canvas"], foreground=PALETTE["ink"],
                     font=("Segoe UI", 11), anchor="w", wraplength=1040, justify="left").pack(side="left", fill="x", expand=True)

    def _show_technical_details(
        self, detail: tk.Frame, view: dict, record, is_l4: bool,
        *, extras: dict | None = None, svc: dict | None = None, hero: dict | None = None,
    ) -> None:
        """Collapsed container for every secondary group (Y §8). Default hidden."""
        header_row = tk.Frame(detail, background=PALETTE["canvas"])
        header_row.pack(fill="x", pady=(12, 4))
        toggle = ttk.Button(header_row, text="Technical Details ▸", style="Secondary.TButton", cursor="hand2")
        toggle.pack(anchor="w")
        panel = SurfacePanel(detail, bg=PALETTE["surface"], border_color=PALETTE["border"], padx=16, pady=10)

        def _toggle() -> None:
            if panel.winfo_manager():
                panel.pack_forget()
                toggle.configure(text="Technical Details ▸")
            else:
                panel.pack(fill="x", pady=(0, 6))
                toggle.configure(text="Technical Details ▾")
            # Opening/closing changes the requested height: resize the
            # scroll window so packed content is not squeezed/off-screen.
            self.update_idletasks()
            self._update_scroll_region()

        toggle.configure(command=_toggle)
        inner = panel.inner
        if view["level_id"] == "level5":
            # Simplification (Level 5 only): secondary charts at the TOP of
            # Technical Details, in this order, built with the same builders
            # (their <Configure> redraws cover the hidden->shown transition).
            _run_dir = (extras or {}).get("run_directory") or (record.metadata or {}).get("run_directory")
            if _run_dir:
                self._show_l5_artifact_charts(
                    inner, str(_run_dir), include_passenger_series=False, include_vehicles=True,
                    bg=PALETTE["surface"])
            if svc is not None:
                self._show_waiting_distribution(
                    inner, svc, bg=PALETTE["surface"], subtitle="How long each passenger waited")
            if svc is not None and hero is not None:
                self._show_journey_histogram(
                    inner, svc, hero, bg=PALETTE["surface"],
                    subtitle="Total time per passenger, door to door")
            _perf = view.get("bus_performance")
            if _perf:
                self._show_bus_detail_rows(inner, _perf)
        # Traffic-flow reconciliation lives here (secondary; identity-gated).
        if view["level_id"] == "level5":
            self._show_traffic_flow_compact(inner, view, heading=False)
        for group in view["groups"]:
            title = "Safety Diagnostics" if group["title"] == "Safety" else group["title"]
            tk.Label(inner, text=title.upper(), background=PALETTE["surface"],
                     foreground=PALETTE["ink_muted"], font=FONTS["overline"], anchor="w").pack(anchor="w", pady=(10, 4))
            if group["title"] == "Safety":
                tk.Label(inner, text="Recorded counters for this run. Exposure depends on simulation "
                                     "duration and traffic volume; a recorded zero is genuine for this "
                                     "run, not proof that collisions are impossible.",
                         background=PALETTE["surface"], foreground=PALETTE["ink_muted"],
                         font=FONTS["caption"], anchor="w", wraplength=1040, justify="left").pack(anchor="w", pady=(0, 4))
            for idx, card in enumerate(group["cards"]):
                row = tk.Frame(inner, background=PALETTE["surface"])
                row.pack(fill="x", pady=3)
                tk.Label(row, text=card["label"], background=PALETTE["surface"],
                         foreground=PALETTE["ink_secondary"], font=FONTS["body"],
                         anchor="w", wraplength=430, justify="left").pack(side="left", fill="x", expand=True)
                value_fg = PALETTE["ink_faint"] if card["state"] == "unavailable" else PALETTE["ink"]
                tk.Label(row, text=card["display"], background=PALETTE["surface"],
                         foreground=value_fg, font=FONTS["body_bold"], anchor="e").pack(side="right")
                if card.get("note") and card["state"] != "invalid_incomplete":
                    tk.Label(row, text=f"  ·  {card['note']}", background=PALETTE["surface"],
                             foreground=PALETTE["ink_faint"], font=FONTS["mono_sm"],
                             anchor="w", wraplength=430, justify="left").pack(side="left")
                if idx < len(group["cards"]) - 1:
                    Hairline(inner, color=PALETTE["border_subtle"]).pack(fill="x", pady=2)
        tk.Label(inner,
                 text=(f"Engine provenance: {view['provenance_engine']} · Run ID: {view['run_id']} · "
                       f"Started {(view['started_at_utc'] or '—')[:19]} · Wall duration "
                       f"{view['duration_s'] if view['duration_s'] is not None else '—'} s"
                       + "".join(f" · {label}: {value}" for label, value in view["config_summary"])),
                 background=PALETTE["surface"], foreground=PALETTE["ink_faint"],
                 font=FONTS["mono_sm"], anchor="w", wraplength=1040, justify="left").pack(anchor="w", pady=(12, 2))

    @staticmethod
    def _completion_progress(view: dict) -> tuple[str, str, str] | None:
        from .run_results import completion_progress

        return completion_progress(view)

    @staticmethod
    def _draw_progress_bar(canvas: tk.Canvas, fraction: float, width: int) -> None:
        canvas.delete("all")
        if width < 40:
            return
        frac = min(1.0, max(0.0, float(fraction)))
        canvas.create_rectangle(0, 3, width, 15, fill=PALETTE["surface_elevated"], outline="")
        canvas.create_rectangle(0, 3, int(width * frac), 15, fill=PALETTE["accent"], outline="")

    def _show_technical_diagnostics(self, detail: tk.Frame, group: dict, label: str = "Technical Diagnostics") -> None:
        """Collapsed low-priority diagnostics (overheads / safety), hidden by default."""
        header_row = tk.Frame(detail, background=PALETTE["canvas"])
        header_row.pack(fill="x", pady=(10, 4))
        panel = SurfacePanel(detail, bg=PALETTE["surface"], border_color=PALETTE["border"], padx=16, pady=8)
        toggle = ttk.Button(
            header_row, text=f"{label} ▸", style="Secondary.TButton", cursor="hand2",
        )
        toggle.pack(anchor="w")

        def _toggle() -> None:
            if panel.winfo_manager():
                panel.pack_forget()
                toggle.configure(text=f"{label} ▸")
            else:
                panel.pack(fill="x", pady=(0, 6))
                toggle.configure(text=f"{label} ▾")

        toggle.configure(command=_toggle)
        if label == "Safety Diagnostics":
            tk.Label(
                panel.inner,
                text="Recorded counters for this run. Exposure depends on simulation duration and "
                     "traffic volume; a recorded zero is a genuine zero for this run, not proof "
                     "that collisions are impossible.",
                background=PALETTE["surface"], foreground=PALETTE["ink_muted"],
                font=FONTS["caption"], anchor="w", wraplength=1100, justify="left",
            ).pack(anchor="w", pady=(0, 4))
        for idx, card in enumerate(group["cards"]):
            row = tk.Frame(panel.inner, background=PALETTE["surface"])
            row.pack(fill="x", pady=2)
            tk.Label(
                row, text=card["label"], background=PALETTE["surface"],
                foreground=PALETTE["ink_muted"], font=FONTS["caption"], anchor="w",
                wraplength=430, justify="left",
            ).pack(side="left", fill="x", expand=True)
            tk.Label(
                row, text=card["display"], background=PALETTE["surface"],
                foreground=PALETTE["ink_secondary"], font=FONTS["mono_sm"], anchor="e",
            ).pack(side="right")
            if idx < len(group["cards"]) - 1:
                Hairline(panel.inner, color=PALETTE["border_subtle"]).pack(fill="x", pady=2)

    def _show_capture_charts(self, detail: tk.Frame, extras: dict, view: dict) -> bool:
        """Finish-captured series / run-artefact charts (genuine data only)."""
        shown = False
        kind = extras.get("kind")
        if kind == "corridor" and extras.get("waiting_series"):
            self._section_title(detail, "Waiting Passengers Over Time (captured at finish)").pack(fill="x", pady=(14, 6))
            chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=190)
            chart.pack(fill="x", pady=(0, 10))
            series = [(float(t), float(v)) for t, v in extras["waiting_series"]]
            chart.bind("<Configure>", lambda e: self._draw_series(chart, series, e.width, e.height, PALETTE["amber"], y_title="Passengers"))
            chart.update_idletasks()
            self._draw_series(chart, series, chart.winfo_width(), chart.winfo_height(), PALETTE["amber"], y_title="Passengers")
            shown = True
        if kind == "corridor" and extras.get("completed_series"):
            self._section_title(detail, "Completed Passengers Over Time (captured at finish)").pack(fill="x", pady=(14, 6))
            chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=170)
            chart.pack(fill="x", pady=(0, 10))
            series = [(float(t), float(v)) for t, v in extras["completed_series"]]
            chart.bind("<Configure>", lambda e: self._draw_series(chart, series, e.width, e.height, PALETTE["accent"], y_title="Passengers"))
            chart.update_idletasks()
            self._draw_series(chart, series, chart.winfo_width(), chart.winfo_height(), PALETTE["accent"], y_title="Passengers")
            shown = True
        if kind == "l4" and extras.get("trips"):
            trips = extras["trips"]
            bars = [
                {
                    "label": f"{t['route_id']} {t['bus_id']} dep {t['dep_min']:.0f}m",
                    "value": float(t["signal_wait_s"]),
                    "display": f"{t['signal_wait_s']:.0f} s",
                }
                for t in trips
                if float(t.get("signal_wait_s") or 0) > 0
            ][:12]
            if bars:
                SectionHeader(detail, "Signal Waiting per Trip, Seconds (captured at finish)").pack(fill="x", pady=(10, 6))
                chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=max(70, 30 * len(bars) + 16))
                chart.pack(fill="x", pady=(0, 10))
                chart.bind("<Configure>", lambda e: self._draw_chart(chart, bars, e.width))
                # Synchronous draw (P2.6.1-T lesson): <Configure> alone can
                # leave a canvas blank when bound after geometry settles.
                chart.update_idletasks()
                self._draw_chart(chart, bars, chart.winfo_width())
                chart.after_idle(lambda: self._draw_chart(chart, bars, chart.winfo_width()))
                shown = True
        if kind == "l5" and extras.get("passenger_series"):
            series = [
                (float(t), float(w or 0)) for (t, w, _o, _d, _c) in extras["passenger_series"]
            ]
            onboard_series = [
                (float(t), float(o or 0)) for (t, _w, o, _d, _c) in extras["passenger_series"]
            ]
            if len(series) >= 2:
                self._section_title(detail, "Passengers Waiting and On Board" if view["level_id"] == "level5" else "Waiting & Onboard Passengers Over Time (captured at finish)").pack(fill="x", pady=(18, 8) if view["level_id"] == "level5" else (14, 6))
                chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=190)
                chart.pack(fill="x", padx=0, pady=(0, 10))
                chart.bind(
                    "<Configure>",
                    lambda e: self._draw_multi_series(
                        chart,
                        [(series, PALETTE["amber_text"], "Waiting"), (onboard_series, PALETTE["accent"], "Onboard")],
                        e.width, e.height, y_title="Passengers", line_width=3,
                    ),
                )
                chart.update_idletasks()
                self._draw_multi_series(
                    chart,
                    [(series, PALETTE["amber_text"], "Waiting"), (onboard_series, PALETTE["accent"], "Onboard")],
                    chart.winfo_width(), chart.winfo_height(), y_title="Passengers", line_width=3,
                )
                shown = True
        if kind == "l5" and extras.get("run_directory"):
            shown = self._show_l5_artifact_charts(
                detail,
                str(extras["run_directory"]),
                include_passenger_series=not extras.get("passenger_series"),
                include_vehicles=False,
            ) or shown
        return shown

    @staticmethod
    @staticmethod
    def _draw_multi_series(canvas: tk.Canvas, series_list: list, width: int, height: int, y_title: str = "",
                           *, line_width: int = 2) -> None:
        canvas.delete("all")
        points_all = [p for series, _c, _l in series_list for p in series]
        if width < 260 or height < 90 or len(points_all) < 2:
            return
        xs = [p[0] for p in points_all]
        y_max = max((p[1] for p in points_all), default=0.0) or 1.0
        x0, x1 = min(xs), max(xs)
        left, right, top, bottom = 48, width - 14, 26, height - 42
        # Horizontal gridlines + y tick labels.
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            gy = bottom - frac * (bottom - top)
            canvas.create_line(left, gy, right, gy, fill=PALETTE["border_subtle"])
            canvas.create_text(left - 6, gy, text=f"{y_max * frac:.0f}", anchor="e",
                               fill=PALETTE["ink_muted"], font=FONTS["mono_sm"])
        canvas.create_line(left, bottom, right, bottom, fill=PALETTE["border_strong"])
        canvas.create_line(left, top, left, bottom, fill=PALETTE["border_strong"])
        for series, color, _label in series_list:
            coords: list[float] = []
            for x, y in series:
                px = left + (x - x0) / (x1 - x0) * (right - left) if x1 > x0 else left
                py = bottom - (y / y_max) * (bottom - top)
                coords.extend([px, py])
            if len(coords) >= 4:
                canvas.create_line(*coords, fill=color, width=line_width)
        # Legend (top-right, on its own background so lines stay readable).
        legend_w = 150
        legend_x = right - legend_w
        canvas.create_rectangle(legend_x, 6, right, 6 + 20 * len(series_list) + 4,
                                fill=PALETTE["surface_elevated"], outline=PALETTE["border"])
        ly = 16
        for _series, color, label in series_list:
            canvas.create_line(legend_x + 8, ly, legend_x + 26, ly, fill=color, width=3)
            canvas.create_text(legend_x + 32, ly, text=label, anchor="w",
                               fill=PALETTE["ink"], font=FONTS["mono_sm"])
            ly += 20
        # X ticks + axis titles.
        for frac in (0.0, 0.5, 1.0):
            px = left + frac * (right - left)
            canvas.create_text(px, bottom + 12, text=f"{x0 + frac * (x1 - x0):.0f}",
                               anchor="center", fill=PALETTE["ink_muted"], font=FONTS["mono_sm"])
        canvas.create_text((left + right) / 2, height - 6, text="Simulation time (s)",
                           anchor="center", fill=PALETTE["ink_secondary"], font=FONTS["mono_sm"])
        if y_title:
            canvas.create_text(12, (top + bottom) / 2, text=y_title, anchor="center",
                               angle=90, fill=PALETTE["ink_secondary"], font=FONTS["mono_sm"])

    @staticmethod
    def _draw_series(canvas: tk.Canvas, points: list[tuple[float, float]], width: int, height: int, color: str, y_title: str = "") -> None:
        canvas.delete("all")
        if width < 260 or height < 80 or len(points) < 2:
            return
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        x0, x1 = min(xs), max(xs)
        y_max = max(ys) if max(ys) > 0 else 1.0
        left, right, top, bottom = 48, width - 14, 14, height - 42
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            gy = bottom - frac * (bottom - top)
            canvas.create_line(left, gy, right, gy, fill=PALETTE["border_subtle"])
            canvas.create_text(left - 6, gy, text=f"{y_max * frac:.0f}", anchor="e",
                               fill=PALETTE["ink_muted"], font=FONTS["mono_sm"])
        canvas.create_line(left, bottom, right, bottom, fill=PALETTE["border_strong"])
        canvas.create_line(left, top, left, bottom, fill=PALETTE["border_strong"])
        coords: list[float] = []
        for x, y in points:
            px = left + (x - x0) / (x1 - x0) * (right - left) if x1 > x0 else left
            py = bottom - (y / y_max) * (bottom - top)
            coords.extend([px, py])
        canvas.create_line(*coords, fill=color, width=2)
        for frac in (0.0, 0.5, 1.0):
            px = left + frac * (right - left)
            canvas.create_text(px, bottom + 12, text=f"{x0 + frac * (x1 - x0):.0f}",
                               anchor="center", fill=PALETTE["ink_muted"], font=FONTS["mono_sm"])
        canvas.create_text((left + right) / 2, height - 6, text="Simulation time (s)",
                           anchor="center", fill=PALETTE["ink_secondary"], font=FONTS["mono_sm"])
        if y_title:
            canvas.create_text(12, (top + bottom) / 2, text=y_title, anchor="center",
                               angle=90, fill=PALETTE["ink_secondary"], font=FONTS["mono_sm"])

    def _show_l5_artifact_charts(
        self, detail: tk.Frame, run_directory: str, *, include_passenger_series: bool = True,
        include_vehicles: bool = True, bg: str | None = None,
    ) -> bool:
        """Charts from persisted SUMO run artefacts (summary.xml / personinfo.xml)."""
        import xml.etree.ElementTree as ET

        shown_any = False
        run_dir = Path(run_directory)
        _personinfo = run_dir / "personinfo.xml"
        if include_passenger_series and _personinfo.is_file():
            try:
                from .run_results import passenger_series_from_personinfo

                _waiting, _onboard = passenger_series_from_personinfo(_personinfo)
                if len(_waiting) >= 2:
                    self._section_title(
                        detail,
                        "Passengers Waiting and On Board",
                        bg=bg,
                    ).pack(fill="x", pady=(18, 8))
                    chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=190)
                    chart.pack(fill="x", padx=0, pady=(0, 10))
                    _series_list = [
                        (_waiting, PALETTE["amber_text"], "Waiting"),
                        (_onboard, PALETTE["accent"], "Onboard"),
                    ]
                    chart.bind(
                        "<Configure>",
                        lambda e: self._draw_multi_series(
                            chart, _series_list, e.width, e.height, y_title="Passengers", line_width=3
                        ),
                    )
                    chart.update_idletasks()
                    self._draw_multi_series(
                        chart, _series_list, chart.winfo_width(), chart.winfo_height(), y_title="Passengers", line_width=3
                    )
                    shown_any = True
            except Exception:
                pass
        summary_path = run_dir / "summary.xml"
        if include_vehicles and summary_path.is_file():
            try:
                steps = []
                for step in ET.parse(summary_path).getroot().findall("step"):
                    loaded = float(step.attrib.get("loaded", 0) or 0)
                    arrived = float(step.attrib.get("arrived", 0) or 0)
                    steps.append((float(step.attrib.get("time", 0) or 0), loaded - arrived))
                if len(steps) > 600:
                    stride = (len(steps) + 599) // 600
                    steps = steps[::stride]
                if len(steps) >= 2:
                    self._section_title(detail, "Vehicles in Network Over Time", bg=bg).pack(fill="x", pady=(14, 6))
                    chart = tk.Canvas(detail, background=PALETTE["surface"], highlightthickness=0, height=170)
                    chart.pack(fill="x", pady=(0, 10))
                    chart.bind("<Configure>", lambda e: self._draw_series(chart, steps, e.width, e.height, PALETTE["blue"], y_title="Vehicles"))
                    chart.update_idletasks()
                    self._draw_series(chart, steps, chart.winfo_width(), chart.winfo_height(), PALETTE["blue"], y_title="Vehicles")
                    shown_any = True
            except Exception:
                pass
        # Journey-duration distribution is rendered in the passenger-service
        # section from view-model observations (no duplicate chart here).
        return shown_any

    @staticmethod
    def _draw_chart(canvas: tk.Canvas, bars: list[dict], width: int) -> None:
        canvas.delete("all")
        if width < 200 or not bars:
            return
        max_value = max((float(b["value"]) for b in bars), default=0.0)
        if max_value <= 0:
            return
        label_w = 250
        bar_max_w = max(60, width - label_w - 130)
        for i, bar in enumerate(bars):
            y = 10 + i * 30
            canvas.create_text(10, y + 8, text=bar["label"], anchor="w",
                               fill=PALETTE["ink_secondary"], font=FONTS["caption"])
            bw = int(bar_max_w * float(bar["value"]) / max_value)
            canvas.create_rectangle(label_w, y, label_w + bw, y + 16,
                                    fill=PALETTE["accent"], outline="", tags="bar")
            canvas.create_text(label_w + bw + 8, y + 8, text=bar["display"], anchor="w",
                               fill=PALETTE["ink"], font=FONTS["mono_sm"])

    def _export(self, record, view, *, kind: str) -> None:
        from tkinter import filedialog

        from .run_results import export_metrics_csv, export_record_json

        if kind == "json":
            target = filedialog.asksaveasfilename(
                defaultextension=".json", initialfile=f"run_{record.run_id[:8]}.json",
                filetypes=[("JSON", "*.json")],
            )
            if target:
                export_record_json(record, Path(target))
        else:
            target = filedialog.asksaveasfilename(
                defaultextension=".csv", initialfile=f"run_{record.run_id[:8]}_metrics.csv",
                filetypes=[("CSV", "*.csv")],
            )
            if target:
                export_metrics_csv(record, view, Path(target))

class ScenarioComparisonPage(WorkspacePage):
    """Read-only dark placeholder workspace (comparison not implemented in this phase)."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(
            parent,
            title="Scenario Comparison",
            subtitle="Side-by-side run comparison will be enabled after saved run records and provenance are connected.",
        )
        SectionHeader(
            self.body,
            "Comparison Workspace",
            meta="READ-ONLY PLACEHOLDER  ·  NO RUN STORE CONNECTED",
        ).pack(fill="x", pady=(0, 12))

        panel = SurfacePanel(self.body, bg=PALETTE["surface"], border_color=PALETTE["border"], padx=22, pady=18)
        panel.pack(fill="x", pady=(0, 14))
        inner = panel.inner

        selectors = tk.Frame(inner, background=PALETTE["surface"])
        selectors.pack(fill="x", pady=(0, 14))
        for col, (code, label) in enumerate((("A", "Baseline run"), ("B", "Candidate run"))):
            pane = tk.Frame(selectors, background=PALETTE["surface"])
            pane.grid(row=0, column=col, sticky="ew", padx=(0, 16 if col == 0 else 0))
            tk.Label(
                pane,
                text=f"SLOT {code}  ·  {label.upper()}",
                background=PALETTE["surface"],
                foreground=PALETTE["ink_muted"],
                font=FONTS["overline"],
            ).pack(anchor="w", pady=(0, 6))
            box = ttk.Combobox(pane, state="disabled", values=(), width=38)
            box.set("Saved run records not connected")
            box.pack(fill="x")
            selectors.columnconfigure(col, weight=1)

        Hairline(inner, color=PALETTE["border_subtle"]).pack(fill="x", pady=(0, 12))
        tk.Label(
            inner,
            text="No comparison results.",
            background=PALETTE["surface_recessed"],
            foreground=PALETTE["ink_muted"],
            font=FONTS["body"],
            padx=14,
            pady=12,
            anchor="w",
        ).pack(fill="x")

        NoticeStrip(
            self.body,
            "Fair comparison requires matching conditions and verified run provenance. Missing measures remain unavailable rather than coerced to zero.",
            tone="info",
            wraplength=920,
        ).pack(fill="x")


class ReportsExportPage(WorkspacePage):
    """Read-only dark placeholder workspace (reports/export not implemented in this phase)."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(
            parent,
            title="Reports & Export",
            subtitle="Planned report bundles for future phases. No report generation or export is active.",
        )
        SectionHeader(
            self.body,
            "Planned Report Formats",
            meta="READ-ONLY PLACEHOLDER  ·  EXPORT DISABLED",
        ).pack(fill="x", pady=(0, 12))

        panel = SurfacePanel(self.body, bg=PALETTE["surface"], border_color=PALETTE["border"])
        panel.pack(fill="x", pady=(0, 14))
        inner = panel.inner

        reports = (
            ("01", "Simulation Run Summary", "Run configuration, completion status, available metrics, and provenance."),
            ("02", "Performance Analytics Report", "Charts and operational measures from a selected compatible run."),
            ("03", "Scenario Comparison Report", "Documented baseline vs. candidate comparison with explicit limitations."),
        )
        for idx, (code, title, detail) in enumerate(reports):
            row = tk.Frame(inner, background=PALETTE["surface"], padx=20, pady=14)
            row.pack(fill="x")
            tk.Label(
                row,
                text=code,
                background=PALETTE["surface"],
                foreground=PALETTE["accent_text"],
                font=FONTS["mono_bold"],
                width=4,
                anchor="w",
            ).pack(side="left", anchor="n", pady=(2, 0))
            desc = tk.Frame(row, background=PALETTE["surface"])
            desc.pack(side="left", fill="x", expand=True)
            tk.Label(
                desc,
                text=title,
                background=PALETTE["surface"],
                foreground=PALETTE["ink"],
                font=FONTS["item_title"],
            ).pack(anchor="w")
            tk.Label(
                desc,
                text=detail,
                background=PALETTE["surface"],
                foreground=PALETTE["ink_muted"],
                font=FONTS["body"],
                wraplength=680,
                justify="left",
            ).pack(anchor="w", pady=(3, 0))
            ttk.Button(row, text="Export unavailable", state="disabled", style="Secondary.TButton").pack(
                side="right", anchor="center", padx=(14, 0)
            )
            if idx < len(reports) - 1:
                Hairline(inner, color=PALETTE["border_subtle"]).pack(fill="x")

        NoticeStrip(
            self.body,
            "Exports will be enabled only after real run persistence and output templates are connected.",
            tone="info",
            wraplength=920,
        ).pack(fill="x")
