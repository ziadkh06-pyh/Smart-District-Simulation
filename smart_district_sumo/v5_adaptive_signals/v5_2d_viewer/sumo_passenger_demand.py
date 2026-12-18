"""Deterministic synthetic passenger demand generator for Level 5 SUMO (Stage P2.4).

Reads existing network, bus-stop, and bus-route XML files in READ-ONLY mode and
generates deterministic ``<routes>`` XML with ``<person>`` walk-ride-walk trips
for opt-in Level 5 passenger simulations.

NOTE: This generates synthetic test demand for simulation validation and UI
integration; it does NOT represent real-world urban transit demand surveys.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import random
from typing import Any
import xml.etree.ElementTree as ET

from network_profiles import NetworkProfile
from sumo_live_worker import PREVIEW_INPUTS_DIR, SCENARIO_FILES, validate_passenger_route_xml


DEFAULT_PASSENGER_COUNT = 100
DEFAULT_PASSENGER_SEED = 42

LINE_STOPS: dict[str, tuple[str, ...]] = {
    "B1": ("BS01", "BS02", "BS03", "BS04", "BS05", "BS06", "BS07", "BS08", "BS09", "BS10"),
    "B2": ("BS11", "BS12", "BS03", "BS13", "BS14", "BS15", "BS16", "BS10", "BS17", "BS18"),
    "B3": ("BS19", "BS20", "BS21", "BS04", "BS22", "BS12", "BS09", "BS23"),
}

LINE_BUS_IDS: dict[str, str] = {
    "B1": "B1_1 B1_2",
    "B2": "B2_1 B2_2",
    "B3": "B3_1 B3_2",
}


def effective_passenger_profile(scenario: str, requested: str) -> str:
    """Single source of truth for the passenger profile of a scenario:
    the full-day Normal Day scenario (F3) always uses ``fullday_pax``;
    every other scenario keeps the requested profile (default ``flat``)."""
    return "fullday_pax" if scenario == "F3" else requested


def bus_ids_by_line_from_routes(bus_routes_xml: Path | None) -> dict[str, str]:
    """Derive per-line ride ``lines`` strings from an actual bus routes
    file (vehicle IDs grouped by B1_/B2_/B3_ prefix, in departure order).
    Falls back to the baseline ``LINE_BUS_IDS`` when no file is given or a
    line has no vehicles in the file."""
    if bus_routes_xml is None:
        return dict(LINE_BUS_IDS)
    root = ET.parse(bus_routes_xml).getroot()
    grouped: dict[str, list[tuple[float, str]]] = {line: [] for line in LINE_ORDER}
    for veh in root.iter("vehicle"):
        vid = str(veh.attrib.get("id", ""))
        for line in LINE_ORDER:
            if vid.startswith(line + "_"):
                try:
                    dep = float(veh.attrib.get("depart", 0.0))
                except (TypeError, ValueError):
                    dep = 0.0
                grouped[line].append((dep, vid))
                break
    out = dict(LINE_BUS_IDS)
    for line, items in grouped.items():
        if items:
            out[line] = " ".join(vid for _dep, vid in sorted(items))
    return out

# Proportional split matching P1 (40% B1, 40% B2, 20% B3) with departure windows (s)
LINE_WINDOWS: tuple[tuple[str, float, float, float], ...] = (
    ("B1", 0.40, 10.0, 560.0),
    ("B2", 0.40, 15.0, 560.0),
    ("B3", 0.20, 420.0, 740.0),
)


@dataclass(frozen=True)
class PassengerDemandConfig:
    """Explicit opt-in configuration for Level 5 synthetic passenger demand."""

    enabled: bool = False
    passenger_count: int = DEFAULT_PASSENGER_COUNT
    seed: int = DEFAULT_PASSENGER_SEED


def _allocate_line_counts(total: int) -> list[tuple[str, int, float, float]]:
    if total <= 0:
        raise ValueError(f"passenger_count must be positive, got {total}")
    raw = [(line, total * share, t_min, t_max) for line, share, t_min, t_max in LINE_WINDOWS]
    floors = [int(val) for _, val, _, _ in raw]
    remainder = total - sum(floors)
    order = sorted(range(len(raw)), key=lambda i: -(raw[i][1] - floors[i]))
    for idx in order[:remainder]:
        floors[idx] += 1
    return [(raw[i][0], floors[i], raw[i][2], raw[i][3]) for i in range(len(raw)) if floors[i] > 0]


def is_passenger_demand_compatible(
    profile: NetworkProfile,
    scenario: str,
    bus_routes_xml: Path | None = None,
) -> tuple[bool, str]:
    """Check whether the selected profile, scenario, and stops support synthetic demand."""
    if scenario not in SCENARIO_FILES:
        return False, f"Unsupported scenario {scenario!r}; expected one of {tuple(SCENARIO_FILES)}"
    if not profile.net_xml.is_file():
        return False, f"Network XML not found: {profile.net_xml}"
    if not profile.stops_xml.is_file():
        return False, f"Bus stops XML not found: {profile.stops_xml}"
    routes_path = bus_routes_xml or (PREVIEW_INPUTS_DIR / "bus_routes_e4j_p0.rou.xml")
    if not routes_path.is_file():
        return False, f"Bus routes XML not found: {routes_path}"

    try:
        stops_root = ET.parse(profile.stops_xml).getroot()
        stop_ids = {s.attrib["id"] for s in stops_root.findall("busStop") if "id" in s.attrib}
        required_stops = {sid for seq in LINE_STOPS.values() for sid in seq}
        missing_stops = sorted(required_stops - stop_ids)
        if missing_stops:
            return False, f"Profile {profile.profile_id!r} missing required bus stops: {missing_stops}"

        bus_root = ET.parse(routes_path).getroot()
        veh_ids = {v.attrib.get("id", "") for v in bus_root.findall("vehicle")}
        if bus_routes_xml is not None:
            # Custom bus file (e.g. full-day duty schedule): require at
            # least one vehicle per line prefix instead of baseline IDs.
            missing_lines = [
                line for line in LINE_ORDER if not any(v.startswith(line + "_") for v in veh_ids)
            ]
            if missing_lines:
                return False, f"Bus routes XML missing vehicles for lines: {missing_lines}"
        else:
            required_buses = {bid for bids in LINE_BUS_IDS.values() for bid in bids.split()}
            missing_buses = sorted(required_buses - veh_ids)
            if missing_buses:
                return False, f"Bus routes XML missing required buses: {missing_buses}"
    except ET.ParseError as exc:
        return False, f"Invalid XML during compatibility check: {exc}"

    return True, "Compatible"


def generate_passenger_route_xml(
    profile: NetworkProfile,
    *,
    output_path: Path,
    passenger_count: int = DEFAULT_PASSENGER_COUNT,
    seed: int = DEFAULT_PASSENGER_SEED,
    scenario: str = "S1",
    bus_routes_xml: Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Generate and validate deterministic synthetic passenger demand XML."""
    ok, reason = is_passenger_demand_compatible(profile, scenario, bus_routes_xml=bus_routes_xml)
    if not ok:
        raise ValueError(reason)

    allocations = _allocate_line_counts(int(passenger_count))

    net_root = ET.parse(profile.net_xml).getroot()
    edge_len: dict[str, float] = {}
    for edge in net_root.findall("edge"):
        if edge.attrib.get("function"):
            continue
        lane0 = edge.find("lane")
        if lane0 is not None and "length" in lane0.attrib:
            edge_len[edge.attrib["id"]] = float(lane0.attrib["length"])

    stops_root = ET.parse(profile.stops_xml).getroot()
    stop_info: dict[str, tuple[str, float, float]] = {}
    for bs in stops_root.findall("busStop"):
        lane_id = bs.attrib["lane"]
        edge_id = lane_id.rsplit("_", 1)[0]
        stop_info[bs.attrib["id"]] = (edge_id, float(bs.attrib["startPos"]), float(bs.attrib["endPos"]))

    rng = random.Random(int(seed))
    records: list[dict[str, object]] = []
    idx = 0
    for line, count, t_min, t_max in allocations:
        seq = LINE_STOPS[line]
        for k in range(count):
            idx += 1
            orig_i = k % (len(seq) - 1)
            span = rng.randint(1, min(4, len(seq) - 1 - orig_i))
            dest_i = orig_i + span
            orig_stop = seq[orig_i]
            dest_stop = seq[dest_i]
            depart_s = round(t_min + (t_max - t_min) * (k / max(1, count - 1)) + rng.uniform(-3.0, 3.0), 2)
            depart_s = max(1.0, depart_s)

            o_edge, o_start, _ = stop_info[orig_stop]
            d_edge, _, d_end = stop_info[dest_stop]
            if o_edge not in edge_len or d_edge not in edge_len:
                raise ValueError(f"Stop edge missing in network {profile.net_xml}: {o_edge} / {d_edge}")
            depart_pos = round(max(1.0, o_start - 18.0), 2)
            arrival_pos = round(min(edge_len[d_edge] - 2.0, d_end + 18.0), 2)

            records.append(
                {
                    "id": f"pax_{line}_{idx:03d}",
                    "line": line,
                    "bus_ids": LINE_BUS_IDS[line],
                    "depart": depart_s,
                    "orig_stop": orig_stop,
                    "dest_stop": dest_stop,
                    "o_edge": o_edge,
                    "d_edge": d_edge,
                    "depart_pos": depart_pos,
                    "arrival_pos": arrival_pos,
                }
            )

    records.sort(key=lambda r: (float(r["depart"]), str(r["id"])))

    lines_xml = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<routes xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xsi:noNamespaceSchemaLocation="http://sumo.dlr.de/xsd/routes_file.xsd">',
        f"    <!-- Synthetic Deterministic Passenger Demand (count={len(records)}, seed={int(seed)}, profile={profile.profile_id}) -->",
    ]
    for r in records:
        lines_xml.append(f'    <person id="{r["id"]}" depart="{r["depart"]:.2f}" departPos="{r["depart_pos"]:.2f}">')
        lines_xml.append(f'        <walk edges="{r["o_edge"]}" busStop="{r["orig_stop"]}"/>')
        lines_xml.append(f'        <ride busStop="{r["dest_stop"]}" lines="{r["bus_ids"]}"/>')
        lines_xml.append(f'        <walk edges="{r["d_edge"]}" arrivalPos="{r["arrival_pos"]:.2f}"/>')
        lines_xml.append("    </person>")
    lines_xml.append("</routes>")

    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines_xml) + "\n", encoding="utf-8")
    validate_passenger_route_xml(out_path)

    covered_stops = sorted({str(r["orig_stop"]) for r in records} | {str(r["dest_stop"]) for r in records})
    meta: dict[str, Any] = {
        "seed": int(seed),
        "profile_id": profile.profile_id,
        "scenario": scenario,
        "total_passengers": len(records),
        "by_line": {l: sum(1 for r in records if r["line"] == l) for l in ("B1", "B2", "B3")},
        "covered_stops_count": len(covered_stops),
        "covered_stops": covered_stops,
        "min_depart_s": min(float(r["depart"]) for r in records),
        "max_depart_s": max(float(r["depart"]) for r in records),
        "demand_xml": str(out_path),
    }
    return out_path, meta


