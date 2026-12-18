"""P2.6.1 Run Results: classification, KPI honesty, findings, export.

All records are seeded into a temporary isolated RunStore; the production
database is never touched.
"""

from __future__ import annotations

import csv
import json
import tkinter as tk

import pytest

pytest.importorskip("tkinter")

from platform_shell.contracts import RunRecord  # noqa: E402
from platform_shell.pages import AnalyticsDashboardPage  # noqa: E402
from platform_shell.run_results import (  # noqa: E402
    build_run_view,
    classify_record,
    export_metrics_csv,
    export_record_json,
)
from platform_shell.run_store import RunStore, metric_states  # noqa: E402


def _finish(store, level, status, metrics, *, scenario="S0", config=None, metadata=None, states=None):
    rec = store.create_run(
        level,
        scenario_id=scenario,
        run_configuration=config or {},
        metadata=metadata or {},
        provenance={"engine": "test-fixture"},
    )
    return store.finish_run(
        rec.run_id,
        status,
        available_metrics=metrics,
        metric_status=states if states is not None else metric_states(metrics),
        metadata=metadata or {},
    )


@pytest.fixture()
def store(tmp_path):
    return RunStore(tmp_path / "results.sqlite3", recover_orphans=False)


def _l1_completed(store):
    metrics = {
        "completed_passengers": 0,  # genuine zero must stay zero
        "arrived_passengers": 30,
        "boarded_passengers": 33,
        "waiting_passengers": 3,
        "unboarded_passengers": 2,
        "avg_waiting_time_min": 7.5,
        "avg_journey_time_min": 38.0,
        "avg_bus_delay_min": 0.04,
        "headway_cv": 0.5,
        "load_factor": 0.21,
        "avg_passenger_queue": 1.8,
        "avg_in_vehicle_time_min": 30.5,
    }
    return _finish(
        store, "straight", "completed", metrics, scenario="S0",
        config={
            "simulation": {"base_seed": 142, "duration_min": 180},
            "fleet": {"fleet_size": 6, "operating_speed_kmh": 30},
        },
    )


def _l5_stopped(store):
    metrics = {
        "sim_time_s": 500.0,
        "inserted_total": 900,
        "arrived_total": 800,
        "collisions_total": 2,
        "peak_waiting_queue": 40,
        "peak_bus_occupancy": 31,
        "active_cars": 20,
        "active_buses": 4,
    }
    summary = {
        "departed_total": 82,
        "completed_total": 15,
        "failed_removed_total": 0,
        "still_waiting_at_end": 42,
        "still_onboard_at_end": 21,
        "still_walking_at_end": 4,
        "reconciliation_complete": True,
        "completed_avg_journey_s": 900.0,
        "completed_avg_wait_s": None,
    }
    return _finish(
        store, "level5", "stopped", metrics, scenario="S3",
        config={
            "profile_id": "j2_accepted_v5", "seed": 42,
            "passengers_enabled": True, "simulation_duration_s": 7200,
        },
        metadata={"passenger_summary": summary, "passenger_mode": "ON"},
        states={k: "invalid_incomplete" for k in metrics},
    )


def _l5_completed(store):
    metrics = {
        "sim_time_s": 1500.0,
        "inserted_total": 1200,
        "arrived_total": 1150,
        "collisions_total": 0,
        "teleports_total": 0,
        "car_mean_speed_mps": 8.25,
        "car_mean_wait_s": 3.5,
        "peak_waiting_queue": 37,
        "peak_bus_occupancy": 27,
        "active_cars": 12,
        "active_buses": 6,
        "mean_step_callback_duration_s": 0.01,
        "p95_step_callback_duration_s": 0.02,
        "passenger_query_overhead_s": 1.2,
        "tracker_overhead_s": 0.3,
    }
    summary = {
        "departed_total": 10,
        "completed_total": 10,
        "failed_removed_total": 0,
        "still_waiting_at_end": 0,
        "still_onboard_at_end": 0,
        "still_walking_at_end": 0,
        "reconciliation_complete": True,
        "completed_avg_journey_s": 800.0,
        "completed_avg_wait_s": 240.0,
    }
    return _finish(
        store, "level5", "completed", metrics, scenario="S3",
        config={
            "profile_id": "j2_accepted_v5", "seed": 42,
            "passengers_enabled": True, "simulation_duration_s": 1500,
        },
        metadata={"passenger_summary": summary, "passenger_mode": "ON"},
    )


def _l4_genuine(store):
    metrics = {
        "total_buses": 6,
        "active_buses": 2,
        "layover_buses": 4,
        "signal_waiting_buses": 0,
        "completed_trips": 12,
        "departed_trips_by_time": 20,
        "eligible_signal_entries": 18,
        "avg_signal_wait_s": 8.4,
        "min_layover_min": 4.5,
        "completed_layover_count": 9,
        "route_status": {"R1": {"in_transit": 1, "dwelling": 0, "layover": 1}},
        "route_headways": {
            "R1": {"jct_avg": 25.0, "jct_min": 24.0, "jct_max": 26.0},
            "R2": {"jct_avg": None},
            "R3": {"jct_avg": 25.5},
        },
    }
    return _finish(
        store, "x_junction", "completed", metrics, scenario=None,
        config={"model": "deterministic_timetable", "horizon_min": 180.0},
        metadata={"source": "level4_deterministic_playback"},
    )


def _l4_polluted(store):
    metrics = {"completed_passengers": 36, "avg_waiting_time_min": 7.76}
    return _finish(
        store, "x_junction", "completed", metrics, scenario="S0",
        config={"simulation": {"base_seed": 142, "duration_min": 180}, "demand": {}},
    )


def _all_cards(view):
    return [c for g in view["groups"] for c in g["cards"]]


def test_valid_completed_run_selection_and_zero_preserved(store):
    rec = _l1_completed(store)
    view = build_run_view(rec)
    assert view["classification"] == "valid_completed"
    assert view["seed"] == 142
    cards = {c["key"]: c for c in _all_cards(view)}
    assert cards["completed_passengers"]["display"] == "0"
    assert cards["completed_passengers"]["state"] == "available"
    assert cards["avg_waiting_time_min"]["display"].startswith("7.50")


