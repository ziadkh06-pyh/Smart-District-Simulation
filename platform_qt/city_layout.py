"""Decorative-only urban districts for the Qt live map.

Every location is expressed in the accepted SUMO world coordinate system, but
these objects are presentation data only.  The network is read solely to find
clear parcels and validate their full footprints.
"""
from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class CityParcel:
    x0: float
    y0: float
    x1: float
    y1: float
    kind: str
    district: str = "residential"


@dataclass(frozen=True)
class CityBuilding:
    cx: float
    cy: float
    w: float
    h: float
    kind: str
    levels: int = 1
    roof_style: str = "gable"
    rotation_deg: float = 0.0


@dataclass(frozen=True)
class CityTree:
    wx: float
    wy: float
    radius_m: float
    shade: str = "#73966D"


@dataclass(frozen=True)
class CityFeature:
    """A decorative ground feature contained by a specific safe parcel."""
    x0: float
    y0: float
    x1: float
    y1: float
    kind: str
    parcel_index: int


@dataclass(frozen=True)
class DecorativeStreet:
    """Static visual-only street geometry; never a SUMO edge or route object."""
    points: tuple[tuple[float, float], ...]
    road_width_m: float
    sidewalk_width_m: float
    kind: str
    parcel_index: int
    crossings: tuple[float, ...] = ()
    parking_bays: tuple[float, ...] = ()
    operational: bool = False


@dataclass(frozen=True)
class DecorativeStreetConnection:
    """Visual-only curb tie-in from a local street to a SUMO road edge."""
    points: tuple[tuple[float, float], ...]
    road_width_m: float
    sidewalk_width_m: float
    source_street_index: int
    operational: bool = False


@dataclass(frozen=True)
class CityBusShelter:
    """Static shelter beside a real stop; the stop position stays authoritative."""
    stop_id: str
    cx: float
    cy: float
    tx: float
    ty: float
    length_m: float
    depth_m: float
    operational: bool = False


@dataclass(frozen=True)
class CityLayout:
    parcels: tuple[CityParcel, ...]
    buildings: tuple[CityBuilding, ...]
    trees: tuple[CityTree, ...]
    features: tuple[CityFeature, ...] = ()
    local_streets: tuple[DecorativeStreet, ...] = ()
    driveways: tuple = ()
    connections: tuple[DecorativeStreetConnection, ...] = ()
    bus_shelters: tuple[CityBusShelter, ...] = ()
    rejected_candidates: tuple[str, ...] = ()


# Macro blocks are chosen from road-enclosed gaps in j2_accepted_v5. Their
# bounds are intentionally checked against the complete SUMO geometry before
# any buildings are generated. The blocks are composition anchors, not a
# regular parcel grid.
_BLOCK_PLAN = (
    # A compact northern neighborhood row frames the central civic square.
    ("rowhouse_edge", 250.0, -150.0, 120.0, 80.0, "rowhouses"),
    ("school_campus", 250.0, -350.0, 240.0, 140.0, "school"),
    ("commercial_block", 650.0, -350.0, 240.0, 140.0, "market"),
    ("hospital_campus", 1100.0, -350.0, 240.0, 140.0, "hospital"),
    # Short residential streets occupy the safe shoulders between the
    # service corridor and the next arterial. Each is a complete small block,
    # rather than scattered individual houses.
    ("rowhouse_edge", 280.0, -485.0, 120.0, 80.0, "rowhouses"),
    ("rowhouse_edge", 800.0, -485.0, 120.0, 80.0, "rowhouses"),
    ("rowhouse_edge", 1020.0, -485.0, 120.0, 80.0, "rowhouses"),
    ("residential_courtyard", 250.0, -650.0, 240.0, 140.0, "homes"),
    ("green_block", 650.0, -500.0, 120.0, 80.0, "pocket_park"),
    # The sports grounds sit at the eastern edge, echoing the reference's
    # large peripheral recreation anchor. The central southern block becomes
    # a garden-apartment quarter around a shared green court.
    ("sports_complex", 1100.0, -650.0, 240.0, 140.0, "sports"),
    ("garden_apartments", 650.0, -700.0, 240.0, 140.0, "apartments"),
    ("rowhouse_edge", 280.0, -780.0, 120.0, 80.0, "rowhouses"),
    ("rowhouse_edge", 1020.0, -780.0, 120.0, 80.0, "rowhouses"),
    ("rowhouse_edge", 250.0, -950.0, 120.0, 80.0, "rowhouses"),
    ("rowhouse_edge", 650.0, -950.0, 120.0, 80.0, "rowhouses"),
    ("rowhouse_edge", 1100.0, -950.0, 120.0, 80.0, "rowhouses"),
    ("civic_square", 650.0, -150.0, 180.0, 110.0, "civic"),
    ("rowhouse_edge", 1100.0, -150.0, 120.0, 80.0, "rowhouses"),
    # Small irregular infill blocks sit in verified gaps between the real
    # arterials. Their compact cross streets form connected local junctions
    # without crossing or impersonating SUMO roads.
    ("neighborhood_infill", 830.0, -80.0, 96.0, 68.0, "mixed_infill"),
    ("neighborhood_infill", 133.0, -490.0, 96.0, 68.0, "infill_residential"),
    ("neighborhood_infill", 1183.0, -490.0, 96.0, 68.0, "infill_residential"),
    ("neighborhood_infill", 1288.0, -654.0, 96.0, 68.0, "infill_residential"),
    ("neighborhood_infill", 830.0, -736.0, 96.0, 68.0, "infill_residential"),
    ("green_block", 553.0, -818.0, 96.0, 68.0, "pocket_park_compact"),
    ("neighborhood_infill", 763.0, -818.0, 96.0, 68.0, "infill_residential"),
    ("neighborhood_infill", 448.0, -982.0, 96.0, 68.0, "infill_residential"),
    ("neighborhood_infill", 973.0, -982.0, 96.0, 68.0, "infill_residential"),
    # Three additional green courtyards occupy verified road-free gaps and
    # break up the long residential bands without inventing new roads.
    ("green_block", 508.0, -48.0, 96.0, 68.0, "pocket_park_compact"),
    ("green_block", 832.0, -392.0, 96.0, 68.0, "pocket_park_compact"),
    ("green_block", 780.0, -994.0, 96.0, 68.0, "pocket_park_compact"),
)


def _box_clear(network, x0: float, y0: float, x1: float, y1: float) -> bool:
    """Conservative full-footprint clearance against actual SUMO geometry."""
    for edge in network.edges:  # normal and internal lanes
        for lane in edge.lanes:
            pad = lane.width_m * 0.5 + 8.0
            r = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
            for (ax, ay), (bx, by) in zip(lane.shape, lane.shape[1:]):
                if _segment_hits_rect(ax, ay, bx, by, r):
                    return False
    for junction in network.junctions:
        pts = junction.shape
        if len(pts) < 3:
            continue
        r = (x0 - 10, y0 - 10, x1 + 10, y1 + 10)
        if any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for x, y in pts):
            return False
        if any(_point_in_poly(p, pts) for p in ((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]))):
            return False
        if any(_segment_hits_rect(a[0], a[1], b[0], b[1], r) for a, b in zip(pts, pts[1:] + pts[:1])):
            return False
    for rb in network.roundabouts:
        px = min(max(rb.center_wx, x0), x1)
        py = min(max(rb.center_wy, y0), y1)
        if math.hypot(px - rb.center_wx, py - rb.center_wy) <= rb.radius_m + 12.0:
            return False
    for stop in network.bus_stops:
        for sx, sy in ((stop.wx, stop.wy), (stop.start_wx, stop.start_wy), (stop.end_wx, stop.end_wy)):
            px = min(max(sx, x0), x1)
            py = min(max(sy, y0), y1)
            if math.hypot(px - sx, py - sy) <= 25.0:
                return False
    return True


def _convex_hull(points):
    """Return the geometry envelope used to keep decoration inside the district."""
    points = sorted(set(points))
    if len(points) <= 2:
        return tuple(points)

    def cross(o, a, b):
        return (a[0]-o[0]) * (b[1]-o[1]) - (a[1]-o[1]) * (b[0]-o[0])

    lower = []
    for point in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    upper = []
    for point in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    return tuple(lower[:-1] + upper[:-1])


