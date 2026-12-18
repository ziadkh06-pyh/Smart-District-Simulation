from __future__ import annotations

import copy
import math
from statistics import fmean, stdev
from typing import Any

from models import (
    apply_scenario_deltas,
    _extract_single_delta,
    _validate_s5_policy,
    _validate_wrapper_and_extract_table,
    _values_identical,
)


SCENARIO_IDS = ("S0", "S1", "S2", "S3", "S4", "S5")
S5_MERGE_ORDER = ("S1", "S2", "S3", "S4")


def _validate_inputs(
    baseline_config: dict,
    route_data: dict,
    scenario_deltas: dict,
    num_repeats: int,
    base_seed: int,
) -> None:
    """Validate public API inputs, wrapper contract, and S5 conflict rule."""

    for name, value in (
        ("baseline_config", baseline_config),
        ("route_data", route_data),
        ("scenario_deltas", scenario_deltas),
    ):
        if not isinstance(value, dict):
            raise TypeError(f"{name} must be a dictionary.")

    if isinstance(num_repeats, bool) or not isinstance(num_repeats, int):
        raise TypeError("num_repeats must be an integer.")

    if num_repeats <= 0:
        raise ValueError("num_repeats must be positive.")

    if isinstance(base_seed, bool) or not isinstance(base_seed, int):
        raise TypeError("base_seed must be an integer.")

    table, is_wrapped = _validate_wrapper_and_extract_table(scenario_deltas)
    for scenario_id in ("S1", "S2", "S3", "S4"):
        if scenario_id in table:
            _extract_single_delta(table, scenario_id, is_wrapped=is_wrapped)
    _validate_s5_policy(scenario_deltas, table, is_wrapped=is_wrapped)


def _normalize_scenario_deltas(scenario_deltas: dict) -> dict:
    """Validate wrapper contract and extract S1-S4 override dicts."""
    table, is_wrapped = _validate_wrapper_and_extract_table(scenario_deltas)
    normalized = {}
    for scenario_id in ("S1", "S2", "S3", "S4"):
        if scenario_id in table:
            normalized[scenario_id] = copy.deepcopy(
                _extract_single_delta(table, scenario_id, is_wrapped=is_wrapped)
            )
        else:
            normalized[scenario_id] = {}
    return normalized


def _split_overrides(overrides: dict) -> tuple[dict, dict]:
    """Separate scenario overrides for the config and route data inputs."""
    if "config" in overrides or "route_data" in overrides:
        config_overrides = overrides.get("config", {})
        route_overrides = overrides.get("route_data", {})
        if not isinstance(config_overrides, dict) or not isinstance(route_overrides, dict):
            raise TypeError("config and route_data scenario overrides must be dictionaries.")
        return config_overrides, route_overrides
    # Preserve the original TASK-4 interface where deltas are config-only.
    return overrides, {}


def _apply_overrides(
    config: dict,
    overrides: dict,
) -> dict:
    """Apply nested overrides to a copied configuration."""

    result = copy.deepcopy(config)

    for key, value in overrides.items():
        if (
            key in result
            and isinstance(result[key], dict)
            and isinstance(value, dict)
        ):
            result[key] = _apply_overrides(result[key], value)
        else:
            result[key] = copy.deepcopy(value)

    return result


def _merge_s5_overrides(
    scenario_deltas: dict,
) -> dict:
    """
    Combine S1-S4 overrides in the required order.

    Identical leaf overrides are deduplicated.
    Conflicting leaf overrides raise ValueError.
    """

    merged = {}

    def merge(target: dict, incoming: dict, path: str = "") -> None:
        for key, value in incoming.items():
            current_path = f"{path}.{key}" if path else key

            if key not in target:
                target[key] = copy.deepcopy(value)
                continue

            existing = target[key]

            if isinstance(existing, dict) and isinstance(value, dict):
                merge(existing, value, current_path)

            elif _values_identical(existing, value):
                continue

            else:
                raise ValueError(
                    f"Conflicting S5 override at '{current_path}'."
                )

    for scenario_id in S5_MERGE_ORDER:
        delta = scenario_deltas.get(scenario_id, {})
        merge(merged, delta)

    return merged


