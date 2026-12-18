"""Dark Graphite Engineering UI design system for UI B (Phase 2).

Refined dark desktop palette with controlled contrast, subtle depth, crisp 1px
borders, engineering teal (#39A99B), and transit amber (#E5A34B).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk


PALETTE: dict[str, str] = {
    # Core graphite surfaces (P2.6.1-Y mandatory palette; never pure black)
    "canvas": "#151A20",
    "rail": "#1C232B",
    "topbar": "#1D242C",
    "surface": "#202A34",
    "surface_elevated": "#26323D",
    "surface_recessed": "#1A2027",
    "surface_hover": "#28323D",
    "surface_selected": "#26323D",
    # Borders & hairlines
    "border": "#35414C",
    "border_subtle": "#2B3641",
    "border_strong": "#465666",
    # Typography
    "ink": "#F4F6F8",
    "ink_secondary": "#A4AFBA",
    "ink_muted": "#8B98A5",
    "ink_faint": "#66727E",
    # Engineering Teal accent (completed journeys / boardings / onboard)
    "accent": "#37B69D",
    "accent_hover": "#45C4AA",
    "accent_fg": "#10171D",
    "accent_soft": "#1D3334",
    "accent_border": "#2E5453",
    "accent_text": "#6ED0C3",
    # Transit Amber accent (waiting time / pending / signals)
    "amber": "#E5A94E",
    "amber_soft": "#342A1D",
    "amber_border": "#58452A",
    "amber_text": "#C89D54",
    # Journey-duration blue
    "blue": "#82ADE2",
    # Waiting = coral (distinct from live bus colours B1 amber / B2 cyan / B3 magenta)
    "wait": "#F97066",
    "wait_text": "#FDA29B",
    # Walking segment (light slate)
    "walk": "#94A3B8",
    # Neutral pills
    "neutral_bg": "#27313C",
    "neutral_border": "#394653",
    "neutral_fg": "#A5B1BD",
    # Status tones
    "ready_bg": "#1D3334",
    "ready_fg": "#6ED0C3",
    "pending_bg": "#342A1D",
    "pending_fg": "#C89D54",
    # Dark CAD static geometry preview palette (Levels 1-4)
    "map_ground": "#1B232B",
    "map_grid": "#242F3A",
    "map_road": "#4A5866",
    "map_road_edge": "#758696",
    "map_lane": "#D5DFE8",
    "map_median": "#8D9DAB",
    "map_stop": "#39A99B",
    "map_signal": "#E5A34B",
    "map_label_bg": "#171C22",
    "map_label_fg": "#C5D0DA",
}

MAP_ROUTE_COLORS: tuple[str, str, str] = ("#37B69D", "#82ADE2", "#E5A94E")

FONTS: dict[str, tuple] = {
    "brand": ("Segoe UI", 12, "bold"),
    "brand_sub": ("Consolas", 8),
    "page_title": ("Segoe UI", 15, "bold"),
    "page_subtitle": ("Segoe UI", 9),
    "section_title": ("Segoe UI", 11, "bold"),
    "heading": ("Segoe UI", 14, "bold"),
    "item_title": ("Segoe UI", 10, "bold"),
    "body": ("Segoe UI", 9),
    "body_bold": ("Segoe UI", 9, "bold"),
    "caption": ("Segoe UI", 8),
    "overline": ("Consolas", 8, "bold"),
    "nav": ("Segoe UI", 9),
    "nav_active": ("Segoe UI", 9, "bold"),
    "button": ("Segoe UI", 9, "bold"),
    "mono_xs": ("Consolas", 7),
    "mono_sm": ("Consolas", 8),
    "mono_md": ("Consolas", 9),
    "mono_bold": ("Consolas", 9, "bold"),
    "kpi": ("Consolas", 18, "bold"),
}

SPACE: dict[str, int] = {
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
    "xxl": 32,
}


def apply_theme(root: tk.Misc) -> ttk.Style:
    """Configure ttk styles for the Dark Graphite Engineering theme."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    p = PALETTE
    f = FONTS

    # Frames
    style.configure("App.TFrame", background=p["canvas"])
    style.configure("Workspace.TFrame", background=p["canvas"])
    style.configure("Surface.TFrame", background=p["surface"])
    style.configure("Elevated.TFrame", background=p["surface_elevated"])
    style.configure("Rail.TFrame", background=p["rail"])
    style.configure("Topbar.TFrame", background=p["topbar"])

    # Brand & rail labels
    style.configure("Brand.TLabel", background=p["rail"], foreground=p["ink"], font=f["brand"])
    style.configure("BrandSub.TLabel", background=p["rail"], foreground=p["ink_muted"], font=f["brand_sub"])
    style.configure("RailHeading.TLabel", background=p["rail"], foreground=p["ink_muted"], font=f["overline"])
    style.configure("RailMeta.TLabel", background=p["rail"], foreground=p["ink_secondary"], font=f["caption"])
    style.configure("RailMono.TLabel", background=p["rail"], foreground=p["accent_text"], font=f["mono_sm"])
    style.configure("RailMonoAmber.TLabel", background=p["rail"], foreground=p["amber_text"], font=f["mono_sm"])
    style.configure("RailMonoMuted.TLabel", background=p["rail"], foreground=p["ink_muted"], font=f["mono_sm"])

    # Compact rail navigation buttons
    style.configure(
        "Nav.TButton",
        background=p["rail"],
        foreground=p["ink_secondary"],
        anchor="w",
        padding=(12, 8),
        font=f["nav"],
        borderwidth=0,
        relief="flat",
    )
    style.map(
        "Nav.TButton",
        background=[
            ("selected", p["surface_elevated"]),
            ("active", p["surface_hover"]),
        ],
        foreground=[
            ("selected", p["ink"]),
            ("active", p["ink"]),
        ],
    )

    # Topbar & page typography
    style.configure("TopCrumb.TLabel", background=p["topbar"], foreground=p["ink_muted"], font=f["overline"])
    style.configure("PageTitle.TLabel", background=p["topbar"], foreground=p["ink"], font=f["page_title"])
    style.configure("PageSubtitle.TLabel", background=p["topbar"], foreground=p["ink_secondary"], font=f["page_subtitle"])
    style.configure("SectionTitle.TLabel", background=p["canvas"], foreground=p["ink"], font=f["section_title"])
    style.configure("SectionMeta.TLabel", background=p["canvas"], foreground=p["ink_muted"], font=f["mono_sm"])
    style.configure("Body.TLabel", background=p["surface"], foreground=p["ink_secondary"], font=f["body"])
    style.configure("Muted.TLabel", background=p["surface"], foreground=p["ink_muted"], font=f["caption"])

    # Primary & Secondary buttons
    style.configure(
        "Primary.TButton",
        background=p["accent"],
        foreground=p["accent_fg"],
        font=f["button"],
        padding=(16, 8),
        borderwidth=0,
        relief="flat",
    )
    style.map(
        "Primary.TButton",
        background=[("active", p["accent_hover"]), ("disabled", p["neutral_bg"])],
        foreground=[("active", p["accent_fg"]), ("disabled", p["ink_muted"])],
    )

    style.configure(
        "Secondary.TButton",
        background=p["surface_elevated"],
        foreground=p["ink"],
        font=f["button"],
        padding=(14, 8),
        borderwidth=1,
        relief="flat",
        bordercolor=p["border"],
    )
    style.map(
        "Secondary.TButton",
        background=[("active", "#34414F"), ("disabled", p["surface_recessed"])],
        foreground=[("active", p["ink"]), ("disabled", p["ink_muted"])],
    )

    style.configure(
        "Ghost.TButton",
        background=p["canvas"],
        foreground=p["ink_secondary"],
        font=f["button"],
        padding=(10, 6),
        borderwidth=0,
        relief="flat",
    )
    style.map("Ghost.TButton", background=[("active", p["surface_hover"])], foreground=[("active", p["ink"])])

    # Comboboxes & scrollbars
    style.configure(
        "TCombobox",
        padding=6,
        fieldbackground=p["surface_recessed"],
        background=p["surface_elevated"],
        foreground=p["ink_secondary"],
        bordercolor=p["border"],
        arrowcolor=p["ink_muted"],
    )
    style.map(
        "TCombobox",
        fieldbackground=[("disabled", p["surface_recessed"]), ("readonly", p["surface_recessed"])],
        foreground=[("disabled", p["ink_muted"]), ("readonly", p["ink"])],
    )
    style.configure(
        "Vertical.TScrollbar",
        background=p["surface_elevated"],
        troughcolor=p["canvas"],
        borderwidth=0,
        arrowcolor=p["ink_muted"],
        arrowsize=11,
    )
    style.map("Vertical.TScrollbar", background=[("active", p["border_strong"])])
    return style