def test_missing_metrics_are_unavailable_not_zero(store):
    rec = _l1_completed(store)
    view = build_run_view(rec)
    cards = {c["key"]: c for c in _all_cards(view)}
    assert cards["avg_signal_delay_s"]["display"] == "Unavailable"
    assert "not stored" in cards["avg_signal_delay_s"]["note"]


def test_stopped_and_failed_classification(store):
    stopped = _l5_stopped(store)
    assert classify_record(stopped)["classification"] == "partial_stopped"
    view = build_run_view(stopped)
    assert view["classification"] == "partial_stopped"
    texts = " ".join(f["text"] for f in view["findings"])
    assert "stopped before completion" in texts
    cards = {c["key"]: c for c in _all_cards(view)}
    assert cards["peak_waiting_queue"]["state"] == "invalid_incomplete"
    assert cards["peak_waiting_queue"]["display"].startswith("40")

    failed = _finish(store, "straight", "failed", {})
    assert classify_record(failed)["classification"] == "failed"
    fview = build_run_view(failed)
    assert any("failed" in f["text"].lower() for f in fview["findings"])


def test_level4_artifact_excluded_and_genuine_not_simulated(store):
    polluted = _l4_polluted(store)
    info = classify_record(polluted)
    assert info["classification"] == "artifact_excluded"
    view = build_run_view(polluted)
    assert view["groups"] == []
    assert any("artefact" in f["text"] for f in view["findings"])
    assert view["chart"]["bars"] == []

    genuine = _l4_genuine(store)
    gview = build_run_view(genuine)
    assert gview["classification"] == "valid_completed"
    assert gview["genuine_l4"] is True
    cards = {c["key"]: c for c in _all_cards(gview)}
    assert cards["avg_waiting_time_min"]["display"] == "Not simulated"
    assert cards["completed_passengers"]["state"] == "not_simulated"
    assert cards["completed_trips"]["display"] == "12"
    assert cards["headway_R1"]["display"].startswith("25")
    texts = " ".join(f["text"] for f in gview["findings"])
    assert "not simulated in Level 4" in texts
    assert "4.50" in texts  # short-layover warning traces to persisted metric


def test_level5_completed_genuine_metrics_and_accounting(store):
    rec = _l5_completed(store)
    view = build_run_view(rec)
    assert view["classification"] == "valid_completed"
    cards = {c["key"]: c for c in _all_cards(view)}
    assert cards["departed_total"]["display"] == "10"
    assert cards["completed_avg_journey_s"]["display"].startswith("800")
    assert cards["reconciliation_complete"]["display"] == "Yes"
    # Only the informational cohort-complete finding fires on a clean run.
    assert [f["text"] for f in view["findings"]] == [
        "All 10 departed passengers completed their journeys (passenger cohort complete)."
    ]


def test_level5_incomplete_accounting_and_findings(store):
    rec = _l5_stopped(store)
    view = build_run_view(rec)
    cards = {c["key"]: c for c in _all_cards(view)}
    assert cards["still_waiting_at_end"]["display"] == "42"
    # avg wait unavailable: not every completed passenger had verified wait.
    assert cards["completed_avg_wait_s"]["display"] == "Unavailable"
    texts = " ".join(f["text"] for f in view["findings"])
    assert "2 collision" in texts


def test_findings_traceable_only_to_record_metrics(store):
    rec = _l1_completed(store)
    view = build_run_view(rec)
    texts = " ".join(f["text"] for f in view["findings"])
    assert "0.040" in texts  # avg_bus_delay_min
    assert "0.50" in texts   # headway_cv warning


def test_no_fabricated_timeseries_and_chart_uses_persisted_aggregates(store):
    rec = _l1_completed(store)
    view = build_run_view(rec)

    def _keys(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                yield k
                yield from _keys(v)
        elif isinstance(obj, list):
            for item in obj:
                yield from _keys(item)

    lowered = {k.lower() for k in _keys(view)}
    assert not any("series" in k or "timeseries" in k for k in lowered)
    persisted = set((rec.available_metrics or {}).values())
    for bar in view["chart"]["bars"]:
        assert bar["value"] in persisted


def test_export_preserves_persisted_values(store, tmp_path):
    rec = _l1_completed(store)
    view = build_run_view(rec)
    jpath = export_record_json(rec, tmp_path / "run.json")
    loaded = json.loads(jpath.read_text(encoding="utf-8"))
    assert loaded["run_id"] == rec.run_id
    assert loaded["available_metrics"]["completed_passengers"] == 0
    assert loaded["available_metrics"]["avg_waiting_time_min"] == 7.5

    cpath = export_metrics_csv(rec, view, tmp_path / "metrics.csv")
    rows = list(csv.DictReader(cpath.open(encoding="utf-8")))
    by_key = {r["metric_key"]: r for r in rows}
    assert by_key["completed_passengers"]["value"] == "0"
    assert by_key["completed_passengers"]["state"] == "available"
    assert by_key["avg_signal_delay_s"]["value"] == ""
    assert by_key["avg_signal_delay_s"]["state"] == "unavailable"


def test_empty_store_page_shows_empty_state(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "empty.sqlite3")
    )
    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        texts = []
        stack = list(page.winfo_children())
        # Page content lives in a scroll canvas; walk the whole tree.
        def collect(w):
            try:
                if "text" in w.keys() and w.cget("text"):
                    texts.append(str(w.cget("text")))
            except tk.TclError:
                pass
            for c in w.winfo_children():
                collect(c)

        collect(page)
        joined = " ".join(texts)
        assert "No recorded runs yet" in joined
        assert page.title == "Run Results"
    finally:
        root.destroy()


def test_run_record_is_never_mutated_by_view_building(store):
    rec = _l5_stopped(store)
    before = json.dumps(
        {k: getattr(rec, k) for k in ("run_id", "completion_status")}, sort_keys=True, default=str
    )
    build_run_view(rec)
    after = json.dumps(
        {k: getattr(rec, k) for k in ("run_id", "completion_status")}, sort_keys=True, default=str
    )
    assert before == after
    assert store.get_run(rec.run_id).completion_status == "stopped"


