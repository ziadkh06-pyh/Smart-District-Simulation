"""Pure-Python geometry, traversal-exact interpolation, and signal engine for Visualization V2.

Consumes canonical SimulationOutput dictionaries (positions + segment_traversals)
read-only and produces smooth, synchronized per-frame vehicle and signal states.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import math
from typing import Any


SCHEMATIC_LAYOUTS: dict[str, str] = {
    "straight": "Straight Corridor",
    "urban_corridor": "Urban Signal Corridor",
    "t_junction": "T-Junction (Schematic)",
    "grid": "Serpentine Grid (Schematic)",
    "oval": "Oval Loop (Schematic)",
}

LAYOUT_CAPACITY_VEH_PER_HOUR: dict[str, int] = {
    "straight": 1000,
    "urban_corridor": 800,
    "t_junction": 650,
    "grid": 600,
    "oval": 850,
}

ROUTE_LENGTH_KM: float = 10.0
NUM_STOPS: int = 20
NUM_SEGMENTS: int = 19


@dataclass(frozen=True)
class BusFrameState:
    """Visual state of one simulated bus at a continuous timestamp."""

    bus_id: str
    direction: str
    distance_km: float
    status: str
    passenger_count: int
    capacity: int
    current_stop_id: str | None
    waiting_at_signal: bool


@dataclass(frozen=True)
class DecorativeCarState:
    """Visual-only decorative car state (NOT a simulated traffic agent)."""

    car_id: str
    direction: str
    distance_km: float
    waiting_at_signal: bool
    waiting_behind_vehicle: bool
    color_index: int
    is_decorative: bool = True


def expand_bidirectional_signals(raw_signals: Any) -> list[dict[str, Any]]:
    """Expand route_data['signals'] so entries without direction apply to both directions."""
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
        directions = (str(raw_dir),) if raw_dir in ("outbound", "inbound") else ("outbound", "inbound")
        for direction in directions:
            key = (seg_idx, direction)
            if key in seen:
                continue
            seen.add(key)
            expanded.append({
                "segment_index": seg_idx,
                "direction": direction,
                "cycle_min": float(sig.get("cycle_min", 1.5)),
                "green_ratio": float(sig.get("green_ratio", 0.5)),
                "saturation_ratio": float(sig.get("saturation_ratio", 0.45)),
            })
    return expanded


def signal_segment_indices(count: int) -> list[int]:
    """Return evenly spaced signal segment indices along the 19 segments."""
    if count <= 0:
        return []
    return sorted({round((i + 1) * 18 / (count + 1)) for i in range(count)})


def _stop_id_to_km(stop_id: str | None) -> float | None:
    if not stop_id or not isinstance(stop_id, str) or not stop_id.startswith("ST"):
        return None
    try:
        idx = int(stop_id[2:]) - 1
    except ValueError:
        return None
    if 0 <= idx < NUM_STOPS:
        return idx * ROUTE_LENGTH_KM / NUM_SEGMENTS
    return None


class RouteGeometry:
    """Maps 1D corridor distance (0..10 km) and direction to 2D canvas coordinates.

    All five layouts are schematic visual presets representing the same linear
    10 km, 20-stop corridor. They do not model geographic coordinates, turns,
    or multi-branch route choice.
    """

    def __init__(self, layout_key: str, width: float, height: float) -> None:
        if layout_key not in SCHEMATIC_LAYOUTS:
            raise ValueError(f"Unknown schematic layout: {layout_key!r}")
        self.layout_key = layout_key
        self.width = max(float(width), 800.0)
        self.height = max(float(height), 420.0)

    def _polyline_at(self, t: float, points: list[tuple[float, float]]) -> tuple[float, float]:
        lengths = [
            math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1])
            for i in range(len(points) - 1)
        ]
        total = sum(lengths)
        if total <= 0.0:
            return points[0]
        remaining = min(1.0, max(0.0, t)) * total
        for i, seg_len in enumerate(lengths):
            if remaining <= seg_len or i == len(lengths) - 1:
                ratio = remaining / seg_len if seg_len > 0 else 0.0
                x0, y0 = points[i]
                x1, y1 = points[i + 1]
                return x0 + (x1 - x0) * ratio, y0 + (y1 - y0) * ratio
            remaining -= seg_len
        return points[-1]

    def _grid_waypoints(self) -> list[tuple[float, float]]:
        left, right = 104.0, self.width - 104.0
        top, bottom = self.height * 0.22, self.height * 0.80
        mid_low = self.height * 0.61
        mid_high = self.height * 0.41
        return [
            (left, bottom),
            (right, bottom),
            (right, mid_low),
            (left, mid_low),
            (left, mid_high),
            (right, mid_high),
            (right, top),
        ]

    def _t_junction_waypoints(self) -> list[tuple[float, float]]:
        jx = self.width * 0.48
        jy = self.height * 0.40
        return [
            (jx, self.height * 0.85),
            (jx, jy),
            (self.width - 86.0, jy),
        ]

    def center_at(self, t: float, direction: str = "outbound") -> tuple[float, float]:
        t = min(1.0, max(0.0, float(t)))
        if self.layout_key == "grid":
            return self._polyline_at(t, self._grid_waypoints())
        if self.layout_key == "t_junction":
            return self._polyline_at(t, self._t_junction_waypoints())
        if self.layout_key == "oval":
            cx, cy = self.width * 0.5, self.height * 0.52
            rx = min((self.width - 220.0) * 0.5, 430.0)
            ry = min((self.height - 180.0) * 0.5, 210.0)
            angle = math.pi - math.pi * t if direction == "outbound" else -math.pi + math.pi * t
            return cx + rx * math.cos(angle), cy - ry * math.sin(angle)

        left, right = 84.0, self.width - 84.0
        x = left + (right - left) * t
        y = self.height * 0.52
        if self.layout_key == "urban_corridor":
            y += 34.0 * math.sin(t * math.pi * 2.0) + 10.0 * math.sin(t * math.pi * 4.0)
        return x, y

    def heading_at(self, distance_km: float, direction: str) -> tuple[float, float]:
        t = min(1.0, max(0.0, distance_km / ROUTE_LENGTH_KM))
        before = self.center_at(max(0.0, t - 0.002), direction)
        after = self.center_at(min(1.0, t + 0.002), direction)
        dx, dy = after[0] - before[0], after[1] - before[1]
        if direction == "inbound":
            dx, dy = -dx, -dy
        mag = math.hypot(dx, dy) or 1.0
        return dx / mag, dy / mag

    def lane_point(self, distance_km: float, direction: str, lane_offset_px: float = 20.0) -> tuple[float, float]:
        t = min(1.0, max(0.0, distance_km / ROUTE_LENGTH_KM))
        x, y = self.center_at(t, direction)
        before = self.center_at(max(0.0, t - 0.002), direction)
        after = self.center_at(min(1.0, t + 0.002), direction)
        dx, dy = after[0] - before[0], after[1] - before[1]
        mag = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / mag, dx / mag
        sign = -1.0 if direction == "outbound" else 1.0
        return x + sign * lane_offset_px * nx, y + sign * lane_offset_px * ny

    def stop_positions(self, stops: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        """Return 2D coordinates for all 20 corridor stops ST01..ST20."""
        result: list[dict[str, Any]] = []
        for idx in range(NUM_STOPS):
            stop_id = (
                str(stops[idx]["stop_id"])
                if stops and idx < len(stops) and "stop_id" in stops[idx]
                else f"ST{idx + 1:02d}"
            )
            dist_km = idx * ROUTE_LENGTH_KM / NUM_SEGMENTS
            out_lane = self.lane_point(dist_km, "outbound", lane_offset_px=20.0)
            in_lane = self.lane_point(dist_km, "inbound", lane_offset_px=20.0)
            out_bay = self.lane_point(dist_km, "outbound", lane_offset_px=45.0)
            in_bay = self.lane_point(dist_km, "inbound", lane_offset_px=45.0)
            cx, cy = self.center_at(dist_km / ROUTE_LENGTH_KM, "outbound")
            result.append({
                "stop_index": idx,
                "stop_id": stop_id,
                "distance_km": dist_km,
                "center": (cx, cy),
                "outbound_lane": out_lane,
                "inbound_lane": in_lane,
                "outbound_bay": out_bay,
                "inbound_bay": in_bay,
            })
        return result


class BusTrackInterpolator:
    """Interpolates bus motion using verified segment_traversals timing + position snapshots.

    When `segment_traversals` are present in SimulationOutput, each in-transit
    segment uses the exact piecewise motion implemented in simulation/engine.py:
      - [entry_time_min, signal_arrival): linear travel from from_stop to midpoint
      - [signal_arrival, signal_release): held at segment midpoint (waiting_at_signal=True)
      - [signal_release, exit_time_min]: linear travel from midpoint to to_stop
    Outside traversals (dwelling, layover, finished, or truncated end-of-horizon),
    state comes directly from position snapshots.
    """

    def __init__(self, simulation_output: dict[str, Any], *, phase_controlled: bool = True) -> None:
        positions = simulation_output.get("positions", [])
        if not isinstance(positions, list):
            raise TypeError("simulation_output['positions'] must be a list.")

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

        # Index verified segment_traversals per bus for exact signal arrival/release timing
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

        from_km = _stop_id_to_km(tr.get("from_stop_id"))
        to_km = _stop_id_to_km(tr.get("to_stop_id"))
        if from_km is None or to_km is None:
            seg_idx = int(tr["segment_index"])
            if tr.get("direction") == "outbound":
                from_km = seg_idx * ROUTE_LENGTH_KM / NUM_SEGMENTS
                to_km = (seg_idx + 1) * ROUTE_LENGTH_KM / NUM_SEGMENTS
            else:
                from_km = (seg_idx + 1) * ROUTE_LENGTH_KM / NUM_SEGMENTS
                to_km = seg_idx * ROUTE_LENGTH_KM / NUM_SEGMENTS

        travel_time = float(tr.get("travel_time_min", exit_t - entry_t))
        sig_delay = float(tr.get("signal_delay_min", 0.0))
        mid_km = 0.5 * (from_km + to_km)
        waiting = False

        if self.phase_controlled and sig_delay > 0.0:
            sig_arrival = entry_t + travel_time * 0.5
            sig_release = sig_arrival + sig_delay
            if t < sig_arrival:
                denom = max(1e-9, sig_arrival - entry_t)
                frac = min(1.0, max(0.0, (t - entry_t) / denom))
                dist_km = from_km + frac * (mid_km - from_km)
            elif t < sig_release:
                dist_km = mid_km
                waiting = True
            else:
                denom = max(1e-9, exit_t - sig_release)
                frac = min(1.0, max(0.0, (t - sig_release) / denom))
                dist_km = mid_km + frac * (to_km - mid_km)
        else:
            denom = max(1e-9, exit_t - entry_t)
            frac = min(1.0, max(0.0, (t - entry_t) / denom))
            dist_km = from_km + frac * (to_km - from_km)

        return BusFrameState(
            bus_id=bus_id,
            direction=str(tr["direction"]),
            distance_km=min(ROUTE_LENGTH_KM, max(0.0, dist_km)),
            status="in_transit",
            passenger_count=int(ref_snap["passenger_count"]),
            capacity=int(ref_snap["capacity"]),
            current_stop_id=None,
            waiting_at_signal=waiting,
        )

    def state_at(self, time_min: float) -> list[BusFrameState]:
        """Return synchronized BusFrameState for every simulated bus at time_min."""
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

            # 1. Exact traversal-based interpolation whenever bus is inside a recorded segment
            trav_state = self._traversal_state_at(bus_id, t, ref_snap)
            if trav_state is not None:
                states.append(trav_state)
                continue

            # 2. Outside recorded traversals: dwelling, layover, finished, or end-of-horizon transit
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

            states.append(
                BusFrameState(
                    bus_id=bus_id,
                    direction=direction,
                    distance_km=min(ROUTE_LENGTH_KM, max(0.0, interp_d)),
                    status=str(p0["status"]),
                    passenger_count=int(p0["passenger_count"]),
                    capacity=int(p0["capacity"]),
                    current_stop_id=p0.get("current_stop_id"),
                    waiting_at_signal=False,
                )
            )
        return states

    @staticmethod
    def _from_snapshot(snap: dict[str, Any]) -> BusFrameState:
        return BusFrameState(
            bus_id=str(snap["bus_id"]),
            direction=str(snap["direction"]),
            distance_km=min(ROUTE_LENGTH_KM, max(0.0, float(snap["distance_km"]))),
            status=str(snap["status"]),
            passenger_count=int(snap["passenger_count"]),
            capacity=int(snap["capacity"]),
            current_stop_id=snap.get("current_stop_id"),
            waiting_at_signal=bool(snap.get("waiting_at_signal", False)),
        )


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
    green_end = cycle * float(green_ratio)
    amber_start = max(0.0, green_end - cycle * 0.08)
    offset = 0.0 if direction == "outbound" else cycle / 2.0
    phase = (float(time_min) + int(segment_index) * 0.17 + offset) % cycle
    if phase < amber_start:
        return "green"
    if phase < green_end:
        return "amber"
    return "red"


def compute_decorative_cars(
    time_min: float,
    bus_states: list[BusFrameState],
    *,
    car_count: int = 12,
    speed_km_per_min: float = 0.45,
    signals: list[dict[str, Any]] | None = None,
    phase_controlled: bool = True,
    min_gap_km: float = 0.35,
    bus_gap_km: float = 0.50,
) -> list[DecorativeCarState]:
    """Compute smooth, non-overlapping visual-only decorative cars.

    Decorative cars are purely visual context and are NOT simulated traffic agents.
    """
    if car_count <= 0:
        return []

    expanded_sigs = expand_bidirectional_signals(signals or [])
    raw_cars: list[dict[str, Any]] = []
    per_dir = max(1, math.ceil(car_count / 2))
    for i in range(car_count):
        direction = "outbound" if i % 2 == 0 else "inbound"
        slot = i // 2
        base_pos = ((slot + 0.5) / per_dir) * ROUTE_LENGTH_KM
        travel = (base_pos + speed_km_per_min * max(0.0, float(time_min))) % ROUTE_LENGTH_KM
        dist_km = travel if direction == "outbound" else ROUTE_LENGTH_KM - travel

        waiting_sig = False
        if phase_controlled and expanded_sigs:
            for sig in expanded_sigs:
                if sig["direction"] != direction:
                    continue
                seg_idx = int(sig["segment_index"])
                sig_km = (seg_idx + 0.5) * ROUTE_LENGTH_KM / NUM_SEGMENTS
                if abs(dist_km - sig_km) <= 0.16:
                    state = evaluate_signal_phase(
                        time_min,
                        seg_idx,
                        direction,
                        float(sig["cycle_min"]),
                        float(sig["green_ratio"]),
                        phase_controlled=True,
                    )
                    if state in ("red", "amber"):
                        dist_km = sig_km - 0.10 if direction == "outbound" else sig_km + 0.10
                        waiting_sig = True
                        break

        raw_cars.append({
            "car_id": f"CAR-{i + 1:02d}",
            "direction": direction,
            "distance_km": min(ROUTE_LENGTH_KM, max(0.0, dist_km)),
            "waiting_at_signal": waiting_sig,
            "waiting_behind_vehicle": False,
            "color_index": i % 4,
        })

    result: list[DecorativeCarState] = []
    for direction in ("outbound", "inbound"):
        dir_buses = [
            b for b in bus_states
            if b.direction == direction and b.status == "in_transit"
        ]
        dir_cars = [c for c in raw_cars if c["direction"] == direction]
        if direction == "outbound":
            dir_cars.sort(key=lambda c: c["distance_km"], reverse=True)
        else:
            dir_cars.sort(key=lambda c: c["distance_km"])

        placed_progress: list[tuple[float, str]] = [
            (b.distance_km if direction == "outbound" else ROUTE_LENGTH_KM - b.distance_km, "bus")
            for b in dir_buses
        ]

        for car in dir_cars:
            prog = car["distance_km"] if direction == "outbound" else ROUTE_LENGTH_KM - car["distance_km"]
            orig_prog = prog
            for leader_prog, leader_kind in sorted(placed_progress, key=lambda x: x[0]):
                gap = bus_gap_km if leader_kind == "bus" else min_gap_km
                if 0.0 <= leader_prog - prog < gap:
                    prog = max(0.0, leader_prog - gap)
            for other_prog, other_kind in placed_progress:
                gap = bus_gap_km if other_kind == "bus" else min_gap_km
                if abs(other_prog - prog) < gap * 0.6:
                    prog = max(0.0, other_prog - gap)
            waiting_behind = prog + 1e-4 < orig_prog
            placed_progress.append((prog, "car"))
            final_dist = prog if direction == "outbound" else ROUTE_LENGTH_KM - prog
            result.append(
                DecorativeCarState(
                    car_id=car["car_id"],
                    direction=direction,
                    distance_km=min(ROUTE_LENGTH_KM, max(0.0, final_dist)),
                    waiting_at_signal=car["waiting_at_signal"],
                    waiting_behind_vehicle=waiting_behind,
                    color_index=car["color_index"],
                )
            )
    return result