class Hairline(tk.Frame):
    """Subtle 1px structural separator."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        orient: str = "horizontal",
        color: str | None = None,
    ) -> None:
        bg = color or PALETTE["border"]
        if orient == "vertical":
            super().__init__(parent, width=1, background=bg, highlightthickness=0, bd=0)
        else:
            super().__init__(parent, height=1, background=bg, highlightthickness=0, bd=0)


class SurfacePanel(tk.Frame):
    """Graphite engineering surface with a crisp 1px border."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        bg: str | None = None,
        border_color: str | None = None,
        padx: int = 0,
        pady: int = 0,
    ) -> None:
        surface_bg = bg or PALETTE["surface"]
        super().__init__(
            parent,
            background=surface_bg,
            highlightthickness=1,
            highlightbackground=border_color or PALETTE["border"],
            highlightcolor=border_color or PALETTE["border"],
            bd=0,
        )
        self.inner = tk.Frame(self, background=surface_bg, padx=padx, pady=pady, bd=0, highlightthickness=0)
        self.inner.pack(fill="both", expand=True)


class StatusPill(tk.Label):
    """Restrained monospace status pill with subtle border."""

    def __init__(self, parent: tk.Misc, text: str, *, tone: str = "neutral") -> None:
        bg, fg, border = self._tone_colors(tone)
        super().__init__(
            parent,
            text=text,
            background=bg,
            foreground=fg,
            font=FONTS["mono_sm"],
            padx=8,
            pady=3,
            bd=0,
            highlightthickness=1,
            highlightbackground=border,
        )

    @staticmethod
    def _tone_colors(tone: str) -> tuple[str, str, str]:
        tones = {
            "ready": (PALETTE["ready_bg"], PALETTE["ready_fg"], PALETTE["accent_border"]),
            "pending": (PALETTE["pending_bg"], PALETTE["pending_fg"], PALETTE["amber_border"]),
            "neutral": (PALETTE["neutral_bg"], PALETTE["neutral_fg"], PALETTE["neutral_border"]),
        }
        return tones.get(tone, tones["neutral"])

    def set_tone(self, text: str, tone: str) -> None:
        bg, fg, border = self._tone_colors(tone)
        self.configure(text=text, background=bg, foreground=fg, highlightbackground=border)