def test_journey_flow_l1_derived_onboard_is_labelled_derived(store):
    rec = _l1_completed(store)
    view = build_run_view(rec)
    flow = {s["key"]: s for s in view["journey_flow"]}
    assert flow["generated"]["raw"] == 30  # arrived_passengers fixture value
    assert flow["generated"]["value"] == "30"
    assert flow["onboard"]["raw"] == 33 - 0  # boarded(33) − completed(0)
    assert "derived" in flow["onboard"]["caption"]
    assert flow["waiting"]["caption"] == "at end of run"
    assert flow["completed"]["caption"] == "cumulative"


def test_journey_flow_l5_and_completion_rate(store):
    rec = _l5_completed(store)
    view = build_run_view(rec)
    flow = {s["key"]: s for s in view["journey_flow"]}
    assert flow["departed"]["raw"] == 10
    assert flow["completed"]["raw"] == 10
    cards = {c["key"]: c for c in _all_cards(view)}
    assert cards["completion_rate"]["display"] == "100.0%"
    assert "derived" in cards["completion_rate"]["note"].lower()


def test_journey_flow_none_for_l4_and_artefact(store):
    assert build_run_view(_l4_genuine(store))["journey_flow"] is None
    assert build_run_view(_l4_polluted(store))["journey_flow"] is None


def test_passenger_series_reconstructed_from_personinfo(tmp_path):
    from platform_shell.run_results import passenger_series_from_personinfo

    path = tmp_path / "personinfo.xml"
    path.write_text(
        '<tripinfos>'
        '<personinfo id="p1" depart="0" duration="300" waitingTime="100">'
        '<walk depart="0" arrival="100" duration="100" routeLength="80"/>'
        '<ride vehicle="B1_1" depart="200" arrival="300" duration="100" waitingTime="100" routeLength="900"/>'
        '<walk depart="300" arrival="330" duration="30" routeLength="30"/>'
        "</personinfo>"
        '<personinfo id="p2" depart="50" duration="250" waitingTime="150">'
        '<walk depart="50" arrival="150" duration="100" routeLength="80"/>'
        '<ride vehicle="B1_1" depart="300" arrival="400" duration="100" waitingTime="150" routeLength="900"/>'
        '<walk depart="400" arrival="430" duration="30" routeLength="30"/>'
        "</personinfo>"
        "</tripinfos>",
        encoding="utf-8",
    )
    waiting, onboard = passenger_series_from_personinfo(path)
    # t=100: p1 waiting; t=150: p2 joins waiting (2); t=200: p1 boards (w1,o1);
    # t=300: p1 alights + p2 boards (w0,o1); t=400: p2 alights (o0).
    at = {t: w for t, w in waiting}
    on = {t: o for t, o in onboard}
    assert at[100.0] == 1 and at[150.0] == 2 and at[200.0] == 1
    assert on[200.0] == 1 and on[300.0] == 1 and on[400.0] == 0


def test_l5_waiting_analytics_from_personinfo_with_transfer(store, tmp_path):
    run_dir = tmp_path / "run_artifacts"
    run_dir.mkdir()
    (run_dir / "personinfo.xml").write_text(
        '<tripinfos>'
        # Journey 1: single ride, wait 100 s at BS01.
        '<personinfo id="pax_B1_0001" depart="0" duration="400" waitingTime="100">'
        '<walk depart="0" arrival="100" duration="100" routeLength="80"/>'
        '<ride vehicle="B1_1" depart="200" arrival="350" duration="150" waitingTime="100" routeLength="900"/>'
        '<walk depart="350" arrival="400" duration="50" routeLength="40"/>'
        "</personinfo>"
        # Journey 2: two rides (transfer), waits 200 + 60 = 260 total.
        '<personinfo id="pax_B2_0002" depart="0" duration="900" waitingTime="260">'
        '<walk depart="0" arrival="100" duration="100" routeLength="80"/>'
        '<ride vehicle="B2_1" depart="300" arrival="450" duration="150" waitingTime="200" routeLength="900"/>'
        '<walk depart="450" arrival="480" duration="30" routeLength="30"/>'
        '<ride vehicle="B3_1" depart="540" arrival="700" duration="160" waitingTime="60" routeLength="900"/>'
        '<walk depart="700" arrival="740" duration="40" routeLength="30"/>'
        "</personinfo>"
        "</tripinfos>",
        encoding="utf-8",
    )
    (run_dir / "passengers_demand.rou.xml").write_text(
        '<routes>'
        '<person id="pax_B1_0001" depart="0"><walk busStop="BS01"/><ride busStop="BS05"/></person>'
        # Transfer itinerary: walk to BS03, ride to BS09, walk to BS07, ride on.
        '<person id="pax_B2_0002" depart="0">'
        '<walk busStop="BS03"/><ride busStop="BS09"/><walk busStop="BS07"/><ride busStop="BS11"/>'
        "</person>"
        "</routes>",
        encoding="utf-8",
    )
    metrics = {"sim_time_s": 1000.0}
    rec = _finish(
        store, "level5", "completed", metrics, scenario="S3",
        config={"profile_id": "j2_accepted_v5", "seed": 42, "passengers_enabled": True},
        metadata={"run_directory": str(run_dir), "passenger_mode": "ON"},
    )
    view = build_run_view(rec)
    svc = view["passenger_service"]
    assert svc is not None
    # Per-journey totals: 100 and 260 → mean 180, median 180, max 260.
    assert svc["waiting_s"]["mean"] == 180.0
    assert svc["waiting_s"]["median"] == 180.0
    assert svc["waiting_s"]["max"] == 260.0
    # Per-boarding waits: 100, 200, 60 → mean 120.
    assert svc["avg_wait_per_boarding_s"] == 120.0
    assert svc["boarding_events"] == 3
    # Per-stop is per boarding event, never per journey origin: the first
    # wait (200 s) belongs to BS03, the transfer wait (60 s) to BS07.
    assert svc["per_stop_waiting_s"]["BS01"] == {"mean_s": 100.0, "n": 1, "max_s": 100.0}
    assert svc["per_stop_waiting_s"]["BS03"] == {"mean_s": 200.0, "n": 1, "max_s": 200.0}
    assert svc["per_stop_waiting_s"]["BS07"] == {"mean_s": 60.0, "n": 1, "max_s": 60.0}
    assert svc["per_stop_assigned_boarding_events"] == 3
    assert svc["boarding_events_without_stop_assignment"] == 0
    assert svc["waiting_attr_vs_stage_max_diff_s"] == 0.0
    # Journey durations: 400 and 900 → mean 650.
    assert svc["journey_s"]["mean"] == 650.0


