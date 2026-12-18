"""Tkinter Canvas top-down 2D urban corridor renderer for Urban Visualization V1.

Renders:
- 4-lane divided road (2 directions x 2 lanes) with physical central divider
- 4 side intersections aligned with signalized segments, crosswalks & stop bars
- Sidewalks, trees, and simple surrounding buildings
- All 20 bus stops (ST01-ST20) with shelters and waiting passenger queues
- Synchronized bidirectional traffic signals (R/A/G)
- Clearly distinguishable simulated buses (with status & stop-reason indicators)
  and visual-only cars with smooth queuing and brake lights
"""

from __future__ import annotations

from typing import Any

from visualization.urban_model import (
    BUS_HALF_LENGTH,
    CAR_HALF_LENGTH,
    CROSSWALK_WIDTH,
    DIVIDER_HALF_WIDTH,
    INTERSECTION_HALF_WIDTH,
    LANE_WIDTH,
    ROAD_HALF_WIDTH,
    SIDE_ROAD_HALF_WIDTH,
    SIDE_ROAD_LENGTH,
    SIDE_ROAD_STOP_Y,
    SIDEWALK_OUTER_Y,
    T_JUNCTION_SEGMENT,
    X_JUNCTION_SEGMENT,
    X_ROAD_HALF_WIDTH,
    X_ROAD_LENGTH,
    X_STOP_OFFSET_X,
    X_STOP_OFFSET_Y,
    BusFrameState,
    SideRoadCar,
    UrbanCorridorModel,
    ViewportTransform,
    VisualCar,
    XJunctionCar,
    evaluate_side_road_signal_phase,
    evaluate_signal_phase,
    evaluate_x_junction_phases,
)


PALETTE = {
    "ground": "#dce7d5",
    "building_1": "#cbd5e1",
    "building_2": "#d6d3d1",
    "building_3": "#cbd5e1",
    "building_roof": "#94a3b8",
    "building_shadow": "#b8c5b2",
    "sidewalk": "#e2e8f0",
    "curb": "#94a3b8",
    "tree_canopy": "#4d8b55",
    "tree_highlight": "#68a86f",
    "tree_shadow": "#9bb394",
    "asphalt": "#333a44",
    "asphalt_bus_lane": "#3b4754",
    "bus_lane_stripe": "#c2410c",
    "divider_curb": "#cbd5e1",
    "divider_fill": "#6b8e67",
    "edge_line": "#f8fafc",
    "lane_dash": "#e2e8f0",
    "stop_line": "#ffffff",
    "crosswalk": "#f1f5f9",
    "stop_pad": "#475569",
    "stop_shelter": "#0284c7",
    "stop_badge_bg": "#0f172a",
    "stop_badge_fg": "#f8fafc",
    "terminal_outline": "#38bdf8",
    "bus_transit": "#f59e0b",
    "bus_dwelling": "#fb7185",
    "bus_layover": "#14b8a6",
    "bus_finished": "#94a3b8",
    "bus_outline": "#0f172a",
    "bus_glass": "#bae6fd",
    "signal_box": "#0f172a",
    "signal_off": "#334155",
    "signal_red": "#ef4444",
    "signal_amber": "#f59e0b",
    "signal_green": "#22c55e",
    "signal_avg": "#38bdf8",
    "queue_bg": "#1e293b",
    "queue_fg": "#fde047",
}

CAR_COLORS = ("#64748b", "#475569", "#5c7a99", "#78716c", "#4b6b68")


