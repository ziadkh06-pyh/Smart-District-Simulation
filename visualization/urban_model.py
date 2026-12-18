"""Pure-Python geometry, interpolation, signal sync, camera, and visual car-queue model
for Urban Visualization V1.

Consumes canonical SimulationOutput dictionaries (positions, segment_traversals,
queues) read-only and maps the 10 km, 20-stop, 19-segment corridor onto a
4-lane divided urban road (2 lanes per direction + central physical divider +
sidewalks + limited side intersections aligned with signalized segments).

Visual cars are strictly a visual-only layer and are never fed into simulation
engine calculations or KPIs.
"""

from __future__ import annotations

from bisect import bisect_right
import copy
from dataclasses import dataclass
import json
import math
from pathlib import Path
from statistics import fmean
from typing import Any

from models import apply_scenario_deltas, cumulative_stop_distances


ROOT = Path(__file__).resolve().parents[1]
PROFILE_DIR = ROOT / "data" / "assumption_profile"

LEVEL_LABELS: dict[str, str] = {
    "straight": "Level 1 — Straight Corridor",
    "l_shaped": "Level 2 — Curved Corridor (90° turn)",
    "t_junction": "Level 3 — T-Junction",
    "x_junction": "Level 4 — Four-Way Junction",
}

L_BEND_START_S: float = 1534.0
L_BEND_RADIUS: float = 80.0
L_BEND_ARC_LEN: float = L_BEND_RADIUS * math.pi / 2.0
L_BEND_END_S: float = L_BEND_START_S + L_BEND_ARC_LEN
L_BEND_X: float = L_BEND_START_S + L_BEND_RADIUS

SCENARIO_LABELS: dict[str, str] = {
    "S0": "S0 — Baseline",
    "S1": "S1 — Signal Priority",
    "S2": "S2 — Dedicated Bus Lane",
    "S3": "S3 — Increased Bus Fleet",
    "S4": "S4 — Faster boarding & alighting",
    "S5": "S5 — Combined (S1–S4)",
}

# World-space geometry constants (world units; Y=0 is the centerline of the divider).
# Right-hand traffic:
#   - Outbound (West -> East, +X): bottom carriageway (Y > 0)
#   - Inbound  (East -> West, -X): top carriageway (Y < 0)
WORLD_PX_PER_KM: float = 320.0
DIVIDER_HALF_WIDTH: float = 7.0
LANE_WIDTH: float = 22.0
INNER_LANE_Y: float = DIVIDER_HALF_WIDTH + LANE_WIDTH * 0.5          # 18.0
OUTER_LANE_Y: float = DIVIDER_HALF_WIDTH + LANE_WIDTH * 1.5          # 40.0
ROAD_HALF_WIDTH: float = DIVIDER_HALF_WIDTH + LANE_WIDTH * 2.0       # 51.0
SIDEWALK_WIDTH: float = 26.0
SIDEWALK_OUTER_Y: float = ROAD_HALF_WIDTH + SIDEWALK_WIDTH           # 77.0
INTERSECTION_HALF_WIDTH: float = 16.0
CROSSWALK_WIDTH: float = 7.0
STOP_LINE_OFFSET: float = INTERSECTION_HALF_WIDTH + CROSSWALK_WIDTH + 3.0  # 26.0
BUS_HALF_LENGTH: float = 14.0
CAR_HALF_LENGTH: float = 7.5
T_JUNCTION_SEGMENT: int = 7
SIDE_ROAD_HALF_WIDTH: float = 24.0
SIDE_ROAD_LANE_OFFSET: float = 12.0
SIDE_ROAD_LENGTH: float = 520.0
SIDE_ROAD_STOP_Y: float = ROAD_HALF_WIDTH + CROSSWALK_WIDTH + 8.0  # 66.0
X_JUNCTION_SEGMENT: int = 7
X_ROAD_HALF_WIDTH: float = 24.0
X_ROAD_LANE_OFFSET: float = 12.0
X_ROAD_LENGTH: float = 500.0
X_STOP_OFFSET_Y: float = ROAD_HALF_WIDTH + CROSSWALK_WIDTH + 8.0  # 66.0
X_STOP_OFFSET_X: float = X_ROAD_HALF_WIDTH + CROSSWALK_WIDTH + 8.0  # 39.0


@dataclass(frozen=True)
class BusFrameState:
    """Visual state of one simulated bus at a continuous timestamp."""

    bus_id: str
    direction: str
    distance_km: float
    world_x: float
    world_y: float
    status: str
    passenger_count: int
    capacity: int
    current_stop_id: str | None
    waiting_at_signal: bool
    signal_segment_index: int | None = None
    route_id: str = ""
    heading_x: float = 1.0
    heading_y: float = 0.0


@dataclass(frozen=True)
class StopLayout:
    """World-space placement of a single corridor bus stop (both directions)."""

    stop_index: int
    stop_id: str
    name: str
    distance_km: float
    world_x: float
    outbound_lane_y: float
    inbound_lane_y: float
    outbound_bay_y: float
    inbound_bay_y: float
    is_terminal: bool
    world_y: float = 0.0
    arm: str = "EW"
    bays: tuple[str, str] = ("", "")


@dataclass(frozen=True)
class IntersectionLayout:
    """World-space placement of a signalized side intersection."""

    segment_index: int
    distance_km: float
    world_x: float
    outbound_stop_line_x: float
    inbound_stop_line_x: float
    signals: tuple[dict[str, Any], ...]


@dataclass
class VisualCar:
    """Visual-only car entity (NOT a simulated traffic agent)."""

    car_id: str
    direction: str
    lane: str  # "inner" or "outer"
    world_x: float
    speed: float  # world units per sim minute
    max_speed: float
    color_index: int
    waiting_at_signal: bool = False
    waiting_in_queue: bool = False
    is_decorative: bool = True


@dataclass
class XJunctionCar:
    """Visual-only car on the Level 4 4-way X-junction (NOT simulated)."""

    car_id: str
    approach: str  # "N", "S", "E", "W"
    maneuver: str  # "straight", "right", "left"
    exit_dir: str  # "N", "S", "E", "W"
    progress_s: float
    total_s: float
    world_x: float
    world_y: float
    heading_x: float
    heading_y: float
    speed: float
    max_speed: float
    color_index: int
    in_junction: bool = False
    waiting_at_signal: bool = False
    waiting_in_queue: bool = False
    is_decorative: bool = True


@dataclass
class SideRoadCar:
    """Visual-only car on the Level 3 perpendicular side road (NOT simulated)."""

    car_id: str
    direction: str  # "northbound" (toward junction & turn East) or "southbound" (away, +Y)
    world_x: float
    world_y: float
    speed: float
    max_speed: float
    color_index: int
    heading_x: float = 0.0
    heading_y: float = -1.0
    state: str = "approach"  # "approach" | "turning" | "merged_east" | "southbound"
    turn_progress: float = 0.0  # 0..1 along quarter-circle turn onto outbound main road
    waiting_at_signal: bool = False
    waiting_in_queue: bool = False
    is_decorative: bool = True


@dataclass
class XJunctionCar:
    """Visual-only car on the Level 4 4-way X-junction (NOT simulated)."""

    car_id: str
    approach: str  # "N", "S", "E", "W"
    maneuver: str  # "straight", "right", "left"
    exit_dir: str  # "N", "S", "E", "W"
    progress_s: float
    total_s: float
    world_x: float
    world_y: float
    heading_x: float
    heading_y: float
    speed: float
    max_speed: float
    color_index: int
    in_junction: bool = False
    waiting_at_signal: bool = False
    waiting_in_queue: bool = False
    is_decorative: bool = True


def extract_stop_distances(route_data: dict[str, Any]) -> list[float]:
    """Compute exact cumulative stop distances (km) from route_data segments."""
    segments = route_data.get("segments", [])
    segment_distances = [float(seg["distance_km"]) for seg in segments]
    return cumulative_stop_distances(segment_distances)


def expand_bidirectional_signals(raw_signals: Any) -> list[dict[str, Any]]:
    """Expand route_data['signals'] so directionless entries apply to both directions."""
    if isinstance(raw_signals, dict):
        entries = list(raw_signals.values())
    elif isinstance(raw_signals, list):
        entries = raw_signals
    else:
        return []

    expanded: list[dict[str, Any]] = []
    seen: set[tuple[int, str]] = set()
    for sig in entries:
        if not isinstance(sig, dict) or "segment_index" not in sig:
            continue
        seg_idx = int(sig["segment_index"])
        raw_dir = sig.get("direction")
        directions = (
            (str(raw_dir),)
            if raw_dir in ("outbound", "inbound")
            else ("outbound", "inbound")
        )
        for direction in directions:
            key = (seg_idx, direction)
            if key in seen:
                continue
            seen.add(key)
            expanded.append(
                {
                    "segment_index": seg_idx,
                    "direction": direction,
                    "cycle_min": float(sig.get("cycle_min", 1.5)),
                    "green_ratio": float(sig.get("green_ratio", 0.5)),
                    "saturation_ratio": float(sig.get("saturation_ratio", 0.45)),
                }
            )
    return expanded


def evaluate_signal_phase(
    time_min: float,
    segment_index: int,
    direction: str,
    cycle_min: float,
    green_ratio: float,
    *,
    phase_controlled: bool = True,
) -> str:
    """Return 'green', 'amber', 'red', or 'average_delay' matching simulation/engine.py."""
    if not phase_controlled:
        return "average_delay"
    cycle = float(cycle_min)
    amber = cycle * 0.08
    green_end = cycle * float(green_ratio)
    amber_start = max(0.0, green_end - amber)
    offset = 0.0 if direction == "outbound" else cycle / 2.0
    phase = (float(time_min) + int(segment_index) * 0.17 + offset) % cycle
    if phase < amber_start:
        return "green"
    if phase < green_end:
        return "amber"
    return "red"


def evaluate_side_road_signal_phase(
    time_min: float,
    segment_index: int,
    cycle_min: float,
    green_ratio: float,
    *,
    phase_controlled: bool = True,
) -> str:
    """Coordinate side-road visual signal with the adjacent outbound main-road phase.

    When outbound is green or amber, the side road is strictly red so conflicting
    movements are never green simultaneously. When outbound is red, the side road
    receives a green + amber window for right-turn/merge clearance.
    """
    if not phase_controlled:
        return "average_delay"
    out_phase = evaluate_signal_phase(
        time_min, segment_index, "outbound", cycle_min, green_ratio, phase_controlled=True
    )
    if out_phase in ("green", "amber"):
        return "red"
    cycle = float(cycle_min)
    amber = cycle * 0.08
    phase = (float(time_min) + int(segment_index) * 0.17) % cycle
    if phase >= max(0.0, cycle - amber):
        return "amber"
    return "green"


def evaluate_x_junction_phases(
    time_min: float,
    cycle_min: float,
    green_ratio: float,
    *,
    phase_controlled: bool = True,
) -> tuple[str, str]:
    """Return (ew_phase, ns_phase) with strict amber + all-red clearance.

    Conflicting movements (EW vs NS) are never green or amber simultaneously.
    """
    if not phase_controlled:
        return "average_delay", "average_delay"
    cycle = max(0.5, float(cycle_min))
    amber = cycle * 0.08
    all_red = cycle * 0.04
    ew_total = max(amber + 0.05, min(cycle * 0.72, cycle * float(green_ratio)))
    ew_green_end = ew_total - amber
    ns_start = ew_total + all_red
    ns_end = cycle - all_red
    ns_amber_start = max(ns_start, ns_end - amber)

    phase = float(time_min) % cycle
    if phase < ew_green_end:
        return "green", "red"
    if phase < ew_total:
        return "amber", "red"
    if phase < ns_start:
        return "red", "red"
    if phase < ns_amber_start:
        return "red", "green"
    if phase < ns_end:
        return "red", "amber"
    return "red", "red"