def test_l5_waiting_analytics_unavailable_without_artifacts(store):
    rec = _l5_completed(store)  # no run_directory in metadata
    view = build_run_view(rec)
    assert view["passenger_service"] is None


def test_l5_transfer_wait_without_proven_stop_is_not_assigned_to_origin(store, tmp_path):
    """A transfer leg whose demand walk carries no busStop must not have
    its wait attributed to the journey's origin stop."""
    run_dir = tmp_path / "run_artifacts"
    run_dir.mkdir()
    (run_dir / "personinfo.xml").write_text(
        '<tripinfos>'
        '<personinfo id="pax_B2_0002" depart="0" duration="900" waitingTime="260">'
        '<walk depart="0" arrival="100" duration="100" routeLength="80"/>'
        '<ride vehicle="B2_1" depart="300" arrival="450" duration="150" waitingTime="200" routeLength="900"/>'
        '<walk depart="450" arrival="480" duration="30" routeLength="30"/>'
        '<ride vehicle="B3_1" depart="540" arrival="700" duration="160" waitingTime="60" routeLength="900"/>'
        '<walk depart="700" arrival="740" duration="40" routeLength="30"/>'
        "</personinfo>"
        "</tripinfos>",
        encoding="utf-8",
    )
    # Demand proves only the origin boarding stop (single walk+ride leg).
    (run_dir / "passengers_demand.rou.xml").write_text(
        '<routes><person id="pax_B2_0002" depart="0">'
        '<walk busStop="BS03"/><ride busStop="BS09"/></person></routes>',
        encoding="utf-8",
    )
    rec = _finish(
        store, "level5", "completed", {"sim_time_s": 1000.0}, scenario="S3",
        config={"profile_id": "j2_accepted_v5", "seed": 42, "passengers_enabled": True},
        metadata={"run_directory": str(run_dir), "passenger_mode": "ON"},
    )
    svc = build_run_view(rec)["passenger_service"]
    assert svc["waiting_s"]["mean"] == 260.0  # per-journey total still counts both waits
    assert svc["per_stop_waiting_s"] == {"BS03": {"mean_s": 200.0, "n": 1, "max_s": 200.0}}
    assert svc["boarding_events_without_stop_assignment"] == 1


def test_l4_passenger_service_is_none_not_simulated(store):
    """Level 4 has no passenger demand: even a stray payload in metrics
    must not surface as passenger-service analytics."""
    rec = _finish(
        store, "x_junction", "stopped", {"sim_time_s": 100.0, "passenger_service": {"eligible_completed": 5}},
        config={"model": "deterministic_timetable", "horizon_min": 180.0},
    )
    assert build_run_view(rec)["passenger_service"] is None


def test_l13_passenger_service_capture_from_real_engine_output(store):
    from simulation.engine import run_simulation
    from visualization.urban_model import build_urban_simulation_inputs

    config, route_data, _meta = build_urban_simulation_inputs("S0", use_phase_signals=True)
    output = run_simulation(
        config=config, route_data=route_data, scenario_id="S0",
        run_id="capture-test", random_seed=int(config["simulation"]["base_seed"]),
    )
    from platform_shell.urban_run_persistence import UrbanRunPersistence

    persistence = UrbanRunPersistence(store)
    rid = persistence.start_engine_run(
        level_id="straight", scenario_id="S0", configuration=config,
        engine_run_id="capture-test", seed=int(config["simulation"]["base_seed"]),
    )
    assert rid is not None
    persistence.complete_engine_run(rid, output)
    stored = store.get_run(rid)
    assert stored is not None
    payload = stored.available_metrics.get("passenger_service")
    assert isinstance(payload, dict)
    assert payload["eligible_completed"] == stored.available_metrics["completed_passengers"]
    assert payload["eligible_completed"] > 0
    assert set(payload["per_stop_waiting_s"]) <= {"ST01", "ST20"}
    assert payload["waiting_s"]["mean"] is not None
    # View-model surfaces the captured payload unchanged.
    view = build_run_view(stored)
    assert view["passenger_service"]["eligible_completed"] == payload["eligible_completed"]


def test_l13_passenger_service_converts_minutes_to_seconds():
    from platform_shell.run_results import compute_l13_passenger_service

    output = {
        "passengers": [
            # Completed, wait 10 min, journey 40 min at ST01.
            {"status": "completed", "arrival_time_min": 0.0, "boarding_time_min": 10.0,
             "alighting_time_min": 40.0, "origin_stop_id": "ST01"},
            # Completed, wait 20 min, journey 50 min at ST01.
            {"status": "completed", "arrival_time_min": 5.0, "boarding_time_min": 25.0,
             "alighting_time_min": 55.0, "origin_stop_id": "ST01"},
            # Incomplete: excluded from every average.
            {"status": "waiting", "arrival_time_min": 0.0, "boarding_time_min": None,
             "alighting_time_min": None, "origin_stop_id": "ST20"},
        ]
    }
    svc = compute_l13_passenger_service(output)
    assert svc["time_unit"] == "seconds"
    assert svc["eligible_completed"] == 2
    assert svc["excluded_incomplete"] == 1
    # Waits 600 s and 1200 s -> mean 900 s (NOT 15 — engine times are minutes).
    assert svc["waiting_s"]["mean"] == 900.0
    assert svc["waiting_observations_s"] == [600.0, 1200.0]
    assert svc["journey_observations_s"] == [2400.0, 3000.0]
    assert svc["per_stop_waiting_s"]["ST01"] == {"mean_s": 900.0, "n": 2, "max_s": 1200.0}


