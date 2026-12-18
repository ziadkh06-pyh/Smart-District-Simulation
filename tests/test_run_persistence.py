"""Focused unit coverage for the local run persistence foundation."""

from dataclasses import replace
import sqlite3
import os
from pathlib import Path
import time
import queue
from unittest import mock

import pytest

from platform_shell.contracts import RunRecord
from platform_shell.run_store import RunStore, SCHEMA_VERSION
from platform_shell.level5_adapter import Level5WorkspaceAdapter
from platform_shell.urban_run_persistence import UrbanRunPersistence
from platform_shell import pages as pages_module
from platform_shell.registry import LEVEL_BY_ID
from visualization import urban_app as urban_app_module
from visualization.urban_app import _run_engine_with_lifecycle


@pytest.fixture
def store(tmp_path):
    return RunStore(tmp_path / "runs.sqlite3")


def test_completed_run_round_trips_zero_and_unavailable(store):
    rec = store.create_run("straight", scenario_id="S2", run_configuration={"seed": 12})
    finished = store.finish_run(rec.run_id, "completed", available_metrics={"served": 0, "mean_wait": None},
                                metric_status={"served": "available", "mean_wait": "unavailable"})
    loaded = store.get_run(rec.run_id)
    assert loaded == finished
    assert loaded.available_metrics == {"served": 0, "mean_wait": None}
    assert loaded.metric_status == {"served": "available", "mean_wait": "unavailable"}
    assert loaded.started_at_utc and loaded.ended_at_utc and loaded.duration_s is not None


def test_invalid_timestamp_order_does_not_fabricate_duration(store):
    rec = store.create_run("straight")
    saved = store.finish_run(rec.run_id, "completed", ended_at_utc="2000-01-01T00:00:00+00:00")
    assert saved.duration_s is None


@pytest.mark.parametrize("status,state", [("stopped", "invalid_incomplete"), ("failed", "invalid_failed")])
def test_interrupted_and_failed_run_are_distinct(store, status, state):
    rec = store.create_run("level5", run_configuration={"passengers_enabled": False})
    result = store.finish_run(rec.run_id, status, available_metrics={"steps": 2},
                              metric_status={"steps": state}, metadata={"passenger_mode": "OFF"})
    assert result.completion_status == status
    assert result.metric_status["steps"] == state


def test_unique_ids_duplicate_finalization_and_filtered_listing(store):
    first = store.create_run("level5", run_configuration={"passengers_enabled": True, "passenger_demand_count": 8})
    second = store.create_run("level5", run_configuration={"passengers_enabled": False, "passenger_demand_count": None})
    assert first.run_id != second.run_id
    saved = store.finish_run(first.run_id, "completed", available_metrics={"completed_total": 3})
    assert store.finish_run(first.run_id, "failed", available_metrics={"completed_total": 99}) == saved
    assert len(store.list_runs(level_id="level5", status="running")) == 1
    assert store.list_runs(level_id="level5", status="completed") == [saved]


def test_level4_record_has_no_passenger_fields(store):
    rec = store.create_run("x_junction", run_configuration={"horizon_min": 180})
    saved = store.finish_run(rec.run_id, "completed", available_metrics={"completed_trips": 12})
    assert "passenger" not in str(saved.run_configuration).lower()
    assert "passenger" not in str(saved.available_metrics).lower()


def test_restart_recovers_running_record_from_another_process(store):
    rec = store.create_run("t_junction")
    store.save_run(replace(rec, provenance={"process_id": -1}))
    restarted = RunStore(store.path)
    loaded = restarted.get_run(rec.run_id)
    assert loaded.completion_status == "stopped"
    assert loaded.metadata["termination_reason"] == "application_restart"
    assert loaded.ended_at_utc is not None and loaded.duration_s is not None


def test_schema_version_is_recorded_and_newer_schema_is_rejected(tmp_path):
    path = tmp_path / "versioned.sqlite3"
    RunStore(path)
    conn = sqlite3.connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
    finally:
        conn.close()
    with pytest.raises(RuntimeError, match="newer than supported"):
        RunStore(path)


def test_store_io_failure_is_reported(tmp_path):
    blocked = tmp_path / "not_a_database_directory"
    blocked.mkdir()
    with pytest.raises((sqlite3.OperationalError, PermissionError)):
        RunStore(blocked)


def test_default_store_honors_test_isolation_path():
    assert RunStore().path == Path(os.environ["SMART_DISTRICT_RUN_STORE_PATH"])


def test_imported_result_can_truthfully_omit_unknown_start_time(store):
    record = RunRecord(run_id="synthetic-import", level_id="straight", completion_status="completed",
                       available_metrics={"served": 0}, ended_at_utc="2026-01-01T00:00:00+00:00",
                       metric_status={"served": "available"})
    assert store.save_run(record).started_at_utc is None
    assert store.get_run(record.run_id).duration_s is None


