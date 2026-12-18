"""Single-root Tkinter application shell — Phase 1 Refinement (Dark Graphite)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .design_system import FONTS, Hairline, PALETTE, StatusPill, apply_theme
from .level5_adapter import wait_for_pending_shutdowns
from .pages import (
    AnalyticsDashboardPage,
    HomePage,
    ReportsExportPage,
    ScenarioComparisonPage,
    SimulationCenterPage,
)
from .registry import LEVELS
from .transit_network_page import TransitNetworkPage


NAV_ITEMS = (
    ("home", "Home", "⌂", "Choose a simulation level"),
    ("simulation", "Simulation Center", "◈", "Levels 1–5"),
    ("transit", "Transit Network", "◎", "Bus network explorer"),
    ("analytics", "Run Results", "▤", "Historical results"),
    ("comparison", "Scenario Comparison", "⇄", "Compare saved runs"),
    ("reports", "Reports & Export", "⎙", "Reports and files"),
)

PRIMARY_NAV_IDS = ("home", "simulation")
SECONDARY_NAV_IDS = ("transit", "analytics", "comparison", "reports")

RAIL_EXPANDED_WIDTH = 184
RAIL_COMPACT_WIDTH = 52


class _Tooltip:
    """Lightweight Dark Graphite hover tooltip for compact rail icons."""

    def __init__(self, widget: tk.Misc, text_fn) -> None:
        self.widget = widget
        self.text_fn = text_fn
        self._win: tk.Toplevel | None = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress-1>", self._hide, add="+")

    def _show(self, _event: tk.Event | None = None) -> None:
        text = self.text_fn()
        if not text or self._win is not None:
            return
        try:
            x = self.widget.winfo_rootx() + self.widget.winfo_width() + 6
            y = self.widget.winfo_rooty() + 4
        except tk.TclError:
            return
        win = tk.Toplevel(self.widget)
        win.wm_overrideredirect(True)
        win.wm_geometry(f"+{x}+{y}")
        tk.Label(
            win,
            text=text,
            background=PALETTE["surface_elevated"],
            foreground=PALETTE["ink"],
            font=FONTS["caption"],
            padx=8,
            pady=4,
            highlightthickness=1,
            highlightbackground=PALETTE["border_strong"],
        ).pack()
        self._win = win

    def _hide(self, _event: tk.Event | None = None) -> None:
        if self._win is not None:
            try:
                self._win.destroy()
            except tk.TclError:
                pass
            self._win = None


class SmartDistrictPlatform:
    """Owns one Tk root, one navigation state, and one mainloop."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Smart District Mobility Lab")
        screen_w = max(800, int(self.root.winfo_screenwidth()))
        screen_h = max(600, int(self.root.winfo_screenheight()))
        width = min(1440, screen_w - 40)
        height = min(900, screen_h - 105)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(min(1040, width), min(640, height))
        self.root.configure(bg=PALETTE["canvas"])
        self.current_page_id = "home"
        self._closed = False
        self.sidebar_compact = False
        self.topbar_visible = True
        self._nav_indicators: dict[str, tk.Frame] = {}
        self._nav_meta: dict[str, tuple[str, str]] = {}
        self._configure_styles()
        self._build_shell()
        self._build_pages()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.navigate("home")

    def _configure_styles(self) -> None:
        apply_theme(self.root)
        ttk.Style(self.root).configure(
            "CompactNav.TButton",
            background=PALETTE["rail"],
            foreground=PALETTE["ink_secondary"],
            anchor="center",
            padding=(0, 8),
            font=("Segoe UI", 11),
            borderwidth=0,
            relief="flat",
        )
        ttk.Style(self.root).map(
            "CompactNav.TButton",
            background=[("selected", PALETTE["surface_elevated"]), ("active", PALETTE["surface_hover"])],
            foreground=[("selected", PALETTE["ink"]), ("active", PALETTE["ink"])],
        )

    def _build_shell(self) -> None:
        self.outer = ttk.Frame(self.root, style="App.TFrame")
        self.outer.pack(fill="both", expand=True)

        # Collapsible Dark Graphite Left Navigation Rail (184px expanded / 52px compact)
        self.sidebar = tk.Frame(
            self.outer,
            background=PALETTE["rail"],
            width=RAIL_EXPANDED_WIDTH,
            bd=0,
            highlightthickness=0,
        )
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        Hairline(self.outer, orient="vertical", color=PALETTE["border"]).pack(side="left", fill="y")

        self.rail_body = tk.Frame(self.sidebar, background=PALETTE["rail"], padx=10, pady=14)
        self.rail_body.pack(fill="both", expand=True)

        # Brand + collapse toggle row
        brand_row = tk.Frame(self.rail_body, background=PALETTE["rail"])
        brand_row.pack(fill="x", pady=(0, 12))

        self._brand_mark = tk.Canvas(
            brand_row,
            width=24,
            height=24,
            background=PALETTE["rail"],
            highlightthickness=0,
            bd=0,
        )
        self._brand_mark.pack(side="left", padx=(2, 8))
        self._brand_mark.create_rectangle(2, 2, 22, 22, fill=PALETTE["surface"], outline=PALETTE["border_strong"], width=1.2)
        self._brand_mark.create_line(6, 12, 18, 12, fill=PALETTE["accent"], width=2)
        self._brand_mark.create_line(12, 6, 12, 18, fill=PALETTE["ink_secondary"], width=1.4)
        self._brand_mark.create_oval(9.5, 9.5, 14.5, 14.5, fill=PALETTE["amber"], outline=PALETTE["surface"], width=1)

        self._brand_text = tk.Frame(brand_row, background=PALETTE["rail"])
        self._brand_text.pack(side="left", fill="x", expand=True)
        ttk.Label(self._brand_text, text="Smart District", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(self._brand_text, text="MOBILITY LAB", style="BrandSub.TLabel").pack(anchor="w")

        self.rail_toggle_btn = tk.Button(
            brand_row,
            text="«",
            command=self.toggle_sidebar,
            background=PALETTE["surface"],
            foreground=PALETTE["ink_secondary"],
            activebackground=PALETTE["surface_elevated"],
            activeforeground=PALETTE["ink"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=PALETTE["border"],
            font=FONTS["mono_bold"],
            width=2,
            pady=1,
            cursor="hand2",
        )
        self.rail_toggle_btn.pack(side="right")
        _Tooltip(
            self.rail_toggle_btn,
            lambda: "Expand navigation" if self.sidebar_compact else "Collapse navigation",
        )

        Hairline(self.rail_body, color=PALETTE["border_subtle"]).pack(fill="x", pady=(0, 10))

        nav_by_id = {page_id: (label, icon) for page_id, label, icon, _hint in NAV_ITEMS}
        self.nav_buttons: dict[str, ttk.Button] = {}
        self._rail_headings: list[tk.Widget] = []

        h1 = ttk.Label(self.rail_body, text="SIMULATION", style="RailHeading.TLabel")
        h1.pack(anchor="w", padx=(6, 0), pady=(0, 4))
        self._rail_headings.append(h1)
        for page_id in PRIMARY_NAV_IDS:
            label, icon = nav_by_id[page_id]
            self._add_nav_row(self.rail_body, page_id, label, icon)

        Hairline(self.rail_body, color=PALETTE["border_subtle"]).pack(fill="x", pady=(10, 10))
        h2 = ttk.Label(self.rail_body, text="FUTURE PHASES", style="RailHeading.TLabel")
        h2.pack(anchor="w", padx=(6, 0), pady=(0, 4))
        self._rail_headings.append(h2)
        for page_id in SECONDARY_NAV_IDS:
            label, icon = nav_by_id[page_id]
            self._add_nav_row(self.rail_body, page_id, label, icon)

        tk.Frame(self.rail_body, background=PALETTE["rail"]).pack(fill="both", expand=True)

        # Quiet honest system status footer (hidden in 52px compact mode)
        self._status_footer = tk.Frame(self.rail_body, background=PALETTE["rail"])
        self._status_footer.pack(fill="x")
        Hairline(self._status_footer, color=PALETTE["border_subtle"]).pack(fill="x", pady=(10, 8))
        ttk.Label(self._status_footer, text="SYSTEM STATUS", style="RailHeading.TLabel").pack(anchor="w", pady=(0, 5))
        status_rows = (
            ("Levels 1–4", "Runnable", "RailMono.TLabel"),
            ("Level 5 SUMO", "Integrated", "RailMono.TLabel"),
        )
        for key, val, val_style in status_rows:
            row = tk.Frame(self._status_footer, background=PALETTE["rail"])
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=key, style="RailMeta.TLabel").pack(side="left")
            ttk.Label(row, text=val, style=val_style).pack(side="right")

        # Main workspace column
        self.main = ttk.Frame(self.outer, style="Workspace.TFrame")
        self.main.pack(side="left", fill="both", expand=True)

        # Compact Dark Graphite Top Header Bar (hidden while simulation is active)
        self.topbar = tk.Frame(self.main, background=PALETTE["topbar"], padx=22, pady=10)
        self.topbar.pack(fill="x")

        heading = tk.Frame(self.topbar, background=PALETTE["topbar"])
        heading.pack(side="left", fill="x", expand=True)
        self.breadcrumb = ttk.Label(heading, text="Home", style="PageTitle.TLabel")
        self.breadcrumb.pack(anchor="w")
        self.page_description = ttk.Label(
            heading,
            text="Select a simulation environment to inspect geometry and launch.",
            style="PageSubtitle.TLabel",
        )
        self.page_description.pack(anchor="w", pady=(2, 0))

        # Hardcoded readiness/integration pills removed (P2.5.25, D3):
        # status claims must be earned at runtime, not asserted statically.

        self._topbar_divider = Hairline(self.main, color=PALETTE["border"])
        self._topbar_divider.pack(fill="x")

        self.page_host = ttk.Frame(self.main, style="Workspace.TFrame")
        self.page_host.pack(fill="both", expand=True)

    def _add_nav_row(self, parent: tk.Misc, page_id: str, label: str, icon: str) -> None:
        row = tk.Frame(parent, background=PALETTE["rail"])
        row.pack(fill="x", pady=2)
        indicator = tk.Frame(row, width=2, background=PALETTE["rail"], bd=0, highlightthickness=0)
        indicator.pack(side="left", fill="y", pady=4)
        button = ttk.Button(
            row,
            text=label,
            style="Nav.TButton",
            command=lambda p=page_id: self.navigate(p),
            cursor="hand2",
        )
        button.pack(side="left", fill="x", expand=True)
        self._nav_indicators[page_id] = indicator
        self.nav_buttons[page_id] = button
        self._nav_meta[page_id] = (label, icon)
        _Tooltip(button, lambda lbl=label: lbl if self.sidebar_compact else "")

    def set_sidebar_compact(self, compact: bool) -> None:
        """Switch left navigation rail between 184px expanded and 52px compact."""
        compact = bool(compact)
        if compact == self.sidebar_compact:
            return
        self.sidebar_compact = compact
        if compact:
            self.sidebar.configure(width=RAIL_COMPACT_WIDTH)
            self.rail_body.configure(padx=6, pady=12)
            self._brand_mark.pack_forget()
            self._brand_text.pack_forget()
            self.rail_toggle_btn.pack_forget()
            self.rail_toggle_btn.configure(text="»")
            self.rail_toggle_btn.pack(expand=True)
            for h in self._rail_headings:
                h.pack_forget()
            self._status_footer.pack_forget()
            for pid, btn in self.nav_buttons.items():
                _label, icon = self._nav_meta[pid]
                btn.configure(text=icon, style="CompactNav.TButton")
        else:
            self.sidebar.configure(width=RAIL_EXPANDED_WIDTH)
            self.rail_body.configure(padx=10, pady=14)
            self.rail_toggle_btn.pack_forget()
            self._brand_mark.pack(side="left", padx=(2, 8))
            self._brand_text.pack(side="left", fill="x", expand=True)
            self.rail_toggle_btn.configure(text="«")
            self.rail_toggle_btn.pack(side="right")
            # Re-pack headings & status footer in original order
            for h in self._rail_headings:
                h.pack_forget()
            # Pack headings right before the first item of each group
            first_primary = self.nav_buttons[PRIMARY_NAV_IDS[0]].master
            first_secondary = self.nav_buttons[SECONDARY_NAV_IDS[0]].master
            self._rail_headings[0].pack(anchor="w", padx=(6, 0), pady=(0, 4), before=first_primary)
            self._rail_headings[1].pack(anchor="w", padx=(6, 0), pady=(0, 4), before=first_secondary)
            self._status_footer.pack(fill="x")
            for pid, btn in self.nav_buttons.items():
                label, _icon = self._nav_meta[pid]
                btn.configure(text=label, style="Nav.TButton")

    def toggle_sidebar(self) -> None:
        self.set_sidebar_compact(not self.sidebar_compact)

    def set_topbar_visible(self, visible: bool) -> None:
        """Hide or restore the platform topbar when entering/leaving simulations."""
        visible = bool(visible)
        if visible == self.topbar_visible:
            return
        self.topbar_visible = visible
        if visible:
            self.topbar.pack(fill="x", before=self.page_host)
            self._topbar_divider.pack(fill="x", before=self.page_host)
        else:
            self.topbar.pack_forget()
            self._topbar_divider.pack_forget()

    def _build_pages(self) -> None:
        simulation_page = SimulationCenterPage(
            self.page_host,
            on_simulation_mounted=self._on_simulation_mounted,
            on_simulation_unmounted=self._on_simulation_unmounted,
            on_run_finished_to_results=self._open_results_for_run,
            on_open_results=lambda: self.navigate("analytics"),
            on_open_comparison=lambda: self.navigate("comparison"),
        )
        self.pages = {
            "home": HomePage(
                self.page_host,
                open_level=self._open_level,
                open_simulation_center=lambda: self.navigate("simulation"),
            ),
            "simulation": simulation_page,
            "transit": TransitNetworkPage(
                self.page_host,
                open_live_view=self._open_transit_in_live,
            ),
            "analytics": AnalyticsDashboardPage(
                self.page_host,
                open_simulation=lambda: self.navigate("simulation"),
            ),
            "comparison": ScenarioComparisonPage(self.page_host),
            "reports": ReportsExportPage(self.page_host),
        }
        for page in self.pages.values():
            page.place(relx=0, rely=0, relwidth=1, relheight=1)

    def _on_simulation_mounted(self) -> None:
        self.set_topbar_visible(False)
        self.set_sidebar_compact(True)

    def _on_simulation_unmounted(self) -> None:
        self.set_topbar_visible(True)
        self.set_sidebar_compact(False)

    def _open_results_for_run(self, run_id: str, extras: dict) -> None:
        """Post-stop transition (P2.6.1-R): open Results for the exact run."""
        self.navigate("analytics")
        page = self.pages["analytics"]
        show_run = getattr(page, "show_run", None)
        if callable(show_run):
            show_run(run_id, extras)

    def _open_transit_in_live(self, wx: float, wy: float, zoom: float) -> None:
        """Focus the mounted (or newly mounted) Level 5 live view on a point."""
        self.navigate("simulation")
        sim_page = self.pages["simulation"]
        if getattr(sim_page, "active_level5_adapter", None) is None:
            # Direct bypass: transit focus mounts the viewer immediately,
            # without showing the Scenario Center.
            sim_page.launch_level(LEVELS[4], direct=True)
        app = getattr(sim_page, "active_app", None)
        focus = getattr(app, "focus_world_point", None)
        if callable(focus):
            focus(wx, wy, zoom=zoom)

    def _open_level(self, level) -> None:
        """Navigate through the Simulation Center mount seam."""
        self.navigate("simulation")
        self.pages["simulation"].launch_level(level)

    def navigate(self, page_id: str) -> None:
        if page_id not in self.pages:
            raise KeyError(f"Unknown workspace {page_id!r}")
        previous = self.pages.get(self.current_page_id)
        if previous is not None:
            previous.on_hide()
        self.current_page_id = page_id
        self.pages[page_id].tkraise()
        self.pages[page_id].on_show()
        page = self.pages[page_id]
        self.breadcrumb.configure(text=page.title)
        self.page_description.configure(text=page.subtitle)
        for key, button in self.nav_buttons.items():
            is_active = key == page_id
            button.state(["selected"] if is_active else ["!selected"])
            self._nav_indicators[key].configure(
                background=PALETTE["accent"] if is_active else PALETTE["rail"]
            )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for page in self.pages.values():
            page.on_hide()
        wait_for_pending_shutdowns(timeout_s=15.0)
        self.root.destroy()


def launch_platform() -> None:
    """Create the sole root and main loop for the unified desktop shell."""
    root = tk.Tk()
    SmartDistrictPlatform(root)
    root.mainloop()
