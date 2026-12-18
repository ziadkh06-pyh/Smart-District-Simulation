"""Deterministic JSON and CSV export adapter for Level 4 (X-Junction) simulations.

Strictly separated from the legacy 20-stop linear-corridor exporter
(`integration/export_results.py`) and completely independent of Tkinter/UI code.
"""

from __future__ import annotations

import csv
from dataclasses import asdict
import datetime as _dt
import json
from pathlib import Path
from typing import Any

from visualization.level4_network import (
    CRUISE_SPEED_KMH,
    DWELL_TIME_MIN,
    FULL_CYCLE_MIN,
    HALF_CYCLE_MIN,
    LEVEL4_FLEET,
    LEVEL4_ROUTES,
    LEVEL4_STOPS,
    MIN_LAYOVER_MIN,
    R3_IB_TURN_ARC_M,
    R3_IB_TURN_PENALTY_MIN,
    R3_IB_TURN_RADIUS_M,
    R3_IB_TURN_SPEED_KMH,
    R3_OB_TURN_ARC_M,
    R3_OB_TURN_PENALTY_MIN,
    R3_OB_TURN_RADIUS_M,
    R3_OB_TURN_SPEED_KMH,
    SIGNAL_CYCLE_SEC,
    Level4NetworkSimulation,
)


LEVEL4_SCHEMA_VERSION: str = "level4.v1"
LEVEL4_SIMULATION_LEVEL: str = "level_4_x_junction"

LEVEL4_SIGNAL_PLAN_TABLE: tuple[dict[str, Any], ...] = (
    {
        "phase_index": 1,
        "phase_name": "EW Through",
        "start_sec": 0.0,
        "end_sec": 40.0,
        "green_sec": 34.0,
        "amber_sec": 4.0,
        "all_red_sec": 2.0,
        "ew_phase": "green",
        "r3_ib_phase": "red",
        "ns_phase": "red",
        "ped_phase": "red",
    },
    {
        "phase_index": 2,
        "phase_name": "R3 E->S Protected Left",
        "start_sec": 40.0,
        "end_sec": 60.0,
        "green_sec": 14.0,
        "amber_sec": 4.0,
        "all_red_sec": 2.0,
        "ew_phase": "red",
        "r3_ib_phase": "green",
        "ns_phase": "red",
        "ped_phase": "red",
    },
    {
        "phase_index": 3,
        "phase_name": "NS Through + R3 S->E Right",
        "start_sec": 60.0,
        "end_sec": 100.0,
        "green_sec": 34.0,
        "amber_sec": 4.0,
        "all_red_sec": 2.0,
        "ew_phase": "red",
        "r3_ib_phase": "red",
        "ns_phase": "green",
        "ped_phase": "red",
    },
    {
        "phase_index": 4,
        "phase_name": "All-Pedestrian Scramble",
        "start_sec": 100.0,
        "end_sec": 120.0,
        "green_sec": 16.0,
        "amber_sec": 0.0,
        "all_red_sec": 4.0,
        "ew_phase": "red",
        "r3_ib_phase": "red",
        "ns_phase": "red",
        "ped_phase": "green",
    },
)

LEVEL4_CSV_COLUMNS: dict[str, list[str]] = {
    "level4_routes_stops": [
        "route_id",
        "direction",
        "stop_order",
        "stop_id",
        "arm",
        "dist_from_center_km",
        "is_terminal",
        "bays",
    ],
    "level4_trips": [
        "bus_id",
        "route_id",
        "trip_number",
        "direction",
        "origin_stop",
        "dest_stop",
        "dep_time_min",
        "stop_bar_arr_min",
        "signal_wait_min",
        "jct_enter_min",
        "jct_exit_min",
        "far_stop_arr_min",
        "term_arr_min",
        "actual_layover_min",
    ],
    "level4_headways": [
        "route_id",
        "direction",
        "junction_entry_count",
        "jct_min",
        "jct_max",
        "jct_avg",
        "terminal_arrival_count",
        "arr_min",
        "arr_max",
        "arr_avg",
    ],
    "level4_signal_phases": [
        "phase_index",
        "phase_name",
        "start_sec",
        "end_sec",
        "green_sec",
        "amber_sec",
        "all_red_sec",
        "ew_phase",
        "r3_ib_phase",
        "ns_phase",
        "ped_phase",
    ],
}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(
            payload,
            handle,
            indent=2,
            sort_keys=True,
            allow_nan=False,
            ensure_ascii=False,
        )
        handle.write("\n")


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=columns,
            extrasaction="ignore",
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    col: ("" if row.get(col) is None else row.get(col, ""))
                    for col in columns
                }
            )


