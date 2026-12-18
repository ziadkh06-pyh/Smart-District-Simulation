"""QPainter live-map renderer (Phase 4, Stage 3).

Native Qt port of the Tk ``SumoNetworkRenderer`` static/dynamic scene,
using the real parsed SUMO network geometry and the existing
``ViewportTransform`` camera mathematics unchanged. The static network
is rendered into a single-entry ``QPixmap`` cache; dynamic traffic
(signals, J14 badge, walking persons, cars, buses) is painted per
latest snapshot over it. No controls live here (Stage 4): the widget
exposes camera primitives (fit/pan/zoom/resize) and a stop-selection
signal only.

Static cache key (single entry — replacement evicts the previous
pixmap, so memory is bounded by one widget-sized pixmap):
``(id(network), width, height, camera.zoom, camera.scale, pan_x, pan_y,
env_bucket, show_labels, show_station_names, show_arrows, show_internal,
show_env, selected_stop_id)``. Any change rebuilds the pixmap once;
dynamic snapshots never rebuild it.
"""

from __future__ import annotations

import functools
import math
import threading
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QTransform, QPolygonF
from PySide6.QtWidgets import QWidget

from ._bundle import load_viewer_module, load_viewport_module
from .city_layout import build_city_layout, _convex_hull, _decorative_street_components
from .transit_page import station_display_name

_clock = load_viewer_module("sumo_viewer_clock")
_urban_env_mod = load_viewer_module("sumo_urban_env")
ViewportTransform = load_viewport_module().ViewportTransform

# ── palettes ported from the accepted Tk map renderer ─────────────────────
VIEWER_PALETTE = {
    "ground": "#e8e6de", "asphalt": "#2b3342", "asphalt_secondary": "#394456",
    "curb": "#e5e9ef", "road_edge": "#141b27", "divider_fill": "#6b8e67",
    "edge_line": "#f8fafc", "lane_dash": "#e2e8f0",
    "signal_box": "#0f172a", "signal_off": "#334155",
    "signal_red": "#ef4444", "signal_amber": "#f59e0b", "signal_green": "#22c55e",
    "bus_transit": "#f59e0b", "bus_outline": "#0f172a",
}
VIEWER_CAR_COLORS = (
    "#2563eb", "#0f766e", "#dc2626", "#6d28d9",
    "#059669", "#c2410c", "#475569", "#0e7490",
)
BUS_LINE_STYLES = {
    "B1": ("#f59e0b", "#fef08a", "#92400e"),
    "B2": ("#06b6d4", "#cffafe", "#155e75"),
    "B3": ("#e879f9", "#fae8ff", "#86198f"),
}
GROUND_GREENS = ("#b3c7a3", "#bccfa9", "#aac09b", "#b8cca6", "#b1c49e")
FLOWER_COLORS = ("#fef3c7", "#fbcfe8", "#ffffff", "#fde68a")
_ENV_DAY = {
    "ground": "#ddd8c6", "urban_surface": "#b3c4a4", "curb": "#dfe3da", "greens": GROUND_GREENS,
    "flowers": FLOWER_COLORS, "env_shadow": "#93a58b",
    "parcel_res": "#bdceab", "parcel_res_outline": "#8ba17e",
    "parcel_com": "#a9bfbc", "parcel_com_outline": "#7d979b",
    "park": "#93b883", "park_outline": "#6d9261", "park_path": "#e3ddcb",
    "pond": "#8fc3d4", "pond_outline": "#5f97a8",
    "parking": "#64748b", "parking_outline": "#334155",
    "local_street": "#9aa5a0", "local_curb": "#7e8b84",
    "local_sidewalk": "#ccd2c4", "local_marking": "#F2F0E8",
    "parking_bay": "#A6B2B1",
    "roof_factor": 1.0, "tree_factor": 1.0, "vehicle_light": 0.0,
}
_ENV_SUNSET = {
    "ground": "#e3d9c7", "urban_surface": "#c8bd9f", "curb": "#e6d7ba",
    "greens": ("#c9bd8f", "#d3c69b", "#c2b489", "#ccbf95", "#c6b78f"),
    "flowers": ("#f2d492", "#eec9a8", "#f5e6bd", "#f0cd82"),
    "env_shadow": "#9a8a68", "parcel_res": "#bfae8b", "parcel_res_outline": "#8f855f",
    "parcel_com": "#b3aa9c", "parcel_com_outline": "#6d6a5e",
    "park": "#9db87f", "park_outline": "#5f7d35", "park_path": "#e0d0ac",
    "pond": "#6fb6d6", "pond_outline": "#2f7ca8",
    "parking": "#5d5a52", "parking_outline": "#33302c",
    "local_street": "#89877F", "local_curb": "#74766F",
    "local_sidewalk": "#D1C9BC", "local_marking": "#EDE6D8",
    "parking_bay": "#928D83",
    "roof_factor": 0.94, "tree_factor": 0.9, "vehicle_light": 0.6,
}
_ENV_NIGHT = {
    "ground": "#232c38", "urban_surface": "#30403a", "curb": "#5f7589",
    "greens": ("#2c3a3c", "#28363c", "#33403c", "#2b383a", "#303d3c"),
    "flowers": ("#5c5a45", "#66504a", "#6b6f66", "#5f5a40"),
    "env_shadow": "#171f28", "parcel_res": "#3a4650", "parcel_res_outline": "#232d36",
    "parcel_com": "#39434f", "parcel_com_outline": "#232a33",
    "park": "#2e4034", "park_outline": "#1e2c24", "park_path": "#6b6a58",
    "pond": "#2b5a78", "pond_outline": "#1d435c",
    "parking": "#3c4652", "parking_outline": "#252d36",
    "local_street": "#3E4D52", "local_curb": "#2B383D",
    "local_sidewalk": "#56605F", "local_marking": "#BFC4BB",
    "parking_bay": "#414D53",
    "roof_factor": 0.36, "tree_factor": 0.42, "vehicle_light": 1.0,
}
_ENV_BUCKETS = 16


def _lerp_hex(a: str, b: str, t: float) -> str:
    if t <= 0.0:
        return a
    if t >= 1.0:
        return b
    av = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    bv = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(av, bv))


def _env_palette_for_bucket(bucket: int) -> dict:
    bucket = max(0, min(_ENV_BUCKETS, int(bucket)))
    if bucket == 0:
        return dict(_ENV_DAY)
    t = bucket / _ENV_BUCKETS
    lo, hi, lt = (_ENV_DAY, _ENV_SUNSET, t * 2.0) if t <= 0.5 else (_ENV_SUNSET, _ENV_NIGHT, (t - 0.5) * 2.0)
    pal: dict[str, Any] = {}
    for key, lv in lo.items():
        hv = hi[key]
        if isinstance(lv, tuple):
            pal[key] = tuple(_lerp_hex(a, b, lt) for a, b in zip(lv, hv))
        elif isinstance(lv, float):
            pal[key] = lv + (hv - lv) * lt
        else:
            pal[key] = _lerp_hex(lv, hv, lt)
    return pal



def _shade(hex_color: str, factor: float) -> str:
    return _shade_cached(hex_color, round(float(factor), 4))


@functools.lru_cache(maxsize=8192)
def _shade_cached(hex_color: str, factor: float) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return hex_color
    r, g, b = (min(255, max(0, int(int(h[i:i + 2], 16) * factor))) for i in (0, 2, 4))
    return f"#{r:02x}{g:02x}{b:02x}"


def _road_surface_width_m(lane_width_m: float, lane_count: int) -> float:
    """Visual shoulder allowance around a measured SUMO lane footprint."""
    return max(4.2, float(lane_width_m) + (2.8 if lane_count >= 2 else 1.8))


def _cell_hash(i: int, j: int, salt: int = 0) -> int:
    return ((i * 73856093) ^ (j * 19349663) ^ (salt * 83492791)) & 0xFFFFFFFF


_COLOR_CACHE: dict[str, QColor] = {}


def _qcolor(hex_color: str) -> QColor:
    cached = _COLOR_CACHE.get(hex_color)
    if cached is None:
        cached = QColor(hex_color)
        _COLOR_CACHE[hex_color] = cached
    return cached


def _pen(color: str, width: float = 1.0, *, dash: list[float] | None = None) -> QPen:
    pen = QPen(_qcolor(color))
    pen.setWidthF(max(0.1, width))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if dash:
        pen.setDashPattern(dash)
    return pen


def _segment_intersects_rect(x0, y0, x1, y1, rect) -> bool:
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - rect[0]), (dx, rect[2] - x0), (-dy, y0 - rect[1]), (dy, rect[3] - y0)):
        if p == 0.0:
            if q < 0.0:
                return False
            continue
        r = q / p
        if p < 0.0:
            if r > t1:
                return False
            t0 = max(t0, r)
        else:
            if r < t0:
                return False
            t1 = min(t1, r)
    return True


def _rects_overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


_FOOTPRINT_SHAPES = {
    "l_plan": ((0, .08), (.68, .08), (.68, .42), (1, .42), (1, 1), (0, 1)),
    "courtyard_u": ((0, 0), (1, 0), (1, 1), (.72, 1), (.72, .34), (.28, .34), (.28, 1), (0, 1)),
    "h_plan": ((0, 0), (.34, 0), (.34, .34), (.66, .34), (.66, 0), (1, 0), (1, 1),
               (.66, 1), (.66, .66), (.34, .66), (.34, 1), (0, 1)),
    "cross_gable": ((.28, 0), (.72, 0), (.72, .28), (1, .28), (1, .72), (.72, .72),
                    (.72, 1), (.28, 1), (.28, .72), (0, .72), (0, .28), (.28, .28)),
}

_LABEL_FONT = QFont("Segoe UI", 7, QFont.Weight.Bold)
_BADGE_FONT = QFont("Segoe UI", 7, QFont.Weight.Bold)
_LABEL_COLOR = "#40566D"
_LABEL_HALO = "#F8FAFC"


