"""Full-day dynamic demand generation for the Qt Level 5 demand scenarios.

Car side: fixed-count inverse-CDF sampling from the approved smooth
piecewise-linear daily profile. Totals are exact by construction
(S1=505, S2=1010, S3=1515, S4=2020) and OD route templates are reused
from the existing scenario files unchanged.

Passenger side: the approved independently-varying profile lives in
``sumo_passenger_demand`` as profile ``"fullday_pax"`` (normalized to
integral 1.0 over the window). This module only adds accounting-rate
helpers over the existing tracker fields; conservation logic in the
tracker is untouched.

The High Car Demand production path writes generated additions to a
run-specific file; the accepted F3 route asset remains read-only.
"""

from __future__ import annotations

import math
import random
import copy
import hashlib
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

# Clock periods (sim-seconds; 450 sim-s = 1 clock-hour) and car multipliers.
CAR_PERIODS = (
    ("06-07", 0, 450, 0.35),
    ("07-10", 450, 1800, 1.00),
    ("10-12", 1800, 2700, 0.75),
    ("12-15", 2700, 4050, 0.70),
    ("15-17", 4050, 4950, 0.90),
    ("17-19", 4950, 5850, 1.00),
    ("19-20", 5850, 6300, 0.55),
    ("20-22", 6300, 7200, 0.30),
)
SCENARIO_TOTALS = {"S1": 505, "S2": 1010, "S3": 1515, "S4": 2020}
SIM_END_S = 7200.0


def _anchors() -> tuple[tuple[float, float], ...]:
    """(sim-second, multiplier) anchors at period midpoints."""
    return tuple(((a + b) / 2.0, m) for _n, a, b, m in CAR_PERIODS)


def _multiplier_at(t: float, anchors: tuple[tuple[float, float], ...]) -> float:
    if t <= anchors[0][0]:
        return anchors[0][1]
    if t >= anchors[-1][0]:
        return anchors[-1][1]
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:]):
        if t <= x1:
            return y0 + (y1 - y0) * (t - x0) / (x1 - x0)
    return anchors[-1][1]


def _breakpoints(anchors: tuple[tuple[float, float], ...]) -> list[tuple[float, float]]:
    return [(0.0, anchors[0][1]), *anchors, (SIM_END_S, anchors[-1][1])]


def profile_integral() -> float:
    """Exact integral of the car multiplier over [0, 7200] (trapezoids)."""
    pts = _breakpoints(_anchors())
    return sum((x1 - x0) * (y0 + y1) / 2 for (x0, y0), (x1, y1) in zip(pts, pts[1:]))


def _invert_cdf(u: float, total: float, pts: list[tuple[float, float]]) -> float:
    """Map a uniform quantile to a sim-second via the piecewise-linear
    density (trapezoid CDF, inverted segment-wise)."""
    target = u * total
    acc = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        seg = (x1 - x0) * (y0 + y1) / 2
        if acc + seg >= target:
            d = target - acc
            # Solve (y0 + slope*s/2)*s = d for s in [0, x1-x0] (quadratic).
            width = x1 - x0
            slope = (y1 - y0) / width if width else 0.0
            if abs(slope) < 1e-12:
                s = d / y0 if y0 > 0 else 0.0
            else:
                s = (-y0 + math.sqrt(y0 * y0 + 2 * slope * d)) / slope
            return min(x1, max(x0, x0 + s))
        acc += seg
    return SIM_END_S


def sample_departure_times(count: int, seed: int) -> list[float]:
    """Deterministic fixed-count departure times from the daily profile."""
    anchors = _anchors()
    pts = _breakpoints(anchors)
    total = profile_integral()
    rng = random.Random(int(seed))
    uniforms = sorted(rng.random() for _ in range(count))
    return [round(_invert_cdf(u, total, pts), 2) for u in uniforms]


def load_od_templates(template_xml: Path) -> list[str]:
    """Existing valid OD route edge-strings from a baseline scenario file."""
    root = ET.parse(template_xml).getroot()
    templates: list[str] = []
    for veh in root.iter("vehicle"):
        route = veh.find("route")
        if route is not None and route.attrib.get("edges"):
            templates.append(route.attrib["edges"])
    return templates


def generate_incremental_car_demand_from_baseline(
    baseline_xml: Path,
    output_xml: Path,
    *,
    increase_percent: int,
    seed: int,
) -> dict:
    """Write only additional trips sampled from an existing baseline file.

    The baseline file is read-only and remains a separate SUMO route input.
    Added trip count is rounded to the nearest whole vehicle; each new vehicle
    reuses a sampled F3 vehicle's full route and departure time distribution.
    """
    if isinstance(increase_percent, bool) or not isinstance(increase_percent, int):
        raise ValueError("increase_percent must be an integer")
    if not 1 <= increase_percent <= 500:
        raise ValueError("increase_percent must be in [1, 500]")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a non-negative integer")

    source = Path(baseline_xml)
    source_bytes = source.read_bytes()
    root = ET.fromstring(source_bytes)
    baseline_vehicles = [node for node in root if node.tag == "vehicle"]
    if not baseline_vehicles:
        raise ValueError(f"Baseline route file contains no explicit vehicles: {source}")
    added_count = int(math.floor(len(baseline_vehicles) * increase_percent / 100.0 + 0.5))
    rng = random.Random(seed)
    additions = ET.Element("routes")
    for index in range(added_count):
        source_vehicle = rng.choice(baseline_vehicles)
        vehicle = copy.deepcopy(source_vehicle)
        source_id = str(source_vehicle.attrib.get("id", f"trip{index}"))
        vehicle.set("id", f"HC{index:06d}_{source_id}")
        additions.append(vehicle)

    # SUMO expects route entries to be ordered by departure time.
    # Python's sort is stable, so vehicles with equal departure times retain
    # their sampled relative order.
    additions[:] = sorted(
        list(additions),
        key=lambda vehicle: float(vehicle.attrib["depart"]),
    )

    target = Path(output_xml)
    target.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(additions).write(target, encoding="utf-8", xml_declaration=True)
    return {
        "source_file": str(source),
        "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "output_file": str(target),
        "baseline_vehicle_count": len(baseline_vehicles),
        "requested_increase_percent": increase_percent,
        "added_vehicle_count": added_count,
        "effective_increase_percent": round(100.0 * added_count / len(baseline_vehicles), 6),
        "seed": seed,
        "trip_sampling": "with replacement from baseline F3 routes and departure times",
    }