@pytest.mark.parametrize("enabled,count", [(True, 17), (False, 17)])
def test_level5_start_persists_actual_passenger_mode_without_starting_sumo(store, enabled, count):
    class Var:
        def __init__(self, value):
            self.value = value
        def get(self):
            return self.value
        def set(self, value):
            self.value = value

    class Button:
        def config(self, **_kwargs):
            pass

    class App:
        _controller = None
        profile = type("Profile", (), {"profile_id": "fixture-profile"})()
        scenario_var = Var("S3")
        speed_var = Var("2x")
        passengers_var = Var(enabled)
        passenger_count_var = Var(count)
        status_var = Var("Ready")
        start_btn = Button()
        _generated_passenger_meta = {"total_passengers": count, "seed": 42} if enabled else None
        def start_simulation(self):
            self.status_var.set("Running")

    adapter = object.__new__(Level5WorkspaceAdapter)
    adapter._closed = False
    adapter._start_retry_job = None
    adapter.host = None
    adapter.app = App()
    adapter.profile_id = "fixture-profile"
    adapter.initial_scenario = "S3"
    adapter.initial_seed = 42
    adapter.end_s = 7200
    adapter.enable_passengers = False
    adapter.passenger_count = count
    adapter.passenger_route_xml = None
    adapter._run_store = store
    adapter._run_store_error = None
    adapter._active_run = None
    assert adapter.start() is True
    context = adapter._active_run
    record = store.get_run(context.run_id)
    assert record.run_configuration["passengers_enabled"] is enabled
    assert record.run_configuration["passenger_demand_count"] == (count if enabled else None)
    assert record.run_configuration["configured_passenger_count"] == (count if enabled else None)
    assert record.metadata["passenger_mode"] == ("ON" if enabled else "OFF")
    adapter.app = None  # Match the close path: the viewer reference is already cleared.
    passenger_summary = {"completed_total": 3, "reconciliation_complete": True}
    controller = type("Controller", (), {
        "run_metrics": {"peak_waiting_queue": None},
        "last_passenger_summary": passenger_summary,
        "last_run_result": None,
        "last_cleanup": None,
        "run_dir": None,
    })()
    adapter._active_run = None
    adapter._finalize_level5("stopped", context, termination_reason="workspace_closed", controller=controller)
    adapter._finalize_level5("failed", context, termination_reason="duplicate", controller=controller)
    final = store.get_run(context.run_id)
    assert final.completion_status == "stopped"
    assert final.metadata["passenger_mode"] == ("ON" if enabled else "OFF")
    if enabled:
        assert final.metadata["passenger_summary"] == passenger_summary
        assert final.metadata["passenger_demand"]["total_passengers"] == count
    else:
        assert "passenger_summary" not in final.metadata
    assert final.metric_status["peak_waiting_queue"] == ("invalid_incomplete" if enabled else "not_collected")


def test_levels_1_to_3_persist_actual_result_and_rerun_lifecycle(store):
    class Var:
        def __init__(self, value): self.value = value
        def get(self): return self.value
        def set(self, value): self.value = value

    class Session:
        ui_meta = {"scenario_id": "S1", "traffic_volume": 240}
        source_label = "Initial result"
        simulation_output = None
        metrics = {}

    app = type("App", (), {})()
    app.layout_mode = "straight"
    app.session = Session()
    app.source_var = Var("Initial result")
    app._launch_simulation_worker = lambda *_a, **_kw: None
    def apply(output, *_a, **_kw):
        app.session.metrics = output["metrics"]
    app._apply_simulation_result = apply
    app._poll_rerun = lambda: None
    app.cleanup = lambda: None

    persistence = UrbanRunPersistence(store)
    persistence.attach(app)
    assert store.list_runs(level_id="straight") == []
    assert app._launch_simulation_worker is not None

    outputs = [
        {"metadata": {"run_id": "engine-run-1", "random_seed": 5}, "passengers": [], "events": [], "queues": [], "segment_traversals": []},
        {"metadata": {"run_id": "engine-run-2", "random_seed": 22}, "passengers": [], "events": [], "queues": [], "segment_traversals": []},
    ]
    for scenario, seed, output in (("S1", 5, outputs[0]), ("S2", 22, outputs[1])):
        def engine(**_kwargs):
            running = store.list_runs(level_id="straight", status="running")
            assert len(running) == 1
            assert running[0].started_at_utc is not None
            return output
        _run_engine_with_lifecycle(
            engine, config={"simulation": {"base_seed": seed}}, route_data={}, scenario_id=scenario,
            run_id=f"urban_v1_{scenario}", random_seed=seed,
            lifecycle_observer=persistence, level_id="straight",
        )
    completed = store.list_runs(level_id="straight", status="completed")
    assert [record.scenario_id for record in completed] == ["S2", "S1"]
    assert completed[0].available_metrics["completed_passengers"] == 0
    assert completed[0].metadata["engine_run_id"] == "engine-run-2"


