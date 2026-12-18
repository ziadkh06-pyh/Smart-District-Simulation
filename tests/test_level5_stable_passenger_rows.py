"""Tkinter tests for the two persistent aggregate passenger total cards."""

from __future__ import annotations

import tkinter as tk

from platform_shell.live_dashboard import UnifiedLiveDashboard


def test_only_two_passenger_totals_persist_and_update_in_place() -> None:
    root = tk.Tk()
    root.withdraw()
    try:
        dash = UnifiedLiveDashboard(root, mode="level5")
        dash.pack(fill="y")
        root.update_idletasks()

        assert tuple(dash._passenger_total_vars) == ("pax_waiting", "pax_onboard")
        assert all(value.get() == "—" for value in dash._passenger_total_vars.values())
        assert len(dash._passenger_total_vars) == 2
        assert len(dash._pax_box.winfo_children()) == 2  # status + two-card grid
        grid = dash._pax_box.winfo_children()[1]
        initial_grid_children = tuple(grid.winfo_children())
        initial_vars = {key: str(var) for key, var in dash._passenger_total_vars.items()}

        dash.set_value("pax_waiting", "29")
        dash.set_value("pax_onboard", "8")
        dash.set_value("pax_waiting", "0")
        dash.set_value("pax_onboard", "0")
        root.update_idletasks()

        assert dash._passenger_total_vars["pax_waiting"].get() == "0"
        assert dash._passenger_total_vars["pax_onboard"].get() == "0"
        assert tuple(grid.winfo_children()) == initial_grid_children
        assert len(dash._passenger_total_vars) == 2
        assert {key: str(var) for key, var in dash._passenger_total_vars.items()} == initial_vars

        dash.set_value("pax_waiting", "—")
        dash.set_value("pax_onboard", "—")
        dash.set_level5_passenger_view(
            enabled_with_data=False,
            badge_text="● Passengers off",
            badge_tone="muted",
            message_text="Passenger demand is off",
        )
        assert dash._owned_vars["pax_badge"].get() == "● Passengers off"
        assert all(value.get() == "—" for value in dash._passenger_total_vars.values())
        assert tuple(grid.winfo_children()) == initial_grid_children
    finally:
        root.destroy()
