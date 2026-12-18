"""Run Results view-model: classification, KPI groups, findings, export.

Pure functions over persisted ``RunRecord`` objects (P2.6.0 design).
No simulation, no metric recalculation: every displayed value comes
verbatim from ``available_metrics`` / metadata, governed by the record's
own ``metric_status``. Level 4 mount artefacts (SimPy records stored
under ``x_junction`` without the deterministic-timetable config marker)
are classified and excluded from analytics — never deleted.
"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .contracts import RunRecord
from .level5_terminology import profile_display_label, scenario_display_label
from .registry import LEVEL_BY_ID

_MISSING = object()

SCENARIO_LABELS_L13 = {
    "S0": "S0 — Baseline",
    "S1": "S1 — Signal Priority",
    "S2": "S2 — Dedicated Bus Lane",
    "S3": "S3 — Increased Bus Fleet",
    "S4": "S4 — Faster boarding & alighting",
    "S5": "S5 — Combined (S1–S4)",
}

# (key, label, unit) per level family. Metric *definitions* are the
# persisted engines' own; labels carry units/bases where ambiguity exists.
_KPIS_L13 = [
    ("Passenger Outcomes", [
        ("completed_passengers", "Completed Passengers", ""),
        ("arrived_passengers", "Arrived Passengers (alighted)", ""),
        ("boarded_passengers", "Boarded Passengers (cumulative)", ""),
        ("waiting_passengers", "Passengers Still Waiting (at end)", ""),
        ("unboarded_passengers", "Passengers Never Boarded", ""),
    ]),
    ("Waiting & Journey Time", [
        ("avg_waiting_time_min", "Average Waiting Time", " min"),
        ("min_waiting_time_min", "Minimum Waiting Time", " min"),
        ("max_waiting_time_min", "Maximum Waiting Time", " min"),
        ("p95_waiting_time_min", "95th-Percentile Waiting Time", " min"),
        ("avg_journey_time_min", "Average Journey Time", " min"),
        ("min_journey_time_min", "Minimum Journey Time", " min"),
        ("max_journey_time_min", "Maximum Journey Time", " min"),
        ("p95_journey_time_min", "95th-Percentile Journey Time", " min"),
        ("avg_in_vehicle_time_min", "Average In-Vehicle Time", " min"),
    ]),
    ("Operations", [
        ("avg_bus_delay_min", "Average Added Travel Time per Segment", " min/segment"),
        ("avg_passenger_queue", "Average Passenger Queue", ""),
        ("headway_cv", "Headway Variation (CV)", ""),
        ("load_factor", "Average Bus Load Factor", ""),
    ]),
]

_KPIS_L4 = [
    ("Timetable Operations", [
        ("completed_trips", "Completed Trips", ""),
        ("departed_trips_by_time", "Departed Trips", ""),
        ("eligible_signal_entries", "Junction Entries", ""),
        ("avg_signal_wait_s", "Average Signal Waiting Time", " s"),
        ("min_layover_min", "Minimum Completed Layover", " min"),
        ("completed_layover_count", "Completed Layovers", ""),
    ]),
    ("Fleet at End", [
        ("total_buses", "Total Buses", ""),
        ("active_buses", "Active Buses", ""),
        ("layover_buses", "Buses in Layover", ""),
        ("signal_waiting_buses", "Buses Waiting at Signals", ""),
    ]),
]

_KPIS_L5 = [
    ("Traffic", [
        ("inserted_total", "Vehicles Inserted", ""),
        ("arrived_total", "Vehicles Arrived", ""),
        ("sim_time_s", "Simulation Time Reached", " s"),
        ("active_cars", "Cars in Network (at end)", ""),
        ("active_buses", "Buses in Network (at end)", ""),
        ("car_mean_speed_mps", "Mean Car Speed (at end)", " m/s"),
        ("car_mean_wait_s", "Mean Car Waiting Time (at end)", " s"),
    ]),
    ("Safety", [
        ("collisions_total", "Collisions", ""),
        ("teleports_total", "Teleports", ""),
    ]),
    ("Passenger Peaks", [
        ("peak_waiting_queue", "Peak Waiting Queue", ""),
        ("peak_bus_occupancy", "Peak Bus Occupancy (single bus)", ""),
    ]),
    ("Technical Overheads", [
        ("mean_step_callback_duration_s", "Mean Step Callback Duration", " s"),
        ("p95_step_callback_duration_s", "95th-Percentile Step Duration", " s"),
        ("passenger_query_overhead_s", "Passenger Query Overhead (total)", " s"),
        ("tracker_overhead_s", "Passenger Tracker Overhead (total)", " s"),
    ]),
]


def classify_record(record: RunRecord) -> dict[str, Any]:
    """Classify a persisted record for display (never mutates it)."""
    reasons: list[str] = []
    genuine_l4 = False
    if record.level_id == "x_junction":
        genuine_l4 = (record.run_configuration or {}).get("model") == "deterministic_timetable"
        if not genuine_l4:
            return {
                "classification": "artifact_excluded",
                "genuine_l4": False,
                "reasons": [
                    "Level 4 mount artefact: this record was written by the SimPy engine "
                    "run discarded at mount time, not by the deterministic timetable model. "
                    "Excluded from analytics (record preserved)."
                ],
            }
    status = record.completion_status
    if status == "completed":
        classification = "valid_completed"
    elif status == "stopped":
        classification = "partial_stopped"
        reasons.append("Run stopped before completion; metrics are partial snapshots.")
    elif status == "failed":
        classification = "failed"
        reasons.append("Run failed; metrics (if any) are not valid results.")
    elif status == "running":
        classification = "running"
        reasons.append("Run is or was in progress; no final metrics yet.")
    else:
        classification = "unknown"
        reasons.append(f"Unknown completion status: {status!r}")
    return {
        "classification": classification,
        "genuine_l4": genuine_l4,
        "reasons": reasons,
    }


def _fmt_value(raw: Any) -> str:
    if isinstance(raw, bool):
        return str(raw)
    if isinstance(raw, int):
        return f"{raw:,}"
    if isinstance(raw, float):
        return f"{raw:,.2f}"
    if isinstance(raw, (dict, list)):
        return "—"
    return str(raw)


def _card(record: RunRecord, key: str, label: str, unit: str) -> dict[str, Any]:
    raw = (record.available_metrics or {}).get(key, _MISSING)
    state = str((record.metric_status or {}).get(key, ""))
    if raw is _MISSING:
        return {
            "key": key, "label": label, "unit": unit, "raw": None,
            "display": "Unavailable", "state": "unavailable",
            "note": "Not recorded in this run record.",
        }
    if raw is None:
        return {
            "key": key, "label": label, "unit": unit, "raw": None,
            "display": "Unavailable", "state": state or "unavailable",
            "note": "Metric unavailable (recorded as missing).",
        }
    display = _fmt_value(raw) + (unit if unit else "")
    card_state = state or "available"
    note = ""
    if card_state == "invalid_incomplete":
        note = "Partial snapshot (run stopped)."
    elif card_state == "invalid_failed":
        note = "Invalid (run failed)."
    elif card_state == "not_collected":
        note = "Not collected for this run mode."
    return {
        "key": key, "label": label, "unit": unit, "raw": raw,
        "display": display, "state": card_state, "note": note,
    }


def _not_simulated_card(key: str, label: str, unit: str) -> dict[str, Any]:
    return {
        "key": key, "label": label, "unit": unit, "raw": None,
        "display": "Not simulated", "state": "not_simulated",
        "note": "Level 4 is a deterministic timetable model with no passenger demand.",
    }


def scenario_label(record: RunRecord) -> str:
    sid = record.scenario_id
    if sid is None:
        return "—"
    if record.level_id == "level5":
        return scenario_display_label(sid)
    if record.level_id == "x_junction":
        return "Fixed timetable baseline"
    return SCENARIO_LABELS_L13.get(sid, sid)


def _seed_of(record: RunRecord) -> Any:
    cfg = record.run_configuration or {}
    if record.level_id == "level5":
        return cfg.get("seed")
    sim = cfg.get("simulation") or {}
    if isinstance(sim, dict) and "base_seed" in sim:
        return sim["base_seed"]
    return (record.metadata or {}).get("seed")


def _config_summary(record: RunRecord, classification: dict[str, Any]) -> list[tuple[str, str]]:
    cfg = record.run_configuration or {}
    rows: list[tuple[str, str]] = []
    if record.level_id in ("straight", "l_shaped", "t_junction"):
        fleet = cfg.get("fleet") or {}
        sim = cfg.get("simulation") or {}
        rows.append(("Buses", str(fleet.get("fleet_size", "—"))))
        rows.append(("Bus speed", f"{fleet.get('operating_speed_kmh', '—')} km/h"))
        rows.append(("Duration", f"{sim.get('duration_min', '—')} min"))
    elif record.level_id == "x_junction" and classification["genuine_l4"]:
        rows.append(("Model", "Deterministic timetable (R1–R3, 6 buses)"))
        rows.append(("Horizon", f"{cfg.get('horizon_min', '—')} min"))
    elif record.level_id == "level5":
        rows.append(("Network", profile_display_label(str(cfg.get("profile_id", "—")))))
        rows.append(("Passengers", "On" if cfg.get("passengers_enabled") else "Off"))
        rows.append(("Simulation duration", f"{cfg.get('simulation_duration_s', '—')} s"))
        demand = cfg.get("passenger_demand")
        if isinstance(demand, dict):
            rows.append(("Demand mode", str(demand.get("mode", "continuous_v1"))))
            rows.append(("Demand profile", str(demand.get("profile", "—"))))
    return rows


def _findings(record: RunRecord, classification: dict[str, Any], groups: list[dict[str, Any]]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    cls = classification["classification"]
    if cls == "artifact_excluded":
        return [{"level": "warning", "text": classification["reasons"][0]}]
    if cls == "partial_stopped":
        findings.append({
            "level": "warning",
            "text": "Run stopped before completion — metrics below are partial snapshots, not final results.",
        })
    if cls == "failed":
        findings.append({
            "level": "warning",
            "text": "Run failed — no valid final metrics are available.",
        })
    if cls == "running":
        findings.append({"level": "info", "text": "Run has not finished; results are not final."})

    unavailable = sum(
        1
        for group in groups
        for card in group["cards"]
        if card["state"] in ("unavailable", "invalid_failed")
    )
    if unavailable:
        findings.append({
            "level": "info",
            "text": f"{unavailable} metric(s) unavailable in this record (shown as Unavailable, never as 0).",
        })

    metrics = record.available_metrics or {}
    if record.level_id in ("straight", "l_shaped", "t_junction"):
        delay = metrics.get("avg_bus_delay_min")
        if isinstance(delay, (int, float)) and float(delay) > 0:
            findings.append({
                "level": "info",
                "text": f"Buses ran on average {float(delay):.3f} min/segment slower than free-flow (persisted added-travel-time metric).",
            })
        cv = metrics.get("headway_cv")
        if isinstance(cv, (int, float)) and float(cv) > 0.35:
            findings.append({
                "level": "warning",
                "text": f"Departure headways were irregular (coefficient of variation {float(cv):.2f}).",
            })
        incomplete = sum(
            int(metrics.get(k) or 0)
            for k in ("waiting_passengers", "unboarded_passengers")
        )
        if incomplete:
            findings.append({
                "level": "info",
                "text": f"{incomplete} passenger(s) had not completed by the horizon (still waiting/never boarded at cutoff).",
            })
    elif record.level_id == "x_junction" and classification["genuine_l4"]:
        wait_s = metrics.get("avg_signal_wait_s")
        if isinstance(wait_s, (int, float)):
            findings.append({
                "level": "info",
                "text": f"Mean signal waiting time for trips that reached the junction: {float(wait_s):.1f} s.",
            })
        layover = metrics.get("min_layover_min")
        if isinstance(layover, (int, float)) and float(layover) < 10.0:
            findings.append({
                "level": "warning",
                "text": f"Shortest completed terminal layover was {float(layover):.2f} min — below the 10 min timetable minimum.",
            })
        findings.append({
            "level": "info",
            "text": "Passenger demand is not simulated in Level 4; no passenger metrics exist for this run.",
        })
    elif record.level_id == "level5":
        summary = (record.metadata or {}).get("passenger_summary") or {}
        if isinstance(summary, dict) and summary:
            failed = summary.get("failed_removed_total")
            if isinstance(failed, (int, float)) and float(failed) > 0:
                findings.append({
                    "level": "warning",
                    "text": f"{int(failed)} passenger(s) were removed/failed during the run.",
                })
            if not summary.get("reconciliation_complete"):
                findings.append({
                    "level": "warning",
                    "text": "Passenger accounting did not fully reconcile for this run (see Passenger Accounting).",
                })
            departed = summary.get("departed_total")
            configured = (record.metadata or {}).get("passenger_demand_count")
            if (
                isinstance(departed, (int, float))
                and isinstance(configured, (int, float))
                and float(departed) >= float(configured) > 0
            ):
                findings.append({
                    "level": "info",
                    "text": "All generated passengers departed; later empty stops reflect demand exhaustion, not a tracking fault.",
                })
        # Cohort completion vs duration coverage are separate dimensions (P2.6.1-U).
        _summary = (record.metadata or {}).get("passenger_summary") or {}
        if isinstance(_summary, dict):
            _dep = _summary.get("departed_total")
            _comp = _summary.get("completed_total")
            if (
                isinstance(_dep, (int, float))
                and isinstance(_comp, (int, float))
                and float(_dep) > 0
                and float(_comp) >= float(_dep)
            ):
                findings.append({
                    "level": "info",
                    "text": f"All {int(_dep)} departed passengers completed their journeys (passenger cohort complete).",
                })
        _sim = metrics.get("sim_time_s")
        _cfg_dur = (record.run_configuration or {}).get("simulation_duration_s")
        if (
            isinstance(_sim, (int, float))
            and isinstance(_cfg_dur, (int, float))
            and float(_cfg_dur) > 0
            and float(_sim) < float(_cfg_dur)
        ):
            findings.append({
                "level": "warning",
                "text": (
                    f"Traffic simulation stopped at {float(_sim):,.0f} of {float(_cfg_dur):,.0f} configured seconds "
                    f"({100.0 * float(_sim) / float(_cfg_dur):.1f}% duration coverage) — traffic metrics are a partial-run snapshot."
                ),
            })
        collisions = metrics.get("collisions_total")
        sim_s = metrics.get("sim_time_s")
        if isinstance(collisions, (int, float)) and float(collisions) > 0:
            findings.append({
                "level": "warning",
                "text": f"{int(collisions)} collision(s) recorded over {sim_s if sim_s is not None else '—'} s of simulation (exposure matters — compare only like-for-like runs).",
            })
    return findings


def _stage(key: str, label: str, raw: Any, caption: str) -> dict[str, Any]:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return {"key": key, "label": label, "value": _fmt_value(raw), "raw": raw, "caption": caption}
    return {"key": key, "label": label, "value": "Unavailable", "raw": None, "caption": caption}


def _journey_flow(record: RunRecord, classification: dict[str, Any]) -> list[dict[str, Any]] | None:
    """Passenger journey stages with cumulative vs instantaneous meanings kept distinct."""
    if classification["classification"] == "artifact_excluded":
        return None
    m = record.available_metrics or {}
    if record.level_id in ("straight", "l_shaped", "t_junction"):
        boarded = m.get("boarded_passengers")
        completed = m.get("completed_passengers")
        onboard_end = (
            boarded - completed
            if isinstance(boarded, (int, float)) and isinstance(completed, (int, float))
            else None
        )
        return [
            _stage("generated", "Generated", m.get("arrived_passengers"), "cumulative — passengers generated"),
            _stage("waiting", "Waiting", m.get("waiting_passengers"), "at end of run"),
            _stage("onboard", "Onboard", onboard_end, "at end (derived: boarded − completed)"),
            _stage("completed", "Completed", completed, "cumulative"),
            _stage("never_boarded", "Never Boarded", m.get("unboarded_passengers"), "at end of run"),
        ]
    if record.level_id == "level5":
        summary = (record.metadata or {}).get("passenger_summary")
        if not isinstance(summary, dict) or not summary:
            return None
        return [
            _stage("departed", "Departed", summary.get("departed_total"), "cumulative — entered simulation"),
            _stage("waiting", "Waiting", summary.get("still_waiting_at_end"), "at end of run"),
            _stage("onboard", "Onboard", summary.get("still_onboard_at_end"), "at end of run"),
            _stage("completed", "Completed", summary.get("completed_total"), "cumulative"),
            _stage("failed", "Failed / Removed", summary.get("failed_removed_total"), "cumulative"),
        ]
    return None  # Level 4 genuinely has no passenger journey.


def _percentile(sorted_values: list[float], q: float) -> float | None:
    """Linear-interpolation percentile (rank = q·(n−1)); None for empty input."""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    rank = q * (len(sorted_values) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(sorted_values) - 1)
    return float(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (rank - lo))


def compute_l13_passenger_service(output: dict[str, Any]) -> dict[str, Any]:
    """Per-stop waiting summary from a genuine L1-L3 SimulationOutput.

    Eligible population: passengers with status "completed" and numeric
    arrival/boarding times. Waiting per passenger = boarding − arrival
    (single boarding, no transfers in this engine); journey = alighting −
    arrival. Engine event times are in **minutes** and are converted to
    seconds (×60) here so every payload value is genuinely in seconds, as
    the key names state. Individual eligible observations are retained
    (``waiting_observations_s`` / ``journey_observations_s``) so the
    dashboard can build genuine histograms. Additive capture only —
    simulation behaviour unchanged.
    """
    passengers = output.get("passengers") or []
    waits: list[float] = []
    journeys: list[float] = []
    in_vehicle: list[float] = []
    per_stop: dict[str, list[float]] = {}
    excluded = 0  # completed but unusable event times
    incomplete = 0  # not completed (excluded from every average)
    unassigned_stop = 0  # eligible waits whose origin stop is unknown
    for p in passengers:
        if not isinstance(p, dict):
            continue
        if p.get("status") != "completed":
            incomplete += 1
            continue
        arr, board, alight = p.get("arrival_time_min"), p.get("boarding_time_min"), p.get("alighting_time_min")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (arr, board, alight)):
            excluded += 1
            continue
        # Engine times are minutes; payload contract is seconds (×60).
        wait = (float(board) - float(arr)) * 60.0
        journey = (float(alight) - float(arr)) * 60.0
        vehicle = (float(alight) - float(board)) * 60.0
        if wait < 0 or journey < 0 or vehicle < 0:
            excluded += 1
            continue
        waits.append(wait)
        journeys.append(journey)
        in_vehicle.append(vehicle)
        origin = p.get("origin_stop_id")
        if origin:
            per_stop.setdefault(str(origin), []).append(wait)
        else:
            unassigned_stop += 1
    waits_sorted = sorted(waits)
    journeys_sorted = sorted(journeys)
    return {
        "source": "engine passenger records (boarding/alighting times)",
        "time_unit": "seconds",
        "eligible_completed": len(waits),
        "waiting_observations_s": [round(v, 3) for v in waits],
        "journey_observations_s": [round(v, 3) for v in journeys],
        "excluded_incomplete": incomplete,
        "excluded_completed_unusable": excluded,
        "boarding_events_without_stop_assignment": unassigned_stop,
        "waiting_s": {
            "mean": round(sum(waits) / len(waits), 3) if waits else None,
            "median": (round(_percentile(waits_sorted, 0.5), 3) if waits_sorted else None),
            "p95": (round(_percentile(waits_sorted, 0.95), 3) if waits_sorted else None),
            "max": (round(max(waits), 3) if waits else None),
        },
        "journey_s": {
            "mean": round(sum(journeys) / len(journeys), 3) if journeys else None,
            "median": (round(_percentile(journeys_sorted, 0.5), 3) if journeys_sorted else None),
            "p95": (round(_percentile(journeys_sorted, 0.95), 3) if journeys_sorted else None),
        },
        "avg_in_vehicle_s": round(sum(in_vehicle) / len(in_vehicle), 3) if in_vehicle else None,
        "per_stop_waiting_s": {
            stop: {
                "mean_s": round(sum(vals) / len(vals), 3),
                "n": len(vals),
                "max_s": round(max(vals), 3),
            }
            for stop, vals in sorted(per_stop.items())
        },
    }


def _passenger_service_l5(record: RunRecord) -> dict[str, Any] | None:
    """Waiting/journey analytics from the run's own personinfo artefacts.

    Authoritative L5 source (D-1): per-journey total waiting is the sum of
    ride-stage `waitingTime` (cross-checked against stage timestamps).
    Per-stop grouping is per *boarding event*: the i-th ride stage is
    assigned to the i-th walk ``busStop`` in the run's demand XML for that
    passenger (the stop walked to before that ride). A transfer wait is
    therefore attributed to its own boarding stop, never to the journey
    origin, and is counted as unassigned when the demand XML does not
    prove a boarding stop for that leg.
    Returns None when artefacts are absent (→ dashboard shows Unavailable).
    """
    run_dir_raw = (record.metadata or {}).get("run_directory")
    if not run_dir_raw:
        return None
    personinfo_path = Path(str(run_dir_raw)) / "personinfo.xml"
    if not personinfo_path.is_file():
        return None
    import sys

    viewer_dir = (
        Path(__file__).resolve().parents[1]
        / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
    )
    if str(viewer_dir) not in sys.path:
        sys.path.insert(0, str(viewer_dir))
    try:
        from sumo_passenger_tracker import parse_personinfo_xml

        parsed = parse_personinfo_xml(personinfo_path)
    except Exception:
        return None

    # Ordered boarding stops per passenger from demand XML: every <walk>
    # carrying busStop is the walk to the stop boarded for the next ride.
    # The final egress walk carries no busStop and is ignored here.
    boarding_stops_by_person: dict[str, list[str]] = {}
    demand_path = Path(str(run_dir_raw)) / "passengers_demand.rou.xml"
    if demand_path.is_file():
        try:
            import xml.etree.ElementTree as ET

            for person in ET.parse(demand_path).getroot().findall("person"):
                stops = [
                    str(walk.attrib["busStop"])
                    for walk in person.findall("walk")
                    if walk.attrib.get("busStop")
                ]
                if stops:
                    boarding_stops_by_person[str(person.attrib.get("id", ""))] = stops
        except Exception:
            boarding_stops_by_person = {}

    waits: list[float] = []
    boarding_waits: list[float] = []
    journeys: list[float] = []
    in_vehicle: list[float] = []
    walking: list[float] = []
    per_stop: dict[str, list[float]] = {}
    unassigned_boarding_waits = 0
    assigned_boarding_waits = 0
    max_stage_diff = 0.0
    for rec in parsed.records:
        if not rec.completed or not rec.ride_stages:
            continue
        total_wait = 0.0
        journey_wait_ok = True
        boarding_stops = boarding_stops_by_person.get(rec.person_id, [])
        for idx, stage in enumerate(rec.ride_stages):
            if stage.waiting_time_s is not None:
                wait_s = float(stage.waiting_time_s)
                boarding_waits.append(wait_s)
                total_wait += wait_s
                if idx < len(boarding_stops):
                    per_stop.setdefault(boarding_stops[idx], []).append(wait_s)
                    assigned_boarding_waits += 1
                else:
                    # No demand-proven boarding stop for this leg (e.g. a
                    # transfer whose walk carries no busStop): never guess.
                    unassigned_boarding_waits += 1
            else:
                journey_wait_ok = False
        if journey_wait_ok:
            waits.append(total_wait)
        # Consistency: SUMO waitingTime attr vs stage-timestamp gap.
        first_ride = rec.ride_stages[0]
        walks_before = [w for w in rec.walk_stages if w.arrival_s is not None]
        if walks_before and first_ride.depart_s is not None and first_ride.waiting_time_s is not None:
            stage_wait = float(first_ride.depart_s) - float(walks_before[0].arrival_s)
            max_stage_diff = max(max_stage_diff, abs(stage_wait - float(first_ride.waiting_time_s)))
        if rec.duration_s is not None:
            journeys.append(float(rec.duration_s))
        ride_total = sum(float(s.duration_s) for s in rec.ride_stages if s.duration_s is not None)
        if rec.ride_stages:
            in_vehicle.append(ride_total)
        walk_total = sum(float(s.duration_s) for s in rec.walk_stages if s.duration_s is not None)
        if rec.walk_stages:
            walking.append(walk_total)

    waits_sorted = sorted(waits)
    journeys_sorted = sorted(journeys)
    return {
        "source": "personinfo.xml run artefacts (SUMO waitingTime, cross-checked vs stage timestamps)",
        "time_unit": "seconds",
        "eligible_completed": len(waits),
        "waiting_observations_s": [round(v, 3) for v in waits],
        "journey_observations_s": [round(v, 3) for v in journeys],
        "waiting_s": {
            "mean": round(sum(waits) / len(waits), 3) if waits else None,
            "median": (round(_percentile(waits_sorted, 0.5), 3) if waits_sorted else None),
            "p95": (round(_percentile(waits_sorted, 0.95), 3) if waits_sorted else None),
            "max": (round(max(waits), 3) if waits else None),
        },
        "avg_wait_per_boarding_s": round(sum(boarding_waits) / len(boarding_waits), 3) if boarding_waits else None,
        "boarding_events": len(boarding_waits),
        "journey_s": {
            "mean": round(sum(journeys) / len(journeys), 3) if journeys else None,
            "median": (round(_percentile(journeys_sorted, 0.5), 3) if journeys_sorted else None),
            "p95": (round(_percentile(journeys_sorted, 0.95), 3) if journeys_sorted else None),
        },
        "avg_in_vehicle_s": round(sum(in_vehicle) / len(in_vehicle), 3) if in_vehicle else None,
        "avg_walking_s": round(sum(walking) / len(walking), 3) if walking else None,
        "per_stop_waiting_s": {
            stop: {
                "mean_s": round(sum(vals) / len(vals), 3),
                "n": len(vals),
                "max_s": round(max(vals), 3),
            }
            for stop, vals in sorted(per_stop.items())
        },
        "waiting_attr_vs_stage_max_diff_s": round(max_stage_diff, 3),
        "origin_join_available": bool(boarding_stops_by_person),
        "per_stop_grouping": (
            "per boarding event: i-th ride stage assigned to i-th demand-XML "
            "walk busStop for that passenger; transfer waits are never "
            "assigned to the journey origin"
        ),
        "per_stop_assigned_boarding_events": assigned_boarding_waits,
        "boarding_events_without_stop_assignment": unassigned_boarding_waits,
    }


def _bus_performance(record: RunRecord) -> dict[str, Any] | None:
    """Per-bus/line performance from the run's own SUMO artefacts (if present)."""
    run_dir_raw = (record.metadata or {}).get("run_directory")
    if not run_dir_raw:
        return None
    run_dir = Path(str(run_dir_raw))
    buses: dict[str, dict[str, Any]] = {}

    def _ensure(bus_id: str) -> dict[str, Any]:
        return buses.setdefault(bus_id, {
            "bus_id": bus_id,
            "line": bus_id.split("_")[0],
            "boardings": 0,
            "avg_ride_duration_s": None,
            "passenger_seconds": None,
            "trip_duration_s": None,
            "avg_speed_kmh": None,
        })

    try:
        tripinfo = run_dir / "tripinfo.xml"
        if tripinfo.is_file():
            import xml.etree.ElementTree as ET

            # Real SUMO output uses <tripinfo> elements under <tripinfos>;
            # <vehicle> is accepted for compatibility with older fixtures.
            _root = ET.parse(tripinfo).getroot()
            _veh_elems = _root.findall("tripinfo") + _root.findall("vehicle")
            for veh in _veh_elems:
                bus_id = str(veh.attrib.get("id", ""))
                if not bus_id.startswith(("B1_", "B2_", "B3_")):
                    continue
                entry = _ensure(bus_id)
                duration = veh.attrib.get("duration")
                length = veh.attrib.get("routeLength")
                if duration is not None:
                    entry["trip_duration_s"] = round(float(duration), 1)
                    if length is not None and float(duration) > 0:
                        entry["avg_speed_kmh"] = round(float(length) / float(duration) * 3.6, 1)
    except Exception:
        pass

    personinfo = run_dir / "personinfo.xml"
    if personinfo.is_file():
        try:
            import sys

            viewer_dir = (
                Path(__file__).resolve().parents[1]
                / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
            )
            if str(viewer_dir) not in sys.path:
                sys.path.insert(0, str(viewer_dir))
            from sumo_passenger_tracker import parse_personinfo_xml

            parsed = parse_personinfo_xml(personinfo)
            durations: dict[str, list[float]] = {}
            for rec in parsed.records:
                for stage in rec.ride_stages:
                    vehicle = stage.vehicle_id
                    if vehicle and vehicle.startswith(("B1_", "B2_", "B3_")):
                        entry = _ensure(str(vehicle))
                        entry["boardings"] += 1
                        if stage.duration_s is not None:
                            durations.setdefault(str(vehicle), []).append(float(stage.duration_s))
            for bus_id, values in durations.items():
                if values:
                    buses[bus_id]["avg_ride_duration_s"] = round(sum(values) / len(values), 1)
                    buses[bus_id]["passenger_seconds"] = round(sum(values), 1)
        except Exception:
            pass

    # Buses that stopped but never boarded anyone (e.g. B2_2 in the audited
    # run: stop events present, zero loaded persons) must appear with
    # boardings=0 rather than being silently omitted. stopinfo.xml is the
    # genuine evidence that such a bus entered service.
    try:
        stopinfo = run_dir / "stopinfo.xml"
        if stopinfo.is_file():
            import xml.etree.ElementTree as ET

            for row in ET.parse(stopinfo).getroot().findall("stopinfo"):
                bus_id = str(row.attrib.get("id", ""))
                if bus_id.startswith(("B1_", "B2_", "B3_")):
                    _ensure(bus_id)
    except Exception:
        pass

    for entry in buses.values():
        if entry["boardings"] == 0:
            # No ride stages => no passenger-seconds. Genuine zero, not
            # unavailable; avg ride duration/speed stay None (no trips).
            entry["passenger_seconds"] = 0.0

    if not buses:
        return None
    lines: dict[str, dict[str, Any]] = {}
    for entry in buses.values():
        line = lines.setdefault(entry["line"], {
            "line": entry["line"], "buses": 0, "boardings": 0,
        })
        line["buses"] += 1
        line["boardings"] += int(entry["boardings"])
    return {
        "buses": [buses[k] for k in sorted(buses)],
        "lines": [lines[k] for k in sorted(lines)],
    }


