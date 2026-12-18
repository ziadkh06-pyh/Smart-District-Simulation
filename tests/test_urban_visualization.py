"""Focused tests for Urban Visualization V1."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from models import validate_runtime_config
from simulation.engine import run_simulation
from visualization.urban_model import (
    BUS_HALF_LENGTH,
    CAR_HALF_LENGTH,
    DIVIDER_HALF_WIDTH,
    BusTrackInterpolator,
    QueueTrackInterpolator,
    UrbanCorridorModel,
    ViewportTransform,
    VisualTrafficController,
    build_urban_simulation_inputs,
    evaluate_signal_phase,
    expand_bidirectional_signals,
    load_scenario_defaults,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROFILE_DIR = PROJECT_ROOT / "data" / "assumption_profile"


class TestUrbanVisualization(unittest.TestCase):
    def setUp(self) -> None:
        self.base_route = json.loads((PROFILE_DIR / "route_data.json").read_text(encoding="utf-8"))

    def test_20_stops_use_actual_cumulative_segment_distances(self) -> None:
        # Build a deliberately non-uniform 19-segment route summing to 10.0 km
        route = copy.deepcopy(self.base_route)
        non_uniform = [0.25, 0.75, 0.40, 0.60, 0.50] * 3 + [0.30, 0.70, 0.50, 1.00]
        self.assertEqual(len(non_uniform), 19)
        self.assertAlmostEqual(sum(non_uniform), 10.0, places=6)
        for seg, d in zip(route["segments"], non_uniform, strict=True):
            seg["distance_km"] = d

        corridor = UrbanCorridorModel(route)
        self.assertEqual(len(corridor.stops), 20)
        self.assertEqual(corridor.stops[0].stop_id, "ST01")
        self.assertEqual(corridor.stops[-1].stop_id, "ST20")

        expected_cum = 0.0
        for idx, stop in enumerate(corridor.stops):
            self.assertAlmostEqual(stop.distance_km, expected_cum, places=6)
            self.assertAlmostEqual(stop.world_x, corridor.distance_to_world_x(expected_cum), places=6)
            if idx < 19:
                expected_cum += non_uniform[idx]

        # Verify segment 0 (0.25 km) and segment 1 (0.75 km) are NOT uniform
        gap0 = corridor.stops[1].world_x - corridor.stops[0].world_x
        gap1 = corridor.stops[2].world_x - corridor.stops[1].world_x
        self.assertAlmostEqual(gap1 / gap0, 3.0, places=6)

    def test_two_directions_two_lanes_per_direction_and_central_divider(self) -> None:
        corridor = UrbanCorridorModel(self.base_route)
        out_inner = corridor.lane_y("outbound", "inner")
        out_outer = corridor.lane_y("outbound", "outer")
        in_inner = corridor.lane_y("inbound", "inner")
        in_outer = corridor.lane_y("inbound", "outer")

        # Outbound is on positive Y side, inbound on negative Y side, separated by divider
        self.assertGreater(out_inner, DIVIDER_HALF_WIDTH)
        self.assertGreater(out_outer, out_inner)
        self.assertLess(in_inner, -DIVIDER_HALF_WIDTH)
        self.assertLess(in_outer, in_inner)
        self.assertAlmostEqual(out_inner, -in_inner)
        self.assertAlmostEqual(out_outer, -in_outer)

    def test_signals_expand_bidirectionally_and_sync_with_engine_phase(self) -> None:
        expanded = expand_bidirectional_signals(self.base_route["signals"])
        self.assertEqual(len(expanded), 8)
        self.assertEqual(
            sorted(s["segment_index"] for s in expanded if s["direction"] == "outbound"),
            [3, 7, 11, 15],
        )
        self.assertEqual(
            sorted(s["segment_index"] for s in expanded if s["direction"] == "inbound"),
            [3, 7, 11, 15],
        )

        corridor = UrbanCorridorModel(self.base_route)
        self.assertEqual([inter.segment_index for inter in corridor.intersections], [3, 7, 11, 15])
        for inter in corridor.intersections:
            self.assertLess(inter.outbound_stop_line_x, inter.world_x)
            self.assertGreater(inter.inbound_stop_line_x, inter.world_x)

        # Phase formula check matching simulation/engine.py
        self.assertEqual(evaluate_signal_phase(0.10, 0, "outbound", 1.5, 0.5, phase_controlled=True), "green")
        self.assertEqual(evaluate_signal_phase(0.68, 0, "outbound", 1.5, 0.5, phase_controlled=True), "amber")
        self.assertEqual(evaluate_signal_phase(1.00, 0, "outbound", 1.5, 0.5, phase_controlled=True), "red")
        self.assertEqual(evaluate_signal_phase(0.10, 0, "outbound", 1.5, 0.5, phase_controlled=False), "average_delay")

    def test_bus_movement_signal_wait_dwell_layover_and_queues(self) -> None:
        config, route_data, ui_meta = build_urban_simulation_inputs("S0", use_phase_signals=True)
        output = run_simulation(config, route_data, "S0", "test_urban_v1", 142)

        corridor = UrbanCorridorModel(route_data)
        interp = BusTrackInterpolator(output, corridor, phase_controlled=True)
        q_interp = QueueTrackInterpolator(output)

        # 1. Signal wait stops precisely at stop line (front bumper on stop line)
        for direction in ("outbound", "inbound"):
            tr = next(
                t
                for t in output["segment_traversals"]
                if t["direction"] == direction and float(t["signal_delay_min"]) > 0.05
            )
            seg_idx = int(tr["segment_index"])
            bus_id = tr["bus_id"]
            inter = corridor.intersection_by_segment[seg_idx]
            sig_arr = float(tr["entry_time_min"]) + float(tr["travel_time_min"]) * 0.5
            sig_rel = sig_arr + float(tr["signal_delay_min"])

            s_wait = {b.bus_id: b for b in interp.state_at(sig_arr + float(tr["signal_delay_min"]) * 0.5)}[bus_id]
            self.assertTrue(s_wait.waiting_at_signal)
            self.assertEqual(s_wait.status, "in_transit")
            if direction == "outbound":
                self.assertAlmostEqual(s_wait.world_x + BUS_HALF_LENGTH, inter.outbound_stop_line_x, places=4)
            else:
                self.assertAlmostEqual(s_wait.world_x - BUS_HALF_LENGTH, inter.inbound_stop_line_x, places=4)

            s_after = {b.bus_id: b for b in interp.state_at(sig_rel + 0.02)}[bus_id]
            self.assertFalse(s_after.waiting_at_signal)
            if direction == "outbound":
                self.assertGreater(s_after.world_x, s_wait.world_x)
            else:
                self.assertLess(s_after.world_x, s_wait.world_x)

        # 2. Intermediate stop dwell is distinguished from signal waiting
        dwell_snap = next(
            p for p in output["positions"]
            if p["status"] == "dwelling" and p["current_stop_id"] not in (None, "ST01", "ST20")
        )
        s_dwell = {b.bus_id: b for b in interp.state_at(float(dwell_snap["time_min"]))}[dwell_snap["bus_id"]]
        self.assertEqual(s_dwell.status, "dwelling")
        self.assertEqual(s_dwell.current_stop_id, dwell_snap["current_stop_id"])
        self.assertFalse(s_dwell.waiting_at_signal)

        # 3. Terminal layover preserved
        layover_snap = next(p for p in output["positions"] if p["status"] == "layover")
        s_lay = {b.bus_id: b for b in interp.state_at(float(layover_snap["time_min"]))}[layover_snap["bus_id"]]
        self.assertEqual(s_lay.status, "layover")
        self.assertIn(s_lay.current_stop_id, ("ST01", "ST20"))

        # 4. Queue lookup returns valid stop counts
        q_at_30 = q_interp.queues_at(30.0)
        self.assertIn("ST01", q_at_30)
        self.assertIn("ST20", q_at_30)
        self.assertIsInstance(q_at_30["ST01"][0], int)

    def test_visual_cars_queue_smoothly_and_never_cross_red_signals(self) -> None:
        corridor = UrbanCorridorModel(self.base_route)
        traffic = VisualTrafficController(
            corridor,
            traffic_volume=600.0,
            dedicated_bus_lane=False,
            phase_controlled=True,
        )
        self.assertGreater(len(traffic.cars), 0)
        self.assertTrue(all(c.is_decorative for c in traffic.cars))

        # Step through 3.0 simulated minutes in small increments and check no car crosses a red stop line
        prev_x = {c.car_id: c.world_x for c in traffic.cars}
        saw_red_wait = False
        for step in range(1, 91):
            t = step * 0.03
            cars = traffic.update(t, [])
            for car in cars:
                if car.waiting_at_signal or car.waiting_in_queue:
                    saw_red_wait = True
                old_x = prev_x[car.car_id]
                # Skip wrap-around check
                if abs(car.world_x - old_x) < 200.0:
                    for inter in corridor.intersections:
                        phase = evaluate_signal_phase(
                            t, inter.segment_index, car.direction, 1.5, 0.5, phase_controlled=True
                        )
                        if phase == "red":
                            if car.direction == "outbound":
                                stop_x = inter.outbound_stop_line_x
                                # If front was behind stop_x before step, it must NOT cross stop_x
                                if old_x + CAR_HALF_LENGTH <= stop_x + 0.5:
                                    self.assertLessEqual(car.world_x + CAR_HALF_LENGTH, stop_x + 1.0)
                            else:
                                stop_x = inter.inbound_stop_line_x
                                if old_x - CAR_HALF_LENGTH >= stop_x - 0.5:
                                    self.assertGreaterEqual(car.world_x - CAR_HALF_LENGTH, stop_x - 1.0)
                prev_x[car.car_id] = car.world_x

        self.assertTrue(saw_red_wait, "Expected at least one visual car to queue at a red signal.")

        # Dedicated bus lane keeps all decorative cars in the inner lane
        traffic_s2 = VisualTrafficController(
            corridor, traffic_volume=500.0, dedicated_bus_lane=True, phase_controlled=True
        )
        self.assertTrue(all(c.lane == "inner" for c in traffic_s2.cars))

    def test_camera_pan_and_zoom_transforms(self) -> None:
        cam = ViewportTransform(-70.0, 2470.0, canvas_width=1200.0, canvas_height=500.0)
        # Round-trip accuracy at default view
        sx, sy = cam.world_to_screen(600.0, 40.0)
        wx, wy = cam.screen_to_world(sx, sy)
        self.assertAlmostEqual(wx, 600.0, places=5)
        self.assertAlmostEqual(wy, 40.0, places=5)

        # Cursor-anchored zoom keeps world point under cursor stationary
        anchor_sx, anchor_sy = 420.0, 260.0
        w_before = cam.screen_to_world(anchor_sx, anchor_sy)
        cam.zoom_at(2.0, anchor_sx, anchor_sy)
        w_after = cam.screen_to_world(anchor_sx, anchor_sy)
        self.assertAlmostEqual(w_before[0], w_after[0], places=3)
        self.assertAlmostEqual(w_before[1], w_after[1], places=3)
        self.assertAlmostEqual(cam.zoom, 2.0, places=5)

        # Panning shifts screen coordinates
        sx_before, _ = cam.world_to_screen(1200.0, 0.0)
        cam.pan_by(100.0, 0.0)
        sx_after, _ = cam.world_to_screen(1200.0, 0.0)
        self.assertGreater(sx_after, sx_before)

        # Reset restores full corridor fit
        cam.reset_view()
        self.assertEqual(cam.zoom, 1.0)
        self.assertEqual(cam.pan_x, 0.0)
        self.assertEqual(cam.pan_y, 0.0)

    def test_ui_controls_map_to_valid_simulation_inputs_across_scenarios(self) -> None:
        for sid in ("S0", "S1", "S2", "S3", "S4", "S5"):
            defaults = load_scenario_defaults(sid)
            cfg, rd, meta = build_urban_simulation_inputs(
                sid,
                traffic_volume=440,
                bus_count=defaults["bus_count"],
                bus_speed_kmh=35.0,
                green_ratio=0.60,
                use_phase_signals=True,
            )
            norm_cfg, norm_rd = validate_runtime_config(cfg, rd)
            self.assertEqual(norm_cfg["fleet"]["operating_speed_kmh"], 35.0)
            self.assertEqual(norm_rd["segments"][0]["outbound_volume"], 440.0)
            self.assertEqual(norm_rd["signals"][0]["green_ratio"], 0.60)
            self.assertEqual(norm_rd["signal_control"], "phase")
            self.assertEqual(meta["dedicated_bus_lane"], sid in ("S2", "S5"))

        # S3 defaults to 8 buses; S1 defaults to 0.65 green ratio
        self.assertEqual(load_scenario_defaults("S3")["bus_count"], 8)
        self.assertAlmostEqual(load_scenario_defaults("S1")["green_ratio"], 0.65, places=4)

    def test_scenario_switching_runs_real_simulation_refreshes_state_and_resets_playback(self) -> None:
        from visualization.urban_app import UrbanSession, load_or_run_urban_simulation

        out_s0, rd_s0, meta_s0, lbl_s0 = load_or_run_urban_simulation(scenario_id="S0")
        session = UrbanSession(out_s0, rd_s0, meta_s0, lbl_s0)

        # Simulate active mid-run playback before switching scenarios
        session.is_playing = True
        session.has_started = True
        session.current_time_min = 25.0
        s0_delay = session.metrics["avg_bus_delay_min"]
        self.assertEqual(session.simulation_output["metadata"]["scenario_id"], "S0")
        self.assertAlmostEqual(session.route_data["signals"][0]["green_ratio"], 0.50, places=4)

        # Switch to S1 (Signal Priority): must run S1, update signals & metrics, reset playback
        session.select_scenario("S1")
        self.assertEqual(session.simulation_output["metadata"]["scenario_id"], "S1")
        self.assertAlmostEqual(session.route_data["signals"][0]["green_ratio"], 0.65, places=4)
        self.assertLess(session.metrics["avg_bus_delay_min"], s0_delay)
        self.assertEqual(session.current_time_min, 0.0)
        self.assertFalse(session.is_playing)
        self.assertFalse(session.has_started)

        # Switch to S3 (Increased Bus Fleet: 8 buses)
        session.select_scenario("S3")
        self.assertEqual(session.simulation_output["metadata"]["scenario_id"], "S3")
        self.assertEqual(len(session.bus_interp.bus_ids), 8)
        self.assertEqual(session.ui_meta["bus_count"], 8)
        self.assertEqual(session.current_time_min, 0.0)

        # Switch to S2 (Dedicated Bus Lane)
        session.select_scenario("S2")
        self.assertEqual(session.simulation_output["metadata"]["scenario_id"], "S2")
        self.assertTrue(session.ui_meta["dedicated_bus_lane"])
        self.assertTrue(all(c.lane == "inner" for c in session.traffic.cars))

    def test_bus_stops_precisely_at_stop_line_in_both_directions_and_resumes_on_green(self) -> None:
        cfg, rd, _ = build_urban_simulation_inputs("S0", use_phase_signals=True)
        out = run_simulation(cfg, rd, "S0", "test_stop_line_exact", 142)
        corridor = UrbanCorridorModel(rd)
        interp = BusTrackInterpolator(out, corridor, phase_controlled=True)

        # Every waiting_at_signal sample across the full 180-min horizon (including truncated end)
        # must resolve to a valid signal_segment_index with front bumper right on the stop line
        # and clearly past the preceding bus stop bay (not stopping far upstream).
        checked = {"outbound": 0, "inbound": 0}
        for step in range(0, 721):
            t = step * 0.25
            for bus in interp.state_at(t):
                if not bus.waiting_at_signal:
                    continue
                self.assertIsNotNone(bus.signal_segment_index)
                inter = corridor.intersection_by_segment[bus.signal_segment_index]
                prev_stop = corridor.stops[inter.segment_index]
                next_stop = corridor.stops[inter.segment_index + 1]
                if bus.direction == "outbound":
                    front_x = bus.world_x + BUS_HALF_LENGTH
                    self.assertAlmostEqual(front_x, inter.outbound_stop_line_x, places=4)
                    # Back bumper must be clearly past the previous bus stop bay (+15)
                    self.assertGreater(bus.world_x - BUS_HALF_LENGTH, prev_stop.world_x + 15.0)
                else:
                    front_x = bus.world_x - BUS_HALF_LENGTH
                    self.assertAlmostEqual(front_x, inter.inbound_stop_line_x, places=4)
                    # Back bumper must be clearly past the previous bus stop bay (-15)
                    self.assertLess(bus.world_x + BUS_HALF_LENGTH, next_stop.world_x - 15.0)
                checked[bus.direction] += 1

        self.assertGreater(checked["outbound"], 0)
        self.assertGreater(checked["inbound"], 0)

        # Verify approach -> stop at red -> resume past stop line on green for both directions
        for direction in ("outbound", "inbound"):
            tr = next(
                t
                for t in out["segment_traversals"]
                if t["direction"] == direction and float(t["signal_delay_min"]) > 0.05
            )
            seg_idx = int(tr["segment_index"])
            bus_id = tr["bus_id"]
            inter = corridor.intersection_by_segment[seg_idx]
            sig_arr = float(tr["entry_time_min"]) + float(tr["travel_time_min"]) * 0.5
            sig_rel = sig_arr + float(tr["signal_delay_min"])

            b_approach = {b.bus_id: b for b in interp.state_at(sig_arr - 0.05)}[bus_id]
            b_wait = {b.bus_id: b for b in interp.state_at(sig_arr + float(tr["signal_delay_min"]) * 0.5)}[bus_id]
            b_resume = {b.bus_id: b for b in interp.state_at(sig_rel + 0.05)}[bus_id]

            self.assertFalse(b_approach.waiting_at_signal)
            self.assertTrue(b_wait.waiting_at_signal)
            self.assertFalse(b_resume.waiting_at_signal)
            if direction == "outbound":
                self.assertLess(b_approach.world_x, b_wait.world_x)
                self.assertGreater(b_resume.world_x, b_wait.world_x)
            else:
                self.assertGreater(b_approach.world_x, b_wait.world_x)
                self.assertLess(b_resume.world_x, b_wait.world_x)

    def test_terminal_parked_buses_receive_distinct_non_overlapping_slots(self) -> None:
        from visualization.urban_renderer import UrbanCorridorRenderer

        class FakeCanvas:
            def __init__(self) -> None:
                self.texts: list[str] = []
                self.items: int = 0

            def delete(self, *_args) -> None:
                pass

            def create_rectangle(self, *_args, **_kwargs) -> int:
                self.items += 1
                return self.items

            def create_line(self, *_args, **_kwargs) -> int:
                self.items += 1
                return self.items

            def create_oval(self, *_args, **_kwargs) -> int:
                self.items += 1
                return self.items

            def create_polygon(self, *_args, **_kwargs) -> int:
                self.items += 1
                return self.items

            def create_text(self, *_args, **kwargs) -> int:
                self.items += 1
                if "text" in kwargs:
                    self.texts.append(str(kwargs["text"]))
                return self.items

            def itemconfigure(self, *_args, **_kwargs) -> None:
                pass

        cfg, rd, _ = build_urban_simulation_inputs("S3", use_phase_signals=True)
        out = run_simulation(cfg, rd, "S3", "test_s3_slots", 142)
        corridor = UrbanCorridorModel(rd)
        interp = BusTrackInterpolator(out, corridor, phase_controlled=True)
        cam = ViewportTransform(corridor.world_min_x, corridor.world_max_x)
        canvas = FakeCanvas()
        renderer = UrbanCorridorRenderer(canvas, corridor, cam)
        renderer.draw_static_scene()
        canvas.texts.clear()
        renderer.render_dynamic_frame(0.0, interp.state_at(0.0), [], {})
        bus_pills = [t for t in canvas.texts if t.startswith("B0")]
        self.assertEqual(len(bus_pills), 8)

    def test_rendered_front_bumper_aligns_at_stop_line_across_zoom_levels(self) -> None:
        from visualization.urban_renderer import UrbanCorridorRenderer

        class CaptureCanvas:
            def __init__(self) -> None:
                self.bus_rects: list[tuple[float, float, float, float]] = []

            def delete(self, *_args) -> None:
                self.bus_rects.clear()

            def create_rectangle(self, x0, y0, x1, y1, **kwargs) -> int:
                if kwargs.get("fill") in ("#f59e0b", "#fb7185", "#14b8a6", "#94a3b8"):
                    self.bus_rects.append((float(x0), float(y0), float(x1), float(y1)))
                return 1

            def create_line(self, *_args, **_kwargs) -> int:
                return 1

            def create_oval(self, *_args, **_kwargs) -> int:
                return 1

            def create_polygon(self, *_args, **_kwargs) -> int:
                return 1

            def create_text(self, *_args, **_kwargs) -> int:
                return 1

            def itemconfigure(self, *_args, **_kwargs) -> None:
                pass

        cfg, rd, _ = build_urban_simulation_inputs("S0", use_phase_signals=True)
        out = run_simulation(cfg, rd, "S0", "test_zoom_bumper", 142)
        corridor = UrbanCorridorModel(rd)
        interp = BusTrackInterpolator(out, corridor, phase_controlled=True)

        for direction in ("outbound", "inbound"):
            tr = next(
                t
                for t in out["segment_traversals"]
                if t["direction"] == direction and float(t["signal_delay_min"]) > 0.05
            )
            seg_idx = int(tr["segment_index"])
            bus_id = tr["bus_id"]
            inter = corridor.intersection_by_segment[seg_idx]
            stop_line_wx = (
                inter.outbound_stop_line_x if direction == "outbound" else inter.inbound_stop_line_x
            )
            sig_arr = float(tr["entry_time_min"]) + float(tr["travel_time_min"]) * 0.5
            sig_rel = sig_arr + float(tr["signal_delay_min"])

            for zoom in (1.0, 1.5, 2.0):
                cam = ViewportTransform(corridor.world_min_x, corridor.world_max_x, canvas_width=1340.0, canvas_height=600.0)
                if zoom > 1.0:
                    cam.focus_world_x(inter.world_x, target_zoom=zoom)
                canvas = CaptureCanvas()
                renderer = UrbanCorridorRenderer(canvas, corridor, cam, phase_controlled=True)
                stop_sx, _ = cam.world_to_screen(stop_line_wx, 0.0)

                # Immediately before stopping: never crosses stop line
                b_pre = {b.bus_id: b for b in interp.state_at(sig_arr - 0.005)}[bus_id]
                canvas.delete()
                renderer._draw_bus(b_pre)
                x0, _, x1, _ = canvas.bus_rects[-1]
                front_pre = x1 if direction == "outbound" else x0
                if direction == "outbound":
                    self.assertLessEqual(front_pre, stop_sx + 0.01)
                else:
                    self.assertGreaterEqual(front_pre, stop_sx - 0.01)

                # Waiting at red: front bumper aligned right at stop line (0.5 px clearance)
                b_wait = {b.bus_id: b for b in interp.state_at(sig_arr + 0.05)}[bus_id]
                canvas.delete()
                renderer._draw_bus(b_wait)
                x0, _, x1, _ = canvas.bus_rects[-1]
                front_wait = x1 if direction == "outbound" else x0
                gap_px = (stop_sx - front_wait) if direction == "outbound" else (front_wait - stop_sx)
                self.assertAlmostEqual(gap_px, 0.5, places=3)

                # After green: resumes past stop line
                b_post = {b.bus_id: b for b in interp.state_at(sig_rel + 0.08)}[bus_id]
                canvas.delete()
                renderer._draw_bus(b_post)
                x0, _, x1, _ = canvas.bus_rects[-1]
                front_post = x1 if direction == "outbound" else x0
                if direction == "outbound":
                    self.assertGreater(front_post, stop_sx)
                else:
                    self.assertLess(front_post, stop_sx)

    def test_all_six_scenarios_produce_truthful_distinct_outputs_and_breakdowns(self) -> None:
        from visualization.urban_app import UrbanSession, load_or_run_urban_simulation

        out_s0, rd_s0, meta_s0, lbl_s0 = load_or_run_urban_simulation(scenario_id="S0")
        session = UrbanSession(out_s0, rd_s0, meta_s0, lbl_s0)

        snapshots = {}
        for sid in ("S0", "S1", "S2", "S3", "S4", "S5"):
            session.select_scenario(sid)
            snapshots[sid] = {
                "buses": len(session.bus_interp.bus_ids),
                "green": session.ui_meta["green_ratio"],
                "capacity": session.ui_meta["capacity"],
                "dedicated": session.ui_meta["dedicated_bus_lane"],
                "boarding_s": session.ui_meta["boarding_s"],
                "sig_s": session.breakdown["avg_signal_delay_s"],
                "dwell_s": session.breakdown["avg_dwell_s"],
                "delay_m": session.metrics["avg_bus_delay_min"],
            }

        # S1 reduces signal delay vs S0 via 0.65 green ratio
        self.assertAlmostEqual(snapshots["S1"]["green"], 0.65, places=4)
        self.assertLess(snapshots["S1"]["sig_s"], snapshots["S0"]["sig_s"])
        # S2 raises capacity to 1000 and restricts visual cars to inner lane
        self.assertEqual(snapshots["S2"]["capacity"], 1000)
        self.assertTrue(snapshots["S2"]["dedicated"])
        # S3 increases fleet to 8 buses
        self.assertEqual(snapshots["S3"]["buses"], 8)
        # S4 reduces boarding_s (3->2) and dwell_s <= S0
        self.assertEqual(snapshots["S4"]["boarding_s"], 2.0)
        self.assertLessEqual(snapshots["S4"]["dwell_s"], snapshots["S0"]["dwell_s"])
        # S5 combines S1-S4
        self.assertEqual(snapshots["S5"]["buses"], 8)
        self.assertAlmostEqual(snapshots["S5"]["green"], 0.65, places=4)
        self.assertEqual(snapshots["S5"]["capacity"], 1000)
        self.assertEqual(snapshots["S5"]["boarding_s"], 2.0)

    def test_scenario_bus_lane_assignment_and_switching_both_directions(self) -> None:
        from visualization.urban_app import UrbanSession, load_or_run_urban_simulation
        from visualization.urban_renderer import UrbanCorridorRenderer

        class LaneLabelCanvas:
            def __init__(self) -> None:
                self.bus_lane_ys: list[float] = []

            def delete(self, *_args) -> None:
                self.bus_lane_ys.clear()

            def create_rectangle(self, *_args, **_kwargs) -> int:
                return 1

            def create_line(self, *_args, **_kwargs) -> int:
                return 1

            def create_oval(self, *_args, **_kwargs) -> int:
                return 1

            def create_polygon(self, *_args, **_kwargs) -> int:
                return 1

            def create_text(self, _x, y, **kwargs) -> int:
                if kwargs.get("text") == "BUS LANE":
                    self.bus_lane_ys.append(float(y))
                return 1

            def itemconfigure(self, *_args, **_kwargs) -> None:
                pass

        out_s0, rd_s0, meta_s0, lbl_s0 = load_or_run_urban_simulation(scenario_id="S0")
        session = UrbanSession(out_s0, rd_s0, meta_s0, lbl_s0)

        # 1. Shared-lane scenarios (S0, S1, S3, S4): cars share outer lane with buses in both directions
        for sid in ("S0", "S1", "S3", "S4"):
            session.select_scenario(sid)
            self.assertFalse(session.ui_meta["dedicated_bus_lane"])
            bus_states = session.bus_interp.state_at(15.0)
            cars = session.traffic.update(15.0, bus_states)
            for direction in ("outbound", "inbound"):
                outer_cars = [c for c in cars if c.direction == direction and c.lane == "outer"]
                self.assertGreater(len(outer_cars), 0, f"{sid} {direction} should have cars in shared outer lane")
                # Cars in shared outer lane must not overlap in-transit buses
                in_transit_buses = [b for b in bus_states if b.direction == direction and b.status == "in_transit"]
                for car in outer_cars:
                    for bus in in_transit_buses:
                        self.assertGreaterEqual(abs(car.world_x - bus.world_x), BUS_HALF_LENGTH + CAR_HALF_LENGTH)

        # 2. Dedicated-bus-lane scenarios (S2, S5): cars must NOT enter outer bus lane in either direction
        for sid in ("S2", "S5"):
            session.select_scenario(sid)
            self.assertTrue(session.ui_meta["dedicated_bus_lane"])
            bus_states = session.bus_interp.state_at(15.0)
            cars = session.traffic.update(15.0, bus_states)
            for direction in ("outbound", "inbound"):
                dir_cars = [c for c in cars if c.direction == direction]
                self.assertGreater(len(dir_cars), 0)
                self.assertTrue(all(c.lane == "inner" for c in dir_cars), f"{sid} {direction} cars must stay out of bus lane")

        # 3. Switching S0 -> S2 -> S0 updates lane assignments & BUS LANE markings on both carriageways
        session.select_scenario("S0")
        self.assertTrue(any(c.lane == "outer" for c in session.traffic.cars))
        cam = ViewportTransform(session.corridor.world_min_x, session.corridor.world_max_x, canvas_width=1280.0, canvas_height=600.0)
        canvas = LaneLabelCanvas()
        renderer_s0 = UrbanCorridorRenderer(canvas, session.corridor, cam, dedicated_bus_lane=session.ui_meta["dedicated_bus_lane"])
        renderer_s0.draw_static_scene()
        self.assertEqual(len(canvas.bus_lane_ys), 0)

        session.select_scenario("S2")
        self.assertFalse(any(c.lane == "outer" for c in session.traffic.cars))
        renderer_s2 = UrbanCorridorRenderer(canvas, session.corridor, cam, dedicated_bus_lane=session.ui_meta["dedicated_bus_lane"])
        renderer_s2.draw_static_scene()
        # Both inbound (y < center_y) and outbound (y > center_y) lanes have BUS LANE markings
        center_y = 300.0
        self.assertTrue(any(y < center_y for y in canvas.bus_lane_ys))
        self.assertTrue(any(y > center_y for y in canvas.bus_lane_ys))

        session.select_scenario("S0")
        self.assertTrue(any(c.lane == "outer" for c in session.traffic.cars))

    def test_l_shaped_geometry_continuity_stops_and_bus_headings(self) -> None:
        import math
        from visualization.urban_model import L_BEND_END_S, L_BEND_START_S

        corridor = UrbanCorridorModel(self.base_route, layout_mode="l_shaped")
        self.assertEqual(len(corridor.stops), 20)
        # ST10 is before the 90-degree bend; ST11 is after the 90-degree bend
        self.assertLess(corridor.stops[9].world_x, L_BEND_START_S)
        self.assertGreater(corridor.stops[10].world_x, L_BEND_END_S)

        # Path continuity across the entire 10 km corridor including the 90-degree bend
        prev_x, prev_y, _, _ = corridor.path_to_world(0.0, 0.0, "outbound")
        for s in range(10, int(corridor.world_length) + 1, 10):
            wx, wy, _, _ = corridor.path_to_world(float(s), 0.0, "outbound")
            self.assertLessEqual(math.hypot(wx - prev_x, wy - prev_y), 10.05)
            prev_x, prev_y = wx, wy

        # Outbound heading rotates from East (1, 0) to North (0, -1)
        _, _, hx0, hy0 = corridor.path_to_world(400.0, corridor.lane_y("outbound", "outer"), "outbound")
        _, _, hx1, hy1 = corridor.path_to_world(2400.0, corridor.lane_y("outbound", "outer"), "outbound")
        self.assertAlmostEqual(hx0, 1.0, places=5)
        self.assertAlmostEqual(hy0, 0.0, places=5)
        self.assertAlmostEqual(hx1, 0.0, places=5)
        self.assertAlmostEqual(hy1, -1.0, places=5)

        # Inbound heading rotates from South (0, 1) to West (-1, 0)
        _, _, ihx0, ihy0 = corridor.path_to_world(2400.0, corridor.lane_y("inbound", "outer"), "inbound")
        _, _, ihx1, ihy1 = corridor.path_to_world(400.0, corridor.lane_y("inbound", "outer"), "inbound")
        self.assertAlmostEqual(ihx0, 0.0, places=5)
        self.assertAlmostEqual(ihy0, 1.0, places=5)
        self.assertAlmostEqual(ihx1, -1.0, places=5)
        self.assertAlmostEqual(ihy1, 0.0, places=5)

        # All 4 signalized intersections are clear of the 90-degree bend
        for inter in corridor.intersections:
            self.assertTrue(
                inter.inbound_stop_line_x < L_BEND_START_S or inter.outbound_stop_line_x > L_BEND_END_S
            )

    def test_l_shaped_scenarios_and_signal_wait_rendering(self) -> None:
        from visualization.urban_app import UrbanSession, load_or_run_urban_simulation
        from visualization.urban_renderer import UrbanCorridorRenderer

        class CaptureLCanvas:
            def __init__(self) -> None:
                self.polys: list[list[float]] = []

            def delete(self, *_args) -> None:
                self.polys.clear()

            def create_polygon(self, *coords, **_kwargs) -> int:
                self.polys.append(list(coords))
                return 1

            def create_rectangle(self, *_args, **_kwargs) -> int:
                return 1

            def create_line(self, *_args, **_kwargs) -> int:
                return 1

            def create_oval(self, *_args, **_kwargs) -> int:
                return 1

            def create_text(self, *_args, **_kwargs) -> int:
                return 1

            def itemconfigure(self, *_args, **_kwargs) -> None:
                pass

        out_s0, rd_s0, meta_s0, lbl_s0 = load_or_run_urban_simulation(scenario_id="S0")
        session = UrbanSession(out_s0, rd_s0, meta_s0, lbl_s0, layout_mode="l_shaped")
        self.assertEqual(session.corridor.layout_mode, "l_shaped")

        # S0: shared lanes; S2: dedicated bus lane
        self.assertTrue(any(c.lane == "outer" for c in session.traffic.cars))
        session.select_scenario("S2")
        self.assertEqual(session.corridor.layout_mode, "l_shaped")
        self.assertTrue(all(c.lane == "inner" for c in session.traffic.cars))

        # Render static + dynamic frame with buses waiting at red signals
        cam = ViewportTransform(
            session.corridor.world_min_x,
            session.corridor.world_max_x,
            session.corridor.world_min_y,
            session.corridor.world_max_y,
        )
        canvas = CaptureLCanvas()
        renderer = UrbanCorridorRenderer(
            canvas, session.corridor, cam, dedicated_bus_lane=True, phase_controlled=True
        )
        renderer.draw_static_scene()
        self.assertGreater(len(canvas.polys), 20)
        renderer.render_dynamic_frame(5.43, session.bus_interp.state_at(5.43), session.traffic.update(5.43, []), {})
        self.assertGreater(len(canvas.polys), 30)

    def test_t_junction_geometry_side_traffic_signal_coordination_and_scenarios(self) -> None:
        from visualization.urban_app import UrbanSession, load_or_run_urban_simulation
        from visualization.urban_model import (
            ROAD_HALF_WIDTH,
            SIDE_ROAD_LENGTH,
            SIDE_ROAD_STOP_Y,
            T_JUNCTION_SEGMENT,
            evaluate_side_road_signal_phase,
        )

        out_s0, rd_s0, meta_s0, lbl_s0 = load_or_run_urban_simulation(scenario_id="S0")
        session = UrbanSession(out_s0, rd_s0, meta_s0, lbl_s0, layout_mode="t_junction")
        corridor = session.corridor

        # 1. T-junction geometry: 20 stops on main road + south side-road bounds
        self.assertEqual(corridor.layout_mode, "t_junction")
        self.assertEqual(len(corridor.stops), 20)
        self.assertGreater(corridor.world_max_y, ROAD_HALF_WIDTH + SIDE_ROAD_LENGTH)
        self.assertIn(T_JUNCTION_SEGMENT, corridor.intersection_by_segment)

        # 2. Buses stay strictly on main road in both directions (never turn onto side road)
        for t in (5.0, 12.0, 25.0, 45.0):
            for bus in session.bus_interp.state_at(t):
                self.assertLessEqual(abs(bus.world_y), ROAD_HALF_WIDTH)

        # 3. Side-road visual cars move continuously through the T-junction (approach -> turning -> merged_east)
        #    without disappearing/teleporting inside the intersection, and maintain spacing
        self.assertGreater(len(session.side_traffic.cars), 0)
        self.assertTrue(all(c.is_decorative for c in session.side_traffic.cars))
        saw_turning = False
        saw_merged_far_east = False
        jx = corridor.intersection_by_segment[T_JUNCTION_SEGMENT].world_x
        prev_pos = {c.car_id: (c.world_x, c.world_y) for c in session.side_traffic.cars}
        for step in range(1, 140):
            side_cars = session.side_traffic.update(step * 0.05)
            for car in side_cars:
                self.assertGreaterEqual(car.world_y, 14.0)
                if car.state == "turning":
                    saw_turning = True
                    self.assertGreater(car.heading_x, 0.0)
                if car.state == "merged_east" and car.world_x > jx + 150.0:
                    saw_merged_far_east = True
                ox, oy = prev_pos[car.car_id]
                jump = ((car.world_x - ox) ** 2 + (car.world_y - oy) ** 2) ** 0.5
                # Only allowed to wrap far downstream (northbound) or at bottom of side road (southbound), NEVER inside the junction
                if jump > 50.0:
                    if car.direction == "northbound":
                        self.assertGreater(ox, jx + 400.0)
                    else:
                        self.assertGreater(oy, ROAD_HALF_WIDTH + SIDE_ROAD_LENGTH - 20.0)
                prev_pos[car.car_id] = (car.world_x, car.world_y)
            # Check spacing within approach and merged_east streams
            app_cars = sorted([c for c in side_cars if c.state == "approach"], key=lambda c: c.world_y)
            for i in range(1, len(app_cars)):
                self.assertGreaterEqual(app_cars[i].world_y - app_cars[i - 1].world_y, 24.0)
        self.assertTrue(saw_turning)
        self.assertTrue(saw_merged_far_east)

        # 4. Signal visual coordination: side road cycles through red/green/amber and
        #    is NEVER green/amber while adjacent outbound main road is green/amber
        for green_ratio in (0.35, 0.50, 0.65):
            seen_side_phases = set()
            for step in range(0, 60):
                t = step * 0.05
                out_p = evaluate_signal_phase(t, T_JUNCTION_SEGMENT, "outbound", 1.5, green_ratio, phase_controlled=True)
                side_p = evaluate_side_road_signal_phase(t, T_JUNCTION_SEGMENT, 1.5, green_ratio, phase_controlled=True)
                seen_side_phases.add(side_p)
                if out_p in ("green", "amber"):
                    self.assertEqual(side_p, "red")
            self.assertIn("green", seen_side_phases)
            self.assertIn("red", seen_side_phases)

        # 5. S0-S5 lane behavior on Level 3 (main road only)
        self.assertTrue(any(c.lane == "outer" for c in session.traffic.cars))
        session.select_scenario("S2")
        self.assertEqual(session.corridor.layout_mode, "t_junction")
        self.assertTrue(all(c.lane == "inner" for c in session.traffic.cars))
        self.assertGreater(len(session.side_traffic.cars), 0)

    def test_collision_avoidance_safe_following_merge_gap_and_turning_spacing(self) -> None:
        from visualization.urban_model import (
            INNER_LANE_Y,
            OUTER_LANE_Y,
            ROAD_HALF_WIDTH,
            SIDE_ROAD_LANE_OFFSET,
            SIDE_ROAD_STOP_Y,
            T_JUNCTION_SEGMENT,
            BusFrameState,
            SideRoadCar,
            SideRoadTrafficController,
            VisualCar,
            VisualTrafficController,
        )

        corridor = UrbanCorridorModel(self.base_route, layout_mode="t_junction")
        jx = corridor.intersection_by_segment[T_JUNCTION_SEGMENT].world_x

        # 1. Side-road car waits for an approaching outbound bus, then merges once clear
        side_ctrl = SideRoadTrafficController(
            corridor, traffic_volume=320.0, dedicated_bus_lane=False, phase_controlled=True
        )
        side_ctrl.cars = [
            SideRoadCar(
                car_id="SCAR-TEST",
                direction="northbound",
                world_x=jx + SIDE_ROAD_LANE_OFFSET,
                world_y=SIDE_ROAD_STOP_Y + 8.0,
                speed=40.0,
                max_speed=140.0,
                color_index=0,
                state="approach",
            )
        ]
        # t = 0.80..1.05: outbound signal at seg 7 is RED (side signal is GREEN),
        # but an outbound bus is approaching through [jx - 50, jx + 20]
        side_ctrl._last_time_min = 0.80
        for step in range(1, 6):
            t = 0.80 + step * 0.04
            bus = BusFrameState(
                bus_id="B01",
                direction="outbound",
                distance_km=corridor.stops[7].distance_km,
                world_x=jx - 50.0 + step * 12.0,
                world_y=OUTER_LANE_Y,
                status="in_transit",
                passenger_count=5,
                capacity=80,
                current_stop_id=None,
                waiting_at_signal=False,
            )
            cars = side_ctrl.update(t, bus_states=[bus], main_cars=[])
            self.assertEqual(cars[0].state, "approach")
            self.assertGreaterEqual(cars[0].world_y - CAR_HALF_LENGTH, SIDE_ROAD_STOP_Y - 0.5)

        # Once the bus clears far downstream, the car merges cleanly through turning -> merged_east
        for step in range(1, 15):
            t = 1.00 + step * 0.04
            bus_far = BusFrameState(
                bus_id="B01",
                direction="outbound",
                distance_km=corridor.stops[10].distance_km,
                world_x=jx + 260.0 + step * 15.0,
                world_y=OUTER_LANE_Y,
                status="in_transit",
                passenger_count=5,
                capacity=80,
                current_stop_id=None,
                waiting_at_signal=False,
            )
            cars = side_ctrl.update(t, bus_states=[bus_far], main_cars=[])
        self.assertIn(cars[0].state, ("turning", "merged_east"))

        # 2. Two main-road cars following each other maintain >= min_car_gap without overlap
        main_ctrl = VisualTrafficController(
            corridor, traffic_volume=400.0, dedicated_bus_lane=False, phase_controlled=False, min_car_gap=28.0
        )
        main_ctrl.cars = [
            VisualCar("C-LEAD", "outbound", "inner", 400.0, speed=60.0, max_speed=80.0, color_index=0),
            VisualCar("C-TRAIL", "outbound", "inner", 355.0, speed=160.0, max_speed=180.0, color_index=1),
        ]
        for step in range(1, 30):
            res = main_ctrl.update(step * 0.04, [])
            lead = next(c for c in res if c.car_id == "C-LEAD")
            trail = next(c for c in res if c.car_id == "C-TRAIL")
            self.assertGreaterEqual(lead.world_x - trail.world_x, 28.0 - 0.5)

        # 3. Multiple vehicles turning/exiting simultaneously maintain safe spacing without overlap
        arc_cx = jx + SIDE_ROAD_LANE_OFFSET + (ROAD_HALF_WIDTH - OUTER_LANE_Y)
        side_ctrl.cars = [
            SideRoadCar("T-1", "northbound", arc_cx + 14.0, OUTER_LANE_Y, 120.0, 140.0, 0, state="merged_east", turn_progress=1.0),
            SideRoadCar("T-2", "northbound", jx + SIDE_ROAD_LANE_OFFSET, ROAD_HALF_WIDTH, 140.0, 140.0, 1, state="turning", turn_progress=0.05),
        ]
        side_ctrl._last_time_min = 0.80
        for step in range(1, 10):
            res = side_ctrl.update(0.80 + step * 0.03, bus_states=[], main_cars=[])
            dist_2d = ((res[0].world_x - res[1].world_x) ** 2 + (res[0].world_y - res[1].world_y) ** 2) ** 0.5
            self.assertGreaterEqual(dist_2d, 2 * CAR_HALF_LENGTH + 2.0)

        # 4. S2/S5 dedicated bus lane forces merged side-road cars into INNER_LANE_Y
        side_s2 = SideRoadTrafficController(
            corridor, traffic_volume=320.0, dedicated_bus_lane=True, phase_controlled=True
        )
        self.assertAlmostEqual(side_s2._target_merge_y(), INNER_LANE_Y)

    def test_x_junction_4way_phases_turns_collision_avoidance_and_scenarios(self) -> None:
        from visualization.level4_network import (
            LEVEL4_FLEET,
            LEVEL4_ROUTES,
            LEVEL4_STOPS,
            R3_IB_TURN_RADIUS_M,
            R3_OB_TURN_RADIUS_M,
            evaluate_level4_signal_phases,
        )
        from visualization.urban_app import UrbanSession, load_or_run_urban_simulation
        from visualization.urban_model import INNER_LANE_Y

        # 1. 120s 4-phase signal coordination: no conflicting movements simultaneously
        seen_phases = set()
        for sec in range(0, 120):
            st = evaluate_level4_signal_phases(sec / 60.0)
            seen_phases.add((st.ew_phase, st.r3_ib_phase, st.ns_phase, st.ped_phase))
            active_count = sum(
                1 for p in (st.ew_phase, st.r3_ib_phase, st.ns_phase, st.ped_phase) if p in ("green", "amber")
            )
            self.assertLessEqual(active_count, 1, f"Conflicting phases at sec={sec}: {st}")
        self.assertIn(("green", "red", "red", "red"), seen_phases)
        self.assertIn(("red", "green", "red", "red"), seen_phases)
        self.assertIn(("red", "red", "green", "red"), seen_phases)
        self.assertIn(("red", "red", "red", "green"), seen_phases)
        self.assertIn(("red", "red", "red", "red"), seen_phases)

        # 2. 12 stops / 24 bays / 3 routes / 6 buses + Levels 1-3 preservation
        out_s0, rd_s0, meta_s0, lbl_s0 = load_or_run_urban_simulation(scenario_id="S0")
        for legacy_mode in ("straight", "l_shaped", "t_junction"):
            legacy_session = UrbanSession(out_s0, rd_s0, meta_s0, lbl_s0, layout_mode=legacy_mode)
            self.assertEqual(len(legacy_session.corridor.stops), 20)
            self.assertEqual(legacy_session.corridor.stops[0].stop_id, "ST01")
            self.assertEqual(legacy_session.corridor.stops[-1].stop_id, "ST20")

        session = UrbanSession(out_s0, rd_s0, meta_s0, lbl_s0, layout_mode="x_junction")
        corridor = session.corridor
        self.assertEqual(corridor.layout_mode, "x_junction")
        self.assertEqual(len(corridor.stops), 12)
        self.assertEqual(sum(len(s.bays) for s in corridor.stops), 24)
        self.assertEqual(len(LEVEL4_STOPS), 12)
        self.assertEqual(set(LEVEL4_ROUTES.keys()), {"R1", "R2", "R3"})
        self.assertEqual(len(LEVEL4_FLEET), 6)
        self.assertAlmostEqual(corridor.world_min_y, -corridor.world_max_y, places=4)
        self.assertAlmostEqual(corridor.world_min_x, -corridor.world_max_x, places=4)

        # 3. Validate R3 turning radii, simultaneous arrival resolution, layovers, and headways
        sim = session.level4_sim
        self.assertIsNotNone(sim)
        self.assertAlmostEqual(R3_OB_TURN_RADIUS_M, 14.0)
        self.assertAlmostEqual(R3_IB_TURN_RADIUS_M, 20.0)

        b05_ib1 = next(r for r in sim.trip_records if r.bus_id == "B05" and r.trip_number == 1 and r.direction == "inbound")
        b06_ob1 = next(r for r in sim.trip_records if r.bus_id == "B06" and r.trip_number == 1 and r.direction == "outbound")
        self.assertLess(b06_ob1.jct_exit_min, b05_ib1.jct_enter_min)
        self.assertAlmostEqual(b06_ob1.signal_wait_min, 0.0, places=2)
        self.assertGreater(b05_ib1.signal_wait_min, 1.3)

        for rec in sim.trip_records:
            if rec.actual_layover_min is not None:
                self.assertGreaterEqual(rec.actual_layover_min, 10.0)

        hw_ob = sim.headway_report("R3", "outbound")
        hw_ib = sim.headway_report("R3", "inbound")
        self.assertAlmostEqual(hw_ob["jct_min"], 24.09, places=2)
        self.assertAlmostEqual(hw_ob["jct_max"], 25.91, places=2)
        self.assertAlmostEqual(hw_ib["jct_min"], 24.0, places=2)
        self.assertAlmostEqual(hw_ib["jct_max"], 26.0, places=2)

        # 4. Route progression & both R3 turns produce non-axis-aligned headings inside the junction
        ob_turn_states = [b for b in sim.state_at(47.14) if b.bus_id == "B06"]
        ib_turn_states = [b for b in sim.state_at(48.72) if b.bus_id == "B05"]
        self.assertTrue(ob_turn_states and abs(ob_turn_states[0].heading_x) > 0.1 and abs(ob_turn_states[0].heading_y) > 0.1)
        self.assertTrue(ib_turn_states and abs(ib_turn_states[0].heading_x) > 0.1 and abs(ib_turn_states[0].heading_y) > 0.1)

        # 5. X-junction visual cars cross without overlapping buses or cross-axis cars
        x_cars = session.x_traffic.cars
        self.assertEqual({c.approach for c in x_cars}, {"N", "S", "E", "W"})
        self.assertEqual({c.maneuver for c in x_cars}, {"straight", "right", "left"})
        saw_junction_crossing = False
        for step in range(1, 160):
            t = step * 0.05
            buses = session.bus_interp.state_at(t)
            xcars = session.x_traffic.update(t, buses, session.traffic.cars)
            in_box = [c for c in xcars if c.in_junction]
            if in_box:
                saw_junction_crossing = True
            for bus in buses:
                if bus.status != "in_transit":
                    continue
                for xc in xcars:
                    dist = ((xc.world_x - bus.world_x) ** 2 + (xc.world_y - bus.world_y) ** 2) ** 0.5
                    self.assertGreaterEqual(dist, BUS_HALF_LENGTH + CAR_HALF_LENGTH - 2.0)
        self.assertTrue(saw_junction_crossing)

        # 6. Level 4 isolates itself from legacy S0-S5 metrics and scenario changes
        self.assertEqual(session.metrics, {})
        self.assertEqual(session.breakdown, {})
        ref_trips = session.level4_sim.trip_records
        session.select_scenario("S2")
        self.assertEqual(session.corridor.layout_mode, "x_junction")
        self.assertEqual(session.metrics, {})
        self.assertEqual(session.level4_sim.trip_records, ref_trips)

    def test_tkinter_launcher_levels_1_to_4_initial_render_and_controls(self) -> None:
        import tkinter as tk
        from visualization.urban_app import UrbanLevelLauncher

        root = tk.Tk()
        root.withdraw()
        try:
            launcher = UrbanLevelLauncher(root, initial_scenario="S0")
            for mode in ("straight", "l_shaped", "t_junction", "x_junction"):
                launcher.open_level(mode)
                app = launcher.active_app
                self.assertIsNotNone(app)
                self.assertEqual(app.layout_mode, mode)
                self.assertIsNotNone(app.renderer)
                if mode == "x_junction":
                    # Both EW outbound/inbound + NS signal heads must be rendered
                    self.assertGreaterEqual(len(app.renderer.signal_items), 4)
                    self.assertEqual(len(app.corridor.stops), 12)
                else:
                    self.assertEqual(len(app.corridor.stops), 20)

                app._start_or_resume()
                self.assertTrue(app.is_playing)
                self.assertTrue(app.has_started)
                app._pause()
                self.assertFalse(app.is_playing)
                app._start_or_resume()
                self.assertTrue(app.is_playing)
                app._set_time(12.5)
                self.assertAlmostEqual(app.time_var.get(), 12.5, places=4)
                app._restart()
                self.assertAlmostEqual(app.time_var.get(), 0.0, places=4)
                self.assertFalse(app.is_playing)
                app._handle_back_to_levels()
                self.assertIsNone(launcher.active_app)
        finally:
            root.destroy()

    def test_level3_side_road_spawning_on_asphalt_and_high_traffic_20min(self) -> None:
        from visualization.urban_app import UrbanSession, load_or_run_urban_simulation
        from visualization.urban_model import (
            ROAD_HALF_WIDTH,
            SIDE_ROAD_LENGTH,
            SideRoadTrafficController,
        )

        out_s0, rd_s0, meta_s0, lbl_s0 = load_or_run_urban_simulation(scenario_id="S0")
        y_end = ROAD_HALF_WIDTH + SIDE_ROAD_LENGTH

        for vol in (320.0, 800.0):
            session = UrbanSession(out_s0, rd_s0, meta_s0, lbl_s0, layout_mode="t_junction")
            ctrl = SideRoadTrafficController(
                session.corridor, traffic_volume=vol, dedicated_bus_lane=False, phase_controlled=True
            )
            saw_sb_turn = False
            for step in range(1, 420):  # 21.0 simulated minutes
                t = step * 0.05
                buses = session.bus_interp.state_at(t)
                mcars = session.traffic.update(t, buses)
                scars = ctrl.update(t, buses, mcars)
                for car in scars:
                    self.assertLessEqual(
                        car.world_y, y_end, f"Off-asphalt car {car.car_id} at y={car.world_y} (vol={vol}, t={t})"
                    )
                    if car.state == "southbound":
                        self.assertGreaterEqual(car.world_y, ROAD_HALF_WIDTH)
                    if car.state == "sb_turning":
                        saw_sb_turn = True
                app_cars = sorted([c for c in scars if c.state == "approach"], key=lambda c: c.world_y)
                for i in range(1, len(app_cars)):
                    self.assertGreaterEqual(app_cars[i].world_y - app_cars[i - 1].world_y, 24.0)
                sb_cars = sorted([c for c in scars if c.state == "southbound"], key=lambda c: c.world_y)
                for i in range(1, len(sb_cars)):
                    self.assertGreaterEqual(sb_cars[i].world_y - sb_cars[i - 1].world_y, 24.0)
            self.assertTrue(saw_sb_turn, f"Expected southbound cars to enter via valid right turn (vol={vol})")

    def test_level4_2d_bus_proximity_ew_flow_and_4phase_gui_signals(self) -> None:
        import tkinter as tk
        from visualization.urban_app import UrbanLevelLauncher, UrbanSession, load_or_run_urban_simulation
        from visualization.urban_model import BusFrameState

        out_s0, rd_s0, meta_s0, lbl_s0 = load_or_run_urban_simulation(scenario_id="S0")
        session = UrbanSession(out_s0, rd_s0, meta_s0, lbl_s0, layout_mode="x_junction")

        # 1. Distant vertical-road bus (world_x=12.0, world_y=-400.0) must NOT block _entry_is_clear()
        distant_v_bus = BusFrameState(
            bus_id="B03", direction="outbound", distance_km=1.25,
            world_x=-12.0, world_y=-400.0, status="in_transit",
            passenger_count=20, capacity=80, current_stop_id=None,
            waiting_at_signal=False, route_id="R2", heading_x=0.0, heading_y=1.0,
        )
        near_v_bus = BusFrameState(
            bus_id="B03", direction="outbound", distance_km=2.45,
            world_x=-12.0, world_y=-20.0, status="in_transit",
            passenger_count=20, capacity=80, current_stop_id=None,
            waiting_at_signal=False, route_id="R2", heading_x=0.0, heading_y=1.0,
        )
        sample_car = session.x_traffic.cars[0]
        self.assertTrue(session.x_traffic._entry_is_clear(sample_car, [distant_v_bus], []))
        self.assertFalse(session.x_traffic._entry_is_clear(sample_car, [near_v_bus], []))

        # 2. All E/W cars (straight, right, left) cross multiple times over 20 min without permanent stall
        crosses: dict[str, int] = {}
        prev_in: dict[str, bool] = {}
        for step in range(1, 500):  # 20.0 min @ 0.04 min
            t = step * 0.04
            buses = session.bus_interp.state_at(t)
            xcars = session.x_traffic.update(t, buses, [])
            for c in xcars:
                if c.in_junction and not prev_in.get(c.car_id, False):
                    crosses[c.car_id] = crosses.get(c.car_id, 0) + 1
                prev_in[c.car_id] = c.in_junction
        for c in session.x_traffic.cars:
            if c.approach in ("E", "W"):
                self.assertGreaterEqual(
                    crosses.get(c.car_id, 0), 2, f"EW car {c.car_id} ({c.approach},{c.maneuver}) stalled"
                )

        # 3. Verify all 4 signal phases visibly illuminate the right Tkinter canvas lamps
        root = tk.Tk()
        root.withdraw()
        try:
            launcher = UrbanLevelLauncher(root, initial_scenario="S0")
            launcher.open_level("x_junction")
            app = launcher.active_app
            self.assertIsNotNone(app)
            self.assertEqual(len(app.renderer.signal_items), 6)

            def lamp_states() -> dict[str, str]:
                out: dict[str, str] = {}
                for si in app.renderer.signal_items:
                    r = app.canvas.itemcget(si["red_id"], "fill")
                    a = app.canvas.itemcget(si["amber_id"], "fill") if si.get("amber_id") is not None else ""
                    g = app.canvas.itemcget(si["green_id"], "fill")
                    st = "green" if g == "#22c55e" else ("amber" if a == "#f59e0b" else ("red" if r == "#ef4444" else "off"))
                    out[si["direction"]] = st
                return out

            # Verify 1x, 3x, and 8x zoom redraws have zero signal-to-signal bounding-box overlaps
            for zoom_factor in (1.0, 3.0, 8.0):
                app._reset_camera()
                if zoom_factor != 1.0:
                    app.camera.zoom_at(zoom_factor)
                    app.renderer.draw_static_scene()
                    app._render_frame(0.0)
                self.assertEqual(len(app.renderer.signal_items), 6)
                boxes = []
                for si in app.renderer.signal_items:
                    r_box = app.canvas.bbox(si["red_id"])
                    g_box = app.canvas.bbox(si["green_id"])
                    boxes.append((
                        si["direction"],
                        min(r_box[0], g_box[0]) - 1,
                        min(r_box[1], g_box[1]) - 1,
                        max(r_box[2], g_box[2]) + 1,
                        max(r_box[3], g_box[3]) + 1,
                    ))
                for i in range(len(boxes)):
                    for j in range(i + 1, len(boxes)):
                        d1, ax0, ay0, ax1, ay1 = boxes[i]
                        d2, bx0, by0, bx1, by1 = boxes[j]
                        overlaps = ax0 < bx1 and ax1 > bx0 and ay0 < by1 and ay1 > by0
                        self.assertFalse(overlaps, f"Signal overlap {d1} <-> {d2} at {zoom_factor}x")

            app._pan_step(40.0, -30.0)
            self.assertEqual(len(app.renderer.signal_items), 6)
            app._reset_camera()
            self.assertEqual(len(app.renderer.signal_items), 6)

            app._set_time(10.0 / 60.0)   # Phase 1: EW green
            s1 = lamp_states()
            self.assertEqual((s1["outbound"], s1["inbound"], s1["x_r3_ib"], s1["x_ns"], s1["x_ped"]), ("green", "green", "red", "red", "red"))

            app._set_time(45.0 / 60.0)   # Phase 2: R3 E->S left green
            s2 = lamp_states()
            self.assertEqual((s2["outbound"], s2["inbound"], s2["x_r3_ib"], s2["x_ns"], s2["x_ped"]), ("red", "red", "green", "red", "red"))

            app._set_time(70.0 / 60.0)   # Phase 3: NS + R3 S->E green
            s3 = lamp_states()
            self.assertEqual((s3["outbound"], s3["inbound"], s3["x_r3_ib"], s3["x_ns"], s3["x_ped"]), ("red", "red", "red", "green", "red"))

            app._set_time(105.0 / 60.0)  # Phase 4: All-Pedestrian green
            s4 = lamp_states()
            self.assertEqual((s4["outbound"], s4["inbound"], s4["x_r3_ib"], s4["x_ns"], s4["x_ped"]), ("red", "red", "red", "red", "green"))
        finally:
            root.destroy()

    def test_level4_metrics_and_scenario_selector_isolation(self) -> None:
        import tkinter as tk
        from visualization.urban_app import SCENARIO_LABELS, UrbanLevelLauncher

        root = tk.Tk()
        root.withdraw()
        try:
            launcher = UrbanLevelLauncher(root, initial_scenario="S0")

            # 1. Level 4 disables S0-S5 selector and shows Level-4-native metrics only
            launcher.open_level("x_junction")
            app4 = launcher.active_app
            self.assertIsNotNone(app4)
            self.assertEqual(str(app4.scenario_combo.cget("state")), "disabled")
            self.assertEqual(app4.scenario_label_var.get(), "Deterministic Baseline (S0–S5 N/A)")
            self.assertEqual(app4.session.metrics, {})

            m_text_0 = app4.metrics_var.get()
            self.assertIn("Level 4 Deterministic Timetable Model", m_text_0)
            self.assertIn("Passenger Demand Not Simulated", m_text_0)
            self.assertNotIn("Bus Delay:", m_text_0)
            self.assertNotIn("E-Pay", m_text_0)

            # Metrics at t=0.0 must show N/A for not-yet-occurred historical metrics
            self.assertIn("By this time: Departures 1; Completed Trips 0", m_text_0)
            self.assertIn("Average Junction Headway (min), R1/R2/R3: N/A/N/A/N/A; Mean Signal Waiting for Trips Reaching Junction (s): N/A; Minimum Completed Terminal Layover (min): Unavailable", m_text_0)

            # Metrics at t=50.0 reflect actual causal Level4NetworkSimulation records <= 50.0
            app4._set_time(50.0)
            l4_50 = app4.session.level4_sim.summary_metrics(50.0)
            m_text_50 = app4.metrics_var.get()
            self.assertIn(f"Buses in Service {l4_50['active_buses']} of {l4_50['total_buses']}", m_text_50)
            self.assertIn(f"Departures {l4_50['departed_trips_by_time']}", m_text_50)
            self.assertIn(f"Completed Trips {l4_50['completed_trips']}", m_text_50)
            self.assertIn(f"Minimum Completed Terminal Layover (min): {l4_50['min_layover_min']:.2f}", m_text_50)

            # Calling select_scenario on Level 4 must remain a safe no-op
            app4.select_scenario("S3", synchronous=True)
            self.assertEqual(app4.session.metrics, {})
            self.assertEqual(app4.scenario_label_var.get(), "Deterministic Baseline (S0–S5 N/A)")

            # 2. Switching back to Levels 1-3 restores S0-S5 selector and linear-corridor metrics
            for mode in ("straight", "l_shaped", "t_junction"):
                app4._handle_back_to_levels()
                launcher.open_level(mode)
                app = launcher.active_app
                self.assertIsNotNone(app)
                self.assertEqual(str(app.scenario_combo.cget("state")), "readonly")
                self.assertEqual(app.scenario_label_var.get(), SCENARIO_LABELS["S0"])
                self.assertIn("Scenario S0", app.metrics_var.get())
                self.assertNotIn("Level 4 Deterministic Timetable Model", app.metrics_var.get())

                app.select_scenario("S2", synchronous=True)
                self.assertEqual(app.scenario_label_var.get(), SCENARIO_LABELS["S2"])
                self.assertIn("Scenario S2 | Dedicated Bus Lane", app.metrics_var.get())
                app4 = app
        finally:
            root.destroy()

    def test_level4_causal_playback_metrics_and_monotonicity(self) -> None:
        from visualization.level4_network import Level4NetworkSimulation

        sim = Level4NetworkSimulation(horizon_min=180.0)

        # 1. t=0.0: no junction entries, no completed trips, no completed layovers
        m0 = sim.summary_metrics(0.0)
        self.assertEqual(m0["completed_trips"], 0)
        self.assertEqual(m0["eligible_signal_entries"], 0)
        self.assertIsNone(m0["avg_signal_wait_s"])
        self.assertIsNone(m0["min_layover_min"])
        for rid in ("R1", "R2", "R3"):
            self.assertIsNone(m0["route_headways"][rid]["jct_avg"])

        # 2. t=5.0: before first junction entry (B01 at 6.25)
        m5 = sim.summary_metrics(5.0)
        self.assertEqual(m5["eligible_signal_entries"], 0)
        self.assertIsNone(m5["avg_signal_wait_s"])
        self.assertEqual(m5["completed_trips"], 0)

        # 3. t=14.0: after first completed trip (B01 OB1 at 13.00), before first completed layover (25.00)
        m14 = sim.summary_metrics(14.0)
        self.assertEqual(m14["completed_trips"], 1)
        self.assertGreaterEqual(m14["eligible_signal_entries"], 1)
        self.assertIsNotNone(m14["avg_signal_wait_s"])
        self.assertIsNone(m14["min_layover_min"])

        # 4. t=26.0: after first completed layover (B01 at 25.00)
        m26 = sim.summary_metrics(26.0)
        self.assertEqual(m26["completed_layover_count"], 1)
        self.assertAlmostEqual(m26["min_layover_min"], round(sim.trip_records[0].actual_layover_min, 2), places=2)

        # 5. t=33.0: after first two R1 outbound junction entries (6.2562 and 32.00)
        m33 = sim.summary_metrics(33.0)
        self.assertAlmostEqual(m33["route_headways"]["R1"]["jct_avg"], 25.7438, places=3)
        self.assertIsNone(m33["route_headways"]["R2"]["jct_avg"])
        self.assertIsNone(m33["route_headways"]["R3"]["jct_avg"])

        # 6. Monotonicity & zero future-event leakage across full 180-min playback
        prev = m0
        for t_int in range(0, 181, 5):
            t = float(t_int)
            cur = sim.summary_metrics(t)
            self.assertGreaterEqual(cur["completed_trips"], prev["completed_trips"])
            self.assertGreaterEqual(cur["departed_trips_by_time"], prev["departed_trips_by_time"])
            self.assertGreaterEqual(cur["eligible_signal_entries"], prev["eligible_signal_entries"])
            self.assertGreaterEqual(cur["completed_layover_count"], prev["completed_layover_count"])
            for rid in ("R1", "R2", "R3"):
                for ts in cur["route_headways"][rid]["junction_entries"]:
                    self.assertLessEqual(ts, t + 1e-9)
                for ts in cur["route_headways"][rid]["terminal_arrivals"]:
                    self.assertLessEqual(ts, t + 1e-9)
            prev = cur


if __name__ == "__main__":
    unittest.main()


