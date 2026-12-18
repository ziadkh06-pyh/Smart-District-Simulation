"""P2.6.1-R post-stop Results: finish callbacks, pause-at-horizon, capture.

Isolated tmp stores / fakes only; no SUMO, no production DB contact.
"""

from __future__ import annotations

import json
import tkinter as tk
from types import SimpleNamespace

import pytest

pytest.importorskip("tkinter")

from platform_shell.pages import AnalyticsDashboardPage, SimulationCenterPage  # noqa: E402
from platform_shell.run_store import RunStore, iso_utc, metric_states  # noqa: E402
from platform_shell.urban_run_persistence import UrbanRunPersistence  # noqa: E402


@pytest.fixture()
def store(tmp_path):
    return RunStore(tmp_path / "post_stop.sqlite3", recover_orphans=False)


def _fake_app_with_l4(sim):
    return SimpleNamespace(
        session=SimpleNamespace(level4_sim=sim),
        time_var=SimpleNamespace(get=lambda: 30.0),
        source_var=SimpleNamespace(set=lambda _v: None),
    )


def test_complete_level4_invokes_callback_once(store):
    from visualization.level4_network import Level4NetworkSimulation

    persistence = UrbanRunPersistence(store)
    calls = []
    persistence.on_run_finished = lambda rid, st: calls.append((rid, st))
    app = _fake_app_with_l4(Level4NetworkSimulation(horizon_min=180.0))
    persistence.start_level4(app)
    persistence.complete_level4(app)
    persistence.complete_level4(app)  # second call is a no-op (id cleared)
    assert len(calls) == 1
    assert calls[0][1] == "completed"
    assert persistence.last_finished_run_id == calls[0][0]
    assert store.get_run(calls[0][0]).completion_status == "completed"


def test_finalize_level4_stopped_invokes_callback_and_stamps_partial(store):
    from visualization.level4_network import Level4NetworkSimulation

    persistence = UrbanRunPersistence(store)
    calls = []
    persistence.on_run_finished = lambda rid, st: calls.append((rid, st))
    app = _fake_app_with_l4(Level4NetworkSimulation(horizon_min=180.0))
    persistence.start_level4(app)
    rid = persistence.finalize_level4_stopped(app)
    assert rid is not None
    assert calls == [(rid, "stopped")]
    record = store.get_run(rid)
    assert record.completion_status == "stopped"
    assert record.metadata["termination_reason"] == "user_stop"
    # Second Stop with no active record is a harmless no-op.
    assert persistence.finalize_level4_stopped(app) is None
    assert len(calls) == 1


def test_workspace_close_suppresses_callback(store):
    from visualization.level4_network import Level4NetworkSimulation

    persistence = UrbanRunPersistence(store)
    calls = []
    persistence.on_run_finished = lambda rid, st: calls.append((rid, st))
    app = _fake_app_with_l4(Level4NetworkSimulation(horizon_min=180.0))
    persistence.attach(app)
    persistence.start_level4(app)
    persistence.stop_open_runs("workspace_closed")
    assert calls == []
    records = store.list_runs(level_id="x_junction")
    assert records and records[0].completion_status == "stopped"


def test_engine_finish_does_not_invoke_but_notify_does(store):
    persistence = UrbanRunPersistence(store)
    calls = []
    persistence.on_run_finished = lambda rid, st: calls.append((rid, st))
    rec = store.create_run("straight", scenario_id="S0", run_configuration={})
    persistence._active_runs[rec.run_id] = {"level_id": "straight"}
    persistence._finish(
        rec.run_id, "completed", {"avg_waiting_time_min": 5.0}, {},
        ended_at_utc=iso_utc(),
    )
    assert calls == []  # engine completion alone must not navigate
    assert persistence.last_finished_run_id == rec.run_id
    persistence.notify_playback_finished(SimpleNamespace())
    assert calls == [(rec.run_id, "completed")]


def test_adapter_finish_invokes_but_direct_finalize_does_not(store):
    from platform_shell.level5_adapter import Level5WorkspaceAdapter, _ActiveLevel5Run

    def make_adapter(calls):
        adapter = object.__new__(Level5WorkspaceAdapter)
        adapter._closed = False
        adapter._run_store = store
        adapter._store_error = None
        adapter.on_run_finished = lambda rid, st: calls.append((rid, st))
        adapter.last_finished_run_id = None
        ctrl = SimpleNamespace(
            run_metrics={}, last_passenger_summary=None, last_run_result=None,
            last_cleanup=None, run_dir=None,
        )
        adapter.app = SimpleNamespace(
            _controller=ctrl,
            _last_snapshot=None,
            status_var=SimpleNamespace(get=lambda: "Ready", set=lambda _v: None),
        )
        cfg = {"passengers_enabled": False}
        adapter._active_run = _ActiveLevel5Run(
            run_id=store.create_run("level5", scenario_id="S3", run_configuration=cfg).run_id,
            passengers_enabled=False,
            configured_passenger_count=None,
            passenger_demand_count=None,
            run_configuration_json=json.dumps(cfg, sort_keys=True),
        )
        return adapter

    calls: list = []
    adapter = make_adapter(calls)
    adapter._finish_level5("stopped")
    assert len(calls) == 1 and calls[0][1] == "stopped"
    assert adapter.last_finished_run_id == calls[0][0]

    calls2: list = []
    adapter2 = make_adapter(calls2)
    ctx = adapter2._active_run
    adapter2._active_run = None
    adapter2._finalize_level5("stopped", ctx, termination_reason="workspace_closed")
    assert calls2 == []  # workspace-close path never triggers navigation


