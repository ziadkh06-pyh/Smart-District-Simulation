"""Level-distinct, dark-CAD static network previews for UI B (Phase 2).

Draws static road geometry only. Never constructs a simulation engine, live
visualization app, vehicle, or playback timer.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
import tkinter as tk

try:
    from PIL import Image, ImageTk
except ImportError:  # pragma: no cover - optional fallback
    Image = None  # type: ignore[assignment]
    ImageTk = None  # type: ignore[assignment]

from .design_system import FONTS, MAP_ROUTE_COLORS, PALETTE


ROOT = Path(__file__).resolve().parents[1]
PROFILE_DIR = ROOT / "data" / "assumption_profile"
DISTRICT_NETWORK_IMAGE = (
    ROOT
    / "smart_district_sumo"
    / "v5_adaptive_signals"
    / "v5_2d_viewer"
    / "smart_district_2d_network.png"
)

LAND = PALETTE["map_ground"]
GRID = PALETTE["map_grid"]
ROAD = PALETTE["map_road"]
ROAD_EDGE = PALETTE["map_road_edge"]
LANE = PALETTE["map_lane"]
MEDIAN = PALETTE["map_median"]
STOP = PALETTE["map_stop"]
SIGNAL = PALETTE["map_signal"]
ROUTE_COLORS = MAP_ROUTE_COLORS

CORRIDOR_BADGES: dict[str, str] = {
    "straight": "STRAIGHT CORRIDOR  ·  10.0 KM  ·  20 STOPS",
    "l_shaped": "90° CURVED CORRIDOR  ·  10.0 KM  ·  20 STOPS",
    "t_junction": "T-JUNCTION CORRIDOR  ·  SIDE ROAD + 4 SIGNALS",
}


@lru_cache(maxsize=1)
def _route_data() -> dict:
    return json.loads((PROFILE_DIR / "route_data.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _load_cropped_district_pil():
    """Load and trim viewer chrome from the static Level 5 reference PNG."""
    if Image is None or not DISTRICT_NETWORK_IMAGE.is_file():
        return None
    img = Image.open(DISTRICT_NETWORK_IMAGE)
    w, h = img.size
    left = int(round(w * 0.012))
    right = int(round(w * 0.988))
    top = int(round(h * 0.125))
    bottom = int(round(h * 0.945))
    return img.crop((left, top, right, bottom)).convert("RGB")


class StaticNetworkPreview(tk.Canvas):
    """Canvas preview of existing road geometry, with no dynamic traffic state."""

    def __init__(
        self,
        master: tk.Misc,
        level_id: str,
        *,
        width: int = 300,
        height: int = 150,
        district_scale: int = 2,
        show_badge: bool = True,
    ) -> None:
        super().__init__(
            master,
            width=width,
            height=height,
            background=LAND,
            highlightthickness=1,
            highlightbackground=PALETTE["border"],
            borderwidth=0,
        )
        self.level_id = level_id
        self._model = None
        self._district_image = None
        self._district_image_size: tuple[int, int] | None = None
        self._district_scale = max(1, int(district_scale))
        self._show_badge = show_badge
        self._draw_pending = False
        self._init_level_source(level_id)
        self.bind("<Configure>", self._schedule_draw, add="+")
        self.after_idle(self.redraw)

    def _init_level_source(self, level_id: str) -> None:
        self.level_id = level_id
        self._model = None
        self._district_image = None
        self._district_image_size = None
        if level_id in ("straight", "l_shaped", "t_junction"):
            from visualization.urban_model import UrbanCorridorModel

            self._model = UrbanCorridorModel(_route_data(), layout_mode=level_id)
        elif level_id == "x_junction":
            from visualization.level4_network import LEVEL4_ROUTES, LEVEL4_STOPS

            self._level4_routes = LEVEL4_ROUTES
            self._level4_stops = LEVEL4_STOPS
        elif level_id == "level5":
            if Image is None and DISTRICT_NETWORK_IMAGE.is_file():
                try:
                    image = tk.PhotoImage(master=self, file=str(DISTRICT_NETWORK_IMAGE))
                    self._district_image = image.subsample(self._district_scale, self._district_scale)
                except tk.TclError:
                    self._district_image = None
        else:
            raise ValueError(f"Unknown static preview level: {level_id!r}")

    def set_level(self, level_id: str) -> None:
        """Switch the static geometry source without instantiating any engine."""
        if level_id == self.level_id:
            return
        self._init_level_source(level_id)
        self.redraw()

    def _schedule_draw(self, _event: tk.Event | None = None) -> None:
        if not self._draw_pending:
            self._draw_pending = True
            self.after_idle(self.redraw)

    def redraw(self) -> None:
        self._draw_pending = False
        self.delete("all")
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height())
        if width <= 1:
            width = int(self.cget("width"))
        if height <= 1:
            height = int(self.cget("height"))
        self._draw_grid(width, height)
        if self.level_id == "level5":
            self._draw_district_reference(width, height)
        elif self.level_id == "x_junction":
            self._draw_x_junction(width, height)
        else:
            self._draw_corridor(width, height)

    def _draw_grid(self, width: int, height: int) -> None:
        step = 28
        for x in range(step, width, step):
            self.create_line(x, 0, x, height, fill=GRID, width=1, tags="static-grid")
        for y in range(step, height, step):
            self.create_line(0, y, width, y, fill=GRID, width=1, tags="static-grid")

    def _draw_badge(self, text: str, *, anchor_bottom: bool = False, height: int = 150) -> None:
        if not self._show_badge:
            return
        x0 = 10
        y0 = height - 28 if anchor_bottom else 10
        pad_x = 8
        pad_y = 3
        text_id = self.create_text(
            x0 + pad_x,
            y0 + pad_y,
            text=text,
            anchor="nw",
            fill=PALETTE["map_label_fg"],
            font=FONTS["mono_sm"],
            tags="static-label",
        )
        bbox = self.bbox(text_id)
        if bbox is None:
            return
        tx0, ty0, tx1, ty1 = bbox
        rect_id = self.create_rectangle(
            tx0 - pad_x,
            ty0 - pad_y,
            tx1 + pad_x,
            ty1 + pad_y,
            fill=PALETTE["map_label_bg"],
            outline=PALETTE["border"],
            width=1,
            tags="static-label",
        )
        self.tag_lower(rect_id, text_id)

    def _draw_district_reference(self, width: int, height: int) -> None:
        base_pil = _load_cropped_district_pil()
        if base_pil is not None and ImageTk is not None:
            pad_x = 14 if width > 260 else 6
            pad_y = 12 if height > 120 else 6
            target_w = max(40, width - pad_x * 2)
            target_h = max(40, height - pad_y * 2)
            if self._district_image is None or self._district_image_size != (target_w, target_h):
                scale = min(target_w / base_pil.width, target_h / base_pil.height)
                new_w = max(1, int(round(base_pil.width * scale)))
                new_h = max(1, int(round(base_pil.height * scale)))
                resized = base_pil.resize((new_w, new_h), Image.Resampling.LANCZOS)
                self._district_image = ImageTk.PhotoImage(resized, master=self)
                self._district_image_size = (target_w, target_h)
            cx, cy = width / 2, height / 2
            iw = self._district_image.width()
            ih = self._district_image.height()
            self.create_image(cx, cy, image=self._district_image, anchor="center", tags="district-reference")
            self.create_rectangle(
                cx - iw / 2,
                cy - ih / 2,
                cx + iw / 2,
                cy + ih / 2,
                outline=PALETTE["border_strong"],
                width=1,
                tags="static-frame",
            )
            self._draw_badge("SUMO NETWORK  ·  14 JUNCTIONS  ·  STATIC REFERENCE", anchor_bottom=True, height=height)
            return

        if self._district_image is None:
            self.create_text(
                width / 2,
                height / 2,
                text="Static network reference unavailable",
                fill=PALETTE["ink_muted"],
                font=FONTS["body"],
                tags="static-label",
            )
            return
        image = self._district_image
        network_top = 87 / self._district_scale
        image_center_y = image.height() / 2 - network_top
        self.create_image(width / 2, image_center_y, image=image, anchor="center", tags="district-reference")
        self._draw_badge("SUMO NETWORK  ·  STATIC REFERENCE", anchor_bottom=True, height=height)

    @staticmethod
    def _map_point(
        x: float,
        y: float,
        bounds: tuple[float, float, float, float],
        width: int,
        height: int,
        margin: int = 24,
    ) -> tuple[float, float]:
        min_x, max_x, min_y, max_y = bounds
        scale = min(
            max(1, width - margin * 2) / max(1.0, max_x - min_x),
            max(1, height - margin * 2) / max(1.0, max_y - min_y),
        )
        drawn_w = (max_x - min_x) * scale
        drawn_h = (max_y - min_y) * scale
        left = (width - drawn_w) / 2
        top = (height - drawn_h) / 2
        return left + (x - min_x) * scale, top + (max_y - y) * scale

    def _draw_corridor(self, width: int, height: int) -> None:
        from visualization.urban_model import (
            DIVIDER_HALF_WIDTH,
            LANE_WIDTH,
            ROAD_HALF_WIDTH,
            SIDE_ROAD_HALF_WIDTH,
            SIDE_ROAD_LENGTH,
            T_JUNCTION_SEGMENT,
            WORLD_PX_PER_KM,
        )

        model = self._model
        bounds = (model.world_min_x, model.world_max_x, model.world_min_y, model.world_max_y)
        margin = 26 if width > 280 else 14

        def point(s: float, offset: float) -> tuple[float, float]:
            x, y, _hx, _hy = model.path_to_world(s, offset)
            return self._map_point(x, y, bounds, width, height, margin=margin)

        def path(offset: float, start: float = 0.0, end: float | None = None, steps: int = 56):
            end = model.world_length if end is None else end
            coordinates = []
            for idx in range(steps + 1):
                s = start + (end - start) * idx / steps
                coordinates.extend(point(s, offset))
            return coordinates

        road_width = max(
            7,
            round(
                ROAD_HALF_WIDTH
                * 2
                * min(
                    (width - margin * 2) / max(1, bounds[1] - bounds[0]),
                    (height - margin * 2) / max(1, bounds[3] - bounds[2]),
                )
            ),
        )

        # Draw side streets first so the primary divided corridor sits cleanly on top
        for intersection in model.intersections:
            s = intersection.distance_km * WORLD_PX_PER_KM
            if model.layout_mode == "l_shaped":
                s = max(0.0, min(model.world_length, intersection.world_x))
            center_x, center_y, _hx, _hy, nx, ny = model.centerline_frame_at(s)
            start_offset = ROAD_HALF_WIDTH
            is_t_arm = model.layout_mode == "t_junction" and intersection.segment_index == T_JUNCTION_SEGMENT
            branch_arms = (1,) if is_t_arm else (-1, 1)
            for side in branch_arms:
                a = self._map_point(
                    center_x + nx * start_offset * side,
                    center_y + ny * start_offset * side,
                    bounds,
                    width,
                    height,
                    margin=margin,
                )
                b = self._map_point(
                    center_x + nx * (start_offset + SIDE_ROAD_LENGTH) * side,
                    center_y + ny * (start_offset + SIDE_ROAD_LENGTH) * side,
                    bounds,
                    width,
                    height,
                    margin=margin,
                )
                arm_w = max(4, round(SIDE_ROAD_HALF_WIDTH * 2 * road_width / (ROAD_HALF_WIDTH * 2)))
                if is_t_arm:
                    self.create_line(*a, *b, fill=SIGNAL, width=arm_w + 4, capstyle="butt", tags="static-t-highlight")
                self.create_line(*a, *b, fill=ROAD, width=arm_w, capstyle="butt", tags="static-cross-street")

        center = path(0)
        self.create_line(*center, fill=ROAD, width=road_width, capstyle="round", joinstyle="round", tags="static-road")
        self.create_line(*path(-ROAD_HALF_WIDTH), fill=ROAD_EDGE, width=1, tags="static-edge")
        self.create_line(*path(ROAD_HALF_WIDTH), fill=ROAD_EDGE, width=1, tags="static-edge")
        self.create_line(
            *path(0),
            fill=MEDIAN,
            width=max(2, round(2 * DIVIDER_HALF_WIDTH * road_width / (2 * ROAD_HALF_WIDTH))),
            tags="static-median",
        )
        lane_offset = DIVIDER_HALF_WIDTH + LANE_WIDTH
        self.create_line(*path(-lane_offset), fill=LANE, width=1, dash=(5, 5), tags="static-lane")
        self.create_line(*path(lane_offset), fill=LANE, width=1, dash=(5, 5), tags="static-lane")

        for stop in model.stops:
            for offset in (-lane_offset, lane_offset):
                x, y = point(stop.distance_km * WORLD_PX_PER_KM, offset)
                self.create_oval(
                    x - 2.3,
                    y - 2.3,
                    x + 2.3,
                    y + 2.3,
                    fill=STOP,
                    outline=LAND,
                    width=0.6,
                    tags="static-stop",
                )

        for intersection in model.intersections:
            s = intersection.distance_km * WORLD_PX_PER_KM
            if model.layout_mode == "l_shaped":
                s = max(0.0, min(model.world_length, intersection.world_x))
            marker = point(s, 0)
            self.create_oval(
                marker[0] - 3.5,
                marker[1] - 3.5,
                marker[0] + 3.5,
                marker[1] + 3.5,
                fill=SIGNAL,
                outline=LAND,
                width=1,
                tags="static-intersection",
            )

        self._draw_badge(CORRIDOR_BADGES.get(model.layout_mode, "STATIC ROAD GEOMETRY"), anchor_bottom=False, height=height)

    def _draw_x_junction(self, width: int, height: int) -> None:
        from visualization.level4_network import (
            ARM_LENGTH_PX,
            LEVEL4_ROUTES,
            LEVEL4_STOPS,
            ROAD_HALF_WIDTH,
            X_ROAD_HALF_WIDTH,
        )

        bounds = (-ARM_LENGTH_PX - 80, ARM_LENGTH_PX + 80, -ARM_LENGTH_PX - 80, ARM_LENGTH_PX + 80)
        margin = 22 if width > 280 else 12
        p = lambda x, y: self._map_point(x, y, bounds, width, height, margin=margin)
        a, b = p(-ARM_LENGTH_PX, 0), p(ARM_LENGTH_PX, 0)
        c, d = p(0, -ARM_LENGTH_PX), p(0, ARM_LENGTH_PX)
        scale = min((width - margin * 2) / (bounds[1] - bounds[0]), (height - margin * 2) / (bounds[3] - bounds[2]))

        self.create_line(*a, *b, fill=ROAD_EDGE, width=max(11, 2 * ROAD_HALF_WIDTH * scale + 2), tags="static-edge")
        self.create_line(*c, *d, fill=ROAD_EDGE, width=max(9, 2 * X_ROAD_HALF_WIDTH * scale + 2), tags="static-edge")
        self.create_line(*a, *b, fill=ROAD, width=max(9, 2 * ROAD_HALF_WIDTH * scale), tags="static-road")
        self.create_line(*c, *d, fill=ROAD, width=max(7, 2 * X_ROAD_HALF_WIDTH * scale), tags="static-road")
        self.create_line(*a, *b, fill=LANE, width=1, dash=(5, 5), tags="static-lane")
        self.create_line(*c, *d, fill=LANE, width=1, dash=(5, 5), tags="static-lane")

        stop_points = {stop.stop_id: (stop.world_x, stop.world_y) for stop in LEVEL4_STOPS}
        stop_arms = {stop.stop_id: stop.arm for stop in LEVEL4_STOPS}
        for route_index, (route_id, directions) in enumerate(LEVEL4_ROUTES.items()):
            route = directions["outbound"]
            coords = []
            for idx, stop_id in enumerate(route):
                coords.extend(p(*stop_points[stop_id]))
                if idx + 1 < len(route) and stop_arms[stop_id] != stop_arms[route[idx + 1]]:
                    coords.extend(p(0.0, 0.0))
            self.create_line(
                *coords,
                fill=ROUTE_COLORS[route_index],
                width=2.5,
                capstyle="round",
                joinstyle="round",
                tags=f"static-route-{route_id}",
            )

        for stop in self._level4_stops:
            x, y = p(stop.world_x, stop.world_y)
            self.create_oval(
                x - 2.6,
                y - 2.6,
                x + 2.6,
                y + 2.6,
                fill=PALETTE["ink"],
                outline=LAND,
                width=0.8,
                tags="static-stop",
            )

        x0, y0 = p(-X_ROAD_HALF_WIDTH, -ROAD_HALF_WIDTH)
        x1, y1 = p(X_ROAD_HALF_WIDTH, ROAD_HALF_WIDTH)
        self.create_rectangle(x0, y0, x1, y1, outline=SIGNAL, width=1.4, tags="static-intersection")

        if width > 320:
            for lbl, (wx, wy), dx, dy in (
                ("W", (-ARM_LENGTH_PX, 0), -14, 0),
                ("E", (ARM_LENGTH_PX, 0), 14, 0),
                ("N", (0, ARM_LENGTH_PX), 0, -12),
                ("S", (0, -ARM_LENGTH_PX), 0, 12),
            ):
                px, py = p(wx, wy)
                self.create_text(
                    px + dx,
                    py + dy,
                    text=lbl,
                    fill=PALETTE["ink_muted"],
                    font=FONTS["mono_sm"],
                    tags="static-cardinal",
                )

        self._draw_badge("4-WAY X-JUNCTION  ·  ROUTES R1 / R2 / R3", anchor_bottom=False, height=height)


__all__ = ["StaticNetworkPreview", "DISTRICT_NETWORK_IMAGE"]
