"""Phase 4 Stage 5.3-A: live viewer layout/event/render stability tests."""

from __future__ import annotations

import os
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

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent, QWheelEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402

from platform_qt._bundle import load_viewer_module  # noqa: E402
from platform_qt.live_fake_preview import FakeSnapshot, make_fake_preview_factory  # noqa: E402
from platform_qt.live_renderer import LiveMapWidget  # noqa: E402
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


def _settle(qapp, ms=200):
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)
    qapp.processEvents()


@pytest.fixture()
def page(qapp, network):
    p = LiveViewerPage(network, make_fake_preview_factory(network, tick_s=0.01), fake_mode=True)
    p.resize(1100, 700)
    p.show()
    qapp.processEvents()
    yield p
    p.close(); p.deleteLater(); qapp.processEvents()


def _wheel(widget, x=550, y=340, delta=120):
    ev = QWheelEvent(QPointF(x, y), widget.mapToGlobal(QPointF(x, y)), QPoint(0, 0),
                     QPoint(0, delta), Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(widget, ev)
    return ev


def _mouse(widget, typ, x, y, buttons):
    ev = QMouseEvent(typ, QPointF(x, y), QPointF(x, y), Qt.MouseButton.LeftButton,
                     buttons, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)
    return ev


def test_wheel_event_accepted_and_zoom_cursor_anchored(page, qapp):
    w = page.map_widget
    w.grab()
    zoom_before = w.camera.zoom
    ev = _wheel(w, 550, 340, 120)
    qapp.processEvents()
    assert ev.isAccepted()
    assert w.camera.zoom > zoom_before
    # cursor-anchored: world point under cursor stays under cursor
    wx, wy = w.screen_to_world(550, 340)
    sx, sy = w.world_to_screen(wx, wy)
    assert abs(sx - 550) < 1e-6 and abs(sy - 340) < 1e-6


def test_pan_moves_do_not_rebuild_static_then_one_crisp(page, qapp):
    w = page.map_widget
    w.grab()
    builds = w.static_cache_builds
    _mouse(w, QMouseEvent.Type.MouseButtonPress, 400, 300, Qt.MouseButton.LeftButton)
    for dx in (20, 40, 60, 80, 100):
        _mouse(w, QMouseEvent.Type.MouseMove, 400 + dx, 320, Qt.MouseButton.LeftButton)
        qapp.processEvents()
    assert w.static_cache_builds == builds  # preview only, no rebuilds during drag
    _mouse(w, QMouseEvent.Type.MouseButtonRelease, 500, 320, Qt.MouseButton.NoButton)
    qapp.processEvents()
    assert w.static_cache_builds == builds  # still debouncing
    _settle(qapp, 250)
    assert w.static_cache_builds == builds + 1  # exactly one crisp rebuild
    assert w._preview_anchor is None


def test_multiple_wheel_events_bounded_final_redraw(page, qapp):
    w = page.map_widget
    w.grab()
    builds = w.static_cache_builds
    for _ in range(5):
        _wheel(w, 550, 340, 120)
        qapp.processEvents()
    assert w.static_cache_builds == builds
    _settle(qapp, 250)
    assert w.static_cache_builds == builds + 1


def test_drag_does_not_move_chrome_widgets(page, qapp):
    w = page.map_widget
    before = (page.start_btn.x(), page.clock_label.x(), page._stat_labels["cars"].x())
    _mouse(w, QMouseEvent.Type.MouseButtonPress, 400, 300, Qt.MouseButton.LeftButton)
    _mouse(w, QMouseEvent.Type.MouseMove, 520, 340, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    _mouse(w, QMouseEvent.Type.MouseButtonRelease, 520, 340, Qt.MouseButton.NoButton)
    qapp.processEvents()
    after = (page.start_btn.x(), page.clock_label.x(), page._stat_labels["cars"].x())
    assert before == after


def test_final_crisp_render_matches_direct_render(qapp, network):
    a = LiveMapWidget(network); a.resize(900, 600); a.show(); qapp.processEvents()
    a.camera.zoom_at(1.7, 450, 300); a.camera.pan_by(40, -25)
    a.grab()
    b = LiveMapWidget(network); b.resize(900, 600); b.show(); qapp.processEvents()
    b.camera.zoom_at(1.7, 450, 300); b.camera.pan_by(40, -25)
    ia, ib = a.grab().toImage(), b.grab().toImage()
    for x, y in [(10, 10), (450, 300), (800, 500), (200, 450)]:
        assert ia.pixelColor(x, y).rgba() == ib.pixelColor(x, y).rgba()
    a.close(); b.close(); a.deleteLater(); b.deleteLater(); qapp.processEvents()


def test_label_updates_do_not_shift_neighbors(page, qapp):
    x_clock = page.clock_label.x()
    x_value = page._stat_labels["cars"].x()
    base = dict(sim_time_s=0.0, vehicles=(), tls_states={}, j14_fsm_state="",
                j14_hold_s=0, j14_release_cmd=False, j14_fault_flag="NONE",
                active_cars=0, active_buses=0, status_text="Running", walking_persons=(),
                inserted_total=0, arrived_total=0, car_mean_speed_mps=None, car_mean_wait_s=None)
    for t, cars in [(0, 0), (3600, 12), (7199, 123), (5400, 5)]:
        page._on_snapshot(FakeSnapshot(**{**base, "sim_time_s": float(t), "active_cars": cars}))
        qapp.processEvents()
        assert page.clock_label.x() == x_clock
        assert page._stat_labels["cars"].x() == x_value
    assert page._stat_labels["car_speed"].text() == "—"  # missing stays honest


def _inside_window(win, widget):
    rect = widget.rect()
    top_left = widget.mapToGlobal(rect.topLeft())
    bottom_right = widget.mapToGlobal(rect.bottomRight())
    win_rect = win.rect()
    origin = win.mapToGlobal(win_rect.topLeft())
    return (origin.x() <= top_left.x() and origin.y() <= top_left.y()
            and bottom_right.x() < origin.x() + win_rect.width()
            and bottom_right.y() < origin.y() + win_rect.height())


@pytest.mark.parametrize("size", [(1326, 800), (1100, 680)])
def test_shell_live_page_no_page_scroll_and_controls_visible(qapp, tmp_path, monkeypatch, size):
    from platform_qt.shell import SmartDistrictQtWindow

    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "runs.sqlite3"))
    win = SmartDistrictQtWindow()
    win.resize(*size)
    win.show()
    qapp.processEvents()
    win._open_live_viewer("F3")
    qapp.processEvents()
    page = win.live_page
    # live page is NOT inside any QScrollArea (no whole-page scrolling)
    ancestor = page.parentWidget()
    saw_scroll = False
    while ancestor is not None:
        if isinstance(ancestor, QScrollArea):
            saw_scroll = True
            break
        ancestor = ancestor.parentWidget()
    assert not saw_scroll
    # home/simulation pages retain their scroll wrapper
    assert isinstance(win._stack_widgets["home"], QScrollArea)
    for w in (page.start_btn, page.stop_btn, page.clock_label, page.status_label,
              page.map_widget, page.sim_time_label):
        assert _inside_window(win, w), (size, w.objectName(), w.geometry())
    win.close(); win.deleteLater(); qapp.processEvents()
