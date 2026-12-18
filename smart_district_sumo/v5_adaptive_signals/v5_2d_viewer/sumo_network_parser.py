"""Read-only parser for Smart District SUMO .net.xml and busStops.add.xml.

Maps SUMO coordinates (+Y North) into Tkinter-compatible world coordinates
(+Y South, i.e., wy = -sumo_y) while preserving exact road, lane, roundabout,
logical-junction, and bus-stop geometry.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from pathlib import Path
import xml.etree.ElementTree as ET


DEFAULT_LANE_WIDTH = 3.2
_ROAD_ID_RE = re.compile(r"^(R\d+)_")
_ROUNDABOUT_NODE_RE = re.compile(r"^(J\d+)_")


def sumo_to_world(sx: float, sy: float) -> tuple[float, float]:
    """Convert SUMO coordinates (+Y North) to 2D viewer world coords (+Y South)."""
    return float(sx), -float(sy)


def sumo_angle_to_world_heading(angle_deg: float) -> tuple[float, float]:
    """Convert SUMO vehicle angle (deg CW from North) to unit world heading (hx, hy)."""
    rad = math.radians(float(angle_deg))
    return math.sin(rad), -math.cos(rad)


def parse_shape(shape_str: str | None) -> tuple[tuple[float, float], ...]:
    """Parse a SUMO space-separated 'x,y x,y ...' shape into world coordinates."""
    if not shape_str:
        return ()
    pts: list[tuple[float, float]] = []
    for token in shape_str.strip().split():
        parts = token.split(",")
        if len(parts) >= 2:
            pts.append(sumo_to_world(float(parts[0]), float(parts[1])))
    return tuple(pts)


def polyline_length(pts: tuple[tuple[float, float], ...]) -> float:
    """Compute Euclidean length of a 2D polyline."""
    if len(pts) < 2:
        return 0.0
    total = 0.0
    for i in range(len(pts) - 1):
        dx = pts[i + 1][0] - pts[i][0]
        dy = pts[i + 1][1] - pts[i][1]
        total += math.hypot(dx, dy)
    return total


def sample_polyline_at(
    pts: tuple[tuple[float, float], ...],
    dist: float,
    nominal_length: float | None = None,
) -> tuple[float, float, float, float]:
    """Return (wx, wy, tx, ty) at distance `dist` along polyline `pts`."""
    if not pts:
        return 0.0, 0.0, 1.0, 0.0
    if len(pts) == 1:
        return pts[0][0], pts[0][1], 1.0, 0.0

    geom_len = polyline_length(pts)
    if geom_len <= 1e-9:
        return pts[0][0], pts[0][1], 1.0, 0.0

    scale = (geom_len / nominal_length) if (nominal_length and nominal_length > 1e-9) else 1.0
    target = max(0.0, min(geom_len, float(dist) * scale))

    accum = 0.0
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len <= 1e-9:
            continue
        if accum + seg_len >= target or i == len(pts) - 2:
            frac = max(0.0, min(1.0, (target - accum) / seg_len))
            wx = x0 + frac * (x1 - x0)
            wy = y0 + frac * (y1 - y0)
            return wx, wy, (x1 - x0) / seg_len, (y1 - y0) / seg_len
        accum += seg_len

    x0, y0 = pts[-2]
    x1, y1 = pts[-1]
    seg_len = max(1e-9, math.hypot(x1 - x0, y1 - y0))
    return x1, y1, (x1 - x0) / seg_len, (y1 - y0) / seg_len


@dataclass(frozen=True)
class SumoLane:
    lane_id: str
    edge_id: str
    index: int
    speed_mps: float
    length_m: float
    width_m: float
    shape: tuple[tuple[float, float], ...]
    is_internal: bool = False


@dataclass(frozen=True)
class SumoEdge:
    edge_id: str
    logical_road_id: str | None
    from_node: str
    to_node: str
    priority: int
    is_internal: bool
    is_roundabout: bool
    lanes: tuple[SumoLane, ...]


@dataclass(frozen=True)
class SumoJunction:
    junction_id: str
    logical_junction_id: str
    junc_type: str
    wx: float
    wy: float
    shape: tuple[tuple[float, float], ...]
    is_roundabout_part: bool


@dataclass(frozen=True)
class SumoRoundabout:
    logical_id: str
    nodes: tuple[str, ...]
    edges: tuple[str, ...]
    center_wx: float
    center_wy: float
    radius_m: float


@dataclass(frozen=True)
class SumoBusStop:
    stop_id: str
    name: str
    lane_id: str
    start_pos: float
    end_pos: float
    wx: float
    wy: float
    tx: float
    ty: float
    start_wx: float
    start_wy: float
    end_wx: float
    end_wy: float


@dataclass(frozen=True)
class SumoTlsLink:
    tls_id: str
    link_index: int
    from_lane_id: str
    direction: str
    wx: float
    wy: float
    tx: float
    ty: float


@dataclass(frozen=True)
class SmartDistrictNetwork:
    world_min_x: float
    world_max_x: float
    world_min_y: float
    world_max_y: float
    edges: tuple[SumoEdge, ...]
    normal_edges: tuple[SumoEdge, ...]
    internal_edges: tuple[SumoEdge, ...]
    logical_road_ids: tuple[str, ...]
    junctions: tuple[SumoJunction, ...]
    logical_junction_ids: tuple[str, ...]
    roundabouts: tuple[SumoRoundabout, ...]
    bus_stops: tuple[SumoBusStop, ...]
    lane_by_id: dict[str, SumoLane]
    junction_by_id: dict[str, SumoJunction]
    tls_links: dict[str, tuple[SumoTlsLink, ...]] = None  # type: ignore[assignment]


def _logical_road_id(edge_id: str) -> str | None:
    m = _ROAD_ID_RE.match(edge_id)
    return m.group(1) if m else None


def _logical_junction_id(junction_id: str) -> str:
    m = _ROUNDABOUT_NODE_RE.match(junction_id)
    return m.group(1) if m else junction_id


def parse_smart_district_network(
    net_xml_path: Path | str,
    bus_stops_xml_path: Path | str | None = None,
) -> SmartDistrictNetwork:
    """Parse SUMO .net.xml and optional busStops.add.xml into world-space geometry."""
    net_path = Path(net_xml_path)
    root = ET.parse(net_path).getroot()

    roundabout_nodes: set[str] = set()
    roundabout_edges: set[str] = set()
    raw_roundabouts: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
    for rb in root.findall("roundabout"):
        nodes = tuple((rb.get("nodes") or "").split())
        edges = tuple((rb.get("edges") or "").split())
        roundabout_nodes.update(nodes)
        roundabout_edges.update(edges)
        raw_roundabouts.append((nodes, edges))

    edges: list[SumoEdge] = []
    lane_by_id: dict[str, SumoLane] = {}

    xs: list[float] = []
    ys: list[float] = []

    for e_elem in root.findall("edge"):
        eid = e_elem.get("id", "")
        is_internal = e_elem.get("function") == "internal"
        lanes: list[SumoLane] = []
        for l_elem in e_elem.findall("lane"):
            lid = l_elem.get("id", "")
            pts = parse_shape(l_elem.get("shape"))
            for wx, wy in pts:
                xs.append(wx)
                ys.append(wy)
            lane = SumoLane(
                lane_id=lid,
                edge_id=eid,
                index=int(l_elem.get("index", "0")),
                speed_mps=float(l_elem.get("speed", "0.0")),
                length_m=float(l_elem.get("length", "0.0")),
                width_m=float(l_elem.get("width", str(DEFAULT_LANE_WIDTH))),
                shape=pts,
                is_internal=is_internal,
            )
            lanes.append(lane)
            lane_by_id[lid] = lane

        edges.append(
            SumoEdge(
                edge_id=eid,
                logical_road_id=None if is_internal else _logical_road_id(eid),
                from_node=e_elem.get("from", ""),
                to_node=e_elem.get("to", ""),
                priority=int(e_elem.get("priority", "-1")),
                is_internal=is_internal,
                is_roundabout=eid in roundabout_edges,
                lanes=tuple(lanes),
            )
        )

    junctions: list[SumoJunction] = []
    junction_by_id: dict[str, SumoJunction] = {}
    for j_elem in root.findall("junction"):
        jid = j_elem.get("id", "")
        jtype = j_elem.get("type", "")
        if jtype == "internal":
            continue
        wx, wy = sumo_to_world(float(j_elem.get("x", "0")), float(j_elem.get("y", "0")))
        shape = parse_shape(j_elem.get("shape"))
        for px, py in shape:
            xs.append(px)
            ys.append(py)
        xs.append(wx)
        ys.append(wy)

        logical_id = _logical_junction_id(jid)
        junc = SumoJunction(
            junction_id=jid,
            logical_junction_id=logical_id,
            junc_type=jtype,
            wx=wx,
            wy=wy,
            shape=shape,
            is_roundabout_part=(jid in roundabout_nodes or jid.endswith("_taper")),
        )
        junctions.append(junc)
        junction_by_id[jid] = junc

    roundabouts: list[SumoRoundabout] = []
    for nodes, rb_edges in raw_roundabouts:
        logical_id = _logical_junction_id(nodes[0]) if nodes else "RB"
        pts: list[tuple[float, float]] = []
        for eid in rb_edges:
            for lane in [l for e in edges if e.edge_id == eid for l in e.lanes]:
                pts.extend(lane.shape)
        if not pts:
            for nid in nodes:
                if nid in junction_by_id:
                    j = junction_by_id[nid]
                    pts.append((j.wx, j.wy))
        cx = sum(p[0] for p in pts) / max(1, len(pts))
        cy = sum(p[1] for p in pts) / max(1, len(pts))
        rad = sum(math.hypot(p[0] - cx, p[1] - cy) for p in pts) / max(1, len(pts))
        roundabouts.append(
            SumoRoundabout(
                logical_id=logical_id,
                nodes=nodes,
                edges=rb_edges,
                center_wx=cx,
                center_wy=cy,
                radius_m=rad,
            )
        )

    bus_stops: list[SumoBusStop] = []
    if bus_stops_xml_path is not None:
        bs_root = ET.parse(Path(bus_stops_xml_path)).getroot()
        for bs_elem in bs_root.findall("busStop"):
            sid = bs_elem.get("id", "")
            sname = bs_elem.get("name", sid)
            lid = bs_elem.get("lane", "")
            start_pos = float(bs_elem.get("startPos", "0.0"))
            end_pos = float(bs_elem.get("endPos", str(start_pos + 15.0)))
            lane = lane_by_id.get(lid)
            if lane is None:
                raise KeyError(f"Bus stop {sid!r} references unknown lane {lid!r}")
            mid_pos = 0.5 * (start_pos + end_pos)
            wx, wy, tx, ty = sample_polyline_at(lane.shape, mid_pos, lane.length_m)
            swx, swy, _, _ = sample_polyline_at(lane.shape, start_pos, lane.length_m)
            ewx, ewy, _, _ = sample_polyline_at(lane.shape, end_pos, lane.length_m)
            bus_stops.append(
                SumoBusStop(
                    stop_id=sid,
                    name=sname,
                    lane_id=lid,
                    start_pos=start_pos,
                    end_pos=end_pos,
                    wx=wx,
                    wy=wy,
                    tx=tx,
                    ty=ty,
                    start_wx=swx,
                    start_wy=swy,
                    end_wx=ewx,
                    end_wy=ewy,
                )
            )

    normal_edges = tuple(e for e in edges if not e.is_internal)
    internal_edges = tuple(e for e in edges if e.is_internal)
    logical_road_ids = tuple(sorted({e.logical_road_id for e in normal_edges if e.logical_road_id}))
    logical_junction_ids = tuple(
        sorted({j.logical_junction_id for j in junctions}, key=lambda x: (int(x[1:]) if x[1:].isdigit() else 999, x))
    )

    tls_grouped: dict[str, list[SumoTlsLink]] = {}
    for c_elem in root.findall("connection"):
        tl = c_elem.get("tl")
        li = c_elem.get("linkIndex")
        if tl is None or li is None:
            continue
        from_edge = c_elem.get("from", "")
        from_lane_idx = c_elem.get("fromLane", "0")
        from_lane_id = f"{from_edge}_{from_lane_idx}"
        lane = lane_by_id.get(from_lane_id)
        if lane is not None and len(lane.shape) >= 2:
            wx, wy, tx, ty = sample_polyline_at(lane.shape, lane.length_m, lane.length_m)
        else:
            wx, wy, tx, ty = 0.0, 0.0, 1.0, 0.0
        tls_grouped.setdefault(tl, []).append(
            SumoTlsLink(
                tls_id=tl,
                link_index=int(li),
                from_lane_id=from_lane_id,
                direction=c_elem.get("dir", "s"),
                wx=wx,
                wy=wy,
                tx=tx,
                ty=ty,
            )
        )
    tls_links = {
        tl: tuple(sorted(items, key=lambda x: x.link_index))
        for tl, items in tls_grouped.items()
    }

    pad = 45.0
    return SmartDistrictNetwork(
        world_min_x=min(xs) - pad,
        world_max_x=max(xs) + pad,
        world_min_y=min(ys) - pad,
        world_max_y=max(ys) + pad,
        edges=tuple(edges),
        normal_edges=normal_edges,
        internal_edges=internal_edges,
        logical_road_ids=logical_road_ids,
        junctions=tuple(junctions),
        logical_junction_ids=logical_junction_ids,
        roundabouts=tuple(roundabouts),
        bus_stops=tuple(bus_stops),
        lane_by_id=lane_by_id,
        junction_by_id=junction_by_id,
        tls_links=tls_links,
    )