def _summarize_runs(runs: list[dict]) -> dict:
    """Calculate per-metric statistics across simulation repetitions."""

    if not runs:
        return {}

    metric_keys = set(runs[0]["metrics"])

    for run in runs:
        if set(run["metrics"]) != metric_keys:
            raise ValueError("Metric keys differ between simulation runs.")

    summary = {}

    for metric in sorted(metric_keys):
        values = []

        for run in runs:
            value = run["metrics"][metric]

            if value is None:
                continue

            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"Invalid metric value: {metric}")

            if not math.isfinite(value):
                raise ValueError(f"Non-finite metric value: {metric}")

            values.append(float(value))

        count = len(values)

        if count == 0:
            mean_value = None
            std_value = None
            min_value = None
            max_value = None

        else:
            mean_value = fmean(values)
            min_value = min(values)
            max_value = max(values)

            if count >= 2:
                std_value = stdev(values)
            else:
                std_value = 0.0

        summary[metric] = {
            "mean": mean_value,
            "std": std_value,
            "min": min_value,
            "max": max_value,
            "count": count,
        }

    return summary


def run_scenarios(
    baseline_config: dict,
    route_data: dict,
    scenario_deltas: dict,
    num_repeats: int = 10,
    base_seed: int = 142,
) -> dict:
    """
    Execute scenarios S0-S5 and summarize their performance.

    Args:
        baseline_config: Original simulation configuration.
        route_data: Canonical route configuration.
        scenario_deltas: Scenario parameters in canonical wrapped or legacy direct format.
        num_repeats: Number of repetitions per scenario.
        base_seed: First random seed.

    Returns:
        Dictionary containing scenario runs, summaries,
        and baseline comparisons.

    Raises:
        TypeError: If input types are invalid.
        ValueError: If parameters, wrapper format, or S5 rule/overrides are invalid.
    """

    _validate_inputs(
        baseline_config,
        route_data,
        scenario_deltas,
        num_repeats,
        base_seed,
    )

    # Preserve caller-owned inputs and resolve scenarios via the canonical
    # models.apply_scenario_deltas contract so all runner paths behave identically.
    base_config = copy.deepcopy(baseline_config)
    base_route = copy.deepcopy(route_data)
    deltas_copy = copy.deepcopy(scenario_deltas)

    scenario_inputs = {
        scenario_id: apply_scenario_deltas(
            base_config, base_route, deltas_copy, scenario_id
        )
        for scenario_id in SCENARIO_IDS
    }

    # Import execution dependencies only after all scenario inputs and S5 rules validate.
    from simulation.engine import run_simulation
    from analysis.metrics import (
        compute_full_metrics,
        compare_to_baseline,
    )

    results = {
        "scenarios": {},
        "comparisons": {},
    }

    # Execute each scenario.
    for scenario_id in SCENARIO_IDS:
        scenario_runs = []

        for repeat_index in range(num_repeats):
            random_seed = base_seed + repeat_index

            run_id = f"{scenario_id}_rep_{repeat_index:02d}"

            scenario_config, scenario_route = scenario_inputs[scenario_id]
            output = run_simulation(
                config=copy.deepcopy(scenario_config),
                route_data=copy.deepcopy(scenario_route),
                scenario_id=scenario_id,
                run_id=run_id,
                random_seed=random_seed,
            )

            metrics = compute_full_metrics(output)

            scenario_runs.append({
                "scenario_id": scenario_id,
                "run_id": run_id,
                "random_seed": random_seed,
                "simulation_output": output,
                "metrics": metrics,
            })

        results["scenarios"][scenario_id] = {
            "runs": scenario_runs,
            "summary": _summarize_runs(scenario_runs),
        }

    # Compare S1-S5 against S0.
    baseline_summary = results["scenarios"]["S0"]["summary"]

    baseline_means = {
        key: value["mean"]
        for key, value in baseline_summary.items()
    }

    for scenario_id in ("S1", "S2", "S3", "S4", "S5"):
        scenario_summary = results["scenarios"][scenario_id]["summary"]

        scenario_means = {
            key: value["mean"]
            for key, value in scenario_summary.items()
        }

        results["comparisons"][scenario_id] = compare_to_baseline(
            scenario_means,
            baseline_means,
        )

    return results
