"""Focused tests for UI B platform shell, design system, home selection, and mount seam."""

from __future__ import annotations

import sys
import tkinter as tk
import unittest
from unittest import mock
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from platform_shell.contracts import RunRecord
from platform_shell.design_system import FONTS, PALETTE, SPACE
from platform_shell.registry import LEVELS
from platform_shell.shell import SmartDistrictPlatform
from platform_shell.network_preview import StaticNetworkPreview
from visualization import urban_app as urban_app_module


def _assert_shell_import_graph_clean_in_subprocess(testcase: unittest.TestCase) -> None:
    """Prove shell construction/navigation imports no simulation engine.

    Runs in a fresh subprocess because full-suite collection imports
    ``simulation.engine`` (via other test modules) into this process's
    ``sys.modules``, which made in-process assertions fail spuriously.
    The child mirrors the home-selection + navigation + level-detail
    steps and asserts a clean import graph before exiting.
    """
    import subprocess
    import textwrap

    script = textwrap.dedent(
        """
        import sys
        import tkinter as tk

        from platform_shell.registry import LEVELS
        from platform_shell.shell import SmartDistrictPlatform

        root = tk.Tk()
        root.withdraw()
        platform = SmartDistrictPlatform(root)
        home = platform.pages["home"]
        for level in LEVELS:
            home.select_level(level)
        for page_id in ("home", "simulation", "transit", "analytics", "comparison", "reports"):
            platform.navigate(page_id)
        platform.pages["simulation"].show_details(LEVELS[4])
        platform.navigate("home")
        assert "simulation.engine" not in sys.modules, "simulation.engine imported by shell"
        assert "sumo_live_worker" not in sys.modules, "sumo_live_worker imported by shell"
        platform.close()  # destroys the root
        print("IMPORT-GRAPH-OK")
        """
    ).strip()
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(PROJECT_DIR),
        capture_output=True,
        text=True,
        timeout=180,
    )
    testcase.assertEqual(result.returncode, 0, result.stdout + result.stderr)
    testcase.assertIn("IMPORT-GRAPH-OK", result.stdout)


def _assert_level14_mounts_do_not_import_sumo_worker_in_subprocess(
    testcase: unittest.TestCase,
) -> None:
    """Prove mounting Levels 1-4 imports no Level 5 SUMO worker module.

    Fresh subprocess (same collection-pollution rationale as above).
    The child sets ``SMART_DISTRICT_RUN_STORE_PATH`` to a temp file
    before any mount so run persistence stays isolated from the
    production run store.
    """
    import subprocess
    import textwrap

    script = textwrap.dedent(
        """
        import os
        import sys
        import tempfile
        import tkinter as tk

        os.environ["SMART_DISTRICT_RUN_STORE_PATH"] = os.path.join(
            tempfile.mkdtemp(), "child_run_store.sqlite3"
        )

        from platform_shell.registry import LEVELS
        from platform_shell.shell import SmartDistrictPlatform

        root = tk.Tk()
        root.withdraw()
        platform = SmartDistrictPlatform(root)
        simulation_page = platform.pages["simulation"]
        for level in LEVELS[:4]:
            simulation_page.launch_level(level)
            simulation_page._leave_active_level()
        assert "sumo_live_worker" not in sys.modules, "sumo_live_worker imported by L1-4 mounts"
        assert "smart_district_2d_viewer" not in sys.modules, "L5 viewer imported by L1-4 mounts"
        platform.close()  # destroys the root
        print("IMPORT-GRAPH-OK")
        """
    ).strip()
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(PROJECT_DIR),
        capture_output=True,
        text=True,
        timeout=300,
    )
    testcase.assertEqual(result.returncode, 0, result.stdout + result.stderr)
    testcase.assertIn("IMPORT-GRAPH-OK", result.stdout)