def _box_in_envelope(bounds, hull) -> bool:
    """Require every footprint corner to stay inside the real road extent."""
    if len(hull) < 3:
        return False
    x0, y0, x1, y1 = bounds
    for x, y in ((x0,y0),(x1,y0),(x1,y1),(x0,y1)):
        signs = []
        for a, b in zip(hull, hull[1:] + hull[:1]):
            cross = (b[0]-a[0]) * (y-a[1]) - (b[1]-a[1]) * (x-a[0])
            if abs(cross) > 1e-6:
                signs.append(cross > 0)
        if signs and any(sign != signs[0] for sign in signs):
            return False
    return True


def _segment_hits_rect(x0: float, y0: float, x1: float, y1: float, r) -> bool:
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0-r[0]), (dx, r[2]-x0), (-dy, y0-r[1]), (dy, r[3]-y0)):
        if p == 0:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            if t > t1:
                return False
            t0 = max(t0, t)
        else:
            if t < t0:
                return False
            t1 = min(t1, t)
    return True


def _point_in_poly(point, poly) -> bool:
    x, y = point
    inside = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < (bx-ax) * (y-ay) / (by-ay) + ax:
            inside = not inside
    return inside


def _overlaps(a, b, gap: float = 0.0) -> bool:
    return (a[0] < b[2] + gap and a[2] > b[0] - gap
            and a[1] < b[3] + gap and a[3] > b[1] - gap)


def _building_bounds(building: CityBuilding) -> tuple[float, float, float, float]:
    """Axis-aligned safety envelope for a rotated rectangular footprint."""
    angle = math.radians(building.rotation_deg % 180.0)
    half_w = (abs(math.cos(angle))*building.w + abs(math.sin(angle))*building.h) * .5
    half_h = (abs(math.sin(angle))*building.w + abs(math.cos(angle))*building.h) * .5
    return building.cx-half_w, building.cy-half_h, building.cx+half_w, building.cy+half_h


def _street_segment_boxes(street: DecorativeStreet) -> tuple[tuple[float, float, float, float], ...]:
    """Conservative full right-of-way boxes, including both sidewalks."""
    half = street.road_width_m * .5 + street.sidewalk_width_m
    return tuple((min(a[0], b[0])-half, min(a[1], b[1])-half,
                  max(a[0], b[0])+half, max(a[1], b[1])+half)
                 for a, b in zip(street.points, street.points[1:]))


