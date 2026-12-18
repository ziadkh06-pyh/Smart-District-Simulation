"""Standalone entry point for Top-Down 2D Bus Simulation Visualization V2."""

from __future__ import annotations

import argparse
from pathlib import Path

from visualization.top_down_v2 import launch_v2
from visualization.v2_model import SCHEMATIC_LAYOUTS


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Launch Top-Down 2D Bus Corridor Visualization V2."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional path to an existing simulation_output.json file to replay.",
    )
    parser.add_argument(
        "--layout",
        choices=tuple(SCHEMATIC_LAYOUTS.keys()),
        default="urban_corridor",
        help="Initial schematic road layout preset (default: urban_corridor).",
    )
    parser.add_argument(
        "--decorative-cars",
        type=int,
        default=12,
        help="Number of visual-only decorative cars to display (default: 12).",
    )
    args = parser.parse_args()
    launch_v2(
        input_json=args.input,
        layout=args.layout,
        decorative_cars=args.decorative_cars,
    )


if __name__ == "__main__":
    main()
