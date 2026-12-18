"""Coherent 2D urban streetscape generator for the Smart District viewer.

Organizes residential neighborhoods, commercial blocks, visual-only local
access streets, driveways, parking bays, parks, and street trees into
connected street-facing city blocks strictly outside all SUMO road lanes,
junctions, roundabouts, and bus stops.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from sumo_network_parser import SmartDistrictNetwork


@dataclass(frozen=True)
class UrbanLocalStreet:
    """Visual-only local access street (not part of SUMO routing)."""

    pts: tuple[tuple[float, float], ...]
    width_m: float = 6.5
    street_id: str = ""


@dataclass(frozen=True)
class UrbanBlockParcel:
    """Paved or landscaped city block parcel grounding buildings to streets."""

    x0: float
    y0: float
    x1: float
    y1: float
    kind: str  # "commercial_block" | "residential_block" | "park" | "parking"


@dataclass(frozen=True)
class UrbanDriveway:
    x0: float
    y0: float
    x1: float
    y1: float
    width_m: float = 2.6
    building_index: int = -1
    street_id: str = ""


@dataclass(frozen=True)
class UrbanRoadConnection:
    """Visual-only tie-in from a local street to an existing SUMO frontage."""

    host_edge_id: str
    street_id: str
    street_wx: float
    street_wy: float
    sumo_wx: float
    sumo_wy: float
    visual_only: bool = True


@dataclass(frozen=True)
class UrbanBuilding:
    cx: float
    cy: float
    w: float
    h: float
    kind: str  # "commercial" | "residential"
    roof_color: str
    accent_color: str
    levels: int = 1  # visual height (number of floors), drives shadow and wall depth
    entrance_wx: float | None = None
    entrance_wy: float | None = None


@dataclass(frozen=True)
class UrbanTree:
    wx: float
    wy: float
    radius_m: float
    shade: str


@dataclass(frozen=True)
class UrbanEnvironmentLayout:
    parcels: tuple[UrbanBlockParcel, ...]
    local_streets: tuple[UrbanLocalStreet, ...]
    driveways: tuple[UrbanDriveway, ...]
    buildings: tuple[UrbanBuilding, ...]
    trees: tuple[UrbanTree, ...]
    connections: tuple[UrbanRoadConnection, ...] = ()


def _point_to_seg_dist_sq(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-9:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / len_sq))
    qx, qy = ax + t * dx, ay + t * dy
    return (px - qx) ** 2 + (py - qy) ** 2


def _closest_point_on_polyline(
    px: float, py: float, pts: tuple[tuple[float, float], ...]
) -> tuple[float, float, float]:
    """Return closest point and distance on a SUMO lane polyline."""
    best_x, best_y, best_sq = 0.0, 0.0, float("inf")
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        dx, dy = bx - ax, by - ay
        den = dx * dx + dy * dy
        if den <= 1e-9:
            continue
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / den))
        qx, qy = ax + t * dx, ay + t * dy
        d2 = (px - qx) ** 2 + (py - qy) ** 2
        if d2 < best_sq:
            best_x, best_y, best_sq = qx, qy, d2
    return best_x, best_y, math.sqrt(best_sq)


def _inside_building_clearance(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    buildings: list[UrbanBuilding],
    clearance_m: float = 2.0,
    *,
    building_index: _AabbSpatialIndex | None = None,
) -> bool:
    """Reject a visual tie-in that would run through a building footprint."""
    length = math.hypot(x1 - x0, y1 - y0)
    steps = max(2, int(length / 2.0))
    if building_index is None:
        candidate_indices = range(len(buildings))
    else:
        candidate_indices = building_index.query(
            min(x0, x1) - clearance_m,
            min(y0, y1) - clearance_m,
            max(x0, x1) + clearance_m,
            max(y0, y1) + clearance_m,
        )
    for k in range(steps + 1):
        t = k / steps
        px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
        for building_i in candidate_indices:
            b = buildings[building_i]
            if abs(px - b.cx) < b.w * 0.5 + clearance_m and abs(py - b.cy) < b.h * 0.5 + clearance_m:
                return False
    return True


class _AabbSpatialIndex:
    """Conservative uniform-grid index for axis-aligned bounding boxes.

    Candidate indices are returned in insertion order. Callers must retain their
    existing exact geometric predicate as the final authority.
    """

    def __init__(self, cell_size_m: float = 64.0) -> None:
        if cell_size_m <= 0.0:
            raise ValueError("cell_size_m must be positive")
        self._cell_size_m = float(cell_size_m)
        self._cells: dict[tuple[int, int], list[int]] = {}

    def _cell_range(self, low: float, high: float) -> range:
        lo = math.floor(min(low, high) / self._cell_size_m)
        hi = math.floor(max(low, high) / self._cell_size_m)
        return range(lo, hi + 1)

    def add(self, index: int, x0: float, y0: float, x1: float, y1: float) -> None:
        for gx in self._cell_range(x0, x1):
            for gy in self._cell_range(y0, y1):
                self._cells.setdefault((gx, gy), []).append(index)

    def query(self, x0: float, y0: float, x1: float, y1: float) -> list[int]:
        found: set[int] = set()
        for gx in self._cell_range(x0, x1):
            for gy in self._cell_range(y0, y1):
                found.update(self._cells.get((gx, gy), ()))
        return sorted(found)


class _RoadClearanceIndex:
    """Spatial clearance checker against all SUMO lanes, junctions, roundabouts, and stops."""

    def __init__(self, network: SmartDistrictNetwork) -> None:
        self._segs: list[tuple[str, float, float, float, float, float]] = []
        self._seg_index = _AabbSpatialIndex()
        self._min_half_width = math.inf
        self._max_half_width = 0.0
        for edge in network.normal_edges:
            for lane in edge.lanes:
                pts = lane.shape
                for i in range(len(pts) - 1):
                    ax, ay = pts[i]
                    bx, by = pts[i + 1]
                    seg_i = len(self._segs)
                    half_width = lane.width_m * 0.5
                    self._segs.append((edge.edge_id, ax, ay, bx, by, half_width))
                    self._seg_index.add(seg_i, min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
                    self._min_half_width = min(self._min_half_width, half_width)
                    self._max_half_width = max(self._max_half_width, half_width)
        self._junc_pts: list[tuple[float, float]] = [(j.wx, j.wy) for j in network.junctions]
        self._rb_pts: list[tuple[float, float, float]] = [
            (rb.center_wx, rb.center_wy, rb.radius_m + 18.0) for rb in network.roundabouts
        ]
        self._stop_pts: list[tuple[float, float]] = [(bs.wx, bs.wy) for bs in network.bus_stops]

    def _max_abs_segment_threshold(self, offset_m: float) -> float:
        """Return a conservative radius for the squared exact-distance test."""
        if not self._segs:
            return abs(offset_m)
        return max(abs(self._min_half_width + offset_m), abs(self._max_half_width + offset_m))

    def is_box_clear(self, cx: float, cy: float, half_w: float, half_h: float, margin_m: float = 11.0) -> bool:
        for rcx, rcy, rr in self._rb_pts:
            if (cx - rcx) ** 2 + (cy - rcy) ** 2 < (rr + math.hypot(half_w, half_h)) ** 2:
                return False
        for jx, jy in self._junc_pts:
            if (cx - jx) ** 2 + (cy - jy) ** 2 < (16.0 + math.hypot(half_w, half_h)) ** 2:
                return False
        for sx, sy in self._stop_pts:
            if (cx - sx) ** 2 + (cy - sy) ** 2 < (14.0 + math.hypot(half_w, half_h)) ** 2:
                return False

        samples = (
            (cx, cy),
            (cx - half_w, cy - half_h),
            (cx + half_w, cy - half_h),
            (cx - half_w, cy + half_h),
            (cx + half_w, cy + half_h),
        )
        required_radius = max(
            self._max_abs_segment_threshold(margin_m),
            self._max_abs_segment_threshold(max(half_w, half_h) + 6.0),
        )
        segment_candidates = self._seg_index.query(
            cx - half_w - required_radius,
            cy - half_h - required_radius,
            cx + half_w + required_radius,
            cy + half_h + required_radius,
        )
        for px, py in samples:
            for seg_i in segment_candidates:
                _edge_id, ax, ay, bx, by, hw = self._segs[seg_i]
                req = hw + margin_m
                if _point_to_seg_dist_sq(px, py, ax, ay, bx, by) < req * req:
                    return False
        for seg_i in segment_candidates:
            _edge_id, ax, ay, bx, by, hw = self._segs[seg_i]
            if _point_to_seg_dist_sq(cx, cy, ax, ay, bx, by) < (hw + max(half_w, half_h) + 6.0) ** 2:
                return False
        return True

    def is_point_clear(self, px: float, py: float, clearance_m: float = 9.0) -> bool:
        for rcx, rcy, rr in self._rb_pts:
            if (px - rcx) ** 2 + (py - rcy) ** 2 < (rr + 4.0) ** 2:
                return False
        for sx, sy in self._stop_pts:
            if (px - sx) ** 2 + (py - sy) ** 2 < 12.0 ** 2:
                return False
        radius = self._max_abs_segment_threshold(clearance_m)
        for seg_i in self._seg_index.query(px - radius, py - radius, px + radius, py + radius):
            _edge_id, ax, ay, bx, by, hw = self._segs[seg_i]
            req = hw + clearance_m
            if _point_to_seg_dist_sq(px, py, ax, ay, bx, by) < req * req:
                return False
        return True

    def is_segment_clear(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        clearance_m: float = 9.0,
        *,
        ignore_edge_ids: frozenset[str] = frozenset(),
    ) -> bool:
        steps = max(4, int(math.hypot(x1 - x0, y1 - y0) / 14.0))
        radius = self._max_abs_segment_threshold(clearance_m)
        segment_candidates = self._seg_index.query(
            min(x0, x1) - radius,
            min(y0, y1) - radius,
            max(x0, x1) + radius,
            max(y0, y1) + radius,
        )
        for k in range(steps + 1):
            t = k / steps
            px = x0 + (x1 - x0) * t
            py = y0 + (y1 - y0) * t
            for seg_i in segment_candidates:
                edge_id, ax, ay, bx, by, half_width = self._segs[seg_i]
                if edge_id in ignore_edge_ids:
                    continue
                required = half_width + clearance_m
                if _point_to_seg_dist_sq(px, py, ax, ay, bx, by) < required * required:
                    return False
            if any((px - rx) ** 2 + (py - ry) ** 2 < radius ** 2 for rx, ry, radius in self._rb_pts):
                return False
            if any((px - jx) ** 2 + (py - jy) ** 2 < 12.0 ** 2 for jx, jy in self._junc_pts):
                return False
            if any((px - sx) ** 2 + (py - sy) ** 2 < 12.0 ** 2 for sx, sy in self._stop_pts):
                return False
        return True


def _hash_idx(x: float, y: float, mod: int) -> int:
    return int(abs(round(x * 13.7 + y * 29.3))) % mod


def build_urban_environment(network: SmartDistrictNetwork) -> UrbanEnvironmentLayout:
    """Build connected urban blocks, local access streets, driveways, buildings, and trees."""
    idx = _RoadClearanceIndex(network)
    parcels: list[UrbanBlockParcel] = []
    local_streets: list[UrbanLocalStreet] = []
    driveways: list[UrbanDriveway] = []
    buildings: list[UrbanBuilding] = []
    trees: list[UrbanTree] = []
    # Every parcel rectangle placed so far (x0, y0, x1, y1), used by the filler pass to avoid overlaps
    occupied: list[tuple[float, float, float, float]] = []
    occupied_index = _AabbSpatialIndex()

    def add_parcel(x0: float, y0: float, x1: float, y1: float, kind: str) -> None:
        parcels.append(UrbanBlockParcel(x0, y0, x1, y1, kind))
        bounds = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        occupied_index.add(len(occupied), *bounds)
        occupied.append(bounds)

    def overlaps_occupied(x0: float, y0: float, x1: float, y1: float, pad: float = 6.0) -> bool:
        for occupied_i in occupied_index.query(x0 - pad, y0 - pad, x1 + pad, y1 + pad):
            ox0, oy0, ox1, oy1 = occupied[occupied_i]
            if x0 - pad < ox1 and x1 + pad > ox0 and y0 - pad < oy1 and y1 + pad > oy0:
                return True
        return False

    def point_in_occupied(px: float, py: float, pad: float = 4.0) -> bool:
        for occupied_i in occupied_index.query(px - pad, py - pad, px + pad, py + pad):
            ox0, oy0, ox1, oy1 = occupied[occupied_i]
            if ox0 - pad < px < ox1 + pad and oy0 - pad < py < oy1 + pad:
                return True
        return False

    # Cohesive palettes: warm terracotta homes, cool slate offices
    res_roofs = ("#c2410c", "#b45309", "#9a3412", "#a16207", "#be5a38", "#7c8aa0")
    com_roofs = ("#475569", "#3b4a63", "#52606f", "#64748b", "#4b5d78")
    tree_shades = ("#2e7d32", "#388e3c", "#43a047", "#2b6e30", "#4caf50")

    x_min = network.world_min_x + 48.0
    x_max = network.world_max_x - 48.0
    y_min = network.world_min_y + 42.0
    y_max = network.world_max_y - 42.0

    # Denser block grid than before so the city feels fuller
    block_step_x = 134.0
    block_step_y = 112.0
    bx = x_min + 60.0
    while bx < x_max - 60.0:
        by = y_min + 52.0
        while by < y_max - 52.0:
            in_core = (470.0 <= bx <= 985.0) and (-705.0 <= by <= -295.0)
            h = _hash_idx(bx, by, 10)

            pw, ph = 112.0, 88.0
            if not idx.is_box_clear(bx, by, pw * 0.5, ph * 0.5, margin_m=9.5):
                # Try compact block size near curved/diagonal arterials
                pw, ph = 84.0, 64.0

            if idx.is_box_clear(bx, by, pw * 0.5, ph * 0.5, margin_m=9.5):
                if not in_core and h in (2, 7):
                    # Coherent neighborhood park parcel with plenty of trees
                    add_parcel(bx - pw * 0.5, by - ph * 0.5, bx + pw * 0.5, by + ph * 0.5, "park")
                    park_offsets = (
                        (-pw * 0.3, -ph * 0.25),
                        (pw * 0.3, -ph * 0.25),
                        (-pw * 0.25, ph * 0.25),
                        (pw * 0.25, ph * 0.25),
                        (-pw * 0.42, 0.0),
                        (pw * 0.42, 0.0),
                    )
                    for tx_off, ty_off in park_offsets:
                        tx, ty = bx + tx_off, by + ty_off
                        if idx.is_point_clear(tx, ty, clearance_m=9.5):
                            trees.append(UrbanTree(tx, ty, 5.4, tree_shades[_hash_idx(tx, ty, len(tree_shades))]))
                else:
                    # Grounded city block (commercial apron in core, residential lawn+sidewalk block outside)
                    kind = "commercial_block" if in_core else "residential_block"
                    add_parcel(bx - pw * 0.5, by - ph * 0.5, bx + pw * 0.5, by + ph * 0.5, kind)

                    # Visual-only local access street bisecting the block horizontally
                    st_x0, st_x1 = bx - pw * 0.5, bx + pw * 0.5
                    street_id = f"local_{len(local_streets):03d}"
                    if idx.is_segment_clear(st_x0, by, st_x1, by, clearance_m=8.0):
                        local_streets.append(UrbanLocalStreet(pts=((st_x0, by), (st_x1, by)), width_m=6.5, street_id=street_id))
                    else:
                        street_id = ""

                    # Corner trees so each block has green around it
                    for cx_off, cy_off in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                        tx = bx + cx_off * (pw * 0.5 - 4.0)
                        ty = by + cy_off * (ph * 0.5 - 4.0)
                        if idx.is_point_clear(tx, ty, clearance_m=7.0):
                            trees.append(UrbanTree(tx, ty, 3.9, tree_shades[_hash_idx(tx, ty, len(tree_shades))]))

                    # 2 street-facing rows (north and south of local access street), 3 buildings per row
                    row_offsets = (-ph * 0.26, ph * 0.26)
                    col_offsets = (-pw * 0.33, 0.0, pw * 0.33) if pw >= 100.0 else (-pw * 0.25, pw * 0.25)
                    for sy in row_offsets:
                        for sx in col_offsets:
                            cx, cy = bx + sx, by + sy
                            sub_h = _hash_idx(cx, cy, 10)
                            if in_core and sx > 0 and sy < 0 and h in (1, 5):
                                # Dedicated commercial parking bay next to office buildings
                                pkw, pkh = 34.0, 22.0
                                if idx.is_box_clear(cx, cy, pkw * 0.5, pkh * 0.5, margin_m=10.5):
                                    add_parcel(cx - pkw * 0.5, cy - pkh * 0.5, cx + pkw * 0.5, cy + pkh * 0.5, "parking")
                                continue

                            if in_core:
                                bw = 28.0 + (sub_h % 3) * 2.0
                                bh = 20.0 + (sub_h % 3) * 1.5
                                levels = 2 + (sub_h % 4)
                            else:
                                bw = 22.0 + (sub_h % 3) * 2.0
                                bh = 15.0 + (sub_h % 2) * 2.0
                                levels = 1 + (sub_h % 3)
                            if street_id and idx.is_box_clear(cx, cy, bw * 0.5, bh * 0.5, margin_m=10.5):
                                edge_y = cy + (bh * 0.5 if sy < 0 else -bh * 0.5)
                                building_index = len(buildings)
                                buildings.append(
                                    UrbanBuilding(
                                        cx=cx,
                                        cy=cy,
                                        w=bw,
                                        h=bh,
                                        kind="commercial" if in_core else "residential",
                                        roof_color=com_roofs[sub_h % len(com_roofs)] if in_core else res_roofs[sub_h % len(res_roofs)],
                                        accent_color="#93c5fd" if in_core else "#fde68a",
                                        levels=levels,
                                        entrance_wx=cx,
                                        entrance_wy=edge_y,
                                    )
                                )
                                # Driveway connecting building frontage directly to the local access street
                                driveways.append(
                                    UrbanDriveway(cx, edge_y, cx, by, width_m=2.6, building_index=building_index, street_id=street_id)
                                )
            else:
                # Spot too close to roads for a block: still plant a small tree pocket so it is not empty
                for tx_off, ty_off in ((-14.0, -10.0), (12.0, -12.0), (0.0, 12.0)):
                    tx, ty = bx + tx_off, by + ty_off
                    if idx.is_point_clear(tx, ty, clearance_m=10.0):
                        trees.append(UrbanTree(tx, ty, 4.4, tree_shades[_hash_idx(tx, ty, len(tree_shades))]))
            by += block_step_y
        bx += block_step_x

    # 1b. Filler pass: fill leftover empty land (outside the ring road, corners, gaps) with small
    # residential pockets, tiny parks, and scattered tree groves. Never overlaps roads or earlier parcels.
    fill_step = 50.0
    fill_pw, fill_ph = 44.0, 34.0
    fx = network.world_min_x + 40.0
    while fx < network.world_max_x - 40.0:
        fy = network.world_min_y + 40.0
        while fy < network.world_max_y - 40.0:
            fh = _hash_idx(fx, fy, 10)
            px0, py0 = fx - fill_pw * 0.5, fy - fill_ph * 0.5
            px1, py1 = fx + fill_pw * 0.5, fy + fill_ph * 0.5
            box_free = (
                not overlaps_occupied(px0, py0, px1, py1, pad=6.0)
                and idx.is_box_clear(fx, fy, fill_pw * 0.5, fill_ph * 0.5, margin_m=14.0)
            )
            if box_free and fh in (0, 3, 6):
                # Tiny park pocket
                add_parcel(px0, py0, px1, py1, "park")
                for tx_off, ty_off in ((-12.0, -8.0), (12.0, -8.0), (-10.0, 9.0), (10.0, 9.0)):
                    tx, ty = fx + tx_off, fy + ty_off
                    trees.append(UrbanTree(tx, ty, 4.6, tree_shades[_hash_idx(tx, ty, len(tree_shades))]))
            elif box_free and fh in (1, 2, 4, 5, 8):
                # Small residential pocket with two houses side by side
                add_parcel(px0, py0, px1, py1, "residential_block")
                for hx_off in (-11.0, 11.0):
                    hcx, hcy = fx + hx_off, fy
                    sub_h = _hash_idx(hcx, hcy, 10)
                    buildings.append(
                        UrbanBuilding(
                            cx=hcx,
                            cy=hcy,
                            w=18.0 + (sub_h % 2) * 2.0,
                            h=13.0 + (sub_h % 2) * 2.0,
                            kind="residential",
                            roof_color=res_roofs[sub_h % len(res_roofs)],
                            accent_color="#fde68a",
                            levels=1 + (sub_h % 2),
                        )
                    )
                for tx_off, ty_off in ((-20.0, -14.0), (20.0, 14.0)):
                    tx, ty = fx + tx_off, fy + ty_off
                    trees.append(UrbanTree(tx, ty, 3.8, tree_shades[_hash_idx(tx, ty, len(tree_shades))]))
            else:
                # Not enough room for a parcel: scatter a small grove if the spot is free
                grove = ((-9.0, -6.0), (8.0, 4.0), (-2.0, 12.0))
                for g, (gx_off, gy_off) in enumerate(grove):
                    if (fh + g) % 3 == 0:
                        continue
                    tx, ty = fx + gx_off, fy + gy_off
                    if not point_in_occupied(tx, ty, pad=4.0) and idx.is_point_clear(tx, ty, clearance_m=9.0):
                        trees.append(UrbanTree(tx, ty, 4.2 + (fh % 3) * 0.4, tree_shades[_hash_idx(tx, ty, len(tree_shades))]))
            fy += fill_step
        fx += fill_step

    # 2. Boulevard trees along both sides of major SUMO roads
    for edge in network.normal_edges:
        if not edge.lanes:
            continue
        lane = edge.lanes[0]
        if lane.length_m < 95.0 or len(lane.shape) < 2:
            continue
        left_offset = 9.5 + 3.2 * (len(edge.lanes) - 1)
        dist = 40.0
        while dist < lane.length_m - 40.0:
            rem = dist
            for i in range(len(lane.shape) - 1):
                x0, y0 = lane.shape[i]
                x1, y1 = lane.shape[i + 1]
                seg_len = math.hypot(x1 - x0, y1 - y0)
                if seg_len <= 1e-6:
                    continue
                if rem <= seg_len:
                    t = rem / seg_len
                    wx = x0 + (x1 - x0) * t
                    wy = y0 + (y1 - y0) * t
                    tx, ty = (x1 - x0) / seg_len, (y1 - y0) / seg_len
                    nx, ny = -ty, tx
                    for off in (9.5, -left_offset):
                        tree_x, tree_y = wx + nx * off, wy + ny * off
                        if idx.is_point_clear(tree_x, tree_y, clearance_m=7.0):
                            trees.append(UrbanTree(tree_x, tree_y, 3.8, tree_shades[_hash_idx(tree_x, tree_y, len(tree_shades))]))
                    break
                rem -= seg_len
            dist += 44.0

    # Give filler houses an explicit entrance and a driveway to the nearest local street.
    served_buildings = {dw.building_index for dw in driveways if dw.building_index >= 0}
    for building_index, building in enumerate(buildings):
        if building_index in served_buildings or not local_streets:
            continue
        nearest: tuple[float, UrbanLocalStreet, float, float] | None = None
        for street in local_streets:
            for seg_i in range(len(street.pts) - 1):
                sx, sy, distance = _closest_point_on_polyline(building.cx, building.cy, street.pts[seg_i : seg_i + 2])
                if nearest is None or distance < nearest[0]:
                    nearest = (distance, street, sx, sy)
        if nearest is None or nearest[0] > 65.0:
            continue
        _, street, sx, sy = nearest
        dx, dy = sx - building.cx, sy - building.cy
        scale = min(
            (building.w * 0.5) / max(abs(dx), 1e-6),
            (building.h * 0.5) / max(abs(dy), 1e-6),
        )
        ex, ey = building.cx + dx * scale, building.cy + dy * scale
        buildings[building_index] = UrbanBuilding(
            cx=building.cx,
            cy=building.cy,
            w=building.w,
            h=building.h,
            kind=building.kind,
            roof_color=building.roof_color,
            accent_color=building.accent_color,
            levels=building.levels,
            entrance_wx=ex,
            entrance_wy=ey,
        )
        driveways.append(
            UrbanDriveway(ex, ey, sx, sy, width_m=2.6, building_index=building_index, street_id=street.street_id)
        )

    # Create explicit visual-only tie-ins from street ends to the nearest safe SUMO frontage.
    connections: list[UrbanRoadConnection] = []
    frontage_edges = [
        edge for edge in network.normal_edges
        if not edge.is_internal and not edge.is_roundabout and edge.logical_road_id is not None and edge.lanes
    ]
    related_ids_by_road: dict[str, frozenset[str]] = {}
    frontage_lanes: list[tuple[Any, Any, frozenset[str]]] = []
    frontage_index = _AabbSpatialIndex()
    for edge in frontage_edges:
        related_ids = related_ids_by_road.get(edge.logical_road_id)
        if related_ids is None:
            related_ids = frozenset(
                other.edge_id for other in frontage_edges if other.logical_road_id == edge.logical_road_id
            )
            related_ids_by_road[edge.logical_road_id] = related_ids
        for lane in edge.lanes:
            if len(lane.shape) < 2:
                continue
            lane_i = len(frontage_lanes)
            frontage_lanes.append((edge, lane, related_ids))
            frontage_index.add(
                lane_i,
                min(p[0] for p in lane.shape),
                min(p[1] for p in lane.shape),
                max(p[0] for p in lane.shape),
                max(p[1] for p in lane.shape),
            )

    building_index = _AabbSpatialIndex()
    for building_i, building in enumerate(buildings):
        building_index.add(
            building_i,
            building.cx - building.w * 0.5,
            building.cy - building.h * 0.5,
            building.cx + building.w * 0.5,
            building.cy + building.h * 0.5,
        )

    for street in local_streets:
        best: tuple[float, str, float, float, float, float, frozenset[str]] | None = None
        for local_wx, local_wy in (street.pts[0], street.pts[-1]):
            candidate_lanes = frontage_index.query(
                local_wx - 160.0, local_wy - 160.0, local_wx + 160.0, local_wy + 160.0
            )
            for lane_i in candidate_lanes:
                edge, lane, related_ids = frontage_lanes[lane_i]
                road_wx, road_wy, distance = _closest_point_on_polyline(local_wx, local_wy, lane.shape)
                if distance > 160.0 or distance < 1.0:
                    continue
                if any(math.hypot(road_wx - j.wx, road_wy - j.wy) < 32.0 for j in network.junctions):
                    continue
                if any(math.hypot(road_wx - bs.wx, road_wy - bs.wy) < 22.0 for bs in network.bus_stops):
                    continue
                if any(math.hypot(road_wx - rb.center_wx, road_wy - rb.center_wy) < rb.radius_m + 25.0 for rb in network.roundabouts):
                    continue
                if not idx.is_segment_clear(
                    local_wx, local_wy, road_wx, road_wy, clearance_m=1.0, ignore_edge_ids=related_ids
                ):
                    continue
                if not _inside_building_clearance(
                    local_wx, local_wy, road_wx, road_wy, buildings, building_index=building_index
                ):
                    continue
                if best is None or distance < best[0]:
                    best = (distance, edge.edge_id, local_wx, local_wy, road_wx, road_wy, related_ids)
        if best is not None:
            _, edge_id, local_wx, local_wy, road_wx, road_wy, _ = best
            connections.append(
                UrbanRoadConnection(
                    host_edge_id=edge_id,
                    street_id=street.street_id,
                    street_wx=local_wx,
                    street_wy=local_wy,
                    sumo_wx=road_wx,
                    sumo_wy=road_wy,
                    visual_only=True,
                )
            )

    return UrbanEnvironmentLayout(
        parcels=tuple(parcels),
        local_streets=tuple(local_streets),
        driveways=tuple(driveways),
        buildings=tuple(buildings),
        trees=tuple(trees),
        connections=tuple(connections),
    )