def _point_segment_projection(point, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    length_sq = dx*dx + dy*dy
    t = 0.0 if length_sq <= 1e-12 else max(
        0.0, min(1.0, ((point[0]-a[0])*dx + (point[1]-a[1])*dy) / length_sq)
    )
    q = (a[0]+t*dx, a[1]+t*dy)
    length = math.hypot(dx, dy)
    tangent = (dx/max(length, 1e-9), dy/max(length, 1e-9))
    return math.hypot(point[0]-q[0], point[1]-q[1]), q, tangent


def _point_segment_distance(point, a, b):
    return _point_segment_projection(point, a, b)[0]


def _segment_distance(a, b, c, d):
    if _segments_intersect(a, b, c, d):
        return 0.0
    return min(_point_segment_distance(a, c, d), _point_segment_distance(b, c, d),
               _point_segment_distance(c, a, b), _point_segment_distance(d, a, b))


def _lane_visual_width(edge, lane) -> float:
    """Match the renderer's road shoulder width for a single lane path."""
    return max(4.2, lane.width_m + (2.8 if len(edge.lanes) >= 2 else 1.8))


_CLEAR_CONTEXT_CACHE: dict[int, tuple] = {}


def _clear_context(network):
    """Cached flat lane list + junction bounding boxes for one network.

    `_street_connection_clear` runs for every candidate tie-in; rebuilding
    these structures per call dominated layout construction time. Junction
    boxes allow rejecting junctions by bbox separation (a lower bound on
    true segment distance) without any segment-distance work.
    """
    hit = _CLEAR_CONTEXT_CACHE.get(id(network))
    if hit is not None and hit[0] is network:
        return hit[1], hit[2]
    lanes = tuple((edge, lane) for edge in network.edges for lane in edge.lanes)
    junction_boxes = tuple(
        (junction.shape,
         min(p[0] for p in junction.shape), min(p[1] for p in junction.shape),
         max(p[0] for p in junction.shape), max(p[1] for p in junction.shape))
        for junction in network.junctions if len(junction.shape) >= 3
    )
    _CLEAR_CONTEXT_CACHE[id(network)] = (network, lanes, junction_boxes)
    return lanes, junction_boxes


def _street_connection_clear(network, connection: DecorativeStreetConnection,
                              buildings, trees, features) -> bool:
    """Keep visual tie-ins outside carriageways, stops, junctions, and objects."""
    if connection.operational or len(connection.points) != 2:
        return False
    a, b = connection.points
    half_right_of_way = connection.road_width_m * .5 + connection.sidewalk_width_m
    segments = tuple((c, d) for c, d in zip(connection.points, connection.points[1:]))
    lanes, junction_boxes = _clear_context(network)

    for c, d in segments:
        # The decorative asphalt meets the visual edge of the real road while
        # its centerline remains outside the measured SUMO pavement footprint.
        for edge, lane in lanes:
            required = (_lane_visual_width(edge, lane) + connection.road_width_m) * .5
            for p, q in zip(lane.shape, lane.shape[1:]):
                if (min(p[0], q[0]) > max(c[0], d[0]) + required
                        or max(p[0], q[0]) < min(c[0], d[0]) - required
                        or min(p[1], q[1]) > max(c[1], d[1]) + required
                        or max(p[1], q[1]) < min(c[1], d[1]) - required):
                    continue
                if _segment_distance(c, d, p, q) < required - .2:
                    return False

        for stop in network.bus_stops:
            for sx, sy in ((stop.wx, stop.wy), (stop.start_wx, stop.start_wy),
                           (stop.end_wx, stop.end_wy)):
                if _point_segment_distance((sx, sy), c, d) < 25.0 + half_right_of_way:
                    return False

        need = 10.0 + half_right_of_way
        seg_x0, seg_x1 = min(c[0], d[0]), max(c[0], d[0])
        seg_y0, seg_y1 = min(c[1], d[1]), max(c[1], d[1])
        for polygon, jx0, jy0, jx1, jy1 in junction_boxes:
            if jx0 > seg_x1 + need or jx1 < seg_x0 - need or jy0 > seg_y1 + need or jy1 < seg_y0 - need:
                continue
            if _point_in_poly(c, polygon) or _point_in_poly(d, polygon):
                return False
            if min((_segment_distance(c, d, p, q)
                    for p, q in zip(polygon, polygon[1:] + polygon[:1])),
                   default=float("inf")) < need:
                return False

        for roundabout in network.roundabouts:
            if _point_segment_distance((roundabout.center_wx, roundabout.center_wy), c, d) \
                    < roundabout.radius_m + 12.0 + half_right_of_way:
                return False

        for building in buildings:
            x0, y0, x1, y1 = _building_bounds(building)
            pad = half_right_of_way
            if _segment_hits_rect(c[0], c[1], d[0], d[1],
                                 (x0-pad, y0-pad, x1+pad, y1+pad)):
                return False
        for tree in trees:
            pad = half_right_of_way + tree.radius_m
            if (tree.wx < seg_x0 - pad or tree.wx > seg_x1 + pad
                    or tree.wy < seg_y0 - pad or tree.wy > seg_y1 + pad):
                continue
            if _point_segment_distance((tree.wx, tree.wy), c, d) < pad:
                return False
        for feature in features:
            pad = half_right_of_way
            if _segment_hits_rect(c[0], c[1], d[0], d[1],
                                 (feature.x0-pad, feature.y0-pad,
                                  feature.x1+pad, feature.y1+pad)):
                return False
    return True


def _build_street_connections(network, local_streets, buildings, trees, features):
    """Snap clear neighborhood centerlines to the nearest real road curb."""
    candidates = []
    normal_lanes = tuple((edge, lane) for edge in network.normal_edges for lane in edge.lanes)
    for street_index, street in enumerate(local_streets):
        # Best clear curb tie-in per source area (25 m grid key), so a street
        # can connect at both ends like a real local road instead of only the
        # single nearest point.
        best_by_key: dict[tuple[int, int], tuple[float, DecorativeStreetConnection]] = {}
        connection_width = max(5.4, street.road_width_m)
        connection_sidewalk = max(1.35, street.sidewalk_width_m)
        for street_a, street_b in zip(street.points, street.points[1:]):
            seg_x0, seg_x1 = min(street_a[0], street_b[0]), max(street_a[0], street_b[0])
            seg_y0, seg_y1 = min(street_a[1], street_b[1]), max(street_a[1], street_b[1])
            for edge, lane in normal_lanes:
                for lane_a, lane_b in zip(lane.shape, lane.shape[1:]):
                    # Cheap bbox reject: a lane segment farther than the
                    # maximum tie-in distance cannot produce a candidate.
                    if (min(lane_a[0], lane_b[0]) > seg_x1 + 210.0
                            or max(lane_a[0], lane_b[0]) < seg_x0 - 210.0
                            or min(lane_a[1], lane_b[1]) > seg_y1 + 210.0
                            or max(lane_a[1], lane_b[1]) < seg_y0 - 210.0):
                        continue
                    # Two projections in each direction find the closest pair
                    # for non-crossing straight segments without approximating
                    # the SUMO centerline itself.
                    pairs = []
                    for point in (street_a, street_b):
                        dist, projection, _ = _point_segment_projection(point, lane_a, lane_b)
                        pairs.append((dist, point, projection))
                    for point in (lane_a, lane_b):
                        dist, projection, _ = _point_segment_projection(point, street_a, street_b)
                        pairs.append((dist, projection, point))
                    lane_dx, lane_dy = lane_b[0]-lane_a[0], lane_b[1]-lane_a[1]
                    lane_norm = max(1e-9, math.hypot(lane_dx, lane_dy))
                    tangent = (lane_dx/lane_norm, lane_dy/lane_norm)
                    # A blocked nearest pair (often inside a stop's reserved
                    # clearance) must not hide a slightly farther safe access
                    # point on the same lane geometry.
                    for distance, street_point, lane_point in sorted(pairs, key=lambda item: item[0]):
                        if distance <= 1e-6 or distance > 210.0:
                            continue
                        key = (round(street_point[0] / 25.0), round(street_point[1] / 25.0))
                        if key in best_by_key and distance >= best_by_key[key][0]:
                            continue
                        ux = (street_point[0]-lane_point[0])/distance
                        uy = (street_point[1]-lane_point[1])/distance
                        # Access streets meet the curb near-perpendicularly.
                        if abs(ux*tangent[0] + uy*tangent[1]) > .92:
                            continue
                        offset = (_lane_visual_width(edge, lane) + connection_width) * .5 + .35
                        if distance <= offset + 2.0:
                            continue
                        target = (lane_point[0]+ux*offset, lane_point[1]+uy*offset)
                        candidate = DecorativeStreetConnection(
                            (street_point, target), connection_width,
                            connection_sidewalk, street_index, False,
                        )
                        if _street_connection_clear(network, candidate,
                                                    buildings, trees, features):
                            best_by_key[key] = (distance, candidate)
        # Keep up to two tie-ins per street, from source points at least 40 m
        # apart, so through-streets connect at both ends (Google-Maps style).
        picked_points: list[tuple[float, float]] = []
        for distance, candidate in sorted(best_by_key.values(), key=lambda item: item[0]):
            if len(picked_points) >= 2:
                break
            point = candidate.points[0]
            if any(math.hypot(point[0] - px, point[1] - py) < 40.0 for px, py in picked_points):
                continue
            picked_points.append(point)
            candidates.append((distance, candidate))

    connections = []
    occupied = []
    for _distance, candidate in sorted(candidates, key=lambda item: item[0]):
        boxes = _street_segment_boxes(DecorativeStreet(
            candidate.points, candidate.road_width_m, candidate.sidewalk_width_m,
            "road_edge_connection", candidate.source_street_index,
        ))
        if any(_overlaps(box, used_box, 2.0) for box in boxes for used_box in occupied):
            continue
        connections.append(candidate)
        occupied.extend(boxes)
    return tuple(connections)


def _add_safe_residential_infill(network, parcels, buildings, trees, features,
                                 local_streets, connections) -> None:
    """Use only clear residual space inside already-approved residential blocks."""
    segments, junction_boxes, buckets = _density_segments(network)
    occupied = [_building_bounds(building) for building in buildings]
    occupied.extend((tree.wx-tree.radius_m, tree.wy-tree.radius_m,
                     tree.wx+tree.radius_m, tree.wy+tree.radius_m) for tree in trees)
    occupied.extend((feature.x0, feature.y0, feature.x1, feature.y1) for feature in features)
    occupied.extend(box for street in local_streets for box in _street_segment_boxes(street))
    occupied.extend(box for connection in connections for box in _street_segment_boxes(
        DecorativeStreet(connection.points, connection.road_width_m,
                         connection.sidewalk_width_m, "road_edge_connection",
                         connection.source_street_index)
    ))
    roof_styles = ("gable", "hip", "l_plan", "cross_gable", "flat_roof")
    shop_styles = ("shop_gable", "shop_flat")
    residential_kinds = ("residential_courtyard", "garden_apartments",
                         "rowhouse_edge", "neighborhood_infill")
    commercial_kinds = ("commercial_block", "civic_square")
    added = 0
    for parcel_index, parcel in enumerate(parcels):
        if parcel.kind in residential_kinds:
            building_kind, levels, width, height = "house", 1, 14.0, 10.0
            styles = roof_styles
        elif parcel.kind in commercial_kinds:
            building_kind, levels, width, height = "shop", 2, 16.0, 11.0
            styles = shop_styles
        else:
            continue
        x = parcel.x0 + 11.0
        while x <= parcel.x1 - 11.0:
            y = parcel.y0 + 11.0
            while y <= parcel.y1 - 11.0:
                # Deterministic gaps keep courtyard/garden space between the
                # infill houses instead of a continuous carpet of roofs.
                h = int(abs(x) * 7 + abs(y) * 13) % 997
                if h % 5 >= 2:
                    y += 21.0
                    continue
                style = styles[(parcel_index + added) % len(styles)]
                building = CityBuilding(x + (h % 5) - 2.0, y + ((h >> 3) % 5) - 2.0,
                                        width + 2.0, height + 2.0, building_kind, levels, style,
                                        -4.0 if added % 4 == 0 else 0.0)
                bounds = _building_bounds(building)
                if (_inside(parcel, bounds)
                        and _density_clear(network, segments, junction_boxes, buckets, bounds)
                        and not any(_overlaps(bounds, other, 4.0) for other in occupied)):
                    buildings.append(building)
                    occupied.append(bounds)
                    added += 1
                y += 21.0
            x += 27.0


def _shelter_bounds(shelter: CityBusShelter):
    nx, ny = -shelter.ty, shelter.tx
    corners = tuple(
        (shelter.cx + shelter.tx*along + nx*across,
         shelter.cy + shelter.ty*along + ny*across)
        for along, across in ((-shelter.length_m/2, -shelter.depth_m/2),
                              ( shelter.length_m/2, -shelter.depth_m/2),
                              ( shelter.length_m/2,  shelter.depth_m/2),
                              (-shelter.length_m/2,  shelter.depth_m/2))
    )
    return (min(x for x, _ in corners), min(y for _, y in corners),
            max(x for x, _ in corners), max(y for _, y in corners))


def _shelter_site_clear(network, shelter, buildings, trees, features,
                        local_streets, connections, placed_shelters) -> bool:
    """Clear a shelter footprint while allowing its own real stop beside it."""
    x0, y0, x1, y1 = _shelter_bounds(shelter)
    box = (x0, y0, x1, y1)
    for edge in network.edges:
        for lane in edge.lanes:
            pad = lane.width_m*.5 + 1.2
            expanded = (x0-pad, y0-pad, x1+pad, y1+pad)
            if any(_segment_hits_rect(a[0], a[1], b[0], b[1], expanded)
                   for a, b in zip(lane.shape, lane.shape[1:])):
                return False
    for junction in network.junctions:
        polygon = junction.shape
        if len(polygon) < 3:
            continue
        expanded = (x0-10.0, y0-10.0, x1+10.0, y1+10.0)
        if (any(expanded[0] <= x <= expanded[2] and expanded[1] <= y <= expanded[3]
                for x, y in polygon)
                or any(_point_in_poly(p, polygon) for p in (
                    (expanded[0], expanded[1]), (expanded[2], expanded[1]),
                    (expanded[2], expanded[3]), (expanded[0], expanded[3])))
                or any(_segment_hits_rect(a[0], a[1], b[0], b[1], expanded)
                       for a, b in zip(polygon, polygon[1:]+polygon[:1]))):
            return False
    for roundabout in network.roundabouts:
        px = min(max(roundabout.center_wx, x0), x1)
        py = min(max(roundabout.center_wy, y0), y1)
        if math.hypot(px-roundabout.center_wx, py-roundabout.center_wy) <= roundabout.radius_m+12.0:
            return False
    for building in buildings:
        if _overlaps(box, _building_bounds(building), 1.0):
            return False
    for tree in trees:
        tree_box = (tree.wx-tree.radius_m, tree.wy-tree.radius_m,
                    tree.wx+tree.radius_m, tree.wy+tree.radius_m)
        if _overlaps(box, tree_box, 1.0):
            return False
    for feature in features:
        if _overlaps(box, (feature.x0, feature.y0, feature.x1, feature.y1), 1.0):
            return False
    for street in local_streets:
        if any(_overlaps(box, street_box, 1.0)
               for street_box in _street_segment_boxes(street)):
            return False
    for connection in connections:
        connection_street = DecorativeStreet(
            connection.points, connection.road_width_m, connection.sidewalk_width_m,
            "road_edge_connection", connection.source_street_index,
        )
        if any(_overlaps(box, street_box, 1.0)
               for street_box in _street_segment_boxes(connection_street)):
            return False
    for stop in network.bus_stops:
        if stop.stop_id == shelter.stop_id:
            continue
        if math.hypot(shelter.cx-stop.wx, shelter.cy-stop.wy) < 7.0:
            return False
    if any(_overlaps(box, _shelter_bounds(old), 2.0) for old in placed_shelters):
        return False
    return True


def _build_bus_shelters(network, buildings, trees, features, local_streets, connections):
    """Place a recognizable shelter beside each existing stop when clear."""
    shelters = []
    envelope = _convex_hull(point for edge in network.normal_edges
                            for lane in edge.lanes for point in lane.shape)
    for stop in network.bus_stops:
        selected = None
        for length, depth in ((14.0, 5.4), (12.0, 4.8), (10.0, 4.2)):
            for offset in (7.0, 8.0, 9.0, 10.0, 11.0):
                for side in (1.0, -1.0):
                    nx, ny = -stop.ty*side, stop.tx*side
                    candidate = CityBusShelter(
                        stop.stop_id, stop.wx+nx*offset, stop.wy+ny*offset,
                        stop.tx, stop.ty, length, depth, False,
                    )
                    if (_box_in_envelope(_shelter_bounds(candidate), envelope)
                            and _shelter_site_clear(network, candidate, buildings, trees,
                                                    features, local_streets, connections, shelters)):
                        selected = candidate
                        break
                if selected is not None:
                    break
            if selected is not None:
                break
        if selected is not None:
            shelters.append(selected)
    return tuple(shelters)


def _inside(parent, box) -> bool:
    return parent.x0 <= box[0] and parent.y0 <= box[1] and parent.x1 >= box[2] and parent.y1 >= box[3]


def _build_zone(pattern: str, cx: float, cy: float, zone_index: int,
                parcels: list[CityParcel], buildings: list[CityBuilding],
                trees: list[CityTree], features: list[CityFeature],
                local_streets: list[DecorativeStreet]) -> None:
    """Compose a complete block around a deliberate courtyard or civic space."""
    if pattern in ("infill_residential", "mixed_infill"):
        # Four compact courtyard-side buildings frame a small connected
        # crossroads. The two paths meet at the centre and remain fully within
        # the validated parcel; they are static illustration only.
        styles = ("gable", "hip", "l_plan", "cross_gable")
        for index, (dx, dy, width, height) in enumerate((
            (-27.0, -18.0, 19.0, 15.0), (27.0, -18.0, 17.0, 16.0),
            (-27.0, 18.0, 16.0, 18.0), (27.0, 18.0, 20.0, 14.0),
        )):
            is_shop = pattern == "mixed_infill" and index == 0
            buildings.append(CityBuilding(
                cx + dx, cy + dy, width, height,
                "shop" if is_shop else ("villa" if index == 3 else "house"),
                2 if is_shop else (2 if index == 3 else 1),
                "shop_gable" if is_shop else styles[(index + zone_index) % len(styles)],
                90.0 if index == 2 and zone_index % 2 else 0.0,
            ))
        road_width, sidewalk = 4.4, 1.0
        local_streets.extend((
            DecorativeStreet(
                ((cx-43.0, cy), (cx-22.0, cy-1.0), (cx, cy+1.0),
                 (cx+22.0, cy-1.0), (cx+43.0, cy)),
                road_width, sidewalk, "neighborhood_cross", zone_index,
                crossings=(.5,), parking_bays=(.28, .72),
            ),
            DecorativeStreet(
                ((cx, cy-29.0), (cx+1.0, cy-14.0), (cx-1.0, cy+14.0), (cx, cy+29.0)),
                road_width, sidewalk, "neighborhood_cross", zone_index,
                crossings=(.5,),
            ),
        ))
        trees.extend((
            CityTree(cx-42.0, cy-28.0, 2.0, "#78956F"),
            CityTree(cx+42.0, cy-28.0, 2.2, "#718F6A"),
            CityTree(cx-42.0, cy+28.0, 2.1, "#819B75"),
            CityTree(cx+42.0, cy+28.0, 2.0, "#72916B"),
        ))
    elif pattern == "rowhouses":
        styles = ("gable", "hip", "l_plan", "cross_gable", "terrace", "flat_roof")
        for row, y in enumerate((-22.0, 22.0)):
            for col, x in enumerate((-38.0, 0.0, 38.0)):
                buildings.append(CityBuilding(cx+x, cy+y, 34, 24,
                                              "villa" if col == 2 and row == 0 else "house",
                                              1, styles[(col+row*2) % len(styles)],
                                              90.0 if col == 0 and row == 1 else 0.0))
        # A narrow shared street fits the existing gap between the two house
        # rows. Its ends remain inside the parcel and short of SUMO roads.
        bend = -1.2 if zone_index % 2 else 1.2
        local_streets.append(DecorativeStreet(
            ((cx-48, cy), (cx-18, cy+bend), (cx+18, cy-bend), (cx+48, cy)),
            4.4, 1.1, "residential", zone_index,
            crossings=(.5,) if zone_index % 3 == 0 else (),
            parking_bays=(.34, .66) if zone_index % 2 == 0 else (.5,),
        ))
        trees.extend((CityTree(cx-56, cy, 2.8, "#78956F"), CityTree(cx+56, cy, 3.2, "#718F6A")))
    elif pattern == "homes":
        styles = ("gable", "hip", "l_plan", "cross_gable")
        for row, y in enumerate((-43.0, 43.0)):
            xs = (-79.0, -26.0, 27.0, 80.0)
            for col, x in enumerate(xs):
                w, h = ((46.0, 32.0), (48.0, 34.0), (44.0, 31.0), (47.0, 33.0))[(col+row) % 4]
                buildings.append(CityBuilding(cx+x, cy+y, w, h, "house", 1,
                                              styles[(col+2*row) % len(styles)],
                                              90.0 if col in (0, 3) and row == 1 else 0.0))
        buildings.extend((
            CityBuilding(cx-91, cy, 36, 50, "villa", 1, "courtyard_u", 90.0),
            CityBuilding(cx+91, cy, 36, 50, "villa", 1, "hip", 90.0),
        ))
        local_streets.append(DecorativeStreet(
            ((cx-58, cy), (cx-20, cy-1.0), (cx+22, cy+1.0), (cx+58, cy)),
            4.6, 1.25, "residential", zone_index, crossings=(.5,),
            parking_bays=(.28, .72),
        ))
        trees.extend((CityTree(cx-59, cy-12, 3.0, "#6F906B"), CityTree(cx+59, cy+12, 3.6, "#78976F"),
                      CityTree(cx-108, cy-62, 3.5, "#78956F"), CityTree(cx+108, cy+62, 4.0, "#6E8E68"),
                      CityTree(cx-108, cy+62, 2.8, "#829C77"), CityTree(cx+108, cy-62, 3.2, "#72916B")))
        features.extend((CityFeature(cx-14, cy+9, cx-8, cy+11, "bench", zone_index),
                         CityFeature(cx+8, cy-11, cx+14, cy-9, "bench", zone_index)))
    elif pattern == "school":
        # A U-plan academic wing and attached gym form one readable campus mass.
        buildings.extend((
            CityBuilding(cx-27, cy-20, 84, 56, "school", 2, "courtyard_u"),
            CityBuilding(cx+35, cy-20, 40, 56, "school", 2, "wing"),
            CityBuilding(cx-84, cy-27, 30, 38, "school", 1, "l_plan"),
        ))
        court_index = len(parcels)
        parcels.append(CityParcel(cx-45, cy+29, cx+13, cy+62, "school_court", "public-service"))
        features.extend((
            CityFeature(cx-6, cy+10, cx+2, cy+26, "school_walk", zone_index),
            CityFeature(cx-42, cy+32, cx+10, cy+59, "basketball_markings", court_index),
            CityFeature(cx+48, cy+29, cx+105, cy+58, "playground", zone_index),
            CityFeature(cx-52, cy+11, cx+108, cy+15, "campus_walk", zone_index),
        ))
        trees.extend((CityTree(cx-107, cy-60, 3.5), CityTree(cx+102, cy-60, 4.0),
                      CityTree(cx-108, cy+62, 3.0), CityTree(cx+109, cy+62, 3.5),
                      CityTree(cx-63, cy+55, 2.8, "#819B75"), CityTree(cx+39, cy+62, 3.0)))
        local_streets.append(DecorativeStreet(
            ((cx+112, cy-55), (cx+111, cy-25), (cx+112, cy+5)),
            4.0, 1.0, "campus_access", zone_index,
        ))
    elif pattern == "market":
        buildings.extend((
            CityBuilding(cx, cy-18, 82, 50, "commercial", 3, "atrium"),
            CityBuilding(cx-82, cy-15, 48, 62, "commercial", 4, "solar_roof"),
            CityBuilding(cx+82, cy-15, 48, 62, "commercial", 4, "mechanical_roof"),
        ))
        for x, style in ((-82, "shop_gable"), (-27, "shop_flat"), (27, "shop_gable"), (82, "shop_flat")):
            buildings.append(CityBuilding(cx+x, cy+43, 42, 28, "shop", 2, style))
        features.extend((
            CityFeature(cx-40, cy+9, cx+40, cy+14, "commercial_plaza", zone_index),
            CityFeature(cx-12, cy+26, cx+12, cy+30, "commercial_walk", zone_index),
        ))
        local_streets.append(DecorativeStreet(
            ((cx-108, cy+21), (cx-38, cy+22), (cx+34, cy+20), (cx+108, cy+21)),
            4.2, 1.1, "commercial", zone_index,
            crossings=(.5,), parking_bays=(.5,),
        ))
        trees.extend((CityTree(cx-110, cy+64, 3.5), CityTree(cx+110, cy+64, 3.5),
                      CityTree(cx-110, cy-64, 3.0), CityTree(cx+110, cy-64, 3.0)))
    elif pattern == "hospital":
        buildings.extend((
            CityBuilding(cx, cy-15, 60, 56, "hospital", 6, "atrium"),
            CityBuilding(cx, cy-58, 98, 22, "hospital", 4, "wing"),
            CityBuilding(cx-69, cy-12, 48, 48, "hospital", 4, "wing"),
            CityBuilding(cx+69, cy-12, 48, 48, "hospital", 4, "wing"),
            CityBuilding(cx, cy+43, 92, 36, "hospital", 3, "mechanical_roof"),
        ))
        features.extend((
            CityFeature(cx-56, cy+63, cx+56, cy+69, "hospital_plaza", zone_index),
            CityFeature(cx-5, cy+58, cx+5, cy+63, "hospital_walk", zone_index),
        ))
        local_streets.append(DecorativeStreet(
            ((cx-100, cy+19), (cx-35, cy+18), (cx+35, cy+20), (cx+100, cy+19)),
            4.2, 1.1, "campus", zone_index, crossings=(.5,),
        ))
        trees.extend((CityTree(cx-108, cy-62, 3.2), CityTree(cx+108, cy-62, 3.7),
                      CityTree(cx-107, cy+62, 3.0), CityTree(cx+107, cy+62, 3.5)))
    elif pattern == "sports":
        parcels.append(CityParcel(cx-84, cy-29, cx+30, cy+29, "football_field", "recreation"))
        parcels.append(CityParcel(cx+75, cy-50, cx+114, cy-6, "basketball_court", "recreation"))
        parcels.append(CityParcel(cx+75, cy+6, cx+114, cy+50, "tennis_court", "recreation"))
        features.append(CityFeature(cx-110, cy-53, cx+55, cy+53, "running_track", zone_index))
        buildings.append(CityBuilding(cx-27, cy+61, 100, 9, "sports", 1, "bleachers"))
        # A short shared access lane lies in the clear strip between the track
        # and courts; it carries no traffic, vehicles, or signal state.
        local_streets.append(DecorativeStreet(
            ((cx+65, cy-50), (cx+64, cy-20), (cx+66, cy+20), (cx+65, cy+50)),
            4.0, 1.0, "recreation_access", zone_index, crossings=(.5,),
        ))
        trees.extend((CityTree(cx-111, cy-61, 3.0), CityTree(cx-111, cy+62, 3.3),
                      CityTree(cx+111, cy+62, 3.5), CityTree(cx+111, cy-61, 3.0)))
    elif pattern == "pocket_park":
        features.extend((
            CityFeature(cx-50, cy-30, cx+50, cy+30, "park_path", zone_index),
            CityFeature(cx-12, cy-7, cx+12, cy+7, "pond", zone_index),
            CityFeature(cx-23, cy+14, cx-17, cy+16, "bench", zone_index),
            CityFeature(cx+17, cy-16, cx+23, cy-14, "bench", zone_index),
        ))
        trees.extend((CityTree(cx-44, cy-28, 3.0, "#6F906B"), CityTree(cx+43, cy-28, 3.5, "#78956F"),
                      CityTree(cx-43, cy+28, 2.8, "#819B75"), CityTree(cx+44, cy+28, 3.3, "#718F6A")))
    elif pattern == "pocket_park_compact":
        features.extend((
            CityFeature(cx-40, cy-24, cx+40, cy+24, "park_path", zone_index),
            CityFeature(cx-10, cy-6, cx+10, cy+6, "pond", zone_index),
            CityFeature(cx-20, cy+12, cx-16, cy+14, "bench", zone_index),
            CityFeature(cx+16, cy-14, cx+20, cy-12, "bench", zone_index),
            CityFeature(cx-34, cy-4, cx-24, cy+4, "planted_bed", zone_index),
            CityFeature(cx+24, cy-4, cx+34, cy+4, "planted_bed", zone_index),
        ))
        trees.extend((CityTree(cx-36, cy-22, 2.6, "#6F906B"), CityTree(cx+36, cy-22, 2.8, "#78956F"),
                      CityTree(cx-36, cy+22, 2.4, "#819B75"), CityTree(cx+36, cy+22, 2.7, "#718F6A")))
    elif pattern == "terraces_compact":
        # Six small terraced houses around one shared local street; sized for
        # the 96x68 density-infill parcels in verified road-free gaps.
        styles = ("gable", "hip", "l_plan", "cross_gable", "terrace", "flat_roof")
        for index, (dx, dy) in enumerate(((-28.0, -19.0), (0.0, -19.0), (28.0, -19.0),
                                          (-28.0, 19.0), (0.0, 19.0), (28.0, 19.0))):
            buildings.append(CityBuilding(
                cx + dx, cy + dy, 19.0, 13.0,
                "villa" if index == 5 else "house", 1,
                styles[(index + zone_index) % len(styles)],
                90.0 if index == 0 else 0.0,
            ))
        local_streets.append(DecorativeStreet(
            ((cx-42, cy), (cx-14, cy-1.0), (cx+14, cy+1.0), (cx+42, cy)),
            4.4, 1.1, "residential", zone_index,
            crossings=(.5,), parking_bays=(.3, .7),
        ))
        features.extend((CityFeature(cx-23, cy+9, cx-17, cy+11, "bench", zone_index),
                         CityFeature(cx+17, cy-11, cx+23, cy-9, "bench", zone_index)))
        trees.extend((CityTree(cx-43, cy-29, 2.2, "#6F906B"), CityTree(cx+43, cy-29, 2.4, "#78956F"),
                      CityTree(cx-43, cy+29, 2.3, "#819B75"), CityTree(cx+43, cy+29, 2.2, "#718F6A")))
    elif pattern == "apartments":
        plans = ("h_plan", "courtyard_u", "mechanical_roof", "terrace")
        for row, y in enumerate((-40.0, 40.0)):
            for col, x in enumerate((-55.0, 55.0)):
                buildings.append(CityBuilding(cx+x, cy+y, 64, 38, "apartments", 4+row,
                                              plans[(row+col*2) % len(plans)]))
        buildings.extend((
            CityBuilding(cx-94, cy, 30, 46, "villa", 2, "courtyard_u", 90.0),
            CityBuilding(cx+94, cy, 30, 46, "villa", 2, "hip", 90.0),
        ))
        local_streets.append(DecorativeStreet(
            ((cx-65, cy), (cx-25, cy-1.0), (cx+25, cy+1.0), (cx+65, cy)),
            4.6, 1.25, "residential", zone_index, crossings=(.5,),
            parking_bays=(.32, .68),
        ))
        features.append(CityFeature(cx-15, cy+10, cx+15, cy+18,
                                    "courtyard_green", zone_index))
        trees.extend((CityTree(cx-108, cy-62, 3.2), CityTree(cx+108, cy-62, 3.5),
                      CityTree(cx-108, cy+62, 3.5), CityTree(cx+108, cy+62, 3.0),
                      CityTree(cx, cy-27, 2.7, "#819B75"), CityTree(cx, cy+27, 3.0, "#78956F")))
    elif pattern == "civic":
        buildings.extend((
            CityBuilding(cx, cy-24, 60, 42, "commercial", 3, "atrium"),
            CityBuilding(cx-60, cy-25, 42, 34, "shop", 2, "shop_gable"),
            CityBuilding(cx+60, cy-25, 42, 34, "shop", 2, "shop_flat"),
        ))
        features.append(CityFeature(cx-58, cy+10, cx+58, cy+45, "civic_plaza", zone_index))
        local_streets.append(DecorativeStreet(
            ((cx-63, cy+51), (cx-18, cy+50.4), (cx+22, cy+51.6), (cx+63, cy+51)),
            3.8, 1.0, "civic_access", zone_index,
        ))
        trees.extend((CityTree(cx-76, cy+48, 3.0), CityTree(cx+76, cy+48, 3.5),
                      CityTree(cx-82, cy-48, 2.8), CityTree(cx+82, cy-48, 3.1)))


def _density_segments(network):
    """Flatten lane/junction geometry once for the density scan.

    The scan replicates ``_box_clear`` exactly (same pads), only faster:
    segments carry their per-lane pad and a precomputed bounding box so a
    candidate box can reject most segments with cheap comparisons.
    """
    segments = []
    for edge in network.edges:
        for lane in edge.lanes:
            pad = lane.width_m * 0.5 + 8.0
            for (ax, ay), (bx, by) in zip(lane.shape, lane.shape[1:]):
                segments.append((ax, ay, bx, by, pad,
                                 min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)))
    junction_boxes = []
    for junction in network.junctions:
        pts = junction.shape
        if len(pts) >= 3:
            junction_boxes.append((pts,
                                   min(p[0] for p in pts), min(p[1] for p in pts),
                                   max(p[0] for p in pts), max(p[1] for p in pts)))
    # Spatial buckets (50 m cells) over each segment's padded bounding box, so
    # a fine 16 m scan only tests segments that can actually reach a candidate.
    buckets: dict[tuple[int, int], list[int]] = {}
    for index, (_ax, _ay, _bx, _by, pad, sx0, sy0, sx1, sy1) in enumerate(segments):
        for cell_x in range(math.floor((sx0 - pad) / 50.0), math.floor((sx1 + pad) / 50.0) + 1):
            for cell_y in range(math.floor((sy0 - pad) / 50.0), math.floor((sy1 + pad) / 50.0) + 1):
                buckets.setdefault((cell_x, cell_y), []).append(index)
    return segments, junction_boxes, buckets