# ── Continuous demand (P2.5.29, hardened P2.5.28B specification) ────────────
#
# Replaces the fixed-count batch above for new runs: per-(line, origin)
# Poisson arrivals over a configurable window. Library callers retain the
# conservative per-origin service cutoff by default; the live workspace can
# continue arrivals through the full demand window. Tracker, worker
# observation, dashboard, routes, stops and baselines are unchanged; the
# generated XML keeps the exact walk-ride-walk <person> shape above.

CONTINUOUS_DEMAND_MODE = "continuous_v1"
LINE_ORDER = ("B1", "B2", "B3")
_TWO_PEAKS_ANCHORS = ((0.0, 1.0), (0.30, 1.8), (0.55, 0.7), (0.80, 1.6), (1.0, 1.0))

# Full-day passenger profile (additive option; default remains "flat").
# Anchors are at clock-period midpoints over the 06:00-22:00 window
# (sim 225..6750 of 7200), piecewise-linear between them and flat beyond
# the first/last anchor. Values are normalized below so the profile's
# integral over u in [0, 1] is exactly 1.0 (expected total unchanged).
_FULLDAY_PAX_RAW = (
    (225 / 7200, 0.35), (1125 / 7200, 1.50), (2250 / 7200, 0.85),
    (3375 / 7200, 0.95), (4500 / 7200, 1.15), (5400 / 7200, 1.45),
    (6075 / 7200, 0.70), (6750 / 7200, 0.35),
)