def passenger_series_from_personinfo(personinfo_path: str | Path) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Reconstruct waiting/onboard step series from SUMO personinfo stages.

    Genuine artefact derivation (no fabrication): waiting interval is
    [first walk arrival, first ride departure], onboard interval is
    [ride departure, ride arrival], per completed/started journey in the
    file. Returns aligned step points [(t, waiting)], [(t, onboard)].
    """
    import sys

    viewer_dir = (
        Path(__file__).resolve().parents[1]
        / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
    )
    if str(viewer_dir) not in sys.path:
        sys.path.insert(0, str(viewer_dir))
    from sumo_passenger_tracker import parse_personinfo_xml

    parsed = parse_personinfo_xml(Path(personinfo_path))
    events: list[tuple[float, int, int]] = []  # (t, d_waiting, d_onboard)
    for rec in parsed.records:
        if not rec.ride_stages:
            continue
        ride = rec.ride_stages[0]
        if ride.depart_s is None or ride.arrival_s is None:
            continue
        walk_start = float(ride.depart_s)
        for walk in rec.walk_stages:
            if walk.arrival_s is not None and float(walk.arrival_s) <= walk_start:
                walk_start = float(walk.arrival_s)
                break
        events.append((walk_start, 1, 0))
        events.append((float(ride.depart_s), -1, 1))
        events.append((float(ride.arrival_s), 0, -1))
    events.sort(key=lambda e: e[0])
    waiting_points: list[tuple[float, float]] = []
    onboard_points: list[tuple[float, float]] = []
    waiting = onboard = 0
    for t, dw, do in events:
        waiting = max(0, waiting + dw)
        onboard = max(0, onboard + do)
        waiting_points.append((t, float(waiting)))
        onboard_points.append((t, float(onboard)))
    return waiting_points, onboard_points


def build_run_view(record: RunRecord) -> dict[str, Any]:
    """Build the complete Run Results view-model for one persisted record."""
    classification = classify_record(record)
    level_def = LEVEL_BY_ID.get(record.level_id)
    level_name = level_def.display_name if level_def else record.level_id
    groups: list[dict[str, Any]] = []

    if classification["classification"] == "artifact_excluded":
        pass  # No KPI groups for artefacts by design.
    elif record.level_id in ("straight", "l_shaped", "t_junction"):
        for title, specs in _KPIS_L13:
            groups.append({
                "title": title,
                "cards": [_card(record, k, label, unit) for k, label, unit in specs],
            })
        groups.append({
            "title": "Not Recorded in Run Records",
            "cards": [
                {
                    "key": "avg_signal_delay_s", "label": "Average Signal Waiting Time",
                    "unit": " s", "raw": None, "display": "Unavailable",
                    "state": "unavailable",
                    "note": "Computed live in-session only; not stored in run records.",
                },
                {
                    "key": "avg_dwell_s", "label": "Average Stop Dwell Time",
                    "unit": " s", "raw": None, "display": "Unavailable",
                    "state": "unavailable",
                    "note": "Computed live in-session only; not stored in run records.",
                },
            ],
        })
    elif record.level_id == "x_junction" and classification["genuine_l4"]:
        for title, specs in _KPIS_L4:
            groups.append({
                "title": title,
                "cards": [_card(record, k, label, unit) for k, label, unit in specs],
            })
        headways = record.available_metrics.get("route_headways") or {}
        if isinstance(headways, dict) and headways:
            cards = []
            for route in ("R1", "R2", "R3"):
                entry = headways.get(route) or {}
                jct_avg = entry.get("jct_avg") if isinstance(entry, dict) else None
                cards.append({
                    "key": f"headway_{route}",
                    "label": f"{route} Junction Headway (avg)",
                    "unit": " min",
                    "raw": jct_avg,
                    "display": (f"{float(jct_avg):,.2f} min" if isinstance(jct_avg, (int, float)) else "Unavailable"),
                    "state": "available" if isinstance(jct_avg, (int, float)) else "unavailable",
                    "note": "" if isinstance(jct_avg, (int, float)) else "No junction entries yet in this snapshot.",
                })
            groups.append({"title": "Route Headways", "cards": cards})
        groups.append({
            "title": "Passenger Demand",
            "cards": [
                _not_simulated_card("avg_waiting_time_min", "Average Passenger Waiting Time", " min"),
                _not_simulated_card("avg_journey_time_min", "Average Passenger Journey Time", " min"),
                _not_simulated_card("completed_passengers", "Completed Passengers", ""),
            ],
        })
    elif record.level_id == "level5":
        for title, specs in _KPIS_L5:
            groups.append({
                "title": title,
                "cards": [_card(record, k, label, unit) for k, label, unit in specs],
            })
        summary = (record.metadata or {}).get("passenger_summary")
        if isinstance(summary, dict) and summary:
            acct_specs = [
                ("departed_total", "Departed Passengers (cumulative)", ""),
                ("completed_total", "Completed Passengers", ""),
                ("failed_removed_total", "Failed / Removed Passengers", ""),
                ("still_waiting_at_end", "Still Waiting (at end)", ""),
                ("still_onboard_at_end", "Still Onboard (at end)", ""),
                ("still_walking_at_end", "Still Walking (at end)", ""),
            ]
            cards = []
            for key, label, unit in acct_specs:
                raw = summary.get(key)
                if isinstance(raw, (int, float)):
                    cards.append({
                        "key": key, "label": label, "unit": unit, "raw": raw,
                        "display": _fmt_value(raw), "state": "available", "note": "",
                    })
                else:
                    cards.append({
                        "key": key, "label": label, "unit": unit, "raw": None,
                        "display": "Unavailable", "state": "unavailable",
                        "note": "Not recorded in passenger summary.",
                    })
            for key, label, unit in (
                ("completed_avg_journey_s", "Average Journey Time (completed)", " s"),
                ("completed_avg_wait_s", "Average Waiting Time (completed)", " s"),
            ):
                raw = summary.get(key)
                if isinstance(raw, (int, float)):
                    cards.append({
                        "key": key, "label": label, "unit": unit, "raw": raw,
                        "display": _fmt_value(raw) + unit, "state": "available", "note": "",
                    })
                else:
                    cards.append({
                        "key": key, "label": label, "unit": unit, "raw": None,
                        "display": "Unavailable", "state": "unavailable",
                        "note": "Requires verified individual boarding/alighting for every completed passenger.",
                    })
            recon = summary.get("reconciliation_complete")
            cards.append({
                "key": "reconciliation_complete", "label": "Passenger Accounting Reconciled",
                "unit": "", "raw": recon,
                "display": ("Yes" if recon else "No") if isinstance(recon, bool) else "Unavailable",
                "state": "available" if isinstance(recon, bool) else "unavailable",
                "note": "Walking may be derived as a residual; see Live Monitor tooltip definition.",
            })
            _dep = summary.get("departed_total")
            _comp = summary.get("completed_total")
            if isinstance(_dep, (int, float)) and float(_dep) > 0 and isinstance(_comp, (int, float)):
                _rate = 100.0 * float(_comp) / float(_dep)
                cards.append({
                    "key": "completion_rate", "label": "Derived — Passenger Cohort Completion Rate",
                    "unit": " %", "raw": round(_rate, 1),
                    "display": f"{_rate:.1f}%", "state": "available",
                    "note": "Derived: completed ÷ departed passengers in this record. "
                            "Passenger cohort completion is not simulation duration completion.",
                })
            else:
                cards.append({
                    "key": "completion_rate", "label": "Derived — Passenger Cohort Completion Rate",
                    "unit": " %", "raw": None, "display": "Unavailable",
                    "state": "unavailable",
                    "note": "No departed passengers recorded — denominator invalid.",
                })
            groups.append({"title": "Passenger Accounting", "cards": cards})

    # Aggregate-only bar chart data (never time-series: none is persisted).
    chart_bars: list[dict[str, Any]] = []
    for group in groups:
        for card in group["cards"]:
            if isinstance(card.get("raw"), (int, float)) and not isinstance(card.get("raw"), bool):
                chart_bars.append({
                    "label": card["label"],
                    "value": float(card["raw"]),
                    "display": card["display"],
                })
    chart_bars = chart_bars[:6]

    return {
        "run_id": record.run_id,
        "level_id": record.level_id,
        "level_name": level_name,
        "scenario_id": record.scenario_id,
        "scenario_label": scenario_label(record),
        "status": record.completion_status,
        "classification": classification["classification"],
        "genuine_l4": classification["genuine_l4"],
        "reasons": classification["reasons"],
        "seed": _seed_of(record),
        "started_at_utc": record.started_at_utc,
        "ended_at_utc": record.ended_at_utc,
        "duration_s": record.duration_s,
        "config_summary": _config_summary(record, classification),
        "provenance_engine": (record.provenance or {}).get("engine", "—"),
        "groups": groups,
        "findings": _findings(record, classification, groups),
        "chart": {"title": "Selected Aggregate Metrics", "bars": chart_bars},
        "journey_flow": _journey_flow(record, classification),
        "bus_performance": _bus_performance(record) if record.level_id == "level5" else None,
        "passenger_service": (
            _passenger_service_l5(record)
            if record.level_id == "level5"
            else None
            if record.level_id == "x_junction"  # L4: passenger demand Not simulated
            else (
                (record.available_metrics or {}).get("passenger_service")
                if isinstance((record.available_metrics or {}).get("passenger_service"), dict)
                else None
            )
        ),
    }


def format_minutes(seconds: Any) -> str:
    """Format seconds as e.g. '2.5 min'; non-numeric -> 'Unavailable'."""
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool):
        return "Unavailable"
    return f"{float(seconds) / 60.0:.1f} min"


def passenger_hero_values(view: dict, svc: dict | None) -> dict[str, Any]:
    """Hero values from the W view-model contract (seconds internally).

    Source priority: artefact/captured passenger_service payload, then
    persisted record averages (labelled via ``*_source``).
    Averages from queue snapshots are never used.
    """
    cards = {c["key"]: c.get("raw") for g in view["groups"] for c in g["cards"]}

    def _num(key: str) -> float | None:
        v = cards.get(key)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    out: dict[str, Any] = {
        "avg_wait_s": None, "avg_wait_source": "unavailable",
        "avg_journey_s": None, "avg_journey_source": "unavailable",
        "p95_wait_s": None, "median_wait_s": None, "max_wait_s": None,
        "journey_median_s": None, "journey_p95_s": None,
        "avg_in_vehicle_s": None, "avg_walking_s": None,
        "eligible": None, "completed": None, "departed": None,
        "completion_rate_pct": None,
        "peak_queue": _num("peak_waiting_queue"),
    }
    if isinstance(svc, dict):
        w = svc.get("waiting_s") or {}
        j = svc.get("journey_s") or {}
        if isinstance(w.get("mean"), (int, float)):
            out["avg_wait_s"] = float(w["mean"]); out["avg_wait_source"] = "passenger_service"
        if isinstance(j.get("mean"), (int, float)):
            out["avg_journey_s"] = float(j["mean"]); out["avg_journey_source"] = "passenger_service"
        for dest, src in (("p95_wait_s", w.get("p95")), ("median_wait_s", w.get("median")),
                          ("max_wait_s", w.get("max")), ("journey_median_s", j.get("median")),
                          ("journey_p95_s", j.get("p95"))):
            if isinstance(src, (int, float)):
                out[dest] = float(src)
        if isinstance(svc.get("avg_in_vehicle_s"), (int, float)):
            out["avg_in_vehicle_s"] = float(svc["avg_in_vehicle_s"])
        if isinstance(svc.get("avg_walking_s"), (int, float)):
            out["avg_walking_s"] = float(svc["avg_walking_s"])
        if isinstance(svc.get("eligible_completed"), (int, float)):
            out["eligible"] = int(svc["eligible_completed"])
    if out["avg_wait_s"] is None:
        v = _num("avg_waiting_time_min")
        if v is not None:
            out["avg_wait_s"] = v * 60.0; out["avg_wait_source"] = "persisted record average"
        else:
            v = _num("completed_avg_wait_s")
            if v is not None:
                out["avg_wait_s"] = v; out["avg_wait_source"] = "tracker completed average"
    if out["avg_journey_s"] is None:
        v = _num("avg_journey_time_min")
        if v is not None:
            out["avg_journey_s"] = v * 60.0; out["avg_journey_source"] = "persisted record average"
        else:
            v = _num("completed_avg_journey_s")
            if v is not None:
                out["avg_journey_s"] = v; out["avg_journey_source"] = "tracker completed average"
    if out["journey_p95_s"] is None:
        v = _num("p95_journey_time_min")
        if v is not None:
            out["journey_p95_s"] = v * 60.0
    flow = {s["key"]: s.get("raw") for s in (view.get("journey_flow") or [])}
    for key in ("completed",):
        if isinstance(flow.get(key), (int, float)):
            out["completed"] = int(flow[key])
    for key in ("departed", "generated"):
        if isinstance(flow.get(key), (int, float)):
            out["departed"] = int(flow[key])
            break
    if out["completed"] is None and _num("completed_passengers") is not None:
        out["completed"] = int(_num("completed_passengers"))  # type: ignore[arg-type]
    if out["departed"] is None and _num("arrived_passengers") is not None:
        out["departed"] = int(_num("arrived_passengers"))  # type: ignore[arg-type]
    if out["eligible"] is None and out["completed"] is not None:
        out["eligible"] = out["completed"]
    if out["departed"] and out["departed"] > 0 and out["completed"] is not None:
        out["completion_rate_pct"] = 100.0 * out["completed"] / out["departed"]
    return out


def stop_display_name(stop_id: str) -> str:
    """Approved passenger-facing station name for display labels only.

    Internal stop IDs remain untouched in all calculations/records;
    unknown IDs fall back to the original ID (never a wrong name).
    """
    try:
        from .transit_data import station_display_name as _approved

        return _approved(str(stop_id), str(stop_id))
    except Exception:
        return str(stop_id)


def stop_waiting_rows(svc: dict | None) -> list[tuple[str, float, int]]:
    """(stop, mean waiting minutes, n) sorted by mean descending."""
    if not isinstance(svc, dict):
        return []
    per_stop = svc.get("per_stop_waiting_s") or {}
    rows = []
    for stop, vals in per_stop.items():
        if isinstance(vals, dict) and isinstance(vals.get("mean_s"), (int, float)) and isinstance(vals.get("n"), (int, float)):
            rows.append((str(stop), float(vals["mean_s"]) / 60.0, int(vals["n"])))
    rows.sort(key=lambda r: (-r[1], r[0]))
    return rows


def top_stop_rows(svc: dict | None, limit: int = 5) -> list[tuple[str, float, int]]:
    """Exactly the `limit` highest average waits (fewer if unavailable)."""
    return stop_waiting_rows(svc)[:limit]


def waiting_histogram_bins(observations_s: list[float]) -> list[tuple[str, int, float]]:
    """Spec bins (minutes): 0–2, >2–5, >5–8, >8–12, >12. Returns (label, count, pct)."""
    edges = [(0.0, 120.0, "0–2 min"), (120.0, 300.0, ">2–5 min"), (300.0, 480.0, ">5–8 min"),
             (480.0, 720.0, ">8–12 min"), (720.0, float("inf"), ">12 min")]
    total = len(observations_s)
    out = []
    for lo, hi, label in edges:
        if hi == float("inf"):
            c = sum(1 for v in observations_s if float(v) > lo)
        elif lo == 0.0:
            c = sum(1 for v in observations_s if lo <= float(v) <= hi)
        else:
            c = sum(1 for v in observations_s if lo < float(v) <= hi)
        out.append((label, c, (100.0 * c / total) if total else 0.0))
    return out


def journey_histogram_bins(observations_s: list[float], buckets: int = 8) -> list[tuple[str, int]]:
    """Equal-width bins over the observed journey range; labels in minutes."""
    if not observations_s:
        return []
    vals = [float(v) for v in observations_s]
    lo, hi = min(vals), max(vals)
    if hi <= lo:
        return [(f"{lo / 60.0:.1f} min", len(vals))]
    width = (hi - lo) / buckets
    counts = [0] * buckets
    for v in vals:
        counts[min(buckets - 1, int((v - lo) / width))] += 1
    return [
        (f"{(lo + i * width) / 60.0:.1f}–{(lo + (i + 1) * width) / 60.0:.1f}", counts[i])
        for i in range(buckets)
    ]


def concise_findings(view: dict, svc: dict | None) -> list[tuple[str, str]]:
    """≤3 evidence-based statements generated from this run's metrics.

    Returns (dot_colour_key, text) pairs. No thresholds are invented:
    statements only restate recorded values and their sample counts.
    Level 5 uses the Step-1 priority order (waiting share, worst stop
    with n>=3, run coverage); all other levels keep the previous logic.
    """
    out: list[tuple[str, str]] = []
    hero = passenger_hero_values(view, svc)
    comp, dep = hero["completed"], hero["departed"]

    def _l5_duration_pair() -> tuple[float | None, float | None]:
        metrics = {c["key"]: c.get("raw") for g in view["groups"] for c in g["cards"]}
        sim_s, cfg_dur = metrics.get("sim_time_s"), None
        for label, value in view.get("config_summary") or []:
            if "duration" in str(label).lower():
                try:
                    cfg_dur = float(str(value).replace(",", "").split()[0])
                except (ValueError, IndexError):
                    cfg_dur = None
        return (float(sim_s) if isinstance(sim_s, (int, float)) else None, cfg_dur)

    if view["level_id"] == "level5":
        fmt = format_minutes
        wait_s, journey_s = hero["avg_wait_s"], hero["avg_journey_s"]
        veh_s, walk_s = hero["avg_in_vehicle_s"], hero["avg_walking_s"]
        if wait_s is not None and journey_s is not None and float(journey_s) > 0:
            if (veh_s is not None and float(veh_s) > float(wait_s)) or (walk_s is not None and float(walk_s) > float(wait_s)):
                _parts = [f"{fmt(wait_s)} waiting"]
                if veh_s is not None:
                    _parts.append(f"{fmt(veh_s)} on the bus")
                if walk_s is not None:
                    _parts.append(f"{fmt(walk_s)} walking")
                out.append(("amber", "On average, a journey is " + ", ".join(_parts) + "."))
            else:
                _share = round(100.0 * float(wait_s) / float(journey_s))
                out.append(("amber", f"Waiting is the largest part of the journey: {_share}% of the "
                                     f"average {fmt(journey_s)} ({fmt(wait_s)} waiting)."))
        _rows_n3 = [r for r in stop_waiting_rows(svc) if r[2] >= 3]
        if _rows_n3:
            _stop, _mean_min, _n = _rows_n3[0]
            out.append(("amber", f"Longest average wait: {stop_display_name(_stop)} at {_mean_min:.1f} min ({_n} passengers)."))
        _sim_s, _cfg_dur = _l5_duration_pair()
        if _sim_s is not None and _cfg_dur and float(_cfg_dur) > 0:
            if float(_sim_s) < float(_cfg_dur):
                out.append(("muted", f"The run stopped at {100.0 * float(_sim_s) / float(_cfg_dur):.1f}% of the "
                                     f"configured time, so these results cover the first {float(_sim_s) / 60.0:.1f} min only."))
            elif dep and comp is not None and float(comp) >= float(dep):
                out.append(("teal", f"All {int(dep)} passengers completed their journeys."))
        return out[:3]

    if dep and comp is not None:
        if comp >= dep:
            out.append(("teal", f"All {dep} eligible passengers completed their journeys "
                                 f"(passenger cohort complete)."))
        else:
            out.append(("amber", f"{comp} of {dep} departed passengers completed; "
                                 f"{dep - comp} had not completed when the run ended."))
    rows = stop_waiting_rows(svc)
    if rows:
        stop, mean_min, n = rows[0]
        text = f"Highest average waiting time was at {stop_display_name(stop)} ({mean_min:.1f} min, n={n})."
        if n <= 2:
            text += " Low observation count — interpret its average cautiously."
        out.append(("amber", text))
    if view["level_id"] == "x_junction":
        out.append(("muted", "Deterministic timetable results; passenger demand is not simulated at Level 4."))
    return out[:3]


def completion_progress(view: dict) -> tuple[str, str, str] | None:
    flow = view.get("journey_flow") or []
    by_key = {s["key"]: s for s in flow}
    suffix = "passenger journeys completed"
    _done = by_key.get("completed", {}).get("raw")
    _total = None
    for _k in ("departed", "generated"):
        if _k in by_key:
            _total = by_key[_k].get("raw")
            break
    if isinstance(_done, (int, float)) and isinstance(_total, (int, float)) and _total > 0 and float(_done) >= float(_total):
        suffix = "passenger cohort complete"
    if "completed" in by_key and "departed" in by_key:
        done = by_key["completed"]["raw"]
        total = by_key["departed"]["raw"]
        if isinstance(done, (int, float)) and isinstance(total, (int, float)) and total > 0:
            return (f"{done:.0f}", f"{total:.0f}", f"passenger journeys completed · {suffix}")
    if "completed" in by_key and "generated" in by_key:
        done = by_key["completed"]["raw"]
        total = by_key["generated"]["raw"]
        if isinstance(done, (int, float)) and isinstance(total, (int, float)) and total > 0:
            return (f"{done:.0f}", f"{total:.0f}", f"passengers completed of generated · {suffix}")
    metrics = {}
    for group in view["groups"]:
        for card in group["cards"]:
            metrics[card["key"]] = card.get("raw")
    done = metrics.get("completed_trips")
    total = metrics.get("departed_trips_by_time")
    if isinstance(done, (int, float)) and isinstance(total, (int, float)) and total > 0:
        return (f"{done:.0f}", f"{total:.0f}", f"bus trips completed of departed · {suffix}")
    return None


def export_record_json(record: RunRecord, path: Path) -> Path:
    """Export the persisted record verbatim as JSON (values preserved)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(asdict(record), indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )
    return path


def export_metrics_csv(record: RunRecord, view: dict[str, Any], path: Path) -> Path:
    """Export flattened KPI rows (value + metric_status) as CSV."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["metric_key", "label", "value", "unit", "state", "note"])
        for group in view["groups"]:
            for card in group["cards"]:
                writer.writerow([
                    card["key"],
                    card["label"],
                    "" if card["raw"] is None else card["raw"],
                    card["unit"].strip(),
                    card["state"],
                    card.get("note", ""),
                ])
    return path
