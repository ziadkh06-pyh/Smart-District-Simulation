import csv
import json
from pathlib import Path
from typing import Any


def _read_json(file_path: Path) -> dict:
    """Read a JSON file."""
    if not file_path.exists():
        raise FileNotFoundError(f"Required file not found: {file_path.name}")

    with file_path.open("r", encoding="utf-8") as file:
        return json.load(file)


def _convert_value(value: str) -> Any:
    """Convert CSV values to numbers when possible."""
    if value == "":
        return None

    try:
        number = float(value)
        if number.is_integer():
            return int(number)
        return number
    except ValueError:
        return value


def _read_csv(file_path: Path) -> list[dict]:
    """Read a CSV file and convert numeric values."""
    if not file_path.exists():
        raise FileNotFoundError(f"Required file not found: {file_path.name}")

    with file_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        return [
            {
                key: _convert_value(value)
                for key, value in row.items()
            }
            for row in reader
        ]


def load_legacy_bundle(output_dir: str) -> dict[str, Any]:
    """Load the Levels 1-3 simulation export bundle.

    Required files:
    simulation_output.json
    metrics_summary.json
    passengers.csv
    positions.csv
    queues.csv
    segment_traversals.csv
    """
    folder = Path(output_dir)

    simulation_output = _read_json(
        folder / "simulation_output.json"
    )

    metrics = _read_json(
        folder / "metrics_summary.json"
    )

    passengers = _read_csv(folder / "passengers.csv")
    positions = _read_csv(folder / "positions.csv")
    queues = _read_csv(folder / "queues.csv")
    segment_traversals = _read_csv(
        folder / "segment_traversals.csv"
    )

    return {
        "level_mode": "legacy",
        "simulation_output": simulation_output,
        "metrics": metrics,
        "passengers": passengers,
        "positions": positions,
        "queues": queues,
        "segment_traversals": segment_traversals,
    }


def load_level4_bundle(output_dir: str) -> dict[str, Any]:
    """
    Load the independent Level 4 export bundle.

    Required files:
    level4_simulation_output.json
    level4_metrics_summary.json
    level4_routes_stops.csv
    level4_trips.csv
    level4_headways.csv
    level4_signal_phases.csv
    """
    folder = Path(output_dir)

    simulation_output = _read_json(
        folder / "level4_simulation_output.json"
    )

    metrics = _read_json(
        folder / "level4_metrics_summary.json"
    )

    routes_stops = _read_csv(
        folder / "level4_routes_stops.csv"
    )

    trips = _read_csv(
        folder / "level4_trips.csv"
    )

    headways = _read_csv(
        folder / "level4_headways.csv"
    )

    signal_phases = _read_csv(
        folder / "level4_signal_phases.csv"
    )

    return {
        "level_mode": "level4",
        "simulation_output": simulation_output,
        "metrics": metrics,
        "routes_stops": routes_stops,
        "trips": trips,
        "headways": headways,
        "signal_phases": signal_phases,
    }


def normalize_legacy_run(
    simulation_output: dict,
    metrics: dict,
    breakdown: dict,
) -> dict[str, Any]:
    """Prepare a Levels 1-3 run for analytics and charts."""

    return {
        "level_mode": "legacy",
        "scope": "full_run",
        "simulation_output": simulation_output,
        "metrics": metrics,
        "breakdown": breakdown,
        "passengers": simulation_output.get("passengers", []),
        "events": simulation_output.get("events", []),
        "positions": simulation_output.get("positions", []),
        "queues": simulation_output.get("queues", []),
        "segment_traversals": simulation_output.get(
            "segment_traversals", []
        ),
    }


def normalize_level4_run(
    sim: Any,
    time_min: float | None = None,
) -> dict[str, Any]:
    """
    Prepare a Level 4 simulation for analytics.
    If time_min is supplied, metrics represent the simulation
    state up to that time.
    """

    if sim is None:
        raise ValueError("A Level 4 simulation object is required.")

    metrics = sim.summary_metrics(time_min)

    return {
        "level_mode": "level4",
        "scope": "so_far" if time_min is not None else "full_run",
        "time_min": time_min,
        "metrics": metrics,
        "passengers": [],
    }