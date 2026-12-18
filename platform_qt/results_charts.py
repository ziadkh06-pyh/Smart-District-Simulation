"""QPainter chart widgets for the Qt Results Dashboard (Phase 3).

Every widget consumes an already-prepared data model (rows/bars/series
built by the page from the shared ``run_results`` view-model). Painting
code performs only geometry scaling — no KPI, histogram-bin, or
aggregation calculations happen inside ``paintEvent``.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme

_LABEL_FONT = QFont(theme.FONT_FAMILY, 10, QFont.Weight.Bold)
_TICK_FONT = QFont(theme.FONT_FAMILY, 9)
_TITLE_FONT = QFont(theme.FONT_FAMILY, 9)


def _pen(color: str, width: float = 1.0) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    return pen


class _BaseChart(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(320)


class HBarChart(_BaseChart):
    """Horizontal bars: rows are (label, value, display, colour|None)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[tuple[str, float, str, str | None]] = []
        self._x_title = ""
        self._hide_axis = False
        self._default_color = theme.ACCENT

    def set_data(self, rows: Sequence[tuple[str, float, str, str | None]], *, x_title: str = "", hide_axis: bool = False, default_color: str | None = None) -> None:
        self._rows = [(str(l), float(v), str(d), c) for l, v, d, c in rows]
        self._x_title = x_title
        self._hide_axis = hide_axis
        if default_color:
            self._default_color = default_color
        rows_h = 40 if hide_axis else 34
        self.setFixedHeight(max(50, 30 + len(self._rows) * rows_h) if not hide_axis else 16 + len(self._rows) * rows_h)
        self.update()

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        super().paintEvent(event)
        if not self._rows:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        p.setFont(_LABEL_FONT)
        fm = p.fontMetrics()
        label_w = min(200, max(90, max(fm.horizontalAdvance(r[0]) for r in self._rows) + 16))
        left, right, top, bottom = label_w, self.width() - 230 if not self._hide_axis else self.width() - 200, 14, self.height() - (36 if not self._hide_axis else 14)
        if self._hide_axis:
            right = self.width() - 210
        max_v = max(r[1] for r in self._rows) or 1.0
        if not self._hide_axis:
            p.setFont(_TICK_FONT)
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                gx = left + frac * (right - left)
                p.setPen(_pen(theme.BORDER_SUBTLE))
                p.drawLine(int(gx), top, int(gx), bottom)
                p.setPen(QColor(theme.INK_MUTED))
                p.drawText(int(gx), bottom + 14, f"{max_v * frac:.0f}")
            if self._x_title.strip():
                p.drawText(int((left + right) / 2), self.height() - 4, self._x_title)
            p.setFont(_LABEL_FONT)
        step = (bottom - top) / max(1, len(self._rows))
        bar_h = min(22 if self._hide_axis else 18, max(8, int(step * 0.62 if self._hide_axis else step * 0.58)))
        for i, (label, value, display, color) in enumerate(self._rows):
            y0 = top + i * step + (step - bar_h) / 2
            p.setPen(QColor(theme.INK))
            p.drawText(8, int(y0 + bar_h / 2 + fm.ascent() / 2), label)
            bw = (right - left) * (value / max_v) if max_v > 0 else 0.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color or self._default_color))
            radius = min(5.0, bar_h / 2.0, bw / 2.0) if bw > 0 else 0.0
            if radius > 0:
                p.drawRoundedRect(int(left), int(y0), int(bw), int(bar_h), radius, radius)
            else:
                p.drawRect(int(left), int(y0), int(bw), int(bar_h))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QColor(theme.INK))
            p.drawText(int(left + bw + 9), int(y0 + bar_h / 2 + fm.ascent() / 2), display)
        p.end()


