"""Framework-independent virtual-clock / environment helpers for the 2D viewer.

Extracted verbatim from ``SmartDistrict2DViewerApp`` (clock) and
``SumoNetworkRenderer.set_virtual_time`` (palette bucket) so the Qt
viewer can reuse the exact same display math without importing Tkinter.
The Tk viewer/renderer delegate to these functions; behavior is
unchanged (compression 06:00-22:00 over the run, Day <17:00,
Sunset <19:30, then Night; 17 palette buckets 0..16).
"""

from __future__ import annotations

ENV_BUCKETS = 16
ENV_ICON_COLORS = {"\u2600": "#FFD54A", "\u25d0": "#FF9A45", "\u263e": "#DCE6F2"}


def _frac(sim_time_s: float, end_s: float) -> float:
    total = float(end_s) if float(end_s) > 0 else 1.0
    return min(1.0, max(0.0, float(sim_time_s) / total))


def virtual_clock_hours(sim_time_s: float, end_s: float) -> float:
    """Compressed virtual clock hour in [6, 22] for a simulation time."""
    return 6.0 + 16.0 * _frac(sim_time_s, end_s)


def virtual_clock_text(sim_time_s: float, end_s: float) -> str:
    """Map simulation seconds onto the virtual day 06:00-22:00 (display only)."""
    clock_s = 21600.0 + _frac(sim_time_s, end_s) * 57600.0
    hh24 = int(clock_s // 3600)
    mm = int((clock_s % 3600) // 60)
    suffix = "AM" if hh24 < 12 else "PM"
    hh12 = hh24 % 12 or 12
    return f"{hh12:02d}:{mm:02d} {suffix}"


def environment_state(sim_time_s: float, end_s: float) -> tuple[str, str, str]:
    """(icon glyph, word, icon colour) from the virtual clock fraction."""
    clock_h = virtual_clock_hours(sim_time_s, end_s)
    if clock_h < 17.0:
        return "\u2600", "Day", "#FFD54A"
    if clock_h < 19.5:
        return "\u25d0", "Sunset", "#FF9A45"
    return "\u263e", "Night", "#DCE6F2"


def environment_text(sim_time_s: float, end_s: float) -> str:
    glyph, word, _color = environment_state(sim_time_s, end_s)
    return f"{glyph} {word}"


def environment_bucket(sim_time_s: float, end_s: float, buckets: int = ENV_BUCKETS) -> int:
    """Day/sunset/night palette bucket 0..buckets (0 = historical day)."""
    clock_h = virtual_clock_hours(sim_time_s, end_s)
    if clock_h < 17.0:
        return 0
    if clock_h >= 19.5:
        return buckets
    return int(round((clock_h - 17.0) / 2.5 * buckets))
