"""Phase 4 Stage 4: live viewer page tests (fake preview only, no SUMO)."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
for _p in (str(ROOT), str(VIEWER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from platform_qt._bundle import load_viewer_module  # noqa: E402
from platform_qt.live_bridge import BridgeState  # noqa: E402
from platform_qt.live_fake_preview import (  # noqa: E402
    FakePassengerSnapshot,
    FakePreviewController,
    FakeVehicleFrame,
    make_fake_preview_factory,
)
from platform_qt.live_viewer_page import LiveViewerPage  # noqa: E402

profiles = load_viewer_module("network_profiles")
parser = load_viewer_module("sumo_network_parser")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


@pytest.fixture(scope="module")
def network():
    prof = profiles.get_network_profile("j2_accepted_v5")
    return parser.parse_smart_district_network(prof.net_xml, prof.stops_xml)


def _pump(qapp, cond, timeout_s=6.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    qapp.processEvents()
    return bool(cond())


@pytest.fixture()
def page(qapp, network):
    factory = make_fake_preview_factory(network, sim_s_per_tick=25.0, tick_s=0.01)
    p = LiveViewerPage(network, factory, fake_mode=True)
    p.resize(1326, 800)
    p.show()
    qapp.processEvents()
    yield p
    if p.bridge.is_active:
        p.bridge.request_stop()
        _pump(qapp, lambda: p.state in ("COMPLETED", "STOPPED", "ERROR"))
    p.close()
    p.deleteLater()
    qapp.processEvents()


def test_construction_initial_idle_state_and_fake_badge(page):
    assert page.state == BridgeState.IDLE
    assert page.start_btn.isEnabled()
    assert not page.pause_btn.isEnabled()
    assert not page.stop_btn.isEnabled()
    assert page.status_label.text() == "Ready"
    assert page.clock_label.text() == "06:00 AM"
    assert page.env_label.text() == "Day"
    texts = [w.text() for w in page.findChildren(QLabel)]
    assert any("Preview Mode — No Simulation Running" in t for t in texts)


def test_start_pause_resume_stop_transitions(page, qapp):
    page.start_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.RUNNING)
    assert not page.start_btn.isEnabled()
    assert page.pause_btn.isEnabled() and page.pause_btn.text() == "Pause"
    assert page.stop_btn.isEnabled()
    page.pause_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.PAUSED)
    assert page.pause_btn.text() == "Resume"
    assert page.status_label.text() == "Paused"
    page.pause_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.RUNNING)
    assert page.pause_btn.text() == "Pause"
    page.stop_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.STOPPED)
    assert page.status_label.text() == "Stopped"
    assert page.start_btn.isEnabled()
    assert not page.stop_btn.isEnabled()


def test_duplicate_start_prevention(page, qapp):
    page.start_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.RUNNING)
    # Start is disabled while running; direct call also rejected by bridge
    assert not page.start_btn.isEnabled()
    assert page.bridge.start(make_fake_preview_factory(page.map_widget.network)) is False
    page.stop_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.STOPPED)


def test_speed_selection_forwards_to_bridge(page, qapp):
    page.start_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.RUNNING)
    for label in ("1x", "5x", "10x", "2x"):
        page.speed_combo.setCurrentText(label)
        qapp.processEvents()
        assert page.bridge._controller._speed_label == label
    page.stop_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.STOPPED)


def test_clock_and_env_derived_from_snapshot(page, qapp, network):
    from platform_qt.live_fake_preview import FakeSnapshot

    snap = FakeSnapshot(
        sim_time_s=3600.0, vehicles=(), tls_states={}, j14_fsm_state="NORMAL_CYCLE",
        j14_hold_s=0, j14_release_cmd=False, j14_fault_flag="NONE",
        active_cars=2, active_buses=1, status_text="Running", walking_persons=(),
        inserted_total=10, arrived_total=8, car_mean_speed_mps=7.5, car_mean_wait_s=2.0,
    )
    page._on_snapshot(snap)
    qapp.processEvents()
    assert page.clock_label.text() == "02:00 PM"
    assert page.env_label.text() == "Day"
    assert page.sim_time_label.text() == "Simulation Time: 3600.0 s"
    assert page._stat_labels["sim_time"].text() == "3600.0 s"
    assert page._stat_labels["cars"].text() == "2"
    assert page._stat_labels["buses"].text() == "1"
    assert page._stat_labels["walking"].text() == "0"
    assert page._stat_labels["throughput"].text() == "10 / 8"
    assert page._stat_labels["car_speed"].text() == "7.50 m/s"
    # sunset / night from the same snapshot time source
    page._on_snapshot(FakeSnapshot(**{**snap.__dict__, "sim_time_s": 5400.0}))
    assert page.env_label.text() == "Sunset"
    page._on_snapshot(FakeSnapshot(**{**snap.__dict__, "sim_time_s": 7200.0}))
    assert page.env_label.text() == "Night"
    assert page.clock_label.text() == "10:00 PM"
    # missing optional stats show unavailable dash, never invented values
    bare = FakeSnapshot(
        sim_time_s=10.0, vehicles=(), tls_states={}, j14_fsm_state="", j14_hold_s=0,
        j14_release_cmd=False, j14_fault_flag="NONE", active_cars=0, active_buses=0,
        status_text="Running", walking_persons=None,
    )
    page._on_snapshot(bare)
    assert page._stat_labels["throughput"].text() == "—" or page._stat_labels["throughput"].text() == "0 / 0"
    assert page._stat_labels["car_speed"].text() == "—"


def test_passenger_dashboard_uses_live_counts_and_active_bus_frames(page, qapp):
    from types import SimpleNamespace
    from platform_qt._bundle import load_platform_module

    ROUTE_COLORS = load_platform_module("transit_data").ROUTE_COLORS

    buses = (
        FakeVehicleFrame("B1_1", "smart_bus", True, 0, 0, 1, 0, 5, 12, 2.55),
        FakeVehicleFrame("B1_2", "smart_bus", True, 0, 0, 1, 0, 5, 12, 2.55),
        FakeVehicleFrame("B3_1", "smart_bus", True, 0, 0, 1, 0, 5, 12, 2.55),
        FakeVehicleFrame("car_1", "car", False, 0, 0, 1, 0, 5, 4.5, 1.85),
    )
    snap = SimpleNamespace(
        sim_time_s=12.0, vehicles=buses, passengers=FakePassengerSnapshot(4, 6),
        bus_line_status={"B1": (0, None), "B2": (0, None), "B3": (0, None)},
        active_cars=1, active_buses=3, walking_persons=(),
        inserted_total=0, arrived_total=0, car_mean_speed_mps=None, car_mean_wait_s=None,
    )

    page._on_snapshot(snap)
    qapp.processEvents()

    assert page.passenger_total_label.text() == "10"
    assert page._passenger_labels["waiting"].text() == "4"
    assert page._passenger_labels["onboard"].text() == "6"
    assert tuple(page._bus_line_labels) == ("B1", "B2", "B3")
    assert {line: label.text() for line, label in page._bus_line_labels.items()} == {
        "B1": "2", "B2": "0", "B3": "1",
    }
    line_names = {widget.text(): widget for widget in page.findChildren(QLabel)
                  if widget.text() in ("Line 1", "Line 2", "Line 3")}
    for line in page._bus_line_labels:
        assert ROUTE_COLORS[line] in line_names[f"Line {line[1:]}"].styleSheet()


def test_passenger_dashboard_shows_unavailable_data_as_dash(page, qapp):
    from types import SimpleNamespace

    snap = SimpleNamespace(
        sim_time_s=0.0, vehicles=None, passengers=None, active_cars=None, active_buses=None,
        walking_persons=None, inserted_total=None, arrived_total=None,
        car_mean_speed_mps=None, car_mean_wait_s=None,
    )
    page._on_snapshot(snap)
    qapp.processEvents()

    assert page.passenger_total_label.text() == "—"
    assert page._passenger_labels["waiting"].text() == "—"
    assert page._passenger_labels["onboard"].text() == "—"
    assert {line: label.text() for line, label in page._bus_line_labels.items()} == {
        "B1": "—", "B2": "—", "B3": "—",
    }


def test_layer_toggles_update_renderer(page, qapp):
    w = page.map_widget
    w.grab()
    builds = w.static_cache_builds
    for key in ("labels", "station_names", "arrows", "internal", "env"):
        chk = page._layer_checks[key]
        chk.setChecked(False)
        qapp.processEvents()
        w.grab()
        assert w.static_cache_builds > builds
        builds = w.static_cache_builds
        chk.setChecked(True)
        qapp.processEvents()
        w.grab()


def test_camera_buttons_fit_zoom(page, qapp):
    w = page.map_widget
    z0 = w.camera.zoom
    zin = next(b for b in page.findChildren(type(page.start_btn)) if b.text() == "Zoom In")
    zout = next(b for b in page.findChildren(type(page.start_btn)) if b.text() == "Zoom Out")
    fit = next(b for b in page.findChildren(type(page.start_btn)) if b.text() == "Fit")
    zin.click(); qapp.processEvents()
    assert w.camera.zoom > z0
    zout.click(); qapp.processEvents()
    fit.click(); qapp.processEvents()
    assert w.camera.zoom == pytest.approx(1.0)
    # drag pan + wheel zoom primitives preserved
    assert w.world_to_screen(0, 0) is not None


def test_fake_preview_deterministic_and_terminal(page, qapp, network):
    fake_a = FakePreviewController(network, sim_s_per_tick=25.0, tick_s=0.01)
    snap_a = fake_a._build_snapshot(finished=False)
    snap_b = fake_a._build_snapshot(finished=False)
    assert snap_a.sim_time_s == snap_b.sim_time_s == 0.0
    lines = {v.veh_id[:2] for v in snap_a.vehicles if v.is_bus}
    assert lines == {"B1", "B2", "B3"}
    assert snap_a.active_cars == 6 and snap_a.active_buses == 3
    assert snap_a.passengers is not None
    assert isinstance(snap_a.passengers.waiting_pax, int)
    assert isinstance(snap_a.passengers.onboard_pax, int)
    assert len(snap_a.walking_persons) == 3
    tls_before = dict(snap_a.tls_states)
    _ = fake_a._build_snapshot(finished=False)
    assert dict(snap_a.tls_states) == tls_before  # published snapshot not mutated

    # completion path through the page (fast fake)
    page2_factory = make_fake_preview_factory(network, end_s=100.0, sim_s_per_tick=25.0, tick_s=0.005)
    page.set_controller_factory(page2_factory)
    page.start_btn.click()
    assert _pump(qapp, lambda: page.state == BridgeState.COMPLETED, timeout_s=6.0)
    assert page.status_label.text() == "Completed"
    # no duplicate terminal handling on late stop
    page.stop_btn.click()
    qapp.processEvents()
    assert page.state == BridgeState.COMPLETED


def test_error_state_preserved(page, qapp):
    page._on_terminal("ERROR", "FakeWorkerError: boom")
    qapp.processEvents()
    assert page.status_label.text().startswith("Error:")


def test_stage41_blue_ivory_chrome_and_no_amber(page, qapp):
    from platform_qt.live_viewer_page import _VIEWER_STYLE

    for hex_color in ("#173B63", "#3478B8", "#DCE8F2", "#F4F0E6", "#252D38"):
        assert hex_color in _VIEWER_STYLE
    # no gold/amber accents remain in the viewer chrome stylesheet
    for amber in ("#E5A94E", "#C89D54", "#FBBF24", "#f59e0b"):
        assert amber not in _VIEWER_STYLE
    sheet = page.styleSheet()
    assert "#3478B8" in sheet and "#173B63" in sheet
    # clock label is ivory, not gold
    assert "#F4F0E6" in page.clock_label.styleSheet()
    assert "#FBBF24" not in page.clock_label.styleSheet()
    # fake badge still present and blue-styled via Pill rule
    texts = [w.text() for w in page.findChildren(QLabel)]
    assert any("Preview Mode — No Simulation Running" in t for t in texts)
    # global Phase 1-3 theme untouched by the viewer-local override
    from platform_qt import theme as _theme

    assert _theme.ACCENT == "#37B69D" and _theme.AMBER_TEXT == "#C89D54"


def test_no_tkinter_or_traci_import_subprocess():
    code = (
        "import sys; sys.path.insert(0, r'" + str(ROOT) + "'); "
        "import platform_qt.live_viewer_page, platform_qt.live_fake_preview, platform_qt.live_renderer; "
        "assert 'tkinter' not in sys.modules; "
        "assert 'traci' not in sys.modules; "
        "assert 'sumo_live_worker' not in sys.modules; "
        "print('VIEWER_CLEAN')"
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=180,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "VIEWER_CLEAN" in result.stdout