def test_l5_passenger_service_exposes_individual_observations(store, tmp_path):
    run_dir = tmp_path / "run_artifacts"
    run_dir.mkdir()
    (run_dir / "personinfo.xml").write_text(
        '<tripinfos>'
        '<personinfo id="pax_B1_0001" depart="0" duration="400" waitingTime="100">'
        '<walk depart="0" arrival="100" duration="100" routeLength="80"/>'
        '<ride vehicle="B1_1" depart="200" arrival="350" duration="150" waitingTime="100" routeLength="900"/>'
        '<walk depart="350" arrival="400" duration="50" routeLength="40"/>'
        "</personinfo>"
        "</tripinfos>",
        encoding="utf-8",
    )
    rec = _finish(
        store, "level5", "completed", {"sim_time_s": 1000.0}, scenario="S3",
        config={"profile_id": "j2_accepted_v5", "seed": 42, "passengers_enabled": True},
        metadata={"run_directory": str(run_dir), "passenger_mode": "ON"},
    )
    svc = build_run_view(rec)["passenger_service"]
    assert svc["waiting_observations_s"] == [100.0]
    assert svc["journey_observations_s"] == [400.0]
    bins = AnalyticsDashboardPage._waiting_histogram_bins(svc["waiting_observations_s"])
    assert sum(c for _l, c, _p in bins) == 1


def test_waiting_histogram_bins_known_boundaries():
    page_cls = AnalyticsDashboardPage
    obs = [60.0, 120.0, 121.0, 300.0, 301.0, 480.0, 481.0, 720.0, 721.0, 900.0]
    bins = page_cls._waiting_histogram_bins(obs)
    assert [c for _l, c, _p in bins] == [2, 2, 2, 2, 2]
    assert [p for _l, _c, p in bins] == [20.0] * 5
    assert sum(c for _l, c, _p in bins) == len(obs)


def test_journey_histogram_bins_sum_to_population():
    bins = AnalyticsDashboardPage._journey_histogram_bins([60.0, 120.0, 180.0, 240.0])
    assert sum(c for _l, c in bins) == 4


def test_passenger_hero_values_fallback_to_persisted_averages(store):
    view = build_run_view(_l1_completed(store))  # avg_waiting_time_min = 7.5, no payload
    hero = AnalyticsDashboardPage._passenger_hero_values(view, None)
    assert hero["avg_wait_s"] == 450.0  # 7.5 min -> seconds, labelled persisted
    assert hero["avg_wait_source"] == "persisted record average"
    assert hero["avg_journey_s"] == 38.0 * 60.0
    assert hero["p95_wait_s"] is None  # no p95 waiting persisted for L1-L3


def _collect_texts(widget) -> list[str]:
    texts: list[str] = []
    stack = [widget]
    while stack:
        w = stack.pop()
        try:
            if "text" in w.keys() and w.cget("text"):
                texts.append(str(w.cget("text")))
        except tk.TclError:
            pass
        stack.extend(w.winfo_children())
    return texts


def test_dashboard_renders_passenger_service_sections(store, tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "results.sqlite3"))
    run_dir = tmp_path / "run_artifacts"
    run_dir.mkdir()
    (run_dir / "personinfo.xml").write_text(
        '<tripinfos>'
        '<personinfo id="pax_B1_0001" depart="0" duration="400" waitingTime="120">'
        '<walk depart="0" arrival="60" duration="60" routeLength="80"/>'
        '<ride vehicle="B1_1" depart="180" arrival="330" duration="150" waitingTime="120" routeLength="900"/>'
        '<walk depart="330" arrival="380" duration="50" routeLength="40"/>'
        "</personinfo>"
        "</tripinfos>",
        encoding="utf-8",
    )
    (run_dir / "passengers_demand.rou.xml").write_text(
        '<routes><person id="pax_B1_0001" depart="0"><walk busStop="BS01"/><ride busStop="BS05"/></person></routes>',
        encoding="utf-8",
    )
    (run_dir / "summary.xml").write_text(
        '<summary>'
        '<step time="0.00" loaded="1" arrived="0"/>'
        '<step time="100.00" loaded="3" arrived="1"/>'
        '<step time="200.00" loaded="4" arrived="2"/>'
        "</summary>",
        encoding="utf-8",
    )
    rec = _finish(
        store, "level5", "completed", {"sim_time_s": 1000.0}, scenario="S3",
        config={"profile_id": "j2_accepted_v5", "seed": 42, "passengers_enabled": True},
        metadata={"run_directory": str(run_dir), "passenger_mode": "ON"},
    )
    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        page.show_run(rec.run_id, extras={"kind": "l5", "run_directory": str(run_dir)})
        joined = " | ".join(_collect_texts(page))
        assert "AVG WAITING TIME" in joined  # Step-1B simplified hero labels (L5)
        assert "2.0 min" in joined  # 120 s mean waiting, minutes display
        assert "COMPLETED JOURNEYS" in joined
        assert "AVG JOURNEY DURATION" in joined
        assert "Average over 1 passengers" in joined  # computed eligible count, not hardcoded
        # Simplification pass: single L5 stop has n=1 < 3, so the stop chart
        # section renders nothing; breakdown + bus-line charts lead instead.
        assert "Longest Waiting Stops" not in joined
        assert "Journey Breakdown" in joined
        assert "Passengers per Bus Line" in joined
        assert "Passengers Waiting and On Board" in joined
        assert "Passenger Waiting-Time Distribution" in joined  # inside Technical Details
        assert "Passenger Journey Duration" in joined  # inside Technical Details
        assert "Vehicles in Network Over Time" in joined  # inside Technical Details only
        assert "Technical Details ▸" in joined  # secondary detail collapsed (Y §8)
        assert "SAFETY DIAGNOSTICS" in joined.upper()  # collisions demoted inside Technical Details
        assert "95% WAIT UNDER" in joined
        assert "95% of passengers waited less than this" in joined
        assert "Passenger Outcomes" not in joined  # large standalone panel removed
        assert "Passenger accounting (secondary)" not in joined  # repeated accounting line removed (Y §8)
        assert "Key Findings" not in joined  # not rendered for Level 5 (simplification C)
        assert "Median waiting" not in joined  # supporting strip removed for Level 5
    finally:
        root.destroy()