def _density_clear(network, segments, junction_boxes, buckets, box) -> bool:
    x0, y0, x1, y1 = box
    nearby: set[int] = set()
    for cell_x in range(math.floor((x0 - 12.0) / 50.0), math.floor((x1 + 12.0) / 50.0) + 1):
        for cell_y in range(math.floor((y0 - 12.0) / 50.0), math.floor((y1 + 12.0) / 50.0) + 1):
            nearby.update(buckets.get((cell_x, cell_y), ()))
    for index in nearby:
        ax, ay, bx, by, pad, sx0, sy0, sx1, sy1 = segments[index]
        if sx1 < x0 - pad or sx0 > x1 + pad or sy1 < y0 - pad or sy0 > y1 + pad:
            continue
        if _segment_hits_rect(ax, ay, bx, by, (x0 - pad, y0 - pad, x1 + pad, y1 + pad)):
            return False
    r = (x0 - 10, y0 - 10, x1 + 10, y1 + 10)
    for pts, jx0, jy0, jx1, jy1 in junction_boxes:
        if jx1 < r[0] or jx0 > r[2] or jy1 < r[1] or jy0 > r[3]:
            continue
        if any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for x, y in pts):
            return False
        if any(_point_in_poly(p, pts) for p in ((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]))):
            return False
        if any(_segment_hits_rect(a[0], a[1], b[0], b[1], r) for a, b in zip(pts, pts[1:] + pts[:1])):
            return False
    for rb in network.roundabouts:
        px = min(max(rb.center_wx, x0), x1)
        py = min(max(rb.center_wy, y0), y1)
        if math.hypot(px - rb.center_wx, py - rb.center_wy) <= rb.radius_m + 12.0:
            return False
    for stop in network.bus_stops:
        for sx, sy in ((stop.wx, stop.wy), (stop.start_wx, stop.start_wy), (stop.end_wx, stop.end_wy)):
            px = min(max(sx, x0), x1)
            py = min(max(sy, y0), y1)
            if math.hypot(px - sx, py - sy) <= 25.0:
                return False
    return True