class ViewportTransform:
    """2D camera transform supporting fit-to-corridor, pan, and cursor-anchored zoom."""

    def __init__(
        self,
        world_min_x: float,
        world_max_x: float,
        world_min_y: float = -185.0,
        world_max_y: float = 185.0,
        canvas_width: float = 1200.0,
        canvas_height: float = 520.0,
    ) -> None:
        self.world_min_x = float(world_min_x)
        self.world_max_x = float(world_max_x)
        self.world_min_y = float(world_min_y)
        self.world_max_y = float(world_max_y)
        self.canvas_width = max(1.0, float(canvas_width))
        self.canvas_height = max(1.0, float(canvas_height))

        self.zoom: float = 1.0
        self.min_zoom: float = 1.0
        self.max_zoom: float = 8.0
        self.pan_x: float = 0.0
        self.pan_y: float = 0.0

    @property
    def base_scale(self) -> float:
        """Pixels per world unit needed to fit the full corridor horizontally."""
        world_w = max(1.0, self.world_max_x - self.world_min_x)
        world_h = max(1.0, self.world_max_y - self.world_min_y)
        sx = (self.canvas_width - 36.0) / world_w
        sy = (self.canvas_height - 24.0) / world_h
        return max(0.05, min(sx, sy))

    @property
    def scale(self) -> float:
        return self.base_scale * self.zoom

    @property
    def world_center_x(self) -> float:
        return 0.5 * (self.world_min_x + self.world_max_x)

    @property
    def world_center_y(self) -> float:
        return 0.5 * (self.world_min_y + self.world_max_y)

    def resize(self, canvas_width: float, canvas_height: float) -> None:
        self.canvas_width = max(1.0, float(canvas_width))
        self.canvas_height = max(1.0, float(canvas_height))
        self._clamp_pan()

    def reset_view(self) -> None:
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0

    def world_to_screen(self, wx: float, wy: float) -> tuple[float, float]:
        s = self.scale
        sx = self.canvas_width * 0.5 + (wx - self.world_center_x) * s + self.pan_x
        sy = self.canvas_height * 0.5 + (wy - self.world_center_y) * s + self.pan_y
        return sx, sy

    def screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        s = self.scale
        wx = (sx - self.canvas_width * 0.5 - self.pan_x) / s + self.world_center_x
        wy = (sy - self.canvas_height * 0.5 - self.pan_y) / s + self.world_center_y
        return wx, wy

    def pan_by(self, dx_screen: float, dy_screen: float) -> None:
        self.pan_x += float(dx_screen)
        self.pan_y += float(dy_screen)
        self._clamp_pan()

    def zoom_at(self, factor: float, anchor_sx: float | None = None, anchor_sy: float | None = None) -> None:
        if factor <= 0:
            return
        ax = self.canvas_width * 0.5 if anchor_sx is None else float(anchor_sx)
        ay = self.canvas_height * 0.5 if anchor_sy is None else float(anchor_sy)
        wx_before, wy_before = self.screen_to_world(ax, ay)
        self.zoom = min(self.max_zoom, max(self.min_zoom, self.zoom * float(factor)))
        sx_after, sy_after = self.world_to_screen(wx_before, wy_before)
        self.pan_x += ax - sx_after
        self.pan_y += ay - sy_after
        self._clamp_pan()

    def focus_world_x(self, wx: float, target_zoom: float | None = None) -> None:
        if target_zoom is not None:
            self.zoom = min(self.max_zoom, max(self.min_zoom, float(target_zoom)))
        self.pan_x = -(wx - self.world_center_x) * self.scale
        self.pan_y = 0.0
        self._clamp_pan()

    def _clamp_pan(self) -> None:
        s = self.scale
        half_world_w = 0.5 * (self.world_max_x - self.world_min_x) * s
        half_world_h = 0.5 * (self.world_max_y - self.world_min_y) * s
        max_pan_x = max(80.0, half_world_w - self.canvas_width * 0.35)
        max_pan_y = max(60.0, half_world_h - self.canvas_height * 0.30)
        self.pan_x = min(max_pan_x, max(-max_pan_x, self.pan_x))
        self.pan_y = min(max_pan_y, max(-max_pan_y, self.pan_y))


class UrbanCorridorModel:
    """4-lane divided urban corridor geometry derived from actual route_data."""

    def __init__(self, route_data: dict[str, Any], *, layout_mode: str = "straight") -> None:
        if layout_mode not in LEVEL_LABELS:
            raise ValueError(f"Unknown layout_mode: {layout_mode!r}")
        self.layout_mode = layout_mode
        self.route_data = route_data
        self.stop_distances: list[float] = extract_stop_distances(route_data)
        self.total_distance_km: float = self.stop_distances[-1]
        self.world_length: float = self.total_distance_km * WORLD_PX_PER_KM
        if self.layout_mode == "l_shaped":
            end_x, end_y, _, _, _, _ = self.centerline_frame_at(self.world_length)
            self.world_min_x: float = -120.0
            self.world_max_x: float = max(L_BEND_X + 140.0, end_x + 140.0)
            self.world_min_y: float = end_y - 120.0
            self.world_max_y: float = 185.0
        elif self.layout_mode == "t_junction":
            self.world_min_x = -70.0
            self.world_max_x = self.world_length + 70.0
            self.world_min_y = -185.0
            self.world_max_y = ROAD_HALF_WIDTH + SIDE_ROAD_LENGTH + 40.0
        elif self.layout_mode == "x_junction":
            from visualization.level4_network import LEVEL4_WORLD_BOUND

            self.world_min_x = -LEVEL4_WORLD_BOUND
            self.world_max_x = LEVEL4_WORLD_BOUND
            self.world_min_y = -LEVEL4_WORLD_BOUND
            self.world_max_y = LEVEL4_WORLD_BOUND
        else:
            self.world_min_x = -70.0
            self.world_max_x = self.world_length + 70.0
            self.world_min_y = -185.0
            self.world_max_y = 185.0

        self.stops: list[StopLayout] = (
            self._build_level4_stops() if self.layout_mode == "x_junction" else self._build_stops()
        )
        self.stop_by_id: dict[str, StopLayout] = {s.stop_id: s for s in self.stops}
        self.expanded_signals: list[dict[str, Any]] = expand_bidirectional_signals(
            route_data.get("signals", [])
        )
        self.intersections: list[IntersectionLayout] = (
            self._build_level4_intersections() if self.layout_mode == "x_junction" else self._build_intersections()
        )
        self.intersection_by_segment: dict[int, IntersectionLayout] = {
            inter.segment_index: inter for inter in self.intersections
        }

    def centerline_frame_at(
        self, s: float
    ) -> tuple[float, float, float, float, float, float]:
        """Return (cx, cy, tx, ty, nx, ny) at 1D path coordinate s in [0, world_length]."""
        s_clamped = min(self.world_length, max(0.0, float(s)))
        if self.layout_mode in ("straight", "t_junction", "x_junction"):
            return s_clamped, 0.0, 1.0, 0.0, 0.0, 1.0

        if s_clamped <= L_BEND_START_S:
            return s_clamped, 0.0, 1.0, 0.0, 0.0, 1.0
        if s_clamped < L_BEND_END_S:
            theta = (s_clamped - L_BEND_START_S) / L_BEND_RADIUS
            cx = L_BEND_START_S + L_BEND_RADIUS * math.sin(theta)
            cy = -L_BEND_RADIUS + L_BEND_RADIUS * math.cos(theta)
            tx = math.cos(theta)
            ty = -math.sin(theta)
            nx = math.sin(theta)
            ny = math.cos(theta)
            return cx, cy, tx, ty, nx, ny
        rem = s_clamped - L_BEND_END_S
        return L_BEND_X, -L_BEND_RADIUS - rem, 0.0, -1.0, 1.0, 0.0

    def path_to_world(
        self, s: float, lateral_y: float, direction: str = "outbound"
    ) -> tuple[float, float, float, float]:
        """Map 1D path progress s and lateral offset to 2D (wx, wy, hx, hy)."""
        cx, cy, tx, ty, nx, ny = self.centerline_frame_at(s)
        wx = cx + lateral_y * nx
        wy = cy + lateral_y * ny
        if direction == "inbound":
            return wx, wy, -tx, -ty
        return wx, wy, tx, ty

    def distance_to_world_x(self, distance_km: float) -> float:
        clamped = min(self.total_distance_km, max(0.0, float(distance_km)))
        return clamped * WORLD_PX_PER_KM

    def lane_y(self, direction: str, lane: str = "outer") -> float:
        """Return world Y coordinate for a given direction ('outbound'/'inbound') and lane ('outer'/'inner')."""
        if direction not in ("outbound", "inbound"):
            raise ValueError(f"Invalid direction: {direction!r}")
        if lane not in ("outer", "inner"):
            raise ValueError(f"Invalid lane: {lane!r}")
        base = OUTER_LANE_Y if lane == "outer" else INNER_LANE_Y
        return base if direction == "outbound" else -base

    def stop_bay_y(self, direction: str) -> float:
        """Return world Y coordinate for a bus dwelling in the curbside stop bay."""
        if direction == "outbound":
            return OUTER_LANE_Y + 6.0
        if direction == "inbound":
            return -(OUTER_LANE_Y + 6.0)
        raise ValueError(f"Invalid direction: {direction!r}")

    def _build_level4_stops(self) -> list[StopLayout]:
        from visualization.level4_network import LEVEL4_STOPS

        result: list[StopLayout] = []
        for idx, st in enumerate(LEVEL4_STOPS):
            result.append(
                StopLayout(
                    stop_index=idx,
                    stop_id=st.stop_id,
                    name=st.stop_id,
                    distance_km=st.dist_from_center_km,
                    world_x=st.world_x,
                    outbound_lane_y=self.lane_y("outbound", "outer"),
                    inbound_lane_y=self.lane_y("inbound", "outer"),
                    outbound_bay_y=self.stop_bay_y("outbound"),
                    inbound_bay_y=self.stop_bay_y("inbound"),
                    is_terminal=st.is_terminal,
                    world_y=st.world_y,
                    arm=st.arm,
                    bays=st.bays,
                )
            )
        return result

    def _build_level4_intersections(self) -> list[IntersectionLayout]:
        return [
            IntersectionLayout(
                segment_index=X_JUNCTION_SEGMENT,
                distance_km=2.50,
                world_x=0.0,
                outbound_stop_line_x=-X_STOP_OFFSET_X,
                inbound_stop_line_x=X_STOP_OFFSET_X,
                signals=(
                    {
                        "segment_index": X_JUNCTION_SEGMENT,
                        "direction": "outbound",
                        "cycle_min": 2.0,
                        "green_ratio": 0.5,
                        "saturation_ratio": 0.45,
                    },
                    {
                        "segment_index": X_JUNCTION_SEGMENT,
                        "direction": "inbound",
                        "cycle_min": 2.0,
                        "green_ratio": 0.5,
                        "saturation_ratio": 0.45,
                    },
                ),
            )
        ]

    def _build_stops(self) -> list[StopLayout]:
        raw_stops = self.route_data.get("stops", [])
        result: list[StopLayout] = []
        n = len(self.stop_distances)
        for idx, dist_km in enumerate(self.stop_distances):
            raw = raw_stops[idx] if idx < len(raw_stops) else {}
            stop_id = str(raw.get("stop_id", f"ST{idx + 1:02d}"))
            name = str(raw.get("name", stop_id))
            result.append(
                StopLayout(
                    stop_index=idx,
                    stop_id=stop_id,
                    name=name,
                    distance_km=dist_km,
                    world_x=self.distance_to_world_x(dist_km),
                    outbound_lane_y=self.lane_y("outbound", "outer"),
                    inbound_lane_y=self.lane_y("inbound", "outer"),
                    outbound_bay_y=self.stop_bay_y("outbound"),
                    inbound_bay_y=self.stop_bay_y("inbound"),
                    is_terminal=idx in (0, n - 1),
                )
            )
        return result

    def _build_intersections(self) -> list[IntersectionLayout]:
        by_seg: dict[int, list[dict[str, Any]]] = {}
        for sig in self.expanded_signals:
            by_seg.setdefault(int(sig["segment_index"]), []).append(sig)

        intersections: list[IntersectionLayout] = []
        for seg_idx in sorted(by_seg):
            if not (0 <= seg_idx < len(self.stop_distances) - 1):
                continue
            mid_km = 0.5 * (self.stop_distances[seg_idx] + self.stop_distances[seg_idx + 1])
            wx = self.distance_to_world_x(mid_km)
            intersections.append(
                IntersectionLayout(
                    segment_index=seg_idx,
                    distance_km=mid_km,
                    world_x=wx,
                    outbound_stop_line_x=wx - STOP_LINE_OFFSET,
                    inbound_stop_line_x=wx + STOP_LINE_OFFSET,
                    signals=tuple(by_seg[seg_idx]),
                )
            )
        return intersections

    def bus_stop_line_hold_x(self, inter: IntersectionLayout, direction: str) -> float:
        """World X of a bus center when its front bumper is aligned with the stop line."""
        if direction == "outbound":
            return inter.outbound_stop_line_x - BUS_HALF_LENGTH
        return inter.inbound_stop_line_x + BUS_HALF_LENGTH

    def nearest_intersection_for_distance(
        self, distance_km: float, tol_km: float = 0.05
    ) -> IntersectionLayout | None:
        """Find the intersection matching a signal midpoint distance_km."""
        best: IntersectionLayout | None = None
        best_err = tol_km
        for inter in self.intersections:
            err = abs(inter.distance_km - float(distance_km))
            if err <= best_err:
                best_err = err
                best = inter
        return best

    def bus_world_x_for_traversal(
        self,
        from_km: float,
        to_km: float,
        direction: str,
        segment_index: int,
        phase_stage: str,
        stage_fraction: float,
    ) -> float:
        """Map a bus's traversal progress continuously so its front bumper meets the stop line."""
        from_x = self.distance_to_world_x(from_km)
        to_x = self.distance_to_world_x(to_km)
        inter = self.intersection_by_segment.get(segment_index)
        if inter is None or phase_stage == "linear":
            return from_x + stage_fraction * (to_x - from_x)

        hold_x = self.bus_stop_line_hold_x(inter, direction)
        if direction == "outbound":
            hold_x = max(from_x, min(to_x, hold_x))
        else:
            hold_x = min(from_x, max(to_x, hold_x))

        if phase_stage == "approach":
            return from_x + stage_fraction * (hold_x - from_x)
        if phase_stage == "wait":
            return hold_x
        return hold_x + stage_fraction * (to_x - hold_x)