def test_dashboard_scroll_region_covers_full_content(store, tmp_path, monkeypatch):
    """Regression: content added after mapping must be fully scrollable."""
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "results.sqlite3"))
    rec = _l5_completed(store)
    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        page.show_run(rec.run_id)
        root.update_idletasks()
        region_h = int(str(page.canvas.cget("scrollregion")).split()[-1])
        assert region_h >= page.body.winfo_reqheight() - 2
    finally:
        root.destroy()


def test_technical_details_toggle_opens_and_resizes(store, tmp_path, monkeypatch):
    """Regression: opening Technical Details must grow the scroll region
    (otherwise the packed panel is squeezed to a 1px strip)."""
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "results.sqlite3"))
    rec = _l5_completed(store)
    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        page.show_run(rec.run_id)
        root.update_idletasks()
        buttons = []
        stack = [page]
        while stack:
            w = stack.pop()
            try:
                if isinstance(w, tk.ttk.Button) and "Technical Details" in str(w.cget("text")):
                    buttons.append(w)
            except tk.TclError:
                pass
            stack.extend(w.winfo_children())
        assert buttons
        buttons[-1].invoke()
        root.update_idletasks()
        assert "▾" in str(buttons[-1].cget("text"))
        region_h = int(str(page.canvas.cget("scrollregion")).split()[-1])
        assert region_h >= page.body.winfo_reqheight() - 2
    finally:
        root.destroy()


def test_dashboard_l4_shows_not_simulated_without_passenger_charts(store, tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "results.sqlite3"))
    rec = _l4_genuine(store)
    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        page.show_run(rec.run_id)
        joined = " | ".join(_collect_texts(page))
        assert "Not simulated" in joined
        assert "Average Waiting Time by Bus Stop" not in joined
        assert "COMPLETED BUS TRIPS" in joined
    finally:
        root.destroy()


def test_top5_stop_rows_exactly_five_sorted_descending():
    svc = {"per_stop_waiting_s": {
        f"BS{i:02d}": {"mean_s": float(700 - 100 * i), "n": 1, "max_s": 700.0} for i in range(1, 8)
    }}
    top5 = AnalyticsDashboardPage._top_stop_rows(svc)
    assert len(top5) == 5
    assert [r[0] for r in top5] == ["BS01", "BS02", "BS03", "BS04", "BS05"]
    assert AnalyticsDashboardPage._top_stop_rows(svc, limit=5)[0][1] == pytest.approx(600 / 60)


def test_semantic_chart_colours():
    from platform_shell.design_system import PALETTE

    root = tk.Tk()
    root.withdraw()
    try:
        def fills(canvas):
            out = set()
            for item in canvas.find_all():
                if canvas.type(item) == "rectangle":
                    try:
                        out.add(str(canvas.itemcget(item, "fill")).upper())
                    except tk.TclError:
                        pass
            return out

        canvas = tk.Canvas(root, width=600, height=200)
        AnalyticsDashboardPage._draw_column_histogram(
            canvas, [("0–2 min", 3, "3")], 600, 200, "x", "y", bar_color=PALETTE["amber"])
        assert fills(canvas) == {PALETTE["amber"].upper()}

        canvas2 = tk.Canvas(root, width=600, height=200)
        AnalyticsDashboardPage._draw_stop_bars(
            canvas2, [("BS01", 10.0, 1), ("BS02", 5.0, 9)], 600, 200)
        # All waiting bars amber regardless of sample size (non-L5 default).
        assert fills(canvas2) == {PALETTE["amber"].upper()}

        canvas3 = tk.Canvas(root, width=600, height=160)
        AnalyticsDashboardPage._draw_count_hbars(
            canvas3, [("Line B1", 16), ("Line B2", 12)], 600, 160, "Boardings",
            colors=[PALETTE["accent"], "#2E8C7A"], displays=["16 · 57%", "12 · 43%"])
        assert fills(canvas3) == {PALETTE["accent"].upper(), "#2E8C7A"}
    finally:
        root.destroy()


def test_dashboard_top5_default_and_view_all_expands(store, tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "results.sqlite3"))
    run_dir = tmp_path / "run_artifacts"
    run_dir.mkdir()
    waits = {f"BS{i:02d}": 660 - 60 * i for i in range(1, 7)}  # 600..300 s per stop
    persons, demand = [], []
    # 3 passengers per stop so every stop passes the L5 n>=3 filter.
    for i, (stop, wait) in enumerate(sorted(waits.items()), start=1):
        for j in range(1, 4):
            pid = f"pax_B1_{i:02d}{j:02d}"
            persons.append(
                f'<personinfo id="{pid}" depart="0" duration="1000" waitingTime="{wait}">'
                f'<walk depart="0" arrival="60" duration="60" routeLength="80"/>'
                f'<ride vehicle="B1_1" depart="{60 + wait}" arrival="{160 + wait}" duration="100" '
                f'waitingTime="{wait}" routeLength="900"/>'
                f'<walk depart="{160 + wait}" arrival="{210 + wait}" duration="50" routeLength="40"/>'
                "</personinfo>"
            )
            demand.append(f'<person id="{pid}" depart="0"><walk busStop="{stop}"/><ride busStop="BS09"/></person>')
    (run_dir / "personinfo.xml").write_text("<tripinfos>" + "".join(persons) + "</tripinfos>", encoding="utf-8")
    (run_dir / "passengers_demand.rou.xml").write_text("<routes>" + "".join(demand) + "</routes>", encoding="utf-8")
    rec = _finish(
        store, "level5", "completed", {"sim_time_s": 1500.0}, scenario="S3",
        config={"profile_id": "j2_accepted_v5", "seed": 42, "passengers_enabled": True},
        metadata={"run_directory": str(run_dir), "passenger_mode": "ON"},
    )

    def stop_labels(page):
        labels = []
        stack = [page]
        while stack:
            w = stack.pop()
            if isinstance(w, tk.Canvas):
                for item in w.find_all():
                    if w.type(item) == "text":
                        try:
                            text = str(w.itemcget(item, "text"))
                        except tk.TclError:
                            continue
                        if "min ·" in text and "passengers" in text:
                            labels.append(text)
            stack.extend(w.winfo_children())
        return labels

    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        page.show_run(rec.run_id, extras={"kind": "l5", "run_directory": str(run_dir)})
        root.update_idletasks()
        labels = stop_labels(page)
        assert len(labels) == 5  # default: exactly five rows (all n>=3)
        assert "10.0 min · 3 passengers" in labels  # L5 plain label format
        assert not any("low sample" in t for t in labels)
        joined = " | ".join(_collect_texts(page))
        assert "Longest Waiting Stops" in joined
        assert "Average wait before boarding · stops with 3+ passengers" in joined
        assert "View All Stops" in joined
        # Expand via the actual toggle button.
        buttons = []
        stack = [page]
        while stack:
            w = stack.pop()
            try:
                if "text" in w.keys() and str(w.cget("text")) == "View All Stops":
                    buttons.append(w)
            except tk.TclError:
                pass
            stack.extend(w.winfo_children())
        assert buttons, "View All Stops button not found"
        buttons[-1].invoke()
        root.update_idletasks()
        assert len(stop_labels(page)) == 6  # expanded: all stops
        assert "Show Top 5 Only" in " | ".join(_collect_texts(page))
    finally:
        root.destroy()