# (parcel kind, district, pattern, width, height) cycled deterministically
# over the scan grid; compact patterns fit the verified 96x68 gaps.
_DENSITY_PATTERNS = (
    ("rowhouse_edge", "residential", "terraces_compact", 96.0, 68.0),
    ("neighborhood_infill", "residential", "infill_residential", 96.0, 68.0),
    ("rowhouse_edge", "residential", "terraces_compact", 96.0, 68.0),
    ("green_block", "green-space", "pocket_park_compact", 96.0, 68.0),
    ("rowhouse_edge", "residential", "terraces_compact", 96.0, 68.0),
    ("neighborhood_infill", "mixed-use", "mixed_infill", 96.0, 68.0),
    ("rowhouse_edge", "residential", "rowhouses", 120.0, 80.0),
    ("green_block", "green-space", "pocket_park_compact", 96.0, 68.0),
    ("rowhouse_edge", "residential", "terraces_compact", 96.0, 68.0),
    ("neighborhood_infill", "residential", "infill_residential", 96.0, 68.0),
)


def _add_density_infill(network, parcels, buildings, trees, features,
                        local_streets, used, envelope) -> None:
    """Fill road-free residual space between arterials with compact blocks.

    Candidates are scanned on a fixed grid and accepted only when the full
    footprint passes the same clearance, envelope, and 12 m inter-parcel gap
    rules as the hand-authored ``_BLOCK_PLAN``. Rejected cells are simply
    left empty; no object is ever placed speculatively.
    """
    segments, junction_boxes, buckets = _density_segments(network)
    min_x, max_x = network.world_min_x + 58.0, network.world_max_x - 58.0
    min_y, max_y = network.world_min_y + 46.0, network.world_max_y - 46.0
    step_x, step_y = 16.0, 16.0
    ix = 0
    cx = min_x
    while cx <= max_x:
        iy = 0
        cy = max_y
        while cy >= min_y:
            kind, district, pattern, width, height = _DENSITY_PATTERNS[(ix * 31 + iy * 17) % len(_DENSITY_PATTERNS)]
            box = (cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2)
            if (_box_in_envelope(box, envelope)
                    and not any(_overlaps(box, existing, 12.0) for existing in used)
                    and _density_clear(network, segments, junction_boxes, buckets, box)):
                used.append(box)
                zone_index = len(parcels)
                parcels.append(CityParcel(*box, kind, district))
                _build_zone(pattern, cx, cy, zone_index, parcels, buildings,
                            trees, features, local_streets)
            cy -= step_y
            iy += 1
        cx += step_x
        ix += 1


