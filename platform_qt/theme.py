"""Dark Graphite design tokens for the PySide6 shell.

Values mirror the approved Tkinter design system
(``platform_shell/design_system.py`` PALETTE/FONTS/SPACE) so both shells
share one visual language during the migration.
"""

from __future__ import annotations

# Palette (mirrors design_system.PALETTE)
CANVAS = "#151A20"
RAIL = "#1C232B"
TOPBAR = "#1D242C"
SURFACE = "#202A34"
SURFACE_ELEVATED = "#26323D"
SURFACE_RECESSED = "#1A2027"
SURFACE_HOVER = "#28323D"
BORDER = "#35414C"
BORDER_SUBTLE = "#2B3641"
BORDER_STRONG = "#465666"
INK = "#F4F6F8"
INK_SECONDARY = "#A4AFBA"
INK_MUTED = "#8B98A5"
INK_FAINT = "#66727E"
ACCENT = "#37B69D"
ACCENT_HOVER = "#45C4AA"
ACCENT_FG = "#10171D"
ACCENT_TEXT = "#6ED0C3"
AMBER = "#E5A94E"
AMBER_TEXT = "#C89D54"
WALK = "#94A3B8"

FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Consolas"


def build_stylesheet() -> str:
    """Application-wide Qt stylesheet for the Dark Graphite theme."""
    return f"""
* {{
    font-family: "{FONT_FAMILY}";
    font-size: 13px;
    color: {INK};
}}
QMainWindow, QWidget#CentralHost {{
    background: {CANVAS};
}}
QWidget#NavRail {{
    background: {RAIL};
    border-right: 1px solid {BORDER_SUBTLE};
}}
QLabel#Brand {{
    font-size: 16px; font-weight: 700; color: {INK};
}}
QLabel#BrandSub {{
    font-family: "{MONO_FAMILY}"; font-size: 10px; color: {INK_MUTED};
}}
QLabel#NavSection {{
    font-family: "{MONO_FAMILY}"; font-size: 10px; font-weight: 700;
    color: {INK_MUTED};
}}
QPushButton#NavButton {{
    background: transparent; color: {INK_SECONDARY};
    border: none; border-radius: 6px;
    padding: 9px 12px; text-align: left; font-size: 13px;
}}
QPushButton#NavButton:hover {{
    background: {SURFACE_HOVER}; color: {INK};
}}
QPushButton#NavButton[active="true"] {{
    background: {SURFACE_ELEVATED}; color: {INK}; font-weight: 700;
    border-left: 3px solid {ACCENT};
}}
QLabel#PageTitle {{
    font-size: 20px; font-weight: 700; color: {INK};
}}
QLabel#PageSubtitle {{
    font-size: 13px; color: {INK_SECONDARY};
}}
QLabel#SectionTitle {{
    font-size: 15px; font-weight: 700; color: {INK};
}}
QLabel#ItemTitle {{
    font-size: 14px; font-weight: 700; color: {INK};
}}
QLabel#ItemTitleDisabled {{
    font-size: 14px; font-weight: 700; color: {INK_MUTED};
}}
QLabel#BodyText {{
    font-size: 13px; color: {INK_SECONDARY};
}}
QLabel#CaptionText {{
    font-size: 11px; color: {INK_MUTED};
}}
QFrame#Card {{
    background: {SURFACE}; border: 1px solid {BORDER};
    border-radius: 8px;
}}
QFrame#CardDisabled {{
    background: {SURFACE_RECESSED}; border: 1px solid {BORDER_SUBTLE};
    border-radius: 8px;
}}
QPushButton#PrimaryButton {{
    background: {ACCENT}; color: {ACCENT_FG};
    border: none; border-radius: 6px;
    padding: 8px 18px; font-size: 13px; font-weight: 700;
}}
QPushButton#PrimaryButton:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#PrimaryButton:pressed {{ background: {ACCENT_TEXT}; color: {ACCENT_FG}; }}
QPushButton#PrimaryButton:focus {{
    border: 2px solid {ACCENT_TEXT}; outline: none;
}}
QPushButton#PrimaryButton:disabled {{
    background: {SURFACE_ELEVATED}; color: {INK_FAINT};
}}
QPushButton#SecondaryButton {{
    background: {SURFACE_ELEVATED}; color: {INK};
    border: 1px solid {BORDER}; border-radius: 6px;
    padding: 8px 16px; font-size: 13px; font-weight: 700;
}}
QPushButton#SecondaryButton:hover {{
    background: {SURFACE_HOVER}; border: 1px solid {BORDER_STRONG};
}}
QPushButton#SecondaryButton:pressed {{
    background: {ACCENT}; color: {ACCENT_FG}; border: 1px solid {ACCENT};
}}
QPushButton#SecondaryButton:focus {{
    border: 2px solid {ACCENT_TEXT}; outline: none;
}}
QPushButton#SecondaryButton[active="true"] {{
    background: {ACCENT}; color: {ACCENT_FG}; border: 1px solid {ACCENT};
}}
QPushButton#SecondaryButton[active="true"]:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#SecondaryButton:disabled {{
    background: transparent; color: {INK_FAINT};
    border: 1px solid {BORDER_SUBTLE};
}}
QComboBox {{
    background: {SURFACE_ELEVATED}; color: {INK};
    border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 10px;
}}
QComboBox:hover {{ background: {SURFACE_HOVER}; }}
QComboBox:focus {{ border: 2px solid {ACCENT_TEXT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {SURFACE_ELEVATED}; color: {INK};
    selection-background-color: {ACCENT}; selection-color: {ACCENT_FG};
    border: 1px solid {BORDER};
}}
QListWidget#RunList {{
    background: {SURFACE_RECESSED}; border: 1px solid {BORDER_SUBTLE};
    border-radius: 8px; outline: none;
}}
QListWidget#RunList::item {{ padding: 7px 10px; border-radius: 6px; }}
QListWidget#RunList::item:hover {{ background: {SURFACE_HOVER}; }}
QListWidget#RunList::item:selected {{
    background: {ACCENT}; color: {ACCENT_FG}; font-weight: 700;
}}
QListWidget#RunList::item:selected:hover {{ background: {ACCENT_HOVER}; }}
QLabel#Pill {{
    background: {SURFACE_RECESSED}; color: {INK_SECONDARY};
    border: 1px solid {BORDER_SUBTLE}; border-radius: 8px;
    padding: 2px 10px; font-size: 11px; font-weight: 700;
}}
QLabel#Notice {{
    background: {SURFACE_RECESSED}; color: {AMBER_TEXT};
    border: 1px solid {BORDER}; border-radius: 6px;
    padding: 10px 14px; font-size: 13px;
}}
QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER_STRONG}; border-radius: 4px; min-height: 32px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""