def test_journey_breakdown_percents_no_other():
    from platform_shell.design_system import PALETTE

    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        detail = tk.Frame(root)
        detail.pack()
        hero = {"avg_wait_s": 401.273, "avg_in_vehicle_s": 153.036,
                "avg_walking_s": 32.982, "avg_journey_s": 587.291}
        assert page._show_journey_breakdown(detail, {"level_id": "level5"}, hero) is True
        assert "Journey Breakdown" in " | ".join(_collect_texts(detail))
        # Draw directly at a real size (withdrawn roots allocate width 1):
        # 401.273 / 587.291 = 68%, 153.036 -> 26%, 32.982 -> 6%, no residual.
        canvas = tk.Canvas(root, width=900, height=110)
        segments = [("Waiting", 401.273, PALETTE["amber"], 68),
                    ("On the bus", 153.036, PALETTE["accent"], 26),
                    ("Walking", 32.982, PALETTE["border_strong"], 6)]
        AnalyticsDashboardPage._draw_journey_breakdown(canvas, segments, 900, 110)
        texts = [str(canvas.itemcget(i, "text")) for i in canvas.find_all() if canvas.type(i) == "text"]
        joined = " | ".join(texts)
        assert "68%" in joined and "26%" in joined and "6%" in joined
        assert "Waiting  6.7 min" in joined
        assert "Other" not in joined
    finally:
        root.destroy()


def test_journey_breakdown_returns_false_when_component_missing():
    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        detail = tk.Frame(root)
        detail.pack()
        hero = {"avg_wait_s": 401.273, "avg_in_vehicle_s": None,
                "avg_walking_s": 32.982, "avg_journey_s": 587.291}
        assert page._show_journey_breakdown(detail, {"level_id": "level5"}, hero) is False
        assert not [c for c in detail.winfo_children() if isinstance(c, tk.Canvas)]
    finally:
        root.destroy()


def test_polish_palette_wait_and_walk_keys():
    from platform_shell.design_system import PALETTE

    assert PALETTE["wait"] == "#F97066"
    assert PALETTE["wait_text"] == "#FDA29B"
    assert PALETTE["walk"] == "#94A3B8"


def test_l5_kpi_card_accent_strip_colours(store, tmp_path, monkeypatch):
    """Owner KPI colours: waiting pair muted gold (amber_text), journey/completed #60A5FA."""
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "results.sqlite3"))
    rec = _l5_completed(store)
    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        page.show_run(rec.run_id)
        root.update_idletasks()
        strip_bgs = []
        stack = [page]
        while stack:
            w = stack.pop()
            if isinstance(w, tk.Frame):
                try:
                    if w.cget("height") == 4:
                        strip_bgs.append(str(w.cget("background")).upper())
                except tk.TclError:
                    pass
            stack.extend(w.winfo_children())
        assert strip_bgs.count("#C89D54") == 2
        assert strip_bgs.count("#60A5FA") == 2
    finally:
        root.destroy()


def test_count_hbars_hide_axis_and_stop_bars_l5_plain():
    from platform_shell.design_system import PALETTE

    root = tk.Tk()
    root.withdraw()
    try:
        canvas = tk.Canvas(root, width=700, height=160)
        AnalyticsDashboardPage._draw_count_hbars(
            canvas, [("B1", 24), ("B2", 17)], 700, 160, " ", hide_axis=True)
        texts = [str(canvas.itemcget(i, "text")) for i in canvas.find_all() if canvas.type(i) == "text"]
        # No x-axis tick numbers (0/6/12/18/24 as standalone ticks) and no gridline texts;
        # only bar labels + values remain.
        assert texts == ["B1", "24", "B2", "17"], texts

        canvas2 = tk.Canvas(root, width=700, height=160)
        AnalyticsDashboardPage._draw_stop_bars(
            canvas2, [("BS10", 9.9, 4), ("BS12", 8.8, 6)], 700, 160, l5_plain=True)
        texts2 = [str(canvas2.itemcget(i, "text")) for i in canvas2.find_all() if canvas2.type(i) == "text"]
        assert "Average waiting time (minutes)" not in texts2
        assert "9.9 min · 4 passengers" in texts2
        fills = {str(canvas2.itemcget(i, "fill")).upper()
                 for i in canvas2.find_all() if canvas2.type(i) == "rectangle"}
        assert fills == {PALETTE["amber_text"].upper()}
    finally:
        root.destroy()


def test_bus_line_colors_mapping():
    from platform_shell.pages import BUS_LINE_COLORS

    assert BUS_LINE_COLORS == {"B1": "#f59e0b", "B2": "#06b6d4", "B3": "#e879f9"}