def _expand_parcels(network, parcels, envelope) -> None:
    """Grow top-level parcels toward the roads until clearance stops them.

    The hand-authored blocks sit well inside their road cells, leaving pale
    residual margins. Growing each parcel side in 8 m steps (bounded, fully
    clearance/envelope checked, never overlapping another parcel) turns those
    margins into parcel lawn/ground that the tree and building infill passes
    can then populate. Nested facility parcels (pitch, courts) are untouched.
    """
    nested_kinds = ("football_field", "basketball_court", "tennis_court", "school_court")
    segments, junction_boxes, buckets = _density_segments(network)
    boxes = [(p.x0, p.y0, p.x1, p.y1) for p in parcels]
    for index, parcel in enumerate(parcels):
        if parcel.kind in nested_kinds:
            continue
        box = list(boxes[index])
        grown = [0.0, 0.0, 0.0, 0.0]
        for _round in range(16):
            changed = False
            for side in range(4):
                if grown[side] >= 96.0:
                    continue
                trial = list(box)
                trial[side] -= 8.0 if side < 2 else 0.0
                trial[side] += 8.0 if side >= 2 else 0.0
                if trial[side] == box[side]:
                    continue
                trial_t = tuple(trial)
                if not _box_in_envelope(trial_t, envelope):
                    continue
                if not _density_clear(network, segments, junction_boxes, buckets, trial_t):
                    continue
                if any(j != index and _overlaps(trial_t, other, 2.0)
                       for j, other in enumerate(boxes)):
                    continue
                box = trial
                boxes[index] = trial_t
                grown[side] += 8.0
                changed = True
            if not changed:
                break
        parcels[index] = CityParcel(box[0], box[1], box[2], box[3], parcel.kind, parcel.district)


