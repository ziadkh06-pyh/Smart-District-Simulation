
from __future__ import annotations

import math
from statistics import fmean, pstdev
from typing import Any


def _require_number(value: Any, name: str) -> float:
    """Validate a finite numeric value, rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a numeric value.")

    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite.")

    return float(value)


def _require_list(data: dict, key: str) -> list:
    """Validate and return a required list from the simulation output."""
    if key not in data:
        raise ValueError(f"Missing required key: {key}")

    if not isinstance(data[key], list):
        raise TypeError(f"{key} must be a list.")

    return data[key]


def compute_full_metrics(simulation_output: dict) -> dict:
    """
    Compute the 17 passenger and operational metrics.

    Args:
        simulation_output: Canonical SimulationOutput dictionary.

    Returns:
        Dictionary containing exactly 17 metrics.

    Raises:
        TypeError: If input types are invalid.
        ValueError: If required data or values are invalid.
    """
    if not isinstance(simulation_output, dict):
        raise TypeError("simulation_output must be a dictionary.")

    # TASK-3 dependency
    from analysis.passenger_statistics import compute_statistics

    # Calculate the original 12 passenger KPIs
    metrics = compute_statistics(simulation_output)

    passengers = _require_list(simulation_output, "passengers")
    events = _require_list(simulation_output, "events")
    queues = _require_list(simulation_output, "queues")
    traversals = _require_list(
        simulation_output, "segment_traversals"
    )

    # 13. Average In-Vehicle Time
    in_vehicle_times = []

    for passenger in passengers:
        if not isinstance(passenger, dict):
            raise TypeError("Passenger records must be dictionaries.")

        if passenger.get("status") == "completed":
            boarding = _require_number(
                passenger.get("boarding_time_min"),
                "boarding_time_min"
            )
            alighting = _require_number(
                passenger.get("alighting_time_min"),
                "alighting_time_min"
            )

            if alighting < boarding:
                raise ValueError("Invalid passenger timestamps.")

            in_vehicle_times.append(alighting - boarding)

    metrics["avg_in_vehicle_time_min"] = (
        fmean(in_vehicle_times) if in_vehicle_times else None
    )

    # 14. Average Bus Delay
    delays = []

    for traversal in traversals:
        if not isinstance(traversal, dict):
            raise TypeError("Traversal records must be dictionaries.")

        total = _require_number(
            traversal.get("total_time_min"),
            "total_time_min"
        )
        scheduled = _require_number(
            traversal.get("scheduled_time_min"),
            "scheduled_time_min"
        )

        delays.append(total - scheduled)

    metrics["avg_bus_delay_min"] = (
        fmean(delays) if delays else None
    )

    # Select bus departure events
    departures = []

    for event in events:
        if not isinstance(event, dict):
            raise TypeError("Event records must be dictionaries.")

        if event.get("event_type") == "bus_departure":
            departures.append(event)

    # 15. Headway Coefficient of Variation
    outbound_departures = []

    for event in departures:
        if (
            event.get("stop_id") == "ST01"
            and event.get("direction") == "outbound"
        ):
            time = _require_number(
                event.get("time_min"), "time_min"
            )
            outbound_departures.append(time)

    outbound_departures.sort()

    headway_cv = None

    if len(outbound_departures) >= 3:
        gaps = [
            outbound_departures[i] - outbound_departures[i - 1]
            for i in range(1, len(outbound_departures))
        ]

        mean_gap = fmean(gaps)

        if mean_gap > 0:
            headway_cv = pstdev(gaps) / mean_gap

    metrics["headway_cv"] = headway_cv

    # 16. Average Load Factor
    load_factors = []

    for event in departures:
        capacity = event.get("capacity")
        passenger_count = event.get("passenger_count")

        if (
            isinstance(capacity, bool)
            or not isinstance(capacity, int)
            or isinstance(passenger_count, bool)
            or not isinstance(passenger_count, int)
        ):
            raise ValueError(
                "Invalid or missing passenger_count/capacity."
            )

        if capacity <= 0:
            raise ValueError("Bus capacity must be positive.")

        if passenger_count < 0 or passenger_count > capacity:
            raise ValueError("Invalid passenger count.")

        load_factors.append(passenger_count / capacity)

    metrics["load_factor"] = (
        fmean(load_factors) if load_factors else None
    )

    # 17. Average Passenger Queue
    queue_counts = []

    for queue in queues:
        if not isinstance(queue, dict):
            raise TypeError("Queue records must be dictionaries.")

        count = _require_number(
            queue.get("total_queue_count"),
            "total_queue_count"
        )

        if count < 0 or not count.is_integer():
            raise ValueError("Invalid total_queue_count.")

        queue_counts.append(count)

    metrics["avg_passenger_queue"] = (
        fmean(queue_counts) if queue_counts else None
    )

    return metrics


def compare_to_baseline(
    scenario_metrics: dict,
    baseline_metrics: dict
) -> dict:
    """
    Compare scenario metrics against baseline metrics.

    Args:
        scenario_metrics: Metrics produced by a scenario.
        baseline_metrics: Metrics produced by S0.

    Returns:
        Dictionary containing delta and percentage change per metric.

    Raises:
        TypeError: If dictionaries or numeric values are invalid.
        ValueError: If metric keys are missing.
    """
    if not isinstance(scenario_metrics, dict):
        raise TypeError("scenario_metrics must be a dictionary.")

    if not isinstance(baseline_metrics, dict):
        raise TypeError("baseline_metrics must be a dictionary.")

    if scenario_metrics.keys() != baseline_metrics.keys():
        raise ValueError("Scenario and baseline metric keys must match.")

    comparisons = {}

    for key in scenario_metrics:
        scenario_value = scenario_metrics[key]
        baseline_value = baseline_metrics[key]

        if scenario_value is None or baseline_value is None:
            comparisons[key] = {
                "delta": None,
                "pct_change": None
            }
            continue

        scenario_value = _require_number(scenario_value, key)
        baseline_value = _require_number(baseline_value, key)

        delta = scenario_value - baseline_value

        pct_change = (
            (delta / baseline_value) * 100.0
            if baseline_value != 0
            else None
        )

        comparisons[key] = {
            "delta": delta,
            "pct_change": pct_change
        }

    return comparisons