def generate_fullday_car_routes(
    scenario_id: str,
    template_xml: Path,
    out_path: Path,
    *,
    seed: int = 42,
) -> dict:
    """Generate one full-day car route file with the exact scenario total.

    OD templates are shuffled with the same seeded RNG and assigned in
    order, so departure time and OD remain independent. Returns metadata
    including the seed and per-period expected counts.
    """
    if scenario_id not in SCENARIO_TOTALS:
        raise ValueError(f"Unknown scenario {scenario_id!r}")
    count = SCENARIO_TOTALS[scenario_id]
    templates = load_od_templates(template_xml)
    if not templates:
        raise ValueError(f"no OD route templates in {template_xml}")
    times = sample_departure_times(count, seed)
    rng = random.Random(int(seed) + 7)
    assigned = [templates[rng.randrange(len(templates))] for _ in range(count)]
    order = sorted(range(count), key=lambda i: times[i])

    routes = ET.Element("routes")
    ET.SubElement(routes, "vType", {
        "id": "private_car", "length": "4.50", "minGap": "2.50",
        "speedFactor": "normc(1.00,0.08,0.85,1.10)", "vClass": "passenger",
        "width": "1.80", "color": "59,130,245", "lcStrategic": "1.0",
        "lcCooperative": "0.8", "lcSpeedGain": "1.0", "lcKeepRight": "0.8",
        "accel": "2.6", "decel": "4.5", "emergencyDecel": "7.5",
        "sigma": "0.5", "tau": "1.1",
    })
    for n, idx in enumerate(order):
        veh = ET.SubElement(routes, "vehicle", {
            "id": f"{scenario_id}_FD_{n:04d}", "type": "private_car",
            "depart": f"{times[idx]:.2f}", "departLane": "best",
            "departPos": "random_free", "departSpeed": "max",
        })
        ET.SubElement(veh, "route", {"edges": assigned[idx]})
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(routes)
    tree.write(out_path, encoding="utf-8", xml_declaration=True)

    per_period: dict[str, int] = {}
    for name, a, b, _m in CAR_PERIODS:
        per_period[name] = sum(1 for t in times if a <= t < b)
    return {
        "scenario": scenario_id,
        "count": count,
        "seed": int(seed),
        "profile_integral_sim_s": round(profile_integral(), 1),
        "per_period": per_period,
        "template_xml": str(template_xml),
        "output_xml": str(out_path),
    }


@dataclass(frozen=True)
class PassengerAccounting:
    departed: int
    completed: int
    failed_removed: int
    still_walking: int
    still_waiting: int
    still_onboard: int

    @property
    def outstanding(self) -> int:
        """Not completed and not failed at simulation end (walking+waiting+onboard)."""
        return self.still_walking + self.still_waiting + self.still_onboard

    @property
    def completion_rate(self) -> float:
        return self.completed / self.departed if self.departed else 0.0

    @property
    def service_failure_rate(self) -> float:
        """Failed/removed divided by departed passengers."""
        return self.failed_removed / self.departed if self.departed else 0.0

    @property
    def uncompleted_at_22_rate(self) -> float:
        """Everyone who has not reached their destination by sim end:
        walking + waiting + onboard + failed, divided by departed."""
        return (self.outstanding + self.failed_removed) / self.departed if self.departed else 0.0

    @property
    def unserved_at_end_rate(self) -> float:
        """Still waiting at a stop (never picked up) plus failed, over departed.
        Onboard/walking passengers are outstanding, not unserved."""
        return (self.still_waiting + self.failed_removed) / self.departed if self.departed else 0.0


def passenger_accounting_from_tracker(snap_final: object) -> PassengerAccounting:
    """Build accounting from a tracker snapshot/final-summary object without
    altering conservation logic (field names per sumo_passenger_tracker)."""
    def _get(obj: object, *names: str) -> int:
        for name in names:
            v = getattr(obj, name, None)
            if v is not None:
                return int(v)
        return 0

    departed = _get(snap_final, "departed_total")
    waiting = _get(snap_final, "still_waiting_at_end", "waiting_pax")
    onboard = _get(snap_final, "still_onboard_at_end", "onboard_pax")
    walking = _get(snap_final, "walking_pax")
    completed = _get(snap_final, "completed_total")
    failed = _get(snap_final, "failed_removed_total")
    # If walking is not separately reported, derive it from conservation.
    if walking == 0 and departed:
        residual = departed - completed - failed - waiting - onboard
        walking = max(0, residual)
    return PassengerAccounting(
        departed=departed, completed=completed, failed_removed=failed,
        still_walking=walking, still_waiting=waiting, still_onboard=onboard,
    )