_TREE_SHADES = ("#6F906B", "#78956F", "#819B75", "#718F6A", "#87A37B")


def _add_tree_fill(network, parcels, buildings, trees, features,
                   local_streets, connections) -> None:
    """Plant canopy clusters in the empty lawn inside parcels.

    Every candidate tree footprint passes the same network-clearance rules as
    authored trees, stays inside its parcel, and avoids buildings, streets,
    features, other trees, and a 26 m shelter reserve around real bus stops
    (so shelter placement afterwards is unaffected).
    """
    segments, junction_boxes, buckets = _density_segments(network)
    occupied = [_building_bounds(b) for b in buildings]
    occupied.extend((f.x0, f.y0, f.x1, f.y1) for f in features)
    occupied.extend(box for s in local_streets for box in _street_segment_boxes(s))
    occupied.extend(box for c in connections for box in _street_segment_boxes(
        DecorativeStreet(c.points, c.road_width_m, c.sidewalk_width_m,
                         "road_edge_connection", c.source_street_index)))
    occupied.extend((t.wx - t.radius_m, t.wy - t.radius_m,
                     t.wx + t.radius_m, t.wy + t.radius_m) for t in trees)
    stop_points = [(s.wx, s.wy) for s in network.bus_stops]
    # Facility parcels keep their authored plazas/courts; canopy fill belongs
    # to residential blocks, civic greens, and parks.
    tree_kinds = ("residential_courtyard", "garden_apartments", "rowhouse_edge",
                  "neighborhood_infill", "green_block", "civic_square", "park", "garden")
    for parcel in parcels:
        if parcel.kind not in tree_kinds:
            continue
        x = parcel.x0 + 8.0
        while x <= parcel.x1 - 8.0:
            y = parcel.y0 + 8.0
            while y <= parcel.y1 - 8.0:
                h = int(abs(x) * 7 + abs(y) * 13) % 997
                if h % 5 < 3:  # cluster gaps keep the planting natural
                    y += 17.0
                    continue
                radius = 2.4 + (h % 3) * 0.6
                box = (x - radius, y - radius, x + radius, y + radius)
                if (not any(math.hypot(x - sx, y - sy) <= 26.0 for sx, sy in stop_points)
                        and _density_clear(network, segments, junction_boxes, buckets, box)
                        and not any(_overlaps(box, other, 1.5) for other in occupied)):
                    trees.append(CityTree(x, y, radius, _TREE_SHADES[h % len(_TREE_SHADES)]))
                    occupied.append(box)
                y += 17.0
            x += 17.0


def build_city_layout(network) -> CityLayout:
    """Build a composition-led city from road-enclosed macro blocks.

    Each block is validated first, then its individual roofs, courts, paths,
    trees, and landmarks are checked against the exact network geometry.
    There is no map-wide parcel lattice or random placement pass.
    """
    parcels: list[CityParcel] = []
    buildings: list[CityBuilding] = []
    trees: list[CityTree] = []
    features: list[CityFeature] = []
    local_streets: list[DecorativeStreet] = []
    rejected: list[str] = []
    used: list[tuple[float, float, float, float]] = []
    envelope = _convex_hull(point for edge in network.normal_edges
                            for lane in edge.lanes for point in lane.shape)

    for kind, cx, cy, width, height, pattern in _BLOCK_PLAN:
        box = (cx-width/2, cy-height/2, cx+width/2, cy+height/2)
        if not _box_in_envelope(box, envelope):
            rejected.append(f"{kind}@({cx:g},{cy:g}): outside network envelope")
            continue
        if not _box_clear(network, *box):
            rejected.append(f"{kind}@({cx:g},{cy:g}): protected geometry clearance")
            continue
        if any(_overlaps(box, existing, 12.0) for existing in used):
            rejected.append(f"{kind}@({cx:g},{cy:g}): overlaps another block")
            continue
        used.append(box)
        district = {
            "rowhouse_edge": "residential",
            "green_block": "green-space",
            "neighborhood_infill": "mixed-use" if pattern == "mixed_infill" else "residential",
            "school_campus": "public-service", "hospital_campus": "public-service",
            "commercial_block": "commercial", "residential_courtyard": "residential",
            "sports_complex": "recreation", "garden_apartments": "residential",
            "civic_square": "civic",
        }[kind]
        zone_index = len(parcels)
        parcels.append(CityParcel(*box, kind, district))
        _build_zone(pattern, cx, cy, zone_index, parcels, buildings, trees, features, local_streets)

    _expand_parcels(network, parcels, envelope)
    used = [(p.x0, p.y0, p.x1, p.y1) for p in parcels
            if p.kind not in ("football_field", "basketball_court",
                              "tennis_court", "school_court")]
    _add_density_infill(network, parcels, buildings, trees, features,
                        local_streets, used, envelope)
    connections = _build_street_connections(network, local_streets, buildings, trees, features)
    _add_safe_residential_infill(network, parcels, buildings, trees, features,
                                 local_streets, connections)
    _add_tree_fill(network, parcels, buildings, trees, features,
                   local_streets, connections)
    bus_shelters = _build_bus_shelters(network, buildings, trees, features,
                                       local_streets, connections)
    return CityLayout(tuple(parcels), tuple(buildings), tuple(trees), tuple(features),
                      local_streets=tuple(local_streets),
                      connections=connections,
                      bus_shelters=bus_shelters,
                      rejected_candidates=tuple(rejected))


