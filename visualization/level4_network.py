"""Level 4 (X-Junction) deterministic multi-route bus network model.

Implements the validated 12-stop (24 directional curb bays), 3-route (R1, R2, R3),
6-bus (B01–B06), 120-second 4-phase signal-controlled network centered at (0, 0),
without modifying the legacy 20-stop ST01–ST20 engine or Levels 1–3.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any


WORLD_PX_PER_KM: float = 320.0
EW_OUTER_LANE_Y: float = 40.0
EW_INNER_LANE_Y: float = 18.0
NS_LANE_OFFSET: float = 12.0
ROAD_HALF_WIDTH: float = 51.0
X_ROAD_HALF_WIDTH: float = 24.0
CROSSWALK_WIDTH: float = 7.0
EW_STOP_OFFSET_X: float = X_ROAD_HALF_WIDTH + CROSSWALK_WIDTH + 8.0   # 39.0 (0.122 km)
NS_STOP_OFFSET_Y: float = ROAD_HALF_WIDTH + CROSSWALK_WIDTH + 8.0     # 66.0 (0.206 km)
BUS_HALF_LENGTH: float = 14.0

ARM_LENGTH_KM: float = 2.50
ARM_LENGTH_PX: float = ARM_LENGTH_KM * WORLD_PX_PER_KM                  # 800.0
LEVEL4_WORLD_BOUND: float = ARM_LENGTH_PX + 80.0                      # 880.0

CRUISE_SPEED_KMH: float = 30.0
CRUISE_SPEED_KM_PER_MIN: float = CRUISE_SPEED_KMH / 60.0              # 0.50 km/min
DWELL_TIME_MIN: float = 0.75                                          # 45 s deterministic baseline
MIN_LAYOVER_MIN: float = 10.0
HALF_CYCLE_MIN: float = 25.0
FULL_CYCLE_MIN: float = 50.0
SIGNAL_CYCLE_SEC: float = 120.0
SIGNAL_CYCLE_MIN: float = 2.0

# Approved R3 physical turning geometry & speed constraints
R3_OB_TURN_RADIUS_M: float = 14.0
R3_OB_TURN_ARC_M: float = R3_OB_TURN_RADIUS_M * math.pi / 2.0         # 21.99 m
R3_OB_TURN_SPEED_KMH: float = 15.0
R3_OB_TURN_PENALTY_MIN: float = 0.10                                  # +6 s

R3_IB_TURN_RADIUS_M: float = 20.0
R3_IB_TURN_ARC_M: float = R3_IB_TURN_RADIUS_M * math.pi / 2.0         # 31.42 m
R3_IB_TURN_SPEED_KMH: float = 18.0
R3_IB_TURN_PENALTY_MIN: float = 0.08                                  # +5 s

BASE_BOX_TRAVERSAL_MIN: float = 0.10                                  # 6 s straight box crossing


@dataclass(frozen=True)
class Level4StopDef:
    """Definition of one of the 12 Level 4 stop locations (2 directional bays)."""

    stop_id: str
    arm: str
    dist_from_center_km: float
    world_x: float
    world_y: float
    is_terminal: bool
    bays: tuple[str, str]


@dataclass(frozen=True)
class Level4SignalState:
    """Instantaneous state of the 120-second 4-phase X-junction signal."""

    phase_index: int
    phase_name: str
    ew_phase: str
    r3_ib_phase: str
    ns_phase: str
    ped_phase: str


@dataclass(frozen=True)
class Level4TripRecord:
    """Deterministic signal-constrained trip record for timetable auditing."""

    bus_id: str
    route_id: str
    trip_number: int
    direction: str
    origin_stop: str
    dest_stop: str
    dep_time_min: float
    stop_bar_arr_min: float
    signal_wait_min: float
    jct_enter_min: float
    jct_exit_min: float
    far_stop_arr_min: float
    term_arr_min: float
    actual_layover_min: float | None


@dataclass(frozen=True)
class Level4BusPose:
    """Continuous 2D pose and operational state of a Level 4 bus."""

    bus_id: str
    route_id: str
    direction: str
    distance_km: float
    world_x: float
    world_y: float
    heading_x: float
    heading_y: float
    status: str
    current_stop_id: str | None
    waiting_at_signal: bool


LEVEL4_STOPS: tuple[Level4StopDef, ...] = (
    Level4StopDef("W03", "W", 2.50, -800.0, 0.0, True, ("W03-EB", "W03-WB")),
    Level4StopDef("W02", "W", 1.40, -448.0, 0.0, False, ("W02-EB", "W02-WB")),
    Level4StopDef("W01", "W", 0.30, -96.0, 0.0, False, ("W01-EB", "W01-WB")),
    Level4StopDef("E01", "E", 0.30, 96.0, 0.0, False, ("E01-EB", "E01-WB")),
    Level4StopDef("E02", "E", 1.40, 448.0, 0.0, False, ("E02-EB", "E02-WB")),
    Level4StopDef("E03", "E", 2.50, 800.0, 0.0, True, ("E03-EB", "E03-WB")),
    Level4StopDef("N03", "N", 2.50, 0.0, -800.0, True, ("N03-SB", "N03-NB")),
    Level4StopDef("N02", "N", 1.40, 0.0, -448.0, False, ("N02-SB", "N02-NB")),
    Level4StopDef("N01", "N", 0.30, 0.0, -96.0, False, ("N01-SB", "N01-NB")),
    Level4StopDef("S01", "S", 0.30, 0.0, 96.0, False, ("S01-SB", "S01-NB")),
    Level4StopDef("S02", "S", 1.40, 0.0, 448.0, False, ("S02-SB", "S02-NB")),
    Level4StopDef("S03", "S", 2.50, 0.0, 800.0, True, ("S03-SB", "S03-NB")),
)

LEVEL4_STOP_BY_ID: dict[str, Level4StopDef] = {s.stop_id: s for s in LEVEL4_STOPS}

LEVEL4_ROUTES: dict[str, dict[str, tuple[str, ...]]] = {
    "R1": {
        "outbound": ("W03", "W02", "W01", "E01", "E02", "E03"),
        "inbound": ("E03", "E02", "E01", "W01", "W02", "W03"),
    },
    "R2": {
        "outbound": ("N03", "N02", "N01", "S01", "S02", "S03"),
        "inbound": ("S03", "S02", "S01", "N01", "N02", "N03"),
    },
    "R3": {
        "outbound": ("S03", "S02", "S01", "E01", "E02", "E03"),
        "inbound": ("E03", "E02", "E01", "S01", "S02", "S03"),
    },
}

LEVEL4_FLEET: tuple[tuple[str, str, float], ...] = (
    ("B01", "R1", 0.0),
    ("B02", "R1", 25.0),
    ("B03", "R2", 8.0),
    ("B04", "R2", 33.0),
    ("B05", "R3", 16.0),
    ("B06", "R3", 41.0),
)


def evaluate_level4_signal_phases(time_min: float) -> Level4SignalState:
    """Evaluate the deterministic 120-second 4-phase X-junction signal plan."""
    t_sec = (float(time_min) * 60.0) % SIGNAL_CYCLE_SEC
    if t_sec < 34.0:
        return Level4SignalState(1, "EW Through", "green", "red", "red", "red")
    if t_sec < 38.0:
        return Level4SignalState(1, "EW Amber", "amber", "red", "red", "red")
    if t_sec < 40.0:
        return Level4SignalState(1, "All-Red Clearance", "red", "red", "red", "red")
    if t_sec < 54.0:
        return Level4SignalState(2, "R3 E->S Left", "red", "green", "red", "red")
    if t_sec < 58.0:
        return Level4SignalState(2, "R3 E->S Amber", "red", "amber", "red", "red")
    if t_sec < 60.0:
        return Level4SignalState(2, "All-Red Clearance", "red", "red", "red", "red")
    if t_sec < 94.0:
        return Level4SignalState(3, "NS + S->E Right", "red", "red", "green", "red")
    if t_sec < 98.0:
        return Level4SignalState(3, "NS + S->E Amber", "red", "red", "amber", "red")
    if t_sec < 100.0:
        return Level4SignalState(3, "All-Red Clearance", "red", "red", "red", "red")
    if t_sec < 116.0:
        return Level4SignalState(4, "All-Pedestrian", "red", "red", "red", "green")
    return Level4SignalState(4, "Ped Clearance", "red", "red", "red", "red")


def next_green_entry_time(arrival_min: float, movement_kind: str) -> float:
    """Return earliest junction entry time >= arrival_min when green is active.

    movement_kind: 'ew' (Phase 1: 0-34s), 'r3_ib' (Phase 2: 40-54s), 'ns' (Phase 3: 60-94s).
    """
    windows = {
        "ew": (0.0, 34.0),
        "r3_ib": (40.0, 54.0),
        "ns": (60.0, 94.0),
    }
    if movement_kind not in windows:
        raise ValueError(f"Unknown movement_kind: {movement_kind!r}")
    g_start, g_end = windows[movement_kind]
    t_sec = float(arrival_min) * 60.0
    cycle_idx = math.floor(t_sec / SIGNAL_CYCLE_SEC)
    mod_sec = t_sec - cycle_idx * SIGNAL_CYCLE_SEC
    if g_start <= mod_sec < g_end:
        return float(arrival_min)
    if mod_sec < g_start:
        return (cycle_idx * SIGNAL_CYCLE_SEC + g_start) / 60.0
    return ((cycle_idx + 1) * SIGNAL_CYCLE_SEC + g_start) / 60.0


def _movement_kind(route_id: str, direction: str) -> str:
    if route_id == "R1":
        return "ew"
    if route_id == "R2":
        return "ns"
    if route_id == "R3":
        return "ns" if direction == "outbound" else "r3_ib"
    raise ValueError(f"Unknown route_id: {route_id!r}")


def _approach_stop_bar_offset_km(route_id: str, direction: str) -> float:
    if route_id == "R1" or (route_id == "R3" and direction == "inbound"):
        return EW_STOP_OFFSET_X / WORLD_PX_PER_KM
    return NS_STOP_OFFSET_Y / WORLD_PX_PER_KM


def _exit_stop_bar_offset_km(route_id: str, direction: str) -> float:
    if route_id == "R1" or (route_id == "R3" and direction == "outbound"):
        return EW_STOP_OFFSET_X / WORLD_PX_PER_KM
    return NS_STOP_OFFSET_Y / WORLD_PX_PER_KM


def _box_traversal_min(route_id: str, direction: str) -> float:
    if route_id == "R3":
        penalty = R3_OB_TURN_PENALTY_MIN if direction == "outbound" else R3_IB_TURN_PENALTY_MIN
        return BASE_BOX_TRAVERSAL_MIN + penalty
    return BASE_BOX_TRAVERSAL_MIN


def _pose_on_route_corridor(
    route_id: str,
    direction: str,
    s_km: float,
    *,
    ew_lane_y: float = EW_OUTER_LANE_Y,
) -> tuple[float, float, float, float]:
    """Map 1D route distance s_km in [0.0, 5.0] to world (wx, wy, hx, hy)."""
    s_px = min(2.0 * ARM_LENGTH_PX, max(0.0, float(s_km) * WORLD_PX_PER_KM))
    center_s = ARM_LENGTH_PX  # 800.0

    if route_id == "R1":
        if direction == "outbound":
            return -center_s + s_px, ew_lane_y, 1.0, 0.0
        return center_s - s_px, -ew_lane_y, -1.0, 0.0

    if route_id == "R2":
        if direction == "outbound":
            return -NS_LANE_OFFSET, -center_s + s_px, 0.0, 1.0
        return NS_LANE_OFFSET, center_s - s_px, 0.0, -1.0

    if route_id == "R3":
        if direction == "outbound":
            # S03 (0, +800) North along x=+12 -> right-turn arc onto East EB y=+ew_lane_y -> E03 (+800)
            arc_r = max(8.0, NS_STOP_OFFSET_Y - ew_lane_y)  # 66 - 40 = 26.0
            arc_start_s = center_s - NS_STOP_OFFSET_Y       # 734.0
            arc_end_s = center_s + (NS_LANE_OFFSET + arc_r) # 838.0
            if s_px <= arc_start_s:
                return NS_LANE_OFFSET, center_s - s_px, 0.0, -1.0
            if s_px < arc_end_s:
                frac = (s_px - arc_start_s) / (arc_end_s - arc_start_s)
                theta = frac * (math.pi / 2.0)
                cx = NS_LANE_OFFSET + arc_r
                cy = NS_STOP_OFFSET_Y
                wx = cx - arc_r * math.cos(theta)
                wy = cy - arc_r * math.sin(theta)
                hx = math.sin(theta)
                hy = -math.cos(theta)
                return wx, wy, hx, hy
            rem = s_px - arc_end_s
            return (NS_LANE_OFFSET + arc_r) + rem, ew_lane_y, 1.0, 0.0

        # Inbound: E03 (+800) West along y=-ew_lane_y -> left-turn arc onto South SB x=-12 -> S03 (+800)
        arc_r = EW_STOP_OFFSET_X + NS_LANE_OFFSET            # 39 + 12 = 51.0
        arc_start_s = center_s - EW_STOP_OFFSET_X           # 761.0
        arc_end_s = center_s + (arc_r - ew_lane_y)          # 811.0
        if s_px <= arc_start_s:
            return center_s - s_px, -ew_lane_y, -1.0, 0.0
        if s_px < arc_end_s:
            frac = (s_px - arc_start_s) / (arc_end_s - arc_start_s)
            theta = frac * (math.pi / 2.0)
            cx = EW_STOP_OFFSET_X
            cy = arc_r - ew_lane_y
            wx = cx - arc_r * math.sin(theta)
            wy = cy - arc_r * math.cos(theta)
            hx = -math.cos(theta)
            hy = math.sin(theta)
            return wx, wy, hx, hy
        rem = s_px - arc_end_s
        return -NS_LANE_OFFSET, (arc_r - ew_lane_y) + rem, 0.0, 1.0

    raise ValueError(f"Unknown route_id: {route_id!r}")


class Level4NetworkSimulation:
    """Deterministic 180-minute 6-bus Level 4 network simulation and pose evaluator."""

    def __init__(self, *, horizon_min: float = 180.0, dedicated_bus_lane: bool = False) -> None:
        self.horizon_min = float(horizon_min)
        self.duration_min = self.horizon_min
        self.dedicated_bus_lane = bool(dedicated_bus_lane)
        self.ew_lane_y = EW_OUTER_LANE_Y
        self.trip_records: list[Level4TripRecord] = self._build_schedule()

    def _build_schedule(self) -> list[Level4TripRecord]:
        records: list[Level4TripRecord] = []
        for bus_id, route_id, initial_dep in LEVEL4_FLEET:
            t_dep = float(initial_dep)
            trip_idx = 0
            while t_dep <= self.horizon_min + 1e-9:
                direction = "outbound" if trip_idx % 2 == 0 else "inbound"
                stops = LEVEL4_ROUTES[route_id][direction]
                app_sb_km = _approach_stop_bar_offset_km(route_id, direction)
                exit_sb_km = _exit_stop_bar_offset_km(route_id, direction)
                mv_kind = _movement_kind(route_id, direction)
                box_min = _box_traversal_min(route_id, direction)

                # Stop 1 (0.0) -> Stop 2 (1.10) -> Stop 3 (2.20) -> Stop Bar (2.50 - app_sb_km)
                sb_arr = t_dep + (2.50 - app_sb_km) / CRUISE_SPEED_KM_PER_MIN + 2.0 * DWELL_TIME_MIN
                jct_enter = next_green_entry_time(sb_arr, mv_kind)
                sig_wait = jct_enter - sb_arr
                jct_exit = jct_enter + box_min
                # Stop Bar -> Far Stop 4 (2.80 km)
                far_stop_arr = jct_exit + (0.30 - exit_sb_km) / CRUISE_SPEED_KM_PER_MIN
                # Far Stop 4 -> Stop 5 (3.90) -> Terminal (5.00)
                term_arr = far_stop_arr + 2.0 * DWELL_TIME_MIN + 2.20 / CRUISE_SPEED_KM_PER_MIN

                next_dep = initial_dep + (trip_idx + 1) * HALF_CYCLE_MIN
                actual_layover = (next_dep - term_arr) if next_dep <= self.horizon_min else None
                records.append(
                    Level4TripRecord(
                        bus_id=bus_id,
                        route_id=route_id,
                        trip_number=trip_idx // 2 + 1,
                        direction=direction,
                        origin_stop=stops[0],
                        dest_stop=stops[-1],
                        dep_time_min=round(t_dep, 4),
                        stop_bar_arr_min=round(sb_arr, 4),
                        signal_wait_min=round(sig_wait, 4),
                        jct_enter_min=round(jct_enter, 4),
                        jct_exit_min=round(jct_exit, 4),
                        far_stop_arr_min=round(far_stop_arr, 4),
                        term_arr_min=round(term_arr, 4),
                        actual_layover_min=round(actual_layover, 4) if actual_layover is not None else None,
                    )
                )
                trip_idx += 1
                t_dep = next_dep
        return records

    def headway_report(
        self, route_id: str, direction: str, *, max_time_min: float | None = None
    ) -> dict[str, Any]:
        """Compute min, max, and average actual junction-entry and terminal-arrival headways."""
        cutoff = self.horizon_min if max_time_min is None else min(self.horizon_min, float(max_time_min))
        trips = sorted(
            (r for r in self.trip_records if r.route_id == route_id and r.direction == direction),
            key=lambda r: r.dep_time_min,
        )
        jct_entries = [r.jct_enter_min for r in trips if r.jct_enter_min <= cutoff + 1e-9]
        term_arrs = [r.term_arr_min for r in trips if r.term_arr_min <= cutoff + 1e-9]
        jct_hw = [round(jct_entries[i] - jct_entries[i - 1], 4) for i in range(1, len(jct_entries))]
        arr_hw = [round(term_arrs[i] - term_arrs[i - 1], 4) for i in range(1, len(term_arrs))]
        return {
            "junction_entries": jct_entries,
            "junction_headways": jct_hw,
            "jct_min": min(jct_hw) if jct_hw else None,
            "jct_max": max(jct_hw) if jct_hw else None,
            "jct_avg": round(sum(jct_hw) / len(jct_hw), 4) if jct_hw else None,
            "terminal_arrivals": term_arrs,
            "arrival_headways": arr_hw,
            "arr_min": min(arr_hw) if arr_hw else None,
            "arr_max": max(arr_hw) if arr_hw else None,
            "arr_avg": round(sum(arr_hw) / len(arr_hw), 4) if arr_hw else None,
        }

    def _pose_for_bus(self, bus_id: str, route_id: str, initial_dep: float, time_min: float) -> Level4BusPose:
        t = float(time_min)
        if t < initial_dep:
            origin = LEVEL4_ROUTES[route_id]["outbound"][0]
            wx, wy, hx, hy = _pose_on_route_corridor(route_id, "outbound", 0.0, ew_lane_y=self.ew_lane_y)
            return Level4BusPose(bus_id, route_id, "outbound", 0.0, wx, wy, hx, hy, "layover", origin, False)

        bus_trips = [r for r in self.trip_records if r.bus_id == bus_id]
        for rec in bus_trips:
            if t < rec.dep_time_min:
                wx, wy, hx, hy = _pose_on_route_corridor(route_id, rec.direction, 0.0, ew_lane_y=self.ew_lane_y)
                return Level4BusPose(
                    bus_id, route_id, rec.direction, 0.0, wx, wy, hx, hy, "layover", rec.origin_stop, False
                )
            if t <= rec.term_arr_min:
                stops = LEVEL4_ROUTES[route_id][rec.direction]
                app_sb_km = 2.50 - _approach_stop_bar_offset_km(route_id, rec.direction)
                exit_sb_km = 2.50 + _exit_stop_bar_offset_km(route_id, rec.direction)

                t_s2_arr = rec.dep_time_min + 2.20
                t_s2_dep = t_s2_arr + DWELL_TIME_MIN
                t_s3_arr = t_s2_dep + 2.20
                t_s3_dep = t_s3_arr + DWELL_TIME_MIN
                t_s4_arr = rec.far_stop_arr_min
                t_s4_dep = t_s4_arr + DWELL_TIME_MIN
                t_s5_arr = t_s4_dep + 2.20
                t_s5_dep = t_s5_arr + DWELL_TIME_MIN

                if t <= t_s2_arr:
                    s_km = (t - rec.dep_time_min) * CRUISE_SPEED_KM_PER_MIN
                    status, stop_id, wait_sig = "in_transit", None, False
                elif t <= t_s2_dep:
                    s_km, status, stop_id, wait_sig = 1.10, "dwelling", stops[1], False
                elif t <= t_s3_arr:
                    s_km = 1.10 + (t - t_s2_dep) * CRUISE_SPEED_KM_PER_MIN
                    status, stop_id, wait_sig = "in_transit", None, False
                elif t <= t_s3_dep:
                    s_km, status, stop_id, wait_sig = 2.20, "dwelling", stops[2], False
                elif t <= rec.stop_bar_arr_min:
                    frac = (t - t_s3_dep) / max(1e-6, rec.stop_bar_arr_min - t_s3_dep)
                    s_km = 2.20 + frac * (app_sb_km - 2.20)
                    status, stop_id, wait_sig = "in_transit", None, False
                elif t < rec.jct_enter_min:
                    s_km, status, stop_id, wait_sig = app_sb_km, "in_transit", None, True
                elif t <= rec.jct_exit_min:
                    frac = (t - rec.jct_enter_min) / max(1e-6, rec.jct_exit_min - rec.jct_enter_min)
                    s_km = app_sb_km + frac * (exit_sb_km - app_sb_km)
                    status, stop_id, wait_sig = "in_transit", None, False
                elif t <= t_s4_arr:
                    frac = (t - rec.jct_exit_min) / max(1e-6, t_s4_arr - rec.jct_exit_min)
                    s_km = exit_sb_km + frac * (2.80 - exit_sb_km)
                    status, stop_id, wait_sig = "in_transit", None, False
                elif t <= t_s4_dep:
                    s_km, status, stop_id, wait_sig = 2.80, "dwelling", stops[3], False
                elif t <= t_s5_arr:
                    s_km = 2.80 + (t - t_s4_dep) * CRUISE_SPEED_KM_PER_MIN
                    status, stop_id, wait_sig = "in_transit", None, False
                elif t <= t_s5_dep:
                    s_km, status, stop_id, wait_sig = 3.90, "dwelling", stops[4], False
                else:
                    s_km = 3.90 + (t - t_s5_dep) * CRUISE_SPEED_KM_PER_MIN
                    status, stop_id, wait_sig = "in_transit", None, False

                wx, wy, hx, hy = _pose_on_route_corridor(
                    route_id, rec.direction, s_km, ew_lane_y=self.ew_lane_y
                )
                return Level4BusPose(
                    bus_id, route_id, rec.direction, round(s_km, 4), wx, wy, hx, hy, status, stop_id, wait_sig
                )

        last = bus_trips[-1]
        wx, wy, hx, hy = _pose_on_route_corridor(route_id, last.direction, 5.0, ew_lane_y=self.ew_lane_y)
        return Level4BusPose(
            bus_id, route_id, last.direction, 5.0, wx, wy, hx, hy, "layover", last.dest_stop, False
        )

    def state_at(self, time_min: float) -> list[Any]:
        """Return BusFrameState-compatible list for all 6 Level 4 buses at time_min."""
        from visualization.urban_model import BusFrameState

        states: list[BusFrameState] = []
        for bus_id, route_id, initial_dep in LEVEL4_FLEET:
            pose = self._pose_for_bus(bus_id, route_id, initial_dep, time_min)
            states.append(
                BusFrameState(
                    bus_id=pose.bus_id,
                    direction=pose.direction,
                    distance_km=pose.distance_km,
                    world_x=pose.world_x,
                    world_y=pose.world_y,
                    status=pose.status,
                    # Level 4 does not simulate passengers. These inert zeros
                    # satisfy the shared BusFrameState contract; the Level 4
                    # renderer (_draw_level4_bus) never displays them.
                    passenger_count=0,
                    capacity=0,
                    current_stop_id=pose.current_stop_id,
                    waiting_at_signal=pose.waiting_at_signal,
                    signal_segment_index=None,
                    route_id=pose.route_id,
                    heading_x=pose.heading_x,
                    heading_y=pose.heading_y,
                )
            )
        return states

    def summary_metrics(self, time_min: float = 0.0) -> dict[str, Any]:
        """Return Level-4-native metrics derived strictly from Level4NetworkSimulation records."""
        t = max(0.0, min(self.horizon_min, float(time_min)))
        states = self.state_at(t)
        active_buses = sum(1 for b in states if b.status in ("in_transit", "dwelling"))
        layover_buses = sum(1 for b in states if b.status == "layover")
        waiting_sig = sum(1 for b in states if b.waiting_at_signal)

        route_status: dict[str, dict[str, int]] = {}
        for rid in ("R1", "R2", "R3"):
            r_buses = [b for b in states if b.route_id == rid]
            route_status[rid] = {
                "in_transit": sum(1 for b in r_buses if b.status == "in_transit"),
                "dwelling": sum(1 for b in r_buses if b.status == "dwelling"),
                "layover": sum(1 for b in r_buses if b.status == "layover"),
            }

        entered_recs = [r for r in self.trip_records if r.jct_enter_min <= t + 1e-9]
        completed_trips = sum(1 for r in self.trip_records if r.term_arr_min <= t + 1e-9)
        departed_by_t = sum(1 for r in self.trip_records if r.dep_time_min <= t + 1e-9)
        completed_layovers = [
            r.actual_layover_min
            for r in self.trip_records
            if r.actual_layover_min is not None and (r.term_arr_min + r.actual_layover_min) <= t + 1e-9
        ]
        avg_sig_s = (
            round(sum(r.signal_wait_min for r in entered_recs) / len(entered_recs) * 60.0, 1)
            if entered_recs
            else None
        )
        route_headways = {
            rid: self.headway_report(rid, "outbound", max_time_min=t) for rid in ("R1", "R2", "R3")
        }
        return {
            "total_buses": len(LEVEL4_FLEET),
            "active_buses": active_buses,
            "layover_buses": layover_buses,
            "signal_waiting_buses": waiting_sig,
            "route_status": route_status,
            "completed_trips": completed_trips,
            "departed_trips_by_time": departed_by_t,
            "eligible_signal_entries": len(entered_recs),
            "completed_layover_count": len(completed_layovers),
            "avg_signal_wait_s": avg_sig_s,
            "min_layover_min": round(min(completed_layovers), 2) if completed_layovers else None,
            "route_headways": route_headways,
            # Passenger demand is not simulated in Level 4 deterministic baseline
            "avg_waiting_time_min": None,
            "avg_journey_time_min": None,
            "completed_passengers": None,
        }
