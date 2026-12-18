"""Framework-independent transit data for the Transit Network Explorer.

Extracted verbatim from ``transit_network_page`` (Tkinter) during the
PySide6 migration so both shells share one loader, one approved
station-name mapping, and one set of route/stop logic. No Tkinter
imports live here; ``transit_network_page`` re-exports these names for
compatibility.
"""

from __future__ import annotations

import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

_VIEWER_DIR = (
    Path(__file__).resolve().parents[1]
    / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
)
_BUS_ROUTES_XML = (
    _VIEWER_DIR.parent / "v5_visual_preview" / "inputs" / "bus_routes_e4j_p0.rou.xml"
)

# Team Leader-approved passenger-facing display names (Franco-Arabic).
# Presentation layer only: these never replace the stored SUMO stop names,
# IDs, coordinates, or route assignments. Unknown IDs fall back safely.
APPROVED_STATION_DISPLAY_NAMES: dict[str, str] = {
    "BS01": "El Bawaba",
    "BS02": "El Shazly",
    "BS03": "El Gamea",
    "BS04": "El Azhar",
    "BS05": "El Hadayek",
    "BS06": "El Nozha",
    "BS07": "El Yasmin",
    "BS08": "El Tahrir",
    "BS09": "El Nakheel",
    "BS10": "El Obour",
    "BS11": "El Zohour",
    "BS12": "El Moltaqa",
    "BS13": "El Amal",
    "BS14": "El Waha",
    "BS15": "El Rawda",
    "BS16": "El Nasr",
    "BS17": "El Salam",
    "BS18": "El Shorouk",
    "BS19": "El Mawqef",
    "BS20": "El Manara",
    "BS21": "El Mostashfa",
    "BS22": "El Qasr",
    "BS23": "El Madina",
}


def station_display_name(stop_id: str, fallback: str | None = None) -> str:
    """Approved display name for a station ID; safe fallback when unmapped."""
    approved = APPROVED_STATION_DISPLAY_NAMES.get(str(stop_id))
    if approved:
        return approved
    return fallback if fallback else str(stop_id)


# Arabic-script equivalents of the approved Franco-Arabic names above,
# transliterated one-to-one (same station identities, no new names).
# Used by the Qt localization layer; internal BS IDs are unchanged.
ARABIC_STATION_DISPLAY_NAMES: dict[str, str] = {
    "BS01": "البوابة",
    "BS02": "الشاذلي",
    "BS03": "الجامعة",
    "BS04": "الأزهر",
    "BS05": "الحدائق",
    "BS06": "النزهة",
    "BS07": "الياسمين",
    "BS08": "التحرير",
    "BS09": "النخيل",
    "BS10": "العبور",
    "BS11": "الزهور",
    "BS12": "الملتقى",
    "BS13": "الأمل",
    "BS14": "الواحة",
    "BS15": "الروضة",
    "BS16": "النصر",
    "BS17": "السلام",
    "BS18": "الشروق",
    "BS19": "الموقف",
    "BS20": "المنارة",
    "BS21": "المستشفى",
    "BS22": "القصر",
    "BS23": "المدينة",
}


def station_arabic_name(stop_id: str, fallback: str | None = None) -> str:
    """Arabic-script display name for a station ID; safe fallback when
    unmapped (falls back to the Franco-Arabic approved name, then ID)."""
    arabic = ARABIC_STATION_DISPLAY_NAMES.get(str(stop_id))
    if arabic:
        return arabic
    return station_display_name(stop_id, fallback)


# Live-view bus liveries (renderer BUS_LINE_STYLES body colours).
ROUTE_COLORS: dict[str, str] = {"B1": "#f59e0b", "B2": "#06b6d4", "B3": "#e879f9"}
_ROUTE_DIM: dict[str, str] = {"B1": "#8A6A35", "B2": "#2C5F6B", "B3": "#6D4472"}
_UNDERLAY_COLOR = "#33414F"
# Paired directional stops are drawn offset perpendicular to their road so both
# platforms stay readable; the underlying network coordinates never change.
_PAIR_OFFSETS: dict[str, tuple[float, float]] = {
    "BS02": (-7, -6), "BS09": (7, 6), "BS03": (-8, -6), "BS08": (8, 6),
}
_LABEL_CANDIDATES = [(11, 4), (-11, 4), (11, -11), (-11, -13), (0, 17), (0, -15), (14, 12), (-14, 14)]


