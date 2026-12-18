import csv
import json
from pathlib import Path


CSV_COLUMNS = {
    "passengers": [
        "passenger_id",
        "origin_stop_id",
        "destination_stop_id",
        "direction",
        "arrival_time_min",
        "boarding_time_min",
        "alighting_time_min",
        "bus_id",
        "status",
    ],
    "positions": [
        "time_min",
        "bus_id",
        "direction",
        "distance_km",
        "status",
        "passenger_count",
        "capacity",
        "current_stop_id",
    ],
    "queues": [
        "time_min",
        "stop_id",
        "outbound_queue_count",
        "inbound_queue_count",
        "total_queue_count",
    ],
    "segment_traversals": [
        "bus_id",
        "segment_index",
        "from_stop_id",
        "to_stop_id",
        "direction",
        "entry_time_min",
        "exit_time_min",
        "travel_time_min",
        "signal_delay_min",
        "total_time_min",
        "scheduled_time_min",
    ],
}


def export_results(
    simulation_output: dict,
    metrics: dict,
    out_dir: str,
) -> dict:
    """Export simulation results to deterministic JSON and CSV files."""

    if not isinstance(simulation_output, dict):
        raise TypeError("simulation_output must be a dictionary")

    if not isinstance(metrics, dict):
        raise TypeError("metrics must be a dictionary")

    if not isinstance(out_dir, str):
        raise TypeError("out_dir must be a string")

    if not out_dir.strip():
        raise ValueError("out_dir cannot be empty")

    # Validate required collections.
    for key in CSV_COLUMNS:
        if key not in simulation_output:
            raise ValueError(
                f"Missing required key in simulation_output: {key}"
            )

        if not isinstance(simulation_output[key], list):
            raise ValueError(
                f"simulation_output['{key}'] must be a list"
            )

    output_directory = Path(out_dir).expanduser().resolve()

    try:
        output_directory.mkdir(parents=True, exist_ok=True)

        # Export complete simulation output.
        simulation_json = output_directory / "simulation_output.json"

        with simulation_json.open("w", encoding="utf-8", newline="\n") as file:
            json.dump(
                simulation_output,
                file,
                indent=2,
                sort_keys=True,
                allow_nan=False,
                ensure_ascii=False,
            )
            file.write("\n")

        # Export metrics.
        metrics_json = output_directory / "metrics_summary.json"

        with metrics_json.open("w", encoding="utf-8", newline="\n") as file:
            json.dump(
                metrics,
                file,
                indent=2,
                sort_keys=True,
                allow_nan=False,
                ensure_ascii=False,
            )
            file.write("\n")

        exported_files = {
            "simulation_output": str(simulation_json),
            "metrics_summary": str(metrics_json),
        }

        # Export CSV files.
        for key, columns in CSV_COLUMNS.items():
            rows = simulation_output[key]

            for index, row in enumerate(rows):
                if not isinstance(row, dict):
                    raise ValueError(
                        f"Invalid row at {key}[{index}]: expected dictionary"
                    )

            # Sort rows using the specified canonical order.
            if key == "passengers":
                rows = sorted(
                    rows,
                    key=lambda row: row["passenger_id"],
                )

            elif key == "positions":
                rows = sorted(
                    rows,
                    key=lambda row: (
                        row["time_min"],
                        row["bus_id"],
                    ),
                )

            elif key == "queues":
                rows = sorted(
                    rows,
                    key=lambda row: (
                        row["time_min"],
                        row["stop_id"],
                    ),
                )

            elif key == "segment_traversals":
                rows = sorted(
                    rows,
                    key=lambda row: (
                        row["exit_time_min"],
                        row["bus_id"],
                        row["segment_index"],
                    ),
                )

            csv_path = output_directory / f"{key}.csv"

            with csv_path.open(
                "w",
                encoding="utf-8",
                newline="",
            ) as file:
                writer = csv.DictWriter(
                    file,
                    fieldnames=columns,
                    extrasaction="ignore",
                    lineterminator="\n",
                )

                writer.writeheader()

                for row in rows:
                    writer.writerow({
                        column: (
                            "" if row.get(column) is None
                            else row.get(column, "")
                        )
                        for column in columns
                    })

            exported_files[key] = str(csv_path)

    except OSError:
        raise

    return exported_files