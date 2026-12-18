"""Transit Network Explorer (PySide6 port, Phase 2).

Preserves the approved Tkinter explorer behaviour: real lane-geometry
routes/stops from the shared loader, fit-to-bounds map (14 px padding),
click-to-select stops, route filtering via chips, collision-aware labels,
paired-stop render offsets, and the same side-panel hierarchy. No pan or
zoom in this phase (fit-only, as in the Tkinter original).
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ._bundle import load_source_module

_transit_data = load_source_module(
    "smartdistrict_transit_data", "platform_shell/transit_data.py"
)
_terminology = load_source_module(
    "smartdistrict_level5_terminology", "platform_shell/level5_terminology.py"
)
profile_display_label = _terminology.profile_display_label
ROUTE_COLORS = _transit_data.ROUTE_COLORS
_LABEL_CANDIDATES = _transit_data._LABEL_CANDIDATES
_PAIR_OFFSETS = _transit_data._PAIR_OFFSETS
_ROUTE_DIM = _transit_data._ROUTE_DIM
_UNDERLAY_COLOR = _transit_data._UNDERLAY_COLOR
_seg_dist = _transit_data._seg_dist
load_transit_data = _transit_data.load_transit_data
station_display_name = _transit_data.station_display_name

_transit_data._ensure_viewer_path()
from network_profiles import NETWORK_PROFILES  # noqa: E402

_PAD = 14.0
_LABEL_FONT = QFont("Segoe UI", 10, QFont.Weight.Bold)
_SMALL_FONT = QFont("Segoe UI", 9)


class TransitMapWidget(QWidget):
    """Fit-to-bounds transit map: underlay + routes + stops + labels."""

    stop_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(420, 320)
        self._data: dict[str, Any] | None = None
        self._selected_line: str | None = None
        self._selected_stop: str | None = None
        self._scale = 1.0
        self._off_x = 0.0
        self._off_y = 0.0
        self._bounds = (0.0, 1.0, 0.0, 1.0)
        self._stop_screen_pos: dict[str, tuple[float, float]] = {}
        self._label_rects: list[tuple[str, QRectF]] = []
        self._underlay_cache: QPixmap | None = None
        self._underlay_cache_key: tuple | None = None

    # ── data / transform ──────────────────────────────────────────────────
    def set_data(self, data: dict[str, Any]) -> None:
        self._data = data
        self._bounds = tuple(float(v) for v in data["bounds"])  # type: ignore[assignment]
        self._underlay_cache = None
        self._recompute_transform()
        self.update()

    def compute_transform(self, width: float, height: float, bounds: tuple[float, float, float, float]) -> tuple[float, float, float]:
        """(scale, off_x, off_y) fitting bounds with padding on every side."""
        min_x, max_x, min_y, max_y = bounds
        span_x = max(1.0, max_x - min_x)
        span_y = max(1.0, max_y - min_y)
        scale = min((width - 2 * _PAD) / span_x, (height - 2 * _PAD) / span_y)
        off_x = _PAD + ((width - 2 * _PAD) - span_x * scale) / 2
        off_y = _PAD + ((height - 2 * _PAD) - span_y * scale) / 2
        return scale, off_x, off_y

    def _recompute_transform(self) -> None:
        if self.width() > 0 and self.height() > 0:
            self._scale, self._off_x, self._off_y = self.compute_transform(
                float(self.width()), float(self.height()), self._bounds
            )

    def world_to_screen(self, wx: float, wy: float) -> tuple[float, float]:
        min_x, _max_x, _min_y, max_y = self._bounds
        return (self._off_x + (wx - min_x) * self._scale,
                self._off_y + (max_y - wy) * self._scale)

    def screen_to_world(self, sx: float, sy: float) -> tuple[float, float]:
        min_x, _max_x, _min_y, max_y = self._bounds
        return (min_x + (sx - self._off_x) / self._scale,
                max_y - (sy - self._off_y) / self._scale)

    def set_selected_line(self, line: str | None) -> None:
        self._selected_line = line
        self.update()

    def set_selected_stop(self, stop_id: str | None) -> None:
        self._selected_stop = stop_id
        self.update()

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._underlay_cache = None
        self._recompute_transform()
        self.update()

    # ── painting ───────────────────────────────────────────────────────────
    def _underlay_pixmap(self) -> QPixmap | None:
        if self._data is None or self.width() <= 0 or self.height() <= 0:
            return None
        key = (self.width(), self.height(), self._bounds, id(self._data))
        if self._underlay_cache is not None and self._underlay_cache_key == key:
            return self._underlay_cache
        pix = QPixmap(self.width(), self.height())
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(QColor(_UNDERLAY_COLOR))
        pen.setWidth(2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        for pts in self._data["underlay"]:
            if len(pts) < 2:
                continue
            from PySide6.QtGui import QPainterPath

            path = QPainterPath()
            sx, sy = self.world_to_screen(pts[0][0], pts[0][1])
            path.moveTo(sx, sy)
            for wx, wy in pts[1:]:
                sx, sy = self.world_to_screen(wx, wy)
                path.lineTo(sx, sy)
            painter.drawPath(path)
        painter.end()
        self._underlay_cache = pix
        self._underlay_cache_key = key
        return pix

    def paintEvent(self, event: Any) -> None:  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        if self._data is None:
            return
        self._recompute_transform()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#202A34"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pix = self._underlay_pixmap()
        if pix is not None:
            painter.drawPixmap(0, 0, pix)
        stops: dict[str, Any] = self._data["stops"]
        painter.setFont(_LABEL_FONT)

        from PySide6.QtGui import QPainterPath

        flat_by_line: dict[str, list[tuple[float, float]]] = {}
        for route in self._data["routes"]:
            line = route["line"]
            selected = self._selected_line is None or self._selected_line == line
            color = ROUTE_COLORS.get(line, "#37B69D") if selected else _ROUTE_DIM.get(line, "#8B98A5")
            pen = QPen(QColor(color))
            pen.setWidth(6 if selected else 4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            flat_all: list[tuple[float, float]] = []
            for edge_pts in route["edge_polylines"]:
                if len(edge_pts) < 2:
                    continue
                path = QPainterPath()
                sx, sy = self.world_to_screen(edge_pts[0][0], edge_pts[0][1])
                path.moveTo(sx, sy)
                flat_all.append((sx, sy))
                for wx, wy in edge_pts[1:]:
                    sx, sy = self.world_to_screen(wx, wy)
                    path.lineTo(sx, sy)
                    if flat_all[-1] != (sx, sy):
                        flat_all.append((sx, sy))
                painter.drawPath(path)
            flat_by_line[line] = flat_all
            self._draw_arrows(painter, flat_all, route["stops"], color)

        # Stop markers (paired stops offset for readability; data unchanged)
        self._stop_screen_pos = {}
        for sid, stop in stops.items():
            sx, sy = self.world_to_screen(float(stop["wx"]), float(stop["wy"]))
            ox, oy = _PAIR_OFFSETS.get(sid, (0.0, 0.0))
            self._stop_screen_pos[sid] = (sx + ox, sy + oy)
        interchanges = set(self._data["interchanges"])
        for sid, (sx, sy) in self._stop_screen_pos.items():
            stop = stops[sid]
            first_line = (stop.get("lines") or [""])[0]
            if sid in interchanges:
                painter.setBrush(QColor("#F4F6F8"))
                painter.setPen(QPen(QColor("#10171D"), 2))
                painter.drawEllipse(QPointF(sx, sy), 8.0, 8.0)
                painter.setBrush(QColor("#10171D"))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(sx, sy), 3.5, 3.5)
            else:
                painter.setBrush(QColor(ROUTE_COLORS.get(first_line, "#37B69D")))
                painter.setPen(QPen(QColor("#10171D"), 2))
                painter.drawEllipse(QPointF(sx, sy), 5.5, 5.5)
            if sid == self._selected_stop:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#F4F6F8"), 1, Qt.PenStyle.DashLine))
                painter.drawEllipse(QPointF(sx, sy), 13.0, 13.0)
        self._draw_labels(painter, flat_by_line)
        painter.end()

    def _draw_arrows(self, painter: QPainter, flat_pts, stop_ids, color: str) -> None:
        if len(flat_pts) < 3:
            return
        stops = (self._data or {}).get("stops") or {}
        stops_xy = []
        for sid in stop_ids:
            st = stops.get(sid)
            if st:
                ox, oy = _PAIR_OFFSETS.get(sid, (0.0, 0.0))
                sx, sy = self.world_to_screen(float(st["wx"]), float(st["wy"]))
                stops_xy.append((sx + ox, sy + oy))
        cum = [0.0]
        for i in range(1, len(flat_pts)):
            cum.append(cum[-1] + math.hypot(flat_pts[i][0] - flat_pts[i-1][0], flat_pts[i][1] - flat_pts[i-1][1]))
        total = cum[-1]
        if total <= 0:
            return
        painter.setBrush(QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        for frac in (0.33, 0.66):
            placed = None
            for shift in (0.0, 0.03, -0.03, 0.06, -0.06, 0.09, -0.09, 0.12, -0.12):
                target = (frac + shift) * total
                idx = next((i for i in range(1, len(cum)) if cum[i] >= target), len(cum) - 1)
                if idx <= 0 or idx >= len(flat_pts):
                    continue
                seg_len = cum[idx] - cum[idx-1]
                if seg_len < 28:
                    continue
                t = (target - cum[idx-1]) / seg_len if seg_len else 0.0
                ax = flat_pts[idx-1][0] + t * (flat_pts[idx][0] - flat_pts[idx-1][0])
                ay = flat_pts[idx-1][1] + t * (flat_pts[idx][1] - flat_pts[idx-1][1])
                if any(math.hypot(sx-ax, sy-ay) < 34 for sx, sy in stops_xy):
                    continue
                ang = math.degrees(math.atan2(flat_pts[idx][1]-flat_pts[idx-1][1], flat_pts[idx][0]-flat_pts[idx-1][0]))
                placed = (ax, ay, ang)
                break
            if placed:
                ax, ay, ang = placed
                rad = math.radians(ang)
                from PySide6.QtGui import QPolygonF

                tip = QPointF(ax + 8*math.cos(rad), ay + 8*math.sin(rad))
                left = QPointF(ax - 6*math.cos(rad) - 5*math.sin(rad), ay - 6*math.sin(rad) + 5*math.cos(rad))
                right = QPointF(ax - 6*math.cos(rad) + 5*math.sin(rad), ay - 6*math.sin(rad) - 5*math.cos(rad))
                painter.drawPolygon(QPolygonF([tip, left, right]))

    def _draw_labels(self, painter: QPainter, flat_by_line: dict[str, list[tuple[float, float]]]) -> None:
        stops: dict[str, Any] = (self._data or {}).get("stops") or {}
        fm = QFontMetrics(_LABEL_FONT)
        segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for pts in flat_by_line.values():
            segments.extend(zip(pts, pts[1:]))
        placed: list[QRectF] = []
        self._label_rects = []
        self._label_texts: list[tuple[str, str]] = []
        for sid in sorted(stops):
            sx, sy = self._stop_screen_pos.get(sid, (0.0, 0.0))
            selected = sid == self._selected_stop
            label_text = station_display_name(sid, stops[sid].get("name"))
            text_w = fm.horizontalAdvance(label_text) + 8
            text_h = 16.0

            def _rect_for(lx: float, ly: float, anchor_e: bool) -> QRectF:
                x0 = lx - text_w if anchor_e else lx
                return QRectF(x0, ly - text_h/2, text_w, text_h)

            chosen = None
            for dx, dy in _LABEL_CANDIDATES:
                lx, ly = sx + dx, sy + dy
                rect = _rect_for(lx, ly, dx < 0)
                cx, cy = rect.center().x(), rect.center().y()
                hit_stop = any(rect.intersects(QRectF(ox-6, oy-6, 12, 12)) for ox, oy in self._stop_screen_pos.values())
                hit_label = any(rect.adjusted(-3, -3, 3, 3).intersects(r) for r in placed)
                hit_line = any(_seg_dist(cx, cy, a[0], a[1], b[0], b[1]) < 9 for a, b in segments)
                if not hit_stop and not hit_label and not hit_line:
                    chosen = (lx, ly, dx < 0, rect)
                    break
            if chosen is None:
                lx, ly = sx + _LABEL_CANDIDATES[0][0], sy + _LABEL_CANDIDATES[0][1]
                chosen = (lx, ly, False, _rect_for(lx, ly, False))
            lx, ly, anchor_e, rect = chosen
            placed.append(rect)
            self._label_rects.append((sid, QRectF(rect)))
            painter.setPen(QPen(QColor("#F4F6F8" if selected else "#A4AFBA")))
            painter.setFont(_LABEL_FONT if selected else QFont("Segoe UI", 10, QFont.Weight.Bold))
            align = Qt.AlignmentFlag.AlignRight if anchor_e else Qt.AlignmentFlag.AlignLeft
            painter.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, label_text)
            self._label_texts.append((sid, label_text))

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802 (Qt naming)
        super().mousePressEvent(event)
        pos = event.position()
        best: str | None = None
        best_d = 14.0
        for sid, (sx, sy) in self._stop_screen_pos.items():
            d = math.hypot(sx - float(pos.x()), sy - float(pos.y()))
            if d < best_d:
                best, best_d = sid, d
        if best:
            self.stop_selected.emit(best)


class TransitNetworkPageQt(QWidget):
    """Transit Network Explorer page (Qt port of the Tkinter explorer)."""

    show_in_live_view = Signal(str)  # stop_id (Stage 5 live-viewer focus)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data: dict[str, Any] | None = None
        self._profile_id = "j2_accepted_v5"
        self._selected_line: str | None = None
        self._selected_stop: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("Transit Network Explorer")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        hint = QLabel("Bus network preview · no simulation running")
        hint.setObjectName("CaptionText")
        header.addWidget(hint)
        header.addStretch(1)
        header.addWidget(QLabel("Profile:"))
        self._profile_ids = list(NETWORK_PROFILES.keys())
        self._profile_combo = QComboBox()
        self._profile_combo.addItems([profile_display_label(pid) for pid in self._profile_ids])
        self._profile_combo.setCurrentIndex(self._profile_ids.index(self._profile_id))
        self._profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        header.addWidget(self._profile_combo)
        root.addLayout(header)

        split = QHBoxLayout()
        split.setSpacing(14)

        left = QVBoxLayout()
        chips = QHBoxLayout()
        self._chip_group = QButtonGroup(self)
        self._chip_group.setExclusive(True)
        self._chip_buttons: dict[str, QPushButton] = {}
        for key, label in (("", "All lines"), ("B1", "B1"), ("B2", "B2"), ("B3", "B3")):
            btn = QPushButton(label)
            btn.setObjectName("SecondaryButton")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, k=key: self.select_line(k or None))
            self._chip_group.addButton(btn)
            self._chip_buttons[key] = btn
            chips.addWidget(btn)
        self._chip_buttons[""].setChecked(True)
        chips.addStretch(1)
        legend = QLabel("◉ interchange (5)")
        legend.setObjectName("CaptionText")
        chips.addWidget(legend)
        left.addLayout(chips)

        self.map_widget = TransitMapWidget()
        self.map_widget.stop_selected.connect(self.select_stop)
        left.addWidget(self.map_widget, stretch=1)
        caption = QLabel("Geographic layout from the active network profile · loop arrows show direction of travel")
        caption.setObjectName("CaptionText")
        left.addWidget(caption)
        split.addLayout(left, stretch=1)

        panel_scroll = QScrollArea()
        panel_scroll.setWidgetResizable(True)
        panel_scroll.setFixedWidth(324)
        panel_scroll.setFrameShape(QFrame.Shape.NoFrame)
        panel_scroll.setStyleSheet("background: #202A34;")
        self._panel_body = QWidget()
        self._panel_body.setStyleSheet("background: #202A34;")
        self._panel_layout = QVBoxLayout(self._panel_body)
        self._panel_layout.setContentsMargins(14, 12, 14, 12)
        self._panel_layout.setSpacing(4)
        panel_scroll.setWidget(self._panel_body)
        split.addWidget(panel_scroll)

        root.addLayout(split, stretch=1)
        self._load_profile(self._profile_id)

    # ── data / selection ───────────────────────────────────────────────────
    def _load_profile(self, profile_id: str) -> None:
        self._profile_id = profile_id
        self._data = load_transit_data(profile_id)
        self._selected_line = None
        self._selected_stop = None
        self.map_widget.set_data(self._data)
        self._refresh_chips()
        self._refresh_panel()

    def _on_profile_changed(self, index: int) -> None:
        if 0 <= index < len(self._profile_ids):
            self._load_profile(self._profile_ids[index])

    def _routes(self) -> list[dict[str, Any]]:
        return list((self._data or {}).get("routes") or [])

    def _route(self, line: str) -> dict[str, Any] | None:
        return next((r for r in self._routes() if r["line"] == line), None)

    def select_line(self, line: str | None) -> None:
        self._selected_line = line
        if line is not None:
            route = self._route(line)
            if route is not None and self._selected_stop not in route["stops"]:
                self._selected_stop = None
        self._refresh_chips()
        self._refresh_panel()
        self.map_widget.set_selected_line(line)
        self.map_widget.set_selected_stop(self._selected_stop)

    def select_stop(self, stop_id: str | None) -> None:
        self._selected_stop = stop_id
        if stop_id and self._selected_line:
            route = self._route(self._selected_line)
            if route is not None and stop_id not in route["stops"]:
                self._selected_line = None
        self._refresh_chips()
        self._refresh_panel()
        self.map_widget.set_selected_line(self._selected_line)
        self.map_widget.set_selected_stop(self._selected_stop)

    def _refresh_chips(self) -> None:
        for key, btn in getattr(self, "_chip_buttons", {}).items():
            btn.setChecked((key or None) == self._selected_line)

    # ── panel ──────────────────────────────────────────────────────────────
    def _clear_panel(self) -> None:
        while self._panel_layout.count() > 0:
            item = self._panel_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _add_label(self, text: str, *, bold: bool = False, size: int = 13, muted: bool = False) -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        lbl.setStyleSheet(f"font-size: {size}px;" + (" font-weight: 700;" if bold else ""))
        if muted:
            lbl.setObjectName("CaptionText")
        self._panel_layout.addWidget(lbl)
        return lbl

    def _refresh_panel(self) -> None:
        self._clear_panel()
        data = self._data or {}
        routes = self._routes()
        stops: dict[str, Any] = data.get("stops") or {}

        line = self._selected_line
        route = self._route(line) if line else None
        if route is None:
            self._add_label("All three bus lines", bold=True, size=17)
            self._add_label("Select a line above, or click a route / stop on the map.")
            for r in routes:
                self._add_label(
                    f"{r['line']} — {r['kind']} · {len(r['buses'])} buses · {len(r['stops'])} stops",
                    size=12,
                )
        else:
            self._add_label(f"Line {route['line']} — {route['kind']}", bold=True, size=17)
            buses_txt = " · ".join(f"{b['id']} @ {b['depart_s']:,.0f} s" for b in route["buses"]) or "—"
            self._add_label(f"{len(route['buses'])} buses · configured departures {buses_txt}", size=12)
            self._add_label("Configured departures — configuration data, not a timetable.", size=10, muted=True)
            for idx, sid in enumerate(route["stops"], start=1):
                stop = stops.get(sid, {})
                others = [ln for ln in stop.get("lines", []) if ln != route["line"]]
                suffix = f"   ⇄ {'/'.join(others)}" if others else ""
                row = QPushButton(
                    f"{idx}. {station_display_name(sid, stop.get('name'))}{suffix}"
                )
                row.setObjectName("SecondaryButton")
                row.setStyleSheet("text-align: left;")
                row.clicked.connect(lambda _checked=False, s=sid: self.select_stop(s))
                self._panel_layout.addWidget(row)

        self._add_label("INTERCHANGE STATIONS (5)", bold=True, size=11, muted=True)
        for sid in data.get("interchanges") or []:
            stop = stops.get(sid, {})
            lines_txt = " ⇄ ".join(stop.get("lines") or [])
            row = QPushButton(
                f"{station_display_name(sid, stop.get('name'))} — {lines_txt}"
            )
            row.setObjectName("SecondaryButton")
            row.setStyleSheet("text-align: left;")
            row.clicked.connect(lambda _checked=False, s=sid: self.select_stop(s))
            self._panel_layout.addWidget(row)

        station = stops.get(self._selected_stop or "")
        if station:
            self._add_label("SELECTED STATION", bold=True, size=11, muted=True)
            self._add_label(
                f"{station_display_name(station['id'], station.get('name'))}",
                bold=True, size=16,
            )
            seq_bits = []
            for ln in station.get("lines") or []:
                r = self._route(ln)
                if r and station["id"] in r["stops"]:
                    seq_bits.append(f"Stop {r['stops'].index(station['id']) + 1} of {len(r['stops'])} on {ln}")
            self._add_label(
                "Location: on a district network road, between two junctions\n"
                f"Served by bus lines: {', '.join(station.get('lines') or [])}"
                + (f" · {' · '.join(seq_bits)}" if seq_bits else ""),
                size=12,
            )
            live_btn = QPushButton("Show in Live View")
            live_btn.setObjectName("SecondaryButton")
            live_btn.clicked.connect(lambda _checked=False, s=station["id"]: self.show_in_live_view.emit(s))
            self._panel_layout.addWidget(live_btn)
        self._panel_layout.addStretch(1)
