"""Run TASK-1 through TASK-4 using the documented illustrative profile."""

from __future__ import annotations

import argparse
import json
import math
import webbrowser
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

from integration.export_results import export_results
from scenarios.runner import run_scenarios
from visualization.bus_animation import animate_buses
from visualization.route_view import plot_route


ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / "data" / "assumption_profile"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run all project tasks with the illustrative demo profile."
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=1,
        help="Runs per scenario (default: 1; use 10 for the full TASK-4 default).",
    )
    parser.add_argument("--seed", type=int, default=142, help="First random seed.")
    parser.add_argument(
        "--output-dir",
        default=str(ROOT / "outputs" / "assumption_demo"),
        help="Directory for the exported results, route image, and GIF.",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Save visualizations without opening them in the browser.",
    )
    parser.add_argument(
        "--animation-step-min",
        type=float,
        default=2.0,
        help="Simulated minutes between animation frames (default: 2).",
    )
    args = parser.parse_args()
    if args.repeats <= 0:
        parser.error("--repeats must be a positive integer")
    if not math.isfinite(args.animation_step_min) or args.animation_step_min <= 0:
        parser.error("--animation-step-min must be a finite positive number")

    config = json.loads((PROFILE / "baseline_config.json").read_text(encoding="utf-8"))
    route_data = json.loads((PROFILE / "route_data.json").read_text(encoding="utf-8"))
    scenario_deltas = json.loads(
        (PROFILE / "scenario_parameters.json").read_text(encoding="utf-8")
    )

    print(f"Running S0-S5 ({args.repeats} repetition(s) per scenario)...")
    result = run_scenarios(
        config,
        route_data,
        scenario_deltas,
        num_repeats=args.repeats,
        base_seed=args.seed,
    )

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    baseline = result["scenarios"]["S0"]
    baseline_run = baseline["runs"][0]
    exported = export_results(
        baseline_run["simulation_output"], baseline["summary"], str(output_dir)
    )

    route_figure = plot_route(
        config,
        route_data,
        baseline_run["simulation_output"]["positions"],
        at_time=min(30.0, float(config["simulation"]["duration_min"])),
    )
    route_path = output_dir / "route.png"
    route_figure.savefig(route_path)
    import matplotlib.pyplot as plt

    plt.close(route_figure)

    interval_positions = [
        position
        for position in baseline_run["simulation_output"]["positions"]
        if math.isclose(
            position["time_min"] % args.animation_step_min,
            0.0,
            abs_tol=1e-9,
        )
    ]
    animation_path = animate_buses(
        config, route_data, interval_positions, str(output_dir / "buses.gif")
    )

    print("\nScenario summary:")
    for scenario_id, scenario in result["scenarios"].items():
        summary = scenario["summary"]
        completed = summary["completed_passengers"]["mean"]
        waiting = summary["avg_waiting_time_min"]["mean"]
        print(
            f"{scenario_id}: completed={completed}, "
            f"average_wait_min={waiting}"
        )

    print("\nBaseline exports:")
    for key, path in exported.items():
        print(f"{key}: {path}")
    print(f"route_image: {route_path}")
    print(f"bus_animation: {animation_path}")
    print("\nThese results use illustrative assumptions, not approved real-route data.")
    if not args.no_open:
        route_opened = webbrowser.open(route_path.as_uri())
        animation_opened = webbrowser.open(Path(animation_path).as_uri())
        if route_opened and animation_opened:
            print("\nOpened the route image and animated buses in your browser.")
        else:
            print("\nIf the browser did not open, use the image and GIF paths above.")


if __name__ == "__main__":
    main()
