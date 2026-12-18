"""Level 4 must never present fabricated passenger occupancy.

Level 4 is a deterministic timetable model with no passenger demand.
Its bus states carry inert zero placeholders for the shared
BusFrameState contract, and its renderer badges show only the
route and bus identifier.
"""

from __future__ import annotations

import pytest

pytest.importorskip("tkinter")

from visualization.level4_network import LEVEL4_FLEET, Level4NetworkSimulation


def test_level4_states_carry_no_fabricated_occupancy():
    sim = Level4NetworkSimulation(horizon_min=180.0)
    for t in (0.0, 10.0, 47.14, 90.0, 179.0):
        states = sim.state_at(t)
        assert [s.bus_id for s in states] == [fleet[0] for fleet in LEVEL4_FLEET]
        for state in states:
            # No invented occupancy (previously 28 in transit / 16 otherwise, cap 80).
            assert state.passenger_count == 0
            assert state.capacity == 0
            # Genuine timetable information is still present.
            assert state.route_id in ("R1", "R2", "R3")
            assert state.status in ("in_transit", "dwelling", "layover")
            assert state.direction in ("outbound", "inbound")


def test_level4_summary_metrics_have_no_passenger_values():
    sim = Level4NetworkSimulation(horizon_min=180.0)
    for t in (0.0, 50.0, 180.0):
        metrics = sim.summary_metrics(t)
        assert metrics["avg_waiting_time_min"] is None
        assert metrics["avg_journey_time_min"] is None
        assert metrics["completed_passengers"] is None
        # Genuine timetable metrics remain available.
        assert metrics["total_buses"] == 6
        assert metrics["active_buses"] + metrics["layover_buses"] >= 0


def test_level4_renderer_badges_show_route_and_bus_only():
    import tkinter as tk

    from visualization.level4_network import Level4NetworkSimulation
    from visualization.urban_model import (
        UrbanCorridorModel,
        ViewportTransform,
        build_urban_simulation_inputs,
    )
    from visualization.urban_renderer import UrbanCorridorRenderer

    _, route_data, _ = build_urban_simulation_inputs("S0")
    corridor = UrbanCorridorModel(route_data, layout_mode="x_junction")
    sim = Level4NetworkSimulation(horizon_min=180.0)

    root = tk.Tk()
    root.withdraw()
    try:
        canvas = tk.Canvas(root, width=1200, height=700)
        canvas.pack()
        root.update_idletasks()
        camera = ViewportTransform(
            corridor.world_min_x,
            corridor.world_max_x,
            corridor.world_min_y,
            corridor.world_max_y,
            canvas_width=1200.0,
            canvas_height=700.0,
        )
        renderer = UrbanCorridorRenderer(canvas, corridor, camera)
        renderer.draw_static_scene()
        renderer.render_dynamic_frame(10.0, sim.state_at(10.0), [], {})

        texts = [
            canvas.itemcget(item, "text")
            for item in canvas.find_withtag("dynamic")
            if canvas.type(item) == "text"
        ]
        # Bus badges identify route + bus only — no occupancy fraction anywhere.
        assert "R1 B01" in texts
        assert all("/" not in text for text in texts if "B0" in text)
        assert not any(text in ("28/80", "16/80") for text in texts)
        assert all("passenger" not in text.lower() for text in texts)
    finally:
        root.destroy()