class LiveMapWidget(QWidget):
    """QPainter live map: cached static network + dynamic snapshot layer."""

    stop_selected = Signal(str)

    def __init__(self, network: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(420, 300)
        self.setMouseTracking(True)
        self.network = network
        self.camera = ViewportTransform(
            world_min_x=network.world_min_x, world_max_x=network.world_max_x,
            world_min_y=network.world_min_y, world_max_y=network.world_max_y,
            canvas_width=1140.0, canvas_height=690.0,
        )
        self.camera.min_zoom = 0.85
        self.camera.max_zoom = 20.0
        self._env_bucket = 0
        self._env_palette = _env_palette_for_bucket(0)
        self._show_labels = True
        self._show_station_names = True
        self._show_arrows = True
        self._show_internal = True
        self._show_env = True
        self._selected_stop_id: str | None = None
        self._snapshot: Any | None = None
        self._static_cache: QPixmap | None = None
        self._static_cache_key: tuple | None = None
        self._static_cache_builds = 0
        self._urban_env_cache: dict[int, Any] = {}
        self._urban_env_lock = threading.Lock()
        self._lamp_sprite_cache: dict[tuple[int, int], QPixmap] = {}
        self._path_street_cache: dict[int, frozenset[int]] = {}
        self._w2s_params: tuple[float, float, float] | None = None
        self._footprint_cache: dict[tuple, QPainterPath] = {}
        self._static_label_rects: list[tuple[float, float, float, float]] = []
        self._dynamic_label_rects: list[tuple[float, float, float, float]] = []
        self._screen_road_segments: list[tuple[float, float, float, float, float]] = []
        self._stop_screen_pos: dict[str, tuple[float, float]] = {}
        self._last_j14_badge_rect: QRectF | None = None
        self._j14_caption_text = ""
        self._scale_bar_px: float = 0.0
        self._scale_bar_m: float = 0.0
        self._drag_last: QPointF | None = None
        # Stage 5.3-A affine preview state: (scale, pan_x, pan_y) of the
        # camera the cached pixmap was rendered with, while pan/zoom is
        # in flight. None = no preview (crisp pixmap is authoritative).
        self._preview_anchor: tuple[float, float, float] | None = None
        self._crisp_timer = QTimer(self)
        self._crisp_timer.setSingleShot(True)
        self._crisp_timer.setInterval(200)
        self._crisp_timer.timeout.connect(self._finish_preview)
        self.fit_network()

    # ── public API ─────────────────────────────────────────────────────────
    @property
    def snapshot(self) -> Any | None:
        return self._snapshot

    @property
    def env_bucket(self) -> int:
        return self._env_bucket

    @property
    def static_cache_key(self) -> tuple | None:
        return self._static_cache_key

    @property
    def static_cache_builds(self) -> int:
        return self._static_cache_builds

    def set_snapshot(self, snapshot: Any | None) -> None:
        """Latest-wins: store the reference (read-only) and repaint dynamic."""
        self._snapshot = snapshot
        self.update()

    def _begin_preview(self) -> None:
        """Anchor an affine preview on the currently cached pixmap."""
        if self._static_cache is None:
            self._static_pixmap()
        if self._static_cache is not None:
            cam = self.camera
            self._preview_anchor = (cam.scale, cam.pan_x, cam.pan_y)

    def _cancel_preview(self) -> None:
        self._preview_anchor = None
        self._crisp_timer.stop()

    def _schedule_crisp(self) -> None:
        """Debounce: restart the crisp-rebuild timer on each input event."""
        self._crisp_timer.start()

    def _finish_preview(self) -> None:
        """Interaction settled: drop preview, rebuild crisp static once."""
        self._preview_anchor = None
        self._static_cache = None
        self.update()

    def zoom_center(self, factor: float) -> None:
        self._begin_preview()
        cam = self.camera
        cam.zoom_at(float(factor), cam.canvas_width / 2, cam.canvas_height / 2)
        self._schedule_crisp()
        self.update()

    def invalidate_static_cache(self) -> None:
        """Drop the cached static pixmap (next repaint rebuilds it)."""
        self._cancel_preview()
        self._static_cache = None
        self.update()

    def set_virtual_time(self, sim_time_s: float, end_s: float) -> bool:
        # Qt display mapping of the shared virtual clock (06:00-22:00 over the
        # run): full day until 17:00, dusk ramp 17:00-20:00, full night from
        # 20:00 so the evening hours are visibly lit. Simulation timing and
        # the shared clock module are untouched.
        hour = _clock.virtual_clock_hours(sim_time_s, end_s)
        if hour < 17.0:
            bucket = 0
        elif hour >= 20.0:
            bucket = _ENV_BUCKETS
        else:
            bucket = int(round((hour - 17.0) / 3.0 * _ENV_BUCKETS))
        if bucket == self._env_bucket:
            return False
        self._env_bucket = bucket
        self._env_palette = _env_palette_for_bucket(bucket)
        self._static_cache = None
        self.update()
        return True

    def set_options(self, *, show_labels=None, show_station_names=None, show_arrows=None,
                    show_internal=None, show_env=None) -> None:
        changed = False
        for attr, val in (("_show_labels", show_labels), ("_show_station_names", show_station_names),
                          ("_show_arrows", show_arrows), ("_show_internal", show_internal),
                          ("_show_env", show_env)):
            if val is not None and getattr(self, attr) != bool(val):
                setattr(self, attr, bool(val))
                changed = True
        if changed:
            self._static_cache = None
            self.update()

    def select_stop(self, stop_id: str | None) -> None:
        if stop_id is not None and not any(bs.stop_id == stop_id for bs in self.network.bus_stops):
            return
        self._selected_stop_id = stop_id
        self._static_cache = None
        self.update()

    def fit_network(self) -> None:
        if self.width() > 0 and self.height() > 0:
            self.camera.resize(float(self.width()), float(self.height()))
        self.camera.reset_view()
        self._static_cache = None
        self.update()

    def focus_world_point(self, wx: float, wy: float, zoom: float = 4.5) -> None:
        self.camera.focus_world_x(float(wx), target_zoom=float(zoom))
        # center vertically on the point as well
        _sx, sy = self.camera.world_to_screen(wx, wy)
        self.camera.pan_by(0.0, self.camera.canvas_height * 0.5 - sy)
        self._static_cache = None
        self.update()

    def world_to_screen(self, wx: float, wy: float) -> tuple[float, float]:
        return self.camera.world_to_screen(float(wx), float(wy))

    def screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        return self.camera.screen_to_world(float(sx), float(sy))

    # ── events (camera primitives only) ────────────────────────────────────
    def resizeEvent(self, event: Any) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.camera.resize(float(self.width()), float(self.height()))
        self._static_cache = None
        self.update()

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            self._drag_last = event.position()
            self._begin_preview()
            # stop-marker click (within 10px of a rendered marker)
            pos = event.position()
            best, best_d = None, 12.0
            for sid, (sx, sy) in self._stop_screen_pos.items():
                d = math.hypot(sx - pos.x(), sy - pos.y())
                if d < best_d:
                    best, best_d = sid, d
            if best:
                self.select_stop(best)
                self.stop_selected.emit(best)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802
        if self._drag_last is not None and event.buttons() & Qt.MouseButton.LeftButton:
            event.accept()
            pos = event.position()
            dx, dy = pos.x() - self._drag_last.x(), pos.y() - self._drag_last.y()
            self._drag_last = pos
            if dx or dy:
                self.camera.pan_by(dx, dy)
                self._schedule_crisp()
                self.update()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802
        if self._drag_last is not None:
            event.accept()
            self._drag_last = None
            self._schedule_crisp()
        else:
            super().mouseReleaseEvent(event)

    def wheelEvent(self, event: Any) -> None:  # noqa: N802
        steps = event.angleDelta().y() / 120.0
        if steps:
            event.accept()  # Stage 5.3-A: never propagate zoom to page scroll
            self._begin_preview()
            pos = event.position()
            self.camera.zoom_at(1.2 ** steps, pos.x(), pos.y())
            self._schedule_crisp()
            self.update()
        else:
            super().wheelEvent(event)

    # ── painting ───────────────────────────────────────────────────────────
    def _refresh_w2s(self) -> None:
        cam = self.camera
        s = cam.scale
        self._w2s_params = (
            cam.canvas_width * 0.5 + cam.pan_x - cam.world_center_x * s,
            cam.canvas_height * 0.5 + cam.pan_y - cam.world_center_y * s,
            s,
        )

    def _w2s(self, wx: float, wy: float) -> QPointF:
        params = self._w2s_params
        if params is not None:
            a, b, s = params
            return QPointF(a + float(wx) * s, b + float(wy) * s)
        sx, sy = self.camera.world_to_screen(float(wx), float(wy))
        return QPointF(sx, sy)

    def _path(self, pts) -> QPainterPath:
        path = QPainterPath()
        if not pts:
            return path
        p0 = self._w2s(pts[0][0], pts[0][1])
        path.moveTo(p0)
        for wx, wy in pts[1:]:
            path.lineTo(self._w2s(wx, wy))
        return path

    def _oriented_box(self, painter: QPainter, wx, wy, hx, hy, a0, a1, c0, c1, fill, outline="", width=1.0) -> None:
        nx, ny = -hy, hx
        pts = [(a0, c0), (a1, c0), (a1, c1), (a0, c1)]
        poly = [self._w2s(wx + hx * a + nx * b, wy + hy * a + ny * b) for a, b in pts]
        painter.setPen(_pen(outline, width) if outline else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(fill) if fill else Qt.BrushStyle.NoBrush)
        from PySide6.QtGui import QPolygonF

        painter.drawPolygon(QPolygonF(poly))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _current_cache_key(self) -> tuple:
        cam = self.camera
        return (
            id(self.network), self.width(), self.height(), cam.zoom, cam.scale,
            cam.pan_x, cam.pan_y, self._env_bucket, self._show_labels,
            self._show_station_names, self._show_arrows, self._show_internal,
            self._show_env, self._selected_stop_id,
        )

    def _static_pixmap(self) -> QPixmap | None:
        if self.width() <= 0 or self.height() <= 0:
            return None
        key = self._current_cache_key()
        if self._static_cache is not None and self._static_cache_key == key:
            return self._static_cache
        pix = QPixmap(self.width(), self.height())
        # Diagonal ground gradient (exact palette colour at the origin corner)
        # so the surround is a calm graded ivory instead of a flat wash.
        grad = QLinearGradient(0.0, 0.0, float(self.width()), float(self.height()))
        grad.setColorAt(0.0, QColor(self._env_palette["ground"]))
        grad.setColorAt(1.0, QColor(_shade(self._env_palette["ground"], 0.93)))
        pix.fill(QColor(self._env_palette["ground"]))
        painter = QPainter(pix)
        painter.fillRect(pix.rect(), grad)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_static(painter)
        painter.end()
        self._static_cache = pix
        self._static_cache_key = key
        self._static_cache_builds += 1
        self._preview_anchor = None  # fresh crisp pixmap: never preview-transform it
        return pix

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(self._env_palette["ground"]))
        if self._preview_anchor is not None and self._static_cache is not None:
            # Affine preview: draw the EXISTING cached pixmap (rendered at
            # the anchor camera) mapped into the current camera. Never call
            # _static_pixmap() here — its key includes the camera and would
            # rebuild the crisp pixmap on every interaction event.
            s0, pan0_x, pan0_y = self._preview_anchor
            cam = self.camera
            if s0 > 0:
                cx, cy = cam.canvas_width / 2, cam.canvas_height / 2
                transform = (
                    QTransform()
                    .translate(cx + cam.pan_x, cy + cam.pan_y)
                    .scale(cam.scale / s0, cam.scale / s0)
                    .translate(-(cx + pan0_x), -(cy + pan0_y))
                )
                painter.save()
                painter.setTransform(transform)
                painter.drawPixmap(0, 0, self._static_cache)
                painter.restore()
            else:
                painter.drawPixmap(0, 0, self._static_cache)
        else:
            pix = self._static_pixmap()
            if pix is not None:
                painter.drawPixmap(0, 0, pix)
        self._paint_dynamic(painter, self._snapshot)
        self._paint_annotations(painter)
        painter.end()

    # ── Academic scale annotation (screen-space) ──
    _SCALE_CANDIDATES_M = (5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0)

    def scale_bar_segment(self) -> tuple[float, float]:
        """(nice distance in metres, pixel width) for a ~120 px target."""
        scale = max(self.camera.scale, 1e-9)
        target_m = 120.0 / scale
        nice = min(self._SCALE_CANDIDATES_M, key=lambda m: abs(m - target_m))
        return float(nice), float(nice * scale)

    def _paint_annotations(self, painter: QPainter) -> None:
        from PySide6.QtGui import QFontMetrics

        w, h = float(self.width()), float(self.height())
        if w < 200 or h < 150:
            return
        # ── scale bar (bottom-left) ──
        nice_m, px = self.scale_bar_segment()
        self._scale_bar_m, self._scale_bar_px = nice_m, px
        x0, y_base = 14.0, h - 16.0
        painter.setPen(_pen("#F4F0E6", 2.0))
        painter.drawLine(QPointF(x0, y_base), QPointF(x0 + px, y_base))
        for ex in (x0, x0 + px):
            painter.drawLine(QPointF(ex, y_base - 4), QPointF(ex, y_base + 4))
        label = f"{nice_m:g} m" if nice_m < 1000 else f"{nice_m / 1000:g} km"
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        painter.setPen(QColor("#F4F0E6"))
        painter.drawText(QPointF(x0, y_base - 8), label)

    # ── static scene ───────────────────────────────────────────────────────
    def _get_urban_env(self):
        key = id(self.network)
        # Lock makes a background warm-up build (started by the live page)
        # safe to race with the first paint: exactly one build happens.
        with self._urban_env_lock:
            if key not in self._urban_env_cache:
                self._urban_env_cache[key] = build_city_layout(self.network)
            return self._urban_env_cache[key]

    def warm_urban_env_async(self) -> None:
        """Pre-build the decorative layout off the UI thread (best effort)."""
        def _warm() -> None:
            try:
                self._get_urban_env()
            except Exception:
                pass  # the UI thread will surface any real failure on paint

        threading.Thread(target=_warm, name="city-layout-warm", daemon=True).start()

    def _build_screen_segments(self, scale: float) -> None:
        edges = self.network.normal_edges + (self.network.internal_edges if self._show_internal else ())
        segs = []
        for edge in edges:
            for lane in edge.lanes:
                hw = (lane.width_m + 0.8) * scale * 0.5
                for (x0, y0), (x1, y1) in zip(lane.shape, lane.shape[1:]):
                    a = self._w2s(x0, y0); b = self._w2s(x1, y1)
                    segs.append((a.x(), a.y(), b.x(), b.y(), hw))
        self._screen_road_segments = segs

    def _rect_clear_of_roads(self, rect) -> bool:
        for x0, y0, x1, y1, hw in self._screen_road_segments:
            if (max(x0, x1) < rect[0] - hw or min(x0, x1) > rect[2] + hw
                    or max(y0, y1) < rect[1] - hw or min(y0, y1) > rect[3] + hw):
                continue
            expanded = (rect[0] - hw, rect[1] - hw, rect[2] + hw, rect[3] + hw)
            if _segment_intersects_rect(x0, y0, x1, y1, expanded):
                return False
        return True

    def _place_static_label(self, sx, sy, width, height, offsets, *, force=False):
        candidates = [(sx + dx, sy + dy) for dx, dy in offsets]
        w, h = float(self.width()), float(self.height())

        def _on_canvas(rect):
            if w < 200 or h < 150:
                return True
            return rect[0] >= 1 and rect[1] >= 1 and rect[2] <= w - 1 and rect[3] <= h - 1

        for x, y in candidates:
            rect = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
            if _on_canvas(rect) and self._rect_clear_of_roads(rect) and not any(
                _rects_overlap(rect, old) for old in self._static_label_rects
            ):
                self._static_label_rects.append(rect)
                return x, y
        if force and candidates:
            for x, y in candidates:
                rect = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
                if _on_canvas(rect) and self._rect_clear_of_roads(rect):
                    self._static_label_rects.append(rect)
                    return x, y
            x, y = candidates[0]
            self._static_label_rects.append(
                (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
            )
            return x, y
        return None

    @staticmethod
    def _draw_halo_text(painter: QPainter, text: str, x: float, baseline_y: float,
                        font: QFont, *, opacity: float = 0.78, halo_width: float = 1.8) -> None:
        """Draw restrained dark-slate text with a soft, light outline."""
        if not text:
            return
        path = QPainterPath()
        path.addText(QPointF(float(x), float(baseline_y)), font, text)
        halo = QColor(_LABEL_HALO)
        halo.setAlphaF(0.70)
        ink = QColor(_LABEL_COLOR)
        ink.setAlphaF(max(0.0, min(1.0, float(opacity))))
        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(_pen(halo.name(), halo_width))
        halo_pen = painter.pen()
        halo_pen.setColor(halo)
        painter.setPen(halo_pen)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawPath(path)
        painter.restore()

    def _paint_static(self, painter: QPainter) -> None:
        self._refresh_w2s()
        self._static_label_rects = []
        self._stop_screen_pos = {}
        scale = self.camera.scale
        self._build_screen_segments(scale)
        pal = self._env_palette
        # 1. Curated urban blocks replace the old scattered ground spots.
        if self._show_env:
            self._paint_urban_env(painter, scale)
            # Static, decorative-only access streets sit above the city blocks
            # and below the authoritative SUMO carriageways drawn next.
            self._paint_decorative_streets(painter, scale)
        # 2. curb backing
        for edge in self.network.normal_edges:
            for lane in edge.lanes:
                if len(lane.shape) < 2:
                    continue
                painter.setPen(_pen(pal["curb"], max(6.0, (lane.width_m + 6.0) * scale)))
                painter.drawPath(self._path(lane.shape))
        # 2b. road edge outline — casing emphasis by hierarchy (Stage 5.3-B):
        # multi-lane carriageways get a stronger casing than secondary roads.
        for edge in self.network.normal_edges:
            casing_extra = 4.0 if len(edge.lanes) >= 2 else 2.6
            for lane in edge.lanes:
                if len(lane.shape) < 2:
                    continue
                painter.setPen(_pen(VIEWER_PALETTE["road_edge"], max(4.0, (lane.width_m + casing_extra) * scale)))
                painter.drawPath(self._path(lane.shape))
        # 3. asphalt
        for edge in self.network.normal_edges:
            fill = VIEWER_PALETTE["asphalt"] if len(edge.lanes) >= 2 else VIEWER_PALETTE["asphalt_secondary"]
            for lane in edge.lanes:
                if len(lane.shape) < 2:
                    continue
                # Visual allowance only; the SUMO lane width and centreline stay unchanged.
                surface_extra = 2.8 if len(edge.lanes) >= 2 else 1.8
                painter.setPen(_pen(fill, _road_surface_width_m(lane.width_m, len(edge.lanes)) * scale))
                painter.drawPath(self._path(lane.shape))
        # 4. junction polygons
        for junc in self.network.junctions:
            if len(junc.shape) < 3:
                continue
            painter.setBrush(QColor(VIEWER_PALETTE["asphalt"]))
            painter.setPen(_pen(VIEWER_PALETTE["road_edge"], max(2.0, 3.2 * scale)))
            painter.drawPolygon([self._w2s(x, y) for x, y in junc.shape])
            painter.setBrush(Qt.BrushStyle.NoBrush)
        # internal lanes
        if self._show_internal:
            for edge in self.network.internal_edges:
                for lane in edge.lanes:
                    if len(lane.shape) < 2:
                        continue
                    painter.setPen(_pen(VIEWER_PALETTE["asphalt"], max(3.0, (lane.width_m + 1.8) * scale)))
                    painter.drawPath(self._path(lane.shape))
        # 4b. street lighting: only as dusk/night falls (static layer, rebuilt
        # per environment bucket). Glow pools sit under markings/live traffic.
        self._paint_street_lights(painter, scale)
        # 5. markings + arrows
        for edge in self.network.normal_edges:
            self._paint_edge_markings(painter, edge, scale)
        # 6. roundabouts
        for rb in self.network.roundabouts:
            self._paint_roundabout(painter, rb, scale)
        # 7. bus stops (names via the central approved mapping only)
        for bs in self.network.bus_stops:
            self._paint_bus_stop(painter, bs, scale)

    def _paint_urban_env(self, painter: QPainter, scale: float) -> None:
        env = self._get_urban_env()
        pal = self._env_palette
        # Zoom-dependent LOD tiers (relative camera zoom, fit = 1.0):
        #   0 far    — shadow, extruded walls, roof plane (depth always on)
        #   1 medium — + window rows, corner edges, stepped roof core
        #   2 close  — + per-floor window grids, prism roofs, roof furniture
        _zoom = self.camera.zoom
        lod_tier = 0 if _zoom < 1.6 else (1 if _zoom < 3.2 else 2)
        # Viewport culling bounds (world bbox of the canvas, expanded).
        _corners = [self.camera.screen_to_world(px, py) for px, py in
                    ((0.0, 0.0), (float(self.width()), 0.0),
                     (0.0, float(self.height())), (float(self.width()), float(self.height())))]
        _vx0 = min(p[0] for p in _corners) - 80.0
        _vx1 = max(p[0] for p in _corners) + 80.0
        _vy0 = min(p[1] for p in _corners) - 80.0
        _vy1 = max(p[1] for p in _corners) + 80.0

        def _visible(wx: float, wy: float, margin: float = 0.0) -> bool:
            return _vx0 - margin <= wx <= _vx1 + margin and _vy0 - margin <= wy <= _vy1 + margin
        # Give the network interior a continuous, muted landscape surface.
        # This is clipped to the actual lane-coordinate envelope; real roads
        # are painted later and remain the authoritative top layer.
        network_points = (point for edge in self.network.normal_edges
                          for lane in edge.lanes for point in lane.shape)
        hull = _convex_hull(network_points)
        if len(hull) >= 3:
            ground_path = QPainterPath()
            ground_path.moveTo(self._w2s(*hull[0]))
            for point in hull[1:]:
                ground_path.lineTo(self._w2s(*point))
            ground_path.closeSubpath()
            painter.setPen(Qt.PenStyle.NoPen)
            # Graded landscape surface: lighter sage to the north-west,
            # deeper sage to the south-east, under the mow-patch texture.
            hull_grad = QLinearGradient(self._w2s(hull[0][0], hull[0][1]),
                                        self._w2s(hull[0][0], min(p[1] for p in hull)))
            hull_grad.setColorAt(0.0, QColor(_shade(pal["urban_surface"], 1.07)))
            hull_grad.setColorAt(0.55, QColor(pal["urban_surface"]))
            hull_grad.setColorAt(1.0, QColor(_shade(pal["urban_surface"], 0.91)))
            painter.setBrush(hull_grad)
            painter.drawPath(ground_path)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            # Deterministic landscaped texture: soft mow patches/planted beds
            # clipped to the district hull, so interstitial ground reads as
            # maintained green instead of a flat pale wash. Roads and parcels
            # are painted afterwards and stay authoritative on top.
            painter.save()
            painter.setClipPath(ground_path)
            greens = pal["greens"]
            cell = 118.0
            gx = math.floor(self.network.world_min_x / cell)
            while gx * cell < self.network.world_max_x:
                gy = math.floor(self.network.world_min_y / cell)
                while gy * cell < self.network.world_max_y:
                    h = _cell_hash(gx, gy, 7)
                    if h % 5:
                        wx, wy = gx * cell + (h % 37), gy * cell + ((h >> 3) % 29)
                        pw, ph = 34.0 + (h % 23), 20.0 + ((h >> 5) % 15)
                        a = self._w2s(wx, wy)
                        b = self._w2s(wx + pw, wy + ph)
                        patch = QColor(greens[h % len(greens)])
                        patch.setAlpha(120)
                        painter.setBrush(patch)
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.drawRoundedRect(QRectF(a, b).normalized(),
                                                max(1.0, 6.0 * scale), max(1.0, 6.0 * scale))
                    gy += 1
                gx += 1
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.restore()

        for pk in env.parcels:
            a = self._w2s(pk.x0, pk.y0); b = self._w2s(pk.x1, pk.y1)
            rect = QRectF(a, b).normalized()
            land_use = {
                "residential": ("parcel_res", "parcel_res_outline"),
                "residential_courtyard": ("parcel_res", "parcel_res_outline"),
                "rowhouse_edge": ("parcel_res", "parcel_res_outline"),
                "neighborhood_infill": ("parcel_res", "parcel_res_outline"),
                "villa": ("parcel_res", "parcel_res_outline"),
                "apartments": ("parcel_res", "parcel_res_outline"),
                "garden_apartments": ("parcel_res", "parcel_res_outline"),
                "green_block": ("park", "park_outline"),
                "commercial": ("parcel_com", "parcel_com_outline"),
                "commercial_block": ("parcel_com", "parcel_com_outline"),
                "shops": ("parcel_com", "parcel_com_outline"),
                "civic_square": ("parcel_com", "parcel_com_outline"),
                "school": ("parcel_res", "parcel_res_outline"),
                "school_campus": ("parcel_res", "parcel_res_outline"),
                "hospital": ("parcel_com", "parcel_com_outline"),
                "hospital_campus": ("parcel_com", "parcel_com_outline"),
                "sports": ("park", "park_outline"),
                "sports_complex": ("park", "park_outline"),
                "football_field": ("park", "park_outline"),
                "park": ("park", "park_outline"),
                "garden": ("park", "park_outline"),
                "school_court": ("park", "park_outline"),
                "basketball_court": ("park", "park_outline"),
                "tennis_court": ("park", "park_outline"),
            }
            colors = land_use.get(pk.kind)
            if colors is None:
                continue
            if (rect.right() < -60.0 or rect.left() > self.width() + 60.0
                    or rect.bottom() < -60.0 or rect.top() > self.height() + 60.0):
                continue
            painter.setBrush(QColor(pal[colors[0]]))
            painter.setPen(_pen(pal[colors[1]], max(0.7, 1.0 * scale)))
            painter.drawRect(rect)
            # Per-parcel tonal variation (deterministic by centre) so adjacent
            # blocks never merge into one flat colour field.
            seed = int(abs(pk.x0 + pk.y1) * 7 + abs(pk.y0) * 13) % 3
            inner = rect.adjusted(rect.width() * .045, rect.height() * .06,
                                  -rect.width() * .045, -rect.height() * .06)
            tint = QColor(_shade(pal[colors[0]], (1.05, 0.97, 1.0)[seed]))
            tint.setAlpha(140)
            painter.setBrush(tint)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRect(inner)
            painter.setBrush(Qt.BrushStyle.NoBrush)

            if pk.kind in ("sports", "sports_complex"):
                track = next((f for f in env.features if f.kind == "running_track"
                              and f.parcel_index == env.parcels.index(pk)), None)
                if track is not None:
                    ta, tb = self._w2s(track.x0, track.y0), self._w2s(track.x1, track.y1)
                    oval = QRectF(ta, tb).normalized()
                    painter.setBrush(QColor("#879AA2"))
                    painter.setPen(_pen("#687E87", max(.7, .9*scale)))
                    painter.drawEllipse(oval)
                    inner = oval.adjusted(oval.width()*.10, oval.height()*.15,
                                          -oval.width()*.10, -oval.height()*.15)
                    painter.setBrush(QColor(pal["park"]))
                    painter.setPen(_pen("#E7ECE7", max(.6, .8*scale)))
                    painter.drawEllipse(inner)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    for lane in range(1, 4):
                        inset = oval.width()*(.025*lane)
                        inset_y = oval.height()*(.035*lane)
                        lane_rect = oval.adjusted(inset, inset_y, -inset, -inset_y)
                        painter.drawEllipse(lane_rect)
            elif pk.kind == "football_field":
                # Full-size field markings make the recreation facility legible
                # from the fit view without an external label.
                field = rect.adjusted(rect.width()*.035, rect.height()*.06,
                                      -rect.width()*.035, -rect.height()*.06)
                painter.setBrush(QColor(_shade("#87AB7D", float(pal["roof_factor"])))); painter.setPen(_pen(_shade("#6F9268", float(pal["roof_factor"])), max(.7, .9*scale)))
                painter.drawRoundedRect(field, max(1.0, 2.0*scale), max(1.0, 2.0*scale))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(_pen("#E6EBDD", max(.6, 1.0*scale)))
                painter.drawRect(field)
                mid_x = field.center().x()
                painter.drawLine(QPointF(mid_x, field.top()), QPointF(mid_x, field.bottom()))
                painter.drawEllipse(field.center(), field.height()*.14, field.height()*.22)
                box_w, box_h = field.width()*.17, field.height()*.52
                painter.drawRect(QRectF(field.left(), field.center().y()-box_h/2, box_w, box_h))
                painter.drawRect(QRectF(field.right()-box_w, field.center().y()-box_h/2, box_w, box_h))
                goal_w, goal_h = field.width()*.035, field.height()*.18
                painter.drawRect(QRectF(field.left()-goal_w, field.center().y()-goal_h/2, goal_w, goal_h))
                painter.drawRect(QRectF(field.right(), field.center().y()-goal_h/2, goal_w, goal_h))
            elif pk.kind in ("school_court", "basketball_court", "tennis_court"):
                court = rect.adjusted(rect.width()*.06, rect.height()*.06,
                                      -rect.width()*.06, -rect.height()*.06)
                painter.setBrush(QColor(_shade("#9EAFAD" if pk.kind != "tennis_court" else "#AFC0AB", float(pal["roof_factor"]))))
                painter.setPen(_pen("#879B9D", max(.6, .8*scale)))
                painter.drawRoundedRect(court, max(.7, 1.5*scale), max(.7, 1.5*scale))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(_pen("#F1F2EB", max(.6, .9*scale)))
                painter.drawRect(court)
                if pk.kind == "tennis_court":
                    painter.drawLine(QPointF(court.center().x(), court.top()),
                                     QPointF(court.center().x(), court.bottom()))
                    painter.drawLine(QPointF(court.left()+court.width()*.12, court.center().y()),
                                     QPointF(court.right()-court.width()*.12, court.center().y()))
                else:
                    painter.drawLine(QPointF(court.center().x(), court.top()),
                                     QPointF(court.center().x(), court.bottom()))
                    painter.drawEllipse(court.center(), court.width()*.12, court.height()*.22)
                    for side in (court.left(), court.right()):
                        painter.drawRect(QRectF(side if side == court.left() else side-court.width()*.18,
                                                court.center().y()-court.height()*.22,
                                                court.width()*.18, court.height()*.44))

        # Paths, plazas, and water are structured layout features. Their
        # validated bounding boxes remain inside their owning parcels.
        for feature in env.features:
            if feature.kind == "running_track":
                continue  # drawn with the sports parent, beneath the pitch
            a, b = self._w2s(feature.x0, feature.y0), self._w2s(feature.x1, feature.y1)
            rect = QRectF(a, b).normalized()
            if (rect.right() < -40.0 or rect.left() > self.width() + 40.0
                    or rect.bottom() < -40.0 or rect.top() > self.height() + 40.0):
                continue
            if feature.kind in ("park_path", "garden_path", "school_walk", "campus_walk",
                                "commercial_walk", "hospital_walk"):
                path = QPainterPath()
                path.moveTo(rect.left(), rect.center().y())
                path.cubicTo(rect.left()+rect.width()*.15, rect.top(),
                             rect.right()-rect.width()*.15, rect.bottom(), rect.right(), rect.center().y())
                path.cubicTo(rect.right()-rect.width()*.15, rect.top(),
                             rect.left()+rect.width()*.15, rect.bottom(), rect.left(), rect.center().y())
                painter.setPen(_pen(pal["park_path"], max(1.0, 1.6*scale)))
                painter.drawPath(path)
            elif feature.kind == "pond":
                painter.setBrush(QColor(pal["pond"]))
                painter.setPen(_pen(pal["pond_outline"], max(.6, .8*scale)))
                painter.drawEllipse(rect)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(_pen("#DDECEF", max(.45, .6*scale)))
                painter.drawArc(rect.adjusted(rect.width()*.15, rect.height()*.18,
                                              -rect.width()*.15, -rect.height()*.45), 15*16, 125*16)
            elif feature.kind == "hospital_plaza":
                painter.setBrush(QColor(_shade("#D5DCDD", float(pal["roof_factor"]))))
                painter.setPen(_pen("#AAB8BB", max(.6, .8*scale)))
                painter.drawRoundedRect(rect, max(.8, 1.4*scale), max(.8, 1.4*scale))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                for frac in (.25, .5, .75):
                    x = rect.left()+rect.width()*frac
                    painter.drawLine(QPointF(x, rect.top()+1), QPointF(x, rect.bottom()-1))
            elif feature.kind == "civic_plaza":
                painter.setBrush(QColor(_shade("#D7DFDB", float(pal["roof_factor"]))))
                painter.setPen(_pen("#AAB9B8", max(.7, .9*scale)))
                painter.drawRoundedRect(rect, max(1.0, 1.7*scale), max(1.0, 1.7*scale))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(_pen("#B9C5C2", max(.45, .65*scale)))
                for frac in (.2, .4, .6, .8):
                    x = rect.left()+rect.width()*frac
                    painter.drawLine(QPointF(x, rect.top()+2), QPointF(x, rect.bottom()-2))
            elif feature.kind == "commercial_plaza":
                painter.setBrush(QColor(_shade("#D9DFDC", float(pal["roof_factor"]))))
                painter.setPen(_pen("#AEBBB9", max(.5, .7*scale)))
                painter.drawRoundedRect(rect, max(.6, 1.0*scale), max(.6, 1.0*scale))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(_pen("#BEC8C4", max(.4, .55*scale)))
                for frac in (.25, .5, .75):
                    x = rect.left()+rect.width()*frac
                    painter.drawLine(QPointF(x, rect.top()+1), QPointF(x, rect.bottom()-1))
            elif feature.kind == "bench":
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#748A91"))
                painter.drawRoundedRect(rect, max(.5, .8*scale), max(.5, .8*scale))
                painter.setBrush(Qt.BrushStyle.NoBrush)
            elif feature.kind == "playground":
                painter.setBrush(QColor("#D6DED1"))
                painter.setPen(_pen("#A8B7A2", max(.5, .7*scale)))
                painter.drawRoundedRect(rect, max(.8, 1.4*scale), max(.8, 1.4*scale))
                painter.setBrush(QColor("#7899A9"))
                painter.setPen(Qt.PenStyle.NoPen)
                for fx, fy in ((.28,.5),(.5,.5),(.72,.5)):
                    p = QPointF(rect.left()+rect.width()*fx, rect.top()+rect.height()*fy)
                    painter.drawEllipse(p, max(.8, rect.width()*.035), max(.8, rect.height()*.08))
                painter.setBrush(Qt.BrushStyle.NoBrush)
            elif feature.kind == "planted_bed":
                painter.setBrush(QColor("#A8BC9A"))
                painter.setPen(_pen("#829B78", max(.5, .7*scale)))
                painter.drawRoundedRect(rect, max(.7, 1.2*scale), max(.7, 1.2*scale))
                painter.setBrush(Qt.BrushStyle.NoBrush)
            elif feature.kind == "courtyard_green":
                painter.setBrush(QColor("#AEC19F"))
                painter.setPen(_pen("#819778", max(.6, .8*scale)))
                painter.drawRoundedRect(rect, max(1.0, 2.0*scale), max(1.0, 2.0*scale))
                painter.setBrush(QColor("#91AA83"))
                inset = rect.adjusted(rect.width()*.28, rect.height()*.22,
                                      -rect.width()*.28, -rect.height()*.22)
                painter.drawEllipse(inset)
                painter.setBrush(Qt.BrushStyle.NoBrush)
            elif feature.kind == "basketball_markings":
                painter.setPen(_pen("#F1F2EB", max(.6, .9*scale)))
                painter.drawRect(rect)
                painter.drawLine(QPointF(rect.center().x(), rect.top()),
                                 QPointF(rect.center().x(), rect.bottom()))
                painter.drawEllipse(rect.center(), rect.width()*.12, rect.height()*.24)
            painter.setBrush(Qt.BrushStyle.NoBrush)

        def footprint_path(rect: QRectF, style: str) -> QPainterPath:
            # Geometry cache: identical (style, pixel size, origin) paths are
            # built once per scale and reused across every static rebuild.
            cache_key = (style, round(rect.width()), round(rect.height()),
                         round(rect.left()), round(rect.top()))
            cached = self._footprint_cache.get(cache_key)
            if cached is not None:
                return cached
            points = _FOOTPRINT_SHAPES.get(style)
            path = QPainterPath()
            if points is None:
                path.addRoundedRect(rect, max(1.0, 2.2*scale), max(1.0, 2.2*scale))
            else:
                path.moveTo(rect.left()+points[0][0]*rect.width(), rect.top()+points[0][1]*rect.height())
                for px, py in points[1:]:
                    path.lineTo(rect.left()+px*rect.width(), rect.top()+py*rect.height())
                path.closeSubpath()
            if len(self._footprint_cache) < 4096:
                self._footprint_cache[cache_key] = path
            return path

        roof_colors = {
            "house": "#E9E4D8", "villa": "#E2E4DC", "apartments": "#B9CBD8", "commercial": "#C3D2D6",
            "shop": "#E6E3D8", "school": "#DEDCD2", "hospital": "#C9DCE6",
            "sports": "#BCCBD0",
        }
        rf = float(pal["roof_factor"])
        for building in sorted(env.buildings, key=lambda item: item.cy):
            if not _visible(building.cx, building.cy,
                            0.5 * math.hypot(building.w, building.h) + 45.0):
                continue
            center = self._w2s(building.cx, building.cy)
            painter.save()
            painter.translate(center)
            painter.rotate(building.rotation_deg)
            rect = QRectF(-building.w*scale*.5, -building.h*scale*.5,
                          building.w*scale, building.h*scale)
            shape = footprint_path(rect, building.roof_style)
            # Layered massing: a soft cast shadow offset in world metres, the
            # wall footprint, then a raised lighter roof plane inset from the
            # parapet. Together they read as a building with height, not a
            # flat print on the ground.
            # Consistent SE light: every building casts a shadow at every LOD;
            # medium+ adds a second softer offset copy (no blur effects).
            shadow_off = max(1.8, 3.0 * scale)
            painter.setPen(Qt.PenStyle.NoPen)
            for shadow_scale, shadow_alpha in ((1.0, 150), (1.45, 80)):
                if shadow_scale > 1.0 and lod_tier < 1:
                    break
                shadow = QTransform.fromTranslate(shadow_off * shadow_scale,
                                                  shadow_off * 1.15 * shadow_scale).map(shape)
                shadow_col = QColor(pal["env_shadow"])
                shadow_col.setAlpha(shadow_alpha)
                painter.setBrush(shadow_col)
                painter.drawPath(shadow)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            outline = _shade(pal["parcel_com_outline"] if building.kind in ("shop", "commercial", "hospital")
                             else pal["parcel_res_outline"], .74)
            roof_color = roof_colors.get(building.kind, "#D7D3C9")
            # Slight neutral variation helps distinguish neighboring roofs
            # while keeping the approved ivory/slate/blue palette.
            variation = sum(ord(ch) for ch in f"{building.cx:.1f}:{building.cy:.1f}") % 3
            roof_color = (roof_color, _shade(roof_color, 1.045), _shade(roof_color, .94))[variation]
            # ── Layered 2.5D massing (footprint geometry unchanged) ──
            # Layer 0: pale pavement pad grounding the building on its plot.
            pad_grow = max(1.6, 2.4 * scale)
            pad_rect = rect.adjusted(-pad_grow, -pad_grow, pad_grow, pad_grow)
            pad_col = QColor(pal["local_sidewalk"])
            pad_col.setAlpha(150)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(pad_col)
            painter.drawPath(footprint_path(pad_rect, building.roof_style))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            # Layer 1: wall block extruded south-east (screen space) with a
            # height from the building's levels, exaggerated so the layers
            # stay legible at fit scale but capped against tiny footprints.
            # World-space height from levels (3.2 m/floor), vertical exaggeration
            # ×2.6 keeps depth legible at fit scale; a 4.5px floor guarantees
            # depth is never thresholded away at normal viewing scales.
            height_m = building.levels * 3.2
            extrude_y = min(38.0, max(4.5, height_m * scale * 2.6))
            extrude_y = min(extrude_y, max(5.0, min(rect.width(), rect.height()) * 1.15))
            extrude_x = extrude_y * 0.38
            theta = math.radians(building.rotation_deg)
            lx = math.cos(theta) * extrude_x + math.sin(theta) * extrude_y
            ly = -math.sin(theta) * extrude_x + math.cos(theta) * extrude_y
            custom_shape = building.roof_style in ("l_plan", "courtyard_u", "h_plan", "cross_gable")
            if custom_shape:
                wall = QTransform.fromTranslate(lx, ly).map(shape)
                painter.setBrush(QColor(_shade(roof_color, rf * 0.78)))
                painter.setPen(_pen(outline, max(.6, .85 * scale)))
                painter.drawPath(wall)
                painter.setBrush(Qt.BrushStyle.NoBrush)
            else:
                # Two wall faces (south lit, east shaded) as quads between the
                # roof edge and its extruded base edge.
                bl = QPointF(rect.left(), rect.bottom())
                br = QPointF(rect.right(), rect.bottom())
                tr = QPointF(rect.right(), rect.top())
                tl = QPointF(rect.left(), rect.top())

                def _face(a, b, color_hex):
                    quad = QPolygonF([a, b, QPointF(b.x() + lx, b.y() + ly),
                                      QPointF(a.x() + lx, a.y() + ly)])
                    painter.setBrush(QColor(color_hex))
                    painter.setPen(_pen(outline, max(.55, .75 * scale)))
                    painter.drawPolygon(quad)
                    painter.setBrush(Qt.BrushStyle.NoBrush)

                _face(bl, br, _shade(roof_color, rf * 0.88))
                _face(tr, br, _shade(roof_color, rf * 0.68))
                if lod_tier >= 1:
                    painter.setPen(_pen(_shade(outline, 1.15), max(.5, .65 * scale)))
                    for corner in (tl, tr, bl, br):
                        painter.drawLine(corner, QPointF(corner.x() + lx, corner.y() + ly))
                    painter.setPen(Qt.PenStyle.NoPen)
                # Layer 1b: windows on the visible faces, LOD-gated by tier
                # (not pixel size): medium = one row, close = one row per floor.
                # Spacing is world-space (metres along the facade).
                if lod_tier >= 1:
                    vl_wall = float(pal.get("vehicle_light", 0.0))
                    win_lit = (QColor(255, 233, 168, int(235 * vl_wall)) if vl_wall > 0.3
                               else QColor(95, 120, 133, 205))
                    painter.setBrush(win_lit)
                    win_w = max(1.3, min(3.6, 1.5 * scale))
                    spacing_m = 5.0 if lod_tier == 1 else 4.0
                    rows = 1 if lod_tier == 1 else min(max(building.levels, 1), 6)
                    count_s = max(2, min(16, round(building.w / spacing_m)))
                    count_e = max(2, min(16, round(building.h / spacing_m)))
                    for row in range(rows):
                        frac = (row + .5) / rows
                        for i in range(count_s):
                            t = (i + .5) / count_s
                            px = bl.x() + (br.x() - bl.x()) * t + lx * frac
                            py = bl.y() + ly * frac
                            painter.drawRoundedRect(
                                QRectF(px - win_w / 2, py - win_w * .25, win_w, win_w * .5), .4, .4)
                        for i in range(count_e):
                            t = (i + .5) / count_e
                            px = br.x() + lx * frac
                            py = br.y() + (tr.y() - br.y()) * t + ly * frac
                            painter.drawRoundedRect(
                                QRectF(px - win_w / 2, py - win_w * .25, win_w, win_w * .5), .4, .4)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setBrush(QColor(_shade(roof_color, rf)))
            painter.setPen(_pen(outline, max(.7, 1.05*scale)))
            painter.drawPath(shape)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            # Raised roof plane, lit from the north-west.
            plane = rect.adjusted(rect.width() * .09, rect.height() * .10,
                                  -rect.width() * .09, -rect.height() * .10)
            plane_col = QColor(_shade(roof_color, rf * 1.06))
            plane_col.setAlpha(215)
            painter.setBrush(plane_col)
            painter.setPen(_pen(_shade(outline, 1.12), max(.5, .7 * scale)))
            painter.drawPath(footprint_path(plane, building.roof_style))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            # Layer 3: stepped roof core on taller buildings (mechanical penthouse).
            if lod_tier >= 1 and building.levels >= 3 and min(plane.width(), plane.height()) > 14.0:
                core = plane.adjusted(plane.width() * .16, plane.height() * .16,
                                      -plane.width() * .16, -plane.height() * .16)
                painter.setBrush(QColor(_shade(roof_color, rf * 0.94)))
                painter.setPen(_pen(outline, max(.5, .7 * scale)))
                painter.drawPath(footprint_path(core, building.roof_style))
                painter.setBrush(Qt.BrushStyle.NoBrush)
            # Close LOD: true prism geometry for pitched roofs + extruded
            # rooftop furniture (HVAC/skylight blocks with their own faces).
            if lod_tier == 2 and not custom_shape:
                style_now = building.roof_style
                if style_now in ("gable", "hip", "shop_gable"):
                    rl = QPointF(plane.left() + plane.width() * .16, plane.center().y())
                    rr = QPointF(plane.right() - plane.width() * .16, plane.center().y())
                    north_slope = QPolygonF([plane.topLeft(), plane.topRight(), rr, rl])
                    south_slope = QPolygonF([rl, rr, plane.bottomRight(), plane.bottomLeft()])
                    painter.setPen(_pen(_shade(outline, 1.1), max(.5, .65 * scale)))
                    painter.setBrush(QColor(_shade(roof_color, rf * 1.08)))
                    painter.drawPolygon(north_slope)
                    painter.setBrush(QColor(_shade(roof_color, rf * 0.90)))
                    painter.drawPolygon(south_slope)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    if style_now == "hip":
                        for tri, shade_f in (
                                (QPolygonF([plane.topLeft(), rl, plane.bottomLeft()]), .97),
                                (QPolygonF([plane.topRight(), plane.bottomRight(), rr]), .97)):
                            painter.setBrush(QColor(_shade(roof_color, rf * shade_f)))
                            painter.drawPolygon(tri)
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                if min(plane.width(), plane.height()) > 22.0:
                    fh = int(abs(building.cx) * 7 + abs(building.cy) * 13) % 997
                    box_h = max(2.0, 1.3 * scale * 2.2)
                    for k in range(1 + fh % 3):
                        fx = .26 + ((fh >> (k * 3)) % 38) / 100.0
                        fy = .28 + ((fh >> (k * 3 + 2)) % 34) / 100.0
                        bw = max(3.0, plane.width() * .13)
                        bh = max(2.4, plane.height() * .11)
                        bx = plane.left() + plane.width() * fx - bw / 2
                        by = plane.top() + plane.height() * fy - bh / 2
                        top = QRectF(bx, by, bw, bh)
                        painter.setPen(_pen(outline, max(.45, .6 * scale)))
                        painter.setBrush(QColor(_shade(roof_color, rf * 0.80)))
                        painter.drawPolygon(QPolygonF([
                            QPointF(bx, by + bh), QPointF(bx + bw, by + bh),
                            QPointF(bx + bw + lx * .18, by + bh + box_h * .55),
                            QPointF(bx + lx * .18, by + bh + box_h * .55)]))
                        painter.setBrush(QColor(_shade(roof_color, rf * 0.68)))
                        painter.drawPolygon(QPolygonF([
                            QPointF(bx + bw, by), QPointF(bx + bw, by + bh),
                            QPointF(bx + bw + lx * .18, by + bh + box_h * .55),
                            QPointF(bx + bw + lx * .18, by + box_h * .55)]))
                        painter.setBrush(QColor(_shade(roof_color, rf * 1.02)))
                        painter.drawRect(top)
                        painter.setBrush(Qt.BrushStyle.NoBrush)
            # Night: a few lit skylight/window marks on larger roofs.
            vl = float(pal.get("vehicle_light", 0.0))
            if vl > 0.3 and building.w * building.h > 350.0:
                wh = int(abs(building.cx) * 7 + abs(building.cy) * 13) % 997
                win_col = QColor("#FFE9A8")
                win_col.setAlpha(int(230 * vl))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(win_col)
                unit = max(1.4, min(rect.width(), rect.height()) * .07)
                for k in range(2 + wh % 3):
                    fx = .28 + ((wh >> (k * 3)) % 40) / 100.0
                    fy = .30 + ((wh >> (k * 3 + 2)) % 35) / 100.0
                    painter.drawRoundedRect(
                        QRectF(rect.left() + rect.width() * fx - unit / 2,
                               rect.top() + rect.height() * fy - unit * .32,
                               unit, unit * .64), .5, .5)
                painter.setBrush(Qt.BrushStyle.NoBrush)

            style = building.roof_style
            if style in ("gable", "hip", "cross_gable", "shop_gable"):
                painter.setPen(_pen("#8F9C9C", max(.6, .85*scale)))
                ridge_l = QPointF(rect.left()+rect.width()*.18, rect.center().y())
                ridge_r = QPointF(rect.right()-rect.width()*.18, rect.center().y())
                painter.drawLine(ridge_l, ridge_r)
                if style == "hip":
                    # Hip planes end at the two ridge ends; avoid the heavy X
                    # pattern that made small houses read as debug symbols.
                    painter.drawLine(rect.topLeft(), ridge_l)
                    painter.drawLine(rect.bottomLeft(), ridge_l)
                    painter.drawLine(rect.topRight(), ridge_r)
                    painter.drawLine(rect.bottomRight(), ridge_r)
                elif style == "cross_gable":
                    cross_x = rect.center().x()
                    painter.drawLine(QPointF(cross_x, rect.top()+rect.height()*.16),
                                     QPointF(cross_x, rect.bottom()-rect.height()*.16))
            elif style in ("flat_roof", "shop_flat", "courtyard", "courtyard_u", "atrium", "wing", "solar_roof", "mechanical_roof", "terrace"):
                inner = rect.adjusted(rect.width()*.12, rect.height()*.14,
                                      -rect.width()*.12, -rect.height()*.14)
                painter.setPen(_pen("#AEBBC0", max(.55, .7*scale)))
                painter.drawRoundedRect(inner, max(.7, 1.2*scale), max(.7, 1.2*scale))
                if style in ("courtyard", "courtyard_u"):
                    yard = QRectF(rect.left()+rect.width()*.38, rect.top()+rect.height()*.28,
                                  rect.width()*.24, rect.height()*.44)
                    painter.setBrush(QColor(pal["park"]))
                    painter.setPen(_pen(pal["park_outline"], max(.5, .65*scale)))
                    painter.drawRect(yard)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                if style == "terrace":
                    deck = QRectF(rect.left()+rect.width()*.19, rect.top()+rect.height()*.23,
                                  rect.width()*.62, rect.height()*.54)
                    painter.setBrush(QColor(_shade("#DDE2DC", rf)))
                    painter.setPen(_pen("#9EADB0", max(.5, .7*scale)))
                    painter.drawRoundedRect(deck, max(.7, 1.1*scale), max(.7, 1.1*scale))
                    painter.setBrush(QColor("#93AA88"))
                    planter = QRectF(deck.left()+deck.width()*.12, deck.top()+deck.height()*.16,
                                     deck.width()*.17, deck.height()*.22)
                    painter.drawRoundedRect(planter, max(.4, .7*scale), max(.4, .7*scale))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                if style == "atrium":
                    # Blue medical cross on the main hospital roof.
                    cx, cy = rect.center().x(), rect.center().y()
                    arm = min(rect.width(), rect.height())*.11
                    painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor("#5A89A8"))
                    painter.drawRect(QRectF(cx-arm*.38, cy-arm*1.25, arm*.76, arm*2.5))
                    painter.drawRect(QRectF(cx-arm*1.25, cy-arm*.38, arm*2.5, arm*.76))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                if style in ("flat_roof", "shop_flat", "atrium", "wing", "solar_roof", "mechanical_roof"):
                    # Small rooftop skylights/plant boxes provide the measured
                    # architectural texture visible in the reference image.
                    unit = max(1.0, min(rect.width(), rect.height())*.10)
                    for fx, fy in ((.32,.50),(.68,.50)):
                        feature = QRectF(rect.left()+rect.width()*fx-unit/2,
                                         rect.top()+rect.height()*fy-unit*.32,
                                         unit, unit*.64)
                        painter.setBrush(QColor("#E7ECEA"))
                        painter.setPen(_pen("#A9B7BB", max(.45,.55*scale)))
                        painter.drawRoundedRect(feature, .5, .5)
                    if style == "solar_roof":
                        panel_w, panel_h = rect.width()*.20, rect.height()*.22
                        for fx in (.28, .52, .76):
                            panel = QRectF(rect.left()+rect.width()*fx-panel_w/2,
                                           rect.top()+rect.height()*.70-panel_h/2,
                                           panel_w, panel_h)
                            painter.setBrush(QColor("#819FB1"))
                            painter.setPen(_pen("#5F8093", max(.4, .55*scale)))
                            painter.drawRoundedRect(panel, .4, .4)
                    elif style == "mechanical_roof":
                        for fx, fy in ((.30,.30),(.70,.30),(.30,.70),(.70,.70)):
                            unit = min(rect.width(), rect.height())*.13
                            box = QRectF(rect.left()+rect.width()*fx-unit/2,
                                         rect.top()+rect.height()*fy-unit/2, unit, unit)
                            painter.setBrush(QColor("#BBC6C8"))
                            painter.setPen(_pen("#87999E", max(.4, .55*scale)))
                            painter.drawRect(box)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
            elif style == "bleachers":
                painter.setPen(_pen("#9CAEB5", max(.6, .8*scale)))
                for frac in (.25, .5, .75):
                    y = rect.top()+rect.height()*frac
                    painter.drawLine(QPointF(rect.left()+3, y), QPointF(rect.right()-3, y))
            if building.kind == "shop":
                # Blue shopfront band and bay divisions, never a gold accent.
                painter.setPen(_pen("#6389A2", max(1.0, 1.8*scale)))
                painter.drawLine(QPointF(rect.left()+2, rect.bottom()-rect.height()*.20),
                                 QPointF(rect.right()-2, rect.bottom()-rect.height()*.20))
                painter.setPen(_pen("#AAB7BB", max(.55, .7*scale)))
                painter.drawLine(QPointF(rect.center().x(), rect.top()+2),
                                 QPointF(rect.center().x(), rect.bottom()-2))
            painter.restore()

        # Trees belong to the ground/landscape pass beneath buildings and
        # decorative street surfaces.
        for tree in env.trees:
            if not _visible(tree.wx, tree.wy, 14.0):
                continue
            radius = tree.radius_m
            center = self._w2s(tree.wx, tree.wy)
            # Preserve the true world footprint while keeping canopy clusters
            # legible at Fit; the visible crown scales up naturally on zoom.
            r = max(4.0, radius*scale*1.12)
            canopy = _shade(tree.shade, pal["tree_factor"])
            if r < 7.0:
                # Fit view: one ellipse per tree keeps the static rebuild (and
                # therefore pan/zoom settling) fast; clusters appear on zoom.
                painter.setPen(_pen(_shade(canopy, .62), max(.5, .6*scale)))
                painter.setBrush(QColor(canopy))
                painter.drawEllipse(center, r*.85, r*.78)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                continue
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(pal["env_shadow"]))
            painter.drawEllipse(QPointF(center.x()+r*.16, center.y()+r*.22), r*.92, r*.78)
            painter.setPen(_pen(_shade(canopy, .62), max(.6, .75*scale)))
            painter.setBrush(QColor(_shade(canopy, .88)))
            painter.drawEllipse(QPointF(center.x()-r*.32, center.y()), r*.70, r*.62)
            painter.drawEllipse(QPointF(center.x()+r*.32, center.y()), r*.70, r*.62)
            painter.setBrush(QColor(canopy))
            painter.drawEllipse(center, r*.70, r*.67)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(_shade(canopy, 1.18)))
            painter.drawEllipse(QPointF(center.x()-r*.20, center.y()-r*.25), r*.22, r*.16)
            painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_decorative_streets(self, painter: QPainter, scale: float) -> None:
        """Draw static local streets; they have no SUMO or vehicle semantics."""
        env = self._get_urban_env()
        pal = self._env_palette

        def round_pen(color: str, width: float) -> QPen:
            pen = _pen(color, width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            return pen

        def point_and_tangent(points, fraction: float):
            lengths = [math.hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(points, points[1:])]
            total = sum(lengths)
            if total <= 0:
                return points[0][0], points[0][1], 1.0, 0.0
            remaining = max(0.0, min(1.0, fraction)) * total
            for index, (a, b, length) in enumerate(zip(points, points[1:], lengths)):
                if remaining <= length or index == len(lengths)-1:
                    t = 0.0 if length <= 0 else max(0.0, min(1.0, remaining / length))
                    dx, dy = b[0]-a[0], b[1]-a[1]
                    norm = max(1e-9, math.hypot(dx, dy))
                    return a[0]+dx*t, a[1]+dy*t, dx/norm, dy/norm
                remaining -= length
            a, b = points[-2], points[-1]
            norm = max(1e-9, math.hypot(b[0]-a[0], b[1]-a[1]))
            return b[0], b[1], (b[0]-a[0])/norm, (b[1]-a[1])/norm

        # Streets whose component never reaches a real road curb are drawn as
        # pale pedestrian paths, not roads: only curb-connected local streets
        # get road treatment, so nothing reads as a half-road floating in a
        # block (Google-Maps-like hierarchy).
        path_key = id(env)
        path_indices = self._path_street_cache.get(path_key)
        if path_indices is None:
            connected_sources = {c.source_street_index for c in env.connections}
            computed: set[int] = set()
            for component in _decorative_street_components(env.local_streets):
                if not connected_sources & set(component):
                    computed.update(component)
            path_indices = frozenset(computed)
            self._path_street_cache[path_key] = path_indices

        for street_index, street in enumerate(env.local_streets):
            # A route is deliberately only world-space decoration. It carries
            # no SUMO edge id, route id, signal, or dynamic vehicle lookup.
            path = self._path(street.points)
            if street_index in path_indices:
                painter.setPen(round_pen(pal["park_path"], max(1.6, street.road_width_m * .55 * scale)))
                painter.drawPath(path)
                continue
            curb_width = street.road_width_m + 2*street.sidewalk_width_m + .8
            sidewalk_width = street.road_width_m + 2*street.sidewalk_width_m
            painter.setPen(round_pen(pal["local_curb"], max(3.0, curb_width*scale)))
            painter.drawPath(path)
            painter.setPen(round_pen(pal["local_sidewalk"], max(2.6, sidewalk_width*scale)))
            painter.drawPath(path)
            painter.setPen(round_pen(pal["local_curb"], max(1.7, (street.road_width_m+.35)*scale)))
            painter.drawPath(path)
            painter.setPen(round_pen(pal["local_street"], max(1.8, street.road_width_m*scale)))
            painter.drawPath(path)

            # Center dashes only appear when zoomed in; at fit scale these
            # read as pale access paths tied to the curb by their connections,
            # never as a competing road network floating between blocks.
            if scale >= 1.2:
                local_centerline = round_pen(pal["local_marking"], max(.65, .72*scale))
                local_centerline.setDashPattern([2.6, 3.4])
                painter.setPen(local_centerline)
                painter.drawPath(path)

            for fraction in street.parking_bays:
                x, y, tx, ty = point_and_tangent(street.points, fraction)
                nx, ny = -ty, tx
                bay_len = min(6.0, max(3.2, street.road_width_m*1.35))
                inner = .12
                outer = max(inner+.8, street.road_width_m*.5-.12)
                corners = (
                    (x-tx*bay_len/2+nx*inner, y-ty*bay_len/2+ny*inner),
                    (x+tx*bay_len/2+nx*inner, y+ty*bay_len/2+ny*inner),
                    (x+tx*bay_len/2+nx*outer, y+ty*bay_len/2+ny*outer),
                    (x-tx*bay_len/2+nx*outer, y-ty*bay_len/2+ny*outer),
                )
                bay = QPainterPath()
                bay.moveTo(self._w2s(*corners[0]))
                for corner in corners[1:]:
                    bay.lineTo(self._w2s(*corner))
                bay.closeSubpath()
                painter.setBrush(QColor(pal["parking_bay"]))
                painter.setPen(round_pen(pal["local_marking"], max(.55, .45*scale)))
                painter.drawPath(bay)
                painter.setBrush(Qt.BrushStyle.NoBrush)

            for fraction in street.crossings:
                x, y, tx, ty = point_and_tangent(street.points, fraction)
                nx, ny = -ty, tx
                painter.setPen(round_pen(pal["local_marking"], max(.55, .45*scale)))
                for stripe in (-1.6, -.8, 0.0, .8, 1.6):
                    cx, cy = x+tx*stripe, y+ty*stripe
                    half = street.road_width_m*.38
                    a = self._w2s(cx-nx*half, cy-ny*half)
                    b = self._w2s(cx+nx*half, cy+ny*half)
                    painter.drawLine(a, b)

        # These short, clearance-screened approaches visually meet the curb
        # of selected SUMO corridors. They carry no edge IDs or live objects.
        for connection in env.connections:
            path = self._path(connection.points)
            curb_width = connection.road_width_m + 2*connection.sidewalk_width_m + .8
            sidewalk_width = connection.road_width_m + 2*connection.sidewalk_width_m
            painter.setPen(round_pen(pal["local_curb"], max(3.0, curb_width*scale)))
            painter.drawPath(path)
            painter.setPen(round_pen(pal["local_sidewalk"], max(2.6, sidewalk_width*scale)))
            painter.drawPath(path)
            painter.setPen(round_pen(pal["local_curb"], max(1.7, (connection.road_width_m+.35)*scale)))
            painter.drawPath(path)
            painter.setPen(round_pen(pal["local_street"], max(1.8, connection.road_width_m*scale)))
            painter.drawPath(path)
            if scale >= 1.2:
                local_centerline = round_pen(pal["local_marking"], max(.65, .72*scale))
                local_centerline.setDashPattern([2.6, 3.4])
                painter.setPen(local_centerline)
                painter.drawPath(path)

    def _paint_street_lights(self, painter: QPainter, scale: float) -> None:
        """Lamp glow along real SUMO carriageways; off by day (static only)."""
        vl = float(self._env_palette.get("vehicle_light", 0.0))
        if vl <= 0.05:
            return
        glow_r = max(5.0, 7.0 * scale)
        # Pre-rendered glow sprite (halo + core baked once, blitted per lamp)
        # instead of a radial-gradient fill per lamp — a major static-build
        # cost that made pan/zoom settling hitch at night.
        sprite_key = (int(round(glow_r * 2)), int(round(vl * 20)))
        sprite = self._lamp_sprite_cache.get(sprite_key)
        if sprite is None:
            size = int(round(glow_r * 2)) + 2
            sprite = QPixmap(size, size)
            sprite.fill(QColor(0, 0, 0, 0))
            sp = QPainter(sprite)
            sp.setRenderHint(QPainter.RenderHint.Antialiasing)
            halo = QRadialGradient(glow_r + 1, glow_r + 1, glow_r)
            halo.setColorAt(0.0, QColor(255, 243, 196, int(120 * vl)))
            halo.setColorAt(0.55, QColor(255, 243, 196, int(48 * vl)))
            halo.setColorAt(1.0, QColor(255, 243, 196, 0))
            sp.setPen(Qt.PenStyle.NoPen)
            sp.setBrush(halo)
            sp.drawEllipse(QPointF(glow_r + 1, glow_r + 1), glow_r, glow_r)
            core_r = max(1.2, 1.5 * scale)
            sp.setBrush(QColor(255, 248, 214, int(235 * vl)))
            sp.drawEllipse(QPointF(glow_r + 1, glow_r + 1), core_r, core_r)
            sp.end()
            self._lamp_sprite_cache[sprite_key] = sprite
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        for edge in self.network.normal_edges:
            for lane_pos, lane in enumerate(edge.lanes):
                if len(lane.shape) < 2:
                    continue
                # Sample every other lane path to keep the light pools distinct.
                if lane_pos % 2:
                    continue
                travelled = 0.0
                next_lamp = 18.0
                for (ax, ay), (bx, by) in zip(lane.shape, lane.shape[1:]):
                    seg_len = math.hypot(bx - ax, by - ay)
                    while next_lamp <= travelled + seg_len and seg_len > 0:
                        t = (next_lamp - travelled) / seg_len
                        cx, cy = ax + (bx - ax) * t, ay + (by - ay) * t
                        c = self._w2s(cx, cy)
                        painter.drawPixmap(QPointF(c.x() - glow_r - 1, c.y() - glow_r - 1), sprite)
                        next_lamp += 42.0
                    travelled += seg_len
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_edge_markings(self, painter: QPainter, edge, scale: float) -> None:
        if not edge.lanes:
            return
        if len(edge.lanes) >= 2:
            l0, l1 = edge.lanes[0], edge.lanes[1]
            if len(l0.shape) >= 2 and len(l1.shape) >= 2 and scale >= 0.45:
                n = min(len(l0.shape), len(l1.shape))
                mid = tuple((0.5 * (l0.shape[i][0] + l1.shape[i][0]),
                             0.5 * (l0.shape[i][1] + l1.shape[i][1])) for i in range(n))
                painter.setPen(_pen(VIEWER_PALETTE["lane_dash"], max(1.2, 0.3 * scale), dash=[6.0, 6.0]))
                painter.drawPath(self._path(mid))
        if self._show_arrows:
            sample = load_viewer_module("sumo_network_parser").sample_polyline_at
            for lane in edge.lanes:
                if lane.length_m < 24.0 or len(lane.shape) < 2 or scale < 0.55:
                    continue
                wx, wy, tx, ty = sample(lane.shape, 0.5 * lane.length_m, lane.length_m)
                nx, ny = -ty, tx
                pts = ((wx + tx * 3.2, wy + ty * 3.2),
                       (wx - tx * 2.2 + nx * 1.15, wy - ty * 2.2 + ny * 1.15),
                       (wx - tx * 2.2 - nx * 1.15, wy - ty * 2.2 - ny * 1.15))
                painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor("#cbd5e1"))
                from PySide6.QtGui import QPolygonF

                painter.drawPolygon(QPolygonF([self._w2s(x, y) for x, y in pts]))
                painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_roundabout(self, painter: QPainter, rb, scale: float) -> None:
        outer = max(8.0, rb.radius_m + 3.2)
        a = self._w2s(rb.center_wx - outer, rb.center_wy - outer)
        b = self._w2s(rb.center_wx + outer, rb.center_wy + outer)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(_pen("#94a3b8", max(0.9, 0.35 * scale), dash=[3.0, 5.0]))
        painter.drawEllipse(QRectF(a, b))
        inner = max(4.5, rb.radius_m - 2.6)
        a = self._w2s(rb.center_wx - inner, rb.center_wy - inner)
        b = self._w2s(rb.center_wx + inner, rb.center_wy + inner)
        painter.setBrush(QColor(VIEWER_PALETTE["divider_fill"]))
        painter.setPen(_pen(VIEWER_PALETTE["edge_line"], max(1.4, 0.7 * scale)))
        painter.drawEllipse(QRectF(a, b))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_bus_stop(self, painter: QPainter, bs, scale: float) -> None:
        nx, ny = -bs.ty, bs.tx
        plat_cx, plat_cy = bs.wx + nx * 5.2, bs.wy + ny * 5.2
        self._oriented_box(painter, plat_cx, plat_cy, bs.tx, bs.ty, -7.5, 7.5, -1.0, 1.0,
                           "#dbe3e7", "#8b9aa3", 1.0)
        shelter = next((item for item in self._get_urban_env().bus_shelters
                        if item.stop_id == bs.stop_id), None)
        if shelter is not None:
            self._paint_bus_shelter(painter, shelter, scale)
        if self.camera.zoom >= 1.7:
            self._oriented_box(painter, plat_cx, plat_cy, bs.tx, bs.ty, -2.2, 2.2, -0.68, 0.68,
                               "#bfdbfe", "#7aa8c7", 0.8)
            self._oriented_box(painter, plat_cx, plat_cy, bs.tx, bs.ty, -1.6, 1.6, 0.70, 0.88,
                               "#8b6b52", "", 0.8)
        sign_wx, sign_wy = plat_cx + bs.tx * 5.5 + nx * 1.2, plat_cy + bs.ty * 5.5 + ny * 1.2
        s = self._w2s(sign_wx, sign_wy); p = self._w2s(plat_cx, plat_cy)
        painter.setPen(_pen("#64748b", 1.2))
        painter.drawLine(p, QPointF(s.x(), s.y() + 7))
        if self._selected_stop_id == bs.stop_id:
            painter.setPen(_pen("#f59e0b", 1.5)); painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(s, 10.0, 10.0)
        painter.setBrush(QColor("#0879a8")); painter.setPen(_pen("#f8fafc", 1.0))
        painter.drawRect(QRectF(s.x() - 7, s.y() - 6, 14, 12))
        painter.setBrush(QColor("#f8fafc")); painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(QRectF(s.x() - 4.2, s.y() - 3.4, 8.4, 5.2))
        painter.setPen(_pen("#0879a8", 1.0))
        painter.drawLine(QPointF(s.x() - 2.5, s.y() - 1.2), QPointF(s.x() + 1.8, s.y() - 1.2))
        painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor("#0f172a"))
        painter.drawEllipse(QPointF(s.x() - 2.0, s.y() + 2.4), 2.0, 2.0)
        painter.drawEllipse(QPointF(s.x() + 2.2, s.y() + 2.4), 2.0, 2.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        self._stop_screen_pos[bs.stop_id] = (s.x(), s.y())
        label = station_display_name(bs.stop_id, bs.name)
        selected = self._selected_stop_id == bs.stop_id
        if not (self._show_labels and self._show_station_names):
            return
        from PySide6.QtGui import QFontMetrics
        label_w = max(48.0, QFontMetrics(_LABEL_FONT).horizontalAdvance(label) + 12.0)
        tx_, ty_ = bs.tx, bs.ty
        offsets = (
            (nx * 23.0, ny * 23.0),
            (nx * 35.0 + tx_ * 18.0, ny * 35.0 + ty_ * 18.0),
            (nx * 35.0 - tx_ * 18.0, ny * 35.0 - ty_ * 18.0),
            (nx * 48.0, ny * 48.0),
            (-nx * 23.0, -ny * 23.0),
            (-nx * 35.0 + tx_ * 18.0, -ny * 35.0 + ty_ * 18.0),
            (-nx * 35.0 - tx_ * 18.0, -ny * 35.0 - ty_ * 18.0),
            (nx * 23.0 + tx_ * 24.0, ny * 23.0 + ty_ * 24.0),
            (nx * 23.0 - tx_ * 24.0, ny * 23.0 - ty_ * 24.0),
        )
        pos = self._place_static_label(s.x(), s.y(), label_w, 16.0, offsets, force=selected)
        if pos is None:
            return
        lx, ly = pos
        painter.setBrush(QColor("#f8fafc"))
        painter.setPen(_pen("#0879a8" if selected else "#5288a0", 1.0))
        painter.drawRect(QRectF(lx - label_w / 2, ly - 7, label_w, 14))
        painter.setPen(QColor("#0f172a")); painter.setFont(_LABEL_FONT)
        painter.drawText(QPointF(lx - QFontMetrics(_LABEL_FONT).horizontalAdvance(label) / 2, ly + 2.5), label)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_bus_shelter(self, painter: QPainter, shelter, scale: float) -> None:
        """Draw a decorative shelter beside a real stop without moving it."""
        center = self._w2s(shelter.cx, shelter.cy)
        along = self._w2s(shelter.cx+shelter.tx, shelter.cy+shelter.ty)
        dx, dy = along.x()-center.x(), along.y()-center.y()
        norm = max(1e-6, math.hypot(dx, dy))
        ux, uy = dx/norm, dy/norm
        nx, ny = -uy, ux
        # Keep a small roof mark readable at Fit, then let the footprint grow
        # naturally with zoom. It remains a static illustration only.
        length_px = max(15.0, shelter.length_m*scale)
        depth_px = max(8.0, shelter.depth_m*scale)
        corners = [QPointF(center.x()+ux*a+nx*b, center.y()+uy*a+ny*b)
                   for a, b in ((-length_px/2, -depth_px/2),
                                ( length_px/2, -depth_px/2),
                                ( length_px/2,  depth_px/2),
                                (-length_px/2,  depth_px/2))]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#aeb8b5"))
        painter.drawPolygon(QPolygonF([QPointF(p.x()+1.0, p.y()+1.3) for p in corners]))
        painter.setBrush(QColor("#718b96"))
        painter.setPen(_pen("#f1f4f0", max(.7, min(1.15, scale*.8))))
        painter.drawPolygon(QPolygonF(corners))
        roof_inset = [QPointF(center.x()+ux*a+nx*b, center.y()+uy*a+ny*b)
                      for a, b in ((-length_px*.34, -depth_px*.27),
                                   ( length_px*.34, -depth_px*.27),
                                   ( length_px*.34,  depth_px*.27),
                                   (-length_px*.34,  depth_px*.27))]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#d9e5e5"))
        painter.drawPolygon(QPolygonF(roof_inset))
        painter.setPen(_pen("#f6f7f3", .8))
        painter.drawLine(QPointF(center.x()-ux*length_px*.24,
                                 center.y()-uy*length_px*.24),
                         QPointF(center.x()+ux*length_px*.24,
                                 center.y()+uy*length_px*.24))
        if scale >= .72:
            painter.setPen(_pen("#c9d8d9", max(.65, .8*scale)))
            painter.drawLine(QPointF(center.x()-ux*length_px*.30+nx*depth_px*.34,
                                     center.y()-uy*length_px*.30+ny*depth_px*.34),
                             QPointF(center.x()+ux*length_px*.30+nx*depth_px*.34,
                                     center.y()+uy*length_px*.30+ny*depth_px*.34))
            painter.setPen(_pen("#526d78", max(1.0, 1.5*scale)))
            painter.drawLine(QPointF(center.x()-ux*length_px*.22-nx*depth_px*.42,
                                     center.y()-uy*length_px*.22-ny*depth_px*.42),
                             QPointF(center.x()+ux*length_px*.22-nx*depth_px*.42,
                                     center.y()+uy*length_px*.22-ny*depth_px*.42))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    # ── dynamic scene ──────────────────────────────────────────────────────
    @staticmethod
    def _signal_color(ch: str) -> str:
        if ch in ("G", "g"):
            return VIEWER_PALETTE["signal_green"]
        if ch in ("y", "Y"):
            return VIEWER_PALETTE["signal_amber"]
        return VIEWER_PALETTE["signal_red"]

    def _place_dynamic_label(self, sx, sy, width, height, offsets):
        for dx, dy in offsets:
            x, y = sx + dx, sy + dy
            rect = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
            occupied = list(self._static_label_rects) + list(self._dynamic_label_rects)
            if not any(_rects_overlap(rect, old) for old in occupied):
                self._dynamic_label_rects.append(rect)
                return x, y
        dx, dy = offsets[0]
        x, y = sx + dx, sy + dy
        self._dynamic_label_rects.append((x - width / 2, y - height / 2, x + width / 2, y + height / 2))
        return x, y

    def _paint_dynamic(self, painter: QPainter, snapshot: Any) -> None:
        self._refresh_w2s()
        self._dynamic_label_rects = []
        self._last_j14_badge_rect = None
        self._j14_caption_text = ""
        scale = self.camera.scale
        vehicles = getattr(snapshot, "vehicles", ()) or ()
        # traffic lights
        tls_states = getattr(snapshot, "tls_states", {}) or {}
        housing_hw = max(1.45, 2.0 / max(0.6, scale)) if scale < 1.2 else 1.45
        show_three = scale >= 1.5
        for tl_id, links in (self.network.tls_links or {}).items():
            frame = tls_states.get(tl_id)
            if frame is None:
                continue
            ryg = str(getattr(frame, "ryg_state", ""))
            for link in links:
                if link.link_index >= len(ryg):
                    continue
                ch = ryg[link.link_index]
                color = self._signal_color(ch)
                self._oriented_box(painter, link.wx, link.wy, link.tx, link.ty, -1.7, 1.0,
                                   -housing_hw, housing_hw, VIEWER_PALETTE["signal_box"], "#334155", 1.0)
                cx, cy = link.wx - link.tx * 0.35, link.wy - link.ty * 0.35
                if show_three:
                    nx, ny = -link.ty, link.tx
                    active = 2 if ch in ("G", "g") else (1 if ch in ("y", "Y") else 0)
                    r_px = max(2.0, min(3.8, 0.36 * scale))
                    painter.setPen(Qt.PenStyle.NoPen)
                    for idx, off in enumerate((-0.64 * housing_hw, 0.0, 0.64 * housing_hw)):
                        s = self._w2s(cx + nx * off, cy + ny * off)
                        painter.setBrush(QColor(color if idx == active else VIEWER_PALETTE["signal_off"]))
                        painter.drawEllipse(s, r_px, r_px)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                else:
                    s = self._w2s(cx, cy)
                    r_px = max(2.3, min(4.8, 1.05 * scale))
                    painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor(color))
                    painter.drawEllipse(s, r_px, r_px)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
        # Keep the controller state as a quiet map caption rather than a badge.
        j14 = self.network.junction_by_id.get("J14") if getattr(self.network, "junction_by_id", None) else None
        if j14 is not None and self._show_labels:
            fsm = str(getattr(snapshot, "j14_fsm_state", "") or "")
            txt = "Normal cycle" if fsm == "S0_NORMAL_CYCLE" else fsm.replace("_", " ").title()
            hold = getattr(snapshot, "j14_hold_s", 0) or 0
            if hold and int(hold) > 0:
                txt += f" ({int(hold)}s)"
            if txt:
                from PySide6.QtGui import QFontMetrics

                metrics = QFontMetrics(_BADGE_FONT)
                self._j14_caption_text = txt
                caption_x = 14.0
                caption_baseline = float(self.height()) - 36.0
                caption_w = metrics.horizontalAdvance(txt)
                self._last_j14_badge_rect = QRectF(
                    caption_x - 2.0, caption_baseline - 9.0, caption_w + 4.0, 12.0
                )
                r = self._last_j14_badge_rect
                self._dynamic_label_rects.append((r.left(), r.top(), r.right(), r.bottom()))
                painter.setFont(_BADGE_FONT)
                self._draw_halo_text(
                    painter, txt, caption_x, caption_baseline, _BADGE_FONT,
                    opacity=0.60, halo_width=1.25,
                )
        # walking persons
        for person in getattr(snapshot, "walking_persons", ()) or ():
            s = self._w2s(person.wx, person.wy)
            r_px = max(2.6, 1.4 * scale)
            painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor("#f1f5f9"))
            painter.drawEllipse(s, r_px + 1.6, r_px + 1.6)
            painter.setBrush(QColor("#f8fafc")); painter.setPen(_pen("#0f172a", 1.0))
            painter.drawEllipse(s, r_px, r_px)
            painter.setBrush(Qt.BrushStyle.NoBrush)
        for veh in vehicles:
            if not veh.is_bus:
                self._paint_car(painter, veh, scale)
        for veh in vehicles:
            if veh.is_bus:
                self._paint_bus(painter, veh, scale)

    def _paint_car(self, painter: QPainter, veh: Any, scale: float) -> None:
        color = VIEWER_CAR_COLORS[sum(ord(c) for c in str(veh.veh_id)) % len(VIEWER_CAR_COLORS)]
        if scale < 1.15:
            len_m = max(float(veh.length_m), 14.0 / max(0.55, scale))
            half_w = max(0.5 * float(veh.width_m), 3.4 / max(0.55, scale))
        else:
            len_m, half_w = float(veh.length_m), 0.5 * float(veh.width_m)
        self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m, 0.0, -half_w, half_w,
                           color, "#1e293b", 1.0)
        self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m * 0.48, -len_m * 0.16,
                           -half_w * 0.72, half_w * 0.72, "#cbd5e1", "", 1.0)
        if scale >= 1.2:
            brake = "#ff2e2e" if getattr(veh, "speed_mps", 1.0) < 0.3 else "#991b1b"
            vl = float(self._env_palette.get("vehicle_light", 0.0))
            head_col = _lerp_hex("#6b6248", "#fff3c4", vl)
            for side in (-1.0, 1.0):
                n0, n1 = side * half_w * 0.32, side * half_w * 0.78
                self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m * 0.99, -len_m * 0.90,
                                   min(n0, n1), max(n0, n1), brake, "", 1.0)
                if vl > 0.0:
                    self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m * 0.10, 0.0,
                                       min(n0, n1), max(n0, n1), head_col, "", 1.0)

    def _paint_bus(self, painter: QPainter, veh: Any, scale: float) -> None:
        line_id = str(veh.veh_id)[:2]
        body_fill, roof_stripe, outline_col = BUS_LINE_STYLES.get(
            line_id, (VIEWER_PALETTE["bus_transit"], "#fbbf24", VIEWER_PALETTE["bus_outline"])
        )
        if scale < 1.2:
            len_m = max(float(veh.length_m), 30.0 / max(0.55, scale))
            half_w = max(0.5 * float(veh.width_m), 5.2 / max(0.55, scale))
        else:
            len_m, half_w = float(veh.length_m), 0.5 * float(veh.width_m)
        self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m, 0.0, -half_w, half_w,
                           body_fill, outline_col, 1.8)
        self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m * 0.86, -len_m * 0.24,
                           -half_w * 0.58, half_w * 0.58, roof_stripe, "", 1.0)
        self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m * 0.18, -len_m * 0.03,
                           -half_w * 0.80, half_w * 0.80, "#bae6fd", "#0f172a", 0.6)
        if scale >= 1.0:
            for s0, s1 in ((0.76, 0.64), (0.56, 0.44), (0.36, 0.26)):
                self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m * s0, -len_m * s1,
                                   -half_w * 0.36, half_w * 0.36, "#e0f2fe", "", 1.0)
            head_col = _lerp_hex("#fef08a", "#ffffff", float(self._env_palette.get("vehicle_light", 0.0)) * 0.65)
            for side in (-1.0, 1.0):
                n0, n1 = side * half_w * 0.36, side * half_w * 0.78
                self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m * 0.04, 0.0,
                                   min(n0, n1), max(n0, n1), head_col, "", 1.0)
                self._oriented_box(painter, veh.wx, veh.wy, veh.hx, veh.hy, -len_m, -len_m * 0.95,
                                   min(n0, n1), max(n0, n1), "#ef4444", "", 1.0)
        if self._show_labels:
            nx, ny = -veh.hy, veh.hx
            cx = veh.wx - veh.hx * (0.5 * len_m) + nx * (half_w + 6.0)
            cy = veh.wy - veh.hy * (0.5 * len_m) + ny * (half_w + 6.0)
            s = self._w2s(cx, cy)
            line = next((ln for ln in BUS_LINE_STYLES if str(veh.veh_id).startswith(f"{ln}_")), None)
            label = str(veh.veh_id) if self.camera.zoom >= 3.0 or line is None else line
            from PySide6.QtGui import QFontMetrics
            label_w = max(22.0, QFontMetrics(_LABEL_FONT).horizontalAdvance(label) + 8.0)
            lx, ly = self._place_dynamic_label(
                s.x(), s.y(), label_w + 4.0, 18.0,
                ((0, -13), (19, -7), (-19, -7), (0, 14), (19, 14), (-19, 14)),
            )
            painter.setBrush(QColor("#0f172a")); painter.setPen(_pen(body_fill, 1.4))
            painter.drawRect(QRectF(lx - label_w / 2, ly - 7, label_w, 14))
            painter.setPen(QColor(roof_stripe)); painter.setFont(_LABEL_FONT)
            painter.drawText(QPointF(lx - QFontMetrics(_LABEL_FONT).horizontalAdvance(label) / 2, ly + 2.5), label)
            painter.setBrush(Qt.BrushStyle.NoBrush)