def validate_city_layout(network, layout: CityLayout) -> dict:
    """Check parcel containment and network/structure clearance for decoration."""
    items = []
    items.extend(("parcel", (p.x0, p.y0, p.x1, p.y1)) for p in layout.parcels)
    items.extend(("building", _building_bounds(b)) for b in layout.buildings)
    items.extend(("tree", (t.wx-t.radius_m, t.wy-t.radius_m, t.wx+t.radius_m, t.wy+t.radius_m)) for t in layout.trees)
    items.extend(("feature", (f.x0, f.y0, f.x1, f.y1)) for f in layout.features)
    street_boxes = [(street_index, segment_index, box)
                    for street_index, street in enumerate(layout.local_streets)
                    for segment_index, box in enumerate(_street_segment_boxes(street))]
    items.extend((f"decorative_street[{street_index}].segment[{segment_index}]", box)
                 for street_index, segment_index, box in street_boxes)
    network_overlaps = [f"{kind}[{i}]" for i, (kind, box) in enumerate(items)
                        if not _box_clear(network, *box)]
    envelope_points = [point for edge in network.normal_edges for lane in edge.lanes for point in lane.shape]
    hull = _convex_hull(envelope_points)
    outside = [f"{kind}[{i}]" for i, (kind, box) in enumerate(items) if not _box_in_envelope(box, hull)]
    containment = []
    parcel_boxes = [(p.x0, p.y0, p.x1, p.y1) for p in layout.parcels]

    def parent_for(box):
        candidates = [(i, p) for i, p in enumerate(layout.parcels)
                      if p.x0 <= box[0] and p.y0 <= box[1] and p.x1 >= box[2] and p.y1 >= box[3]]
        return min(candidates, key=lambda pair: (pair[1].x1-pair[1].x0)*(pair[1].y1-pair[1].y0))[0] if candidates else None

    structure_boxes = []
    for kind, seq, bounds_fn in (
        ("building", layout.buildings, _building_bounds),
        ("tree", layout.trees, lambda obj: (obj.wx-obj.radius_m, obj.wy-obj.radius_m, obj.wx+obj.radius_m, obj.wy+obj.radius_m)),
    ):
        for i, obj in enumerate(seq):
            box = bounds_fn(obj)
            if parent_for(box) is None:
                containment.append(f"{kind}[{i}]: outside assigned parcel")
            structure_boxes.append((kind, i, box))
    for i, feature in enumerate(layout.features):
        box = (feature.x0, feature.y0, feature.x1, feature.y1)
        parent = feature.parcel_index
        if parent < 0 or parent >= len(parcel_boxes):
            containment.append(f"feature[{i}]: invalid parent parcel")
        elif not (parcel_boxes[parent][0] <= box[0] and parcel_boxes[parent][1] <= box[1]
                  and parcel_boxes[parent][2] >= box[2] and parcel_boxes[parent][3] >= box[3]):
            containment.append(f"feature[{i}]: outside assigned parcel")
    invalid_streets = []
    street_obstructions = []
    for street_index, street in enumerate(layout.local_streets):
        if street.operational:
            invalid_streets.append(f"street[{street_index}]: marked operational")
        if street.parcel_index < 0 or street.parcel_index >= len(parcel_boxes):
            invalid_streets.append(f"street[{street_index}]: invalid parent parcel")
            continue
        if len(street.points) < 2 or street.road_width_m <= 0 or street.sidewalk_width_m < 0:
            invalid_streets.append(f"street[{street_index}]: invalid geometry or width")
            continue
        if any(not 0.0 <= mark <= 1.0 for mark in street.crossings + street.parking_bays):
            invalid_streets.append(f"street[{street_index}]: marking lies outside its path")
        parent = parcel_boxes[street.parcel_index]
        for segment_index, box in enumerate(_street_segment_boxes(street)):
            if not (parent[0] <= box[0] and parent[1] <= box[1]
                    and parent[2] >= box[2] and parent[3] >= box[3]):
                containment.append(f"street[{street_index}].segment[{segment_index}]: outside assigned parcel")
            for structure_index, (structure_kind, _index, structure_box) in enumerate(structure_boxes):
                if _overlaps(box, structure_box):
                    street_obstructions.append(
                        f"street[{street_index}].segment[{segment_index}] with {structure_kind}[{_index}]"
                    )
            for feature_index, feature in enumerate(layout.features):
                feature_box = (feature.x0, feature.y0, feature.x1, feature.y1)
                if _overlaps(box, feature_box):
                    street_obstructions.append(
                        f"street[{street_index}].segment[{segment_index}] with feature[{feature_index}]"
                    )
    invalid_connections = []
    for connection_index, connection in enumerate(layout.connections):
        if connection.operational:
            invalid_connections.append(f"connection[{connection_index}]: marked operational")
        if (connection.source_street_index < 0
                or connection.source_street_index >= len(layout.local_streets)):
            invalid_connections.append(f"connection[{connection_index}]: invalid source street")
            continue
        source_street = layout.local_streets[connection.source_street_index]
        if not any(_point_segment_distance(connection.points[0], a, b) <= 1e-6
                   for a, b in zip(source_street.points, source_street.points[1:])):
            invalid_connections.append(f"connection[{connection_index}]: does not meet source street")
        if not _street_connection_clear(network, connection, layout.buildings,
                                        layout.trees, layout.features):
            invalid_connections.append(f"connection[{connection_index}]: clearance violation")
        connection_box = (
            min(point[0] for point in connection.points),
            min(point[1] for point in connection.points),
            max(point[0] for point in connection.points),
            max(point[1] for point in connection.points),
        )
        if not _box_in_envelope(connection_box, hull):
            outside.append(f"decorative_connection[{connection_index}]")
    invalid_shelters = []
    placed_shelters = []
    known_stop_ids = {stop.stop_id for stop in network.bus_stops}
    for shelter_index, shelter in enumerate(layout.bus_shelters):
        if shelter.stop_id not in known_stop_ids:
            invalid_shelters.append(f"shelter[{shelter_index}]: unknown stop")
            continue
        if shelter.operational:
            invalid_shelters.append(f"shelter[{shelter_index}]: marked operational")
        if not _shelter_site_clear(network, shelter, layout.buildings, layout.trees,
                                   layout.features, layout.local_streets,
                                   layout.connections, placed_shelters):
            invalid_shelters.append(f"shelter[{shelter_index}]: clearance violation")
        bounds = _shelter_bounds(shelter)
        if not _box_in_envelope(bounds, hull):
            outside.append(f"bus_shelter[{shelter_index}]")
        placed_shelters.append(shelter)
    shelter_stop_ids = [shelter.stop_id for shelter in layout.bus_shelters]
    if len(shelter_stop_ids) != len(set(shelter_stop_ids)):
        invalid_shelters.append("multiple shelters assigned to one stop")
    missing_shelters = known_stop_ids - set(shelter_stop_ids)
    invalid_shelters.extend(f"missing shelter for {stop_id}" for stop_id in sorted(missing_shelters))
    street_components = _decorative_street_components(layout.local_streets)
    structural_overlaps = []
    for i, (kind_a, index_a, a) in enumerate(structure_boxes):
        for kind_b, index_b, b in structure_boxes[i+1:]:
            if _overlaps(a, b):
                structural_overlaps.append(f"{kind_a}[{index_a}] with {kind_b}[{index_b}]")
    parcel_overlaps = []
    for i, a in enumerate(parcel_boxes):
        for j, b in enumerate(parcel_boxes[i+1:], i+1):
            if _overlaps(a, b):
                contains = ((a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3])
                            or (b[0] <= a[0] and b[1] <= a[1] and b[2] >= a[2] and b[3] >= a[3]))
                if not contains:
                    parcel_overlaps.append(f"parcel[{i}] with parcel[{j}]")
    return {
        "checked_objects": {"parcels": len(layout.parcels), "buildings": len(layout.buildings),
                            "trees": len(layout.trees), "features": len(layout.features),
                            "decorative_streets": len(layout.local_streets),
                            "decorative_connections": len(layout.connections),
                            "bus_shelters": len(layout.bus_shelters)},
        "network_geometry": {
            "lane_segments": sum(max(0, len(lane.shape)-1) for edge in network.edges for lane in edge.lanes),
            "junction_polygons": sum(len(j.shape) >= 3 for j in network.junctions),
            "roundabouts": len(network.roundabouts),
            "bus_stop_positions": sum(3 for _ in network.bus_stops),
        },
        "overlaps": network_overlaps,
        "outside_network_envelope": outside,
        "outside_parent_parcel": containment,
        "structural_overlaps": structural_overlaps,
        "decorative_street_obstructions": street_obstructions,
        "invalid_decorative_streets": invalid_streets,
        "invalid_decorative_connections": invalid_connections,
        "invalid_bus_shelters": invalid_shelters,
        "decorative_street_components": street_components,
        "decorative_street_component_count": len(street_components),
        "parcel_overlaps": parcel_overlaps,
        "rejected_candidates": layout.rejected_candidates,
    }


def _segments_intersect(a, b, c, d, epsilon: float = 1e-7) -> bool:
    """Return whether two world-space centerline segments touch or cross."""
    def orient(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])

    def on_segment(p, q, r):
        return (min(p[0], r[0])-epsilon <= q[0] <= max(p[0], r[0])+epsilon
                and min(p[1], r[1])-epsilon <= q[1] <= max(p[1], r[1])+epsilon)

    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    if ((o1 > epsilon and o2 < -epsilon or o1 < -epsilon and o2 > epsilon)
            and (o3 > epsilon and o4 < -epsilon or o3 < -epsilon and o4 > epsilon)):
        return True
    return ((abs(o1) <= epsilon and on_segment(a, c, b))
            or (abs(o2) <= epsilon and on_segment(a, d, b))
            or (abs(o3) <= epsilon and on_segment(c, a, d))
            or (abs(o4) <= epsilon and on_segment(c, b, d)))


def _streets_touch(a: DecorativeStreet, b: DecorativeStreet) -> bool:
    return any(_segments_intersect(a0, a1, b0, b1)
               for a0, a1 in zip(a.points, a.points[1:])
               for b0, b1 in zip(b.points, b.points[1:]))


def _decorative_street_components(streets: tuple[DecorativeStreet, ...]) -> tuple[tuple[int, ...], ...]:
    """Connected components of local street centerlines, independent of SUMO."""
    unseen = set(range(len(streets)))
    components = []
    while unseen:
        component = {min(unseen)}
        frontier = list(component)
        unseen.difference_update(component)
        while frontier:
            current = frontier.pop()
            touching = {candidate for candidate in unseen
                        if _streets_touch(streets[current], streets[candidate])}
            unseen.difference_update(touching)
            component.update(touching)
            frontier.extend(touching)
        components.append(tuple(sorted(component)))
    return tuple(components)