class BusTrackInterpolator:
    """Exact piecewise bus motion interpolator using actual stop distances & traversals."""

    def __init__(
        self,
        simulation_output: dict[str, Any],
        corridor: UrbanCorridorModel,
        *,
        phase_controlled: bool = True,
    ) -> None:
        positions = simulation_output.get("positions", [])
        if not isinstance(positions, list):
            raise TypeError("simulation_output['positions'] must be a list.")

        self.corridor = corridor
        self.phase_controlled = phase_controlled
        tracks: dict[str, list[dict[str, Any]]] = {}
        for row in positions:
            bus_id = str(row["bus_id"])
            tracks.setdefault(bus_id, []).append(row)

        self.bus_ids: list[str] = sorted(tracks.keys())
        self._tracks: dict[str, list[dict[str, Any]]] = {}
        self._times: dict[str, list[float]] = {}
        max_time = 0.0

        for bus_id in self.bus_ids:
            ordered = sorted(tracks[bus_id], key=lambda item: float(item["time_min"]))
            self._tracks[bus_id] = ordered
            times = [float(item["time_min"]) for item in ordered]
            self._times[bus_id] = times
            if times:
                max_time = max(max_time, times[-1])

        self._traversals: dict[str, list[dict[str, Any]]] = {bid: [] for bid in self.bus_ids}
        self._trav_entries: dict[str, list[float]] = {bid: [] for bid in self.bus_ids}
        raw_traversals = simulation_output.get("segment_traversals", [])
        if isinstance(raw_traversals, list):
            by_bus: dict[str, list[dict[str, Any]]] = {}
            for tr in raw_traversals:
                if not isinstance(tr, dict) or "bus_id" not in tr:
                    continue
                bid = str(tr["bus_id"])
                if bid in self._traversals:
                    by_bus.setdefault(bid, []).append(tr)
            for bid, items in by_bus.items():
                ordered_tr = sorted(items, key=lambda x: float(x["entry_time_min"]))
                self._traversals[bid] = ordered_tr
                self._trav_entries[bid] = [float(x["entry_time_min"]) for x in ordered_tr]

        meta_duration = simulation_output.get("metadata", {}).get("duration_min")
        self.duration_min: float = float(meta_duration) if meta_duration is not None else max_time

    def _stop_km(self, stop_id: str | None) -> float | None:
        if not stop_id:
            return None
        stop = self.corridor.stop_by_id.get(str(stop_id))
        return stop.distance_km if stop is not None else None

    def _traversal_state_at(
        self, bus_id: str, t: float, ref_snap: dict[str, Any]
    ) -> BusFrameState | None:
        entries = self._trav_entries.get(bus_id, [])
        if not entries:
            return None
        idx = bisect_right(entries, t) - 1
        if idx < 0:
            return None
        tr = self._traversals[bus_id][idx]
        entry_t = float(tr["entry_time_min"])
        exit_t = float(tr["exit_time_min"])
        if not (entry_t <= t < exit_t):
            return None

        seg_idx = int(tr["segment_index"])
        direction = str(tr["direction"])
        from_km = self._stop_km(tr.get("from_stop_id"))
        to_km = self._stop_km(tr.get("to_stop_id"))
        if from_km is None or to_km is None:
            if direction == "outbound":
                from_km = self.corridor.stop_distances[seg_idx]
                to_km = self.corridor.stop_distances[seg_idx + 1]
            else:
                from_km = self.corridor.stop_distances[seg_idx + 1]
                to_km = self.corridor.stop_distances[seg_idx]

        travel_time = float(tr.get("travel_time_min", exit_t - entry_t))
        sig_delay = float(tr.get("signal_delay_min", 0.0))
        mid_km = 0.5 * (from_km + to_km)
        waiting = False
        has_signal = seg_idx in self.corridor.intersection_by_segment

        if self.phase_controlled and has_signal and sig_delay > 0.0:
            sig_arrival = entry_t + travel_time * 0.5
            sig_release = sig_arrival + sig_delay
            if t < sig_arrival:
                denom = max(1e-9, sig_arrival - entry_t)
                u = min(1.0, max(0.0, (t - entry_t) / denom))
                # Gentle deceleration into the stop line
                frac = 1.0 - (1.0 - u) ** 1.5
                dist_km = from_km + frac * (mid_km - from_km)
                wx = self.corridor.bus_world_x_for_traversal(
                    from_km, to_km, direction, seg_idx, "approach", frac
                )
            elif t < sig_release:
                dist_km = mid_km
                waiting = True
                wx = self.corridor.bus_world_x_for_traversal(
                    from_km, to_km, direction, seg_idx, "wait", 1.0
                )
            else:
                denom = max(1e-9, exit_t - sig_release)
                u = min(1.0, max(0.0, (t - sig_release) / denom))
                # Gentle acceleration away from the stop line after green
                frac = u ** 1.35
                dist_km = mid_km + frac * (to_km - mid_km)
                wx = self.corridor.bus_world_x_for_traversal(
                    from_km, to_km, direction, seg_idx, "depart", frac
                )
        else:
            denom = max(1e-9, exit_t - entry_t)
            frac = min(1.0, max(0.0, (t - entry_t) / denom))
            dist_km = from_km + frac * (to_km - from_km)
            wx = self.corridor.bus_world_x_for_traversal(
                from_km, to_km, direction, seg_idx, "linear", frac
            )

        return BusFrameState(
            bus_id=bus_id,
            direction=direction,
            distance_km=min(self.corridor.total_distance_km, max(0.0, dist_km)),
            world_x=wx,
            world_y=self.corridor.lane_y(direction, "outer"),
            status="in_transit",
            passenger_count=int(ref_snap["passenger_count"]),
            capacity=int(ref_snap["capacity"]),
            current_stop_id=None,
            waiting_at_signal=waiting,
            signal_segment_index=seg_idx if waiting else None,
        )

    def state_at(self, time_min: float) -> list[BusFrameState]:
        t = min(self.duration_min, max(0.0, float(time_min)))
        states: list[BusFrameState] = []

        for bus_id in self.bus_ids:
            times = self._times[bus_id]
            track = self._tracks[bus_id]
            if not times:
                continue

            idx = bisect_right(times, t) - 1
            ref_idx = max(0, min(len(track) - 1, idx))
            ref_snap = track[ref_idx]

            trav_state = self._traversal_state_at(bus_id, t, ref_snap)
            if trav_state is not None:
                states.append(trav_state)
                continue

            if idx < 0:
                states.append(self._from_snapshot(track[0]))
                continue
            if idx >= len(track) - 1:
                states.append(self._from_snapshot(track[-1]))
                continue

            p0 = track[idx]
            p1 = track[idx + 1]
            t0 = times[idx]
            t1 = times[idx + 1]

            if (
                math.isclose(t, t0, abs_tol=1e-9)
                or t1 <= t0
                or p0.get("direction") != p1.get("direction")
                or p0.get("status") != "in_transit"
                or bool(p0.get("waiting_at_signal", False))
            ):
                states.append(self._from_snapshot(p0))
                continue

            alpha = min(1.0, max(0.0, (t - t0) / (t1 - t0)))
            d0 = float(p0["distance_km"])
            d1 = float(p1["distance_km"])
            direction = str(p0["direction"])
            if (direction == "outbound" and d1 < d0) or (direction == "inbound" and d1 > d0):
                interp_d = d0
            else:
                interp_d = d0 + alpha * (d1 - d0)

            clamped_d = min(self.corridor.total_distance_km, max(0.0, interp_d))
            states.append(
                BusFrameState(
                    bus_id=bus_id,
                    direction=direction,
                    distance_km=clamped_d,
                    world_x=self.corridor.distance_to_world_x(clamped_d),
                    world_y=self.corridor.lane_y(direction, "outer"),
                    status=str(p0["status"]),
                    passenger_count=int(p0["passenger_count"]),
                    capacity=int(p0["capacity"]),
                    current_stop_id=p0.get("current_stop_id"),
                    waiting_at_signal=False,
                    signal_segment_index=None,
                )
            )
        return states

    def _from_snapshot(self, snap: dict[str, Any]) -> BusFrameState:
        direction = str(snap["direction"])
        status = str(snap["status"])
        dist_km = min(self.corridor.total_distance_km, max(0.0, float(snap["distance_km"])))
        waiting = bool(snap.get("waiting_at_signal", False))
        wx = self.corridor.distance_to_world_x(dist_km)
        sig_seg_idx: int | None = None
        if waiting:
            inter = self.corridor.nearest_intersection_for_distance(dist_km)
            if inter is not None:
                wx = self.corridor.bus_stop_line_hold_x(inter, direction)
                sig_seg_idx = inter.segment_index
        if status in ("dwelling", "layover", "finished"):
            wy = self.corridor.stop_bay_y(direction)
        else:
            wy = self.corridor.lane_y(direction, "outer")
        return BusFrameState(
            bus_id=str(snap["bus_id"]),
            direction=direction,
            distance_km=dist_km,
            world_x=wx,
            world_y=wy,
            status=status,
            passenger_count=int(snap["passenger_count"]),
            capacity=int(snap["capacity"]),
            current_stop_id=snap.get("current_stop_id"),
            waiting_at_signal=waiting,
            signal_segment_index=sig_seg_idx,
        )