def test_l4_tick_pauses_at_horizon_and_opens_results(tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "s.sqlite3"))
    from visualization.level4_network import Level4NetworkSimulation
    from visualization.urban_app import UrbanLevelLauncher

    root = tk.Tk()
    root.withdraw()
    try:
        launcher = UrbanLevelLauncher(root, initial_scenario="S0")
        launcher.open_level("x_junction")
        app = launcher.active_app
        assert app is not None
        persistence = UrbanRunPersistence(RunStore(tmp_path / "s.sqlite3", recover_orphans=False))
        calls = []
        persistence.on_run_finished = lambda rid, st: calls.append((rid, st))
        persistence.attach(app)
        app._start_or_resume()  # creates the L4 playback record
        duration = float(app.bus_interp.duration_min)
        app.time_var.set(duration - 0.01)
        app.is_playing = True
        app._tick()
        assert not app.is_playing
        assert float(app.time_var.get()) == duration
        assert len(calls) == 1 and calls[0][1] == "completed"
        record = persistence.store.get_run(calls[0][0])
        assert record.completion_status == "completed"
        assert record.run_configuration.get("model") == "deterministic_timetable"
        # Second play-through creates a NEW record and fires for that run id.
        app._start_or_resume()
        app.time_var.set(duration - 0.01)
        app.is_playing = True
        app._tick()
        assert len(calls) == 2
        assert calls[1][0] != calls[0][0] and calls[1][1] == "completed"
        app.cleanup()
    finally:
        root.destroy()


def test_capture_extras_from_session_output():
    root = tk.Tk()
    root.withdraw()
    try:
        page = SimulationCenterPage(root)
        page.active_app = SimpleNamespace(
            layout_mode="straight",
            session=SimpleNamespace(
                simulation_output={
                    "queues": [
                        {"time_min": 0.5, "total_queue_count": 2},
                        {"time_min": 0.5, "total_queue_count": 1},
                        {"time_min": 1.0, "total_queue_count": 0},
                    ],
                    "passengers": [
                        {"status": "completed", "alighting_time_min": 3.0},
                        {"status": "completed", "alighting_time_min": 1.5},
                        {"status": "waiting", "alighting_time_min": None},
                    ],
                },
                level4_sim=None,
            ),
        )
        extras = page._capture_extras("any-run-id")
        assert extras["kind"] == "corridor"
        assert extras["waiting_series"] == [(0.5, 3), (1.0, 0)]
        assert extras["completed_series"] == [(1.5, 1), (3.0, 2)]
    finally:
        root.destroy()


def test_capture_extras_l5_includes_passenger_series():
    root = tk.Tk()
    root.withdraw()
    try:
        page = SimulationCenterPage(root)
        page.active_level5_adapter = SimpleNamespace(
            controller=SimpleNamespace(run_dir="/tmp/fake_run_dir"),
            _passenger_series=[(10.0, 2, 1, 3, 0), (20.0, 1, 2, 3, 1)],
        )
        extras = page._capture_extras("any-run-id")
        assert extras["kind"] == "l5"
        assert extras["run_directory"] == "/tmp/fake_run_dir"
        assert extras["passenger_series"] == [(10.0, 2, 1, 3, 0), (20.0, 1, 2, 3, 1)]
    finally:
        root.destroy()


def test_show_run_opens_exact_record_and_hides_picker(store, tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(store.path))
    rec = store.create_run(
        "straight", scenario_id="S0",
        run_configuration={"simulation": {"base_seed": 142, "duration_min": 180},
                           "fleet": {"fleet_size": 6, "operating_speed_kmh": 30}},
    )
    metrics = {"completed_passengers": 36, "avg_waiting_time_min": 7.5}
    store.finish_run(rec.run_id, "completed", available_metrics=metrics,
                     metric_status=metric_states(metrics))
    root = tk.Tk()
    root.withdraw()
    try:
        page = AnalyticsDashboardPage(root)
        page.show_run(rec.run_id, extras={})
        assert page._list_panel.winfo_manager() == ""  # picker hidden after exact-run open
        texts: list[str] = []

        def collect(w):
            try:
                if "text" in w.keys() and w.cget("text"):
                    texts.append(str(w.cget("text")))
            except tk.TclError:
                pass
            for c in w.winfo_children():
                collect(c)

        collect(page._detail)
        joined = " ".join(texts)
        assert rec.run_id[:8] in joined
        assert "Completed" in joined
        assert "Back to Live Simulation" in joined or "36" in joined
    finally:
        root.destroy()