def test_level4_interruption_keeps_partial_metrics_without_passenger_fields(store):
    class Var:
        def __init__(self, value): self.value = value
        def get(self): return self.value
    class Button:
        def configure(self, **kwargs): self.command = kwargs["command"]
    class Root:
        def after(self, _ms, _fn): return "poll-id"
        def after_cancel(self, _id): pass
    class Sim:
        horizon_min = 180
        def summary_metrics(self, t):
            return {"completed_trips": int(t), "avg_waiting_time_min": None,
                    "avg_journey_time_min": None, "completed_passengers": None}
    app = type("App", (), {})()
    app.layout_mode = "x_junction"
    app.session = type("Session", (), {"level4_sim": Sim()})()
    app.time_var = Var(12)
    app.is_playing = False
    app.start_btn = Button()
    app.root = Root()
    app.bus_interp = type("Interp", (), {"duration_min": 180})()
    app._start_or_resume = lambda: setattr(app, "is_playing", True)
    app._pause = lambda: setattr(app, "is_playing", False)
    app.cleanup = lambda: None
    persistence = UrbanRunPersistence(store)
    persistence.attach(app)
    persistence.start_level4(app)
    run = store.list_runs(level_id="x_junction", status="running")[0]
    persistence.stop_open_runs()
    saved = store.get_run(run.run_id)
    assert saved.completion_status == "stopped"
    assert saved.available_metrics == {"completed_trips": 12}
    assert saved.metric_status["completed_trips"] == "invalid_incomplete"
    assert not any("passenger" in key for key in saved.available_metrics)


def test_level4_completion_saves_deterministic_summary_once_without_passenger_metrics(store):
    class Var:
        def get(self): return 180
    class Sim:
        horizon_min = 180
        def summary_metrics(self, t):
            return {"completed_trips": 9, "avg_waiting_time_min": None,
                    "avg_journey_time_min": None, "completed_passengers": None}
    app = type("App", (), {})()
    app.session = type("Session", (), {"level4_sim": Sim()})()
    app.time_var = Var()
    persistence = UrbanRunPersistence(store)
    persistence.attach(app)
    persistence.start_level4(app)
    run = store.list_runs(level_id="x_junction", status="running")[0]
    persistence.complete_level4(app)
    persistence.complete_level4(app)
    saved = store.get_run(run.run_id)
    assert saved.completion_status == "completed"
    assert saved.available_metrics == {"completed_trips": 9}
    assert "passenger" not in str(saved.available_metrics).lower()
    assert saved.ended_at_utc and saved.duration_s is not None


def test_engine_observer_uses_real_call_boundaries_and_final_metrics(store):
    persistence = UrbanRunPersistence(store)
    output = {
        "metadata": {"run_id": "engine-id-1", "random_seed": 23},
        "passengers": [], "events": [], "queues": [], "segment_traversals": [],
    }
    def engine(**_kwargs):
        records = store.list_runs(level_id="l_shaped", status="running")
        assert len(records) == 1 and records[0].started_at_utc is not None
        time.sleep(0.02)
        return output
    result = _run_engine_with_lifecycle(
        engine, config={"simulation": {"base_seed": 23}}, route_data={}, scenario_id="S2",
        run_id="urban_v1_S2", random_seed=23, lifecycle_observer=persistence, level_id="l_shaped",
    )
    saved = store.list_runs(level_id="l_shaped", status="completed")[0]
    assert result is output
    assert saved.started_at_utc is not None and saved.ended_at_utc is not None
    assert saved.duration_s is not None and saved.duration_s >= 0.015
    assert saved.run_configuration == {"simulation": {"base_seed": 23}}
    assert saved.metadata["engine_run_id"] == "engine-id-1"
    assert saved.available_metrics["completed_passengers"] == 0


def test_engine_exception_finalizes_failed_without_fabricated_metrics(store):
    persistence = UrbanRunPersistence(store)
    def engine(**_kwargs):
        raise RuntimeError("synthetic engine failure")
    with pytest.raises(RuntimeError, match="synthetic engine failure"):
        _run_engine_with_lifecycle(
            engine, config={"simulation": {"base_seed": 4}}, route_data={}, scenario_id="S1",
            run_id="urban_v1_S1", random_seed=4, lifecycle_observer=persistence, level_id="t_junction",
        )
    failed = store.list_runs(level_id="t_junction", status="failed")[0]
    assert failed.ended_at_utc and failed.duration_s is not None
    assert failed.available_metrics == {}
    assert failed.metadata["error_type"] == "RuntimeError"