class QueueTrackInterpolator:
    """Looks up per-stop waiting passenger queue counts from SimulationOutput['queues']."""

    def __init__(self, simulation_output: dict[str, Any]) -> None:
        raw_queues = simulation_output.get("queues", [])
        by_time: dict[float, dict[str, tuple[int, int]]] = {}
        if isinstance(raw_queues, list):
            for row in raw_queues:
                t = float(row["time_min"])
                stop_id = str(row["stop_id"])
                out_q = int(row.get("outbound_queue_count", 0))
                in_q = int(row.get("inbound_queue_count", 0))
                by_time.setdefault(t, {})[stop_id] = (out_q, in_q)
        self._times: list[float] = sorted(by_time.keys())
        self._frames: list[dict[str, tuple[int, int]]] = [by_time[t] for t in self._times]

    def queues_at(self, time_min: float) -> dict[str, tuple[int, int]]:
        if not self._times:
            return {}
        idx = bisect_right(self._times, float(time_min)) - 1
        idx = max(0, min(len(self._frames) - 1, idx))
        return self._frames[idx]


def _compute_safe_speed(
    current_speed: float,
    max_speed: float,
    obstacle_gap: float,
    brake_distance: float,
    accel: float,
    dt: float,
) -> float:
    """Compute smoothly braked or accelerated speed given bumper clearance ahead."""
    if obstacle_gap <= 1.0:
        target_speed = 0.0
    elif obstacle_gap < brake_distance:
        ratio = max(0.0, obstacle_gap / max(1e-6, brake_distance))
        target_speed = max_speed * (ratio ** 0.85)
    else:
        target_speed = max_speed

    if current_speed < target_speed:
        return min(target_speed, current_speed + accel * dt)
    return max(target_speed, current_speed - accel * 2.2 * dt)


class VisualTrafficController:
    """Stateful visual-only car traffic with smooth braking, red-light stopping, and queuing.

    Clearly separate from the simulation engine: cars are decorative visual context
    scaled by corridor traffic volume and never affect bus timing or KPIs.
    """

    def __init__(
        self,
        corridor: UrbanCorridorModel,
        *,
        traffic_volume: float = 320.0,
        dedicated_bus_lane: bool = False,
        phase_controlled: bool = True,
        min_car_gap: float = 26.0,
        min_bus_gap: float = 38.0,
        brake_distance: float = 75.0,
    ) -> None:
        self.corridor = corridor
        self.traffic_volume = max(0.0, float(traffic_volume))
        self.dedicated_bus_lane = bool(dedicated_bus_lane)
        self.phase_controlled = bool(phase_controlled)
        self.min_car_gap = float(min_car_gap)
        self.min_bus_gap = float(min_bus_gap)
        self.brake_distance = float(brake_distance)
        self.cars: list[VisualCar] = []
        self._last_time_min: float = 0.0
        self.reset()

    def _target_car_count(self) -> int:
        if self.traffic_volume <= 0.0:
            return 0
        # 4..36 visual cars scaled smoothly by traffic volume (0..1000 veh/h/dir)
        scaled = int(round((self.traffic_volume / 1000.0) * 32.0))
        return max(4, min(36, scaled + (scaled % 2)))

    def reset(self) -> None:
        self.cars = []
        self._last_time_min = 0.0
        total = self._target_car_count()
        if total <= 0:
            return

        per_dir = total // 2
        lanes = ("inner",) if self.dedicated_bus_lane else ("inner", "outer")
        world_len = self.corridor.world_length
        # Base cruising speed: ~32-44 km/h in world units/min
        for idx in range(total):
            direction = "outbound" if idx % 2 == 0 else "inbound"
            slot = idx // 2
            lane = lanes[slot % len(lanes)]
            frac = (slot + 0.35) / max(1, per_dir)
            wx = frac * world_len if direction == "outbound" else world_len * (1.0 - frac)
            # Keep initial spawn slightly clear of intersection boxes
            for inter in self.corridor.intersections:
                if abs(wx - inter.world_x) < STOP_LINE_OFFSET + 14.0:
                    wx = (
                        inter.outbound_stop_line_x - 18.0
                        if direction == "outbound"
                        else inter.inbound_stop_line_x + 18.0
                    )
            max_spd = (0.55 + 0.05 * (slot % 3)) * WORLD_PX_PER_KM  # ~33-40 km/h
            self.cars.append(
                VisualCar(
                    car_id=f"CAR-{idx + 1:02d}",
                    direction=direction,
                    lane=lane,
                    world_x=max(0.0, min(world_len, wx)),
                    speed=max_spd * 0.6,
                    max_speed=max_spd,
                    color_index=idx % 5,
                )
            )

    def _active_red_stop_lines(self, time_min: float, direction: str) -> list[float]:
        if not self.phase_controlled:
            return []
        lines: list[float] = []
        for inter in self.corridor.intersections:
            for sig in inter.signals:
                if sig["direction"] != direction:
                    continue
                phase = evaluate_signal_phase(
                    time_min,
                    int(sig["segment_index"]),
                    direction,
                    float(sig["cycle_min"]),
                    float(sig["green_ratio"]),
                    phase_controlled=True,
                )
                if phase in ("red", "amber"):
                    stop_x = (
                        inter.outbound_stop_line_x
                        if direction == "outbound"
                        else inter.inbound_stop_line_x
                    )
                    lines.append(stop_x)
                    break
        return lines

    def update(
        self,
        time_min: float,
        bus_states: list[BusFrameState],
        side_cars: list[SideRoadCar] | None = None,
    ) -> list[VisualCar]:
        t = max(0.0, float(time_min))
        dt = t - self._last_time_min
        if dt < -1e-6 or dt > 0.35:
            # Timeline jumped or scrubbed: reset and warm-step briefly so queues look natural
            self.reset()
            warm_start = max(0.0, t - 0.8)
            steps = 16
            step_dt = (t - warm_start) / steps if t > warm_start else 0.0
            if step_dt > 1e-6:
                for i in range(steps):
                    self._step(warm_start + (i + 1) * step_dt, step_dt, bus_states, side_cars)
            self._last_time_min = t
            return list(self.cars)

        if dt > 1e-6:
            # Sub-step if dt is larger than 0.05 min to prevent tunneling past stop bars
            n_sub = max(1, int(math.ceil(dt / 0.05)))
            sub_dt = dt / n_sub
            for i in range(n_sub):
                self._step(self._last_time_min + (i + 1) * sub_dt, sub_dt, bus_states, side_cars)
            self._last_time_min = t
        return list(self.cars)

    def _step(
        self,
        time_min: float,
        dt: float,
        bus_states: list[BusFrameState],
        side_cars: list[SideRoadCar] | None = None,
    ) -> None:
        world_len = self.corridor.world_length
        min_car_gap = self.min_car_gap
        min_bus_gap = self.min_bus_gap
        accel = 140.0 * WORLD_PX_PER_KM / 60.0  # smooth acceleration
        brake_dist = self.brake_distance
        merge_lane = "inner" if self.dedicated_bus_lane else "outer"

        for direction in ("outbound", "inbound"):
            dir_sign = 1.0 if direction == "outbound" else -1.0
            red_lines = self._active_red_stop_lines(time_min, direction)

            for lane in ("inner", "outer"):
                lane_cars = [c for c in self.cars if c.direction == direction and c.lane == lane]
                if not lane_cars:
                    continue

                # Sort front-to-back along travel direction
                lane_cars.sort(
                    key=lambda c: c.world_x,
                    reverse=(direction == "outbound"),
                )

                # In-transit buses occupy the outer lane (only block cars if cars share outer lane)
                lane_buses: list[float] = []
                if lane == "outer" and not self.dedicated_bus_lane:
                    lane_buses = [
                        b.world_x
                        for b in bus_states
                        if b.direction == direction and b.status == "in_transit"
                    ]

                # Merged / turning side-road cars occupying this outbound lane
                merged_side_xs: list[float] = []
                if side_cars and direction == "outbound" and lane == merge_lane:
                    merged_side_xs = [
                        sc.world_x
                        for sc in side_cars
                        if sc.state in ("turning", "merged_east")
                    ]

                for i, car in enumerate(lane_cars):
                    car.waiting_at_signal = False
                    car.waiting_in_queue = False

                    # Nearest obstacle distance ahead (in travel direction, bumper-to-bumper)
                    obstacle_gap = float("inf")
                    obstacle_kind = "none"

                    # 1. Red/amber stop line ahead (only if front bumper has NOT crossed stop line)
                    front_x = car.world_x + dir_sign * CAR_HALF_LENGTH
                    for stop_x in red_lines:
                        dist_to_line = (stop_x - front_x) * dir_sign
                        if dist_to_line >= -1.0 and dist_to_line < obstacle_gap:
                            obstacle_gap = max(0.0, dist_to_line - 2.0)
                            obstacle_kind = "signal"

                    # 2. Car directly ahead in same lane
                    if i > 0:
                        leader = lane_cars[i - 1]
                        gap = (leader.world_x - car.world_x) * dir_sign - min_car_gap
                        if gap < obstacle_gap:
                            obstacle_gap = max(0.0, gap)
                            obstacle_kind = "queue"

                    # 3. Bus ahead in shared outer lane (never overlap an in-transit bus)
                    for bx in lane_buses:
                        center_dist = (bx - car.world_x) * dir_sign
                        if abs(center_dist) < BUS_HALF_LENGTH + CAR_HALF_LENGTH + 2.0:
                            # If a bus just re-entered from a stop bay beside this car, shift car to inner lane
                            car.lane = "inner"
                            break
                        gap = center_dist - min_bus_gap
                        if center_dist > 0.0 and gap < obstacle_gap:
                            obstacle_gap = max(0.0, gap)
                            obstacle_kind = "queue"

                    # 4. Side-road car ahead in outbound merge lane
                    for sx in merged_side_xs:
                        center_dist = sx - car.world_x
                        if center_dist > 0.0:
                            gap = center_dist - min_car_gap
                            if gap < obstacle_gap:
                                obstacle_gap = max(0.0, gap)
                                obstacle_kind = "queue"

                    car.speed = _compute_safe_speed(
                        car.speed, car.max_speed, obstacle_gap, brake_dist, accel, dt
                    )

                    move = car.speed * dt
                    # Hard clamp: NEVER cross an active red stop line or overlap leader
                    if obstacle_kind != "none" and move > obstacle_gap:
                        move = max(0.0, obstacle_gap)
                        car.speed = 0.0

                    if obstacle_kind == "signal" and obstacle_gap <= 6.0:
                        car.waiting_at_signal = True
                    elif obstacle_kind == "queue" and obstacle_gap <= 8.0 and car.speed < car.max_speed * 0.25:
                        car.waiting_in_queue = True

                    car.world_x += dir_sign * move

                    # Wrap around corridor ends cleanly
                    if direction == "outbound" and car.world_x > world_len + 20.0:
                        car.world_x = -10.0
                    elif direction == "inbound" and car.world_x < -20.0:
                        car.world_x = world_len + 10.0