class SectionHeader(tk.Frame):
    """Minimal typographic header with optional right-aligned monospace caption."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        *,
        meta: str | None = None,
        bg: str | None = None,
    ) -> None:
        surface = bg or PALETTE["canvas"]
        super().__init__(parent, background=surface, bd=0, highlightthickness=0)
        tk.Label(
            self,
            text=title,
            background=surface,
            foreground=PALETTE["ink"],
            font=FONTS["section_title"],
        ).pack(side="left", anchor="w")
        if meta:
            tk.Label(
                self,
                text=meta,
                background=surface,
                foreground=PALETTE["ink_muted"],
                font=FONTS["mono_sm"],
            ).pack(side="right", anchor="e")


class SpecStrip(tk.Frame):
    """Horizontal engineering specification strip divided by vertical hairlines."""

    def __init__(self, parent: tk.Misc, items: tuple[tuple[str, str, bool], ...]) -> None:
        bg = PALETTE["surface_recessed"]
        super().__init__(
            parent,
            background=bg,
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
            bd=0,
        )
        for idx, (label, value, is_mono) in enumerate(items):
            if idx > 0:
                Hairline(self, orient="vertical", color=PALETTE["border_subtle"]).pack(side="left", fill="y", pady=8)
            cell = tk.Frame(self, background=bg, padx=14, pady=10)
            cell.pack(side="left", fill="both", expand=True)
            tk.Label(
                cell,
                text=label.upper(),
                background=bg,
                foreground=PALETTE["ink_muted"],
                font=FONTS["mono_xs"],
                anchor="w",
            ).pack(anchor="w")
            tk.Label(
                cell,
                text=value,
                background=bg,
                foreground=PALETTE["ink"],
                font=FONTS["mono_sm"] if is_mono else FONTS["body_bold"],
                anchor="w",
                justify="left",
            ).pack(anchor="w", pady=(3, 0))


class KeyValueRow(tk.Frame):
    """Structured specification row with subtle bottom hairline."""

    def __init__(
        self,
        parent: tk.Misc,
        label: str,
        value: str,
        *,
        mono_value: bool = False,
        label_width: int = 20,
        wraplength: int = 560,
        show_divider: bool = True,
    ) -> None:
        bg = PALETTE["surface"]
        super().__init__(parent, background=bg, bd=0, highlightthickness=0)
        content = tk.Frame(self, background=bg, pady=6)
        content.pack(fill="x")
        tk.Label(
            content,
            text=label,
            background=bg,
            foreground=PALETTE["ink_muted"],
            font=FONTS["caption"],
            width=label_width,
            anchor="w",
        ).pack(side="left", anchor="nw")
        tk.Label(
            content,
            text=value,
            background=bg,
            foreground=PALETTE["ink"] if mono_value else PALETTE["ink_secondary"],
            font=FONTS["mono_sm"] if mono_value else FONTS["body"],
            wraplength=wraplength,
            justify="left",
            anchor="w",
        ).pack(side="left", fill="x", expand=True)
        if show_divider:
            Hairline(self, color=PALETTE["border_subtle"]).pack(fill="x")


class NoticeStrip(tk.Frame):
    """Quiet architectural notice bar with a 2px left accent bar."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        *,
        tone: str = "info",
        wraplength: int = 920,
    ) -> None:
        bar_color = PALETTE["accent"] if tone == "info" else PALETTE["amber"]
        bg = PALETTE["surface_recessed"]
        super().__init__(
            parent,
            background=bg,
            highlightthickness=1,
            highlightbackground=PALETTE["border_subtle"],
            bd=0,
        )
        tk.Frame(self, width=2, background=bar_color, bd=0, highlightthickness=0).pack(side="left", fill="y")
        tk.Label(
            self,
            text=text,
            background=bg,
            foreground=PALETTE["ink_muted"],
            font=FONTS["caption"],
            wraplength=wraplength,
            justify="left",
            anchor="w",
            padx=12,
            pady=7,
        ).pack(side="left", fill="x", expand=True)


__all__ = [
    "FONTS",
    "Hairline",
    "KeyValueRow",
    "MAP_ROUTE_COLORS",
    "NoticeStrip",
    "PALETTE",
    "SPACE",
    "SectionHeader",
    "SpecStrip",
    "StatusPill",
    "SurfacePanel",
    "apply_theme",
]
