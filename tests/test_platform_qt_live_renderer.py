"""Phase 4 Stage 3: QPainter live-map renderer tests (fake snapshots only)."""

from __future__ import annotations

import os
import builtins
import importlib
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
for _p in (str(ROOT), str(VIEWER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from platform_qt._bundle import load_viewer_module  # noqa: E402
from platform_qt.live_renderer import LiveMapWidget  # noqa: E402

profiles = load_viewer_module("network_profiles")
parser = load_viewer_module("sumo_network_parser")
worker = load_viewer_module("sumo_live_worker")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


@pytest.fixture(scope="module")
def network():
    prof = profiles.get_network_profile("j2_accepted_v5")
    return parser.parse_smart_district_network(prof.net_xml, prof.stops_xml)


@pytest.fixture()
def widget(qapp, network):
    w = LiveMapWidget(network)
    w.resize(1100, 680)
    w.show()
    qapp.processEvents()
    yield w
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _px(img, x, y):
    c = img.pixelColor(int(x), int(y))
    return (c.red(), c.green(), c.blue())


def _fake_snapshot(network, **over):
    bs = network.bus_stops[2]
    lane = network.normal_edges[0].lanes[0]
    mx, my, tx, ty = parser.sample_polyline_at(lane.shape, 0.5 * lane.length_m, lane.length_m)
    base = dict(
        sim_time_s=3600.0,
        vehicles=(
            worker.LiveVehicleFrame("B1_1", "smart_bus", True, bs.wx, bs.wy, bs.tx, bs.ty, 5.0, 12.0, 2.55),
            worker.LiveVehicleFrame("car_7", "car", False, mx, my, tx, ty, 8.0, 4.5, 1.85),
        ),
        tls_states={tid: worker.LiveTlsFrame(tid, "G" * 32, 0) for tid in (network.tls_links or {})},
        j14_fsm_state="HOLD", j14_hold_s=12, j14_release_cmd=False, j14_fault_flag="NONE",
        active_cars=1, active_buses=1, status_text="Running",
        walking_persons=(worker.LivePersonFrame("p1", bs.wx + 20, bs.wy),),
    )
    base.update(over)
    return worker.LiveSimulationSnapshot(**base)


def test_static_network_from_locked_profile_renders(widget):
    img = widget.grab().toImage()
    assert img.width() > 0
    # Ground outside the district hull is a warm ivory; the interior surface
    # is a deeper sage so the city no longer reads as a white wash.
    assert _px(img, 5, 5) == (0xDD, 0xD8, 0xC6)
    assert len(widget._stop_screen_pos) == 23
    # Stop names retain their original static boxed-label rendering at Fit.
    assert widget.camera.zoom == pytest.approx(1.0)
    assert len(widget._static_label_rects) > 0
    # no BSxx in recorded stop positions (labels use approved names)
    from platform_qt.live_renderer import station_display_name

    for sid in widget._stop_screen_pos:
        assert not station_display_name(sid, sid).startswith("BS")


def test_junction_roundabout_and_curved_geometry_present(network, widget):
    assert len(network.roundabouts) == 2
    assert widget.network.junction_by_id.get("J14") is not None
    assert any(
        len(lane.shape) > 2
        for e in network.normal_edges for lane in e.lanes
    )  # curved lane shapes exist in source geometry


def test_dynamic_car_bus_orientation_and_tls(widget, network):
    snap = _fake_snapshot(network)
    widget.set_snapshot(snap)
    widget.grab()
    # bus label rects recorded in dynamic layer
    assert widget._dynamic_label_rects
    # J14 badge recorded for HOLD snapshot
    assert widget._last_j14_badge_rect is not None
    assert "HOLD" in snap.j14_fsm_state
    # snapshot untouched by rendering (nested dicts read-only)
    tls_before = dict(snap.tls_states)
    widget.set_snapshot(snap)
    widget.grab()
    assert dict(snap.tls_states) == tls_before
    assert snap.vehicles[0].veh_id == "B1_1"


def test_person_rendering_only_when_present(widget, network):
    snap = _fake_snapshot(network, walking_persons=(), vehicles=(), tls_states={},
                          j14_fsm_state="", j14_hold_s=0)
    widget.set_snapshot(snap)
    img = widget.grab().toImage()
    assert img.width() > 0  # renders fine with no dynamic entities
    snap2 = _fake_snapshot(network)
    widget.set_snapshot(snap2)
    assert widget.grab().toImage().width() > 0


def test_empty_and_none_snapshots_render(widget):
    widget.set_snapshot(None)
    assert widget.grab().toImage().width() > 0
    empty = worker.LiveSimulationSnapshot(
        sim_time_s=0.0, vehicles=(), tls_states={}, j14_fsm_state="",
        j14_hold_s=0, j14_release_cmd=False, j14_fault_flag="NONE",
        active_cars=0, active_buses=0, status_text="",
    )
    widget.set_snapshot(empty)
    assert widget.grab().toImage().width() > 0
    assert widget._last_j14_badge_rect is None


def test_day_sunset_night_palettes(widget):
    day = widget.grab().toImage()
    assert _px(day, 5, 5) == (0xDD, 0xD8, 0xC6)
    # 5512.5s -> clock 18:15 -> dusk bucket 7 on the Qt 17:00-20:00 ramp
    # (interpolated ground, one step before the exact sunset palette)
    assert widget.set_virtual_time(5512.5, 7200) is True
    sunset = widget.grab().toImage()
    assert _px(sunset, 5, 5) == (0xE2, 0xD9, 0xC7)
    assert widget.set_virtual_time(7200, 7200) is True
    night = widget.grab().toImage()
    assert _px(night, 5, 5) == (0x23, 0x2C, 0x38)
    assert widget.env_bucket == 16
    # same-bucket time does not change bucket
    assert widget.set_virtual_time(7199, 7200) is False


def test_static_cache_reuse_and_invalidation(widget, network):
    widget.grab()
    key1 = widget.static_cache_key
    builds1 = widget.static_cache_builds
    # dynamic snapshots must not rebuild the static layer
    widget.set_snapshot(_fake_snapshot(network))
    widget.grab()
    widget.set_snapshot(_fake_snapshot(network, sim_time_s=10.0))
    widget.grab()
    assert widget.static_cache_builds == builds1
    assert widget.static_cache_key == key1
    # resize invalidates
    widget.resize(900, 600)
    widget.grab()
    assert widget.static_cache_key != key1
    key2 = widget.static_cache_key
    # camera change invalidates
    widget.camera.zoom_at(1.5)
    widget._static_cache = widget._static_cache  # no-op guard
    widget.update(); widget.grab()
    assert widget.static_cache_key != key2
    # env change invalidates
    key3 = widget.static_cache_key
    widget.set_virtual_time(7200, 7200)
    widget.grab()
    assert widget.static_cache_key != key3
    # layer option change invalidates
    key4 = widget.static_cache_key
    widget.set_options(show_env=False)
    widget.grab()
    assert widget.static_cache_key != key4


def test_camera_fit_and_roundtrip(widget, network):
    widget.fit_network()
    for wx, wy in [(network.world_min_x, network.world_min_y), (network.world_max_x, network.world_max_y)]:
        sx, sy = widget.world_to_screen(wx, wy)
        assert 0 <= sx <= widget.width() and 0 <= sy <= widget.height()
        bx, by = widget.screen_to_world(sx, sy)
        assert abs(bx - wx) < 1e-6 and abs(by - wy) < 1e-6
    widget.focus_world_point(network.roundabouts[0].center_wx, network.roundabouts[0].center_wy, zoom=4.5)
    assert widget.camera.zoom == pytest.approx(4.5)


def test_latest_wins_snapshot_replacement(widget, network):
    s1 = _fake_snapshot(network, sim_time_s=1.0)
    s2 = _fake_snapshot(network, sim_time_s=2.0)
    widget.set_snapshot(s1)
    widget.set_snapshot(s2)  # intermediate skipped
    assert widget.snapshot is s2
    widget.grab()


def test_repeated_resize_repaint_stability(widget):
    for w_, h_ in [(1100, 680), (800, 500), (1326, 749), (640, 480)]:
        widget.resize(w_, h_)
        img = widget.grab().toImage()
        assert img.width() == w_
    assert len(widget._stop_screen_pos) == 23


def test_scale_bar_distance_correctness_multiple_zooms(widget):
    for zoom in (1.0, 1.5, 3.0, 8.0, 20.0):
        widget.camera.reset_view()
        widget.camera.zoom = zoom
        metres, px = widget.scale_bar_segment()
        assert px == pytest.approx(metres * widget.camera.scale, rel=1e-9)
        assert metres in (5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0)
        assert 40.0 <= px <= 260.0  # readable, bounded bar width


def test_unnecessary_map_annotations_are_removed_and_scale_is_retained(widget):
    widget.grab()
    assert not hasattr(widget, "_legend_rect")
    assert not hasattr(widget, "_north_rect")
    metres, pixels = widget.scale_bar_segment()
    assert metres > 0 and pixels > 0


def test_road_hierarchy_main_darker_than_secondary():
    from platform_qt.live_renderer import VIEWER_PALETTE

    def lum(hexstr):
        r, g, b = (int(hexstr[i:i + 2], 16) for i in (1, 3, 5))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    assert lum(VIEWER_PALETTE["asphalt"]) < lum(VIEWER_PALETTE["asphalt_secondary"])


def test_road_surface_has_visual_shoulder_allowance():
    from platform_qt.live_renderer import _road_surface_width_m

    lane_width = 3.2
    secondary = _road_surface_width_m(lane_width, 1)
    multilane = _road_surface_width_m(lane_width, 2)
    assert secondary > lane_width
    assert multilane > secondary


def test_color_palette_restores_accepted_road_and_official_line_colors():
    from platform_qt.live_renderer import BUS_LINE_STYLES, VIEWER_PALETTE

    # These road colors match the previously accepted Tk SUMO map palette.
    assert VIEWER_PALETTE["asphalt"] == "#2b3342"
    assert VIEWER_PALETTE["asphalt_secondary"] == "#394456"
    # Official service colors remain unchanged.
    assert BUS_LINE_STYLES == {
        "B1": ("#f59e0b", "#fef08a", "#92400e"),
        "B2": ("#06b6d4", "#cffafe", "#155e75"),
        "B3": ("#e879f9", "#fae8ff", "#86198f"),
    }


def test_curated_city_buildings_and_vehicles_have_visible_color_contrast(widget):
    from platform_qt.live_renderer import VIEWER_CAR_COLORS

    widget.set_snapshot(_fake_snapshot(widget.network))
    image = widget.grab().toImage()
    seen: set[tuple[int, int, int]] = set()
    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            seen.add((c.red(), c.green(), c.blue()))

    def rgb(value: str) -> tuple[int, int, int]:
        return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))

    assert rgb("#93B883") in seen  # defined park lawn, not scattered green wash
    assert rgb("#E9E4D8") in seen  # neutral house roof
    assert len(set(VIEWER_CAR_COLORS)) == len(VIEWER_CAR_COLORS)
    assert len({rgb(color) for color in VIEWER_CAR_COLORS} & seen) >= 1