class SideRoadTrafficController:
    """Visual-only car traffic on the Level 3 perpendicular side road (NOT simulated).

    Northbound cars approach the T-junction, stop at SIDE_ROAD_STOP_Y on red,
    and on green smoothly traverse the intersection along a 90-degree turn onto
    the outbound main road, continuing East until exiting the scene naturally.
    """

    def __init__(
        self,
        corridor: UrbanCorridorModel,
        *,
        traffic_volume: float = 320.0,
        dedicated_bus_lane: bool = False,
        phase_controlled: bool = True,
        min_car_gap: float = 26.0,
        min_bus_gap: float = 38.0,
        merge_upstream_clearance: float = 95.0,
        merge_downstream_clearance: float = 48.0,
        brake_distance: float = 75.0,
    ) -> None:
        self.corridor = corridor
        self.traffic_volume = max(0.0, float(traffic_volume))
        self.dedicated_bus_lane = bool(dedicated_bus_lane)
        self.phase_controlled = bool(phase_controlled)
        self.min_car_gap = float(min_car_gap)
        self.min_bus_gap = float(min_bus_gap)
        self.merge_upstream_clearance = float(merge_upstream_clearance)
        self.merge_downstream_clearance = float(merge_downstream_clearance)
        self.brake_distance = float(brake_distance)
        self.cars: list[SideRoadCar] = []
        self._last_time_min: float = 0.0
        self.junction_inter = self._resolve_junction_intersection()
        self.reset()

    def _resolve_junction_intersection(self) -> IntersectionLayout | None:
        if self.corridor.layout_mode != "t_junction":
            return None
        if T_JUNCTION_SEGMENT in self.corridor.intersection_by_segment:
            return self.corridor.intersection_by_segment[T_JUNCTION_SEGMENT]
        if self.corridor.intersections:
            return self.corridor.intersections[len(self.corridor.intersections) // 2]
        return None

    def _target_merge_y(self) -> float:
        # In S2/S5 dedicated bus lane, turning cars merge into the inner general lane (18.0),
        # never the exclusive outer bus lane (40.0).
        return INNER_LANE_Y if self.dedicated_bus_lane else OUTER_LANE_Y

    def reset(self) -> None:
        self.cars = []
        self._last_time_min = 0.0
        if self.junction_inter is None or self.traffic_volume <= 0.0:
            return

        jx = self.junction_inter.world_x
        y_min = SIDE_ROAD_STOP_Y + 18.0
        y_max = ROAD_HALF_WIDTH + SIDE_ROAD_LENGTH - 20.0
        per_dir = max(2, min(5, int(round((self.traffic_volume / 1000.0) * 4.0)) + 2))
        span = y_max - y_min

        for idx in range(per_dir * 2):
            direction = "northbound" if idx % 2 == 0 else "southbound"
            slot = idx // 2
            wy = y_min + ((slot + 0.4) / per_dir) * span
            wx = jx + SIDE_ROAD_LANE_OFFSET if direction == "northbound" else jx - SIDE_ROAD_LANE_OFFSET
            max_spd = (0.42 + 0.04 * (slot % 3)) * WORLD_PX_PER_KM
            self.cars.append(
                SideRoadCar(
                    car_id=f"SCAR-{idx + 1:02d}",
                    direction=direction,
                    world_x=wx,
                    world_y=wy,
                    speed=max_spd * 0.5,
                    max_speed=max_spd,
                    color_index=(idx + 1) % 5,
                    heading_x=0.0,
                    heading_y=-1.0 if direction == "northbound" else 1.0,
                    state="approach" if direction == "northbound" else "southbound",
                )
            )

    def update(
        self,
        time_min: float,
        bus_states: list[BusFrameState] | None = None,
        main_cars: list[VisualCar] | None = None,
    ) -> list[SideRoadCar]:
        if self.junction_inter is None:
            return []
        buses = bus_states or []
        mcars = main_cars or []
        t = max(0.0, float(time_min))
        dt = t - self._last_time_min
        if dt < -1e-6 or dt > 0.35:
            self.reset()
            warm_start = max(0.0, t - 0.8)
            steps = 16
            step_dt = (t - warm_start) / steps if t > warm_start else 0.0
            if step_dt > 1e-6:
                for i in range(steps):
                    self._step(warm_start + (i + 1) * step_dt, step_dt, buses, mcars)
            self._last_time_min = t
            return [c for c in self.cars if not c.state.startswith("waiting_spawn")]

        if dt > 1e-6:
            n_sub = max(1, int(math.ceil(dt / 0.05)))
            sub_dt = dt / n_sub
            for i in range(n_sub):
                self._step(self._last_time_min + (i + 1) * sub_dt, sub_dt, buses, mcars)
            self._last_time_min = t
        return [c for c in self.cars if not c.state.startswith("waiting_spawn")]

    def _has_safe_merge_gap(
        self,
        jx: float,
        bus_states: list[BusFrameState],
        main_cars: list[VisualCar],
        turn_exit_x: float,
    ) -> bool:
        """Return True only if merging into the outbound main road has safe clearance."""
        up = self.merge_upstream_clearance
        down = self.merge_downstream_clearance
        merge_lane = "inner" if self.dedicated_bus_lane else "outer"

        # 1. Check approaching/present outbound buses in the junction & merge zone
        for bus in bus_states:
            if bus.direction != "outbound" or bus.status != "in_transit":
                continue
            # In mixed traffic (S0/S1/S3/S4), buses share the outer merge lane;
            # in S2/S5, cars still must not enter the junction box if a bus is right inside it.
            eff_up = up if not self.dedicated_bus_lane else 38.0
            eff_down = down if not self.dedicated_bus_lane else 28.0
            if (jx - eff_up) <= bus.world_x <= (turn_exit_x + eff_down):
                return False

        # 2. Check main-road outbound cars in the target merge lane
        for car in main_cars:
            if car.direction != "outbound" or car.lane != merge_lane:
                continue
            if (jx - up * 0.75) <= car.world_x <= (turn_exit_x + down):
                return False

        # 3. Check other side-road cars currently turning or just past the merge exit
        for sc in self.cars:
            if sc.state == "turning":
                return False
            if sc.state == "merged_east" and sc.world_x <= (turn_exit_x + self.min_car_gap):
                return False

        return True

    def _step(
        self,
        time_min: float,
        dt: float,
        bus_states: list[BusFrameState],
        main_cars: list[VisualCar],
    ) -> None:
        if self.junction_inter is None:
            return
        jx = self.junction_inter.world_x
        y_bottom = ROAD_HALF_WIDTH + SIDE_ROAD_LENGTH
        merge_y = self._target_merge_y()
        merge_lane = "inner" if self.dedicated_bus_lane else "outer"
        turn_start_y = ROAD_HALF_WIDTH  # 51.0
        turn_radius = max(8.0, turn_start_y - merge_y)
        turn_arc_len = turn_radius * (math.pi / 2.0)
        arc_cx = jx + SIDE_ROAD_LANE_OFFSET + turn_radius
        exit_x = min(self.corridor.world_length + 30.0, jx + 680.0)

        min_gap = self.min_car_gap
        min_bus_gap = self.min_bus_gap
        accel = 130.0 * WORLD_PX_PER_KM / 60.0
        brake_dist = self.brake_distance

        sig = self.junction_inter.signals[0] if self.junction_inter.signals else None
        side_phase = (
            evaluate_side_road_signal_phase(
                time_min,
                int(sig["segment_index"]),
                float(sig["cycle_min"]),
                float(sig["green_ratio"]),
                phase_controlled=self.phase_controlled,
            )
            if sig is not None
            else "green"
        )
        side_red = side_phase in ("red", "amber", "average_delay")
        safe_gap_available = (
            False if side_red else self._has_safe_merge_gap(jx, bus_states, main_cars, arc_cx)
        )

        # 1. Northbound approach cars (on vertical side road, before turn)
        nb_approach = sorted(
            [c for c in self.cars if c.state == "approach"],
            key=lambda c: c.world_y,
        )
        for i, car in enumerate(nb_approach):
            car.waiting_at_signal = False
            car.waiting_in_queue = False
            car.heading_x, car.heading_y = 0.0, -1.0
            obstacle_gap = float("inf")
            obstacle_kind = "none"

            # Hold at stop line if signal is red/amber OR if no safe merge gap exists
            if side_red or not safe_gap_available:
                front_y = car.world_y - CAR_HALF_LENGTH
                dist_to_line = front_y - SIDE_ROAD_STOP_Y
                if dist_to_line >= -1.0 and dist_to_line < obstacle_gap:
                    obstacle_gap = max(0.0, dist_to_line - 2.0)
                    obstacle_kind = "signal" if side_red else "queue"

            if i > 0:
                leader = nb_approach[i - 1]
                gap = (car.world_y - leader.world_y) - min_gap
                if gap < obstacle_gap:
                    obstacle_gap = max(0.0, gap)
                    obstacle_kind = "queue"

            car.speed = _compute_safe_speed(
                car.speed, car.max_speed, obstacle_gap, brake_dist, accel, dt
            )
            move = car.speed * dt
            if obstacle_kind != "none" and move > obstacle_gap:
                move = max(0.0, obstacle_gap)
                car.speed = 0.0
            if obstacle_kind == "signal" and obstacle_gap <= 6.0:
                car.waiting_at_signal = True
            elif obstacle_kind == "queue" and obstacle_gap <= 8.0 and car.speed < car.max_speed * 0.25:
                car.waiting_in_queue = True

            car.world_y -= move
            if car.world_y <= turn_start_y:
                overshoot = turn_start_y - car.world_y
                car.state = "turning"
                car.turn_progress = min(1.0, overshoot / max(1e-6, turn_arc_len))
                theta = car.turn_progress * (math.pi / 2.0)
                car.world_x = arc_cx - turn_radius * math.cos(theta)
                car.world_y = turn_start_y - turn_radius * math.sin(theta)
                car.heading_x = math.sin(theta)
                car.heading_y = -math.cos(theta)

        # 2. Turning cars (smooth 90-degree arc onto outbound main road with safe arc spacing)
        turning_cars = sorted(
            [c for c in self.cars if c.state == "turning"],
            key=lambda c: c.turn_progress,
            reverse=True,
        )
        merged_all = sorted(
            [c for c in self.cars if c.state == "merged_east"],
            key=lambda c: c.world_x,
        )
        for i, car in enumerate(turning_cars):
            car.waiting_at_signal = False
            car.waiting_in_queue = False
            arc_s = car.turn_progress * turn_arc_len
            obstacle_gap = float("inf")
            if i > 0:
                leader_s = turning_cars[i - 1].turn_progress * turn_arc_len
                obstacle_gap = min(obstacle_gap, max(0.0, (leader_s - arc_s) - min_gap))
            if merged_all:
                first_merged_s = turn_arc_len + (merged_all[0].world_x - arc_cx)
                obstacle_gap = min(obstacle_gap, max(0.0, (first_merged_s - arc_s) - min_gap))

            car.speed = _compute_safe_speed(
                car.speed, car.max_speed, obstacle_gap, brake_dist, accel, dt
            )
            move = min(car.speed * dt, obstacle_gap)
            if obstacle_gap <= 6.0 and car.speed < car.max_speed * 0.25:
                car.waiting_in_queue = True
            car.turn_progress += move / max(1e-6, turn_arc_len)
            if car.turn_progress >= 1.0:
                rem = (car.turn_progress - 1.0) * turn_arc_len
                car.state = "merged_east"
                car.turn_progress = 1.0
                car.world_x = arc_cx + rem
                car.world_y = merge_y
                car.heading_x, car.heading_y = 1.0, 0.0
            else:
                theta = car.turn_progress * (math.pi / 2.0)
                car.world_x = arc_cx - turn_radius * math.cos(theta)
                car.world_y = turn_start_y - turn_radius * math.sin(theta)
                car.heading_x = math.sin(theta)
                car.heading_y = -math.cos(theta)

        # 3. Merged Eastbound cars (follow main-road cars, buses, and downstream signals)
        merged = sorted(
            [c for c in self.cars if c.state == "merged_east"],
            key=lambda c: c.world_x,
            reverse=True,
        )
        main_lane_xs = [
            mc.world_x for mc in main_cars if mc.direction == "outbound" and mc.lane == merge_lane
        ]
        out_bus_xs = (
            [b.world_x for b in bus_states if b.direction == "outbound" and b.status == "in_transit"]
            if not self.dedicated_bus_lane
            else []
        )
        downstream_red_xs: list[float] = []
        if self.phase_controlled:
            for inter in self.corridor.intersections:
                if inter.outbound_stop_line_x <= arc_cx:
                    continue
                for s_entry in inter.signals:
                    if s_entry["direction"] == "outbound":
                        ph = evaluate_signal_phase(
                            time_min,
                            int(s_entry["segment_index"]),
                            "outbound",
                            float(s_entry["cycle_min"]),
                            float(s_entry["green_ratio"]),
                            phase_controlled=True,
                        )
                        if ph in ("red", "amber"):
                            downstream_red_xs.append(inter.outbound_stop_line_x)
                        break

        for i, car in enumerate(merged):
            car.waiting_at_signal = False
            car.waiting_in_queue = False
            car.heading_x, car.heading_y = 1.0, 0.0
            obstacle_gap = float("inf")
            obstacle_kind = "none"

            front_x = car.world_x + CAR_HALF_LENGTH
            for r_x in downstream_red_xs:
                dist_line = r_x - front_x
                if dist_line >= -1.0 and dist_line < obstacle_gap:
                    obstacle_gap = max(0.0, dist_line - 2.0)
                    obstacle_kind = "signal"

            if i > 0:
                gap = (merged[i - 1].world_x - car.world_x) - min_gap
                if gap < obstacle_gap:
                    obstacle_gap = max(0.0, gap)
                    obstacle_kind = "queue"

            for mx in main_lane_xs:
                if mx > car.world_x:
                    gap = (mx - car.world_x) - min_gap
                    if gap < obstacle_gap:
                        obstacle_gap = max(0.0, gap)
                        obstacle_kind = "queue"

            for bx in out_bus_xs:
                if bx > car.world_x:
                    gap = (bx - car.world_x) - min_bus_gap
                    if gap < obstacle_gap:
                        obstacle_gap = max(0.0, gap)
                        obstacle_kind = "queue"

            car.speed = _compute_safe_speed(
                car.speed, car.max_speed, obstacle_gap, brake_dist, accel, dt
            )
            move = min(car.speed * dt, obstacle_gap)
            if obstacle_kind == "signal" and obstacle_gap <= 6.0:
                car.waiting_at_signal = True
            elif obstacle_kind == "queue" and obstacle_gap <= 8.0 and car.speed < car.max_speed * 0.25:
                car.waiting_in_queue = True
            car.world_x += move

            # Recycle cleanly after exiting downstream; defer spawn until side-road entrance is clear
            if car.world_x >= exit_x:
                car.state = "waiting_spawn_nb"
                car.turn_progress = 0.0
                car.speed = 0.0

        # 3b. Spawn deferred northbound cars at valid side-road entrance (strictly inside asphalt)
        y_nb_enter = y_bottom - CAR_HALF_LENGTH
        for car in [c for c in self.cars if c.state == "waiting_spawn_nb"]:
            approach_ys = [c.world_y for c in self.cars if c.state == "approach"]
            if all(y <= y_nb_enter - min_gap for y in approach_ys):
                car.state = "approach"
                car.turn_progress = 0.0
                car.world_x = jx + SIDE_ROAD_LANE_OFFSET
                car.world_y = y_nb_enter
                car.heading_x, car.heading_y = 0.0, -1.0
                car.speed = car.max_speed * 0.5

        # 4. Southbound side-road cars (enter via valid West->South right turn from main road)
        sb_entry_x = max(20.0, jx - 240.0)
        sb_turn_r = max(8.0, ROAD_HALF_WIDTH - merge_y)
        sb_arc_cx = jx - SIDE_ROAD_LANE_OFFSET - sb_turn_r
        sb_arc_len = sb_turn_r * (math.pi / 2.0)

        sb_cars = sorted(
            [c for c in self.cars if c.state == "southbound"],
            key=lambda c: c.world_y,
            reverse=True,
        )
        for i, car in enumerate(sb_cars):
            car.waiting_at_signal = False
            car.waiting_in_queue = False
            car.heading_x, car.heading_y = 0.0, 1.0
            obstacle_gap = float("inf")
            if i > 0:
                gap = (sb_cars[i - 1].world_y - car.world_y) - min_gap
                if gap < obstacle_gap:
                    obstacle_gap = max(0.0, gap)
            car.speed = _compute_safe_speed(
                car.speed, car.max_speed, obstacle_gap, brake_dist, accel, dt
            )
            move = min(car.speed * dt, obstacle_gap)
            if obstacle_gap <= 8.0 and car.speed < car.max_speed * 0.25:
                car.waiting_in_queue = True
            car.world_y += move
            if car.world_y >= y_bottom - CAR_HALF_LENGTH:
                car.state = "waiting_spawn_sb"
                car.turn_progress = 0.0
                car.speed = 0.0

        # 4b. Southbound right-turning cars (main road -> southbound side-road lane)
        sb_turning = sorted(
            [c for c in self.cars if c.state == "sb_turning"],
            key=lambda c: c.turn_progress,
            reverse=True,
        )
        sb_top_y = min(
            [c.world_y for c in self.cars if c.state == "southbound"],
            default=y_bottom,
        )
        for i, car in enumerate(sb_turning):
            car.waiting_at_signal = False
            car.waiting_in_queue = False
            arc_s = car.turn_progress * sb_arc_len
            obstacle_gap = float("inf")
            if i > 0:
                leader_s = sb_turning[i - 1].turn_progress * sb_arc_len
                obstacle_gap = min(obstacle_gap, max(0.0, (leader_s - arc_s) - min_gap))
            if sb_top_y < y_bottom:
                sb_lead_s = sb_arc_len + (sb_top_y - ROAD_HALF_WIDTH)
                obstacle_gap = min(obstacle_gap, max(0.0, (sb_lead_s - arc_s) - min_gap))
            car.speed = _compute_safe_speed(
                car.speed, car.max_speed, obstacle_gap, brake_dist, accel, dt
            )
            move = min(car.speed * dt, obstacle_gap)
            car.turn_progress += move / max(1e-6, sb_arc_len)
            if car.turn_progress >= 1.0:
                rem = (car.turn_progress - 1.0) * sb_arc_len
                car.state = "southbound"
                car.turn_progress = 1.0
                car.world_x = jx - SIDE_ROAD_LANE_OFFSET
                car.world_y = min(y_bottom - CAR_HALF_LENGTH, ROAD_HALF_WIDTH + rem)
                car.heading_x, car.heading_y = 0.0, 1.0
            else:
                theta = car.turn_progress * (math.pi / 2.0)
                car.world_x = sb_arc_cx + sb_turn_r * math.sin(theta)
                car.world_y = ROAD_HALF_WIDTH - sb_turn_r * math.cos(theta)
                car.heading_x = math.cos(theta)
                car.heading_y = math.sin(theta)

        # 4c. Southbound approach cars (on West outbound main road approaching right turn)
        sb_app = sorted(
            [c for c in self.cars if c.state == "sb_approach"],
            key=lambda c: c.world_x,
            reverse=True,
        )
        for i, car in enumerate(sb_app):
            car.waiting_at_signal = False
            car.waiting_in_queue = False
            car.heading_x, car.heading_y = 1.0, 0.0
            obstacle_gap = float("inf")
            if i > 0:
                obstacle_gap = min(obstacle_gap, max(0.0, (sb_app[i - 1].world_x - car.world_x) - min_gap))
            for mx in main_lane_xs:
                if mx > car.world_x:
                    obstacle_gap = min(obstacle_gap, max(0.0, (mx - car.world_x) - min_gap))
            for bx in out_bus_xs:
                if bx > car.world_x:
                    obstacle_gap = min(obstacle_gap, max(0.0, (bx - car.world_x) - min_bus_gap))
            car.speed = _compute_safe_speed(
                car.speed, car.max_speed, obstacle_gap, brake_dist, accel, dt
            )
            move = min(car.speed * dt, obstacle_gap)
            car.world_x += move
            if car.world_x >= sb_arc_cx:
                overshoot = car.world_x - sb_arc_cx
                car.state = "sb_turning"
                car.turn_progress = min(1.0, overshoot / max(1e-6, sb_arc_len))
                theta = car.turn_progress * (math.pi / 2.0)
                car.world_x = sb_arc_cx + sb_turn_r * math.sin(theta)
                car.world_y = ROAD_HALF_WIDTH - sb_turn_r * math.cos(theta)
                car.heading_x = math.cos(theta)
                car.heading_y = math.sin(theta)

        # 4d. Spawn deferred southbound cars at valid West main-road entrance when clear
        for car in [c for c in self.cars if c.state == "waiting_spawn_sb"]:
            sb_app_xs = [c.world_x for c in self.cars if c.state == "sb_approach"]
            clear_app = all(abs(x - sb_entry_x) >= min_gap for x in sb_app_xs)
            clear_main = all(abs(mx - sb_entry_x) >= min_gap for mx in main_lane_xs)
            clear_bus = all(abs(bx - sb_entry_x) >= min_bus_gap for bx in out_bus_xs)
            if clear_app and clear_main and clear_bus:
                car.state = "sb_approach"
                car.turn_progress = 0.0
                car.world_x = sb_entry_x
                car.world_y = merge_y
                car.heading_x, car.heading_y = 1.0, 0.0
                car.speed = car.max_speed * 0.5


class XJunctionTrafficController:
    """Visual-only 4-way X-junction traffic with straight, left, and right turns (NOT simulated)."""

    _EXIT_MAP: dict[tuple[str, str], str] = {
        ("N", "straight"): "S",
        ("N", "right"): "W",
        ("N", "left"): "E",
        ("S", "straight"): "N",
        ("S", "right"): "E",
        ("S", "left"): "W",
        ("E", "straight"): "W",
        ("E", "right"): "N",
        ("E", "left"): "S",
        ("W", "straight"): "E",
        ("W", "right"): "S",
        ("W", "left"): "N",
    }

    def __init__(
        self,
        corridor: UrbanCorridorModel,
        *,
        traffic_volume: float = 320.0,
        dedicated_bus_lane: bool = False,
        phase_controlled: bool = True,
        min_car_gap: float = 26.0,
        min_bus_gap: float = 38.0,
        brake_distance: float = 75.0,
    ) -> None:
        self.corridor = corridor
        self.traffic_volume = max(0.0, float(traffic_volume))
        self.dedicated_bus_lane = bool(dedicated_bus_lane)
        self.phase_controlled = bool(phase_controlled)
        self.min_car_gap = float(min_car_gap)
        self.min_bus_gap = float(min_bus_gap)
        self.brake_distance = float(brake_distance)
        self.cars: list[XJunctionCar] = []
        self._last_time_min: float = 0.0
        self.junction_inter = self._resolve_junction_intersection()
        self.reset()

    def _resolve_junction_intersection(self) -> IntersectionLayout | None:
        if self.corridor.layout_mode != "x_junction":
            return None
        if X_JUNCTION_SEGMENT in self.corridor.intersection_by_segment:
            return self.corridor.intersection_by_segment[X_JUNCTION_SEGMENT]
        if self.corridor.intersections:
            return self.corridor.intersections[len(self.corridor.intersections) // 2]
        return None

    def _ew_lane_y(self, direction: str) -> float:
        return self.corridor.lane_y(direction, "inner")

    def _path_geometry(
        self, approach: str, maneuver: str
    ) -> tuple[float, float, float, callable]:
        """Return (stop_s, junc_exit_s, total_s, eval_fn(s)->(wx,wy,hx,hy))."""
        jx = self.junction_inter.world_x
        v_end = ROAD_HALF_WIDTH + X_ROAD_LENGTH
        h_arm = 420.0
        ew_out_y = self._ew_lane_y("outbound")  # +18 or +40
        ew_in_y = self._ew_lane_y("inbound")    # -18 or -40

        if approach in ("N", "S"):
            sign_a = 1.0 if approach == "N" else -1.0  # N moves +Y, S moves -Y
            ax = jx - X_ROAD_LANE_OFFSET if approach == "N" else jx + X_ROAD_LANE_OFFSET
            start_y = -v_end if approach == "N" else v_end
            stop_y = -X_STOP_OFFSET_Y if approach == "N" else X_STOP_OFFSET_Y
            entry_y = -ROAD_HALF_WIDTH if approach == "N" else ROAD_HALF_WIDTH
            app_len = abs(entry_y - start_y)
            stop_s = abs(stop_y - start_y) - CAR_HALF_LENGTH

            if maneuver == "straight":
                junc_len = 2.0 * ROAD_HALF_WIDTH
                exit_len = v_end - ROAD_HALF_WIDTH
                total_s = app_len + junc_len + exit_len

                def eval_fn(s: float) -> tuple[float, float, float, float]:
                    return ax, start_y + sign_a * s, 0.0, sign_a

                return stop_s, app_len + junc_len, total_s, eval_fn

            if maneuver == "right":
                # N->W (into ew_in_y < 0) or S->E (into ew_out_y > 0)
                target_y = ew_in_y if approach == "N" else ew_out_y
                tx_sign = -1.0 if approach == "N" else 1.0
                radius = abs(target_y - entry_y)
                arc_len = radius * (math.pi / 2.0)
                exit_len = h_arm
                total_s = app_len + arc_len + exit_len
                arc_cx = ax + tx_sign * radius
                arc_cy = entry_y

                def eval_fn(s: float) -> tuple[float, float, float, float]:
                    if s <= app_len:
                        return ax, start_y + sign_a * s, 0.0, sign_a
                    if s <= app_len + arc_len:
                        th = ((s - app_len) / arc_len) * (math.pi / 2.0)
                        wx = arc_cx - tx_sign * radius * math.cos(th)
                        wy = arc_cy + sign_a * radius * math.sin(th)
                        return wx, wy, tx_sign * math.sin(th), sign_a * math.cos(th)
                    rem = s - (app_len + arc_len)
                    return arc_cx + tx_sign * rem, target_y, tx_sign, 0.0

                return stop_s, app_len + arc_len, total_s, eval_fn

            # Left turn: N->E (into ew_out_y > 0) or S->W (into ew_in_y < 0)
            target_y = ew_out_y if approach == "N" else ew_in_y
            tx_sign = 1.0 if approach == "N" else -1.0
            radius = abs(target_y - entry_y)
            arc_len = radius * (math.pi / 2.0)
            exit_len = h_arm
            total_s = app_len + arc_len + exit_len
            arc_cx = ax + tx_sign * radius
            arc_cy = entry_y

            def eval_fn(s: float) -> tuple[float, float, float, float]:
                if s <= app_len:
                    return ax, start_y + sign_a * s, 0.0, sign_a
                if s <= app_len + arc_len:
                    th = ((s - app_len) / arc_len) * (math.pi / 2.0)
                    wx = arc_cx - tx_sign * radius * math.cos(th)
                    wy = arc_cy + sign_a * radius * math.sin(th)
                    return wx, wy, tx_sign * math.sin(th), sign_a * math.cos(th)
                rem = s - (app_len + arc_len)
                return arc_cx + tx_sign * rem, target_y, tx_sign, 0.0

            return stop_s, app_len + arc_len, total_s, eval_fn

        # Horizontal approaches: "W" (+X) or "E" (-X) with dedicated median-side left-turn pocket
        # inside the inner lane [7.0, 29.0]: left turns at ±11.5, straight/right at ±23.0.
        sign_a = 1.0 if approach == "W" else -1.0
        if maneuver == "left":
            ay = 11.5 if approach == "W" else -11.5
        else:
            ay = 23.0 if approach == "W" else -23.0
        start_x = (jx - h_arm) if approach == "W" else (jx + h_arm)
        stop_x = (jx - X_STOP_OFFSET_X) if approach == "W" else (jx + X_STOP_OFFSET_X)
        entry_x = (jx - X_ROAD_HALF_WIDTH) if approach == "W" else (jx + X_ROAD_HALF_WIDTH)
        app_len = abs(entry_x - start_x)
        stop_s = abs(stop_x - start_x) - CAR_HALF_LENGTH

        if maneuver == "straight":
            junc_len = 2.0 * X_ROAD_HALF_WIDTH
            exit_len = h_arm
            total_s = app_len + junc_len + exit_len

            def eval_fn(s: float) -> tuple[float, float, float, float]:
                return start_x + sign_a * s, ay, sign_a, 0.0

            return stop_s, app_len + junc_len, total_s, eval_fn

        # Right or Left turn from W/E onto N/S
        if maneuver == "right":
            # W->S (+Y, jx - X_ROAD_LANE_OFFSET) or E->N (-Y, jx + X_ROAD_LANE_OFFSET)
            target_x = (jx - X_ROAD_LANE_OFFSET) if approach == "W" else (jx + X_ROAD_LANE_OFFSET)
            ty_sign = 1.0 if approach == "W" else -1.0
        else:
            # W->N (-Y, jx + X_ROAD_LANE_OFFSET) or E->S (+Y, jx - X_ROAD_LANE_OFFSET)
            target_x = (jx + X_ROAD_LANE_OFFSET) if approach == "W" else (jx - X_ROAD_LANE_OFFSET)
            ty_sign = -1.0 if approach == "W" else 1.0

        radius = abs(target_x - entry_x)
        arc_len = radius * (math.pi / 2.0)
        exit_len = v_end - abs(ay)
        total_s = app_len + arc_len + exit_len
        arc_cx = entry_x
        arc_cy = ay + ty_sign * radius

        def eval_fn(s: float) -> tuple[float, float, float, float]:
            if s <= app_len:
                return start_x + sign_a * s, ay, sign_a, 0.0
            if s <= app_len + arc_len:
                th = ((s - app_len) / arc_len) * (math.pi / 2.0)
                wx = arc_cx + sign_a * radius * math.sin(th)
                wy = arc_cy - ty_sign * radius * math.cos(th)
                return wx, wy, sign_a * math.cos(th), ty_sign * math.sin(th)
            rem = s - (app_len + arc_len)
            return target_x, arc_cy + ty_sign * rem, 0.0, ty_sign

        return stop_s, app_len + arc_len, total_s, eval_fn

    def reset(self) -> None:
        self.cars = []
        self._last_time_min = 0.0
        if self.junction_inter is None or self.traffic_volume <= 0.0:
            return

        # Create balanced cars across all 4 approaches covering straight, right, and left turns
        maneuvers = ("straight", "right", "left")
        approaches = ("N", "S", "W", "E")
        per_approach = 3 if self.traffic_volume < 500.0 else 4
        idx = 0
        for a_idx, approach in enumerate(approaches):
            for slot in range(per_approach):
                maneuver = maneuvers[(slot + a_idx) % len(maneuvers)]
                stop_s, _, total_s, eval_fn = self._path_geometry(approach, maneuver)
                s0 = max(12.0, stop_s - 45.0 - slot * 75.0)
                wx, wy, hx, hy = eval_fn(s0)
                max_spd = (0.44 + 0.04 * (idx % 3)) * WORLD_PX_PER_KM
                self.cars.append(
                    XJunctionCar(
                        car_id=f"XCAR-{idx + 1:02d}",
                        approach=approach,
                        maneuver=maneuver,
                        exit_dir=self._EXIT_MAP[(approach, maneuver)],
                        progress_s=s0,
                        total_s=total_s,
                        world_x=wx,
                        world_y=wy,
                        heading_x=hx,
                        heading_y=hy,
                        speed=max_spd * 0.4,
                        max_speed=max_spd,
                        color_index=idx % 5,
                    )
                )
                idx += 1

    def update(
        self,
        time_min: float,
        bus_states: list[BusFrameState] | None = None,
        main_cars: list[VisualCar] | None = None,
    ) -> list[XJunctionCar]:
        if self.junction_inter is None:
            return []
        buses = bus_states or []
        mcars = main_cars or []
        t = max(0.0, float(time_min))
        dt = t - self._last_time_min
        if dt < -1e-6 or dt > 0.35:
            self.reset()
            warm_start = max(0.0, t - 0.8)
            steps = 16
            step_dt = (t - warm_start) / steps if t > warm_start else 0.0
            if step_dt > 1e-6:
                for i in range(steps):
                    self._step(warm_start + (i + 1) * step_dt, step_dt, buses, mcars)
            self._last_time_min = t
            return list(self.cars)

        if dt > 1e-6:
            n_sub = max(1, int(math.ceil(dt / 0.05)))
            sub_dt = dt / n_sub
            for i in range(n_sub):
                self._step(self._last_time_min + (i + 1) * sub_dt, sub_dt, buses, mcars)
            self._last_time_min = t
        return list(self.cars)

    def _entry_is_clear(
        self,
        car: XJunctionCar,
        bus_states: list[BusFrameState],
        main_cars: list[VisualCar],
    ) -> bool:
        jx = self.junction_inter.world_x
        # 1. Never enter if an in_transit bus is inside or immediately approaching the 2D junction box
        for bus in bus_states:
            if (
                bus.status == "in_transit"
                and abs(bus.world_x - jx) <= 95.0
                and abs(bus.world_y) <= 95.0
            ):
                return False

        # 2. Never enter if a cross-axis car is currently inside the junction box
        my_axis = "NS" if car.approach in ("N", "S") else "EW"
        for other in self.cars:
            if other is car or not other.in_junction:
                continue
            other_axis = "NS" if other.approach in ("N", "S") else "EW"
            if other_axis != my_axis:
                return False
            # Left-turn yields to opposing straight traffic inside the box
            if car.maneuver == "left" and other.approach != car.approach and other.maneuver == "straight":
                return False

        # 3. If exiting onto E/W main road, ensure merge target is clear of main-road cars
        if car.exit_dir in ("E", "W"):
            ew_dir = "outbound" if car.exit_dir == "E" else "inbound"
            merge_lane = "inner" if self.dedicated_bus_lane else "outer"
            for mc in main_cars:
                if mc.direction == ew_dir and mc.lane == merge_lane:
                    if (jx - 65.0) <= mc.world_x <= (jx + 65.0):
                        return False

        return True

    def _step(
        self,
        time_min: float,
        dt: float,
        bus_states: list[BusFrameState],
        main_cars: list[VisualCar],
    ) -> None:
        if self.junction_inter is None:
            return
        from visualization.level4_network import evaluate_level4_signal_phases

        sig_state = evaluate_level4_signal_phases(time_min)

        accel = 135.0 * WORLD_PX_PER_KM / 60.0
        min_gap = self.min_car_gap
        brake_dist = self.brake_distance

        # Process cars front-to-back by progress_s so leaders advance first
        ordered = sorted(self.cars, key=lambda c: c.progress_s, reverse=True)
        for car in ordered:
            car.waiting_at_signal = False
            car.waiting_in_queue = False
            stop_s, junc_exit_s, total_s, eval_fn = self._path_geometry(car.approach, car.maneuver)
            if car.approach in ("E", "W"):
                app_phase = sig_state.r3_ib_phase if car.maneuver == "left" else sig_state.ew_phase
            else:
                app_phase = sig_state.ns_phase
            must_stop_signal = app_phase in ("red", "amber")

            obstacle_gap = float("inf")
            obstacle_kind = "none"

            # 1. Signal & conflict check before crossing approach stop bar
            if car.progress_s <= stop_s + 1.5:
                dist_to_stop = stop_s - car.progress_s
                if must_stop_signal:
                    if dist_to_stop < obstacle_gap:
                        obstacle_gap = max(0.0, dist_to_stop - 1.5)
                        obstacle_kind = "signal"
                elif not self._entry_is_clear(car, bus_states, main_cars):
                    if dist_to_stop < obstacle_gap:
                        obstacle_gap = max(0.0, dist_to_stop - 1.5)
                        obstacle_kind = "queue"

            # 2. 2D proximity check against any vehicle ahead in the same approach, exit, or nearby path
            for other in self.cars:
                if other is car:
                    continue
                same_stream = (other.approach == car.approach) or (other.exit_dir == car.exit_dir and other.in_junction)
                dx = other.world_x - car.world_x
                dy = other.world_y - car.world_y
                proj = dx * car.heading_x + dy * car.heading_y
                perp = abs(-dx * car.heading_y + dy * car.heading_x)
                if proj > 0.0 and (same_stream or perp < 9.5) and perp < 9.5:
                    gap = proj - min_gap
                    if gap < obstacle_gap:
                        obstacle_gap = max(0.0, gap)
                        obstacle_kind = "queue"

            # 3. Yield to buses ahead in the same lane/corridor across all 4 arms
            for bus in bus_states:
                if bus.status not in ("in_transit", "dwelling"):
                    continue
                dx = bus.world_x - car.world_x
                dy = bus.world_y - car.world_y
                proj = dx * car.heading_x + dy * car.heading_y
                perp = abs(-dx * car.heading_y + dy * car.heading_x)
                if proj > 0.0 and perp < 18.0:
                    gap = proj - self.min_bus_gap
                    if gap < obstacle_gap:
                        obstacle_gap = max(0.0, gap)
                        obstacle_kind = "queue"

            car.speed = _compute_safe_speed(
                car.speed, car.max_speed, obstacle_gap, brake_dist, accel, dt
            )
            move = car.speed * dt
            if obstacle_kind != "none" and move > obstacle_gap:
                move = max(0.0, obstacle_gap)
                car.speed = 0.0

            if obstacle_kind == "signal" and obstacle_gap <= 6.0:
                car.waiting_at_signal = True
            elif obstacle_kind == "queue" and obstacle_gap <= 8.0 and car.speed < car.max_speed * 0.25:
                car.waiting_in_queue = True

            car.progress_s += move
            car.in_junction = (stop_s < car.progress_s < junc_exit_s)

            if car.progress_s >= total_s:
                # Recycle cleanly to back of approach without overlapping
                same_app = [c.progress_s for c in self.cars if c.approach == car.approach and c is not car]
                min_app_s = min(same_app, default=min_gap + 10.0)
                car.progress_s = min(0.0, min_app_s - min_gap)
                car.in_junction = False

            wx, wy, hx, hy = eval_fn(max(0.0, car.progress_s))
            car.world_x, car.world_y, car.heading_x, car.heading_y = wx, wy, hx, hy


def load_scenario_defaults(scenario_id: str = "S0") -> dict[str, Any]:
    """Read default control values for a scenario (S0-S5) from the assumption profile."""
    base_cfg = json.loads((PROFILE_DIR / "baseline_config.json").read_text(encoding="utf-8"))
    base_route = json.loads((PROFILE_DIR / "route_data.json").read_text(encoding="utf-8"))
    deltas = json.loads((PROFILE_DIR / "scenario_parameters.json").read_text(encoding="utf-8"))
    cfg, rd = apply_scenario_deltas(base_cfg, base_route, deltas, scenario_id)

    signals = expand_bidirectional_signals(rd.get("signals", []))
    has_signals = len(signals) > 0
    green_ratio = float(signals[0]["green_ratio"]) if has_signals else 0.5
    seg0 = rd["segments"][0]
    return {
        "scenario_id": scenario_id,
        "bus_count": int(cfg["fleet"]["fleet_size"]),
        "bus_speed_kmh": float(cfg["fleet"]["operating_speed_kmh"]),
        "traffic_volume": int(round(float(seg0["outbound_volume"]))),
        "capacity": int(round(float(seg0["outbound_capacity"]))),
        "green_ratio": green_ratio,
        "has_signals": has_signals,
        "dedicated_bus_lane": scenario_id in ("S2", "S5") or float(seg0["outbound_capacity"]) >= 1000.0,
    }


def build_urban_simulation_inputs(
    scenario_id: str = "S0",
    *,
    traffic_volume: int | None = None,
    bus_count: int | None = None,
    bus_speed_kmh: float | None = None,
    green_ratio: float | None = None,
    use_phase_signals: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Build real simulation (config, route_data, ui_meta) from S0-S5 + validated overrides."""
    if scenario_id not in SCENARIO_LABELS:
        raise ValueError(f"Unknown scenario_id: {scenario_id!r}")

    base_cfg = json.loads((PROFILE_DIR / "baseline_config.json").read_text(encoding="utf-8"))
    base_route = json.loads((PROFILE_DIR / "route_data.json").read_text(encoding="utf-8"))
    deltas = json.loads((PROFILE_DIR / "scenario_parameters.json").read_text(encoding="utf-8"))

    config, route_data = apply_scenario_deltas(base_cfg, base_route, deltas, scenario_id)

    if traffic_volume is not None:
        vol = float(traffic_volume)
        if not (0.0 <= vol <= 1000.0):
            raise ValueError("Traffic volume must be between 0 and 1000 vehicles/hour/direction.")
        for seg in route_data["segments"]:
            seg["outbound_volume"] = vol
            seg["inbound_volume"] = vol

    if bus_count is not None:
        n_buses = int(bus_count)
        if not (2 <= n_buses <= 12):
            raise ValueError("Bus count must be between 2 and 12.")
        if n_buses != int(config["fleet"]["fleet_size"]):
            config["fleet"]["fleet_size"] = n_buses
            config["fleet"]["initial_positions"] = [
                0 if i % 2 == 0 else 19 for i in range(n_buses)
            ]
            config["fleet"]["departure_schedule_min"] = [
                (i // 2) * 10 for i in range(n_buses)
            ]

    if bus_speed_kmh is not None:
        spd = float(bus_speed_kmh)
        if not (15.0 <= spd <= 60.0):
            raise ValueError("Bus speed must be between 15 and 60 km/h.")
        config["fleet"]["operating_speed_kmh"] = spd

    raw_signals = route_data.get("signals", [])
    has_signals = bool(expand_bidirectional_signals(raw_signals))
    if green_ratio is not None and has_signals:
        gr = float(green_ratio)
        if not (0.20 <= gr <= 0.80):
            raise ValueError("Green ratio must be between 0.20 and 0.80.")
        sig_list = list(raw_signals.values()) if isinstance(raw_signals, dict) else copy.deepcopy(raw_signals)
        for sig in sig_list:
            sig["green_ratio"] = gr
        route_data["signals"] = sig_list

    if use_phase_signals and has_signals:
        route_data["signal_control"] = "phase"

    seg0 = route_data["segments"][0]
    expanded = expand_bidirectional_signals(route_data.get("signals", []))
    dwell_cfg = config.get("dwell", {})
    ui_meta = {
        "scenario_id": scenario_id,
        "bus_count": int(config["fleet"]["fleet_size"]),
        "bus_speed_kmh": float(config["fleet"]["operating_speed_kmh"]),
        "traffic_volume": int(round(float(seg0["outbound_volume"]))),
        "capacity": int(round(float(seg0["outbound_capacity"]))),
        "green_ratio": float(expanded[0]["green_ratio"]) if expanded else None,
        "has_signals": has_signals,
        "dedicated_bus_lane": scenario_id in ("S2", "S5") or float(seg0["outbound_capacity"]) >= 1000.0,
        "phase_controlled": route_data.get("signal_control") == "phase",
        "boarding_s": float(dwell_cfg.get("boarding_time_per_passenger_s", 3.0)),
        "alighting_s": float(dwell_cfg.get("alighting_time_per_passenger_s", 2.0)),
    }
    return config, route_data, ui_meta


def compute_operational_breakdown(simulation_output: dict[str, Any]) -> dict[str, float | None]:
    """Extract actual average signal delay (s/seg) and stop dwell duration (s) from SimulationOutput."""
    traversals = simulation_output.get("segment_traversals", [])
    sig_delays_s = [
        float(tr["signal_delay_min"]) * 60.0
        for tr in traversals
        if isinstance(tr, dict) and tr.get("signal_delay_min") is not None
    ]
    avg_signal_delay_s = fmean(sig_delays_s) if sig_delays_s else None

    dwell_starts: dict[str, float] = {}
    dwell_durs_s: list[float] = []
    for ev in simulation_output.get("events", []):
        if not isinstance(ev, dict):
            continue
        bid = ev.get("bus_id")
        et = ev.get("event_type")
        if not bid or ev.get("time_min") is None:
            continue
        t = float(ev["time_min"])
        if et in ("passenger_boarding", "terminal_boarding", "terminal_arrival"):
            dwell_starts[str(bid)] = t
        elif et in ("dwell_end", "terminal_boarding_complete", "terminal_dwell_complete") and str(bid) in dwell_starts:
            dwell_durs_s.append((t - dwell_starts.pop(str(bid))) * 60.0)
    avg_dwell_s = fmean(dwell_durs_s) if dwell_durs_s else None

    return {
        "avg_signal_delay_s": avg_signal_delay_s,
        "avg_dwell_s": avg_dwell_s,
    }
