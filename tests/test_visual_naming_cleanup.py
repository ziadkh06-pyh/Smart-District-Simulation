"""P2.5.22 visual/naming cleanup: labels, framing, and clutter removal.

UI-presentation assertions only; simulation behaviour is untouched.
"""

from __future__ import annotations

import tkinter as tk

import pytest

pytest.importorskip("tkinter")

from platform_shell.level5_terminology import (
    profile_display_label,
    profile_id_from_display,
)
from platform_shell.live_dashboard import UnifiedLiveDashboard


def _visible_text(widget: tk.Misc) -> list[str]:
    text: list[str] = []
    for child in widget.winfo_children():
        value = child.cget("text") if "text" in child.keys() else ""
        if value:
            text.append(str(value))
        text.extend(_visible_text(child))
    return text


def test_profile_display_labels_hide_internal_ids():
    assert profile_display_label("j2_accepted_v5") == "Smart signals (respond to traffic)"
    assert profile_display_label("e3_e4j_baseline") == "Standard signals (fixed timing)"
    assert profile_id_from_display("Smart signals (respond to traffic)", "x") == "j2_accepted_v5"
    # Unknown IDs pass through unchanged (no invented names).
    assert profile_display_label("some_future_profile") == "some_future_profile"
    assert profile_id_from_display("unlisted", "j2_accepted_v5") == "j2_accepted_v5"


def test_corridor_dashboard_uses_fitting_tile_and_idle_labels():
    root = tk.Tk()
    root.withdraw()
    try:
        dash = UnifiedLiveDashboard(root, mode="corridor")
        dash.pack()
        root.update_idletasks()
        texts = _visible_text(dash)
        assert "Onboard Passengers" in texts
        assert "Passengers on Buses" not in texts
        assert "Buses Idle at Terminals" in texts
        assert "Buses at Terminal Layover" not in texts
    finally:
        root.destroy()


def test_level4_dashboard_route_label_and_caveat():
    root = tk.Tk()
    root.withdraw()
    try:
        dash = UnifiedLiveDashboard(root, mode="x_junction")
        dash.pack()
        root.update_idletasks()
        texts = _visible_text(dash)
        assert "Buses by Route" in texts
        assert "Buses in Service by Route" not in texts
        assert "Buses Idle at Terminals" in texts
        # Honesty caveat preserved.
        assert "Passenger Demand Not Simulated" in dash._owned_vars["footer_note"].get()
    finally:
        root.destroy()


def test_wide_corridor_fit_zoom_and_compact_worlds_unchanged():
    from visualization.urban_app import UrbanLevelLauncher

    root = tk.Tk()
    root.geometry("1400x800")
    root.deiconify()
    try:
        launcher = UrbanLevelLauncher(root, initial_scenario="S0")
        launcher.open_level("straight")
        app = launcher.active_app
        assert app is not None
        root.update_idletasks()
        root.update()
        app._reset_camera()
        root.update_idletasks()
        # Wide world (9:1): fit framing zooms modestly past fit-all.
        assert app.camera.zoom > 1.3
        # ...while never cropping the world vertically.
        assert app.camera.scale * (app.camera.world_max_y - app.camera.world_min_y) <= app.camera.canvas_height
        launcher.open_level("l_shaped")
        app2 = launcher.active_app
        assert app2 is not None
        root.update_idletasks()
        root.update()
        app2._reset_camera()
        # Compact L-world keeps exact fit-all framing.
        assert app2.camera.zoom == 1.0
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


def test_level4_legend_has_no_waiting_passengers_and_reset_label():
    from visualization.urban_app import UrbanLevelLauncher

    root = tk.Tk()
    root.withdraw()
    try:
        launcher = UrbanLevelLauncher(root, initial_scenario="S0")
        launcher.open_level("x_junction")
        app = launcher.active_app
        assert app is not None
        texts = _visible_text(app.container)
        assert not any("Waiting Passengers" in t for t in texts)
        assert "Reset to start" in texts
        assert "Stop / Reset" not in texts
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