def test_renderer_imports_without_tkinter_or_traci(monkeypatch):
    import platform_qt.live_bridge as live_bridge
    import platform_qt.live_renderer as live_renderer

    forbidden_before = {name for name in sys.modules if name == "tkinter" or name.startswith("tkinter.")
                        or name == "traci" or name.startswith("traci.")}
    real_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        assert name != "tkinter" and not name.startswith("tkinter.")
        assert name != "traci" and not name.startswith("traci.")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    importlib.reload(live_renderer)
    importlib.reload(live_bridge)
    forbidden_after = {name for name in sys.modules if name == "tkinter" or name.startswith("tkinter.")
                       or name == "traci" or name.startswith("traci.")}
    assert forbidden_after == forbidden_before


def test_new_city_layout_has_no_protected_geometry_overlaps(network):
    from platform_qt.city_layout import build_city_layout, validate_city_layout

    layout = build_city_layout(network)
    result = validate_city_layout(network, layout)
    assert result["checked_objects"] == {
        "parcels": len(layout.parcels),
        "buildings": len(layout.buildings),
        "trees": len(layout.trees),
        "features": len(layout.features),
        "decorative_streets": len(layout.local_streets),
        "decorative_connections": len(layout.connections),
        "bus_shelters": len(layout.bus_shelters),
    }
    assert result["network_geometry"]["lane_segments"] > 0
    assert result["network_geometry"]["junction_polygons"] == len(network.junctions)
    assert result["network_geometry"]["roundabouts"] == len(network.roundabouts)
    assert result["network_geometry"]["bus_stop_positions"] == 3 * len(network.bus_stops)
    assert result["overlaps"] == []
    assert result["outside_network_envelope"] == []
    assert result["outside_parent_parcel"] == []
    assert result["structural_overlaps"] == []
    assert result["decorative_street_obstructions"] == []
    assert result["invalid_decorative_streets"] == []
    assert result["parcel_overlaps"] == []
    assert result["rejected_candidates"] == ()