def test_concise_findings_generated_from_run(store):
    # Step-1C (Level 5): priority a) waiting share, b) worst stop with n>=3
    # only (BS07 n=1 must be excluded), c) coverage/full completion.
    view = build_run_view(_l5_completed(store))
    svc = {"per_stop_waiting_s": {"BS07": {"mean_s": 600.0, "n": 1, "max_s": 600.0},
                                  "BS01": {"mean_s": 120.0, "n": 9, "max_s": 120.0}}}
    findings = AnalyticsDashboardPage._concise_findings(view, svc)
    assert 1 <= len(findings) <= 3
    texts = " ".join(t for _k, t in findings)
    assert "Waiting is the largest part of the journey" in texts
    assert "Longest average wait: El Bawaba at 2.0 min (9 passengers)" in texts
    assert "BS01" not in texts  # passenger-facing display name, not the raw ID
    assert "BS07" not in texts  # n=1 stop never used for the worst-stop finding
    assert "All 10 passengers completed their journeys" in texts


def test_concise_findings_neutral_components_when_vehicle_exceeds_waiting(store):
    view = build_run_view(_l5_completed(store))
    svc = {
        "waiting_s": {"mean": 120.0}, "journey_s": {"mean": 600.0},
        "avg_in_vehicle_s": 300.0, "avg_walking_s": 60.0,
        "per_stop_waiting_s": {"BS02": {"mean_s": 180.0, "n": 2, "max_s": 180.0}},
    }
    findings = AnalyticsDashboardPage._concise_findings(view, svc)
    texts = " ".join(t for _k, t in findings)
    assert "On average, a journey is 2.0 min waiting, 5.0 min on the bus, 1.0 min walking." in texts
    assert "BS02" not in texts  # n=2 < 3: worst-stop finding skipped entirely


def test_bus_performance_from_run_artifacts(store, tmp_path):
    run_dir = tmp_path / "run_artifacts"
    run_dir.mkdir()
    # Real SUMO tripinfo.xml uses <tripinfo> elements (not <vehicle>).
    (run_dir / "tripinfo.xml").write_text(
        '<tripinfos>'
        '<tripinfo id="B1_1" depart="0" arrival="600" duration="600" routeLength="3530"/>'
        '<tripinfo id="B3_2" depart="936" arrival="1300" duration="364" routeLength="2540"/>'
        "</tripinfos>",
        encoding="utf-8",
    )
    (run_dir / "personinfo.xml").write_text(
        '<tripinfos>'
        '<personinfo id="pax_B1_0001" depart="10" duration="300" waitingTime="120">'
        '<walk depart="10" arrival="40" duration="30" routeLength="40"/>'
        '<ride vehicle="B1_1" depart="40" arrival="340" duration="300" waitingTime="120" routeLength="2000"/>'
        '<walk depart="340" arrival="370" duration="30" routeLength="40"/>'
        "</personinfo>"
        '<personinfo id="pax_B1_0002" depart="20" duration="320" waitingTime="90">'
        '<walk depart="20" arrival="50" duration="30" routeLength="40"/>'
        '<ride vehicle="B1_1" depart="50" arrival="350" duration="300" waitingTime="90" routeLength="2100"/>'
        '<walk depart="350" arrival="380" duration="30" routeLength="40"/>'
        "</personinfo>"
        "</tripinfos>",
        encoding="utf-8",
    )
    metrics = {"sim_time_s": 1500.0}
    rec = _finish(
        store, "level5", "completed", metrics, scenario="S1",
        config={"profile_id": "j2_accepted_v5", "seed": 42, "passengers_enabled": True},
        metadata={"run_directory": str(run_dir), "passenger_mode": "ON"},
    )
    view = build_run_view(rec)
    perf = view["bus_performance"]
    assert perf is not None
    buses = {b["bus_id"]: b for b in perf["buses"]}
    assert buses["B1_1"]["boardings"] == 2
    assert buses["B1_1"]["avg_ride_duration_s"] == 300.0
    assert buses["B1_1"]["passenger_seconds"] == 600.0
    assert buses["B1_1"]["avg_speed_kmh"] == pytest.approx(3530 / 600 * 3.6, abs=0.05)
    assert buses["B3_2"]["boardings"] == 0
    assert buses["B3_2"]["passenger_seconds"] == 0.0
    assert {line["line"]: line["boardings"] for line in perf["lines"]} == {"B1": 2, "B3": 0}


def test_bus_performance_zero_boarding_bus_from_stopinfo(store, tmp_path):
    """A bus present in stopinfo.xml but with no ride stages is reported
    with boardings=0 (evidence of service), not silently omitted."""
    run_dir = tmp_path / "run_artifacts"
    run_dir.mkdir()
    (run_dir / "stopinfo.xml").write_text(
        '<stops>'
        '<stopinfo id="B2_2" type="smart_bus" busStop="BS11" loadedPersons="0"/>'
        '<stopinfo id="B2_2" type="smart_bus" busStop="BS12" loadedPersons="0"/>'
        '<stopinfo id="B1_1" type="smart_bus" busStop="BS01" loadedPersons="1"/>'
        "</stops>",
        encoding="utf-8",
    )
    (run_dir / "personinfo.xml").write_text(
        '<tripinfos>'
        '<personinfo id="pax_B1_0001" depart="10" duration="300" waitingTime="120">'
        '<walk depart="10" arrival="40" duration="30" routeLength="40"/>'
        '<ride vehicle="B1_1" depart="160" arrival="340" duration="180" waitingTime="120" routeLength="2000"/>'
        '<walk depart="340" arrival="370" duration="30" routeLength="40"/>'
        "</personinfo>"
        "</tripinfos>",
        encoding="utf-8",
    )
    rec = _finish(
        store, "level5", "stopped", {"sim_time_s": 1500.0}, scenario="S1",
        config={"profile_id": "j2_accepted_v5", "seed": 42, "passengers_enabled": True},
        metadata={"run_directory": str(run_dir), "passenger_mode": "ON"},
    )
    perf = build_run_view(rec)["bus_performance"]
    buses = {b["bus_id"]: b for b in perf["buses"]}
    assert buses["B2_2"]["boardings"] == 0
    assert buses["B2_2"]["passenger_seconds"] == 0.0
    assert buses["B1_1"]["boardings"] == 1
    assert {line["line"]: line["boardings"] for line in perf["lines"]} == {"B1": 1, "B2": 0}
