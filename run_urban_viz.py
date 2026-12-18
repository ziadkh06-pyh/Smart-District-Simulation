"""Standalone CLI entry point for Urban Visualization V1."""

from __future__ import annotations

import argparse
from pathlib import Path

from visualization.urban_app import launch_urban_viz
from visualization.urban_model import SCENARIO_LABELS


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Launch Top-Down 2D Urban Bus Corridor Visualization (V1)."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional path to an existing simulation_output.json file to replay.",
    )
    parser.add_argument(
        "--scenario",
        choices=tuple(SCENARIO_LABELS.keys()),
        default="S0",
        help="Initial scenario (S0-S5) for live simulation runs (default: S0).",
    )
    parser.add_argument(
        "--level",
        choices=("1", "2", "3", "4"),
        default=None,
        help="Optional level to open directly (1=Straight, 2=L-Shaped, 3=T-Junction, 4=X-Junction). Omit for Level Selection screen.",
    )
    args = parser.parse_args()
    level_map = {"1": "straight", "2": "l_shaped", "3": "t_junction", "4": "x_junction"}
    launch_urban_viz(
        input_json=args.input,
        scenario_id=args.scenario,
        level=level_map.get(args.level) if args.level else None,
    )


if __name__ == "__main__":
    main()