class ColumnHistogram(_BaseChart):
    """Vertical columns: bars are (x_label, count, top_label)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bars: list[tuple[str, int, str]] = []
        self._x_title = ""
        self._y_title = ""
        self._color = theme.ACCENT
        self.setFixedHeight(230)

    def set_data(self, bars: Sequence[tuple[str, int, str]], *, x_title: str, y_title: str, color: str) -> None:
        self._bars = [(str(l), int(c), str(t)) for l, c, t in bars]
        self._x_title, self._y_title, self._color = x_title, y_title, color
        self.update()

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        super().paintEvent(event)
        if not self._bars or self.width() < 320:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        max_c = max(b[1] for b in self._bars) or 1
        left, right, top, bottom = 52, self.width() - 16, 34, self.height() - 52
        p.setFont(_TICK_FONT)
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            gy = bottom - frac * (bottom - top)
            p.setPen(_pen(theme.BORDER_SUBTLE))
            p.drawLine(left, int(gy), right, int(gy))
            p.setPen(QColor(theme.INK_MUTED))
            p.drawText(left - 30, int(gy + 4), f"{max_c * frac:.0f}")
        p.setPen(_pen(theme.BORDER_STRONG))
        p.drawLine(left, bottom, right, bottom)
        p.drawLine(left, top, left, bottom)
        slot = (right - left) / len(self._bars)
        bar_w = min(90.0, slot * 0.62)
        p.setFont(_LABEL_FONT)
        for i, (label, count, top_label) in enumerate(self._bars):
            cx = left + slot * i + slot / 2
            bh = (bottom - top) * (count / max_c) if max_c > 0 else 0.0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self._color))
            radius = min(4.0, bar_w / 2.0, bh / 2.0) if bh > 0 else 0.0
            if radius > 0:
                p.drawRoundedRect(int(cx - bar_w / 2), int(bottom - bh), int(bar_w), int(bh), radius, radius)
            else:
                p.drawRect(int(cx - bar_w / 2), int(bottom - bh), int(bar_w), int(bh))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QColor(theme.INK))
            p.drawText(int(cx - p.fontMetrics().horizontalAdvance(top_label) / 2), int(bottom - bh - 8), top_label)
            p.setFont(_TICK_FONT)
            p.drawText(int(cx - p.fontMetrics().horizontalAdvance(label) / 2), bottom + 14, label)
            p.setFont(_LABEL_FONT)
        p.setFont(_TITLE_FONT)
        p.setPen(QColor(theme.INK_SECONDARY))
        p.drawText(int((left + right) / 2 - p.fontMetrics().horizontalAdvance(self._x_title) / 2), self.height() - 6, self._x_title)
        if self._y_title:
            p.save()
            p.translate(12, int((top + bottom) / 2))
            p.rotate(-90)
            p.drawText(int(-p.fontMetrics().horizontalAdvance(self._y_title) / 2), 4, self._y_title)
            p.restore()
        p.end()


class StackedBarChart(_BaseChart):
    """Journey-breakdown stacked bar with legend (segments pre-computed)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._segments: list[tuple[str, float, str, int]] = []
        self.setFixedHeight(120)

    def set_data(self, segments: Sequence[tuple[str, float, str, int]]) -> None:
        self._segments = [(str(l), float(v), str(c), int(pct)) for l, v, c, pct in segments]
        self.update()

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        super().paintEvent(event)
        if not self._segments or self.width() < 320:
            return
        total = sum(v for _l, v, _c, _p in self._segments)
        if total <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        x0, x1, y0, bar_h, gap = 24, self.width() - 24, 18, 44, 2
        avail = (x1 - x0) - gap * (len(self._segments) - 1)
        cum = 0.0
        p.setFont(QFont(theme.FONT_FAMILY, 12, QFont.Weight.Bold))
        for idx, (_label, value, color, pct) in enumerate(self._segments):
            start = x0 + (cum / total) * avail + idx * gap
            cum += value
            end = x0 + (cum / total) * avail + idx * gap
            if idx == len(self._segments) - 1:
                end = x1
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawRect(int(start), y0, int(end - start), bar_h)
            if end - start >= 70:
                p.setPen(QColor(theme.ACCENT_FG if color in (theme.AMBER, theme.ACCENT, theme.AMBER_TEXT) else theme.INK))
                txt = f"{pct}%"
                p.drawText(int((start + end) / 2 - p.fontMetrics().horizontalAdvance(txt) / 2), y0 + bar_h // 2 + 5, txt)
        p.setFont(_TICK_FONT)
        lx, legend_y = x0, 84
        for label, value, color, pct in self._segments:
            text = f"{label}  {value / 60.0:.1f} min  ·  {pct}%"
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawRect(lx, legend_y, 10, 10)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QColor(theme.INK))
            p.drawText(lx + 16, legend_y + 9, text)
            lx += 16 + p.fontMetrics().horizontalAdvance(text) + 28
        p.end()