def _fullday_pax_anchors() -> tuple[tuple[float, float], ...]:
    pts = [(0.0, _FULLDAY_PAX_RAW[0][1]), *_FULLDAY_PAX_RAW, (1.0, _FULLDAY_PAX_RAW[-1][1])]
    integral = sum((x1 - x0) * (y0 + y1) / 2 for (x0, y0), (x1, y1) in zip(pts, pts[1:]))
    scale = 1.0 / integral if integral > 0 else 1.0
    return tuple((x, y * scale) for x, y in _FULLDAY_PAX_RAW)


@dataclass(frozen=True)
class ContinuousDemandConfig:
    """Configuration for continuous passenger demand generation."""

    enabled: bool = True
    seed: int = 42
    demand_start_s: float = 0.0
    demand_end_s: float | None = None  # None → simulation end
    rates_per_min: dict[str, float] = field(
        default_factory=lambda: {"B1": 2.0, "B2": 2.0, "B3": 1.0}
    )
    profile: str = "flat"  # "flat" | "two_peaks" | "fullday_pax"
    respect_service_cutoffs: bool = True
    stop_weights: dict[str, tuple[float, ...]] | None = None  # per line, origins only
    walk_allowance_s: float = 60.0    # W
    estimation_margin_s: float = 60.0  # M
    estimate_factor_hi: float = 2.0   # κ_hi, reporting only — never cutoffs
    max_passengers: int | None = None


