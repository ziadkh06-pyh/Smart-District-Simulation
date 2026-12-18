"""Stable, isolated configuration for the Level 5 demand scenarios."""

from __future__ import annotations

import hashlib
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

BASE_ROUTE_SCENARIO_ID = "F3"
DEFAULT_INCREASE_PERCENT = 50
MAX_INCREASE_PERCENT = 500
SIMULATION_END_S = 7200
BASE_PASSENGER_RATES_PER_MIN = {"B1": 2.0, "B2": 2.0, "B3": 1.0}

SCENARIOS = {
    "F3": {
        "label": "Normal Day — Full-Day Traffic & Transit",
        "description": "The accepted Normal Day baseline using the existing F3 city traffic, passenger demand, and bus service.",
        "demand_axis": "baseline",
    },
    "HIGH_PASSENGER_DEMAND": {
        "label": "High Passenger Demand",
        "description": "Increase passenger arrivals while keeping private-car demand and F3 routes at baseline.",
        "demand_axis": "passengers",
    },
    "HIGH_CAR_DEMAND": {
        "label": "High Car Demand",
        "description": "Increase private-car arrivals while keeping passenger demand and F3 routes at baseline.",
        "demand_axis": "cars",
    },
}


def _viewer_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"


def baseline_inputs() -> dict[str, Path]:
    """Resolve the accepted F3 and profile assets without importing SUMO/TraCI."""
    viewer = _viewer_dir()
    inputs = viewer.parent / "v5_visual_preview" / "inputs"
    return {
        "network": viewer.parent / "v5_b1_2_j2_prototype" / "smart_district_j2_proto.net.xml",
        "stops": inputs / "busStops.add.xml",
        "cars": inputs / "routes_F3_fullday.rou.xml",
        "buses": inputs / "bus_routes_fullday.rou.xml",
    }


def baseline_car_count() -> int:
    root = ET.parse(baseline_inputs()["cars"]).getroot()
    return sum(1 for node in root if node.tag in ("vehicle", "flow"))


def _asset_hashes() -> dict[str, str]:
    return {
        key: hashlib.sha256(path.read_bytes()).hexdigest()
        for key, path in baseline_inputs().items()
    }


def build_scenario_configuration(
    scenario_id: str,
    increase_percent: int = 0,
    *,
    profile_id: str = "j2_accepted_v5",
    end_s: int = SIMULATION_END_S,
) -> dict[str, Any]:
    """Build the effective scenario settings and a seed-independent fingerprint."""
    if scenario_id not in SCENARIOS:
        raise ValueError(f"Unknown Level 5 scenario {scenario_id!r}")
    if isinstance(increase_percent, bool) or not isinstance(increase_percent, int):
        raise ValueError("Demand increase must be an integer percentage")
    if scenario_id == "F3":
        increase_percent = 0
    elif not 1 <= increase_percent <= MAX_INCREASE_PERCENT:
        raise ValueError(f"Demand increase must be between 1 and {MAX_INCREASE_PERCENT}%")

    config: dict[str, Any] = {
        "scenario_id": scenario_id,
        "base_route_scenario_id": BASE_ROUTE_SCENARIO_ID,
        "profile_id": profile_id,
        "simulation_duration_s": int(end_s),
        "demand_axis": SCENARIOS[scenario_id]["demand_axis"],
        "increase_percent": increase_percent,
        "baseline_assets_sha256": _asset_hashes(),
        "passenger_demand": {
            "mode": "continuous_v1",
            "profile": "fullday_pax",
            "rates_per_min": dict(BASE_PASSENGER_RATES_PER_MIN),
        },
        "car_demand": {
            "source": "routes_F3_fullday.rou.xml",
            "baseline_vehicle_count": baseline_car_count(),
            "added_vehicle_count": 0,
        },
    }
    multiplier = 1.0 + increase_percent / 100.0
    if scenario_id == "HIGH_PASSENGER_DEMAND":
        config["passenger_demand"]["rates_per_min"] = {
            line: round(rate * multiplier, 6)
            for line, rate in BASE_PASSENGER_RATES_PER_MIN.items()
        }
    elif scenario_id == "HIGH_CAR_DEMAND":
        base_count = int(config["car_demand"]["baseline_vehicle_count"])
        added = int(math.floor(base_count * increase_percent / 100.0 + 0.5))
        config["car_demand"].update({
            "increase_percent": increase_percent,
            "added_vehicle_count": added,
            "effective_increase_percent": round(100.0 * added / base_count, 6) if base_count else None,
        })
    config["configuration_fingerprint"] = configuration_fingerprint(config)
    return config


def configuration_fingerprint(config: dict[str, Any]) -> str:
    """Fingerprint scenario design/settings while excluding realization seeds."""
    seed_fields = {"configuration_fingerprint", "random_seed", "seed", "passenger_seed", "car_seed"}

    def stable(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: stable(item) for key, item in value.items() if key not in seed_fields}
        if isinstance(value, (tuple, list)):
            return [stable(item) for item in value]
        return value

    payload = stable(config)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