class SeriesChart(_BaseChart):
    """Line chart: series_list is [(points[(t, v), …], colour, label), …]."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._series: list[tuple[list[tuple[float, float]], str, str]] = []
        self._y_title = ""
        self._line_width = 2
        self.setFixedHeight(190)

    def set_data(self, series_list: Sequence[tuple[Sequence[tuple[float, float]], str, str]], *, y_title: str = "", line_width: int = 2) -> None:
        self._series = [([(float(t), float(v)) for t, v in pts], str(c), str(l)) for pts, c, l in series_list]
        self._y_title, self._line_width = y_title, line_width
        self.update()

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        super().paintEvent(event)
        points_all = [pt for pts, _c, _l in self._series for pt in pts]
        if len(points_all) < 2 or self.width() < 260 or self.height() < 90:
            return
        xs = [pt[0] for pt in points_all]
        y_max = max((pt[1] for pt in points_all), default=0.0) or 1.0
        x0, x1 = min(xs), max(xs)
        left, right, top, bottom = 48, self.width() - 14, 26, self.height() - 42
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        p.setFont(_TICK_FONT)
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            gy = bottom - frac * (bottom - top)
            p.setPen(_pen(theme.BORDER_SUBTLE))
            p.drawLine(left, int(gy), right, int(gy))
            p.setPen(QColor(theme.INK_MUTED))
            p.drawText(left - 30, int(gy + 4), f"{y_max * frac:.0f}")
        p.setPen(_pen(theme.BORDER_STRONG))
        p.drawLine(left, bottom, right, bottom)
        p.drawLine(left, top, left, bottom)
        for pts, color, _label in self._series:
            if len(pts) < 2:
                continue
            line_pen = _pen(color, self._line_width)
            line_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            line_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(line_pen)
            prev = None
            for x, y in pts:
                px = left + (x - x0) / (x1 - x0) * (right - left) if x1 > x0 else left
                py = bottom - (y / y_max) * (bottom - top)
                if prev is not None:
                    p.drawLine(int(prev[0]), int(prev[1]), int(px), int(py))
                prev = (px, py)
        # Legend (top-right on elevated background)
        legend_w, legend_x = 150, right - 150
        p.setBrush(QColor(theme.SURFACE_ELEVATED))
        p.setPen(_pen(theme.BORDER))
        p.drawRect(legend_x, 6, legend_w, 6 + 20 * len(self._series) + 4)
        p.setBrush(Qt.BrushStyle.NoBrush)
        ly = 16
        p.setFont(_TICK_FONT)
        for _pts, color, label in self._series:
            p.setPen(_pen(color, 3))
            p.drawLine(legend_x + 8, ly, legend_x + 26, ly)
            p.setPen(QColor(theme.INK))
            p.drawText(legend_x + 32, ly + 4, label)
            ly += 20
        for frac in (0.0, 0.5, 1.0):
            px = left + frac * (right - left)
            p.setPen(QColor(theme.INK_MUTED))
            p.drawText(int(px - 10), bottom + 14, f"{x0 + frac * (x1 - x0):.0f}")
        p.setPen(QColor(theme.INK_SECONDARY))
        txt = "Simulation time (s)"
        p.drawText(int((left + right) / 2 - p.fontMetrics().horizontalAdvance(txt) / 2), self.height() - 6, txt)
        if self._y_title:
            p.save()
            p.translate(12, int((top + bottom) / 2))
            p.rotate(-90)
            p.drawText(int(-p.fontMetrics().horizontalAdvance(self._y_title) / 2), 4, self._y_title)
            p.restore()
        p.end()