class UrbanCorridorRenderer:
    """Draws the static urban scene and dynamic vehicles/signals/queues onto a Tk Canvas."""

    def __init__(
        self,
        canvas: Any,
        corridor: UrbanCorridorModel,
        camera: ViewportTransform,
        *,
        dedicated_bus_lane: bool = False,
        phase_controlled: bool = True,
    ) -> None:
        self.canvas = canvas
        self.corridor = corridor
        self.camera = camera
        self.dedicated_bus_lane = dedicated_bus_lane
        self.phase_controlled = phase_controlled
        self.signal_items: list[dict[str, Any]] = []
        self._buildings: list[tuple[float, float, float, float, int]] = self._generate_buildings()
        self._trees: list[tuple[float, float, float]] = self._generate_trees()

    def _near_bend(self, s: float, margin: float = 65.0) -> bool:
        if self.corridor.layout_mode != "l_shaped":
            return False
        from visualization.urban_model import L_BEND_END_S, L_BEND_START_S
        return (L_BEND_START_S - margin) <= s <= (L_BEND_END_S + margin)

    def _near_intersection(self, wx: float, margin: float) -> bool:
        for inter in self.corridor.intersections:
            if abs(wx - inter.world_x) < INTERSECTION_HALF_WIDTH + margin:
                return True
        return False

    def _near_stop(self, wx: float, margin: float) -> bool:
        for stop in self.corridor.stops:
            if abs(wx - stop.world_x) < margin:
                return True
        return False

    def _generate_buildings(self) -> list[tuple[float, float, float, float, int]]:
        """Deterministic simple urban buildings on both sides of the corridor."""
        buildings: list[tuple[float, float, float, float, int]] = []
        if self.corridor.layout_mode == "x_junction":
            # Symmetric East & West arm buildings bounded strictly within Level 4 world bounds
            # and clear of the central NS road's flanking buildings (|x| <= ~104).
            start_x = X_ROAD_HALF_WIDTH + 104.0
            max_arm_x = self.corridor.world_max_x - 10.0
            abs_x = start_x
            idx = 0
            while abs_x + 56.0 <= max_arm_x:
                w = min(56.0 + (idx % 4) * 18.0, max_arm_x - abs_x)
                nh = 46.0 + ((idx * 3) % 4) * 14.0
                sh = 44.0 + ((idx * 5 + 1) % 4) * 15.0
                # East arm (+X)
                buildings.append((abs_x, -(SIDEWALK_OUTER_Y + 14.0 + nh), abs_x + w, -(SIDEWALK_OUTER_Y + 14.0), idx % 3))
                buildings.append((abs_x + 4.0, SIDEWALK_OUTER_Y + 14.0, abs_x + w + 2.0, SIDEWALK_OUTER_Y + 14.0 + sh, (idx + 1) % 3))
                # West arm (-X, mirrored symmetrically)
                buildings.append((-(abs_x + w), -(SIDEWALK_OUTER_Y + 14.0 + nh), -abs_x, -(SIDEWALK_OUTER_Y + 14.0), idx % 3))
                buildings.append((-(abs_x + w + 2.0), SIDEWALK_OUTER_Y + 14.0, -(abs_x + 4.0), SIDEWALK_OUTER_Y + 14.0 + sh, (idx + 1) % 3))
                abs_x += w + 24.0
                idx += 1
            return buildings

        x = -35.0
        idx = 0
        while x < self.corridor.world_length + 10.0:
            w = 56.0 + (idx % 4) * 18.0
            cx = x + w * 0.5
            if not self._near_intersection(cx, w * 0.5 + 20.0) and not self._near_bend(cx, w * 0.5 + 85.0):
                # North/inner side (y < -SIDEWALK_OUTER_Y)
                nh = 46.0 + ((idx * 3) % 4) * 14.0
                buildings.append((x, -(SIDEWALK_OUTER_Y + 14.0 + nh), x + w, -(SIDEWALK_OUTER_Y + 14.0), idx % 3))
                # South/outer side (y > +SIDEWALK_OUTER_Y)
                sh = 44.0 + ((idx * 5 + 1) % 4) * 15.0
                buildings.append((x + 6.0, SIDEWALK_OUTER_Y + 14.0, x + w + 4.0, SIDEWALK_OUTER_Y + 14.0 + sh, (idx + 1) % 3))
            x += w + 24.0
            idx += 1
        return buildings

    def _generate_trees(self) -> list[tuple[float, float, float]]:
        """Deterministic street trees along the sidewalk verge, clear of stops & intersections."""
        trees: list[tuple[float, float, float]] = []
        if self.corridor.layout_mode == "x_junction":
            # Symmetric East & West arm verge trees bounded within Level 4 world bounds
            abs_x = X_ROAD_HALF_WIDTH + 44.0
            max_arm_x = self.corridor.world_max_x - 16.0
            idx = 0
            while abs_x <= max_arm_x:
                r = 6.5 + (idx % 3) * 1.4
                for sign in (1.0, -1.0):
                    wx = sign * abs_x
                    if not self._near_stop(wx, 26.0):
                        trees.append((wx, -(SIDEWALK_OUTER_Y - 7.0), r))
                        trees.append((wx, SIDEWALK_OUTER_Y - 7.0, r))
                abs_x += 48.0
                idx += 1
            return trees

        x = -20.0
        idx = 0
        while x < self.corridor.world_length + 20.0:
            if not self._near_intersection(x, 38.0) and not self._near_stop(x, 22.0) and not self._near_bend(x, 20.0):
                r = 6.5 + (idx % 3) * 1.4
                trees.append((x, -(SIDEWALK_OUTER_Y - 7.0), r))
                trees.append((x + 12.0, SIDEWALK_OUTER_Y - 7.0, r))
            x += 48.0
            idx += 1
        return trees

    def _rect(self, x0: float, y0: float, x1: float, y1: float, **kwargs: Any) -> int:
        sx0, sy0 = self.camera.world_to_screen(x0, y0)
        sx1, sy1 = self.camera.world_to_screen(x1, y1)
        return self.canvas.create_rectangle(sx0, sy0, sx1, sy1, **kwargs)

    def _line(self, x0: float, y0: float, x1: float, y1: float, **kwargs: Any) -> int:
        sx0, sy0 = self.camera.world_to_screen(x0, y0)
        sx1, sy1 = self.camera.world_to_screen(x1, y1)
        return self.canvas.create_line(sx0, sy0, sx1, sy1, **kwargs)

    def _oval(self, cx: float, cy: float, rx: float, ry: float, **kwargs: Any) -> int:
        sx0, sy0 = self.camera.world_to_screen(cx - rx, cy - ry)
        sx1, sy1 = self.camera.world_to_screen(cx + rx, cy + ry)
        return self.canvas.create_oval(sx0, sy0, sx1, sy1, **kwargs)

    def draw_static_scene(self) -> None:
        """Redraw the static urban road, intersections, sidewalks, trees, buildings, stops & signal poles."""
        self.canvas.delete("all")
        self.signal_items = []
        if self.corridor.layout_mode == "l_shaped":
            self._draw_static_l_shaped()
            return
        s = self.camera.scale

        min_x = self.corridor.world_min_x - 30.0
        max_x = self.corridor.world_max_x + 30.0

        # 1. Surrounding buildings (north & south)
        b_fills = (PALETTE["building_1"], PALETTE["building_2"], PALETTE["building_3"])
        for x0, y0, x1, y1, color_idx in self._buildings:
            self._rect(x0 + 4, y0 + 4, x1 + 4, y1 + 4, fill=PALETTE["building_shadow"], outline="", tags="static")
            self._rect(
                x0,
                y0,
                x1,
                y1,
                fill=b_fills[color_idx],
                outline=PALETTE["building_roof"],
                width=max(1.0, 1.0 * s),
                tags="static",
            )
            # Inner roof detail
            if (x1 - x0) * s > 18:
                self._rect(x0 + 6, y0 + 6, x1 - 6, y1 - 6, fill="", outline="#b0bec5", width=1, tags="static")

        # 2. Sidewalks (north and south)
        self._rect(min_x, -SIDEWALK_OUTER_Y, max_x, -ROAD_HALF_WIDTH, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], width=1, tags="static")
        self._rect(min_x, ROAD_HALF_WIDTH, max_x, SIDEWALK_OUTER_Y, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], width=1, tags="static")

        # 3. Main 4-lane asphalt roadway
        self._rect(min_x, -ROAD_HALF_WIDTH, max_x, ROAD_HALF_WIDTH, fill=PALETTE["asphalt"], outline="", tags="static")

        # Dedicated bus lane highlight on outer lanes when S2/S5 active
        if self.dedicated_bus_lane:
            lane_div_y = DIVIDER_HALF_WIDTH + LANE_WIDTH
            self._rect(min_x, -ROAD_HALF_WIDTH, max_x, -lane_div_y, fill=PALETTE["asphalt_bus_lane"], outline="", tags="static")
            self._rect(min_x, lane_div_y, max_x, ROAD_HALF_WIDTH, fill=PALETTE["asphalt_bus_lane"], outline="", tags="static")
            for frac in (0.18, 0.50, 0.82):
                bx = frac * self.corridor.world_length
                if not self._near_intersection(bx, 60.0):
                    for direction in ("inbound", "outbound"):
                        ly = self.corridor.lane_y(direction, "outer")
                        sx, sy = self.camera.world_to_screen(bx, ly)
                        self.canvas.create_text(
                            sx, sy, text="BUS LANE", fill="#fb923c", font=("Segoe UI", 6, "bold"), tags="static"
                        )

        # 4. Side intersections (4 cross streets aligned with signalized segments)
        for inter in self.corridor.intersections:
            ix = inter.world_x
            is_t_stem = (
                self.corridor.layout_mode == "t_junction"
                and inter.segment_index == T_JUNCTION_SEGMENT
            )
            if is_t_stem:
                # Level 3 T-Junction: perpendicular south side road only (north sidewalk stays unbroken)
                y_end = ROAD_HALF_WIDTH + SIDE_ROAD_LENGTH
                self._rect(
                    ix - SIDE_ROAD_HALF_WIDTH - 14.0,
                    ROAD_HALF_WIDTH,
                    ix + SIDE_ROAD_HALF_WIDTH + 14.0,
                    y_end,
                    fill=PALETTE["sidewalk"],
                    outline=PALETTE["curb"],
                    width=1,
                    tags="static",
                )
                self._rect(
                    ix - SIDE_ROAD_HALF_WIDTH,
                    ROAD_HALF_WIDTH,
                    ix + SIDE_ROAD_HALF_WIDTH,
                    y_end,
                    fill=PALETTE["asphalt"],
                    outline="",
                    tags="static",
                )
                # Side-road edge lines & yellow center dashed line
                self._line(ix - SIDE_ROAD_HALF_WIDTH + 1.0, ROAD_HALF_WIDTH + 2.0, ix - SIDE_ROAD_HALF_WIDTH + 1.0, y_end, fill=PALETTE["edge_line"], width=max(1.0, 1.3 * s), tags="static")
                self._line(ix + SIDE_ROAD_HALF_WIDTH - 1.0, ROAD_HALF_WIDTH + 2.0, ix + SIDE_ROAD_HALF_WIDTH - 1.0, y_end, fill=PALETTE["edge_line"], width=max(1.0, 1.3 * s), tags="static")
                self._line(ix, ROAD_HALF_WIDTH + CROSSWALK_WIDTH + 2.0, ix, y_end - 4.0, fill="#fbbf24", width=max(1.0, 1.5 * s), dash=(6, 6), tags="static")
                # White stop bar for northbound side-road approach
                self._line(ix + 1.0, SIDE_ROAD_STOP_Y, ix + SIDE_ROAD_HALF_WIDTH - 1.0, SIDE_ROAD_STOP_Y, fill=PALETTE["stop_line"], width=max(2.0, 2.8 * s), tags="static")
                # Side-road signal head beside the northbound stop bar
                sx, sy = self.camera.world_to_screen(ix + SIDE_ROAD_HALF_WIDTH + 8.0, SIDE_ROAD_STOP_Y)
                box_w = max(5.5, 5.5 * s)
                box_h = max(13.0, 13.0 * s)
                lamp_r = max(2.6, 2.8 * s)
                dy_lamp = box_h * 0.56
                self.canvas.create_rectangle(sx - box_w, sy - box_h, sx + box_w, sy + box_h, fill=PALETTE["signal_box"], outline="#64748b", width=1, tags="signal")
                red_id = self.canvas.create_oval(sx - lamp_r, sy - dy_lamp - lamp_r, sx + lamp_r, sy - dy_lamp + lamp_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                amb_id = self.canvas.create_oval(sx - lamp_r, sy - lamp_r, sx + lamp_r, sy + lamp_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                grn_id = self.canvas.create_oval(sx - lamp_r, sy + dy_lamp - lamp_r, sx + lamp_r, sy + dy_lamp + lamp_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                sig0 = inter.signals[0] if inter.signals else {"cycle_min": 1.5, "green_ratio": 0.5}
                self.signal_items.append({
                    "segment_index": int(inter.segment_index),
                    "direction": "side_road",
                    "cycle_min": float(sig0["cycle_min"]),
                    "green_ratio": float(sig0["green_ratio"]),
                    "is_side_road": True,
                    "red_id": red_id,
                    "amber_id": amb_id,
                    "green_id": grn_id,
                })
                # Side-road buildings & trees flanking the perpendicular stem
                b_fills = (PALETTE["building_1"], PALETTE["building_2"], PALETTE["building_3"])
                sy_cursor = SIDEWALK_OUTER_Y + 34.0
                b_idx = 0
                while sy_cursor + 56.0 < y_end - 16.0:
                    bh = 52.0 + (b_idx % 3) * 14.0
                    bw_l = 44.0 + ((b_idx + 1) % 3) * 12.0
                    bw_r = 46.0 + (b_idx % 3) * 12.0
                    bx_l1 = ix - SIDE_ROAD_HALF_WIDTH - 22.0
                    bx_r0 = ix + SIDE_ROAD_HALF_WIDTH + 22.0
                    self._rect(bx_l1 - bw_l + 4, sy_cursor + 4, bx_l1 + 4, sy_cursor + bh + 4, fill=PALETTE["building_shadow"], outline="", tags="static")
                    self._rect(bx_l1 - bw_l, sy_cursor, bx_l1, sy_cursor + bh, fill=b_fills[b_idx % 3], outline=PALETTE["building_roof"], width=max(1.0, 1.0 * s), tags="static")
                    self._rect(bx_r0 + 4, sy_cursor + 4, bx_r0 + bw_r + 4, sy_cursor + bh + 4, fill=PALETTE["building_shadow"], outline="", tags="static")
                    self._rect(bx_r0, sy_cursor, bx_r0 + bw_r, sy_cursor + bh, fill=b_fills[(b_idx + 1) % 3], outline=PALETTE["building_roof"], width=max(1.0, 1.0 * s), tags="static")
                    # Side-road verge trees
                    self._oval(ix - SIDE_ROAD_HALF_WIDTH - 7.0, sy_cursor + bh * 0.5, 6.0, 6.0, fill=PALETTE["tree_canopy"], outline="#366b3d", width=1, tags="static")
                    self._oval(ix + SIDE_ROAD_HALF_WIDTH + 7.0, sy_cursor + bh * 0.5, 6.0, 6.0, fill=PALETTE["tree_canopy"], outline="#366b3d", width=1, tags="static")
                    sy_cursor += bh + 22.0
                    b_idx += 1
                continue

            if self.corridor.layout_mode == "t_junction":
                # Other signalized segments on Level 3 are pedestrian crossings, keeping the T-junction as the hero junction
                continue

            is_x_main = (
                self.corridor.layout_mode == "x_junction"
                and inter.segment_index == X_JUNCTION_SEGMENT
            )
            if is_x_main:
                # Level 4 X-Junction: full symmetric 4-way vertical crossing road (North & South)
                y_top = self.corridor.world_min_y
                y_bot = self.corridor.world_max_y
                self._rect(ix - X_ROAD_HALF_WIDTH - 14.0, y_top, ix + X_ROAD_HALF_WIDTH + 14.0, -ROAD_HALF_WIDTH, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], width=1, tags="static")
                self._rect(ix - X_ROAD_HALF_WIDTH - 14.0, ROAD_HALF_WIDTH, ix + X_ROAD_HALF_WIDTH + 14.0, y_bot, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], width=1, tags="static")
                self._rect(ix - X_ROAD_HALF_WIDTH, y_top, ix + X_ROAD_HALF_WIDTH, y_bot, fill=PALETTE["asphalt"], outline="", tags="static")
                for edge_x in (ix - X_ROAD_HALF_WIDTH + 1.0, ix + X_ROAD_HALF_WIDTH - 1.0):
                    self._line(edge_x, y_top, edge_x, -ROAD_HALF_WIDTH - 2.0, fill=PALETTE["edge_line"], width=max(1.0, 1.3 * s), tags="static")
                    self._line(edge_x, ROAD_HALF_WIDTH + 2.0, edge_x, y_bot, fill=PALETTE["edge_line"], width=max(1.0, 1.3 * s), tags="static")
                self._line(ix, y_top + 4.0, ix, -(ROAD_HALF_WIDTH + CROSSWALK_WIDTH + 2.0), fill="#fbbf24", width=max(1.0, 1.5 * s), dash=(6, 6), tags="static")
                self._line(ix, ROAD_HALF_WIDTH + CROSSWALK_WIDTH + 2.0, ix, y_bot - 4.0, fill="#fbbf24", width=max(1.0, 1.5 * s), dash=(6, 6), tags="static")
                # Vertical stop bars (Southbound at -X_STOP_OFFSET_Y, Northbound at +X_STOP_OFFSET_Y)
                self._line(ix - X_ROAD_HALF_WIDTH + 1.0, -X_STOP_OFFSET_Y, ix - 1.0, -X_STOP_OFFSET_Y, fill=PALETTE["stop_line"], width=max(2.0, 2.8 * s), tags="static")
                self._line(ix + 1.0, X_STOP_OFFSET_Y, ix + X_ROAD_HALF_WIDTH - 1.0, X_STOP_OFFSET_Y, fill=PALETTE["stop_line"], width=max(2.0, 2.8 * s), tags="static")

                # N & S vehicle signal heads (vertical 3-lamp on NW & SE corners, orthogonal stubs)
                sig0 = inter.signals[0] if inter.signals else {"cycle_min": 2.0, "green_ratio": 0.5}
                v_hw = max(3.2, min(7.5, 4.4 * s))
                v_hh = max(7.5, min(20.0, 11.5 * s))
                v_r = max(1.6, min(3.8, 2.2 * s))
                dy_lamp = v_hh * 0.56
                h_hw = max(7.5, min(20.0, 11.5 * s))
                h_hh = max(3.2, min(7.5, 4.4 * s))
                h_r = max(1.6, min(3.8, 2.2 * s))
                dx_lamp = h_hw * 0.56
                p_hw = max(3.6, min(8.0, 4.8 * s))
                p_hh = max(5.2, min(12.0, 7.2 * s))
                p_r = max(1.6, min(3.6, 2.1 * s))
                cx_s, cy_s = self.camera.world_to_screen(ix, 0.0)

                for sx_w, sy_w, lx_w, ly_w, corner in (
                    (ix - X_ROAD_HALF_WIDTH - 8.0, -68.0, ix - X_ROAD_HALF_WIDTH, -68.0, "nw"),
                    (ix + X_ROAD_HALF_WIDTH + 8.0, 68.0, ix + X_ROAD_HALF_WIDTH, 68.0, "se"),
                ):
                    sx, sy = self.camera.world_to_screen(sx_w, sy_w)
                    # Guarantee non-overlapping screen clearance at overview/small-canvas zoom
                    if corner == "nw":
                        sx = min(sx, cx_s - (v_hw + 5.0))
                        sy = min(sy, cy_s - (h_hh + v_hh + 7.0))
                    else:
                        sx = max(sx, cx_s + (v_hw + 5.0))
                        sy = max(sy, cy_s + (h_hh + v_hh + 7.0))
                    lx_s, ly_s = self.camera.world_to_screen(lx_w, ly_w)
                    self.canvas.create_line(sx, sy, lx_s, ly_s, fill="#64748b", width=max(1.0, 1.4 * s), tags="signal")
                    self.canvas.create_rectangle(sx - v_hw, sy - v_hh, sx + v_hw, sy + v_hh, fill=PALETTE["signal_box"], outline="#64748b", width=1, tags="signal")
                    red_id = self.canvas.create_oval(sx - v_r, sy - dy_lamp - v_r, sx + v_r, sy - dy_lamp + v_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                    amb_id = self.canvas.create_oval(sx - v_r, sy - v_r, sx + v_r, sy + v_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                    grn_id = self.canvas.create_oval(sx - v_r, sy + dy_lamp - v_r, sx + v_r, sy + dy_lamp + v_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                    self.signal_items.append({
                        "segment_index": int(inter.segment_index),
                        "direction": "x_ns",
                        "cycle_min": float(sig0["cycle_min"]),
                        "green_ratio": float(sig0["green_ratio"]),
                        "is_x_ns": True,
                        "red_id": red_id,
                        "amber_id": amb_id,
                        "green_id": grn_id,
                    })

                # Phase 2 (R3 E->S Protected Left): horizontal 3-lamp on East median nose
                r3_x, r3_y = ix + 62.0, 0.0
                sx, sy = self.camera.world_to_screen(r3_x, r3_y)
                sx = max(sx, cx_s + (h_hw + 8.0))
                sb_sx, sb_sy = self.camera.world_to_screen(ix + X_STOP_OFFSET_X, 0.0)
                self.canvas.create_line(sb_sx, sb_sy, sx, sy, fill="#64748b", width=max(1.0, 1.3 * s), tags="signal")
                self.canvas.create_rectangle(sx - h_hw, sy - h_hh, sx + h_hw, sy + h_hh, fill=PALETTE["signal_box"], outline="#38bdf8", width=1.2, tags="signal")
                red_id = self.canvas.create_oval(sx - dx_lamp - h_r, sy - h_r, sx - dx_lamp + h_r, sy + h_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                amb_id = self.canvas.create_oval(sx - h_r, sy - h_r, sx + h_r, sy + h_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                grn_id = self.canvas.create_oval(sx + dx_lamp - h_r, sy - h_r, sx + dx_lamp + h_r, sy + h_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                self.canvas.create_text(sx, sy - h_hh - 5, text="◄ L", fill="#38bdf8", font=("Consolas", 6, "bold"), tags="signal")
                self.signal_items.append({
                    "segment_index": int(inter.segment_index),
                    "direction": "x_r3_ib",
                    "cycle_min": float(sig0["cycle_min"]),
                    "green_ratio": float(sig0["green_ratio"]),
                    "is_x_r3_ib": True,
                    "red_id": red_id,
                    "amber_id": amb_id,
                    "green_id": grn_id,
                })

                # Phase 4 (All-Pedestrian Scramble): distinct 2-lamp pedestrian box on SE sidewalk
                ped_x, ped_y = ix + 78.0, ROAD_HALF_WIDTH + 13.0
                sx, sy = self.camera.world_to_screen(ped_x, ped_y)
                sx = max(sx, cx_s + (2.0 * v_hw + p_hw + 12.0))
                sy = max(sy, cy_s + (h_hh + p_hh + 7.0))
                curb_sx, curb_sy = self.camera.world_to_screen(ped_x, ROAD_HALF_WIDTH)
                self.canvas.create_line(sx, sy, curb_sx, curb_sy, fill="#64748b", width=max(1.0, 1.3 * s), tags="signal")
                self.canvas.create_rectangle(sx - p_hw, sy - p_hh, sx + p_hw, sy + p_hh, fill="#1e293b", outline="#e2e8f0", width=1.2, tags="signal")
                ped_red_id = self.canvas.create_oval(sx - p_r, sy - p_hh * 0.44 - p_r, sx + p_r, sy - p_hh * 0.44 + p_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                ped_grn_id = self.canvas.create_oval(sx - p_r, sy + p_hh * 0.44 - p_r, sx + p_r, sy + p_hh * 0.44 + p_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                self.canvas.create_text(sx, sy + p_hh + 6, text="PED", fill="#e2e8f0", font=("Consolas", 6, "bold"), tags="signal")
                self.signal_items.append({
                    "segment_index": int(inter.segment_index),
                    "direction": "x_ped",
                    "cycle_min": float(sig0["cycle_min"]),
                    "green_ratio": float(sig0["green_ratio"]),
                    "is_x_ped": True,
                    "red_id": ped_red_id,
                    "amber_id": None,
                    "green_id": ped_grn_id,
                })

                # Flanking buildings & trees on both North and South legs
                b_fills = (PALETTE["building_1"], PALETTE["building_2"], PALETTE["building_3"])
                for leg_sign in (-1.0, 1.0):
                    sy_cur = SIDEWALK_OUTER_Y + 34.0
                    b_idx = 0
                    while sy_cur + 56.0 < abs(y_bot) - 16.0:
                        bh = 52.0 + (b_idx % 3) * 14.0
                        y0 = leg_sign * sy_cur
                        y1 = leg_sign * (sy_cur + bh)
                        ry0, ry1 = min(y0, y1), max(y0, y1)
                        bw_l = 44.0 + ((b_idx + 1) % 3) * 12.0
                        bw_r = 46.0 + (b_idx % 3) * 12.0
                        bx_l1 = ix - X_ROAD_HALF_WIDTH - 22.0
                        bx_r0 = ix + X_ROAD_HALF_WIDTH + 22.0
                        self._rect(bx_l1 - bw_l + 4, ry0 + 4, bx_l1 + 4, ry1 + 4, fill=PALETTE["building_shadow"], outline="", tags="static")
                        self._rect(bx_l1 - bw_l, ry0, bx_l1, ry1, fill=b_fills[b_idx % 3], outline=PALETTE["building_roof"], width=max(1.0, 1.0 * s), tags="static")
                        self._rect(bx_r0 + 4, ry0 + 4, bx_r0 + bw_r + 4, ry1 + 4, fill=PALETTE["building_shadow"], outline="", tags="static")
                        self._rect(bx_r0, ry0, bx_r0 + bw_r, ry1, fill=b_fills[(b_idx + 1) % 3], outline=PALETTE["building_roof"], width=max(1.0, 1.0 * s), tags="static")
                        ty = 0.5 * (ry0 + ry1)
                        self._oval(ix - X_ROAD_HALF_WIDTH - 7.0, ty, 6.0, 6.0, fill=PALETTE["tree_canopy"], outline="#366b3d", width=1, tags="static")
                        self._oval(ix + X_ROAD_HALF_WIDTH + 7.0, ty, 6.0, 6.0, fill=PALETTE["tree_canopy"], outline="#366b3d", width=1, tags="static")
                        sy_cur += bh + 22.0
                        b_idx += 1
                continue

            if self.corridor.layout_mode == "x_junction":
                continue

            # Standard cross-street sidewalks
            self._rect(
                ix - INTERSECTION_HALF_WIDTH - 14.0,
                -190.0,
                ix + INTERSECTION_HALF_WIDTH + 14.0,
                -ROAD_HALF_WIDTH,
                fill=PALETTE["sidewalk"],
                outline=PALETTE["curb"],
                width=1,
                tags="static",
            )
            self._rect(
                ix - INTERSECTION_HALF_WIDTH - 14.0,
                ROAD_HALF_WIDTH,
                ix + INTERSECTION_HALF_WIDTH + 14.0,
                190.0,
                fill=PALETTE["sidewalk"],
                outline=PALETTE["curb"],
                width=1,
                tags="static",
            )
            # Cross-street asphalt
            self._rect(
                ix - INTERSECTION_HALF_WIDTH,
                -190.0,
                ix + INTERSECTION_HALF_WIDTH,
                190.0,
                fill=PALETTE["asphalt"],
                outline="",
                tags="static",
            )
            # Side-street center dashed yellow line
            self._line(ix, -185.0, ix, -ROAD_HALF_WIDTH - CROSSWALK_WIDTH, fill="#fbbf24", width=max(1.0, 1.5 * s), dash=(6, 6), tags="static")
            self._line(ix, ROAD_HALF_WIDTH + CROSSWALK_WIDTH, ix, 185.0, fill="#fbbf24", width=max(1.0, 1.5 * s), dash=(6, 6), tags="static")

        # 5. Lane markings & physical central divider (broken cleanly at intersections)
        inter_xs = [inter.world_x for inter in self.corridor.intersections]
        cut_half_w = X_ROAD_HALF_WIDTH if self.corridor.layout_mode == "x_junction" else INTERSECTION_HALF_WIDTH
        spans: list[tuple[float, float]] = []
        cursor = min_x
        for ix in inter_xs:
            left_end = ix - cut_half_w - CROSSWALK_WIDTH
            if left_end > cursor:
                spans.append((cursor, left_end))
            cursor = ix + cut_half_w + CROSSWALK_WIDTH
        if cursor < max_x:
            spans.append((cursor, max_x))

        lane_div_y = DIVIDER_HALF_WIDTH + LANE_WIDTH
        for x0, x1 in spans:
            # Outer white edge lines (north edge stays continuous across T-junction stem)
            if self.corridor.layout_mode != "t_junction":
                self._line(x0, -ROAD_HALF_WIDTH + 1.0, x1, -ROAD_HALF_WIDTH + 1.0, fill=PALETTE["edge_line"], width=max(1.0, 1.4 * s), tags="static")
            self._line(x0, ROAD_HALF_WIDTH - 1.0, x1, ROAD_HALF_WIDTH - 1.0, fill=PALETTE["edge_line"], width=max(1.0, 1.4 * s), tags="static")

            # Dashed lane dividers (between inner and outer lanes in each direction)
            dash_color = PALETTE["bus_lane_stripe"] if self.dedicated_bus_lane else PALETTE["lane_dash"]
            self._line(x0, -lane_div_y, x1, -lane_div_y, fill=dash_color, width=max(1.0, 1.3 * s), dash=(8, 8), tags="static")
            self._line(x0, lane_div_y, x1, lane_div_y, fill=dash_color, width=max(1.0, 1.3 * s), dash=(8, 8), tags="static")

            # Physical central divider (curbed median + landscaped strip)
            self._rect(x0, -DIVIDER_HALF_WIDTH, x1, DIVIDER_HALF_WIDTH, fill=PALETTE["divider_curb"], outline="#64748b", width=1, tags="static")
            self._rect(x0 + 2.0, -DIVIDER_HALF_WIDTH + 2.5, x1 - 2.0, DIVIDER_HALF_WIDTH - 2.5, fill=PALETTE["divider_fill"], outline="", tags="static")

        if self.corridor.layout_mode == "t_junction":
            # Continuous north white edge line across the T-junction (no north road opening)
            t_inter = self.corridor.intersection_by_segment.get(T_JUNCTION_SEGMENT)
            t_x = t_inter.world_x if t_inter is not None else -9999.0
            north_spans = []
            cur = min_x
            for inter in self.corridor.intersections:
                if inter.segment_index == T_JUNCTION_SEGMENT:
                    continue
                le = inter.world_x - INTERSECTION_HALF_WIDTH - CROSSWALK_WIDTH
                if le > cur:
                    north_spans.append((cur, le))
                cur = inter.world_x + INTERSECTION_HALF_WIDTH + CROSSWALK_WIDTH
            if cur < max_x:
                north_spans.append((cur, max_x))
            for x0, x1 in north_spans:
                self._line(x0, -ROAD_HALF_WIDTH + 1.0, x1, -ROAD_HALF_WIDTH + 1.0, fill=PALETTE["edge_line"], width=max(1.0, 1.4 * s), tags="static")

        # Direction arrows on lanes
        if self.corridor.layout_mode == "x_junction":
            from visualization.level4_network import NS_LANE_OFFSET

            # Symmetric arrows on West & East arms (midway between stops ±96, ±448, ±800)
            for ax in (-620.0, -270.0, 270.0, 620.0):
                for lane in ("inner", "outer"):
                    self._draw_lane_arrow(ax, self.corridor.lane_y("outbound", lane), 1.0)
                    self._draw_lane_arrow(ax, self.corridor.lane_y("inbound", lane), -1.0)
            # Symmetric arrows on North & South arms (Southbound +Y on -NS_LANE_OFFSET, Northbound -Y on +NS_LANE_OFFSET)
            for ay in (-620.0, -270.0, 270.0, 620.0):
                self._draw_lane_arrow_vertical(-NS_LANE_OFFSET, ay, 1.0)
                self._draw_lane_arrow_vertical(NS_LANE_OFFSET, ay, -1.0)
        else:
            for frac in (0.12, 0.36, 0.64, 0.88):
                ax = frac * self.corridor.world_length
                if self._near_intersection(ax, 45.0):
                    continue
                for lane in ("inner", "outer"):
                    # Outbound (+X)
                    oy = self.corridor.lane_y("outbound", lane)
                    self._draw_lane_arrow(ax, oy, 1.0)
                    # Inbound (-X)
                    iy = self.corridor.lane_y("inbound", lane)
                    self._draw_lane_arrow(ax, iy, -1.0)

        # 6. Crosswalks, stop lines, and bidirectional traffic signal heads
        for inter in self.corridor.intersections:
            self._draw_intersection_markings_and_signals(inter)

        # 7. Street trees
        for tx, ty, tr in self._trees:
            self._oval(tx + 2.0, ty + 2.0, tr, tr, fill=PALETTE["tree_shadow"], outline="", tags="static")
            self._oval(tx, ty, tr, tr, fill=PALETTE["tree_canopy"], outline="#366b3d", width=1, tags="static")
            self._oval(tx - tr * 0.25, ty - tr * 0.25, tr * 0.45, tr * 0.45, fill=PALETTE["tree_highlight"], outline="", tags="static")

        # 8. All 20 Bus Stops (ST01-ST20)
        self._draw_bus_stops()

    def _draw_lane_arrow(self, wx: float, wy: float, dir_sign: float) -> None:
        pts = [
            self.camera.world_to_screen(wx + dir_sign * 10.0, wy),
            self.camera.world_to_screen(wx - dir_sign * 6.0, wy - 4.5),
            self.camera.world_to_screen(wx - dir_sign * 6.0, wy + 4.5),
        ]
        flat = [c for pt in pts for c in pt]
        self.canvas.create_polygon(*flat, fill="#94a3b8", outline="", tags="static")

    def _draw_lane_arrow_vertical(self, wx: float, wy: float, dir_sign: float) -> None:
        pts = [
            self.camera.world_to_screen(wx, wy + dir_sign * 10.0),
            self.camera.world_to_screen(wx - 4.5, wy - dir_sign * 6.0),
            self.camera.world_to_screen(wx + 4.5, wy - dir_sign * 6.0),
        ]
        flat = [c for pt in pts for c in pt]
        self.canvas.create_polygon(*flat, fill="#94a3b8", outline="", tags="static")

    def _draw_intersection_markings_and_signals(self, inter: Any) -> None:
        ix = inter.world_x
        s = self.camera.scale
        cross_half_w = X_ROAD_HALF_WIDTH if self.corridor.layout_mode == "x_junction" else INTERSECTION_HALF_WIDTH

        # Zebra crosswalks on west & east sides of the cross-street
        for cx_x0 in (ix - cross_half_w - CROSSWALK_WIDTH, ix + cross_half_w):
            y = -ROAD_HALF_WIDTH + 4.0
            while y < ROAD_HALF_WIDTH - 4.0:
                if abs(y) > DIVIDER_HALF_WIDTH:
                    self._rect(cx_x0 + 1.5, y, cx_x0 + CROSSWALK_WIDTH - 1.5, y + 4.5, fill=PALETTE["crosswalk"], outline="", tags="static")
                y += 9.0

        # Zebra crosswalks on north & south cross-street approaches (omit north on T-junction stem)
        is_t_stem = (
            self.corridor.layout_mode == "t_junction"
            and inter.segment_index == T_JUNCTION_SEGMENT
        )
        approaches = (ROAD_HALF_WIDTH,) if is_t_stem else (-ROAD_HALF_WIDTH - CROSSWALK_WIDTH, ROAD_HALF_WIDTH)
        for cy_y0 in approaches:
            cw_half = SIDE_ROAD_HALF_WIDTH if is_t_stem else cross_half_w
            x = ix - cw_half + 4.0
            while x < ix + cw_half - 4.0:
                self._rect(x, cy_y0 + 1.5, x + 4.5, cy_y0 + CROSSWALK_WIDTH - 1.5, fill=PALETTE["crosswalk"], outline="", tags="static")
                x += 9.0

        # Crisp white stop lines across both lanes for each direction
        stop_w = max(2.0, 3.0 * s)
        self._line(inter.outbound_stop_line_x, DIVIDER_HALF_WIDTH + 1.0, inter.outbound_stop_line_x, ROAD_HALF_WIDTH - 1.0, fill=PALETTE["stop_line"], width=stop_w, tags="static")
        self._line(inter.inbound_stop_line_x, -ROAD_HALF_WIDTH + 1.0, inter.inbound_stop_line_x, -DIVIDER_HALF_WIDTH - 1.0, fill=PALETTE["stop_line"], width=stop_w, tags="static")

        # Signal heads mounted beside each stop line
        for sig in inter.signals:
            direction = str(sig["direction"])
            if self.corridor.layout_mode == "x_junction":
                # Level 4 EW signals: horizontal 3-lamp heads with orthogonal L-masts
                h_hw = max(7.5, min(20.0, 11.5 * s))
                h_hh = max(3.2, min(7.5, 4.4 * s))
                h_r = max(1.6, min(3.8, 2.2 * s))
                dx_lamp = h_hw * 0.56
                cx_s, cy_s = self.camera.world_to_screen(ix, 0.0)
                if direction == "outbound":
                    hx = inter.outbound_stop_line_x - 17.0
                    hy = ROAD_HALF_WIDTH + 13.0
                    sx, sy = self.camera.world_to_screen(hx, hy)
                    sx = min(sx, cx_s - (h_hw + 8.0))
                    sy = max(sy, cy_s + (h_hh + 7.0))
                    sb_sx, sb_sy = self.camera.world_to_screen(inter.outbound_stop_line_x, ROAD_HALF_WIDTH)
                    self.canvas.create_line(sx, sy, sb_sx, sy, fill="#64748b", width=max(1.0, 1.4 * s), tags="signal")
                    self.canvas.create_line(sb_sx, sy, sb_sx, sb_sy, fill="#64748b", width=max(1.0, 1.4 * s), tags="signal")
                else:
                    hx = inter.inbound_stop_line_x + 17.0
                    hy = -(ROAD_HALF_WIDTH + 13.0)
                    sx, sy = self.camera.world_to_screen(hx, hy)
                    sx = max(sx, cx_s + (h_hw + 8.0))
                    sy = min(sy, cy_s - (2.0 * h_hh + 7.0))
                    sb_sx, sb_sy = self.camera.world_to_screen(inter.inbound_stop_line_x, -ROAD_HALF_WIDTH)
                    self.canvas.create_line(sx, sy, sb_sx, sy, fill="#64748b", width=max(1.0, 1.4 * s), tags="signal")
                    self.canvas.create_line(sb_sx, sy, sb_sx, sb_sy, fill="#64748b", width=max(1.0, 1.4 * s), tags="signal")

                self.canvas.create_rectangle(
                    sx - h_hw, sy - h_hh, sx + h_hw, sy + h_hh,
                    fill=PALETTE["signal_box"], outline="#64748b", width=1, tags="signal",
                )
                red_id = self.canvas.create_oval(sx - dx_lamp - h_r, sy - h_r, sx - dx_lamp + h_r, sy + h_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                amb_id = self.canvas.create_oval(sx - h_r, sy - h_r, sx + h_r, sy + h_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                grn_id = self.canvas.create_oval(sx + dx_lamp - h_r, sy - h_r, sx + dx_lamp + h_r, sy + h_r, fill=PALETTE["signal_off"], outline="", tags="signal")
            else:
                if direction == "outbound":
                    hx = inter.outbound_stop_line_x
                    hy = ROAD_HALF_WIDTH + 14.0
                else:
                    hx = inter.inbound_stop_line_x
                    hy = -(ROAD_HALF_WIDTH + 14.0)

                sx, sy = self.camera.world_to_screen(hx, hy)
                # Fixed minimum pixel size so signals stay clearly visible even when zoomed out
                box_w = max(5.5, 5.5 * s)
                box_h = max(13.0, 13.0 * s)
                lamp_r = max(2.6, 2.8 * s)
                dy_lamp = box_h * 0.56

                self.canvas.create_rectangle(
                    sx - box_w, sy - box_h, sx + box_w, sy + box_h,
                    fill=PALETTE["signal_box"], outline="#64748b", width=1, tags="signal",
                )
                red_id = self.canvas.create_oval(
                    sx - lamp_r, sy - dy_lamp - lamp_r, sx + lamp_r, sy - dy_lamp + lamp_r,
                    fill=PALETTE["signal_off"], outline="", tags="signal",
                )
                amb_id = self.canvas.create_oval(
                    sx - lamp_r, sy - lamp_r, sx + lamp_r, sy + lamp_r,
                    fill=PALETTE["signal_off"], outline="", tags="signal",
                )
                grn_id = self.canvas.create_oval(
                    sx - lamp_r, sy + dy_lamp - lamp_r, sx + lamp_r, sy + dy_lamp + lamp_r,
                    fill=PALETTE["signal_off"], outline="", tags="signal",
                )
            self.signal_items.append(
                {
                    "segment_index": int(sig["segment_index"]),
                    "direction": direction,
                    "cycle_min": float(sig["cycle_min"]),
                    "green_ratio": float(sig["green_ratio"]),
                    "red_id": red_id,
                    "amber_id": amb_id,
                    "green_id": grn_id,
                }
            )

    def _draw_bus_stops(self) -> None:
        s = self.camera.scale
        font_sz = 7 if self.camera.zoom < 1.5 else 8
        for stop in self.corridor.stops:
            wx = stop.world_x
            wy = getattr(stop, "world_y", 0.0)
            if getattr(stop, "arm", "EW") in ("N", "S"):
                # Vertical arm stops (N03..N01, S01..S03): paired curb pads on W/E sidewalks
                for sign in (1.0, -1.0):
                    bay_x0 = sign * (X_ROAD_HALF_WIDTH - 2.0)
                    bay_x1 = sign * (X_ROAD_HALF_WIDTH + 9.0)
                    self._rect(
                        min(bay_x0, bay_x1), wy - 15.0, max(bay_x0, bay_x1), wy + 15.0,
                        fill=PALETTE["stop_pad"], outline="#e2e8f0", width=1, tags="static",
                    )
                    sh_x = sign * (X_ROAD_HALF_WIDTH + 13.0)
                    self._rect(
                        sh_x - 3.5, wy - 11.0, sh_x + 3.5, wy + 11.0,
                        fill=PALETTE["stop_shelter"], outline="#ffffff", width=1, tags="static",
                    )
                bx, by = self.camera.world_to_screen(X_ROAD_HALF_WIDTH + 28.0, wy)
                bw = 17 if font_sz == 7 else 20
                bh = 7 if font_sz == 7 else 8
                self.canvas.create_rectangle(
                    bx - bw, by - bh, bx + bw, by + bh,
                    fill=PALETTE["stop_badge_bg"],
                    outline=PALETTE["terminal_outline"] if stop.is_terminal else "#475569",
                    width=1.4 if stop.is_terminal else 1.0,
                    tags="static",
                )
                self.canvas.create_text(
                    bx, by, text=stop.stop_id, fill=PALETTE["stop_badge_fg"],
                    font=("Consolas", font_sz, "bold"), tags="static",
                )
                continue
            # Outbound & inbound shelters on sidewalks + curbside bay markings
            for sign in (1.0, -1.0):
                bay_y0 = sign * (ROAD_HALF_WIDTH - 2.0)
                bay_y1 = sign * (ROAD_HALF_WIDTH + 9.0)
                self._rect(
                    wx - 15.0,
                    min(bay_y0, bay_y1),
                    wx + 15.0,
                    max(bay_y0, bay_y1),
                    fill=PALETTE["stop_pad"],
                    outline="#e2e8f0",
                    width=1,
                    tags="static",
                )
                sh_y = sign * (ROAD_HALF_WIDTH + 13.0)
                self._rect(
                    wx - 11.0,
                    sh_y - 3.5,
                    wx + 11.0,
                    sh_y + 3.5,
                    fill=PALETTE["stop_shelter"],
                    outline="#ffffff",
                    width=1,
                    tags="static",
                )

            # Stop ID badge: alternate north/south when zoomed out to prevent crowding
            if stop.is_terminal or stop.stop_index % 2 == 0:
                bx, by = self.camera.world_to_screen(wx, -(SIDEWALK_OUTER_Y + 6.0))
            else:
                bx, by = self.camera.world_to_screen(wx, SIDEWALK_OUTER_Y + 6.0)
            bw = 17 if font_sz == 7 else 20
            bh = 7 if font_sz == 7 else 8
            self.canvas.create_rectangle(
                bx - bw, by - bh, bx + bw, by + bh,
                fill=PALETTE["stop_badge_bg"],
                outline=PALETTE["terminal_outline"] if stop.is_terminal else "#475569",
                width=1.4 if stop.is_terminal else 1.0,
                tags="static",
            )
            self.canvas.create_text(
                bx, by,
                text=stop.stop_id,
                fill=PALETTE["stop_badge_fg"],
                font=("Consolas", font_sz, "bold"),
                tags="static",
            )

    def update_signals(self, time_min: float) -> None:
        l4_state = None
        if self.corridor.layout_mode == "x_junction":
            from visualization.level4_network import evaluate_level4_signal_phases

            l4_state = evaluate_level4_signal_phases(time_min)

        for sig in self.signal_items:
            if sig.get("is_x_r3_ib") and l4_state is not None:
                phase = l4_state.r3_ib_phase
            elif sig.get("is_x_ped") and l4_state is not None:
                phase = l4_state.ped_phase
            elif sig.get("is_x_ns"):
                phase = (
                    l4_state.ns_phase
                    if l4_state is not None
                    else evaluate_x_junction_phases(
                        time_min, sig["cycle_min"], sig["green_ratio"], phase_controlled=self.phase_controlled
                    )[1]
                )
            elif sig.get("is_x_ew") or (
                self.corridor.layout_mode == "x_junction" and sig["segment_index"] == X_JUNCTION_SEGMENT
            ):
                phase = (
                    l4_state.ew_phase
                    if l4_state is not None
                    else evaluate_x_junction_phases(
                        time_min, sig["cycle_min"], sig["green_ratio"], phase_controlled=self.phase_controlled
                    )[0]
                )
            elif sig.get("is_side_road"):
                phase = evaluate_side_road_signal_phase(
                    time_min,
                    sig["segment_index"],
                    sig["cycle_min"],
                    sig["green_ratio"],
                    phase_controlled=self.phase_controlled,
                )
            else:
                phase = evaluate_signal_phase(
                    time_min,
                    sig["segment_index"],
                    sig["direction"],
                    sig["cycle_min"],
                    sig["green_ratio"],
                    phase_controlled=self.phase_controlled,
                )
            self.canvas.itemconfigure(
                sig["red_id"],
                fill=PALETTE["signal_red"] if phase == "red" else PALETTE["signal_off"],
            )
            if sig.get("amber_id") is not None:
                self.canvas.itemconfigure(
                    sig["amber_id"],
                    fill=PALETTE["signal_amber"]
                    if phase == "amber"
                    else (PALETTE["signal_avg"] if phase == "average_delay" else PALETTE["signal_off"]),
                )
            self.canvas.itemconfigure(
                sig["green_id"],
                fill=PALETTE["signal_green"] if phase == "green" else PALETTE["signal_off"],
            )

    def render_dynamic_frame(
        self,
        time_min: float,
        bus_states: list[BusFrameState],
        cars: list[VisualCar],
        stop_queues: dict[str, tuple[int, int]],
        side_cars: list[SideRoadCar] | None = None,
        x_cars: list[XJunctionCar] | None = None,
    ) -> None:
        """Update signal colors and redraw dynamic vehicles & waiting passenger queues."""
        self.update_signals(time_min)
        self.canvas.delete("dynamic")

        self._draw_stop_queues(stop_queues)
        for car in cars:
            self._draw_car(car)
        if side_cars:
            for scar in side_cars:
                self._draw_side_road_car(scar)
        if x_cars:
            for xcar in x_cars:
                self._draw_x_junction_car(xcar)

        # Assign non-overlapping terminal parking slots per (stop_id, direction)
        terminal_slots: dict[str, int] = {}
        grouped: dict[tuple[str, str], list[BusFrameState]] = {}
        for bus in bus_states:
            if bus.status in ("layover", "finished") or (
                bus.status == "dwelling" and bus.current_stop_id in ("ST01", "ST20", "W03", "E03", "N03", "S03")
            ):
                key = (str(bus.current_stop_id or ""), bus.direction)
                grouped.setdefault(key, []).append(bus)
        for group in grouped.values():
            group.sort(key=lambda b: b.bus_id)
            for slot_idx, bus in enumerate(group):
                terminal_slots[bus.bus_id] = slot_idx

        for bus in bus_states:
            self._draw_bus(bus, terminal_slot=terminal_slots.get(bus.bus_id, 0))

    def _draw_stop_queues(self, stop_queues: dict[str, tuple[int, int]]) -> None:
        if self.corridor.layout_mode == "l_shaped":
            self._draw_stop_queues_oriented(stop_queues)
            return
        for stop in self.corridor.stops:
            out_q, in_q = stop_queues.get(stop.stop_id, (0, 0))
            for q_count, sign in ((out_q, 1.0), (in_q, -1.0)):
                if q_count <= 0:
                    continue
                sx, sy = self.camera.world_to_screen(stop.world_x, sign * (ROAD_HALF_WIDTH + 22.0))
                # Draw small waiting passenger dots (up to 6) + count pill
                dots = min(6, q_count)
                for d in range(dots):
                    dx = (d - (dots - 1) * 0.5) * 4.5
                    self.canvas.create_oval(
                        sx + dx - 1.8, sy - 1.8, sx + dx + 1.8, sy + 1.8,
                        fill="#facc15", outline="#0f172a", width=0.6, tags="dynamic",
                    )
                pill_y = sy + sign * 10.0
                self.canvas.create_rectangle(
                    sx - 24, pill_y - 6, sx + 24, pill_y + 6,
                    fill=PALETTE["queue_bg"], outline="#facc15", width=0.8, tags="dynamic",
                )
                self.canvas.create_text(
                    sx, pill_y,
                    text=f"{q_count} waiting",
                    fill=PALETTE["queue_fg"],
                    font=("Consolas", 6, "bold"),
                    tags="dynamic",
                )

    def _draw_x_junction_car(self, car: XJunctionCar) -> None:
        sx, sy = self.camera.world_to_screen(car.world_x, car.world_y)
        s = self.camera.scale
        hl = max(5.5, CAR_HALF_LENGTH * s)
        hw = max(2.8, 4.4 * s)
        hx, hy = car.heading_x, car.heading_y
        nx, ny = -hy, hx

        fill = CAR_COLORS[car.color_index % len(CAR_COLORS)]
        self._draw_oriented_screen_box(
            sx, sy, hx, hy, -hl, hl, -hw, hw,
            fill=fill, outline="#1e293b", width=1.0, tags="dynamic",
        )
        self._draw_oriented_screen_box(
            sx, sy, hx, hy, hl * 0.15, hl * 0.58, -hw * 0.72, hw * 0.72,
            fill="#cbd5e1", outline="", tags="dynamic",
        )
        brake_color = "#ff2e2e" if (car.waiting_at_signal or car.waiting_in_queue) else "#991b1b"
        for b_off in (-hw * 0.55, hw * 0.55):
            rx = sx - hx * hl + nx * b_off
            ry = sy - hy * hl + ny * b_off
            self.canvas.create_oval(
                rx - 1.3, ry - 1.3, rx + 1.3, ry + 1.3,
                fill=brake_color, outline="", tags="dynamic",
            )

    def _draw_side_road_car(self, car: SideRoadCar) -> None:
        sx, sy = self.camera.world_to_screen(car.world_x, car.world_y)
        s = self.camera.scale
        hl = max(5.5, CAR_HALF_LENGTH * s)
        hw = max(2.8, 4.4 * s)
        hx, hy = car.heading_x, car.heading_y
        nx, ny = -hy, hx

        fill = CAR_COLORS[car.color_index % len(CAR_COLORS)]
        self._draw_oriented_screen_box(
            sx, sy, hx, hy, -hl, hl, -hw, hw,
            fill=fill, outline="#1e293b", width=1.0, tags="dynamic",
        )
        self._draw_oriented_screen_box(
            sx, sy, hx, hy, hl * 0.15, hl * 0.58, -hw * 0.72, hw * 0.72,
            fill="#cbd5e1", outline="", tags="dynamic",
        )
        brake_color = "#ff2e2e" if (car.waiting_at_signal or car.waiting_in_queue) else "#991b1b"
        for b_off in (-hw * 0.55, hw * 0.55):
            rx = sx - hx * hl + nx * b_off
            ry = sy - hy * hl + ny * b_off
            self.canvas.create_oval(
                rx - 1.3, ry - 1.3, rx + 1.3, ry + 1.3,
                fill=brake_color, outline="", tags="dynamic",
            )

    def _draw_car(self, car: VisualCar) -> None:
        if self.corridor.layout_mode == "l_shaped":
            self._draw_car_oriented(car)
            return
        wy = self.corridor.lane_y(car.direction, car.lane)
        sx, sy = self.camera.world_to_screen(car.world_x, wy)
        s = self.camera.scale
        hl = max(5.5, CAR_HALF_LENGTH * s)
        hw = max(2.8, 4.4 * s)
        dir_sign = 1.0 if car.direction == "outbound" else -1.0

        fill = CAR_COLORS[car.color_index % len(CAR_COLORS)]
        self.canvas.create_rectangle(
            sx - hl, sy - hw, sx + hl, sy + hw,
            fill=fill, outline="#1e293b", width=1.0, tags="dynamic",
        )
        # Windshield
        wx0 = sx + dir_sign * hl * 0.15
        wx1 = sx + dir_sign * hl * 0.58
        self.canvas.create_rectangle(
            min(wx0, wx1), sy - hw * 0.72, max(wx0, wx1), sy + hw * 0.72,
            fill="#cbd5e1", outline="", tags="dynamic",
        )
        # Brake lights glow bright red when stopped at signal or in queue
        brake_color = "#ff2e2e" if (car.waiting_at_signal or car.waiting_in_queue) else "#991b1b"
        rx = sx - dir_sign * hl
        for dy in (-hw * 0.55, hw * 0.55):
            self.canvas.create_oval(
                rx - 1.3, sy + dy - 1.3, rx + 1.3, sy + dy + 1.3,
                fill=brake_color, outline="", tags="dynamic",
            )

    def _draw_bus(self, bus: BusFrameState, *, terminal_slot: int = 0) -> None:
        if self.corridor.layout_mode == "l_shaped":
            self._draw_bus_oriented(bus, terminal_slot=terminal_slot)
            return
        if self.corridor.layout_mode == "x_junction":
            self._draw_level4_bus(bus, terminal_slot=terminal_slot)
            return
        terminal_parked = bus.status in ("layover", "finished") or (
            bus.status == "dwelling" and bus.current_stop_id in ("ST01", "ST20")
        )
        wx = bus.world_x
        wy = bus.world_y
        dir_sign = 1.0 if bus.direction == "outbound" else -1.0

        if terminal_parked:
            # Spread multiple buses waiting at the same terminal neatly along the bay
            wx += dir_sign * terminal_slot * (BUS_HALF_LENGTH * 2.35)

        sx, sy = self.camera.world_to_screen(wx, wy)
        s = self.camera.scale
        hl = max(6.5, BUS_HALF_LENGTH * s)
        hw = max(3.6, 6.4 * s)

        # Keep front bumper precisely aligned at the stop line at all zoom levels
        # and prevent min-size screen clamping from overshooting a red stop line on approach.
        if bus.waiting_at_signal and bus.signal_segment_index is not None:
            inter = self.corridor.intersection_by_segment.get(bus.signal_segment_index)
            if inter is not None:
                stop_line_x = (
                    inter.outbound_stop_line_x
                    if bus.direction == "outbound"
                    else inter.inbound_stop_line_x
                )
                stop_line_sx, _ = self.camera.world_to_screen(stop_line_x, wy)
                sx = stop_line_sx - dir_sign * (hl + 0.5)
        elif bus.status == "in_transit" and self.phase_controlled and hl > BUS_HALF_LENGTH * s:
            ordered_inters = (
                self.corridor.intersections
                if bus.direction == "outbound"
                else reversed(self.corridor.intersections)
            )
            for inter in ordered_inters:
                stop_line_x = (
                    inter.outbound_stop_line_x
                    if bus.direction == "outbound"
                    else inter.inbound_stop_line_x
                )
                # Only clamp if the bus's world front bumper has not yet passed the stop line
                world_front = wx + dir_sign * BUS_HALF_LENGTH
                if (stop_line_x - world_front) * dir_sign >= -0.5:
                    stop_line_sx, _ = self.camera.world_to_screen(stop_line_x, wy)
                    if (stop_line_sx - (sx + dir_sign * hl)) * dir_sign < 0.5:
                        sx = stop_line_sx - dir_sign * (hl + 0.5)
                    break

        status_color = {
            "in_transit": PALETTE["bus_transit"],
            "dwelling": PALETTE["bus_dwelling"],
            "layover": PALETTE["bus_layover"],
            "finished": PALETTE["bus_finished"],
        }.get(bus.status, PALETTE["bus_transit"])

        # Highlight halo when stopped at red signal
        if bus.waiting_at_signal:
            self.canvas.create_rectangle(
                sx - hl - 3, sy - hw - 3, sx + hl + 3, sy + hw + 3,
                fill="", outline=PALETTE["signal_red"], width=2.4, tags="dynamic",
            )

        # Bus body
        self.canvas.create_rectangle(
            sx - hl, sy - hw, sx + hl, sy + hw,
            fill=status_color, outline=PALETTE["bus_outline"], width=1.6, tags="dynamic",
        )

        # Front windshield
        gx0 = sx + dir_sign * hl * 0.55
        gx1 = sx + dir_sign * hl * 0.90
        self.canvas.create_rectangle(
            min(gx0, gx1), sy - hw * 0.76, max(gx0, gx1), sy + hw * 0.76,
            fill=PALETTE["bus_glass"], outline="#0f172a", width=0.8, tags="dynamic",
        )

        # Roof window panels
        for frac in (-0.45, -0.05, 0.30):
            px = sx + dir_sign * hl * frac
            pw = hl * 0.14
            self.canvas.create_rectangle(
                px - pw, sy - hw * 0.55, px + pw, sy + hw * 0.55,
                fill="#e0f2fe", outline="#64748b", width=0.6, tags="dynamic",
            )

        # Headlights & taillights
        fx = sx + dir_sign * hl
        rx = sx - dir_sign * hl
        for dy in (-hw * 0.55, hw * 0.55):
            self.canvas.create_oval(fx - 1.5, sy + dy - 1.5, fx + 1.5, sy + dy + 1.5, fill="#fef08a", outline="", tags="dynamic")
            self.canvas.create_oval(rx - 1.5, sy + dy - 1.5, rx + 1.5, sy + dy + 1.5, fill="#ef4444", outline="", tags="dynamic")

        # Bus ID & passenger load pill
        badge = f"{bus.bus_id} {bus.passenger_count}/{bus.capacity}"
        pill_y = sy + hw + 9
        self.canvas.create_rectangle(
            sx - 26, pill_y - 6, sx + 26, pill_y + 6,
            fill="#0f172a", outline="#38bdf8", width=0.9, tags="dynamic",
        )
        self.canvas.create_text(
            sx, pill_y, text=badge, fill="#f8fafc", font=("Consolas", 7, "bold"), tags="dynamic",
        )

        # Clear stopping-reason badge above the bus
        reason_y = sy - hw - 10
        if bus.waiting_at_signal:
            self.canvas.create_rectangle(sx - 30, reason_y - 6, sx + 30, reason_y + 6, fill="#b91c1c", outline="#fecaca", width=0.9, tags="dynamic")
            self.canvas.create_text(sx, reason_y, text="Red Signal", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="dynamic")
        elif bus.status == "dwelling" and bus.current_stop_id:
            self.canvas.create_rectangle(sx - 30, reason_y - 6, sx + 30, reason_y + 6, fill="#be123c", outline="#fecdd3", width=0.9, tags="dynamic")
            self.canvas.create_text(sx, reason_y, text=f"At stop {bus.current_stop_id}", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="dynamic")
        elif bus.status == "layover" and bus.current_stop_id:
            self.canvas.create_rectangle(sx - 35, reason_y - 6, sx + 35, reason_y + 6, fill="#0f766e", outline="#99f6e4", width=0.9, tags="dynamic")
            self.canvas.create_text(sx, reason_y, text=f"Idle {bus.current_stop_id}", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="dynamic")

    def _draw_level4_bus(self, bus: BusFrameState, *, terminal_slot: int = 0) -> None:
        wx, wy = bus.world_x, bus.world_y
        hx, hy = bus.heading_x, bus.heading_y
        if bus.status in ("layover", "finished"):
            wx -= hx * terminal_slot * (BUS_HALF_LENGTH * 2.35)
            wy -= hy * terminal_slot * (BUS_HALF_LENGTH * 2.35)
        sx, sy = self.camera.world_to_screen(wx, wy)
        s = self.camera.scale
        hl = max(6.5, BUS_HALF_LENGTH * s)
        hw = max(3.6, 6.4 * s)
        if bus.waiting_at_signal:
            status_color = PALETTE["signal_red"]
        elif bus.status == "dwelling":
            status_color = PALETTE["bus_dwelling"]
        elif bus.status in ("layover", "finished"):
            status_color = PALETTE["bus_layover"]
        else:
            status_color = PALETTE["bus_transit"]

        self._draw_oriented_screen_box(
            sx, sy, hx, hy, -hl, hl, -hw, hw, fill=status_color, outline=PALETTE["bus_outline"], width=1.6, tags="dynamic"
        )
        self._draw_oriented_screen_box(
            sx, sy, hx, hy, hl * 0.55, hl * 0.90, -hw * 0.76, hw * 0.76, fill=PALETTE["bus_glass"], outline="#0f172a", width=0.8, tags="dynamic"
        )
        badge = f"{bus.route_id} {bus.bus_id}" if bus.route_id else bus.bus_id
        pill_y = sy + hw + 10
        self.canvas.create_rectangle(
            sx - 24, pill_y - 6, sx + 24, pill_y + 6,
            fill="#0f172a", outline="#38bdf8", width=0.9, tags="dynamic",
        )
        self.canvas.create_text(sx, pill_y, text=badge, fill="#f8fafc", font=("Consolas", 7, "bold"), tags="dynamic")

    # ======================================================================
    # Level 2 (L-Shaped Road) Oriented Geometry Rendering
    # ======================================================================

    def _sample_s_points(self, s0: float, s1: float) -> list[float]:
        from visualization.urban_model import L_BEND_END_S, L_BEND_START_S

        pts: list[float] = []
        s = s0
        while s < s1:
            pts.append(s)
            in_bend = (L_BEND_START_S - 10.0) <= s <= (L_BEND_END_S + 10.0)
            s += 7.0 if in_bend else 45.0
        pts.append(s1)
        return pts

    def _draw_ribbon(
        self, s0: float, s1: float, y_left: float, y_right: float, **kwargs: Any
    ) -> None:
        s_vals = self._sample_s_points(s0, s1)
        coords: list[float] = []
        for s in s_vals:
            wx, wy, _, _ = self.corridor.path_to_world(s, y_left, "outbound")
            sx, sy = self.camera.world_to_screen(wx, wy)
            coords.extend((sx, sy))
        for s in reversed(s_vals):
            wx, wy, _, _ = self.corridor.path_to_world(s, y_right, "outbound")
            sx, sy = self.camera.world_to_screen(wx, wy)
            coords.extend((sx, sy))
        self.canvas.create_polygon(*coords, **kwargs)

    def _draw_curve_line(self, s0: float, s1: float, lateral_y: float, **kwargs: Any) -> None:
        s_vals = self._sample_s_points(s0, s1)
        coords: list[float] = []
        for s in s_vals:
            wx, wy, _, _ = self.corridor.path_to_world(s, lateral_y, "outbound")
            sx, sy = self.camera.world_to_screen(wx, wy)
            coords.extend((sx, sy))
        self.canvas.create_line(*coords, **kwargs)

    def _draw_oriented_box(
        self,
        wx: float,
        wy: float,
        hx: float,
        hy: float,
        along_0: float,
        along_1: float,
        across_0: float,
        across_1: float,
        **kwargs: Any,
    ) -> int:
        nx, ny = -hy, hx
        corners = (
            (along_0, across_0),
            (along_1, across_0),
            (along_1, across_1),
            (along_0, across_1),
        )
        coords: list[float] = []
        for a, b in corners:
            sx, sy = self.camera.world_to_screen(wx + hx * a + nx * b, wy + hy * a + ny * b)
            coords.extend((sx, sy))
        return self.canvas.create_polygon(*coords, **kwargs)

    def _draw_oriented_screen_box(
        self,
        sx: float,
        sy: float,
        hx: float,
        hy: float,
        along_0: float,
        along_1: float,
        across_0: float,
        across_1: float,
        **kwargs: Any,
    ) -> int:
        nx, ny = -hy, hx
        corners = (
            (along_0, across_0),
            (along_1, across_0),
            (along_1, across_1),
            (along_0, across_1),
        )
        coords: list[float] = []
        for a, b in corners:
            coords.extend((sx + hx * a + nx * b, sy + hy * a + ny * b))
        return self.canvas.create_polygon(*coords, **kwargs)

    def _draw_static_l_shaped(self) -> None:
        sc = self.camera.scale
        min_s = -60.0
        max_s = self.corridor.world_length + 60.0
        # Clamp centerline sampling to [0, world_length] + straight extensions at ends
        s0_clamped = 0.0
        s1_clamped = self.corridor.world_length

        # 1. Surrounding buildings along both legs
        b_fills = (PALETTE["building_1"], PALETTE["building_2"], PALETTE["building_3"])
        for x0, y0, x1, y1, color_idx in self._buildings:
            cx_s = max(0.0, min(self.corridor.world_length, 0.5 * (x0 + x1)))
            bx, by, tx, ty, nx, ny = self.corridor.centerline_frame_at(cx_s)
            hl = 0.5 * (x1 - x0)
            self._draw_oriented_box(bx + nx * 4, by + ny * 4, tx, ty, -hl + 4, hl + 4, y0 + 4, y1 + 4, fill=PALETTE["building_shadow"], outline="", tags="static")
            self._draw_oriented_box(
                bx, by, tx, ty, -hl, hl, y0, y1,
                fill=b_fills[color_idx], outline=PALETTE["building_roof"], width=max(1.0, 1.0 * sc), tags="static",
            )

        # 2. Sidewalks (north/inner & south/outer) + end caps
        self._draw_ribbon(-55.0, max_s, -SIDEWALK_OUTER_Y, -ROAD_HALF_WIDTH, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], tags="static")
        self._draw_ribbon(-55.0, max_s, ROAD_HALF_WIDTH, SIDEWALK_OUTER_Y, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], tags="static")

        # 3. Main 4-lane asphalt roadway (with straight extensions at terminals)
        self._draw_ribbon(-55.0, max_s, -ROAD_HALF_WIDTH, ROAD_HALF_WIDTH, fill=PALETTE["asphalt"], outline="", tags="static")
        # End extensions for terminal bays
        for end_s, ext_a, ext_b in ((s0_clamped, -55.0, 0.0), (s1_clamped, 0.0, 55.0)):
            ex, ey, tx, ty, _, _ = self.corridor.centerline_frame_at(end_s)
            self._draw_oriented_box(ex, ey, tx, ty, ext_a, ext_b, -SIDEWALK_OUTER_Y, -ROAD_HALF_WIDTH, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], tags="static")
            self._draw_oriented_box(ex, ey, tx, ty, ext_a, ext_b, ROAD_HALF_WIDTH, SIDEWALK_OUTER_Y, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], tags="static")
            self._draw_oriented_box(ex, ey, tx, ty, ext_a, ext_b, -ROAD_HALF_WIDTH, ROAD_HALF_WIDTH, fill=PALETTE["asphalt"], outline="", tags="static")

        # Dedicated bus lane outer highlights when S2/S5 active
        if self.dedicated_bus_lane:
            lane_div_y = DIVIDER_HALF_WIDTH + LANE_WIDTH
            self._draw_ribbon(-55.0, max_s, -ROAD_HALF_WIDTH, -lane_div_y, fill=PALETTE["asphalt_bus_lane"], outline="", tags="static")
            self._draw_ribbon(-55.0, max_s, lane_div_y, ROAD_HALF_WIDTH, fill=PALETTE["asphalt_bus_lane"], outline="", tags="static")
            for frac in (0.18, 0.38, 0.64, 0.84):
                bs = frac * self.corridor.world_length
                if not self._near_intersection(bs, 60.0) and not self._near_bend(bs, 30.0):
                    for direction in ("inbound", "outbound"):
                        ly = self.corridor.lane_y(direction, "outer")
                        wx, wy, _, _ = self.corridor.path_to_world(bs, ly, direction)
                        sx, sy = self.camera.world_to_screen(wx, wy)
                        self.canvas.create_text(sx, sy, text="BUS LANE", fill="#fb923c", font=("Segoe UI", 6, "bold"), tags="static")

        # 4. Side intersections (4 cross-streets)
        for inter in self.corridor.intersections:
            ix, iy, tx, ty, _, _ = self.corridor.centerline_frame_at(inter.world_x)
            self._draw_oriented_box(ix, iy, tx, ty, -INTERSECTION_HALF_WIDTH - 14.0, INTERSECTION_HALF_WIDTH + 14.0, -175.0, -ROAD_HALF_WIDTH, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], tags="static")
            self._draw_oriented_box(ix, iy, tx, ty, -INTERSECTION_HALF_WIDTH - 14.0, INTERSECTION_HALF_WIDTH + 14.0, ROAD_HALF_WIDTH, 175.0, fill=PALETTE["sidewalk"], outline=PALETTE["curb"], tags="static")
            self._draw_oriented_box(ix, iy, tx, ty, -INTERSECTION_HALF_WIDTH, INTERSECTION_HALF_WIDTH, -175.0, 175.0, fill=PALETTE["asphalt"], outline="", tags="static")

        # 5. Lane markings & physical central divider (broken cleanly at intersections)
        inter_ss = [inter.world_x for inter in self.corridor.intersections]
        spans: list[tuple[float, float]] = []
        cursor = -55.0
        for is_pos in inter_ss:
            left_end = is_pos - INTERSECTION_HALF_WIDTH - CROSSWALK_WIDTH
            if left_end > cursor:
                spans.append((cursor, left_end))
            cursor = is_pos + INTERSECTION_HALF_WIDTH + CROSSWALK_WIDTH
        if cursor < max_s:
            spans.append((cursor, max_s))

        lane_div_y = DIVIDER_HALF_WIDTH + LANE_WIDTH
        dash_color = PALETTE["bus_lane_stripe"] if self.dedicated_bus_lane else PALETTE["lane_dash"]
        for a, b in spans:
            self._draw_curve_line(a, b, -ROAD_HALF_WIDTH + 1.0, fill=PALETTE["edge_line"], width=max(1.0, 1.4 * sc), tags="static")
            self._draw_curve_line(a, b, ROAD_HALF_WIDTH - 1.0, fill=PALETTE["edge_line"], width=max(1.0, 1.4 * sc), tags="static")
            self._draw_curve_line(a, b, -lane_div_y, fill=dash_color, width=max(1.0, 1.3 * sc), dash=(8, 8), tags="static")
            self._draw_curve_line(a, b, lane_div_y, fill=dash_color, width=max(1.0, 1.3 * sc), dash=(8, 8), tags="static")
            self._draw_ribbon(a, b, -DIVIDER_HALF_WIDTH, DIVIDER_HALF_WIDTH, fill=PALETTE["divider_curb"], outline="#64748b", width=1, tags="static")
            self._draw_ribbon(a, b, -DIVIDER_HALF_WIDTH + 2.5, DIVIDER_HALF_WIDTH - 2.5, fill=PALETTE["divider_fill"], outline="", tags="static")

        # Direction arrows
        for frac in (0.12, 0.36, 0.64, 0.88):
            as_pos = frac * self.corridor.world_length
            if self._near_intersection(as_pos, 45.0) or self._near_bend(as_pos, 25.0):
                continue
            for lane in ("inner", "outer"):
                for direction in ("outbound", "inbound"):
                    wx, wy, hx, hy = self.corridor.path_to_world(as_pos, self.corridor.lane_y(direction, lane), direction)
                    nx, ny = -hy, hx
                    pts = [
                        self.camera.world_to_screen(wx + hx * 10.0, wy + hy * 10.0),
                        self.camera.world_to_screen(wx - hx * 6.0 - nx * 4.5, wy - hy * 6.0 - ny * 4.5),
                        self.camera.world_to_screen(wx - hx * 6.0 + nx * 4.5, wy - hy * 6.0 + ny * 4.5),
                    ]
                    self.canvas.create_polygon(*[c for p in pts for c in p], fill="#94a3b8", outline="", tags="static")

        # 6. Intersection crosswalks, stop lines & signal heads
        for inter in self.corridor.intersections:
            ix, iy, tx, ty, nx, ny = self.corridor.centerline_frame_at(inter.world_x)
            for off in (-INTERSECTION_HALF_WIDTH - CROSSWALK_WIDTH, INTERSECTION_HALF_WIDTH):
                y = -ROAD_HALF_WIDTH + 4.0
                while y < ROAD_HALF_WIDTH - 4.0:
                    if abs(y) > DIVIDER_HALF_WIDTH:
                        self._draw_oriented_box(ix, iy, tx, ty, off + 1.5, off + CROSSWALK_WIDTH - 1.5, y, y + 4.5, fill=PALETTE["crosswalk"], outline="", tags="static")
                    y += 9.0

            stop_w = max(2.0, 3.0 * sc)
            # Outbound stop line
            ox, oy, _, _, onx, ony = self.corridor.centerline_frame_at(inter.outbound_stop_line_x)
            p0 = self.camera.world_to_screen(ox + onx * (DIVIDER_HALF_WIDTH + 1.0), oy + ony * (DIVIDER_HALF_WIDTH + 1.0))
            p1 = self.camera.world_to_screen(ox + onx * (ROAD_HALF_WIDTH - 1.0), oy + ony * (ROAD_HALF_WIDTH - 1.0))
            self.canvas.create_line(*p0, *p1, fill=PALETTE["stop_line"], width=stop_w, tags="static")
            # Inbound stop line
            inx, iny, _, _, inx_n, iny_n = self.corridor.centerline_frame_at(inter.inbound_stop_line_x)
            q0 = self.camera.world_to_screen(inx - inx_n * (ROAD_HALF_WIDTH - 1.0), iny - iny_n * (ROAD_HALF_WIDTH - 1.0))
            q1 = self.camera.world_to_screen(inx - inx_n * (DIVIDER_HALF_WIDTH + 1.0), iny - iny_n * (DIVIDER_HALF_WIDTH + 1.0))
            self.canvas.create_line(*q0, *q1, fill=PALETTE["stop_line"], width=stop_w, tags="static")

            for sig in inter.signals:
                direction = str(sig["direction"])
                s_pos = inter.outbound_stop_line_x if direction == "outbound" else inter.inbound_stop_line_x
                hy_off = ROAD_HALF_WIDTH + 14.0 if direction == "outbound" else -(ROAD_HALF_WIDTH + 14.0)
                hwx, hwy, _, _ = self.corridor.path_to_world(s_pos, hy_off, direction)
                sx, sy = self.camera.world_to_screen(hwx, hwy)
                box_w = max(5.5, 5.5 * sc)
                box_h = max(13.0, 13.0 * sc)
                lamp_r = max(2.6, 2.8 * sc)
                dy_lamp = box_h * 0.56
                self.canvas.create_rectangle(sx - box_w, sy - box_h, sx + box_w, sy + box_h, fill=PALETTE["signal_box"], outline="#64748b", width=1, tags="signal")
                red_id = self.canvas.create_oval(sx - lamp_r, sy - dy_lamp - lamp_r, sx + lamp_r, sy - dy_lamp + lamp_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                amb_id = self.canvas.create_oval(sx - lamp_r, sy - lamp_r, sx + lamp_r, sy + lamp_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                grn_id = self.canvas.create_oval(sx - lamp_r, sy + dy_lamp - lamp_r, sx + lamp_r, sy + dy_lamp + lamp_r, fill=PALETTE["signal_off"], outline="", tags="signal")
                self.signal_items.append({
                    "segment_index": int(sig["segment_index"]),
                    "direction": direction,
                    "cycle_min": float(sig["cycle_min"]),
                    "green_ratio": float(sig["green_ratio"]),
                    "red_id": red_id,
                    "amber_id": amb_id,
                    "green_id": grn_id,
                })

        # 7. Street trees
        for ts, ty, tr in self._trees:
            wx, wy, _, _ = self.corridor.path_to_world(ts, ty, "outbound")
            self._oval(wx + 2.0, wy + 2.0, tr, tr, fill=PALETTE["tree_shadow"], outline="", tags="static")
            self._oval(wx, wy, tr, tr, fill=PALETTE["tree_canopy"], outline="#366b3d", width=1, tags="static")
            self._oval(wx - tr * 0.25, wy - tr * 0.25, tr * 0.45, tr * 0.45, fill=PALETTE["tree_highlight"], outline="", tags="static")

        # 8. All 20 Bus Stops (ST01-ST20)
        font_sz = 7 if self.camera.zoom < 1.5 else 8
        for stop in self.corridor.stops:
            sx_pos, sy_pos, tx, ty, _, _ = self.corridor.centerline_frame_at(stop.world_x)
            for sign in (1.0, -1.0):
                bay_y0 = sign * (ROAD_HALF_WIDTH - 2.0)
                bay_y1 = sign * (ROAD_HALF_WIDTH + 9.0)
                self._draw_oriented_box(sx_pos, sy_pos, tx, ty, -15.0, 15.0, min(bay_y0, bay_y1), max(bay_y0, bay_y1), fill=PALETTE["stop_pad"], outline="#e2e8f0", width=1, tags="static")
                sh_y = sign * (ROAD_HALF_WIDTH + 13.0)
                self._draw_oriented_box(sx_pos, sy_pos, tx, ty, -11.0, 11.0, sh_y - 3.5, sh_y + 3.5, fill=PALETTE["stop_shelter"], outline="#ffffff", width=1, tags="static")
            badge_lat = -(SIDEWALK_OUTER_Y + 6.0) if (stop.is_terminal or stop.stop_index % 2 == 0) else (SIDEWALK_OUTER_Y + 6.0)
            bwx, bwy, _, _ = self.corridor.path_to_world(stop.world_x, badge_lat, "outbound")
            bx, by = self.camera.world_to_screen(bwx, bwy)
            bw = 17 if font_sz == 7 else 20
            bh = 7 if font_sz == 7 else 8
            self.canvas.create_rectangle(bx - bw, by - bh, bx + bw, by + bh, fill=PALETTE["stop_badge_bg"], outline=PALETTE["terminal_outline"] if stop.is_terminal else "#475569", width=1.4 if stop.is_terminal else 1.0, tags="static")
            self.canvas.create_text(bx, by, text=stop.stop_id, fill=PALETTE["stop_badge_fg"], font=("Consolas", font_sz, "bold"), tags="static")

    def _draw_stop_queues_oriented(self, stop_queues: dict[str, tuple[int, int]]) -> None:
        for stop in self.corridor.stops:
            out_q, in_q = stop_queues.get(stop.stop_id, (0, 0))
            for q_count, sign in ((out_q, 1.0), (in_q, -1.0)):
                if q_count <= 0:
                    continue
                wx, wy, _, _ = self.corridor.path_to_world(stop.world_x, sign * (ROAD_HALF_WIDTH + 22.0), "outbound")
                sx, sy = self.camera.world_to_screen(wx, wy)
                dots = min(6, q_count)
                for d in range(dots):
                    dx = (d - (dots - 1) * 0.5) * 4.5
                    self.canvas.create_oval(sx + dx - 1.8, sy - 1.8, sx + dx + 1.8, sy + 1.8, fill="#facc15", outline="#0f172a", width=0.6, tags="dynamic")
                pill_y = sy + sign * 10.0
                self.canvas.create_rectangle(sx - 24, pill_y - 6, sx + 24, pill_y + 6, fill=PALETTE["queue_bg"], outline="#facc15", width=0.8, tags="dynamic")
                self.canvas.create_text(sx, pill_y, text=f"{q_count} waiting", fill=PALETTE["queue_fg"], font=("Consolas", 6, "bold"), tags="dynamic")

    def _draw_car_oriented(self, car: VisualCar) -> None:
        lat_y = self.corridor.lane_y(car.direction, car.lane)
        wx, wy, hx, hy = self.corridor.path_to_world(car.world_x, lat_y, car.direction)
        sx, sy = self.camera.world_to_screen(wx, wy)
        sc = self.camera.scale
        hl = max(5.5, CAR_HALF_LENGTH * sc)
        hw = max(2.8, 4.4 * sc)
        nx, ny = -hy, hx
        fill = CAR_COLORS[car.color_index % len(CAR_COLORS)]
        self._draw_oriented_screen_box(sx, sy, hx, hy, -hl, hl, -hw, hw, fill=fill, outline="#1e293b", width=1.0, tags="dynamic")
        self._draw_oriented_screen_box(sx, sy, hx, hy, hl * 0.15, hl * 0.58, -hw * 0.72, hw * 0.72, fill="#cbd5e1", outline="", tags="dynamic")
        brake_color = "#ff2e2e" if (car.waiting_at_signal or car.waiting_in_queue) else "#991b1b"
        for b_off in (-hw * 0.55, hw * 0.55):
            rx = sx - hx * hl + nx * b_off
            ry = sy - hy * hl + ny * b_off
            self.canvas.create_oval(rx - 1.3, ry - 1.3, rx + 1.3, ry + 1.3, fill=brake_color, outline="", tags="dynamic")

    def _draw_bus_oriented(self, bus: BusFrameState, *, terminal_slot: int = 0) -> None:
        terminal_parked = bus.status in ("layover", "finished") or (
            bus.status == "dwelling" and bus.current_stop_id in ("ST01", "ST20")
        )
        s_pos = bus.world_x
        lat_y = bus.world_y
        dir_sign = 1.0 if bus.direction == "outbound" else -1.0
        if terminal_parked:
            s_pos += dir_sign * terminal_slot * (BUS_HALF_LENGTH * 2.35)

        wx, wy, hx, hy = self.corridor.path_to_world(s_pos, lat_y, bus.direction)
        sx, sy = self.camera.world_to_screen(wx, wy)
        sc = self.camera.scale
        hl = max(6.5, BUS_HALF_LENGTH * sc)
        hw = max(3.6, 6.4 * sc)

        # Front-bumper stop-line alignment along local heading (hx, hy)
        if bus.waiting_at_signal and bus.signal_segment_index is not None:
            inter = self.corridor.intersection_by_segment.get(bus.signal_segment_index)
            if inter is not None:
                stop_s = inter.outbound_stop_line_x if bus.direction == "outbound" else inter.inbound_stop_line_x
                swx, swy, shx, shy = self.corridor.path_to_world(stop_s, lat_y, bus.direction)
                ssx, ssy = self.camera.world_to_screen(swx, swy)
                sx = ssx - shx * (hl + 0.5)
                sy = ssy - shy * (hl + 0.5)
                hx, hy = shx, shy
        elif bus.status == "in_transit" and self.phase_controlled and hl > BUS_HALF_LENGTH * sc:
            ordered_inters = (
                self.corridor.intersections
                if bus.direction == "outbound"
                else reversed(self.corridor.intersections)
            )
            for inter in ordered_inters:
                stop_s = inter.outbound_stop_line_x if bus.direction == "outbound" else inter.inbound_stop_line_x
                world_front_s = s_pos + dir_sign * BUS_HALF_LENGTH
                if (stop_s - world_front_s) * dir_sign >= -0.5:
                    swx, swy, shx, shy = self.corridor.path_to_world(stop_s, lat_y, bus.direction)
                    ssx, ssy = self.camera.world_to_screen(swx, swy)
                    proj_front = (sx + hx * hl - ssx) * shx + (sy + hy * hl - ssy) * shy
                    if proj_front > -0.5:
                        sx = ssx - shx * (hl + 0.5)
                        sy = ssy - shy * (hl + 0.5)
                    break

        nx, ny = -hy, hx
        status_color = {
            "in_transit": PALETTE["bus_transit"],
            "dwelling": PALETTE["bus_dwelling"],
            "layover": PALETTE["bus_layover"],
            "finished": PALETTE["bus_finished"],
        }.get(bus.status, PALETTE["bus_transit"])

        if bus.waiting_at_signal:
            self._draw_oriented_screen_box(sx, sy, hx, hy, -(hl + 3), hl + 3, -(hw + 3), hw + 3, fill="", outline=PALETTE["signal_red"], width=2.4, tags="dynamic")

        self._draw_oriented_screen_box(sx, sy, hx, hy, -hl, hl, -hw, hw, fill=status_color, outline=PALETTE["bus_outline"], width=1.6, tags="dynamic")
        self._draw_oriented_screen_box(sx, sy, hx, hy, hl * 0.55, hl * 0.90, -hw * 0.76, hw * 0.76, fill=PALETTE["bus_glass"], outline="#0f172a", width=0.8, tags="dynamic")
        for frac in (-0.45, -0.05, 0.30):
            self._draw_oriented_screen_box(sx, sy, hx, hy, hl * (frac - 0.14), hl * (frac + 0.14), -hw * 0.55, hw * 0.55, fill="#e0f2fe", outline="#64748b", width=0.6, tags="dynamic")
        for b_off in (-hw * 0.55, hw * 0.55):
            fx, fy = sx + hx * hl + nx * b_off, sy + hy * hl + ny * b_off
            rx, ry = sx - hx * hl + nx * b_off, sy - hy * hl + ny * b_off
            self.canvas.create_oval(fx - 1.5, fy - 1.5, fx + 1.5, fy + 1.5, fill="#fef08a", outline="", tags="dynamic")
            self.canvas.create_oval(rx - 1.5, ry - 1.5, rx + 1.5, ry + 1.5, fill="#ef4444", outline="", tags="dynamic")

        badge = f"{bus.bus_id} {bus.passenger_count}/{bus.capacity}"
        pill_y = sy + hw + 10
        self.canvas.create_rectangle(sx - 26, pill_y - 6, sx + 26, pill_y + 6, fill="#0f172a", outline="#38bdf8", width=0.9, tags="dynamic")
        self.canvas.create_text(sx, pill_y, text=badge, fill="#f8fafc", font=("Consolas", 7, "bold"), tags="dynamic")
        reason_y = sy - hw - 11
        if bus.waiting_at_signal:
            self.canvas.create_rectangle(sx - 30, reason_y - 6, sx + 30, reason_y + 6, fill="#b91c1c", outline="#fecaca", width=0.9, tags="dynamic")
            self.canvas.create_text(sx, reason_y, text="Red Signal", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="dynamic")
        elif bus.status == "dwelling" and bus.current_stop_id:
            self.canvas.create_rectangle(sx - 30, reason_y - 6, sx + 30, reason_y + 6, fill="#be123c", outline="#fecdd3", width=0.9, tags="dynamic")
            self.canvas.create_text(sx, reason_y, text=f"At stop {bus.current_stop_id}", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="dynamic")
        elif bus.status == "layover" and bus.current_stop_id:
            self.canvas.create_rectangle(sx - 35, reason_y - 6, sx + 35, reason_y + 6, fill="#0f766e", outline="#99f6e4", width=0.9, tags="dynamic")
            self.canvas.create_text(sx, reason_y, text=f"Idle {bus.current_stop_id}", fill="#ffffff", font=("Segoe UI", 7, "bold"), tags="dynamic")
