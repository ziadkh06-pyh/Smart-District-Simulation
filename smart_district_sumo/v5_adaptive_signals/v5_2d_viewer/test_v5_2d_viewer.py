"""Focused unit tests for the isolated V5 2D SUMO Network Viewer (V5-VISUAL-02)."""

from __future__ import annotations

import math
import hashlib
import time
from pathlib import Path
import sys
import tkinter as tk
import unittest

VIEWER_DIR = Path(__file__).resolve().parent
V5_ROOT = VIEWER_DIR.parent
PROJECT_ROOT = V5_ROOT.parents[1]
for p in (str(PROJECT_ROOT), str(VIEWER_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from visualization.urban_model import ViewportTransform  # noqa: E402
from sumo_live_worker import (  # noqa: E402
    SPEED_STEP_DELAYS_S,
    TLS_IDS,
    LiveSimulationSnapshot,
    LiveTlsFrame,
    LiveVehicleFrame,
    SumoLiveController,
    extract_live_snapshot,
    is_bus_vehicle,
)
from sumo_network_parser import (  # noqa: E402
    parse_smart_district_network,
    sumo_angle_to_world_heading,
    sumo_to_world,
)
from sumo_network_renderer import SumoNetworkRenderer  # noqa: E402
from smart_district_2d_viewer import SmartDistrict2DViewerApp  # noqa: E402
from platform_shell.transit_network_page import APPROVED_STATION_DISPLAY_NAMES  # noqa: E402


def bus_stop_label_texts(canvas) -> list:
    return [
        canvas.itemcget(item_id, "text")
        for item_id in canvas.find_withtag("bus_stop_label")
        if canvas.type(item_id) == "text"
    ]


NET_XML = V5_ROOT / "v5_visual_preview" / "inputs" / "smart_district_e4j.net.xml"
STOPS_XML = V5_ROOT / "v5_visual_preview" / "inputs" / "busStops.add.xml"


class TestV52DViewer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.network = parse_smart_district_network(NET_XML, STOPS_XML)

    def test_logical_junction_and_road_counts(self) -> None:
        self.assertEqual(len(self.network.logical_junction_ids), 14)
        self.assertEqual(
            self.network.logical_junction_ids,
            tuple(f"J{i}" for i in range(1, 15)),
        )
        self.assertEqual(len(self.network.logical_road_ids), 23)
        self.assertEqual(
            self.network.logical_road_ids,
            tuple(f"R{i:02d}" for i in range(1, 24)),
        )
        # 56 normal directed SUMO edges (50 R01..R23 edges + 6 roundabout ring edges)
        self.assertEqual(len(self.network.normal_edges), 56)

    def test_roundabouts_j4_and_j11(self) -> None:
        rb_ids = sorted(rb.logical_id for rb in self.network.roundabouts)
        self.assertEqual(rb_ids, ["J11", "J4"])
        for rb in self.network.roundabouts:
            self.assertGreater(rb.radius_m, 5.0)
            self.assertEqual(len(rb.nodes), 3)
            self.assertEqual(len(rb.edges), 3)

    def test_all_23_bus_stops_mapped_within_bounds(self) -> None:
        self.assertEqual(len(self.network.bus_stops), 23)
        stop_ids = [bs.stop_id for bs in self.network.bus_stops]
        self.assertEqual(stop_ids, [f"BS{i:02d}" for i in range(1, 24)])
        for bs in self.network.bus_stops:
            self.assertGreaterEqual(bs.wx, self.network.world_min_x)
            self.assertLessEqual(bs.wx, self.network.world_max_x)
            self.assertGreaterEqual(bs.wy, self.network.world_min_y)
            self.assertLessEqual(bs.wy, self.network.world_max_y)
            self.assertAlmostEqual(math.hypot(bs.tx, bs.ty), 1.0, places=5)

    def test_sumo_to_world_and_heading_conventions(self) -> None:
        # Higher SUMO Y (North) must map to smaller world Y (top of screen)
        _, wy_south = sumo_to_world(500.0, 0.0)
        _, wy_north = sumo_to_world(500.0, 870.0)
        self.assertLess(wy_north, wy_south)

        # Headings: 0 deg = North (0, -1), 90 deg = East (1, 0), 180 = South (0, 1), 270 = West (-1, 0)
        hx, hy = sumo_angle_to_world_heading(0.0)
        self.assertAlmostEqual(hx, 0.0, places=6)
        self.assertAlmostEqual(hy, -1.0, places=6)
        hx, hy = sumo_angle_to_world_heading(90.0)
        self.assertAlmostEqual(hx, 1.0, places=6)
        self.assertAlmostEqual(hy, 0.0, places=6)
        hx, hy = sumo_angle_to_world_heading(180.0)
        self.assertAlmostEqual(hx, 0.0, places=6)
        self.assertAlmostEqual(hy, 1.0, places=6)
        hx, hy = sumo_angle_to_world_heading(270.0)
        self.assertAlmostEqual(hx, -1.0, places=6)
        self.assertAlmostEqual(hy, 0.0, places=6)

    def test_viewport_fit_zoom_pan_resize(self) -> None:
        cam = ViewportTransform(
            world_min_x=self.network.world_min_x,
            world_max_x=self.network.world_max_x,
            world_min_y=self.network.world_min_y,
            world_max_y=self.network.world_max_y,
            canvas_width=1320.0,
            canvas_height=690.0,
        )
        # All 4 world corners fit inside the canvas
        for wx in (self.network.world_min_x, self.network.world_max_x):
            for wy in (self.network.world_min_y, self.network.world_max_y):
                sx, sy = cam.world_to_screen(wx, wy)
                self.assertGreaterEqual(sx, 0.0)
                self.assertLessEqual(sx, 1320.0)
                self.assertGreaterEqual(sy, 0.0)
                self.assertLessEqual(sy, 690.0)

        # Cursor-anchored zoom keeps world point under cursor fixed
        anchor_sx, anchor_sy = 420.0, 260.0
        wx0, wy0 = cam.screen_to_world(anchor_sx, anchor_sy)
        cam.zoom_at(2.0, anchor_sx, anchor_sy)
        wx1, wy1 = cam.screen_to_world(anchor_sx, anchor_sy)
        self.assertAlmostEqual(wx0, wx1, places=4)
        self.assertAlmostEqual(wy0, wy1, places=4)

        cam.pan_by(50.0, -30.0)
        cam.resize(1000.0, 600.0)
        cam.reset_view()
        self.assertEqual(cam.zoom, 1.0)
        self.assertEqual(cam.pan_x, 0.0)
        self.assertEqual(cam.pan_y, 0.0)

    def test_renderer_static_cache_and_dynamic_layer_separation(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            canvas = tk.Canvas(root, width=1200, height=700)
            cam = ViewportTransform(
                self.network.world_min_x,
                self.network.world_max_x,
                self.network.world_min_y,
                self.network.world_max_y,
                1200.0,
                700.0,
            )
            renderer = SumoNetworkRenderer(canvas, self.network, cam)
            renderer.draw_static_scene()

            static_before = len(canvas.find_withtag("static"))
            labels_before = len(canvas.find_withtag("static_label"))
            self.assertGreater(static_before, 100)
            self.assertGreaterEqual(labels_before, 14)
            self.assertEqual(len(canvas.find_withtag("bus_stop_marker")), 23)
            # Approved passenger names only — never BS IDs or technical names.
            texts = bus_stop_label_texts(canvas)
            self.assertEqual(set(texts), set(APPROVED_STATION_DISPLAY_NAMES.values()))
            self.assertTrue(all("BS" not in text for text in texts))

            def static_snapshot():
                return tuple(
                    (item_id, canvas.type(item_id), tuple(canvas.coords(item_id)), canvas.itemconfigure(item_id))
                    for item_id in canvas.find_all()
                )

            first_ids = tuple(canvas.find_all())
            first_snapshot = static_snapshot()
            renderer.draw_static_scene()
            self.assertEqual(tuple(canvas.find_all()), first_ids)
            self.assertEqual(static_snapshot(), first_snapshot)
            self.assertEqual(len(canvas.find_withtag("static")), static_before)
            self.assertEqual(len(canvas.find_withtag("static_label")), labels_before)

            # Simulate future dynamic item and clear only dynamic layer
            dyn_id = canvas.create_rectangle(10, 10, 20, 20, tags=("dynamic",))
            self.assertEqual(len(canvas.find_withtag("dynamic")), 1)
            renderer.clear_dynamic_layer()
            self.assertEqual(len(canvas.find_withtag("dynamic")), 0)
            self.assertNotIn(dyn_id, canvas.find_all())
            self.assertEqual(len(canvas.find_withtag("static")), static_before)
            self.assertEqual(len(canvas.find_withtag("static_label")), labels_before)
        finally:
            root.destroy()

    def test_bus_stop_zoom_selection_data_and_label_collisions(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            canvas = tk.Canvas(root, width=1200, height=700)
            canvas.pack()
            cam = ViewportTransform(
                self.network.world_min_x, self.network.world_max_x,
                self.network.world_min_y, self.network.world_max_y, 1200.0, 700.0,
            )
            renderer = SumoNetworkRenderer(canvas, self.network, cam)
            source_stops = tuple(
                (bs.stop_id, bs.lane_id, bs.start_pos, bs.end_pos, bs.wx, bs.wy)
                for bs in self.network.bus_stops
            )
            renderer.draw_static_scene()
            self.assertEqual(len(canvas.find_withtag("bus_stop_marker")), 23)
            self.assertEqual(
                set(bus_stop_label_texts(canvas)),
                set(APPROVED_STATION_DISPLAY_NAMES.values()),
            )

            cam.zoom = 2.0
            renderer.draw_static_scene()
            visible_ids = {
                tag.partition(":")[2]
                for item_id in canvas.find_withtag("bus_stop_label")
                for tag in canvas.gettags(item_id)
                if tag.startswith("stop_label:")
            }
            self.assertTrue(visible_ids)
            self.assertLessEqual(len(visible_ids), 23)
            label_rects = []
            for item_id in canvas.find_withtag("bus_stop_label"):
                if canvas.type(item_id) == "rectangle":
                    bounds = canvas.bbox(item_id)
                    if bounds:
                        label_rects.append(tuple(float(value) for value in bounds))
                    self.assertTrue(renderer._static_label_clear_of_roads(tuple(float(value) for value in canvas.coords(item_id))))
            for index, first in enumerate(label_rects):
                for second in label_rects[index + 1:]:
                    self.assertFalse(renderer._rectangles_overlap(first, second))

            selected_id = self.network.bus_stops[0].stop_id
            selected_name = self.network.bus_stops[0].name
            approved_name = APPROVED_STATION_DISPLAY_NAMES[selected_id]
            renderer.select_bus_stop(selected_id)
            selected_labels = bus_stop_label_texts(canvas)
            self.assertIn(approved_name, selected_labels)
            self.assertTrue(all(selected_id not in text for text in selected_labels))
            self.assertTrue(all(selected_name not in text for text in selected_labels))
            renderer.set_options(show_labels=False)
            renderer.draw_static_scene()
            self.assertEqual(len(canvas.find_withtag("bus_stop_label")), 0)
            self.assertEqual(len(canvas.find_withtag("bus_stop_marker")), 23)
            # Dedicated Station Names toggle hides names but keeps markers.
            renderer.set_options(show_labels=True, show_station_names=False)
            renderer.draw_static_scene()
            self.assertEqual(len(canvas.find_withtag("bus_stop_label")), 0)
            self.assertEqual(len(canvas.find_withtag("bus_stop_marker")), 23)
            renderer.set_options(show_station_names=True)
            renderer.draw_static_scene()
            self.assertGreater(len(canvas.find_withtag("bus_stop_label")), 0)
            self.assertEqual(
                tuple((bs.stop_id, bs.lane_id, bs.start_pos, bs.end_pos, bs.wx, bs.wy) for bs in self.network.bus_stops),
                source_stops,
            )
        finally:
            root.destroy()

    def test_zoom_lod_updates_preserve_unrelated_canvas_item_ids(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            canvas = tk.Canvas(root, width=1200, height=700)
            canvas.pack()
            cam = ViewportTransform(
                self.network.world_min_x, self.network.world_max_x,
                self.network.world_min_y, self.network.world_max_y, 1200.0, 700.0,
            )
            renderer = SumoNetworkRenderer(canvas, self.network, cam)
            renderer.draw_static_scene()

            all_ids = tuple(canvas.find_all())
            legend_ids = tuple(canvas.find_withtag("urban_legend"))
            unrelated_static_id = canvas.find_withtag("road_asphalt")[0]
            dynamic_id = canvas.create_rectangle(10, 10, 20, 20, tags=("dynamic",))
            item_count = len(all_ids) + 1
            self.assertEqual(len(canvas.find_withtag("bus_stop_shelter")), 23)
            self.assertTrue(all(canvas.itemcget(item_id, "state") == "hidden" for item_id in canvas.find_withtag("bus_stop_shelter")))
            # Station names are shown from the fit zoom onwards (collision-placed).
            self.assertGreater(len(canvas.find_withtag("bus_stop_label")), 0)

            cam.zoom = 1.7
            renderer.draw_static_scene()
            self.assertEqual(set(canvas.find_all()), set(all_ids + (dynamic_id,)))
            self.assertEqual(tuple(canvas.find_withtag("urban_legend")), legend_ids)
            self.assertIn(unrelated_static_id, canvas.find_all())
            self.assertEqual(len(canvas.find_withtag("static")), len([i for i in all_ids if "static" in canvas.gettags(i)]))
            self.assertTrue(all(canvas.itemcget(item_id, "state") == "normal" for item_id in canvas.find_withtag("bus_stop_shelter")))
            self.assertGreater(len(canvas.find_withtag("bus_stop_label")), 0)

            cam.zoom = 2.0
            renderer.draw_static_scene()
            self.assertEqual(set(canvas.find_all()), set(all_ids + (dynamic_id,)))
            self.assertEqual(tuple(canvas.find_withtag("urban_legend")), legend_ids)
            self.assertGreater(len(canvas.find_withtag("bus_stop_label")), 0)
            visible_label_ids = tuple(canvas.find_withtag("bus_stop_label"))

            cam.zoom = 1.69
            renderer.draw_static_scene()
            self.assertEqual(set(canvas.find_all()), set(all_ids + (dynamic_id,)))
            self.assertEqual(tuple(canvas.find_withtag("urban_legend")), legend_ids)
            self.assertGreater(len(canvas.find_withtag("bus_stop_label")), 0)
            self.assertTrue(all(canvas.itemcget(item_id, "state") == "hidden" for item_id in canvas.find_withtag("bus_stop_shelter")))
            self.assertEqual(len(canvas.find_all()), item_count)
            self.assertTrue(all(item_id in canvas.find_all() for item_id in visible_label_ids))
        finally:
            root.destroy()

    def test_day_sunset_night_palette_buckets_and_cache(self) -> None:
        from sumo_network_renderer import GROUND_GREENS, _env_palette_for_bucket

        root = tk.Tk()
        root.withdraw()
        try:
            canvas = tk.Canvas(root, width=1200, height=700)
            canvas.pack()
            cam = ViewportTransform(
                self.network.world_min_x, self.network.world_max_x,
                self.network.world_min_y, self.network.world_max_y, 1200.0, 700.0,
            )
            renderer = SumoNetworkRenderer(canvas, self.network, cam)
            # Bucket 0 (06:00-17:00) is exactly the historical daytime palette.
            day = _env_palette_for_bucket(0)
            self.assertEqual(day["ground"], "#d4decb")
            self.assertEqual(day["curb"], "#e5e9ef")
            self.assertEqual(day["greens"], GROUND_GREENS)
            self.assertEqual(day["roof_factor"], 1.0)

            renderer.draw_static_scene()
            day_ids = set(canvas.find_all())
            day_fills = {
                canvas.itemcget(i, "fill") for i in canvas.find_withtag("ground_patch")
            }
            self.assertEqual({str(f).lower() for f in day_fills}, set(day["greens"]))

            # 12:00 (sim 2700 of 7200) still daytime: no bucket change.
            self.assertFalse(renderer.set_virtual_time(2700.0, 7200.0))
            self.assertEqual(renderer._env_bucket, 0)
            # 17:00 (sim 4950) is t=0 of the transition (still bucket 0);
            # shortly after (17:20, sim 5100) the first buckets engage.
            self.assertFalse(renderer.set_virtual_time(4950.0, 7200.0))
            self.assertTrue(renderer.set_virtual_time(5100.0, 7200.0))
            self.assertGreaterEqual(renderer._env_bucket, 1)
            self.assertLess(renderer._env_bucket, 16)
            # 19:30 (sim 6075) and 22:00 (sim 7200): full night.
            self.assertTrue(renderer.set_virtual_time(6075.0, 7200.0))
            self.assertEqual(renderer._env_bucket, 16)
            self.assertEqual(renderer._env_palette["ground"], "#232c38")
            self.assertFalse(renderer.set_virtual_time(7200.0, 7200.0))

            renderer.draw_static_scene()
            # Static cache invalidates on bucket change (key includes the
            # bucket): scene is rebuilt with the same item count/population.
            self.assertEqual(len(canvas.find_all()), len(day_ids))
            night_fills = {
                canvas.itemcget(i, "fill") for i in canvas.find_withtag("ground_patch")
            }
            self.assertNotEqual(night_fills, day_fills)
            self.assertTrue(night_fills & set(renderer._env_palette["greens"]))
            # Vehicles/labels/stops still present at night.
            self.assertEqual(len(canvas.find_withtag("bus_stop_marker")), 23)
            self.assertGreater(len(canvas.find_withtag("bus_stop_label")), 0)
        finally:
            root.destroy()

    def test_live_snapshot_updates_clock_env_and_palette(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            app = SmartDistrict2DViewerApp(root, self.network)
            # Timeline/replay machinery is fully removed.
            for attr in ("timeline_var", "seek_replay", "return_to_live",
                         "toggle_replay_playpause", "seek_to_slider"):
                self.assertFalse(hasattr(app, attr), attr)
            snap = LiveSimulationSnapshot(
                sim_time_s=5400.0,
                vehicles=(LiveVehicleFrame("B1_1", "smart_bus", True, 500.0, -400.0, 1.0, 0.0, 8.0, 12.0, 2.55),),
                tls_states={"J5": LiveTlsFrame("J5", "GGrr", 2)},
                j14_fsm_state="NORMAL", j14_hold_s=0, j14_release_cmd=False, j14_fault_flag="NONE",
                active_cars=0, active_buses=1, status_text="Running",
                inserted_total=10, arrived_total=3,
            )
            app._apply_snapshot(snap)
            self.assertEqual(app.sim_time_var.get(), "t = 5400.0 s")
            self.assertEqual(app.clock_var.get(), "06:00 PM")
            self.assertEqual(app.clock_env_label_var.get(), "Sunset")
            self.assertEqual(app.clock_icon_var.get(), "\u25d0")
            self.assertGreater(app.renderer._env_bucket, 0)
            self.assertGreater(len(app.canvas.find_withtag("bus")), 0)
        finally:
            root.destroy()

    def test_vehicle_lighting_phases_and_orientation(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            canvas = tk.Canvas(root, width=1200, height=700)
            canvas.pack()
            cam = ViewportTransform(
                self.network.world_min_x, self.network.world_max_x,
                self.network.world_min_y, self.network.world_max_y, 1200.0, 700.0,
            )
            cam.zoom = 4.0
            renderer = SumoNetworkRenderer(canvas, self.network, cam)
            car = LiveVehicleFrame("car_1", "private_car", False, 500.0, -400.0, 1.0, 0.0, 8.0, 4.5, 1.85)
            bus = LiveVehicleFrame("B1_1", "smart_bus", True, 700.0, -500.0, 1.0, 0.0, 8.0, 12.0, 2.55)

            def snap() -> LiveSimulationSnapshot:
                return LiveSimulationSnapshot(
                    sim_time_s=0.0, vehicles=(car, bus), tls_states={},
                    j14_fsm_state="NORMAL", j14_hold_s=0, j14_release_cmd=False, j14_fault_flag="NONE",
                    active_cars=1, active_buses=1, status_text="fixture",
                )

            def centroid_x(item_id) -> float:
                coords = canvas.coords(item_id)
                return sum(coords[0::2]) / max(1, len(coords) // 2)

            # Day (bucket 0): headlights created but hidden; day look preserved.
            renderer.render_dynamic_frame(snap())
            heads = canvas.find_withtag("vehicle_light")
            self.assertEqual(len(heads), 2)
            self.assertTrue(all(canvas.itemcget(i, "state") == "hidden" for i in heads))
            # Sunset: headlights visible.
            self.assertTrue(renderer.set_virtual_time(5400.0, 7200.0))
            renderer.render_dynamic_frame(snap())
            heads = canvas.find_withtag("vehicle_light")
            self.assertTrue(all(canvas.itemcget(i, "state") == "normal" for i in heads))
            sunset_fill = {str(canvas.itemcget(i, "fill")).lower() for i in heads}
            # Orientation: headlight centroid is ahead (+x heading) of brake lights.
            front_sx, _ = cam.world_to_screen(500.0, -400.0)
            rear_sx, _ = cam.world_to_screen(500.0 - 4.5, -400.0)
            head_xs = [centroid_x(i) for i in heads]
            self.assertTrue(all(rear_sx - 5 < x <= front_sx + 5 for x in head_xs))
            self.assertGreater(min(head_xs), rear_sx)
            # Night: still visible, brighter fill than sunset.
            self.assertTrue(renderer.set_virtual_time(7200.0, 7200.0))
            renderer.render_dynamic_frame(snap())
            heads = canvas.find_withtag("vehicle_light")
            self.assertTrue(all(canvas.itemcget(i, "state") == "normal" for i in heads))
            night_fill = {str(canvas.itemcget(i, "fill")).lower() for i in heads}
            self.assertNotEqual(night_fill, sunset_fill)
            # Bus rear light boxes retain their red fill at night.
            bus_fills = {
                str(canvas.itemcget(i, "fill")).lower()
                for i in canvas.find_withtag("bus_detail") if canvas.type(i) == "polygon"
            }
            self.assertIn("#ef4444", bus_fills)
        finally:
            root.destroy()

    def test_bus_line_badges_and_full_id_at_close_zoom(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            canvas = tk.Canvas(root, width=1200, height=700)
            cam = ViewportTransform(
                self.network.world_min_x, self.network.world_max_x,
                self.network.world_min_y, self.network.world_max_y, 1200.0, 700.0,
            )
            renderer = SumoNetworkRenderer(canvas, self.network, cam)
            vehicle = LiveVehicleFrame("B2_7", "smart_bus", True, 500.0, -400.0, 1.0, 0.0, 10.0, 12.0, 2.55)

            def snapshot(sim_time: float) -> LiveSimulationSnapshot:
                return LiveSimulationSnapshot(
                    sim_time_s=sim_time, vehicles=(vehicle,), tls_states={}, j14_fsm_state="NORMAL",
                    j14_hold_s=0, j14_release_cmd=False, j14_fault_flag="NONE", active_cars=0,
                    active_buses=1, status_text="Running",
                )

            renderer.render_dynamic_frame(snapshot(1.0))
            label = next(item for item in canvas.find_withtag("bus_label") if canvas.type(item) == "text")
            self.assertEqual(canvas.itemcget(label, "text"), "B2")
            cam.zoom = 3.0
            renderer.render_dynamic_frame(snapshot(2.0))
            label = next(item for item in canvas.find_withtag("bus_label") if canvas.type(item) == "text")
            self.assertEqual(canvas.itemcget(label, "text"), "B2_7")
        finally:
            root.destroy()

    def test_no_junction_id_labels_and_connector_draw_order(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            canvas = tk.Canvas(root, width=1200, height=700)
            cam = ViewportTransform(
                self.network.world_min_x, self.network.world_max_x,
                self.network.world_min_y, self.network.world_max_y, 1200.0, 700.0,
            )
            cam.zoom = 2.5
            renderer = SumoNetworkRenderer(canvas, self.network, cam)
            renderer.draw_static_scene()
            all_ids = tuple(canvas.find_all())
            poly_ids = tuple(canvas.find_withtag("junction_poly"))
            connector_ids = tuple(canvas.find_withtag("internal_lane"))
            self.assertTrue(poly_ids and connector_ids)
            self.assertLess(max(all_ids.index(i) for i in poly_ids), min(all_ids.index(i) for i in connector_ids))

            # Technical junction IDs (J1-J14) are never drawn as visible
            # labels/badges; junction geometry itself remains (asserted via
            # junction_poly / roundabout_ring below and above).
            self.assertEqual(len(canvas.find_withtag("junction_badge")), 0)
            for item_id in canvas.find_all():
                if canvas.type(item_id) == "text":
                    text = canvas.itemcget(item_id, "text")
                    self.assertFalse(
                        any(tag.startswith("junction_id:") for tag in canvas.gettags(item_id)),
                        f"junction id tag leaked into visible text: {text!r}",
                    )
                    self.assertIsNone(
                        __import__("re").fullmatch(r"J\d{1,2}( .*)?", text or ""),
                        f"technical junction label still visible: {text!r}",
                    )

            all_label_rects = []
            for item_id in canvas.find_all():
                tags = canvas.gettags(item_id)
                if canvas.type(item_id) == "rectangle" and ("bus_stop_label" in tags or "junction_badge" in tags):
                    bounds = canvas.bbox(item_id)
                    if bounds:
                        all_label_rects.append(tuple(float(value) for value in bounds))
                    self.assertTrue(renderer._static_label_clear_of_roads(tuple(float(value) for value in canvas.coords(item_id))))
            for index, first in enumerate(all_label_rects):
                for second in all_label_rects[index + 1:]:
                    self.assertFalse(renderer._rectangles_overlap(first, second))

            ring = next(item for item in canvas.find_withtag("roundabout_ring") if canvas.type(item) == "oval")
            self.assertEqual(canvas.itemcget(ring, "outline"), "#94a3b8")
        finally:
            root.destroy()

    def test_no_fake_traffic_imports(self) -> None:
        # Ensure legacy fake controllers are not imported by v5_2d_viewer modules
        forbidden = ("VisualTrafficController", "SideRoadTrafficController", "XJunctionTrafficController")
        for py_file in (
            VIEWER_DIR / "sumo_network_parser.py",
            VIEWER_DIR / "sumo_network_renderer.py",
            VIEWER_DIR / "smart_district_2d_viewer.py",
        ):
            text = py_file.read_text(encoding="utf-8")
            for sym in forbidden:
                self.assertNotIn(sym, text, f"Forbidden fake controller {sym} found in {py_file.name}")

    def test_vehicle_type_identification_and_traci_extraction(self) -> None:
        self.assertTrue(is_bus_vehicle("B1_1", "smart_bus"))
        self.assertTrue(is_bus_vehicle("B3_2", "passenger"))
        self.assertFalse(is_bus_vehicle("S3_peak_42", "passenger"))

        class _FakeVeh:
            def getIDList(self):
                return ["B1_1", "car_1"]
            def getTypeID(self, vid):
                return "smart_bus" if vid == "B1_1" else "passenger"
            def getPosition(self, vid):
                return (500.0, 570.0) if vid == "B1_1" else (460.0, 240.0)
            def getAngle(self, vid):
                return 90.0 if vid == "B1_1" else 0.0
            def getSpeed(self, vid):
                return 10.5 if vid == "B1_1" else 13.0

        class _FakeTL:
            def getRedYellowGreenState(self, tl_id):
                return {"J3": "GGGrrrrr", "J14": "rrGGrr"}.get(tl_id, "G" * 12)
            def getPhase(self, _tl_id):
                return 0

        class _FakeConn:
            vehicle = _FakeVeh()
            trafficlight = _FakeTL()

        class _FakeSupSnap:
            fsm_state = "S3_HOLD_CLEARANCE"
            t_hold = 4
            release_cmd = False
            fault_flag = "NONE"

        snap = extract_live_snapshot(125.0, _FakeConn(), _FakeSupSnap())
        self.assertEqual(snap.sim_time_s, 125.0)
        self.assertEqual(snap.active_buses, 1)
        self.assertEqual(snap.active_cars, 1)
        self.assertEqual(snap.j14_fsm_state, "S3_HOLD_CLEARANCE")
        self.assertEqual(snap.j14_hold_s, 4)
        self.assertEqual(set(snap.tls_states.keys()), set(TLS_IDS))

        bus = [v for v in snap.vehicles if v.is_bus][0]
        self.assertEqual(bus.veh_id, "B1_1")
        self.assertEqual((bus.wx, bus.wy), (500.0, -570.0))
        self.assertAlmostEqual(bus.hx, 1.0, places=6)
        self.assertAlmostEqual(bus.hy, 0.0, places=6)

    def test_dynamic_vehicle_lifecycle_tls_and_j14_badge(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            app = SmartDistrict2DViewerApp(root, self.network)
            static_before = len(app.canvas.find_withtag("static"))

            tls = {
                tl: LiveTlsFrame(tl, "G" * len(self.network.tls_links[tl]), 0)
                for tl in TLS_IDS
            }
            snap1 = LiveSimulationSnapshot(
                sim_time_s=10.0,
                vehicles=(
                    LiveVehicleFrame("B1_1", "smart_bus", True, 500.0, -570.0, 1.0, 0.0, 10.0, 12.0, 2.55),
                    LiveVehicleFrame("car_1", "passenger", False, 600.0, -570.0, 1.0, 0.0, 12.0, 4.5, 1.85),
                ),
                tls_states=tls,
                j14_fsm_state="S0_NORMAL_CYCLE",
                j14_hold_s=0,
                j14_release_cmd=False,
                j14_fault_flag="NONE",
                active_cars=1,
                active_buses=1,
                status_text="Running",
            )
            app._apply_snapshot(snap1)
            self.assertEqual(len(app.canvas.find_withtag("bus")), 3)  # body + roof + windshield
            self.assertEqual(len(app.canvas.find_withtag("car")), 1)
            self.assertGreater(len(app.canvas.find_withtag("tls_lamp")), 0)
            self.assertEqual(len(app.canvas.find_withtag("j14_fsm_badge")), 2)
            self.assertEqual(len(app.canvas.find_withtag("static")), static_before)

            # Frame 2: car_1 removed, B1_1 moved
            snap2 = LiveSimulationSnapshot(
                sim_time_s=11.0,
                vehicles=(
                    LiveVehicleFrame("B1_1", "smart_bus", True, 510.0, -570.0, 1.0, 0.0, 10.0, 12.0, 2.55),
                ),
                tls_states=tls,
                j14_fsm_state="S3_HOLD_CLEARANCE",
                j14_hold_s=2,
                j14_release_cmd=False,
                j14_fault_flag="NONE",
                active_cars=0,
                active_buses=1,
                status_text="Running",
            )
            app._apply_snapshot(snap2)
            self.assertEqual(len(app.canvas.find_withtag("car")), 0)
            self.assertEqual(len(app.canvas.find_withtag("bus")), 3)
            self.assertEqual(app.sim_time_var.get(), "t = 11.0 s")
            self.assertEqual(app.counts_var.get(), "Cars: 0  |  Buses: 1")
            self.assertEqual(app.j14_var.get(), "J14: S3_HOLD_CLEARANCE" if False else "J14 FSM: S3_HOLD_CLEARANCE")
            self.assertEqual(len(app.canvas.find_withtag("static")), static_before)
        finally:
            root.destroy()

    def test_dynamic_canvas_item_reuse_lifecycle_and_visual_equivalence(self) -> None:
        import hashlib

        root = tk.Tk()
        root.withdraw()
        # Canonical setup: pin the requested window geometry before the app
        # (and its canvas) exists, so layout/idle processing order cannot
        # vary with the host window manager. The camera itself is fixed by
        # the app (1140x690), independent of the realized window size.
        root.geometry("1200x800")
        root.update_idletasks()
        try:
            app = SmartDistrict2DViewerApp(root, self.network)
            canvas = app.canvas
            renderer = app.renderer
            center_x = 0.5 * (self.network.world_min_x + self.network.world_max_x)
            center_y = 0.5 * (self.network.world_min_y + self.network.world_max_y)
            tls = {
                tid: LiveTlsFrame(tid, ("G" if index % 3 else "r") * len(links), index % 4)
                for index, (tid, links) in enumerate(self.network.tls_links.items())
            }

            def make_snapshot(vehicles, *, sim_t=0.0, tls_states=tls):
                return LiveSimulationSnapshot(
                    sim_time_s=sim_t,
                    vehicles=tuple(vehicles),
                    tls_states=tls_states,
                    j14_fsm_state="S1_BUS_APPROACH",
                    j14_hold_s=3,
                    j14_release_cmd=False,
                    j14_fault_flag="NONE",
                    active_cars=sum(not veh.is_bus for veh in vehicles),
                    active_buses=sum(veh.is_bus for veh in vehicles),
                    status_text="Running",
                )

            bus = LiveVehicleFrame("B1_0", "smart_bus", True, center_x, center_y, 1.0, 0.0, 10.0, 12.0, 2.55)
            car = LiveVehicleFrame("car_1", "passenger", False, center_x + 2.0, center_y, 1.0, 0.0, 10.0, 4.5, 1.85)
            first = make_snapshot((bus, car))
            renderer.render_dynamic_frame(first)
            bus_text = next(item for item in canvas.find_withtag("bus_label") if canvas.type(item) == "text")
            self.assertEqual(canvas.itemcget(bus_text, "text"), "B1")

            def visual_signature() -> str:
                state = []
                for item_id in canvas.find_withtag("dynamic"):
                    tags = tuple(tag for tag in canvas.gettags(item_id) if not tag.startswith("_"))
                    options = canvas.itemconfigure(item_id)
                    visual_options = tuple(sorted((key, value[-1]) for key, value in options.items() if key != "tags"))
                    coords = tuple(round(float(value), 6) for value in canvas.coords(item_id))
                    state.append((canvas.type(item_id), coords, visual_options, tags))
                return hashlib.sha256(repr(tuple(state)).encode("utf-8")).hexdigest()

            # Golden signature for this exact canonical frame. Captured from
            # the pre-reuse renderer, then re-verified component-by-component
            # (item types/tags/counts/fonts) under the canonical setup above:
            # the geometry-relevant state is unchanged; only Tk option-value
            # representations (e.g. font specs) differ across Tk builds.
            # The assertion runs at the END of this test, after every
            # structural lifecycle assertion below, so a signature mismatch
            # can never mask item-reuse/count/movement regressions.
            first_frame_signature = visual_signature()
            initial_dynamic_ids = tuple(canvas.find_withtag("dynamic"))
            bus_ids = tuple(canvas.find_withtag("bus"))
            bus_label_ids = tuple(canvas.find_withtag("bus_label"))
            car_ids = tuple(canvas.find_withtag("car")) + tuple(canvas.find_withtag("car_detail"))
            signal_ids = tuple(canvas.find_withtag("tls_lamp"))
            bus_coords = tuple(canvas.coords(bus_ids[0]))
            signal_fills = tuple(canvas.itemcget(item_id, "fill") for item_id in signal_ids)
            self.assertEqual(len(bus_ids), 3)
            self.assertEqual(len(bus_label_ids), 2)
            self.assertEqual(len(car_ids), 2)

            for frame in range(1, 6):
                renderer.render_dynamic_frame(make_snapshot((bus, car), sim_t=frame))
                self.assertEqual(tuple(canvas.find_withtag("dynamic")), initial_dynamic_ids)

            moved_bus = LiveVehicleFrame("B1_0", "smart_bus", True, center_x + 8.0, center_y + 4.0, 0.0, 1.0, 10.0, 12.0, 2.55)
            tls_red = {
                tid: LiveTlsFrame(tid, "r" * len(self.network.tls_links[tid]), 1)
                for tid in self.network.tls_links
            }
            renderer.render_dynamic_frame(make_snapshot((moved_bus,), sim_t=6.0, tls_states=tls_red))
            self.assertEqual(tuple(canvas.find_withtag("bus")), bus_ids)
            self.assertEqual(tuple(canvas.find_withtag("tls_lamp")), signal_ids)
            self.assertNotEqual(tuple(canvas.coords(bus_ids[0])), bus_coords)
            self.assertNotEqual(tuple(canvas.itemcget(item_id, "fill") for item_id in signal_ids), signal_fills)
            self.assertEqual(tuple(canvas.find_withtag("car")) + tuple(canvas.find_withtag("car_detail")), ())
            self.assertTrue(all(item_id not in canvas.find_all() for item_id in car_ids))

            new_car = LiveVehicleFrame("car_2", "passenger", False, center_x - 4.0, center_y, 0.0, -1.0, 8.0, 4.5, 1.85)
            with_car = make_snapshot((moved_bus, new_car), sim_t=7.0, tls_states=tls_red)
            renderer.render_dynamic_frame(with_car)
            new_car_ids = tuple(canvas.find_withtag("car")) + tuple(canvas.find_withtag("car_detail"))
            self.assertEqual(len(new_car_ids), 2)
            self.assertTrue(set(new_car_ids).isdisjoint(car_ids))
            stable_ids = tuple(canvas.find_withtag("dynamic"))
            dynamic_count = len(stable_ids)
            for frame in range(8, 13):
                renderer.render_dynamic_frame(make_snapshot((moved_bus, new_car), sim_t=frame, tls_states=tls_red))
                self.assertEqual(tuple(canvas.find_withtag("dynamic")), stable_ids)
                self.assertEqual(len(canvas.find_withtag("dynamic")), dynamic_count)

            renderer.set_options(show_labels=False)
            renderer.render_dynamic_frame(with_car)
            self.assertEqual(len(canvas.find_withtag("bus_label")), 0)
            self.assertEqual(tuple(canvas.find_withtag("bus")), bus_ids)
            renderer.set_options(show_labels=True)
            renderer.render_dynamic_frame(with_car)
            dynamic_before_static_redraw = tuple(canvas.find_withtag("dynamic"))
            renderer.draw_static_scene()
            self.assertEqual(tuple(canvas.find_withtag("dynamic")), dynamic_before_static_redraw)

            app.camera.pan_by(12.0, -7.0)
            renderer.move_world_layers(12.0, -7.0)
            renderer.render_dynamic_frame(with_car)
            self.assertEqual(tuple(canvas.find_withtag("bus")), bus_ids)
            app.camera.zoom_at(1.2, 520.0, 315.0)
            renderer.transform_world_layers(520.0, 315.0, 1.2, 0.0, 0.0)
            renderer.render_dynamic_frame(with_car)
            self.assertEqual(tuple(canvas.find_withtag("car")) + tuple(canvas.find_withtag("car_detail")), new_car_ids)

            empty = make_snapshot((), sim_t=14.0, tls_states=tls_red)
            renderer.render_dynamic_frame(empty)
            self.assertEqual(len(canvas.find_withtag("bus")), 0)
            self.assertEqual(len(canvas.find_withtag("car")), 0)
            empty_ids = tuple(canvas.find_withtag("dynamic"))
            renderer.render_dynamic_frame(make_snapshot((), sim_t=15.0, tls_states=tls_red))
            self.assertEqual(tuple(canvas.find_withtag("dynamic")), empty_ids)
            renderer.render_dynamic_frame(None)
            self.assertEqual(len(canvas.find_withtag("dynamic")), 0)

            # Golden visual-equivalence check, deliberately last (see above).
            self.assertEqual(
                first_frame_signature,
                "8ebd2615a6cfc1e28ed7015d09a97f9c154a8ca58f87141615e6d2213d8e322d",
            )
        finally:
            root.destroy()

    def test_initial_fit_resize_and_label_toggle(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            app = SmartDistrict2DViewerApp(root, self.network)
            self.assertEqual(app.camera.zoom, 1.0)
            self.assertFalse(app._user_adjusted_view)

            # Unadjusted resize keeps full-network fit (zoom=1.0)
            class _Evt:
                width = 1100
                height = 600
            app._on_canvas_resize(_Evt())
            self.assertEqual(app.camera.zoom, 1.0)

            # Manual zoom marks view adjusted and preserves zoom on resize
            app._zoom_step(2.0)
            self.assertTrue(app._user_adjusted_view)
            self.assertAlmostEqual(app.camera.zoom, 2.0, places=3)
            app._on_canvas_resize(_Evt())
            self.assertAlmostEqual(app.camera.zoom, 2.0, places=3)

            # Fit Network resets zoom to 1.0
            app.fit_network()
            self.assertFalse(app._user_adjusted_view)
            self.assertEqual(app.camera.zoom, 1.0)

            # Label toggle hides static_label items
            self.assertGreater(len(app.canvas.find_withtag("static_label")), 0)
            app.labels_var.set(False)
            app._on_layer_toggle()
            self.assertEqual(len(app.canvas.find_withtag("static_label")), 0)
        finally:
            root.destroy()

    def test_navigation_transforms_and_coalesces_canvas_redraws(self) -> None:
        from types import SimpleNamespace

        root = tk.Tk()
        root.withdraw()
        try:
            app = SmartDistrict2DViewerApp(root, self.network)
            root.update_idletasks()
            canvas = app.canvas

            def canvas_signature() -> str:
                postscript = canvas.postscript(
                    colormode="color",
                    width=max(1, canvas.winfo_width()),
                    height=max(1, canvas.winfo_height()),
                )
                postscript = "\n".join(
                    line for line in postscript.splitlines() if not line.startswith("%%CreationDate:")
                )
                return hashlib.sha256(postscript.encode("utf-8")).hexdigest()

            def wait_for_settled_redraw() -> None:
                root.after(app._view_redraw_delay_ms + 40, root.quit)
                root.mainloop()

            draws = {"static": 0, "dynamic": 0}
            draw_static = app.renderer.draw_static_scene
            render_dynamic = app.renderer.render_dynamic_frame

            def counted_static() -> None:
                draws["static"] += 1
                draw_static()

            def counted_dynamic(snapshot: object) -> None:
                draws["dynamic"] += 1
                render_dynamic(snapshot)

            app.renderer.draw_static_scene = counted_static  # type: ignore[method-assign]
            app.renderer.render_dynamic_frame = counted_dynamic  # type: ignore[method-assign]
            fit_signature = canvas_signature()

            # Recreate the legacy shared screen-label tag ordering in memory;
            # separating the screen-fixed legend must not alter the rendered pixels.
            legend_items = canvas.find_withtag("urban_legend")
            for item in legend_items:
                canvas.dtag(item, "screen_ui")
                canvas.addtag_withtag("static_label", item)
            canvas.tag_raise("static_label")
            canvas.tag_raise("dynamic")
            self.assertEqual(fit_signature, canvas_signature())
            for item in legend_items:
                canvas.dtag(item, "static_label")
                canvas.addtag_withtag("screen_ui", item)
            canvas.tag_raise("static_label")
            canvas.tag_raise("screen_ui")

            draw_static()
            self.assertEqual(fit_signature, canvas_signature())
            initial_items = len(canvas.find_all())
            transforms = []
            transform_world_layers = app.renderer.transform_world_layers

            def counted_transform(*args, **kwargs):
                transforms.append((args, kwargs))
                transform_world_layers(*args, **kwargs)

            app.renderer.transform_world_layers = counted_transform  # type: ignore[method-assign]

            # Drag through all four directions. Pure translation keeps existing
            # Canvas item IDs and positions aligned with the updated camera.
            app._on_drag_start(SimpleNamespace(x=600.0, y=340.0))
            for dx, dy in ((24, 0), (-42, 0), (0, 30), (0, -52), (23, 19), (-17, 3)):
                app._on_drag_move(SimpleNamespace(x=600.0 + dx, y=340.0 + dy))
            self.assertEqual(len(transforms), 0)
            self.assertIsNotNone(app._camera_transform_job)
            app._on_drag_end(SimpleNamespace())
            self.assertIsNone(app._camera_transform_job)
            self.assertEqual(app._camera_transform_state, app._camera_view_state())
            self.assertEqual(len(transforms), 1)
            self.assertEqual(draws["static"], 0)
            self.assertEqual(len(canvas.find_all()), initial_items)
            panned_signature = canvas_signature()
            draw_static()
            self.assertEqual(panned_signature, canvas_signature())
            for _ in range(30):
                app._pan_step(3.25, -1.75)
                app._pan_step(-3.25, 1.75)
            self.assertEqual(panned_signature, canvas_signature())

            # Repeated wheel zooms queue one settled full redraw, not one per event.
            prezoom_signature = canvas_signature()
            transforms.clear()
            for index in range(12):
                app._zoom_at(1.18 if index % 2 == 0 else 1.0 / 1.18, 520.0, 315.0)
            for _ in range(25):
                app._zoom_at(1.18, 520.0, 315.0)
                app._zoom_at(1.0 / 1.18, 520.0, 315.0)
            self.assertAlmostEqual(app.camera.zoom, 1.0, places=12)
            self.assertEqual(draws["static"], 0)
            self.assertEqual(len(canvas.find_all()), initial_items)
            self.assertIsNotNone(app._view_redraw_job)
            self.assertIsNotNone(app._camera_transform_job)
            self.assertEqual(len(transforms), 0)
            app._cancel_camera_transform()
            app._flush_camera_transform()
            self.assertEqual(len(transforms), 0)
            self.assertEqual(app._camera_transform_state, app._camera_view_state())

            # A non-identity zoom burst still produces exactly one preview transform.
            for _ in range(3):
                app._zoom_at(1.18, 520.0, 315.0)
            self.assertEqual(len(transforms), 0)
            app._cancel_camera_transform()
            app._flush_camera_transform()
            self.assertEqual(len(transforms), 1)
            for _ in range(3):
                app._zoom_at(1.0 / 1.18, 520.0, 315.0)
            app._cancel_camera_transform()
            app._flush_camera_transform()
            self.assertEqual(len(transforms), 2)
            wait_for_settled_redraw()
            self.assertEqual(draws["static"], 1)
            self.assertIsNone(app._view_redraw_job)
            self.assertEqual(len(canvas.find_all()), initial_items)
            settled_zoom_signature = canvas_signature()
            self.assertEqual(prezoom_signature, settled_zoom_signature)
            draw_static()
            self.assertEqual(settled_zoom_signature, canvas_signature())

            # Repeated Configure events are coalesced too; the map legend remains
            # screen-fixed while world items transform to the resized camera.
            for index in range(8):
                app._on_canvas_resize(SimpleNamespace(width=1140 + index * 7, height=690 + index * 3))
            self.assertEqual(draws["static"], 1)
            self.assertEqual(len(canvas.find_all()), initial_items)
            self.assertIsNotNone(app._view_redraw_job)
            self.assertIsNotNone(app._camera_transform_job)
            self.assertEqual(len(transforms), 2)
            app._cancel_camera_transform()
            app._flush_camera_transform()
            self.assertEqual(len(transforms), 3)
            wait_for_settled_redraw()
            self.assertEqual(draws["static"], 2)
            self.assertIsNone(app._view_redraw_job)
            self.assertEqual(len(canvas.find_all()), initial_items)
            self.assertEqual(app._camera_transform_state, app._camera_view_state())
            resized_signature = canvas_signature()
            draw_static()
            self.assertEqual(resized_signature, canvas_signature())

            # Static layer changes do not recreate an idle dynamic snapshot.
            app._last_snapshot = object()  # sentinel: this must not be rendered on a layer-only redraw
            app.env_var.set(False)
            app._on_layer_toggle()
            self.assertEqual(draws["static"], 3)
            self.assertEqual(draws["dynamic"], 0)
            app._last_snapshot = None
            app.env_var.set(True)
            app._on_layer_toggle()
            self.assertEqual(draws["static"], 4)
            self.assertEqual(len(canvas.find_all()), initial_items)

            # Fit-to-network restores the exact initial vector scene and camera.
            app._pan_step(35.0, -24.0)
            app._zoom_step(1.6)
            app.fit_network()
            self.assertEqual(draws["static"], 5)
            self.assertEqual(app.camera.zoom, 1.0)
            self.assertEqual(app.camera.pan_x, 0.0)
            self.assertEqual(app.camera.pan_y, 0.0)
            self.assertEqual(len(canvas.find_all()), initial_items)
            settled_fit_signature = canvas_signature()
            draw_static()
            self.assertEqual(settled_fit_signature, canvas_signature())
        finally:
            root.destroy()

    def test_pause_resume_speed_and_live_runner_cleanup(self) -> None:
        ctrl = SumoLiveController(scenario="S3", seed=42, end_s=30, speed_label="10x")
        ctrl.set_speed_label("1x")
        self.assertEqual(ctrl._step_delay_s, SPEED_STEP_DELAYS_S["1x"])
        ctrl.pause()
        self.assertTrue(ctrl.is_paused)
        ctrl.resume()
        self.assertFalse(ctrl.is_paused)

        # Short live SUMO run (end_s=5) + verify cleanup
        ctrl.set_speed_label("10x")
        ctrl.end_s = 5
        ctrl.start()
        cleanup = ctrl.stop(join_timeout_s=12.0)
        # Either finished naturally or stopped cleanly, process must be terminated
        if cleanup is not None:
            self.assertTrue(cleanup.terminated_verified)
            self.assertIsNotNone(cleanup.returncode)

    def test_forced_connection_loss_fails_closed_and_cleans_up(self) -> None:
        import sumo_live_worker as slw

        ctrl = SumoLiveController(scenario="S3", seed=42, end_s=20, speed_label="10x")

        def _failing_runner(*_args, **_kwargs):
            err = RuntimeError("Simulated FatalTraCIError")
            setattr(
                err,
                "cleanup_result",
                slw.CleanupResult(
                    pid=99999,
                    returncode=1,
                    terminated_verified=True,
                    used_terminate=True,
                    used_kill=False,
                    close_attempted=True,
                    close_error="socket closed",
                    cleanup_elapsed_s=0.01,
                    cleanup_error=None,
                ),
            )
            raise err

        orig = slw.run_supervised_sumo
        slw.run_supervised_sumo = _failing_runner
        try:
            ctrl._worker_main()
        finally:
            slw.run_supervised_sumo = orig

        snap = ctrl.get_latest_snapshot()
        self.assertIsNotNone(snap)
        assert snap is not None
        self.assertTrue(snap.finished)
        self.assertEqual(snap.j14_fsm_state, "FAULT_HALTED")
        self.assertIn("Simulated FatalTraCIError", snap.error_msg or "")
        self.assertIsNotNone(ctrl.last_cleanup)
        assert ctrl.last_cleanup is not None
        self.assertTrue(ctrl.last_cleanup.terminated_verified)

    def test_network_profiles_hashes_and_labels(self) -> None:
        from network_profiles import DEFAULT_PROFILE_ID, NETWORK_PROFILES, get_network_profile, verify_profile_hashes

        self.assertEqual(DEFAULT_PROFILE_ID, "j2_accepted_v5")
        self.assertEqual(
            set(NETWORK_PROFILES.keys()),
            {"j2_accepted_v5", "e3_e4j_baseline", "j2_r14_scurve_isolated"},
        )
        r14 = get_network_profile("j2_r14_scurve_isolated")
        self.assertTrue(r14.is_isolated)
        self.assertFalse(r14.is_default)
        self.assertIn("Isolated / Unpromoted", r14.label)

        for pid, prof in NETWORK_PROFILES.items():
            h = verify_profile_hashes(prof)
            self.assertTrue(h["net_match"], f"Net SHA256 mismatch for {pid}: {h}")
            self.assertTrue(h["stops_match"], f"Stops SHA256 mismatch for {pid}: {h}")

    def test_build_sumo_command_profiles_detectors_and_xml_outputs(self) -> None:
        import tempfile
        import xml.etree.ElementTree as ET
        from sumo_live_worker import build_sumo_command

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # Default j2_accepted_v5
            rd_j2 = tdir / "run_j2"
            cmd_j2 = build_sumo_command(scenario="S1", seed=42, end_s=10, profile_id="j2_accepted_v5", run_dir=rd_j2)
            self.assertIn("--summary-output", cmd_j2)
            self.assertIn("--tripinfo-output", cmd_j2)
            self.assertIn("--stop-output", cmd_j2)
            self.assertIn("--collision-output", cmd_j2)
            self.assertNotIn("--fcd-output", cmd_j2)
            det_root = ET.parse(rd_j2 / "j2_detectors.add.xml").getroot()
            app = next(d for d in det_root.findall("laneAreaDetector") if d.get("id") == "det_J2_app_R14")
            self.assertEqual((app.get("pos"), app.get("endPos")), ("387.40", "432.40"))
            self.assertTrue((rd_j2 / "j5_j10_detectors.add.xml").exists())

            # Isolated R14 S-curve
            rd_r14 = tdir / "run_r14"
            cmd_r14 = build_sumo_command(
                scenario="S1", seed=42, end_s=10, profile_id="j2_r14_scurve_isolated", run_dir=rd_r14, capture_fcd=True
            )
            self.assertIn("--fcd-output", cmd_r14)
            det_r14 = ET.parse(rd_r14 / "j2_detectors.add.xml").getroot()
            app_r14 = next(d for d in det_r14.findall("laneAreaDetector") if d.get("id") == "det_J2_app_R14")
            self.assertEqual((app_r14.get("pos"), app_r14.get("endPos")), ("391.51", "436.51"))

            # E3/E4-J baseline (no J2 or J5/J10 detectors)
            rd_e4j = tdir / "run_e4j"
            build_sumo_command(scenario="S1", seed=42, end_s=10, profile_id="e3_e4j_baseline", run_dir=rd_e4j)
            self.assertTrue((rd_e4j / "j14_detectors.add.xml").exists())
            self.assertFalse((rd_e4j / "j2_detectors.add.xml").exists())
            self.assertFalse((rd_e4j / "j5_j10_detectors.add.xml").exists())

    def test_extract_live_snapshot_metrics_and_supervisors(self) -> None:
        from types import SimpleNamespace
        from network_profiles import get_network_profile
        from sumo_live_worker import _SimCounters

        class _FakeVeh:
            def getIDList(self):
                return ["car_1", "car_2", "B1_1", "B3_1"]

            def getTypeID(self, vid):
                return "smart_bus" if vid.startswith("B") else "private_car"

            def getPosition(self, _vid):
                return (500.0, 500.0)

            def getAngle(self, _vid):
                return 90.0

            def getSpeed(self, vid):
                return {"car_1": 10.0, "car_2": 6.0, "B1_1": 8.0, "B3_1": 0.0}[vid]

            def getWaitingTime(self, vid):
                return {"car_1": 2.0, "car_2": 6.0, "B1_1": 0.0, "B3_1": 4.0}[vid]

        class _FakeTL:
            def getRedYellowGreenState(self, _tid):
                return "GGrr"

            def getPhase(self, _tid):
                return 0

        class _FakeSim:
            def getDepartedNumber(self):
                return 4

            def getArrivedNumber(self):
                return 1

            def getStartingTeleportNumber(self):
                return 0

            def getCollidingVehiclesNumber(self):
                return 2

        conn = SimpleNamespace(vehicle=_FakeVeh(), trafficlight=_FakeTL(), simulation=_FakeSim())
        j14_sup = SimpleNamespace(stats={"holds_triggered": 2, "unsafe_release_attempts_blocked": 1})
        j14_snap = SimpleNamespace(fsm_state="S2_NOMINAL_ALLRED", t_hold=1, release_cmd=False, fault_flag="NONE")
        j2_sup = SimpleNamespace(summary=lambda: {"fsm_state": "S1_BUS_APPROACH", "clean_releases": 5, "holds_triggered": 1, "unsafe_releases": 0})
        j5j10_sup = SimpleNamespace(summary=lambda: {"J5": {"extensions": 3, "skipped_transitions": 0}, "J10": {"extensions": 2, "skipped_transitions": 0}})

        snap = extract_live_snapshot(
            12.0,
            conn,
            j14_snap,
            j14_sup=j14_sup,
            j2_sup=j2_sup,
            j5j10_sup=j5j10_sup,
            counters=_SimCounters(),
            profile=get_network_profile("j2_accepted_v5"),
        )
        self.assertEqual(snap.inserted_total, 4)
        self.assertEqual(snap.arrived_total, 1)
        self.assertEqual(snap.collisions_total, 1)
        self.assertEqual(snap.teleports_total, 0)
        self.assertAlmostEqual(snap.car_mean_speed_mps or 0.0, 8.0, places=2)
        self.assertAlmostEqual(snap.car_mean_wait_s or 0.0, 4.0, places=2)
        self.assertEqual(snap.bus_line_status["B1"], (1, 8.0))
        self.assertEqual(snap.bus_line_status["B2"], (0, None))
        self.assertEqual(snap.bus_line_status["B3"], (1, 0.0))
        self.assertEqual(snap.j2_fsm_state, "S1_BUS_APPROACH")
        self.assertEqual(snap.j2_clean_releases, 5)
        self.assertEqual(snap.j14_holds_triggered, 2)
        self.assertEqual(snap.j14_unsafe_blocked, 1)
        self.assertIn("Adaptive (ext=3", snap.j5_mode)
        self.assertIn("J2", snap.tls_states)

    def test_live_default_j2_profile_emits_xml_and_cleans_up(self) -> None:
        import tempfile
        import time

        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp) / "live_j2"
            ctrl = SumoLiveController(profile_id="j2_accepted_v5", scenario="S1", seed=42, end_s=5, speed_label="10x", run_dir=rdir)
            ctrl.start()
            deadline = time.perf_counter() + 35.0
            while ctrl.is_running and time.perf_counter() < deadline:
                time.sleep(0.05)
            cleanup = ctrl.stop(join_timeout_s=10.0)
            self.assertIsNotNone(cleanup)
            assert cleanup is not None
            self.assertTrue(cleanup.terminated_verified)
            snap = ctrl.get_latest_snapshot()
            self.assertIsNotNone(snap, f"log={ (rdir / 'sumo.log').read_text(encoding='utf-8', errors='replace') if (rdir / 'sumo.log').exists() else 'no log' }")
            assert snap is not None
            self.assertIsNone(snap.error_msg, snap.error_msg)
            self.assertEqual(snap.profile_id, "j2_accepted_v5")
            self.assertNotEqual(snap.j2_fsm_state, "N/A")
            self.assertIn("Adaptive", snap.j5_mode)
            self.assertTrue((rdir / "summary.xml").exists())
            self.assertTrue((rdir / "tripinfo.xml").exists())
            self.assertTrue((rdir / "stopinfo.xml").exists())
            self.assertTrue((rdir / "collisions.xml").exists())
            self.assertTrue((rdir / "sumo.log").exists())
            self.assertFalse((rdir / "fcd.xml").exists())

    def test_urban_environment_and_distinct_bus_liveries(self) -> None:
        from sumo_network_renderer import BUS_LINE_STYLES
        from sumo_urban_env import _RoadClearanceIndex, build_urban_environment

        # B1, B2, B3 have distinct colors
        fills = [BUS_LINE_STYLES[k][0] for k in ("B1", "B2", "B3")]
        self.assertEqual(len(set(fills)), 3)

        env = build_urban_environment(self.network)
        self.assertGreater(len(env.buildings), 10)
        self.assertGreater(len(env.parcels), 0)
        self.assertGreater(len(env.local_streets), 0)
        self.assertGreater(len(env.driveways), 0)
        self.assertGreater(len(env.trees), 10)

        idx = _RoadClearanceIndex(self.network)
        for b in env.buildings:
            self.assertTrue(idx.is_box_clear(b.cx, b.cy, b.w * 0.5, b.h * 0.5, margin_m=9.5))
        for st in env.local_streets:
            self.assertTrue(idx.is_segment_clear(st.pts[0][0], st.pts[0][1], st.pts[1][0], st.pts[1][1], clearance_m=7.5))
        for tr in env.trees:
            self.assertTrue(idx.is_point_clear(tr.wx, tr.wy, clearance_m=6.5))

        root = tk.Tk()
        root.withdraw()
        try:
            app = SmartDistrict2DViewerApp(root, self.network)
            self.assertGreater(len(app.canvas.find_withtag("urban_env")), 0)
            app.env_var.set(False)
            app._on_layer_toggle()
            self.assertEqual(len(app.canvas.find_withtag("urban_env")), 0)
        finally:
            root.destroy()

    def test_visual_urban_connections_are_explicit_and_non_routable(self) -> None:
        from sumo_urban_env import _RoadClearanceIndex, _closest_point_on_polyline, build_urban_environment

        env = build_urban_environment(self.network)
        self.assertGreater(len(env.connections), 0)
        street_ids = {street.street_id for street in env.local_streets}
        host_edges = {edge.edge_id: edge for edge in self.network.normal_edges}
        connected_streets = {connection.street_id for connection in env.connections}
        self.assertEqual(connected_streets, street_ids)
        clearance = _RoadClearanceIndex(self.network)

        for connection in env.connections:
            self.assertTrue(connection.visual_only)
            self.assertIn(connection.street_id, street_ids)
            self.assertIn(connection.host_edge_id, host_edges)
            edge = host_edges[connection.host_edge_id]
            self.assertLessEqual(
                min(_closest_point_on_polyline(connection.sumo_wx, connection.sumo_wy, lane.shape)[2] for lane in edge.lanes),
                0.5,
            )
            street = next(s for s in env.local_streets if s.street_id == connection.street_id)
            self.assertIn((connection.street_wx, connection.street_wy), (street.pts[0], street.pts[-1]))
            host_road_ids = frozenset(
                e.edge_id for e in self.network.normal_edges
                if e.logical_road_id == edge.logical_road_id
            )
            self.assertTrue(
                clearance.is_segment_clear(
                    connection.street_wx,
                    connection.street_wy,
                    connection.sumo_wx,
                    connection.sumo_wy,
                    clearance_m=1.0,
                    ignore_edge_ids=host_road_ids,
                )
            )

        self.assertTrue(env.buildings)
        self.assertTrue(env.driveways)
        for driveway in env.driveways:
            self.assertIn(driveway.street_id, street_ids)
            self.assertGreaterEqual(driveway.building_index, 0)
            self.assertLess(driveway.building_index, len(env.buildings))
            building = env.buildings[driveway.building_index]
            self.assertEqual((driveway.x0, driveway.y0), (building.entrance_wx, building.entrance_wy))
            street = next(s for s in env.local_streets if s.street_id == driveway.street_id)
            self.assertLessEqual(
                min(_closest_point_on_polyline(driveway.x1, driveway.y1, street.pts[i : i + 2])[2] for i in range(len(street.pts) - 1)),
                0.5,
            )

    def test_accepted_j2_profile_gets_its_own_visual_frontage_overlay(self) -> None:
        from network_profiles import get_network_profile
        from sumo_network_parser import parse_smart_district_network
        from sumo_urban_env import build_urban_environment

        profile = get_network_profile("j2_accepted_v5")
        network = parse_smart_district_network(profile.net_xml, profile.stops_xml)
        env = build_urban_environment(network)
        edge_ids = {edge.edge_id for edge in network.normal_edges}
        self.assertTrue(env.connections)
        self.assertEqual({c.street_id for c in env.connections}, {s.street_id for s in env.local_streets})
        self.assertTrue(all(c.host_edge_id in edge_ids and c.visual_only for c in env.connections))

    def test_accepted_j2_geometry_matches_exact_baseline_and_is_deterministic(self) -> None:
        from network_profiles import get_network_profile
        from sumo_network_parser import parse_smart_district_network
        from sumo_urban_env import build_urban_environment

        profile = get_network_profile("j2_accepted_v5")
        network = parse_smart_district_network(profile.net_xml, profile.stops_xml)
        first = build_urban_environment(network)
        second = build_urban_environment(network)
        first_repr = repr(first)
        second_repr = repr(second)

        self.assertEqual(first_repr, second_repr)
        self.assertEqual(
            (
                len(first.parcels),
                len(first.local_streets),
                len(first.connections),
                len(first.driveways),
                len(first.buildings),
                len(first.trees),
            ),
            (150, 29, 29, 171, 284, 1482),
        )
        self.assertEqual(
            hashlib.sha256(first_repr.encode("utf-8")).hexdigest(),
            "66e3fc49532eca3c129a4d44c730707afc638af013ce09013342e4745fe51bc0",
        )

    def test_road_clearance_spatial_index_matches_linear_reference(self) -> None:
        from sumo_urban_env import _RoadClearanceIndex, _point_to_seg_dist_sq

        idx = _RoadClearanceIndex(self.network)

        def point_clear_linear(px: float, py: float, clearance_m: float) -> bool:
            for rcx, rcy, rr in idx._rb_pts:
                if (px - rcx) ** 2 + (py - rcy) ** 2 < (rr + 4.0) ** 2:
                    return False
            for sx, sy in idx._stop_pts:
                if (px - sx) ** 2 + (py - sy) ** 2 < 12.0 ** 2:
                    return False
            for _edge, ax, ay, bx, by, hw in idx._segs:
                if _point_to_seg_dist_sq(px, py, ax, ay, bx, by) < (hw + clearance_m) ** 2:
                    return False
            return True

        def box_clear_linear(cx: float, cy: float, half_w: float, half_h: float, margin_m: float) -> bool:
            for rcx, rcy, rr in idx._rb_pts:
                if (cx - rcx) ** 2 + (cy - rcy) ** 2 < (rr + math.hypot(half_w, half_h)) ** 2:
                    return False
            for jx, jy in idx._junc_pts:
                if (cx - jx) ** 2 + (cy - jy) ** 2 < (16.0 + math.hypot(half_w, half_h)) ** 2:
                    return False
            for sx, sy in idx._stop_pts:
                if (cx - sx) ** 2 + (cy - sy) ** 2 < (14.0 + math.hypot(half_w, half_h)) ** 2:
                    return False
            samples = (
                (cx, cy),
                (cx - half_w, cy - half_h),
                (cx + half_w, cy - half_h),
                (cx - half_w, cy + half_h),
                (cx + half_w, cy + half_h),
            )
            for px, py in samples:
                for _edge, ax, ay, bx, by, hw in idx._segs:
                    if _point_to_seg_dist_sq(px, py, ax, ay, bx, by) < (hw + margin_m) ** 2:
                        return False
            for _edge, ax, ay, bx, by, hw in idx._segs:
                if _point_to_seg_dist_sq(cx, cy, ax, ay, bx, by) < (hw + max(half_w, half_h) + 6.0) ** 2:
                    return False
            return True

        def segment_clear_linear(
            x0: float, y0: float, x1: float, y1: float, clearance_m: float, ignore: frozenset[str]
        ) -> bool:
            steps = max(4, int(math.hypot(x1 - x0, y1 - y0) / 14.0))
            for k in range(steps + 1):
                t = k / steps
                px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                for edge, ax, ay, bx, by, hw in idx._segs:
                    if edge in ignore:
                        continue
                    if _point_to_seg_dist_sq(px, py, ax, ay, bx, by) < (hw + clearance_m) ** 2:
                        return False
                if any((px - rx) ** 2 + (py - ry) ** 2 < radius ** 2 for rx, ry, radius in idx._rb_pts):
                    return False
                if any((px - jx) ** 2 + (py - jy) ** 2 < 12.0 ** 2 for jx, jy in idx._junc_pts):
                    return False
                if any((px - sx) ** 2 + (py - sy) ** 2 < 12.0 ** 2 for sx, sy in idx._stop_pts):
                    return False
            return True

        probes = []
        for junction in self.network.junctions:
            probes.append((junction.wx + 7.0, junction.wy - 11.0))
        for stop in self.network.bus_stops:
            probes.append((stop.wx + 5.0, stop.wy + 9.0))
        for x, y in probes:
            for clearance in (-8.0, -4.0, 0.0, 6.5, 9.5, 22.0):
                self.assertEqual(idx.is_point_clear(x, y, clearance), point_clear_linear(x, y, clearance))
            for half_w, half_h, margin in ((11.0, 8.0, -8.0), (11.0, 8.0, 9.5), (22.0, 15.0, 14.0)):
                self.assertEqual(
                    idx.is_box_clear(x, y, half_w, half_h, margin),
                    box_clear_linear(x, y, half_w, half_h, margin),
                )
            x1, y1 = x + 83.0, y - 47.0
            for clearance in (-8.0, 1.0, 7.5, 14.0):
                self.assertEqual(
                    idx.is_segment_clear(x, y, x1, y1, clearance),
                    segment_clear_linear(x, y, x1, y1, clearance, frozenset()),
                )

    def test_accepted_j2_layout_clearances_and_driveway_relationships(self) -> None:
        from network_profiles import get_network_profile
        from sumo_network_parser import parse_smart_district_network
        from sumo_urban_env import _RoadClearanceIndex, _closest_point_on_polyline, build_urban_environment

        profile = get_network_profile("j2_accepted_v5")
        network = parse_smart_district_network(profile.net_xml, profile.stops_xml)
        env = build_urban_environment(network)
        clearance = _RoadClearanceIndex(network)
        streets = {street.street_id: street for street in env.local_streets}
        normal_edges = {edge.edge_id: edge for edge in network.normal_edges}

        for building in env.buildings:
            self.assertTrue(clearance.is_box_clear(building.cx, building.cy, building.w * 0.5, building.h * 0.5, 9.5))
        for street in env.local_streets:
            self.assertTrue(clearance.is_segment_clear(*street.pts[0], *street.pts[-1], clearance_m=7.5))
        for tree in env.trees:
            self.assertTrue(clearance.is_point_clear(tree.wx, tree.wy, clearance_m=6.5))

        for connection in env.connections:
            self.assertTrue(connection.visual_only)
            self.assertIn(connection.host_edge_id, normal_edges)
            self.assertIn(connection.street_id, streets)
            self.assertLessEqual(
                min(_closest_point_on_polyline(connection.sumo_wx, connection.sumo_wy, lane.shape)[2]
                    for lane in normal_edges[connection.host_edge_id].lanes),
                0.5,
            )
            self.assertFalse(any(math.hypot(connection.sumo_wx - j.wx, connection.sumo_wy - j.wy) < 32.0
                                 for j in network.junctions))
            self.assertFalse(any(math.hypot(connection.sumo_wx - stop.wx, connection.sumo_wy - stop.wy) < 22.0
                                 for stop in network.bus_stops))
            self.assertFalse(any(math.hypot(connection.sumo_wx - rb.center_wx, connection.sumo_wy - rb.center_wy) < rb.radius_m + 25.0
                                 for rb in network.roundabouts))

        for driveway in env.driveways:
            self.assertIn(driveway.street_id, streets)
            self.assertGreaterEqual(driveway.building_index, 0)
            self.assertLess(driveway.building_index, len(env.buildings))
            building = env.buildings[driveway.building_index]
            self.assertEqual((driveway.x0, driveway.y0), (building.entrance_wx, building.entrance_wy))
            street = streets[driveway.street_id]
            self.assertLessEqual(
                min(_closest_point_on_polyline(driveway.x1, driveway.y1, street.pts[i:i + 2])[2]
                    for i in range(len(street.pts) - 1)),
                0.5,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
