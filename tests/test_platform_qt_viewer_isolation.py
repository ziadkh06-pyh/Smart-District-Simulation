"""Phase 4 Stage 1: framework isolation for shared live-viewer modules.

Non-SUMO tests only: parser/camera/profile/clock parity and snapshot
contracts, plus a clean-subprocess no-Tkinter/no-thread/no-SUMO check.
The worker module is imported (never constructed) — no controller, no
TraCI connection, no threads, no SUMO process.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
for _p in (str(ROOT), str(VIEWER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from platform_qt._bundle import load_viewer_module, load_viewport_module  # noqa: E402

parser = load_viewer_module("sumo_network_parser")
profiles_mod = load_viewer_module("network_profiles")
clock_mod = load_viewer_module("sumo_viewer_clock")
urban = load_viewport_module()
ViewportTransform = urban.ViewportTransform


@pytest.fixture(scope="module")
def locked_network():
    prof = profiles_mod.get_network_profile("j2_accepted_v5")
    return parser.parse_smart_district_network(prof.net_xml, prof.stops_xml)


def test_parser_dimensions_counts_and_stops(locked_network):
    net = locked_network
    assert net.world_min_x == pytest.approx(-46.81)
    assert net.world_max_x == pytest.approx(1446.77)
    assert net.world_min_y == pytest.approx(-1116.6)
    assert net.world_max_y == pytest.approx(48.2)
    assert len(net.normal_edges) == 56
    assert len(net.internal_edges) == 126
    assert len(net.junctions) == 20
    assert len(net.roundabouts) == 2
    assert len(net.bus_stops) == 23
    lanes = sum(len(e.lanes) for e in net.normal_edges + net.internal_edges)
    assert lanes == 210
    # curved shapes parse with >2 points on at least one lane
    assert any(len(lane.shape) > 2 for e in net.normal_edges for lane in e.lanes)


def test_coordinate_conversions_roundtrip_and_heading():
    # exact conventions from the parser module: SUMO +Y North -> world +Y South
    wx, wy = parser.sumo_to_world(100.0, 200.0)
    assert (wx, wy) == (100.0, -200.0)
    # SUMO angle is degrees CW from North
    hx, hy = parser.sumo_angle_to_world_heading(0.0)
    assert hx == pytest.approx(0.0) and hy == pytest.approx(-1.0)
    hx2, hy2 = parser.sumo_angle_to_world_heading(90.0)
    assert hx2 == pytest.approx(1.0) and abs(hy2) < 1e-9


def test_camera_fit_zoom_pan_and_roundtrip(locked_network):
    net = locked_network
    cam = ViewportTransform(
        world_min_x=net.world_min_x, world_max_x=net.world_max_x,
        world_min_y=net.world_min_y, world_max_y=net.world_max_y,
        canvas_width=1140.0, canvas_height=690.0,
    )
    cam.min_zoom = 0.85
    cam.max_zoom = 20.0
    # fit: all bounds map inside canvas at zoom 1..min
    for wx, wy in [(net.world_min_x, net.world_min_y), (net.world_max_x, net.world_max_y)]:
        sx, sy = cam.world_to_screen(wx, wy)
        assert 0 <= sx <= 1140 and 0 <= sy <= 690
    # round trip
    for wx, wy in [(0.0, 0.0), (1446.77, -1116.6), (-46.81, 48.2)]:
        sx, sy = cam.world_to_screen(wx, wy)
        bx, by = cam.screen_to_world(sx, sy)
        assert bx == pytest.approx(wx) and by == pytest.approx(wy)
    # zoom limits
    cam.zoom_at(1e6)
    assert cam.zoom <= 20.0
    cam.zoom_at(1e-6)
    assert cam.zoom >= 0.85
    # cursor-anchored zoom keeps anchor world point fixed
    cam.reset_view(); cam.min_zoom = 0.85; cam.max_zoom = 20.0
    wx0, wy0 = cam.screen_to_world(570.0, 345.0)
    cam.zoom_at(2.0, 570.0, 345.0)
    sx1, sy1 = cam.world_to_screen(wx0, wy0)
    assert sx1 == pytest.approx(570.0, abs=1e-6) and sy1 == pytest.approx(345.0, abs=1e-6)
    # pan clamps
    cam.pan_by(1e9, -1e9)
    assert abs(cam.pan_x) < 1e7 and abs(cam.pan_y) < 1e7


def test_profiles_locked_identity_and_hashes():
    assert profiles_mod.DEFAULT_PROFILE_ID == "j2_accepted_v5"
    prof = profiles_mod.NETWORK_PROFILES["j2_accepted_v5"]
    assert prof.is_default and not prof.is_isolated
    assert prof.enable_j2 and prof.enable_j5_j10 and prof.enable_j14
    result = profiles_mod.verify_profile_hashes(prof)
    assert result["net_match"] is True and result["stops_match"] is True


def test_clock_helpers_match_tk_app_delegation():
    """Pure helpers produce the exact pre-extraction Tk outputs."""
    samples = {
        0: ("06:00 AM", ("\u2600", "Day", "#FFD54A")),
        600: ("07:20 AM", ("\u2600", "Day", "#FFD54A")),
        3600: ("02:00 PM", ("\u2600", "Day", "#FFD54A")),
        4950: ("05:00 PM", ("\u25d0", "Sunset", "#FF9A45")),
        5400: ("06:00 PM", ("\u25d0", "Sunset", "#FF9A45")),
        7200: ("10:00 PM", ("\u263e", "Night", "#DCE6F2")),
    }
    for t, (clock, env) in samples.items():
        assert clock_mod.virtual_clock_text(t, 7200) == clock
        assert clock_mod.environment_state(t, 7200) == env
    assert clock_mod.environment_bucket(0, 7200) == 0
    assert clock_mod.environment_bucket(7200, 7200) == 16
    assert 0 < clock_mod.environment_bucket(5400, 7200) < 16
    # Tk app delegation parity (method math identical via fake self)
    import smart_district_2d_viewer as appmod

    class _Fake:
        end_s = 7200

    for t in samples:
        assert appmod.SmartDistrict2DViewerApp._virtual_clock_text(_Fake(), t) == clock_mod.virtual_clock_text(t, 7200)
        assert appmod.SmartDistrict2DViewerApp._environment_state(_Fake(), t) == clock_mod.environment_state(t, 7200)


def test_snapshot_contracts_frozen_frames_no_mutation():
    worker = load_viewer_module("sumo_live_worker")
    veh = worker.LiveVehicleFrame(
        veh_id="B1_1", vtype="smart_bus", is_bus=True, wx=1.0, wy=2.0,
        hx=1.0, hy=0.0, speed_mps=3.0, length_m=12.0, width_m=2.55,
    )
    with pytest.raises(Exception):
        veh.wx = 99.0  # frozen dataclass
    tls = {"J2": worker.LiveTlsFrame(tls_id="J2", ryg_state="GGg", phase_idx=0)}
    snap = worker.LiveSimulationSnapshot(
        sim_time_s=0.0, vehicles=(veh,), tls_states=tls, j14_fsm_state="IDLE",
        j14_hold_s=0, j14_release_cmd=False, j14_fault_flag="",
        active_cars=0, active_buses=1, status_text="Running",
    )
    with pytest.raises(Exception):
        snap.sim_time_s = 5.0
    # Qt-side reading must not mutate the snapshot or its nested dicts
    before = (snap.sim_time_s, dict(snap.tls_states), snap.vehicles[0].wx)
    _ = (snap.vehicles[0].veh_id, snap.tls_states["J2"].ryg_state, snap.active_buses)
    after = (snap.sim_time_s, dict(snap.tls_states), snap.vehicles[0].wx)
    assert before == after
    assert snap.vehicles[0].wx == 1.0


def test_worker_module_imports_without_controller_or_threads():
    before = threading.active_count()
    worker = load_viewer_module("sumo_live_worker")
    assert threading.active_count() == before
    assert callable(worker.SumoLiveController)
    assert callable(worker.extract_live_snapshot)
    assert load_viewer_module("sumo_live_worker") is worker  # single identity
    assert worker.SPEED_STEP_DELAYS_S.keys() == {"1x", "2x", "5x", "10x"}


def test_clean_subprocess_no_tkinter_no_sumo_no_threads():
    code = (
        "import sys, threading; sys.path.insert(0, r'" + str(ROOT) + "'); "
        "import platform_qt.shell; "
        "from platform_qt._bundle import load_viewer_module, load_viewport_module; "
        "p=load_viewer_module('sumo_network_parser'); "
        "pr=load_viewer_module('network_profiles'); "
        "u=load_viewport_module(); "
        "w=load_viewer_module('sumo_live_worker'); "
        "assert 'tkinter' not in sys.modules, 'tkinter loaded'; "
        "assert threading.active_count()==1, [t.name for t in threading.enumerate()]; "
        "assert w.SumoLiveController.__name__=='SumoLiveController'; "
        "assert pr.DEFAULT_PROFILE_ID=='j2_accepted_v5'; "
        "print('CLEAN_OK')"
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=180,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1"},
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "CLEAN_OK" in result.stdout