def _ensure_viewer_path() -> None:
    if str(_VIEWER_DIR) not in sys.path:
        sys.path.insert(0, str(_VIEWER_DIR))


def load_transit_data(profile_id: str) -> dict[str, Any]:
    """Derive routes/stops/interchanges for one profile from existing files only."""
    _ensure_viewer_path()
    from network_profiles import get_network_profile
    from sumo_network_parser import parse_smart_district_network

    profile = get_network_profile(profile_id)
    net = parse_smart_district_network(profile.net_xml, profile.stops_xml)
    edges_by_id = {e.edge_id: e for e in list(net.normal_edges) + list(net.internal_edges)}

    stops: dict[str, dict[str, Any]] = {}
    for bs in net.bus_stops:
        edge_id = bs.lane_id.rsplit("_", 1)[0]
        edge = edges_by_id.get(edge_id)
        stops[bs.stop_id] = {
            "id": bs.stop_id,
            "name": bs.name,
            "display_name": station_display_name(bs.stop_id, bs.name),
            "lane_id": bs.lane_id,
            "edge_id": edge_id,
            "from_node": edge.from_node if edge else "?",
            "to_node": edge.to_node if edge else "?",
            "wx": float(bs.wx),
            "wy": float(bs.wy),
            "start_pos": float(bs.start_pos),
        }

    root = ET.parse(_BUS_ROUTES_XML).getroot()
    vehicles_by_route: dict[str, list[dict[str, Any]]] = {}
    for veh in root.findall("vehicle"):
        vehicles_by_route.setdefault(str(veh.attrib.get("route", "")), []).append(
            {"id": str(veh.attrib.get("id", "")), "depart_s": float(veh.attrib.get("depart", 0) or 0)}
        )

    routes: list[dict[str, Any]] = []
    served_by: dict[str, list[str]] = {sid: [] for sid in stops}
    for route_el in root.findall("route"):
        route_id = str(route_el.attrib.get("id", ""))
        line = route_id.split("_")[1] if "_" in route_id else route_id
        edge_ids = (route_el.attrib.get("edges") or "").split()
        edge_polylines: list[list[tuple[float, float]]] = []
        for eid in edge_ids:
            edge = edges_by_id.get(eid)
            if edge is not None and edge.lanes:
                edge_polylines.append([(float(x), float(y)) for x, y in edge.lanes[0].shape])
        ordered: list[str] = []
        for edge_idx, eid in enumerate(edge_ids):
            on_edge = [s for s in stops.values() if s["edge_id"] == eid]
            on_edge.sort(key=lambda s: s["start_pos"])
            for stop in on_edge:
                ordered.append(stop["id"])
        for sid in ordered:
            if line not in served_by[sid]:
                served_by[sid].append(line)
        routes.append(
            {
                "line": line,
                "route_id": route_id,
                "kind": "Bidirectional loop" if route_id.endswith("_RT") else "Loop",
                "edges": edge_ids,
                "edge_polylines": edge_polylines,
                "stops": ordered,
                "buses": sorted(vehicles_by_route.get(route_id, []), key=lambda b: b["depart_s"]),
            }
        )
    routes.sort(key=lambda r: r["line"])

    interchanges = [sid for sid in sorted(served_by) if len(served_by[sid]) > 1]
    for sid, lines in served_by.items():
        stops[sid]["lines"] = list(lines)

    underlay: list[list[tuple[float, float]]] = []
    xs: list[float] = []
    ys: list[float] = []
    for edge in list(net.normal_edges) + list(net.internal_edges):
        if not edge.lanes:
            continue
        pts = [(float(x), float(y)) for x, y in edge.lanes[0].shape]
        underlay.append(pts)
        for x, y in pts:
            xs.append(x)
            ys.append(y)
    bounds = (min(xs), max(xs), min(ys), max(ys)) if xs else (0.0, 1.0, 0.0, 1.0)

    return {
        "profile": profile,
        "network": net,
        "routes": routes,
        "stops": stops,
        "interchanges": interchanges,
        "underlay": underlay,
        "bounds": bounds,
    }


def _seg_dist(px_: float, py_: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy or 1e-9
    t = max(0.0, min(1.0, ((px_ - ax) * dx + (py_ - ay) * dy) / length2))
    return math.hypot(px_ - (ax + t * dx), py_ - (ay + t * dy))