def _profile_multiplier(profile: str, u: float) -> float:
    if profile == "flat":
        return 1.0
    if profile == "fullday_pax":
        anchors = _fullday_pax_anchors()
        u = min(1.0, max(0.0, float(u)))
        if u <= anchors[0][0]:
            return anchors[0][1]
        if u >= anchors[-1][0]:
            return anchors[-1][1]
        for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
            if u <= x1:
                return y0 + (y1 - y0) * (u - x0) / (x1 - x0)
        return anchors[-1][1]
    if profile != "two_peaks":
        raise ValueError(f"Unknown demand profile {profile!r}; expected 'flat', 'two_peaks' or 'fullday_pax'")
    u = min(1.0, max(0.0, float(u)))
    for (x0, y0), (x1, y1) in zip(_TWO_PEAKS_ANCHORS, _TWO_PEAKS_ANCHORS[1:]):
        if u <= x1:
            if x1 == x0:
                return y1
            return y0 + (y1 - y0) * (u - x0) / (x1 - x0)
    return _TWO_PEAKS_ANCHORS[-1][1]


def _validate_continuous_config(
    config: ContinuousDemandConfig, simulation_end_s: float
) -> float:
    """Validate a continuous demand config; return the resolved demand end."""
    if isinstance(config.seed, bool) or not isinstance(config.seed, int):
        raise ValueError("demand seed must be an integer")
    if not 0 <= config.seed <= 2_147_483_647:
        raise ValueError(f"demand seed out of supported range [0, 2147483647]: {config.seed}")
    start = float(config.demand_start_s)
    end = float(simulation_end_s if config.demand_end_s is None else config.demand_end_s)
    if not (0.0 <= start < end <= float(simulation_end_s)):
        raise ValueError(
            f"demand window must satisfy 0 ≤ start < end ≤ simulation end: start={start}, end={end}, sim_end={simulation_end_s}"
        )
    if config.profile not in ("flat", "two_peaks", "fullday_pax"):
        raise ValueError(f"Unknown demand profile {config.profile!r}")
    if not isinstance(config.respect_service_cutoffs, bool):
        raise ValueError("respect_service_cutoffs must be a bool")
    rates = config.rates_per_min or {}
    for line in LINE_ORDER:
        rate = float(rates.get(line, 0.0))
        if not 0.0 <= rate <= 20.0:
            raise ValueError(f"arrival rate for {line} out of range [0, 20]/min: {rate}")
    if config.enabled and all(float(rates.get(line, 0.0)) <= 0.0 for line in LINE_ORDER):
        raise ValueError("continuous demand requires at least one positive line rate when enabled")
    for name, value in (
        ("walk_allowance_s", config.walk_allowance_s),
        ("estimation_margin_s", config.estimation_margin_s),
    ):
        if not 0.0 <= float(value) <= 600.0:
            raise ValueError(f"{name} out of range [0, 600]: {value}")
    if float(config.walk_allowance_s) + float(config.estimation_margin_s) > 900.0:
        raise ValueError("walk_allowance_s + estimation_margin_s must be ≤ 900")
    if not 1.0 <= float(config.estimate_factor_hi) <= 4.0:
        raise ValueError(f"estimate_factor_hi out of range [1, 4]: {config.estimate_factor_hi}")
    if config.max_passengers is not None and (
        isinstance(config.max_passengers, bool)
        or not isinstance(config.max_passengers, int)
        or config.max_passengers < 1
    ):
        raise ValueError(f"max_passengers must be a positive int or None: {config.max_passengers}")
    if config.stop_weights is not None:
        for line in LINE_ORDER:
            if line not in config.stop_weights:
                continue
            weights = config.stop_weights[line]
            expected = len(LINE_STOPS[line]) - 1
            if len(weights) != expected:
                raise ValueError(
                    f"stop_weights[{line}] must have {expected} entries (one per origin), got {len(weights)}"
                )
            if any(float(w) < 0.0 for w in weights) or sum(float(w) for w in weights) <= 0.0:
                raise ValueError(f"stop_weights[{line}] must be non-negative with positive sum")
    return end