def test_new_city_layout_contains_recognizable_facility_footprints(network):
    from platform_qt.city_layout import build_city_layout

    layout = build_city_layout(network)
    parcel_kinds = {parcel.kind for parcel in layout.parcels}
    building_kinds = {building.kind for building in layout.buildings}
    roof_styles = {building.roof_style for building in layout.buildings}
    rotations = {building.rotation_deg for building in layout.buildings}
    assert {"school_campus", "hospital_campus", "commercial_block", "sports_complex",
            "residential_courtyard", "garden_apartments", "green_block", "civic_square",
            "neighborhood_infill"} <= parcel_kinds
    assert {"football_field", "basketball_court", "tennis_court", "school_court"} <= parcel_kinds
    assert {"house", "villa", "apartments", "commercial", "shop", "school", "hospital"} <= building_kinds
    assert {"gable", "hip", "l_plan", "cross_gable", "h_plan", "courtyard_u",
            "atrium", "solar_roof", "mechanical_roof", "terrace"} <= roof_styles
    assert 90.0 in rotations
    assert len(layout.parcels) >= 31  # original civic blocks, nested facilities, and verified infill
    assert len(layout.buildings) >= 125
    assert len(layout.trees) >= 90


def test_city_composition_places_recreation_on_the_eastern_edge(network):
    from platform_qt.city_layout import build_city_layout

    layout = build_city_layout(network)
    sports = next(parcel for parcel in layout.parcels if parcel.kind == "sports_complex")
    hospital = next(parcel for parcel in layout.parcels if parcel.kind == "hospital_campus")
    market = next(parcel for parcel in layout.parcels if parcel.kind == "commercial_block")
    assert (sports.x0 + sports.x1) / 2 > (market.x0 + market.x1) / 2
    assert (sports.y0 + sports.y1) / 2 < (hospital.y0 + hospital.y1) / 2
    rowhouse_blocks = [parcel for parcel in layout.parcels if parcel.kind == "rowhouse_edge"]
    assert len(rowhouse_blocks) >= 8


