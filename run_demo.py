"""Run the TASK-1/TASK-2 illustrative assumption profile from the repo root."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from models import apply_scenario_deltas
from simulation import run_simulation


PROFILE_DIR = Path(__file__).resolve().parent / "data" / "assumption_profile"
SCENARIOS = ("S0", "S1", "S2", "S3", "S4", "S5")


def run_scenario(scenario_id: str) -> None:
    config = json.loads((PROFILE_DIR / "baseline_config.json").read_text(encoding="utf-8"))
    route_data = json.loads((PROFILE_DIR / "route_data.json").read_text(encoding="utf-8"))
    scenario_data = json.loads(
        (PROFILE_DIR / "scenario_parameters.json").read_text(encoding="utf-8")
    )
    config, route_data = apply_scenario_deltas(
        config, route_data, scenario_data, scenario_id
    )
    output = run_simulation(
        config,
        route_data,
        scenario_id,
        f"demo-{scenario_id}",
        int(config["simulation"]["base_seed"]),
    )

    statuses = Counter(passenger["status"] for passenger in output["passengers"])
    departures = sum(event["event_type"] == "bus_departure" for event in output["events"])
    reversals = sum(event["event_type"] == "direction_reversal" for event in output["events"])
    print(
        f"{scenario_id}: buses={len(output['buses'])}, "
        f"passengers={len(output['passengers'])}, "
        f"completed={statuses['completed']}, waiting={statuses['waiting']}, "
        f"departures={departures}, reversals={reversals}, "
        f"position_snapshots={len(output['positions'])}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the illustrative TASK-1/TASK-2 simulation profile."
    )
    parser.add_argument(
        "--scenario",
        choices=SCENARIOS,
        default="S0",
        help="Scenario to run (default: S0).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run S0 through S5.",
    )
    args = parser.parse_args()
    for scenario_id in SCENARIOS if args.all else (args.scenario,):
        run_scenario(scenario_id)


if __name__ == "__main__":
    main()
