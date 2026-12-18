"""Passenger-level statistics for a single TASK-1 simulation output."""

from __future__ import annotations

import math
from typing import Any

STATUSES = ("waiting", "unboarded", "boarded", "completed")
SIMULATION_HORIZON_MIN = 180.0


def _check_number(value: Any) -> None:
    """Require a finite int/float timestamp, rejecting booleans explicitly."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError("timestamp must be a number")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("timestamp must be finite")


def _avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _min(values: list[float]) -> float | None:
    return min(values) if values else None


def _max(values: list[float]) -> float | None:
    return max(values) if values else None


def _p95(sorted_times: list[float]) -> float | None:
    if not sorted_times:
        return None
    position = 0.95 * (len(sorted_times) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    fraction = position - lower
    return sorted_times[lower] + fraction * (
        sorted_times[upper] - sorted_times[lower]
    )


def _validate(passenger: dict[str, Any]) -> None:
    if not isinstance(passenger, dict):
        raise TypeError("passenger must be a dict")

    status = passenger.get("status")
    if status not in STATUSES:
        raise ValueError("invalid status")

    arrival = passenger.get("arrival_time_min")
    boarding = passenger.get("boarding_time_min")
    alighting = passenger.get("alighting_time_min")
    _check_number(arrival)

    if status in ("waiting", "unboarded"):
        if boarding is not None or alighting is not None:
            raise ValueError("boarding/alighting must be None")
        if not 0.0 <= arrival <= SIMULATION_HORIZON_MIN:
            raise ValueError("arrival out of range")
        return

    if status == "boarded":
        if boarding is None:
            raise ValueError("boarding time is required for boarded passengers")
        _check_number(boarding)
        if alighting is not None:
            raise ValueError("alighting must be None")
        if not 0.0 <= arrival <= boarding <= SIMULATION_HORIZON_MIN:
            raise ValueError("bad timestamp order")
        return

    if boarding is None or alighting is None:
        raise ValueError("boarding and alighting times are required for completed passengers")
    _check_number(boarding)
    _check_number(alighting)
    if not 0.0 <= arrival <= boarding <= alighting <= SIMULATION_HORIZON_MIN:
        raise ValueError("bad timestamp order")


def compute_statistics(simulation_output: dict[str, Any]) -> dict[str, float | int | None]:
    """Validate passenger records and return the 12 canonical TASK-3 KPIs.

    The input follows the TASK-1 ``SimulationOutput`` contract and is never
    mutated. Empty time-based metrics return ``None``; empty counts return 0.
    """
    if not isinstance(simulation_output, dict):
        raise TypeError("simulation_output must be a dict")
    if "passengers" not in simulation_output:
        raise ValueError("passengers is missing")
    passengers = simulation_output["passengers"]
    if not isinstance(passengers, list):
        raise TypeError("passengers must be a list")

    for passenger in passengers:
        _validate(passenger)

    waiting_times = [
        passenger["boarding_time_min"] - passenger["arrival_time_min"]
        for passenger in passengers
        if passenger["status"] in ("boarded", "completed")
    ]
    journey_times = sorted(
        passenger["alighting_time_min"] - passenger["arrival_time_min"]
        for passenger in passengers
        if passenger["status"] == "completed"
    )

    def count(*statuses: str) -> int:
        return sum(passenger["status"] in statuses for passenger in passengers)

    return {
        "avg_waiting_time_min": _avg(waiting_times),
        "avg_journey_time_min": _avg(journey_times),
        "min_waiting_time_min": _min(waiting_times),
        "max_waiting_time_min": _max(waiting_times),
        "min_journey_time_min": _min(journey_times),
        "max_journey_time_min": _max(journey_times),
        "p95_journey_time_min": _p95(journey_times),
        "arrived_passengers": len(passengers),
        "boarded_passengers": count("boarded", "completed"),
        "completed_passengers": count("completed"),
        "unboarded_passengers": count("unboarded"),
        "waiting_passengers": count("waiting"),
    }