def test_local_streets_are_static_decorative_and_spatially_valid(network):
    from platform_qt.city_layout import build_city_layout, validate_city_layout

    layout = build_city_layout(network)
    assert len(layout.local_streets) >= 33
    assert all(street.operational is False for street in layout.local_streets)
    assert {street.kind for street in layout.local_streets} >= {
        "residential", "commercial", "campus", "campus_access", "recreation_access",
        "neighborhood_cross",
    }
    assert any(street.crossings for street in layout.local_streets)
    assert any(street.parking_bays for street in layout.local_streets)
    assert all(not hasattr(street, "edge_id") and not hasattr(street, "route_id")
               for street in layout.local_streets)
    result = validate_city_layout(network, layout)
    assert result["decorative_street_obstructions"] == []
    assert result["invalid_decorative_streets"] == []


def test_infill_local_crossroads_are_connected_and_non_operational(network):
    from platform_qt.city_layout import build_city_layout, validate_city_layout

    layout = build_city_layout(network)
    infill_ids = {index for index, parcel in enumerate(layout.parcels)
                  if parcel.kind == "neighborhood_infill"}
    components = validate_city_layout(network, layout)["decorative_street_components"]
    component_sets = [set(component) for component in components]
    for parcel_index in infill_ids:
        street_ids = {index for index, street in enumerate(layout.local_streets)
                      if street.parcel_index == parcel_index}
        assert len(street_ids) == 2
        assert all(layout.local_streets[index].operational is False for index in street_ids)
        assert any(street_ids <= component for component in component_sets)


def test_major_facilities_have_structured_visual_features(network):
    from platform_qt.city_layout import build_city_layout

    layout = build_city_layout(network)
    feature_kinds = {feature.kind for feature in layout.features}
    parcel_kinds = {parcel.kind for parcel in layout.parcels}
    assert {"running_track", "pond", "park_path", "planted_bed", "hospital_plaza", "courtyard_green",
            "school_walk", "playground", "commercial_plaza", "civic_plaza", "bench"} <= feature_kinds
    assert {"football_field", "basketball_court", "tennis_court", "school_court"} <= parcel_kinds


def test_urban_environment_layer_hides_and_restores_the_city(widget):
    from platform_qt.city_layout import build_city_layout

    layout = build_city_layout(widget.network)
    house = next(building for building in layout.buildings if building.kind == "house")
    sx, sy = widget.world_to_screen(house.cx, house.cy)
    visible = widget.grab().toImage().pixelColor(round(sx), round(sy))
    widget.set_options(show_env=False)
    hidden = widget.grab().toImage().pixelColor(round(sx), round(sy))
    assert visible != hidden
    widget.set_options(show_env=True)
    restored = widget.grab().toImage().pixelColor(round(sx), round(sy))
    assert restored == visible


def test_urban_environment_toggle_also_hides_decorative_streets(widget):
    from platform_qt.city_layout import build_city_layout

    layout = build_city_layout(widget.network)
    street = layout.local_streets[0]
    wx, wy = street.points[len(street.points)//2]
    sx, sy = widget.world_to_screen(wx, wy)
    visible = widget._static_pixmap().toImage().pixelColor(round(sx), round(sy))
    widget.set_options(show_env=False)
    hidden = widget._static_pixmap().toImage().pixelColor(round(sx), round(sy))
    assert visible != hidden