def _load_route_service_data(
    profile: NetworkProfile, bus_routes_xml: Path | None
) -> tuple[dict[str, list[str]], dict[str, list[float]], float]:
    """Return (route edges, departures per route, bus maxSpeed) from static XML."""
    routes_path = bus_routes_xml or (PREVIEW_INPUTS_DIR / "bus_routes_e4j_p0.rou.xml")
    root = ET.parse(routes_path).getroot()
    route_edges: dict[str, list[str]] = {}
    for route in root.findall("route"):
        route_edges[str(route.attrib.get("id", ""))] = (route.attrib.get("edges") or "").split()
    departures: dict[str, list[float]] = {}
    vmax = 13.89
    for vtype in root.findall("vType"):
        if "maxSpeed" in vtype.attrib:
            vmax = float(vtype.attrib["maxSpeed"])
            break
    for vehicle in root.findall("vehicle"):
        route_id = str(vehicle.attrib.get("route", ""))
        departures.setdefault(route_id, []).append(float(vehicle.attrib.get("depart", "0")))
    for deps in departures.values():
        deps.sort()
    return route_edges, departures, vmax


def generate_continuous_passenger_route_xml(
    profile: NetworkProfile,
    *,
    output_path: Path,
    config: ContinuousDemandConfig,
    simulation_end_s: int,
    scenario: str = "S1",
    bus_routes_xml: Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Generate deterministic continuous demand XML, optionally under per-stop cutoffs.

    Implements the hardened P2.5.28B specification by default: independent
    per-(line, origin) Poisson streams, origin indices from the full
    unfiltered sequence, first-occurrence edge matching upgraded to
    route-order-aware selection, degenerate origins excluded with reasons,
    and cutoffs driven only by the free-flow lower bound (κ_low = 1.0).
    """
    ok, reason = is_passenger_demand_compatible(
        profile, scenario, bus_routes_xml=bus_routes_xml
    )
    if not ok:
        raise ValueError(reason)
    demand_end_s = _validate_continuous_config(config, float(simulation_end_s))
    demand_start_s = float(config.demand_start_s)
    buffer_s = float(config.walk_allowance_s) + float(config.estimation_margin_s)

    net_root = ET.parse(profile.net_xml).getroot()
    edge_len: dict[str, float] = {}
    for edge in net_root.findall("edge"):
        if edge.attrib.get("function"):
            continue
        lane0 = edge.find("lane")
        if lane0 is not None and "length" in lane0.attrib:
            edge_len[edge.attrib["id"]] = float(lane0.attrib["length"])
    stop_info: dict[str, tuple[str, float, float]] = {}
    for bs in ET.parse(profile.stops_xml).getroot().findall("busStop"):
        lane_id = bs.attrib["lane"]
        stop_info[bs.attrib["id"]] = (
            lane_id.rsplit("_", 1)[0],
            float(bs.attrib["startPos"]),
            float(bs.attrib["endPos"]),
        )
    route_edges, departures_by_route, vmax = _load_route_service_data(
        profile, bus_routes_xml
    )
    # Ride `lines` derive from the ACTIVE bus file when one is supplied
    # (e.g. the full-day duty schedule); baseline IDs otherwise.
    bus_ids_by_line = bus_ids_by_line_from_routes(bus_routes_xml)
    line_route_id = {"B1": "route_B1_RT", "B2": "route_B2_Loop", "B3": "route_B3_Loop"}

    def profile_mult(at_s: float) -> float:
        span = demand_end_s - demand_start_s
        u = 0.0 if span <= 0 else (at_s - demand_start_s) / span
        return _profile_multiplier(config.profile, u)

    records: list[dict[str, object]] = []
    origins_meta: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []

    for line_idx, line in enumerate(LINE_ORDER):
        seq = LINE_STOPS[line]
        edges = route_edges.get(line_route_id[line], [])
        cum = [0.0]
        for edge_id in edges:
            cum.append(cum[-1] + edge_len.get(edge_id, 0.0))
        deps = departures_by_route.get(line_route_id[line], [])
        weights = (
            config.stop_weights.get(line)
            if config.stop_weights is not None
            else None
        )
        weight_sum = (
            sum(float(w) for w in weights)
            if weights is not None
            else float(len(seq) - 1)
        )
        prev_edge_idx = -1
        line_counter = 0
        for origin_idx, sid in enumerate(seq[:-1]):
            if sid not in stop_info:
                excluded.append({"stop": sid, "line": line, "reason": "missing_stop_data"})
                continue
            o_edge, o_start, o_end = stop_info[sid]
            candidates = [
                i for i in range(prev_edge_idx + 1, len(edges)) if edges[i] == o_edge
            ]
            if not candidates:
                excluded.append(
                    {"stop": sid, "line": line, "reason": "edge_not_on_route_in_sequence_order"}
                )
                continue
            edge_idx = candidates[0]  # route-order-aware first valid occurrence
            prev_edge_idx = edge_idx
            if o_edge not in edge_len:
                excluded.append({"stop": sid, "line": line, "reason": "missing_edge_length"})
                continue
            dist = cum[edge_idx] + 0.5 * (o_start + o_end)
            if dist <= 0.0 or not deps:
                excluded.append(
                    {"stop": sid, "line": line, "reason": "degenerate_zero_distance"}
                )
                continue
            t_ff_last = max(deps) + dist / vmax
            t_safe = t_ff_last - buffer_s
            weight = float(weights[origin_idx]) if weights is not None else 1.0
            base_rate_per_min = float(config.rates_per_min.get(line, 0.0)) * (
                weight / weight_sum if weight_sum > 0 else 0.0
            )
            # Analytic expectation over 300 s slices (deterministic midpoint rule).
            service_horizon = min(t_safe, demand_end_s)
            horizon = service_horizon if config.respect_service_cutoffs else demand_end_s
            expected = 0.0
            cursor = demand_start_s
            while cursor < horizon:
                slice_end = min(cursor + 300.0, horizon)
                expected += (
                    base_rate_per_min
                    * profile_mult(0.5 * (cursor + slice_end))
                    * ((slice_end - cursor) / 60.0)
                )
                cursor = slice_end
            origin_meta: dict[str, Any] = {
                "line": line,
                "stop": sid,
                "dist_m": round(dist, 1),
                "t_ff_last_s": round(t_ff_last, 1),
                "t_est_last_s": round(max(deps) + float(config.estimate_factor_hi) * dist / vmax, 1),
                "t_safe_s": round(t_safe, 1),
                "expected": round(expected, 2),
                "generated": 0,
            }
            origins_meta.append(origin_meta)
            if base_rate_per_min <= 0.0 or (
                config.respect_service_cutoffs and t_safe <= demand_start_s
            ):
                if config.respect_service_cutoffs and t_safe <= demand_start_s:
                    excluded.append(
                        {"stop": sid, "line": line, "reason": "cutoff_not_after_demand_start"}
                    )
                continue
            stream = random.Random(
                int(config.seed) * 1_000_003 + line_idx * 10_007 + origin_idx
            )
            t = demand_start_s
            guard = 0
            while True:
                guard += 1
                if guard > 200_000:
                    raise ValueError(f"demand generation guard tripped at {line}/{sid}")
                rate_per_sec = base_rate_per_min * profile_mult(t) / 60.0
                if rate_per_sec <= 0.0:
                    t += 30.0
                    if t > (service_horizon if config.respect_service_cutoffs else demand_end_s):
                        break
                    continue
                t += stream.expovariate(rate_per_sec)
                depart_s = round(t, 2)
                if (
                    (config.respect_service_cutoffs and depart_s > t_safe)
                    or depart_s > demand_end_s
                ):
                    break
                span = stream.randint(1, min(4, len(seq) - 1 - origin_idx))
                dest_stop = seq[origin_idx + span]
                d_edge, _, d_end = stop_info[dest_stop]
                if d_edge not in edge_len:
                    raise ValueError(f"Destination stop edge missing in network: {dest_stop}")
                depart_pos = round(max(1.0, o_start - 18.0), 2)
                arrival_pos = round(min(edge_len[d_edge] - 2.0, d_end + 18.0), 2)
                line_counter += 1
                records.append(
                    {
                        "id": f"pax_{line}_{line_counter:04d}",
                        "line": line,
                        "bus_ids": bus_ids_by_line[line],
                        "depart": depart_s,
                        "orig_stop": sid,
                        "dest_stop": dest_stop,
                        "o_edge": o_edge,
                        "d_edge": d_edge,
                        "depart_pos": depart_pos,
                        "arrival_pos": arrival_pos,
                    }
                )
                origin_meta["generated"] = int(origin_meta["generated"]) + 1

    if not records and all(
        entry["stop"] not in {r["orig_stop"] for r in records} for entry in excluded
    ) and excluded:
        # No origin could generate: fail fast unless every origin was simply
        # rate-zero/cutoff-elapsed with valid estimates (recorded in origins_meta).
        if all(item["generated"] == 0 for item in origins_meta):
            raise ValueError(
                "continuous demand produced no passengers: all origins excluded or cut off "
                f"(excluded={excluded})"
            )

    records.sort(key=lambda r: (float(r["depart"]), str(r["id"])))
    truncated_from: int | None = None
    if config.max_passengers is not None and len(records) > config.max_passengers:
        truncated_from = len(records)
        records = records[: config.max_passengers]

    lines_xml = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<routes xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'xsi:noNamespaceSchemaLocation="http://sumo.dlr.de/xsd/routes_file.xsd">',
        f"    <!-- Synthetic Continuous Passenger Demand mode={CONTINUOUS_DEMAND_MODE} "
        f"count={len(records)} seed={int(config.seed)} profile={config.profile} "
        f"window=[{demand_start_s:.0f},{demand_end_s:.0f}] rates={config.rates_per_min} -->",
    ]
    for r in records:
        lines_xml.append(
            f'    <person id="{r["id"]}" depart="{float(r["depart"]):.2f}" departPos="{r["depart_pos"]:.2f}">'
        )
        lines_xml.append(
            f'        <walk edges="{r["o_edge"]}" busStop="{r["orig_stop"]}"/>'
        )
        lines_xml.append(
            f'        <ride busStop="{r["dest_stop"]}" lines="{r["bus_ids"]}"/>'
        )
        lines_xml.append(
            f'        <walk edges="{r["d_edge"]}" arrivalPos="{r["arrival_pos"]:.2f}"/>'
        )
        lines_xml.append("    </person>")
    lines_xml.append("</routes>")

    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines_xml) + "\n", encoding="utf-8")
    validate_passenger_route_xml(out_path)

    meta: dict[str, Any] = {
        "mode": CONTINUOUS_DEMAND_MODE,
        "seed": int(config.seed),
        "profile_id": profile.profile_id,
        "scenario": scenario,
        "total_passengers": len(records),
        "by_line": {
            line: sum(1 for r in records if r["line"] == line) for line in LINE_ORDER
        },
        "demand_start_s": demand_start_s,
        "demand_end_s": demand_end_s,
        "rates_per_min": {k: float(v) for k, v in config.rates_per_min.items()},
        "profile": config.profile,
        "respect_service_cutoffs": config.respect_service_cutoffs,
        "walk_allowance_s": float(config.walk_allowance_s),
        "estimation_margin_s": float(config.estimation_margin_s),
        "estimate_factor_hi": float(config.estimate_factor_hi),
        "max_passengers": config.max_passengers,
        "truncated_from": truncated_from,
        "covered_stops_count": len(
            {str(r["orig_stop"]) for r in records} | {str(r["dest_stop"]) for r in records}
        ),
        "min_depart_s": min((float(r["depart"]) for r in records), default=None),
        "max_depart_s": max((float(r["depart"]) for r in records), default=None),
        "origins": origins_meta,
        "excluded_origins": excluded,
        "demand_xml": str(out_path),
    }
    return out_path, meta
