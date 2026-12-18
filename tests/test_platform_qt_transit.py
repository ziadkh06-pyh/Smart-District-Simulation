"""Qt Transit Network Explorer (Phase 2): shared-data parity + widget tests."""

from __future__ import annotations

import os
import subprocess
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

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from platform_shell import transit_data, transit_network_page  # noqa: E402
from platform_qt.transit_page import TransitMapWidget, TransitNetworkPageQt  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


def _norm(data: dict) -> dict:
    return {
        "routes": [
            {k: r[k] for k in ("line", "route_id", "kind", "edges", "stops", "buses")}
            for r in data["routes"]
        ],
        "stops": data["stops"],
        "interchanges": data["interchanges"],
        "bounds": list(data["bounds"]),
    }


def test_loader_parity_across_profiles():
    from network_profiles import NETWORK_PROFILES

    for pid in NETWORK_PROFILES:
        new = _norm(transit_data.load_transit_data(pid))
        old = _norm(transit_network_page.load_transit_data(pid))
        assert new == old, pid
    assert transit_network_page.load_transit_data is transit_data.load_transit_data
    assert transit_network_page.station_display_name is transit_data.station_display_name


def test_all_23_stops_names_and_routes():
    data = transit_data.load_transit_data("j2_accepted_v5")
    assert len(data["stops"]) == 23
    for sid, expected in transit_data.APPROVED_STATION_DISPLAY_NAMES.items():
        assert data["stops"][sid]["display_name"] == expected
    routes = {r["line"]: r["stops"] for r in data["routes"]}
    assert routes["B1"] == [f"BS{i:02d}" for i in range(1, 11)]
    assert routes["B2"] == ["BS11", "BS12", "BS03", "BS13", "BS14", "BS15", "BS16", "BS10", "BS17", "BS18"]
    assert routes["B3"] == ["BS19", "BS20", "BS21", "BS04", "BS22", "BS12", "BS09", "BS23"]
    assert data["interchanges"] == ["BS03", "BS04", "BS09", "BS10", "BS12"]
    for sid in data["interchanges"]:
        assert len(data["stops"][sid]["lines"]) == 2
    # Bounds include the southernmost road.
    assert data["bounds"][2] <= -1071


def test_transform_fit_padding_and_roundtrip(qapp):
    page = TransitNetworkPageQt()
    page.resize(900, 600)
    page.show()
    qapp.processEvents()
    w = page.map_widget
    min_x, max_x, min_y, max_y = w._bounds
    for wx, wy in [(min_x, min_y), (max_x, min_y), (min_x, max_y), (max_x, max_y)]:
        sx, sy = w.world_to_screen(wx, wy)
        # Fit padding is 14 px (see transit_page._PAD); bounds are relative
        # to the widget's actual size, which layout may grow beyond 900.
        assert 12 <= sx <= w.width() - 12 and 12 <= sy <= w.height() - 12
        bx, by = w.screen_to_world(sx, sy)
        assert abs(bx - wx) < 1e-6 and abs(by - wy) < 1e-6
    # southernmost road (min_y edge) maps inside the widget
    _sx, sy_min = w.world_to_screen(min_x, min_y)
    assert sy_min <= w.height() - 12


def test_click_selects_nearest_stop_and_filtering(qapp):
    page = TransitNetworkPageQt()
    page.resize(900, 600)
    page.show()
    qapp.processEvents()
    w = page.map_widget
    groom = w._stop_screen_pos.get("BS03")
    assert groom is not None
    event = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress, QPointF(*groom), QPointF(*groom),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
    )
    w.mousePressEvent(event)
    assert page._selected_stop == "BS03"

    page.select_line("B2")
    assert page._selected_line == "B2"
    assert page._selected_stop == "BS03"  # BS03 is on B2
    page.select_stop("BS01")  # not on B2 -> line selection cleared
    assert page._selected_line is None
    assert page._selected_stop == "BS01"


def test_label_rects_do_not_overlap_at_fit(qapp):
    page = TransitNetworkPageQt()
    page.resize(1100, 700)
    page.show()
    qapp.processEvents()
    page.map_widget.grab()  # force a paint to populate label rects
    qapp.processEvents()
    rects = [r for _sid, r in page.map_widget._label_rects]
    assert len(rects) == 23
    # Collision-aware placement mirrors the Tk algorithm incl. its forced
    # fallback candidate, which can leave a tiny residual overlap; assert
    # overlaps stay negligible rather than exactly zero.
    overlaps = []
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            inter = a.intersected(b)
            if not inter.isNull():
                overlaps.append(inter.width() * inter.height())
    assert all(area <= 25.0 for area in overlaps), overlaps


