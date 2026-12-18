"""Unit and TASK-1 integration tests for TASK-3 passenger statistics."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import pytest

from analysis.passenger_statistics import compute_statistics

KEYS = {
    "avg_waiting_time_min",
    "avg_journey_time_min",
    "min_waiting_time_min",
    "max_waiting_time_min",
    "min_journey_time_min",
    "max_journey_time_min",
    "p95_journey_time_min",
    "arrived_passengers",
    "boarded_passengers",
    "completed_passengers",
    "unboarded_passengers",
    "waiting_passengers",
}


def completed(arrival: float, boarding: float, alighting: float) -> dict:
    return {
        "status": "completed",
        "arrival_time_min": arrival,
        "boarding_time_min": boarding,
        "alighting_time_min": alighting,
    }


def test_empty_passenger_list_returns_canonical_keys_and_empty_values():
    result = compute_statistics({"passengers": []})
    assert set(result) == KEYS
    assert result["avg_waiting_time_min"] is None
    assert result["avg_journey_time_min"] is None
    assert result["p95_journey_time_min"] is None
    assert result["arrived_passengers"] == 0


def test_all_waiting_passengers():
    passengers = [
        {
            "status": "waiting",
            "arrival_time_min": 5.0,
            "boarding_time_min": None,
            "alighting_time_min": None,
        }
        for _ in range(3)
    ]
    result = compute_statistics({"passengers": passengers})
    assert result["waiting_passengers"] == 3
    assert result["boarded_passengers"] == 0
    assert result["avg_waiting_time_min"] is None
    assert result["min_journey_time_min"] is None


def test_mixed_statuses_and_metrics():
    passengers = [
        completed(0, 2, 10),
        {
            "status": "boarded",
            "arrival_time_min": 1,
            "boarding_time_min": 5,
            "alighting_time_min": None,
        },
        {
            "status": "unboarded",
            "arrival_time_min": 3,
            "boarding_time_min": None,
            "alighting_time_min": None,
        },
        {
            "status": "waiting",
            "arrival_time_min": 4,
            "boarding_time_min": None,
            "alighting_time_min": None,
        },
    ]
    result = compute_statistics({"passengers": passengers})
    assert result["arrived_passengers"] == 4
    assert result["boarded_passengers"] == 2
    assert result["completed_passengers"] == 1
    assert result["unboarded_passengers"] == 1
    assert result["waiting_passengers"] == 1
    assert result["avg_waiting_time_min"] == 3.0
    assert result["min_waiting_time_min"] == 2
    assert result["max_waiting_time_min"] == 4
    assert result["avg_journey_time_min"] == 10


@pytest.mark.parametrize("count", [1, 2, 20, 21])
def test_p95_uses_linear_interpolation(count: int):
    passengers = [completed(0, 0, index + 1) for index in range(count)]
    result = compute_statistics({"passengers": passengers})
    times = list(range(1, count + 1))
    position = 0.95 * (count - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    expected = times[lower] + (position - lower) * (times[upper] - times[lower])
    assert result["p95_journey_time_min"] == pytest.approx(expected)


def test_invalid_status_is_rejected():
    with pytest.raises(ValueError, match="invalid status"):
        compute_statistics(
            {"passengers": [{"status": "unknown", "arrival_time_min": 1}]}
        )


@pytest.mark.parametrize(
    "passenger",
    [
        completed(5, 2, 10),
        completed(0, 2, 181),
        completed(-1, 2, 10),
        {"status": "waiting", "arrival_time_min": 1, "boarding_time_min": 2,
         "alighting_time_min": None},
        {"status": "boarded", "arrival_time_min": 1, "boarding_time_min": 2,
         "alighting_time_min": 3},
        {"status": "completed", "arrival_time_min": 1, "boarding_time_min": 2,
         "alighting_time_min": None},
    ],
)
def test_invalid_timestamp_order_range_or_nullability_is_rejected(passenger: dict):
    with pytest.raises(ValueError):
        compute_statistics({"passengers": [passenger]})


@pytest.mark.parametrize(
    "passenger",
    [
        completed(True, 2, 10),
        completed(0, False, 10),
        completed(0, 2, True),
        completed(0, math.nan, 10),
        completed(0, 2, math.inf),
    ],
)
def test_boolean_and_non_finite_timestamps_are_rejected(passenger: dict):
    with pytest.raises((TypeError, ValueError)):
        compute_statistics({"passengers": [passenger]})


def test_non_dict_passenger_is_rejected():
    with pytest.raises(TypeError, match="passenger must be a dict"):
        compute_statistics({"passengers": [None]})


def test_bad_top_level_inputs_are_rejected():
    with pytest.raises(TypeError):
        compute_statistics([])
    with pytest.raises(ValueError, match="passengers is missing"):
        compute_statistics({})
    with pytest.raises(TypeError, match="passengers must be a list"):
        compute_statistics({"passengers": "not a list"})


def test_input_is_not_mutated():
    data = {"passengers": [completed(0, 2, 10)]}
    before = copy.deepcopy(data)
    compute_statistics(data)
    assert data == before


def test_task1_simulation_output_integration():
    from simulation import run_simulation

    profile = Path(__file__).resolve().parents[1] / "data" / "assumption_profile"
    config = json.loads((profile / "baseline_config.json").read_text(encoding="utf-8"))
    route_data = json.loads((profile / "route_data.json").read_text(encoding="utf-8"))
    output = run_simulation(config, route_data, "S0", "task3-integration", 142)

    result = compute_statistics(output)
    assert set(result) == KEYS
    assert result["arrived_passengers"] == len(output["passengers"])
    assert result["completed_passengers"] == sum(
        passenger["status"] == "completed" for passenger in output["passengers"]
    )