class PlatformShellTests(unittest.TestCase):
    @staticmethod
    def _visible_text(widget: tk.Misc) -> list[str]:
        text = []
        for child in widget.winfo_children():
            value = child.cget("text") if "text" in child.keys() else ""
            if value:
                text.append(str(value))
            text.extend(PlatformShellTests._visible_text(child))
        return text

    def test_design_system_exposes_restrained_tokens(self) -> None:
        for key in ("canvas", "surface", "surface_elevated", "rail", "border", "ink", "accent", "amber", "map_ground", "map_road"):
            self.assertIn(key, PALETTE)
            self.assertTrue(PALETTE[key].startswith("#"))
        # P2.6.1-Y mandatory palette
        self.assertEqual(PALETTE["canvas"], "#151A20")
        self.assertEqual(PALETTE["accent"], "#37B69D")
        self.assertEqual(PALETTE["amber"], "#E5A94E")
        self.assertEqual(PALETTE["blue"], "#82ADE2")
        self.assertIn("page_title", FONTS)
        self.assertIn("mono_sm", FONTS)
        self.assertEqual(SPACE["md"], 12)

    def test_registry_has_agreed_names_and_preserves_existing_level_ids(self) -> None:
        self.assertEqual(
            [level.display_name for level in LEVELS],
            [
                "Level 1 — Straight Corridor",
                "Level 2 — Curved Corridor (90° turn)",
                "Level 3 — T-Junction",
                "Level 4 — Four-Way Junction",
                "Level 5 — Smart District Traffic Network",
            ],
        )
        self.assertEqual([level.level_id for level in LEVELS[:4]], ["straight", "l_shaped", "t_junction", "x_junction"])
        self.assertIn("j2_accepted_v5", LEVELS[4].internal_id)

    def test_run_record_represents_metadata_without_fabricating_metrics(self) -> None:
        record = RunRecord(
            run_id="run-example",
            level_id="level5",
            scenario_id="S3",
            completion_status="unknown",
            run_configuration={"seed": 42},
            available_metrics={"car_mean_speed_mps": None},
            artifact_references=("summary.xml",),
            provenance={"profile_id": "j2_accepted_v5"},
            compatibility={"status": "unknown"},
        )
        self.assertEqual(record.run_id, "run-example")
        self.assertIsNone(record.available_metrics["car_mean_speed_mps"])
        self.assertEqual(record.artifact_references, ("summary.xml",))

    def test_navigation_and_level_detail_do_not_import_or_start_engines(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            platform = SmartDistrictPlatform(root)
            self.assertEqual(set(platform.pages), {"home", "simulation", "transit", "analytics", "comparison", "reports"})
            self.assertEqual(platform.current_page_id, "home")
            for page_id in ("home", "simulation", "transit", "analytics", "comparison", "reports"):
                platform.navigate(page_id)
            simulation_page = platform.pages["simulation"]
            platform.navigate("simulation")
            simulation_page.show_details(LEVELS[4])
            self.assertEqual(platform.current_page_id, "simulation")
            self.assertEqual(simulation_page.selected_level, LEVELS[4])
            _assert_shell_import_graph_clean_in_subprocess(self)
            self.assertEqual(platform.root, root)
            platform.close()
            self.assertTrue(platform._closed)
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_home_master_detail_selection_and_workspaces_are_honest(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            platform = SmartDistrictPlatform(root)
            self.assertEqual(tuple(platform.pages), ("home", "simulation", "transit", "analytics", "comparison", "reports"))
            self.assertEqual(platform.current_page_id, "home")

            home = platform.pages["home"]
            home_text = self._visible_text(home)
            sidebar_text = self._visible_text(platform.sidebar)
            self.assertIn("Smart District", sidebar_text)
            self.assertIn("MOBILITY LAB", sidebar_text)
            for level in LEVELS:
                self.assertIn(level.display_name.split(" — ", 1)[-1], home_text)
            self.assertIn("Live traffic simulation (L5)", home_text)

            # Selecting every level updates the inspector preview without starting engines.
            for level in LEVELS:
                home.select_level(level)
                self.assertEqual(home.selected_level, level)
                self.assertEqual(home.preview.level_id, level.level_id)
            self.assertIn("Ready to run", " ".join(self._visible_text(home)))
            self.assertNotIn("INTEGRATED · SUMO / TRACI", self._visible_text(home))

            dashboard_text = self._visible_text(platform.pages["analytics"])
            self.assertIn("Browse historical runs", dashboard_text)
            self.assertIn("No recorded runs yet", " ".join(dashboard_text))

            platform.navigate("simulation")
            simulation_text = self._visible_text(platform.pages["simulation"])
            self.assertNotIn("INTEGRATED  ·  RUNNABLE", simulation_text)
            self.assertNotIn("INTEGRATED  ·  SUMO / TRACI", simulation_text)
            self.assertIn("Details", simulation_text)

            comparison_text = self._visible_text(platform.pages["comparison"])
            self.assertIn("No comparison results.", comparison_text)
            reports_text = self._visible_text(platform.pages["reports"])
            self.assertIn("Export unavailable", reports_text)
            _assert_shell_import_graph_clean_in_subprocess(self)
            platform.close()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_static_network_previews_draw_geometry_without_dynamic_objects(self) -> None:
        root = tk.Tk()
        root.withdraw()
        try:
            for level_id in ("straight", "l_shaped", "t_junction", "x_junction", "level5"):
                with self.subTest(level_id=level_id):
                    preview = StaticNetworkPreview(root, level_id, width=360, height=180)
                    preview.pack()
                    root.update_idletasks()
                    root.update()
                    tags = {tag for item in preview.find_all() for tag in preview.gettags(item)}
                    if level_id == "level5":
                        self.assertIn("district-reference", tags)
                    else:
                        self.assertIn("static-road", tags)
                    self.assertTrue(any(tag.startswith("static-") for tag in tags))
                    self.assertFalse(any("vehicle" in tag or "dynamic" in tag for tag in tags))
                    preview.destroy()
            root.destroy()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_z_levels_one_to_four_mount_real_visualizations_and_cleanup_on_navigation(self) -> None:
        root = tk.Tk()
        root.withdraw()
        # Reuse an existing recorded run so this lifecycle/UI check never starts
        # a simulation engine as a side effect.
        replay = PROJECT_DIR / "outputs" / "assumption_demo" / "simulation_output.json"
        output, route, meta, label = urban_app_module.load_or_run_urban_simulation(input_json=replay)
        created = []

        try:
            platform = SmartDistrictPlatform(root)
            simulation_page = platform.pages["simulation"]
            platform.navigate("simulation")
            lifecycle_calls = []

            def _load_fixture(*_args, **kwargs):
                lifecycle_calls.append((kwargs.get("level_id"), kwargs.get("lifecycle_observer")))
                return output, route, meta, label

            with mock.patch.object(
                urban_app_module,
                "load_or_run_urban_simulation",
                side_effect=_load_fixture,
            ):
                for level in LEVELS[:4]:
                    previous_app = simulation_page.active_app
                    previous_frame = simulation_page.active_level_frame
                    previous_seq = previous_app._run_seq if previous_app is not None else None
                    if previous_app is not None:
                        previous_app._run_queue.put((previous_seq, None, None, None, None, False, None))
                    simulation_page.launch_level(level)
                    app = simulation_page.active_app
                    observed_level, observer = lifecycle_calls[-1]
                    self.assertIsInstance(app, urban_app_module.UrbanVisualizationApp)
                    self.assertEqual(observed_level, level.level_id)
                    self.assertIs(app.run_lifecycle_observer, observer)
                    self.assertIs(app.root, root)
                    self.assertEqual(app.layout_mode, level.internal_id)
                    self.assertIs(app.container, simulation_page.active_level_frame)
                    self.assertIs(simulation_page.active_level_frame.master, simulation_page)
                    self.assertFalse(simulation_page.canvas.winfo_ismapped())
                    self.assertFalse(simulation_page.scrollbar.winfo_ismapped())
                    self.assertIsNotNone(app.renderer)
                    self.assertGreater(len(app.canvas.find_all()), 0)
                    self.assertTrue(app._lifecycle_active)

                    # Exercise the existing playback controls in the mounted view.
                    app._start_or_resume()
                    self.assertTrue(app.is_playing)
                    app._pause()
                    self.assertFalse(app.is_playing)
                    app._start_or_resume()
                    self.assertTrue(app.is_playing)
                    # Verify compact rail (52px) and hidden topbar while simulation is mounted
                    self.assertTrue(platform.sidebar_compact)
                    self.assertFalse(platform.topbar_visible)
                    self.assertEqual(int(platform.sidebar.cget("width")), 52)
                    platform.toggle_sidebar()
                    self.assertFalse(platform.sidebar_compact)
                    self.assertEqual(int(platform.sidebar.cget("width")), 184)
                    platform.toggle_sidebar()
                    self.assertTrue(platform.sidebar_compact)

                    # Verify UnifiedLiveDashboard state, scope, and adaptive width
                    from platform_shell.live_dashboard import UnifiedLiveDashboard

                    dash = simulation_page.active_dashboard
                    self.assertIsInstance(dash, UnifiedLiveDashboard)
                    dash.update_from_urban_app(app)
                    self.assertEqual(dash._owned_vars["op_state"].get(), "PLAYING")
                    app._pause()
                    app._set_time(30.0)
                    dash.update_from_urban_app(app)
                    self.assertEqual(dash._owned_vars["op_state"].get(), "PAUSED")
                    if level.level_id == "x_junction":
                        self.assertEqual(dash.mode, "x_junction")
                        self.assertNotIn("pax_na", dash._owned_vars)
                        self.assertNotIn("onboard_pax", dash._owned_vars)
                        self.assertNotIn("waiting_queue", dash._owned_vars)
                        self.assertNotIn("departed_trips", dash._owned_vars)
                        self.assertNotIn("completed_trips", dash._owned_vars)
                        self.assertIn("signal_waiting", dash._owned_vars)
                        self.assertIn("signal_phase", dash._owned_vars)
                        self.assertIn("30.0", dash._owned_vars["sim_time"].get())
                        dash_text = self._visible_text(dash)
                        self.assertIn("Right Now", dash_text)
                        self.assertIn("Current Bus Status", dash_text)
                        self.assertIn("Current Signal Phase", dash_text)
                        self.assertNotIn("SO FAR", dash_text)
                        self.assertNotIn("FULL RUN", dash_text)
                        self.assertNotIn("Passenger Metrics", dash_text)
                        self.assertIn("Passenger Demand Not Simulated", dash._owned_vars["footer_note"].get())
                        # At t=0.0, Phase 1 EW Through -> "EW Green"
                        app._set_time(0.0)
                        dash.update_from_urban_app(app)
                        self.assertEqual(dash._owned_vars["signal_phase"].get(), "EW Green")
                        # Level 4 consistency: green_frame & dead SimPy rows are hidden; Deterministic Baseline bar shown
                        self.assertFalse(bool(app.green_frame.winfo_manager()))
                        self.assertFalse(bool(app.config_row_one.winfo_manager()))
                        self.assertIn("Fixed Timetable", self._visible_text(simulation_page.active_level_frame))
                    else:
                        self.assertEqual(dash.mode, "corridor")
                        self.assertIn("30.0", dash._owned_vars["sim_time"].get())
                        self.assertIn("/", dash._owned_vars["active_buses"].get())
                        self.assertNotIn("cars", dash._owned_vars["active_buses"].get().lower())
                        # Verify live-only monitor: no full-run metrics in live dashboard,
                        # while app.session.metrics remains preserved for Phase B2
                        self.assertNotIn("pax_completed", dash._owned_vars)
                        self.assertNotIn("avg_wait", dash._owned_vars)
                        self.assertNotIn("avg_journey", dash._owned_vars)
                        self.assertIn("completed_passengers", app.session.metrics)
                        dash_text = self._visible_text(dash)
                        self.assertIn("Right Now", dash_text)
                        self.assertIn("Current Bus Status", dash_text)
                        self.assertIn("Passengers Waiting at Stops", dash_text)
                        self.assertIn("Onboard Passengers", dash_text)
                        self.assertNotIn("Passengers Served", dash_text)
                        self.assertNotIn("FULL-RUN SUMMARY", dash_text)
                        # Verify unified Scenario Bar & collapsed-by-default Advanced Overrides
                        self.assertFalse(bool(app._overrides_drawer.winfo_manager()))
                        app._overrides_toggle_btn.invoke()
                        self.assertTrue(bool(app._overrides_drawer.winfo_manager()))
                        app._overrides_toggle_btn.invoke()
                        self.assertFalse(bool(app._overrides_drawer.winfo_manager()))
                    # Verify mouse drag-pan and wheel zoom remain bound on canvas
                    self.assertTrue(app.canvas.bind("<B1-Motion>"))
                    self.assertTrue(app.canvas.bind("<MouseWheel>"))
                    dash.adapt_to_available_width(1100)
                    self.assertEqual(dash._current_width, 240)
                    dash.adapt_to_available_width(720)
                    self.assertEqual(dash._current_width, 220)
                    app._start_or_resume()
                    created.append(app)

                    if previous_app is not None:
                        self.assertFalse(previous_app._lifecycle_active)
                        self.assertFalse(previous_app.is_playing)
                        self.assertIsNone(previous_app._after_id)
                        self.assertGreater(previous_app._run_seq, previous_seq)
                        self.assertTrue(previous_app._run_queue.empty())
                        self.assertFalse(previous_frame.winfo_exists())
                    # One root and one platform window: level mounting must not create Toplevels.
                    self.assertEqual(len(root.winfo_children()), 1)

                last_frame = simulation_page.active_level_frame
                last_app = simulation_page.active_app
                last_seq = last_app._run_seq
                last_app._run_queue.put((last_seq, None, None, None, None, False, None))
                platform.navigate("analytics")

            self.assertEqual([app.layout_mode for app in created], [level.internal_id for level in LEVELS[:4]])
            for app in created:
                self.assertFalse(app._lifecycle_active)
                self.assertFalse(app.is_playing)
                self.assertIsNone(app._after_id)
                self.assertTrue(app._run_queue.empty())
            self.assertGreater(last_app._run_seq, last_seq)
            self.assertIsNone(simulation_page.active_app)
            self.assertIsNone(simulation_page.active_level_frame)
            self.assertFalse(last_frame.winfo_exists())
            self.assertEqual(platform.current_page_id, "analytics")
            self.assertTrue(platform.topbar_visible)
            self.assertFalse(platform.sidebar_compact)
            self.assertEqual(int(platform.sidebar.cget("width")), 184)
            _assert_level14_mounts_do_not_import_sumo_worker_in_subprocess(self)
            platform.close()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_zz_level5_embeds_in_single_root_switches_cleanly_and_cleans_up_without_sumo(self) -> None:
        import subprocess
        from platform_shell.level5_adapter import Level5WorkspaceAdapter, wait_for_pending_shutdowns

        root = tk.Tk()
        root.withdraw()
        replay = PROJECT_DIR / "outputs" / "assumption_demo" / "simulation_output.json"
        output, route, meta, label = urban_app_module.load_or_run_urban_simulation(input_json=replay)

        try:
            platform = SmartDistrictPlatform(root)
            simulation_page = platform.pages["simulation"]

            with mock.patch.object(
                subprocess,
                "Popen",
                side_effect=AssertionError("SUMO subprocess must not be launched in UI tests"),
            ):
                # Launch Level 5 from Home via the platform seam
                platform.pages["home"].select_level(LEVELS[4])
                platform.pages["home"]._launch_selected()

                self.assertEqual(platform.current_page_id, "simulation")
                # Level 5 now opens Scenario Center first; launch from there.
                self.assertIsNone(simulation_page.active_level5_adapter)
                _find_buttons(simulation_page, "Launch simulation")[0].invoke()
                adapter = simulation_page.active_level5_adapter
                self.assertIsInstance(adapter, Level5WorkspaceAdapter)
                app = simulation_page.active_app
                self.assertIsNotNone(app)
                self.assertEqual(len(root.winfo_children()), 1)
                self.assertFalse(adapter.is_running)
                self.assertIsNone(app._controller)
                self.assertGreater(len(app.canvas.find_all()), 0)

                # Host captured WM calls instead of mutating the platform root
                wm_ops = {op for op, _args in adapter.host.wm_requests}
                self.assertTrue({"title", "geometry", "minsize", "protocol"}.issubset(wm_ops))

                # Profile & scenario controls work without launching SUMO
                self.assertEqual(app.profile_var.get(), "j2_accepted_v5")
                self.assertIsNotNone(adapter.stats_panel)
                self.assertEqual(app.stat_j5_var.get(), "Adaptive")
                # Signal-status row was removed by the totals-only dashboard
                # redesign; it must not reappear as a hidden owned variable.
                self.assertNotIn("signal_status", adapter.stats_panel._owned_vars)
                # Before simulation starts, unavailable live metrics show "—"
                # (never "0"); removed traffic rows must stay absent.
                self.assertEqual(adapter.stats_panel._owned_vars["active_buses"].get(), "—")
                for removed_key in ("active_cars", "stopped_vehicles", "car_speed", "bus_speed"):
                    self.assertNotIn(removed_key, adapter.stats_panel._owned_vars)
                app.profile_var.set("e3_e4j_baseline")
                adapter._on_profile_selected()
                self.assertEqual(app.profile.profile_id, "e3_e4j_baseline")
                self.assertEqual(app.stat_j5_var.get(), "Fixed-Time")
                self.assertEqual(app.stat_j10_var.get(), "Fixed-Time")
                self.assertNotIn("signal_status", adapter.stats_panel._owned_vars)
                app.scenario_var.set("S2")
                self.assertEqual(app.scenario_var.get(), "S2")

                # Verify idle bus schedule state before simulation starts:
                # one clean next-departure value per line, from the route file.
                self.assertEqual(adapter.stats_panel._owned_vars["b1"].get(), "Next departure 0 s")
                self.assertEqual(adapter.stats_panel._owned_vars["b3"].get(), "Next departure 456 s")

                # Verify real LiveSimulationSnapshot updates live-only telemetry cleanly
                from sumo_live_worker import LiveSimulationSnapshot, LiveVehicleFrame

                snap = LiveSimulationSnapshot(
                    sim_time_s=42.0,
                    vehicles=(
                        LiveVehicleFrame("car_1", "passenger", False, 100.0, 100.0, 1.0, 0.0, 0.0, 4.5, 1.85),
                        LiveVehicleFrame("car_2", "passenger", False, 120.0, 100.0, 1.0, 0.0, 10.0, 4.5, 1.85),
                        LiveVehicleFrame("B1_1", "smart_bus", True, 140.0, 100.0, 1.0, 0.0, 8.1, 12.0, 2.55),
                    ),
                    tls_states={},
                    j14_fsm_state="S0_NORMAL_CYCLE",
                    j14_hold_s=0,
                    j14_release_cmd=False,
                    j14_fault_flag="NONE",
                    active_cars=2,
                    active_buses=1,
                    status_text="Running",
                    inserted_total=20,
                    arrived_total=3,
                    collisions_total=0,
                    teleports_total=0,
                    car_mean_speed_mps=9.45,
                    car_mean_wait_s=4.2,
                    bus_line_status={"B1": (1, 8.1), "B2": (0, None), "B3": (0, None)},
                    j5_mode="Adaptive (ext=14, skip=3)",
                    j10_mode="Adaptive (ext=8, skip=1)",
                )
                app._last_snapshot = snap
                app._apply_snapshot(snap)
                self.assertEqual(app.stat_time_var.get(), "42.0 s")
                self.assertEqual(adapter.stats_panel._owned_vars["op_state"].get(), "RUNNING")
                self.assertEqual(adapter.stats_panel._owned_vars["active_buses"].get(), "1")
                for removed_key in ("active_cars", "stopped_vehicles", "car_speed", "bus_speed"):
                    self.assertNotIn(removed_key, adapter.stats_panel._owned_vars)
                self.assertEqual(adapter.stats_panel._owned_vars["b1"].get(), "1 active · 8.1 m/s")
                self.assertEqual(adapter.stats_panel._owned_vars["b2"].get(), "Next departure 480 s")
                self.assertEqual(adapter.stats_panel._owned_vars["b3"].get(), "Next departure 456 s")
                # Confirm zero cumulative totals, zero ext=/skip=, zero raw J14 FSM in live dashboard
                l5_dash_text = " ".join(self._visible_text(adapter.stats_panel))
                self.assertNotIn("ENTERED / EXITED", l5_dash_text)
                self.assertNotIn("Collisions", l5_dash_text)
                self.assertNotIn("ext=", l5_dash_text)
                self.assertNotIn("skip=", l5_dash_text)
                self.assertNotIn("S0_NORMAL_CYCLE", l5_dash_text)
                # Mouse drag-pan and wheel zoom remain bound on Level 5 canvas
                self.assertTrue(app.canvas.bind("<B1-Motion>"))
                self.assertTrue(app.canvas.bind("<MouseWheel>"))

                # Switch from Level 5 to Level 1 using recorded replay and verify Dark Graphite chrome
                host_before = adapter.host
                with mock.patch.object(
                    urban_app_module,
                    "load_or_run_urban_simulation",
                    return_value=(output, route, meta, label),
                ):
                    simulation_page.launch_level(LEVELS[0])

                self.assertTrue(adapter._closed)
                self.assertIsNone(simulation_page.active_level5_adapter)
                self.assertFalse(host_before.winfo_exists())
                self.assertIsInstance(simulation_page.active_app, urban_app_module.UrbanVisualizationApp)
                self.assertEqual(simulation_page.active_app.layout_mode, "straight")
                self.assertEqual(str(simulation_page.active_level_frame.cget("bg")).upper(), PALETTE["canvas"].upper())
                # Renderer ground color remains untouched
                self.assertEqual(str(simulation_page.active_app.canvas.cget("bg")).lower(), "#dce7d5")

                # Launch Level 5 again, attach a mock running controller, and verify async cleanup on close
                simulation_page.launch_level(LEVELS[4], direct=True)
                adapter2 = simulation_page.active_level5_adapter
                stop_called = {"count": 0}

                class _FakeController:
                    is_running = True
                    is_paused = False
                    last_cleanup = None
                    _thread = None

                    def stop(self, join_timeout_s: float = 8.0) -> None:
                        stop_called["count"] += 1
                        self.is_running = False

                adapter2.app._controller = _FakeController()
                adapter2.stop()
                self.assertTrue(wait_for_pending_shutdowns(timeout_s=5.0))
                self.assertEqual(stop_called["count"], 1)

                platform.close()
                self.assertTrue(adapter2._closed)
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass

    def test_zzz_level5_visual_unification_signals_vehicles_and_item_reuse(self) -> None:
        """Verify unified L5 signal/vehicle styling, tag invariants, and item reuse without SUMO."""
        viewer_dir = PROJECT_DIR / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
        if str(viewer_dir) not in sys.path:
            sys.path.insert(0, str(viewer_dir))
        from network_profiles import DEFAULT_PROFILE_ID, get_network_profile
        from sumo_live_worker import LiveSimulationSnapshot, LiveTlsFrame, LiveVehicleFrame
        from sumo_network_parser import parse_smart_district_network
        from sumo_network_renderer import SumoNetworkRenderer
        from visualization.urban_model import ViewportTransform

        profile = get_network_profile(DEFAULT_PROFILE_ID)
        network = parse_smart_district_network(profile.net_xml, profile.stops_xml)

        root = tk.Tk()
        root.withdraw()
        try:
            canvas = tk.Canvas(root, width=1200, height=700)
            cam = ViewportTransform(
                network.world_min_x,
                network.world_max_x,
                network.world_min_y,
                network.world_max_y,
                1200.0,
                700.0,
            )
            renderer = SumoNetworkRenderer(canvas, network, cam)
            tls = {
                tid: LiveTlsFrame(tid, "G" * len(links), 0)
                for tid, links in network.tls_links.items()
            }
            cx = 0.5 * (network.world_min_x + network.world_max_x)
            cy = 0.5 * (network.world_min_y + network.world_max_y)
            bus = LiveVehicleFrame("B1_1", "smart_bus", True, cx, cy, 1.0, 0.0, 9.0, 12.0, 2.55)
            car_stopped = LiveVehicleFrame("car_1", "passenger", False, cx + 15.0, cy, 1.0, 0.0, 0.0, 4.5, 1.85)
            car_moving = LiveVehicleFrame("car_2", "passenger", False, cx + 30.0, cy, 1.0, 0.0, 11.0, 4.5, 1.85)

            snap = LiveSimulationSnapshot(
                sim_time_s=10.0,
                vehicles=(bus, car_stopped, car_moving),
                tls_states=tls,
                j14_fsm_state="S0_NORMAL_CYCLE",
                j14_hold_s=0,
                j14_release_cmd=False,
                j14_fault_flag="NONE",
                active_cars=2,
                active_buses=1,
                status_text="Running",
            )
            # 1. Overview zoom: housing + single circular lamp, exact tag counts, item reuse
            renderer.render_dynamic_frame(snap)
            self.assertEqual(len(canvas.find_withtag("bus")), 3)
            self.assertEqual(len(canvas.find_withtag("car")), 2)
            self.assertGreater(len(canvas.find_withtag("tls_housing")), 0)
            self.assertEqual(len(canvas.find_withtag("tls_housing")), len(canvas.find_withtag("tls_lamp")))
            self.assertEqual(len(canvas.find_withtag("tls_detail")), 0)
            # Bus windshield uses L1-4 light blue #bae6fd
            bus_fills = [canvas.itemcget(i, "fill") for i in canvas.find_withtag("bus")]
            self.assertIn("#bae6fd", bus_fills)
            # Dynamic canvas item IDs are reused across frames
            ids_f1 = tuple(canvas.find_withtag("dynamic"))
            renderer.render_dynamic_frame(snap)
            self.assertEqual(tuple(canvas.find_withtag("dynamic")), ids_f1)

            # 2. Close-up zoom: 3-lamp signal heads, bus skylights/lights, speed-driven car brake lights
            cam.zoom = 5.0
            renderer.render_dynamic_frame(snap)
            self.assertEqual(len(canvas.find_withtag("bus")), 3)
            self.assertEqual(len(canvas.find_withtag("car")), 2)
            self.assertGreater(len(canvas.find_withtag("bus_detail")), 0)
            self.assertGreater(len(canvas.find_withtag("tls_detail")), 0)
            car_detail_fills = [canvas.itemcget(i, "fill") for i in canvas.find_withtag("car_detail")]
            self.assertIn("#cbd5e1", car_detail_fills)  # light windshield
            self.assertIn("#ff2e2e", car_detail_fills)  # stopped car bright brake light
            self.assertIn("#991b1b", car_detail_fills)  # moving car dim taillight
        finally:
            root.destroy()

    def test_zzzz_level5_passenger_live_dashboard_integration(self) -> None:
        """Verify the passenger-first dashboard and live snapshot bindings."""
        from types import SimpleNamespace
        from platform_shell.level5_adapter import Level5WorkspaceAdapter
        from platform_shell.live_dashboard import UnifiedLiveDashboard

        viewer_dir = PROJECT_DIR / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
        if str(viewer_dir) not in sys.path:
            sys.path.insert(0, str(viewer_dir))
        from sumo_live_worker import LiveSimulationSnapshot
        from sumo_passenger_tracker import LivePassengerSnapshot

        root = tk.Tk()
        root.withdraw()
        try:
            dash = UnifiedLiveDashboard(root, mode="level5")
            dash.pack()
            root.update_idletasks()
            self.assertEqual(dash.winfo_reqwidth(), 320)
            self.assertEqual(dash.MIN_WIDTH, 220)
            visible_text = self._visible_text(dash)
            self.assertIn("Passenger Overview", visible_text)
            for retained in (
                "Total Waiting Passengers",
                "Total Onboard Passengers",
                "Bus Line Operations",
                "B1",
                "B2",
                "B3",
            ):
                self.assertIn(retained, visible_text)
            for removed_passenger_detail in (
                "Passengers Waiting at Each Stop",
                "Passengers Inside Each Bus Line",
                "Walking Passengers (Estimated)",
                "Avg Elapsed Wait — Current Stop Queues (s)",
                "Passengers on Buses",
                "Passengers Waiting at Stops",
            ):
                self.assertNotIn(removed_passenger_detail, visible_text)
            self.assertEqual(tuple(dash._passenger_total_vars), ("pax_waiting", "pax_onboard"))
            # "Live Monitor" title is intentionally present on L5 (P2.5.25 N17).
            for removed in (
                "Traffic and Signals",
                "Network profile",
                "Cars in Network",
                "Average Car Speed (m/s)",
                "Average Bus Speed (m/s)",
                "Vehicles below 0.3 m/s",
                "Signal Controllers",
                "Onboard not individually identified",
            ):
                self.assertNotIn(removed, visible_text)

            # 3. Passenger mode disabled (snap=None)
            Level5WorkspaceAdapter._sync_passenger_panel(dash, None)
            self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Passengers off")
            self.assertEqual(dash._owned_vars["pax_waiting"].get(), "—")
            self.assertEqual(dash._owned_vars["pax_onboard"].get(), "—")

            # 4. Older snapshot without passenger fields (backward compatibility)
            legacy_snap = SimpleNamespace(sim_time_s=10.0, active_cars=5, active_buses=1)
            Level5WorkspaceAdapter._sync_passenger_panel(dash, legacy_snap)
            self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Passengers off")
            self.assertEqual(dash._owned_vars["pax_waiting"].get(), "—")

            # The two aggregate totals match the source stop and bus maps.
            full_pax = LivePassengerSnapshot(
                sim_time_s=300.0,
                departed_total=42,
                active_pax=40,
                walking_pax=3,
                waiting_pax=29,
                onboard_pax=8,
                known_onboard_pax=8,
                unknown_onboard_pax=0,
                completed_total=2,
                failed_removed_total=0,
                waiting_by_stop={"BS01": 0, "BS03": 9, "BS12": 7, "BS04": 5, "BS10": 4, "BS14": 4},
                onboard_by_bus={"B2_1": 5, "B1_1": 3, "B3_1": 0},
                live_avg_wait_s=42.6,
                live_max_wait_s=95.0,
                completed_avg_journey_s=210.0,
                completed_avg_wait_s=None,
                reconciliation_complete=True,
                data_quality_notes=(),
            )
            Level5WorkspaceAdapter._sync_passenger_panel(dash, SimpleNamespace(passengers=full_pax, passenger_error=None))
            self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Passenger counts reconciled")
            self.assertEqual(dash._owned_vars["pax_waiting"].get(), "29")
            self.assertEqual(dash._owned_vars["pax_onboard"].get(), "8")
            self.assertEqual(len(dash._passenger_total_vars), 2)
            # Ensure cumulative completed_total is NOT shown in live KPIs
            self.assertNotIn("pax_completed", dash._owned_vars)

            # Repeated valid zero snapshots remain distinguishable from unavailable.
            zero_pax = LivePassengerSnapshot(
                sim_time_s=310.0,
                departed_total=42,
                active_pax=0,
                walking_pax=0,
                waiting_pax=0,
                onboard_pax=0,
                known_onboard_pax=0,
                unknown_onboard_pax=0,
                completed_total=42,
                failed_removed_total=0,
                waiting_by_stop={"BS01": 0, "BS03": 0},
                onboard_by_bus={"B1_1": 0},
                live_avg_wait_s=None,
                live_max_wait_s=None,
                completed_avg_journey_s=215.0,
                completed_avg_wait_s=None,
                reconciliation_complete=True,
                data_quality_notes=(),
            )
            Level5WorkspaceAdapter._sync_passenger_panel(dash, SimpleNamespace(passengers=zero_pax, passenger_error=None))
            self.assertEqual(dash._owned_vars["pax_waiting"].get(), "0")
            self.assertEqual(dash._owned_vars["pax_onboard"].get(), "0")
            self.assertEqual(tuple(dash._passenger_total_vars), ("pax_waiting", "pax_onboard"))

            # Aggregate passenger identities are unknown, but per-bus occupancy is observed.
            agg_incomplete = LivePassengerSnapshot(
                sim_time_s=320.0,
                departed_total=50,
                active_pax=None,
                walking_pax=None,
                waiting_pax=None,
                onboard_pax=14,
                known_onboard_pax=0,
                unknown_onboard_pax=14,
                completed_total=10,
                failed_removed_total=0,
                waiting_by_stop=None,
                onboard_by_bus={"B1_1": 14},
                live_avg_wait_s=None,
                live_max_wait_s=None,
                completed_avg_journey_s=None,
                completed_avg_wait_s=None,
                reconciliation_complete=False,
                data_quality_notes=("reconciliation_incomplete",),
            )
            Level5WorkspaceAdapter._sync_passenger_panel(
                dash, SimpleNamespace(passengers=agg_incomplete, passenger_error=None)
            )
            self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Counts incomplete")
            self.assertEqual(dash._owned_vars["pax_waiting"].get(), "—")
            self.assertEqual(dash._owned_vars["pax_onboard"].get(), "14")
            self.assertEqual(dash._owned_vars["pax_waiting"].get(), "—")

            # 11. Passenger query error state (without raw technical trace exposed) & stale-data clearing
            Level5WorkspaceAdapter._sync_passenger_panel(
                dash, SimpleNamespace(passengers=None, passenger_error="busstop.getPersonIDs:TraCIError")
            )
            self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Data unavailable")
            for cleared_key in ("pax_waiting", "pax_onboard"):
                self.assertEqual(dash._owned_vars[cleared_key].get(), "—")

            # 11b. Transition from valid passenger data to missing passenger snapshot clears stale values
            Level5WorkspaceAdapter._sync_passenger_panel(dash, SimpleNamespace(passengers=full_pax, passenger_error=None))
            self.assertEqual(dash._owned_vars["pax_waiting"].get(), "29")
            Level5WorkspaceAdapter._sync_passenger_panel(dash, SimpleNamespace(passengers=None, passenger_error=None))
            self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Passengers off")
            for cleared_key in ("pax_waiting", "pax_onboard"):
                self.assertEqual(dash._owned_vars[cleared_key].get(), "—")

            # Confirm Levels 1-4 modes do NOT include the Level 5 passenger section
            for mode in ("corridor", "x_junction"):
                d_other = UnifiedLiveDashboard(root, mode=mode)
                self.assertNotIn("Passenger Overview", self._visible_text(d_other))
                d_other.destroy()
        finally:
            root.destroy()

    def test_zzzz_level5_dashboard_scrolls_rows_at_compact_heights(self) -> None:
        """Keep all persistent Level 5 rows reachable at compact heights."""
        from platform_shell.live_dashboard import UnifiedLiveDashboard

        root = tk.Tk()
        try:
            root.geometry("1328x695+0+0")
            chrome = tk.Frame(root, height=240)
            chrome.pack(fill="x")
            chrome.pack_propagate(False)
            dash = UnifiedLiveDashboard(root, mode="level5")
            dash.pack(side="right", fill="y")
            root.update()

            self.assertEqual(dash.winfo_width(), 320)
            self.assertTrue(any(isinstance(child, tk.Frame) for child in dash.winfo_children()))
            self.assertTrue(hasattr(dash, "_scroll_canvas"))
            self.assertTrue(hasattr(dash, "_scrollbar"))
            visible_text = self._visible_text(dash)
            self.assertIn("Passenger Overview", visible_text)
            # "Live Monitor" title is intentionally present on L5 (P2.5.25 N17).
            for removed in (
                "Traffic and Signals",
                "Network profile",
                "Cars in Network",
                "Average Car Speed (m/s)",
                "Average Bus Speed (m/s)",
                "Vehicles below 0.3 m/s",
                "Signal Controllers",
            ):
                self.assertNotIn(removed, visible_text)
            root.geometry("1600x950+0+0")
            root.update()
            self.assertEqual(dash.winfo_width(), 320)
            dash.destroy()

            # Levels 1–4 keep their original non-scrollable dashboard structure.
            for mode in ("corridor", "x_junction"):
                other = UnifiedLiveDashboard(root, mode=mode)
                self.assertFalse(any(isinstance(child, (tk.Canvas, tk.Scrollbar)) for child in other.winfo_children()))
                other.destroy()
        finally:
            root.destroy()

    def test_zzzzz_level5_start_wiring_passengers_on_off_and_validation(self) -> None:
        """Verify P2.4 Level 5 Start wiring for Passenger OFF, ON, config, invalid XML, and stop cleanup."""
        import tempfile
        import tkinter as tk
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch

        from platform_shell.level5_adapter import Level5WorkspaceAdapter

        viewer_dir = str(Path(__file__).resolve().parents[1] / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer")
        if viewer_dir not in sys.path:
            sys.path.insert(0, viewer_dir)
        from sumo_live_worker import LiveSimulationSnapshot
        from sumo_passenger_tracker import LivePassengerSnapshot

        created_ctrls: list[dict[str, object]] = []

        class _FakeCtrl:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
                self.started = False
                self.stopped = False
                self.is_paused = False
                self._latest = None
                self.last_cleanup = SimpleNamespace(terminated_verified=True)
                created_ctrls.append(kwargs)

            @property
            def is_running(self) -> bool:
                return self.started and not self.stopped

            def start(self) -> None:
                if self.kwargs.get("enable_passengers"):
                    from sumo_live_worker import validate_passenger_route_xml

                    validate_passenger_route_xml(self.kwargs.get("passenger_route_xml"))
                self.started = True

            def stop(self, join_timeout_s: float = 8.0) -> None:
                self.stopped = True

            def get_latest_snapshot(self):
                return self._latest

        root = tk.Tk()
        root.withdraw()
        try:
            with tempfile.TemporaryDirectory() as td:
                container = tk.Frame(root)
                container.pack()
                adapter = Level5WorkspaceAdapter(container, initial_scenario="S1", passenger_count=40)
                app = adapter.mount()
                dash = adapter.stats_panel
                assert dash is not None
                # Current intentional default: passenger demand is enabled for
                # every live run (the UI no longer offers a default-off mode).
                # Enter the OFF branch explicitly for the checks below.
                self.assertEqual(app.passenger_mode_label_var.get(), "Passengers: On (continuous demand)")
                app.passengers_var.set(False)
                self.assertEqual(app.passenger_mode_label_var.get(), "Passengers: Off")

                with patch("smart_district_2d_viewer.SumoLiveController", _FakeCtrl):
                    # 1. Passenger OFF Start preserves vehicle-only baseline
                    self.assertFalse(app.passengers_var.get())
                    adapter.start()
                    self.assertEqual(len(created_ctrls), 1)
                    self.assertFalse(created_ctrls[-1]["enable_passengers"])
                    self.assertIsNone(created_ctrls[-1]["passenger_route_xml"])
                    adapter.stop()
                    self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Passengers off")

                    # 2, 6, 7. Passenger ON Start generates continuous-demand XML, enables worker, updates dashboard
                    app.passengers_var.set(True)
                    self.assertEqual(app.passenger_mode_label_var.get(), "Passengers: On (continuous demand)")
                    self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Ready")
                    adapter.start()
                    self.assertEqual(len(created_ctrls), 2)
                    self.assertTrue(created_ctrls[-1]["enable_passengers"])
                    gen_xml = Path(str(created_ctrls[-1]["passenger_route_xml"]))
                    self.assertTrue(gen_xml.is_file())
                    self.assertEqual(app._generated_passenger_meta["mode"], "continuous_v1")
                    self.assertGreater(app._generated_passenger_meta["total_passengers"], 0)
                    self.assertEqual(
                        app._generated_passenger_meta["total_passengers"],
                        gen_xml.read_text(encoding="utf-8").count("<person "),
                    )

                    # Simulate worker publishing a real passenger snapshot & polling it
                    fake_snap = LiveSimulationSnapshot(
                        sim_time_s=120.0,
                        vehicles=(),
                        tls_states={},
                        j14_fsm_state="S0_NORMAL_CYCLE",
                        j14_hold_s=0,
                        j14_release_cmd=False,
                        j14_fault_flag="NONE",
                        active_cars=10,
                        active_buses=2,
                        status_text="Running",
                        car_mean_speed_mps=9.5,
                        bus_line_status={"B1": (1, 9.0), "B2": (1, 10.0), "B3": (0, None)},
                        j2_fsm_state="S0_NORMAL_CYCLE",
                        j5_mode="Adaptive",
                        j10_mode="Adaptive",
                        passengers=LivePassengerSnapshot(
                            sim_time_s=120.0,
                            departed_total=15,
                            active_pax=15,
                            walking_pax=2,
                            waiting_pax=9,
                            onboard_pax=4,
                            known_onboard_pax=4,
                            unknown_onboard_pax=0,
                            completed_total=0,
                            failed_removed_total=0,
                            waiting_by_stop={"BS03": 5, "BS12": 4},
                            onboard_by_bus={"B1_1": 4},
                            live_avg_wait_s=18.5,
                            live_max_wait_s=31.0,
                            completed_avg_journey_s=None,
                            completed_avg_wait_s=None,
                            reconciliation_complete=True,
                            data_quality_notes=(),
                        ),
                        passenger_error=None,
                    )
                    app._controller._latest = fake_snap
                    app._poll_live_frame()
                    self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Passenger counts reconciled")
                    self.assertEqual(dash._owned_vars["pax_waiting"].get(), "9")
                    self.assertEqual(dash._owned_vars["pax_onboard"].get(), "4")
                    self.assertEqual(len(dash._passenger_total_vars), 2)
                    adapter.stop()

                    # 4, 8. Invalid passenger demand is rejected before SUMO starts and cleans up controller
                    bad_xml = Path(td) / "empty.rou.xml"
                    bad_xml.write_text("<routes></routes>", encoding="utf-8")
                    app._passenger_route_xml = bad_xml
                    adapter.start()
                    self.assertIsNone(app._controller)
                    self.assertTrue(app.status_var.get().startswith("Error:"))
                    self.assertEqual(dash._owned_vars["pax_badge"].get(), "● Data unavailable")

                    # Clean up generated run_outputs dir from test
                    import shutil

                    if gen_xml.parent.exists():
                        shutil.rmtree(gen_xml.parent, ignore_errors=True)
                adapter.cleanup()
        finally:
            root.destroy()


def _find_buttons(widget, text):
    found = []
    stack = [widget]
    while stack:
        w = stack.pop()
        try:
            if w.winfo_class() in ("Button", "TButton") and "text" in w.keys() and str(w.cget("text")) == text:
                found.append(w)
        except tk.TclError:
            pass
        stack.extend(w.winfo_children())
    return found


def _page_texts(widget) -> str:
    texts = []
    stack = [widget]
    while stack:
        w = stack.pop()
        try:
            if "text" in w.keys() and w.cget("text"):
                texts.append(str(w.cget("text")))
        except tk.TclError:
            pass
        stack.extend(w.winfo_children())
    return " | ".join(texts)


class ScenarioCenterNavigationTests(unittest.TestCase):
    def _platform(self):
        root = tk.Tk()
        root.withdraw()
        return root, SmartDistrictPlatform(root)

    def test_level5_opens_scenario_center_without_mounting(self) -> None:
        root, platform = self._platform()
        try:
            platform.navigate("simulation")
            sim_page = platform.pages["simulation"]
            from platform_shell.registry import LEVELS

            sim_page.launch_level(LEVELS[4])
            self.assertIsNone(sim_page.active_app)
            self.assertIsNone(sim_page.active_level5_adapter)
            joined = _page_texts(sim_page)
            self.assertIn("Normal Day", joined)
            self.assertIn("Morning Rush", joined)
            self.assertIn("Evening Rush", joined)
            planned = _find_buttons(sim_page, "Planned")
            self.assertEqual(len(planned), 2)
            for btn in planned:
                self.assertEqual(str(btn.cget("state")), "disabled")
            self.assertTrue(_find_buttons(sim_page, "Launch simulation"))
        finally:
            platform.close()

    def test_launch_mounts_f3_no_dropdown_and_back_returns_to_center(self) -> None:
        root, platform = self._platform()
        try:
            platform.navigate("simulation")
            sim_page = platform.pages["simulation"]
            from platform_shell.registry import LEVELS

            sim_page.launch_level(LEVELS[4])
            _find_buttons(sim_page, "Launch simulation")[0].invoke()
            self.assertIsNotNone(sim_page.active_app)
            self.assertEqual(sim_page.active_app.scenario_var.get(), "F3")
            self.assertIsNone(sim_page.active_app.scenario_combo)

            sim_page._leave_active_level()
            self.assertIsNone(sim_page.active_app)
            self.assertIn("Morning Rush", _page_texts(sim_page))

            _find_buttons(sim_page, "← Back to all levels")[0].invoke()
            self.assertIsNone(sim_page.selected_level)
            self.assertIn("Open level", _page_texts(sim_page))
        finally:
            platform.close()

    def test_direct_bypass_mounts_viewer_without_center(self) -> None:
        root, platform = self._platform()
        try:
            platform.navigate("simulation")
            sim_page = platform.pages["simulation"]
            from platform_shell.registry import LEVELS

            sim_page.launch_level(LEVELS[4], direct=True)
            self.assertIsNotNone(sim_page.active_app)
            self.assertEqual(sim_page.active_app.scenario_var.get(), "S3")
        finally:
            platform.close()

    def test_center_results_and_compare_navigation(self) -> None:
        root, platform = self._platform()
        try:
            platform.navigate("simulation")
            sim_page = platform.pages["simulation"]
            from platform_shell.registry import LEVELS

            sim_page.launch_level(LEVELS[4])
            _find_buttons(sim_page, "View Results")[0].invoke()
            self.assertEqual(platform.current_page_id, "analytics")
            platform.navigate("simulation")
            sim_page.launch_level(LEVELS[4])
            _find_buttons(sim_page, "Compare Runs")[0].invoke()
            self.assertEqual(platform.current_page_id, "comparison")
        finally:
            platform.close()

    def test_watch_shutdown_preserves_runtime_error_status(self) -> None:
        from platform_shell.level5_adapter import wait_for_pending_shutdowns

        root, platform = self._platform()
        try:
            platform.navigate("simulation")
            sim_page = platform.pages["simulation"]
            from platform_shell.registry import LEVELS

            sim_page.launch_level(LEVELS[4], direct=True)
            adapter = sim_page.active_level5_adapter
            app = sim_page.active_app
            self.assertIsNotNone(adapter)
            wait_for_pending_shutdowns(timeout_s=5.0)

            # Runtime failure followed by shutdown: error text preserved.
            adapter._active_run = None  # already finalized as failed upstream
            app.status_var.set("Error: simulated TraCI failure")
            adapter._watch_shutdown()
            self.assertEqual(app.status_var.get(), "Error: simulated TraCI failure")

            # Normal stop without a failure: generic stopped status as before.
            app.status_var.set("Running")
            adapter._watch_shutdown()
            self.assertEqual(app.status_var.get(), "Stopped")
        finally:
            platform.close()

    def test_failed_run_does_not_auto_navigate_but_stopped_does(self) -> None:
        root, platform = self._platform()
        try:
            platform.navigate("simulation")
            sim_page = platform.pages["simulation"]
            sim_page._handle_run_finished("no-such-run", "failed")
            self.assertEqual(platform.current_page_id, "simulation")
            sim_page._handle_run_finished("no-such-run", "stopped")
            self.assertEqual(platform.current_page_id, "analytics")
        finally:
            platform.close()


if __name__ == "__main__":
    unittest.main()