def test_initial_loader_observes_engine_start_and_completion(store):
    persistence = UrbanRunPersistence(store)
    config = {"simulation": {"base_seed": 31}}
    route_data = {"segments": []}
    ui_meta = {"bus_count": 4, "bus_speed_kmh": 28.0, "traffic_volume": 200}
    output = {
        "metadata": {"run_id": "initial-engine-run", "random_seed": 31},
        "passengers": [], "events": [], "queues": [], "segment_traversals": [],
    }
    def fake_engine(**_kwargs):
        running = store.list_runs(level_id="t_junction", status="running")
        assert len(running) == 1 and running[0].started_at_utc is not None
        return output
    with mock.patch.object(
        urban_app_module, "build_urban_simulation_inputs", return_value=(config, route_data, ui_meta)
    ), mock.patch("simulation.engine.run_simulation", side_effect=fake_engine):
        returned, _route, _meta, _label = urban_app_module.load_or_run_urban_simulation(
            scenario_id="S3", lifecycle_observer=persistence, level_id="t_junction"
        )
    saved = store.list_runs(level_id="t_junction", status="completed")[0]
    assert returned is output
    assert saved.scenario_id == "S3"
    assert saved.started_at_utc and saved.ended_at_utc and saved.duration_s is not None
    assert saved.metadata["engine_run_id"] == "initial-engine-run"
    assert saved.run_configuration == config


def test_async_rerun_observes_engine_boundaries_inside_worker(store):
    class Button:
        def config(self, **_kwargs):
            pass
    class Var:
        def set(self, _value):
            pass
    class Root:
        def after(self, *_args):
            return "poll-id"

    persistence = UrbanRunPersistence(store)
    app = object.__new__(urban_app_module.UrbanVisualizationApp)
    app._lifecycle_active = True
    app._run_seq = 0
    app._run_queue = queue.Queue()
    app._poll_after_id = None
    app.run_btn = Button()
    app.source_var = Var()
    app.root = Root()
    app.run_lifecycle_observer = persistence
    app.layout_mode = "l_shaped"
    output = {
        "metadata": {"run_id": "worker-engine-id", "random_seed": 18},
        "passengers": [], "events": [], "queues": [], "segment_traversals": [],
    }
    def fake_engine(**_kwargs):
        running = store.list_runs(level_id="l_shaped", status="running")
        assert len(running) == 1 and running[0].started_at_utc is not None
        return output

    with mock.patch("simulation.engine.run_simulation", side_effect=fake_engine):
        app._launch_simulation_worker(
            "S4", {"simulation": {"base_seed": 18}}, {},
            {"bus_count": 2, "bus_speed_kmh": 30, "traffic_volume": 100},
        )
        item = app._run_queue.get(timeout=3)
    saved = store.list_runs(level_id="l_shaped", status="completed")[0]
    assert item[1] is output and item[-1] is None
    assert saved.metadata["engine_run_id"] == "worker-engine-id"
    assert saved.started_at_utc and saved.ended_at_utc and saved.duration_s is not None


def test_simulation_center_creates_observer_before_initial_loader(store):
    class Widget:
        def __init__(self, *_args, **_kwargs): self.children = []
        def pack(self, **_kwargs): pass
        def pack_forget(self): pass
        def winfo_children(self): return self.children
        def destroy(self): pass
    class Root:
        def title(self, _value): pass
    class FakeApp:
        def __init__(self, *_args, **kwargs):
            self.run_lifecycle_observer = kwargs["run_lifecycle_observer"]
    page = type("Page", (), {})()
    page.active_app = None
    page.active_level5_adapter = None
    page.selected_level = None
    page.suspend_page_scrolling = lambda: None
    page.canvas = Widget()
    page.scrollbar = Widget()
    page.content = Widget()
    page.root = Root()
    page._on_simulation_mounted = None
    page._leave_active_level = lambda: None
    mount_errors = []
    page._show_mount_error = lambda *args: mount_errors.append(args)
    observed = {}
    def fake_loader(**kwargs):
        observed.update(kwargs)
        return {}, {}, {}, "fixture"

    with mock.patch.object(pages_module.tk, "Frame", Widget), \
         mock.patch.object(urban_app_module, "UrbanVisualizationApp", FakeApp), \
         mock.patch.object(urban_app_module, "load_or_run_urban_simulation", side_effect=fake_loader), \
         mock.patch("platform_shell.workspace_theme.apply_dark_graphite_to_urban_app", return_value=object()):
        pages_module.SimulationCenterPage.launch_level(page, LEVEL_BY_ID["t_junction"])
    assert not mount_errors, mount_errors
    assert observed["level_id"] == "t_junction"
    assert isinstance(observed["lifecycle_observer"], UrbanRunPersistence)
    assert page.active_app.run_lifecycle_observer is observed["lifecycle_observer"]