def build_level4_export_payloads(
    simulation: Level4NetworkSimulation,
    *,
    generated_at_utc: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """Build deterministic JSON and CSV payloads from a Level4NetworkSimulation instance."""
    if not isinstance(simulation, Level4NetworkSimulation):
        raise TypeError("simulation must be a Level4NetworkSimulation instance")

    ts_utc = (
        generated_at_utc
        if generated_at_utc is not None
        else _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    )
    if not isinstance(ts_utc, str) or not ts_utc.strip():
        raise ValueError("generated_at_utc must be a non-empty string")

    stop_by_id = {s.stop_id: s for s in LEVEL4_STOPS}
    stops_payload = [
        {
            "stop_id": s.stop_id,
            "arm": s.arm,
            "dist_from_center_km": s.dist_from_center_km,
            "world_x": s.world_x,
            "world_y": s.world_y,
            "is_terminal": s.is_terminal,
            "bays": list(s.bays),
        }
        for s in LEVEL4_STOPS
    ]
    routes_payload = {
        rid: {
            "outbound": list(patterns["outbound"]),
            "inbound": list(patterns["inbound"]),
        }
        for rid, patterns in sorted(LEVEL4_ROUTES.items())
    }
    fleet_payload = [
        {"bus_id": bus_id, "route_id": route_id, "initial_dep_min": initial_dep}
        for bus_id, route_id, initial_dep in LEVEL4_FLEET
    ]

    sorted_trips = sorted(
        simulation.trip_records,
        key=lambda r: (r.dep_time_min, r.bus_id, r.trip_number, r.direction),
    )
    trip_dicts = [asdict(r) for r in sorted_trips]

    headways_payload: dict[str, dict[str, Any]] = {}
    headway_rows: list[dict[str, Any]] = []
    for rid in sorted(LEVEL4_ROUTES):
        headways_payload[rid] = {}
        for direction in ("outbound", "inbound"):
            rep = simulation.headway_report(rid, direction)
            headways_payload[rid][direction] = rep
            headway_rows.append(
                {
                    "route_id": rid,
                    "direction": direction,
                    "junction_entry_count": len(rep["junction_entries"]),
                    "jct_min": rep["jct_min"],
                    "jct_max": rep["jct_max"],
                    "jct_avg": rep["jct_avg"],
                    "terminal_arrival_count": len(rep["terminal_arrivals"]),
                    "arr_min": rep["arr_min"],
                    "arr_max": rep["arr_max"],
                    "arr_avg": rep["arr_avg"],
                }
            )

    route_stop_rows: list[dict[str, Any]] = []
    for rid in sorted(LEVEL4_ROUTES):
        for direction in ("outbound", "inbound"):
            for order_idx, stop_id in enumerate(LEVEL4_ROUTES[rid][direction], start=1):
                st = stop_by_id[stop_id]
                route_stop_rows.append(
                    {
                        "route_id": rid,
                        "direction": direction,
                        "stop_order": order_idx,
                        "stop_id": st.stop_id,
                        "arm": st.arm,
                        "dist_from_center_km": st.dist_from_center_km,
                        "is_terminal": st.is_terminal,
                        "bays": "|".join(st.bays),
                    }
                )

    full_run_metrics = simulation.summary_metrics(simulation.horizon_min)

    simulation_payload = {
        "schema_version": LEVEL4_SCHEMA_VERSION,
        "simulation_level": LEVEL4_SIMULATION_LEVEL,
        "mode": "deterministic_baseline",
        "horizon_min": simulation.horizon_min,
        "generated_at_utc": ts_utc,
        "baseline_config": {
            "cruise_speed_kmh": CRUISE_SPEED_KMH,
            "dwell_time_min": DWELL_TIME_MIN,
            "min_layover_min": MIN_LAYOVER_MIN,
            "half_cycle_min": HALF_CYCLE_MIN,
            "full_cycle_min": FULL_CYCLE_MIN,
            "signal_cycle_sec": SIGNAL_CYCLE_SEC,
            "r3_turning_constraints": {
                "outbound": {
                    "radius_m": R3_OB_TURN_RADIUS_M,
                    "arc_m": round(R3_OB_TURN_ARC_M, 4),
                    "speed_kmh": R3_OB_TURN_SPEED_KMH,
                    "penalty_min": R3_OB_TURN_PENALTY_MIN,
                },
                "inbound": {
                    "radius_m": R3_IB_TURN_RADIUS_M,
                    "arc_m": round(R3_IB_TURN_ARC_M, 4),
                    "speed_kmh": R3_IB_TURN_SPEED_KMH,
                    "penalty_min": R3_IB_TURN_PENALTY_MIN,
                },
            },
        },
        "stops": stops_payload,
        "routes": routes_payload,
        "fleet": fleet_payload,
        "signal_phases": [dict(p) for p in LEVEL4_SIGNAL_PLAN_TABLE],
        "trips": trip_dicts,
        "headways": headways_payload,
    }

    metrics_payload = {
        "schema_version": LEVEL4_SCHEMA_VERSION,
        "simulation_level": LEVEL4_SIMULATION_LEVEL,
        "metric_scope": "full_run",
        "horizon_min": simulation.horizon_min,
        "generated_at_utc": ts_utc,
        "fleet_and_operations": {
            "total_buses": full_run_metrics["total_buses"],
            "completed_trips": full_run_metrics["completed_trips"],
            "departed_trips": full_run_metrics["departed_trips_by_time"],
            "eligible_signal_entries": full_run_metrics["eligible_signal_entries"],
            "completed_layover_count": full_run_metrics["completed_layover_count"],
            "avg_signal_wait_s": full_run_metrics["avg_signal_wait_s"],
            "min_layover_min": full_run_metrics["min_layover_min"],
            "route_headways": full_run_metrics["route_headways"],
        },
        "passenger_metrics": {
            "status": "unavailable",
            "reason": "Level 4 deterministic baseline does not simulate passenger demand.",
            "avg_waiting_time_min": None,
            "avg_journey_time_min": None,
            "completed_passengers": None,
        },
    }

    csv_tables = {
        "level4_routes_stops": route_stop_rows,
        "level4_trips": trip_dicts,
        "level4_headways": headway_rows,
        "level4_signal_phases": [dict(p) for p in LEVEL4_SIGNAL_PLAN_TABLE],
    }
    return simulation_payload, metrics_payload, csv_tables


def export_level4_results(
    simulation: Level4NetworkSimulation,
    out_dir: str,
    *,
    generated_at_utc: str | None = None,
) -> dict[str, str]:
    """Export Level 4 network simulation results to deterministic JSON and CSV files."""
    if not isinstance(out_dir, str):
        raise TypeError("out_dir must be a string")
    if not out_dir.strip():
        raise ValueError("out_dir cannot be empty")

    sim_payload, metrics_payload, csv_tables = build_level4_export_payloads(
        simulation, generated_at_utc=generated_at_utc
    )

    output_directory = Path(out_dir).expanduser().resolve()
    output_directory.mkdir(parents=True, exist_ok=True)

    sim_json_path = output_directory / "level4_simulation_output.json"
    metrics_json_path = output_directory / "level4_metrics_summary.json"
    _write_json(sim_json_path, sim_payload)
    _write_json(metrics_json_path, metrics_payload)

    exported: dict[str, str] = {
        "level4_simulation_output": str(sim_json_path),
        "level4_metrics_summary": str(metrics_json_path),
    }

    for key, columns in LEVEL4_CSV_COLUMNS.items():
        csv_path = output_directory / f"{key}.csv"
        _write_csv(csv_path, columns, csv_tables[key])
        exported[key] = str(csv_path)

    return exported