def test_shell_navigation_to_transit_page(qapp):
    from platform_qt.shell import SmartDistrictQtWindow

    win = SmartDistrictQtWindow()
    try:
        win.navigate("transit")
        qapp.processEvents()
        assert isinstance(win.pages["transit"], TransitNetworkPageQt)
        assert win._stack.currentWidget() is win.pages["transit"]
    finally:
        win.close()
        win.deleteLater()


def _has_arabic(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06FF" for ch in text)


APPROVED_ENGLISH = [
    "El Bawaba", "El Shazly", "El Gamea", "El Azhar", "El Hadayek",
    "El Nozha", "El Yasmin", "El Tahrir", "El Nakheel", "El Obour",
    "El Zohour", "El Moltaqa", "El Amal", "El Waha", "El Rawda",
    "El Nasr", "El Salam", "El Shorouk", "El Mawqef", "El Manara",
    "El Mostashfa", "El Qasr", "El Madina",
]


def test_all_23_stations_have_approved_english_names():
    approved = transit_data.APPROVED_STATION_DISPLAY_NAMES
    assert len(approved) == 23
    assert set(approved) == {f"BS{i:02d}" for i in range(1, 24)}
    for i, name in enumerate(APPROVED_ENGLISH, start=1):
        sid = f"BS{i:02d}"
        assert approved[sid] == name
        assert transit_data.station_display_name(sid) == name
        assert not _has_arabic(name)
    data = transit_data.load_transit_data("j2_accepted_v5")
    assert len(data["stops"]) == 23
    for sid, stop in data["stops"].items():
        assert stop["display_name"] == approved[sid]


def test_no_station_id_in_map_labels_or_panel(qapp):
    import re

    from PySide6.QtWidgets import QLabel, QPushButton

    page = TransitNetworkPageQt()
    page.resize(1100, 700)
    page.show()
    qapp.processEvents()
    page.map_widget.grab()  # force paint -> labels populated
    qapp.processEvents()
    # Map labels: approved English names only, measured with the label font.
    assert len(page.map_widget._label_texts) == 23
    from PySide6.QtGui import QFontMetrics

    from platform_qt.transit_page import _LABEL_FONT

    fm = QFontMetrics(_LABEL_FONT)
    for sid, text in page.map_widget._label_texts:
        assert text == transit_data.APPROVED_STATION_DISPLAY_NAMES[sid]
        assert not re.search(r"BS\d{2}", text)
        assert not _has_arabic(text)
        assert fm.horizontalAdvance(text) > 0  # English metrics used for collision
        # collision rect width is based on the English text measurement
        rect = dict(page.map_widget._label_rects)[sid]
        assert abs(rect.width() - (fm.horizontalAdvance(text) + 8)) < 1.0
    # Panel content for each selection state must not expose BSxx IDs.
    def panel_texts():
        widgets = page.findChildren(QLabel) + page.findChildren(QPushButton)
        return [w.text() for w in widgets if w.text()]
    for sel_line, sel_stop in ((None, None), ("B1", "BS03"), ("B2", "BS12"), ("B3", "BS04")):
        page.select_line(sel_line)
        if sel_stop:
            page.select_stop(sel_stop)
        qapp.processEvents()
        joined = "\n".join(panel_texts())
        assert not re.search(r"BS\d{2}", joined), joined
        assert not _has_arabic(joined), joined
        if sel_stop:
            assert transit_data.APPROVED_STATION_DISPLAY_NAMES[sel_stop] in joined


def test_internal_ids_and_routes_unchanged_after_english_restore():
    data = transit_data.load_transit_data("j2_accepted_v5")
    routes = {r["line"]: r["stops"] for r in data["routes"]}
    assert routes["B1"] == [f"BS{i:02d}" for i in range(1, 11)]
    assert routes["B2"] == ["BS11", "BS12", "BS03", "BS13", "BS14", "BS15", "BS16", "BS10", "BS17", "BS18"]
    assert routes["B3"] == ["BS19", "BS20", "BS21", "BS04", "BS22", "BS12", "BS09", "BS23"]
    assert data["interchanges"] == ["BS03", "BS04", "BS09", "BS10", "BS12"]
    # Approved English mapping is the Qt display source of truth.
    assert transit_data.station_display_name("BS17") == "El Salam"
    # Arabic mapping retained in shared data only; Qt must not use it
    # (covered by the no-Arabic assertions in the label/panel test).
    assert transit_data.station_arabic_name("BS17") == "السلام"


def test_no_tkinter_imported_by_qt_package():
    code = (
        "import sys; sys.path.insert(0, r'" + str(ROOT) + "'); "
        "import platform_qt.shell, platform_qt.transit_page; "
        "assert 'tkinter' not in sys.modules, 'tkinter leaked into Qt package'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
    )
    assert result.returncode == 0, result.stderr[-2000:]
