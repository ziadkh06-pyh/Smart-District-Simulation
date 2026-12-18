"""Tkinter Canvas 2D top-down renderer for the Smart District SUMO network.

Reuses ViewportTransform, PALETTE, CAR_COLORS, and oriented-box primitives
from the legacy visualization package while rendering real SUMO .net.xml
and busStops.add.xml geometry with a separate cached static layer and
a dynamic layer for live SUMO vehicles, buses, and traffic lights.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from visualization.urban_model import ViewportTransform  # noqa: E402
from visualization.urban_renderer import (  # noqa: E402
    CAR_COLORS,
    PALETTE,
    UrbanCorridorRenderer,
)

from sumo_network_parser import (  # noqa: E402
    SmartDistrictNetwork,
    SumoBusStop,
    SumoEdge,
    SumoJunction,
    sample_polyline_at,
)
from sumo_urban_env import UrbanEnvironmentLayout, build_urban_environment  # noqa: E402
from sumo_viewer_clock import environment_bucket as _clock_environment_bucket  # noqa: E402


VIEWER_PALETTE = dict(PALETTE)
VIEWER_PALETTE["ground"] = "#d4decb"
VIEWER_PALETTE["asphalt"] = "#2b3342"
VIEWER_PALETTE["asphalt_secondary"] = "#394456"
VIEWER_PALETTE["curb"] = "#e5e9ef"
VIEWER_PALETTE["road_edge"] = "#141b27"
# Cars: restrained slate/steel engineering palette aligned with Levels 1–4
# while preserving clear contrast against #2b3342 dark asphalt.
VIEWER_CAR_COLORS = (
    "#94a3b8",  # cool slate
    "#64748b",  # steel slate
    "#788ba3",  # muted steel blue
    "#9ca3af",  # brushed silver
    "#6b8a87",  # muted slate teal
    "#8c867f",  # warm stone
    "#cbd5e1",  # light titanium
    "#5c7a99",  # engineering blue-slate
)
BUS_LINE_STYLES: dict[str, tuple[str, str, str]] = {
    # (body_fill, roof_stripe, border_outline)
    "B1": ("#f59e0b", "#fef08a", "#92400e"),
    "B2": ("#06b6d4", "#cffafe", "#155e75"),
    "B3": ("#e879f9", "#fae8ff", "#86198f"),
}

# Ground greens are now very close to the base ground color (#d4decb) so patches read as soft grass texture
GROUND_GREENS = ("#d0dcc5", "#d8e3cd", "#ceddc2", "#d6e1c9", "#d2e0c8")
FLOWER_COLORS = ("#fef3c7", "#fbcfe8", "#ffffff", "#fde68a")

# ── Day / sunset / night environment palettes (Phase 1: colour only) ───────
# The virtual clock maps the run onto 06:00–22:00. Before 17:00 the palette
# is exactly the historical daytime palette (bucket 0). From 17:00 the
# palette interpolates day → sunset (peak warmth at the midpoint, ~18:15) →
# night (fully established at 19:30), quantized into buckets so static
# redraws happen only on bucket changes. Asphalt, markings, vehicle and
# label colours are deliberately not part of the palette: they stay
# constant in every phase for legibility.
_ENV_DAY = {
    "ground": "#d4decb", "curb": "#e5e9ef",
    "greens": GROUND_GREENS, "flowers": FLOWER_COLORS,
    "env_shadow": "#98ad94",
    "parcel_res": "#c3d6b3", "parcel_res_outline": "#9fb08f",
    "parcel_com": "#cbd5e1", "parcel_com_outline": "#64748b",
    "park": "#a9cf96", "park_outline": "#65a30d", "park_path": "#e7dec8",
    "pond": "#7dd3fc", "pond_outline": "#0ea5e9",
    "parking": "#64748b", "parking_outline": "#334155",
    "roof_factor": 1.0, "tree_factor": 1.0, "vehicle_light": 0.0,
}
_ENV_SUNSET = {
    "ground": "#d6bd93", "curb": "#e6d7ba",
    "greens": ("#c9bd8f", "#d3c69b", "#c2b489", "#ccbf95", "#c6b78f"),
    "flowers": ("#f2d492", "#eec9a8", "#f5e6bd", "#f0cd82"),
    "env_shadow": "#9a8a68",
    "parcel_res": "#bfae8b", "parcel_res_outline": "#8f855f",
    "parcel_com": "#b3aa9c", "parcel_com_outline": "#6d6a5e",
    "park": "#9db87f", "park_outline": "#5f7d35", "park_path": "#e0d0ac",
    "pond": "#6fb6d6", "pond_outline": "#2f7ca8",
    "parking": "#5d5a52", "parking_outline": "#33302c",
    "roof_factor": 0.94, "tree_factor": 0.9, "vehicle_light": 0.6,
}
_ENV_NIGHT = {
    "ground": "#232c38", "curb": "#5f7589",
    "greens": ("#2c3a3c", "#28363c", "#33403c", "#2b383a", "#303d3c"),
    "flowers": ("#5c5a45", "#66504a", "#6b6f66", "#5f5a40"),
    "env_shadow": "#171f28",
    "parcel_res": "#3a4650", "parcel_res_outline": "#232d36",
    "parcel_com": "#39434f", "parcel_com_outline": "#232a33",
    "park": "#2e4034", "park_outline": "#1e2c24", "park_path": "#6b6a58",
    "pond": "#2b5a78", "pond_outline": "#1d435c",
    "parking": "#3c4652", "parking_outline": "#252d36",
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
    """Precomputed palette for a transition bucket (0.._ENV_BUCKETS).

    Bucket 0 is exactly the daytime palette. The transition runs
    17:00→19:30: day→sunset over the first half, sunset→night over the second.
    """
    bucket = max(0, min(_ENV_BUCKETS, int(bucket)))
    if bucket == 0:
        return dict(_ENV_DAY)
    t = bucket / _ENV_BUCKETS
    lo, hi, lt = (_ENV_DAY, _ENV_SUNSET, t * 2.0) if t <= 0.5 else (_ENV_SUNSET, _ENV_NIGHT, (t - 0.5) * 2.0)
    pal: dict = {}
    for key, lv in lo.items():
        hv = hi[key]
        if isinstance(lv, tuple):
            pal[key] = tuple(_lerp_hex(a, b, lt) for a, b in zip(lv, hv))
        elif isinstance(lv, float):
            pal[key] = lv + (hv - lv) * lt
        else:
            pal[key] = _lerp_hex(lv, hv, lt)
    return pal
CAMERA_TRANSFORM_TAG = "_camera_world"

_station_display_name_fn = None


def _approved_station_display_name(stop_id: str, fallback: str) -> str:
    """Passenger-facing station name from the single central mapping.

    The mapping lives in platform_shell.transit_network_page (presentation
    layer only); it is imported lazily to avoid an import cycle at module
    load. Unknown IDs fall back to the stored label — IDs are never shown.
    """
    global _station_display_name_fn
    if _station_display_name_fn is None:
        try:
            from platform_shell.transit_network_page import (
                station_display_name as _station_display_name_fn_impl,
            )

            _station_display_name_fn = _station_display_name_fn_impl
        except Exception:
            _station_display_name_fn = lambda _sid, _fb=None: _fb or _sid  # noqa: E731
    return _station_display_name_fn(stop_id, fallback)


def _shade(hex_color: str, factor: float) -> str:
    """Darken (<1) or lighten (>1) a #rrggbb color."""
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return hex_color
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r = min(255, max(0, int(r * factor)))
    g = min(255, max(0, int(g * factor)))
    b = min(255, max(0, int(b * factor)))
    return f"#{r:02x}{g:02x}{b:02x}"


def _cell_hash(i: int, j: int, salt: int = 0) -> int:
    return ((i * 73856093) ^ (j * 19349663) ^ (salt * 83492791)) & 0xFFFFFFFF


class _DynamicCanvasRecorder:
    """Reuse Canvas items per dynamic object while retaining frame draw order."""

    def __init__(
        self,
        canvas: Any,
        previous: dict[Any, list[tuple[str, int, tuple[Any, ...], dict[str, Any]]]],
        previous_order: list[Any],
        group_tags: dict[Any, str],
        next_tag_id: int,
    ) -> None:
        self.canvas = canvas
        self.previous = previous
        self.previous_order = previous_order
        self.group_tags = group_tags
        self.next_tag_id = next_tag_id
        self.items: dict[Any, list[tuple[str, int, tuple[Any, ...], dict[str, Any]]]] = {}
        self.order: list[Any] = []
        self.current_group: Any = None
        self._group_tag: str | None = None
        self._group_items: list[tuple[str, int, tuple[Any, ...], dict[str, Any]]] | None = None
        self._structure_changed = False

    def begin_group(self, key: Any) -> None:
        self.current_group = key
        self._group_items = []
        self.items[key] = self._group_items
        self.order.append(key)
        if key not in self.group_tags:
            self.group_tags[key] = f"_dynamic_group_{self.next_tag_id}"
            self.next_tag_id += 1
        self._group_tag = self.group_tags[key]

    def end_group(self) -> None:
        self.current_group = None
        self._group_items = None
        self._group_tag = None

    def __getattr__(self, name: str) -> Any:
        if not name.startswith("create_"):
            return getattr(self.canvas, name)
        return lambda *args, **kwargs: self._create(name, args, kwargs)

    def _create(self, kind: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> int:
        if self.current_group is None or self._group_items is None or self._group_tag is None:
            return getattr(self.canvas, kind)(*args, **kwargs)

        tags = kwargs.get("tags", ())
        if isinstance(tags, str):
            tags = (tags,)
        kwargs["tags"] = tuple(dict.fromkeys((*tags, CAMERA_TRANSFORM_TAG, self._group_tag)))

        index = len(self._group_items)
        prior = self.previous.get(self.current_group, [])
        coords = tuple(args)
        options = dict(kwargs)
        if index < len(prior) and prior[index][0] == kind:
            _, item_id, old_coords, old_options = prior[index]
            if coords != old_coords:
                self.canvas.coords(item_id, *coords)
            if options != old_options:
                self.canvas.itemconfigure(item_id, **options)
        else:
            if index < len(prior):
                self.canvas.delete(prior[index][1])
            item_id = getattr(self.canvas, kind)(*args, **kwargs)
            self._structure_changed = True
        self._group_items.append((kind, item_id, coords, options))
        return item_id

    def finish(self) -> tuple[
        dict[Any, list[tuple[str, int, tuple[Any, ...], dict[str, Any]]]],
        list[Any],
        dict[Any, str],
        int,
    ]:
        for key, old_items in self.previous.items():
            current_items = self.items.get(key)
            if current_items is None:
                for _, item_id, _, _ in old_items:
                    self.canvas.delete(item_id)
                self.group_tags.pop(key, None)
                self._structure_changed = True
            elif len(current_items) < len(old_items):
                for _, item_id, _, _ in old_items[len(current_items):]:
                    self.canvas.delete(item_id)
                self._structure_changed = True

        if self.order != self.previous_order or self._structure_changed:
            for key in self.order:
                self.canvas.tag_raise(self.group_tags[key])
        return self.items, self.order, self.group_tags, self.next_tag_id


class SumoNetworkRenderer:
    """Renders the static Smart District SUMO network and live dynamic overlay."""

    def __init__(
        self,
        canvas: Any,
        network: SmartDistrictNetwork,
        camera: ViewportTransform,
    ) -> None:
        self.canvas = canvas
        self.network = network
        self.camera = camera
        self._show_labels: bool = True
        self._show_station_names: bool = True
        self._env_bucket: int = 0
        self._env_palette: dict = _env_palette_for_bucket(0)
        self._show_arrows: bool = True
        self._show_internal: bool = True
        self._show_env: bool = True
        self._oriented_box = UrbanCorridorRenderer._draw_oriented_box
        self._urban_env_cache: dict[int, UrbanEnvironmentLayout] = {}
        self._static_canvas_items: list[tuple[str, int, tuple[Any, ...], dict[str, Any]]] = []
        self._static_canvas_key: tuple[Any, ...] | None = None
        self._dynamic_canvas_items: dict[Any, list[tuple[str, int, tuple[Any, ...], dict[str, Any]]]] = {}
        self._dynamic_group_order: list[Any] = []
        self._dynamic_group_tags: dict[Any, str] = {}
        self._next_dynamic_tag_id = 0
        self._dynamic_recorder: _DynamicCanvasRecorder | None = None
        # Tag order only needs re-raising after structural changes, not on
        # every camera preview flush (perf: avoids O(items) tag rescans).
        self._camera_tag_dirty: bool = True
        self._selected_stop_id: str | None = None
        self._static_label_rects: list[tuple[float, float, float, float]] = []
        self._dynamic_label_rects: list[tuple[float, float, float, float]] = []
        self._screen_road_segments: list[tuple[float, float, float, float, float]] = []
        self.canvas.tag_bind("bus_stop_marker", "<Button-1>", self._on_bus_stop_click)

    @staticmethod
    def _rectangles_overlap(
        a: tuple[float, float, float, float], b: tuple[float, float, float, float]
    ) -> bool:
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    def _place_static_label(
        self,
        sx: float,
        sy: float,
        width: float,
        height: float,
        offsets: tuple[tuple[float, float], ...],
        *,
        force: bool = False,
    ) -> tuple[float, float] | None:
        candidates = [(sx + dx, sy + dy) for dx, dy in offsets]
        # Keep labels inside the visible canvas when its size is known
        # (prevents e.g. the southernmost station name clipping at Fit view).
        try:
            canvas_w = int(self.canvas.winfo_width())
            canvas_h = int(self.canvas.winfo_height())
        except Exception:
            canvas_w = canvas_h = 0

        def _on_canvas(rect) -> bool:
            if canvas_w < 200 or canvas_h < 150:
                return True
            return rect[0] >= 1 and rect[1] >= 1 and rect[2] <= canvas_w - 1 and rect[3] <= canvas_h - 1

        for x, y in candidates:
            rect = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
            if not _on_canvas(rect):
                continue
            if self._static_label_clear_of_roads(rect) and not any(
                self._rectangles_overlap(rect, old) for old in self._static_label_rects
            ):
                self._static_label_rects.append(rect)
                return x, y
        if force and candidates:
            for x, y in candidates:
                rect = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
                if not _on_canvas(rect):
                    continue
                if self._static_label_clear_of_roads(rect):
                    self._static_label_rects.append(rect)
                    return x, y
            x, y = candidates[0]
            self._static_label_rects.append((x - width / 2, y - height / 2, x + width / 2, y + height / 2))
            return x, y
        return None

    @staticmethod
    def _segment_intersects_rect(
        x0: float, y0: float, x1: float, y1: float,
        rect: tuple[float, float, float, float],
    ) -> bool:
        """Liang–Barsky segment/rectangle test used for screen-space label clearance."""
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

    def _static_label_clear_of_roads(self, rect: tuple[float, float, float, float]) -> bool:
        for x0, y0, x1, y1, half_width in self._screen_road_segments:
            expanded = (rect[0] - half_width, rect[1] - half_width, rect[2] + half_width, rect[3] + half_width)
            if self._segment_intersects_rect(x0, y0, x1, y1, expanded):
                return False
        return True

    def _build_screen_road_segments(self, scale: float) -> None:
        edges = self.network.normal_edges + (self.network.internal_edges if self._show_internal else ())
        segments: list[tuple[float, float, float, float, float]] = []
        for edge in edges:
            for lane in edge.lanes:
                half_width = (lane.width_m + 0.8) * scale * 0.5
                points = lane.shape
                for (wx0, wy0), (wx1, wy1) in zip(points, points[1:]):
                    x0, y0 = self.camera.world_to_screen(wx0, wy0)
                    x1, y1 = self.camera.world_to_screen(wx1, wy1)
                    segments.append((x0, y0, x1, y1, half_width))
        self._screen_road_segments = segments

    def _place_dynamic_label(
        self,
        sx: float,
        sy: float,
        width: float,
        height: float,
        offsets: tuple[tuple[float, float], ...],
    ) -> tuple[float, float]:
        occupied = list(self._dynamic_label_rects)
        # Use live Canvas bounds so camera preview transforms are reflected too.
        for item_id in self.canvas.find_withtag("static_label"):
            bounds = self.canvas.bbox(item_id)
            if bounds is not None:
                occupied.append(tuple(float(value) for value in bounds))
        for dx, dy in offsets:
            x, y = sx + dx, sy + dy
            rect = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
            if not any(self._rectangles_overlap(rect, old) for old in occupied):
                self._dynamic_label_rects.append(rect)
                return x, y
        dx, dy = offsets[0]
        x, y = sx + dx, sy + dy
        self._dynamic_label_rects.append((x - width / 2, y - height / 2, x + width / 2, y + height / 2))
        return x, y

    def _on_bus_stop_click(self, event: Any) -> str:
        for item_id in event.widget.find_withtag("current"):
            for tag in event.widget.gettags(item_id):
                if tag.startswith("stop_id:"):
                    self.select_bus_stop(tag.partition(":")[2])
                    return "break"
        return "break"

    def select_bus_stop(self, stop_id: str | None) -> None:
        """Select a rendered stop marker and reveal its approved station name."""
        if stop_id is not None and not any(bs.stop_id == stop_id for bs in self.network.bus_stops):
            return
        self._selected_stop_id = stop_id
        self.draw_static_scene()

    def _get_urban_env(self) -> UrbanEnvironmentLayout:
        key = id(self.network)
        if key not in self._urban_env_cache:
            self._urban_env_cache[key] = build_urban_environment(self.network)
        return self._urban_env_cache[key]

    def set_virtual_time(self, sim_time_s: float, end_s: float) -> bool:
        """Advance the day/sunset/night palette from simulation time.

        Uses the same compressed clock as the viewer display (06:00 at
        sim 0 → 22:00 at sim end_s). Returns True only when the palette
        bucket changed, so callers redraw the static scene at most once
        per bucket instead of per step. Day (bucket 0) is the historical
        palette, pixel-identical to before this feature.
        """
        bucket = _clock_environment_bucket(sim_time_s, end_s, _ENV_BUCKETS)
        if bucket == self._env_bucket:
            return False
        self._env_bucket = bucket
        self._env_palette = _env_palette_for_bucket(bucket)
        try:
            self.canvas.configure(bg=self._env_palette["ground"])
        except Exception:
            pass
        return True

    def set_options(
        self,
        *,
        show_labels: bool | None = None,
        show_station_names: bool | None = None,
        show_arrows: bool | None = None,
        show_internal: bool | None = None,
        show_env: bool | None = None,
    ) -> None:
        if show_labels is not None:
            self._show_labels = bool(show_labels)
        if show_station_names is not None:
            self._show_station_names = bool(show_station_names)
        if show_arrows is not None:
            self._show_arrows = bool(show_arrows)
        if show_internal is not None:
            self._show_internal = bool(show_internal)
        if show_env is not None:
            self._show_env = bool(show_env)

    def _to_screen_flat(self, pts: tuple[tuple[float, float], ...]) -> list[float]:
        coords: list[float] = []
        for wx, wy in pts:
            sx, sy = self.camera.world_to_screen(wx, wy)
            coords.extend((sx, sy))
        return coords

    def _offscreen(
        self, x0: float, y0: float, x1: float, y1: float, *, padding: float = 24.0
    ) -> bool:
        """Return whether a screen-space bounding box is outside the canvas."""
        width = max(1, int(self.canvas.winfo_width()))
        height = max(1, int(self.canvas.winfo_height()))
        left, right = sorted((float(x0), float(x1)))
        top, bottom = sorted((float(y0), float(y1)))
        return (
            right < -padding
            or left > width + padding
            or bottom < -padding
            or top > height + padding
        )

    def _flat_offscreen(self, coords: list[float]) -> bool:
        """Check whether a flattened Canvas coordinate list is outside view."""
        if len(coords) < 2:
            return True
        xs = coords[0::2]
        ys = coords[1::2]
        return self._offscreen(min(xs), min(ys), max(xs), max(ys))

    def draw_oriented_box(
        self,
        wx: float,
        wy: float,
        hx: float,
        hy: float,
        along_0: float,
        along_1: float,
        across_0: float,
        across_1: float,
        **kwargs: Any,
    ) -> int:
        """Delegate to UrbanCorridorRenderer._draw_oriented_box primitive."""
        return self._oriented_box(self, wx, wy, hx, hy, along_0, along_1, across_0, across_1, **kwargs)

    def clear_dynamic_layer(self) -> None:
        """Clear only dynamic items (vehicles, signals) while keeping static map cached."""
        self.canvas.delete("dynamic")
        self._dynamic_canvas_items.clear()
        self._dynamic_group_order.clear()
        self._dynamic_group_tags.clear()
        self._camera_tag_dirty = True

    def move_world_layers(self, dx: float, dy: float) -> None:
        """Translate map geometry while keeping screen-space UI fixed."""
        if dx == 0.0 and dy == 0.0:
            return
        self.canvas.move(CAMERA_TRANSFORM_TAG, dx, dy)

    def transform_world_layers(
        self,
        origin_x: float,
        origin_y: float,
        scale: float,
        dx: float = 0.0,
        dy: float = 0.0,
    ) -> None:
        """Apply an affine preview transform before the debounced crisp redraw."""
        if scale <= 0.0:
            return
        self.canvas.scale(CAMERA_TRANSFORM_TAG, origin_x, origin_y, scale, scale)
        if dx != 0.0 or dy != 0.0:
            self.canvas.move(CAMERA_TRANSFORM_TAG, dx, dy)
        # Tag order is unchanged by scale/move; only re-raise after a
        # structural change (static redraw / dynamic clear), not per flush.
        if self._camera_tag_dirty:
            self.canvas.tag_raise("static_label")
            self.canvas.tag_raise("screen_ui")
            self.canvas.tag_raise("dynamic")
            self.canvas.addtag_withtag(CAMERA_TRANSFORM_TAG, "dynamic")
            self._camera_tag_dirty = False

    def prepare_dynamic_layer(self) -> None:
        """Ensure dynamic layer tag ordering exists above static map items."""
        self.clear_dynamic_layer()
        self.canvas.tag_raise("static_label")
        self.canvas.tag_raise("screen_ui")

    def render_dynamic_frame(self, snapshot: Any) -> None:
        """Render live SUMO vehicles, walking persons, traffic lights, and J14 FSM badge."""
        canvas = self.canvas
        recorder = _DynamicCanvasRecorder(
            canvas,
            self._dynamic_canvas_items,
            self._dynamic_group_order,
            self._dynamic_group_tags,
            self._next_dynamic_tag_id,
        )
        self.canvas = recorder
        self._dynamic_recorder = recorder
        self._dynamic_label_rects = []
        try:
            if snapshot is not None:
                s = self.camera.scale
                self._draw_live_signals(snapshot.tls_states, s)

                recorder.begin_group(("j14_badge",))
                self._draw_j14_supervisor_badge(snapshot, s)
                recorder.end_group()

                # Render SUMO persons in a walking stage only. Waiting and
                # driving-stage persons are deliberately omitted.
                for person in getattr(snapshot, "walking_persons", ()):
                    recorder.begin_group(("person", str(person.person_id)))
                    self._draw_person(person, s)
                    recorder.end_group()

                # Draw passenger cars first, then buses on top
                for veh in snapshot.vehicles:
                    if not veh.is_bus:
                        recorder.begin_group(("vehicle", str(veh.veh_id)))
                        self._draw_live_car(veh, s)
                        recorder.end_group()
                for veh in snapshot.vehicles:
                    if veh.is_bus:
                        recorder.begin_group(("vehicle", str(veh.veh_id)))
                        self._draw_live_bus(veh, s)
                        recorder.end_group()

        finally:
            self.canvas = canvas
            self._dynamic_recorder = None

        (
            self._dynamic_canvas_items,
            self._dynamic_group_order,
            self._dynamic_group_tags,
            self._next_dynamic_tag_id,
        ) = recorder.finish()
        canvas.tag_raise("screen_ui")
        canvas.tag_raise("dynamic")
        if recorder._structure_changed:
            # finish() already restored tag order for the new structure.
            self._camera_tag_dirty = False

    def _draw_person(self, person: Any, scale: float) -> None:
        """Draw a real walking person at its latest SUMO world position."""
        sx, sy = self.camera.world_to_screen(float(person.wx), float(person.wy))
        radius_px = max(2.6, 1.4 * scale)
        person_tag = f"person:{person.person_id}"
        # Light halo so the person stays visible on dark asphalt and at low zoom
        halo = radius_px + 1.6
        self.canvas.create_oval(
            sx - halo,
            sy - halo,
            sx + halo,
            sy + halo,
            fill="#f1f5f9",
            outline="",
            tags=("dynamic", "pedestrian", person_tag),
        )
        self.canvas.create_oval(
            sx - radius_px,
            sy - radius_px,
            sx + radius_px,
            sy + radius_px,
            fill="#f8fafc",
            outline="#0f172a",
            width=1,
            tags=("dynamic", "pedestrian", person_tag),
        )

    @staticmethod
    def _signal_color(ch: str) -> str:
        if ch in ("G", "g"):
            return VIEWER_PALETTE["signal_green"]
        if ch in ("y", "Y"):
            return VIEWER_PALETTE["signal_amber"]
        return VIEWER_PALETTE["signal_red"]

    def _draw_live_signals(self, tls_states: dict[str, Any], scale: float) -> None:
        if not self.network.tls_links:
            return
        housing_hw = max(1.45, 2.0 / max(0.6, scale)) if scale < 1.2 else 1.45
        show_three_lamps = scale >= 1.5
        for tl_id, links in self.network.tls_links.items():
            tl_frame = tls_states.get(tl_id)
            if tl_frame is None:
                continue
            ryg = tl_frame.ryg_state
            for link in links:
                if link.link_index >= len(ryg):
                    continue
                ch = ryg[link.link_index]
                color = self._signal_color(ch)
                recorder = self._dynamic_recorder
                if recorder is not None:
                    recorder.begin_group(("tls", tl_id, link.link_index))
                # Dark signal head housing consistent with Levels 1–4
                self.draw_oriented_box(
                    link.wx,
                    link.wy,
                    link.tx,
                    link.ty,
                    -1.7,
                    1.0,
                    -housing_hw,
                    housing_hw,
                    fill=VIEWER_PALETTE["signal_box"],
                    outline="#334155",
                    width=1.0,
                    tags=("dynamic", "tls_housing"),
                )
                cx = link.wx - link.tx * 0.35
                cy = link.wy - link.ty * 0.35
                if show_three_lamps:
                    # Compact 3-lamp head (Red / Amber / Green) within lane width
                    nx, ny = -link.ty, link.tx
                    active_idx = 2 if ch in ("G", "g") else (1 if ch in ("y", "Y") else 0)
                    r_px = max(2.0, min(3.8, 0.36 * scale))
                    for idx, offset in enumerate((-0.64 * housing_hw, 0.0, 0.64 * housing_hw)):
                        sx, sy = self.camera.world_to_screen(cx + nx * offset, cy + ny * offset)
                        is_lit = idx == active_idx
                        self.canvas.create_oval(
                            sx - r_px,
                            sy - r_px,
                            sx + r_px,
                            sy + r_px,
                            fill=color if is_lit else VIEWER_PALETTE["signal_off"],
                            outline="",
                            tags=("dynamic", "tls_lamp") if is_lit else ("dynamic", "tls_detail"),
                        )
                else:
                    # Crisp circular lamp inside dark housing for uncluttered overview
                    sx, sy = self.camera.world_to_screen(cx, cy)
                    r_px = max(2.3, min(4.8, 1.05 * scale))
                    self.canvas.create_oval(
                        sx - r_px,
                        sy - r_px,
                        sx + r_px,
                        sy + r_px,
                        fill=color,
                        outline="",
                        tags=("dynamic", "tls_lamp"),
                    )
                if recorder is not None:
                    recorder.end_group()

    def _draw_j14_supervisor_badge(self, snapshot: Any, scale: float) -> None:
        j14 = self.network.junction_by_id.get("J14")
        if j14 is None:
            return
        sx, sy = self.camera.world_to_screen(j14.wx, j14.wy)
        fsm = snapshot.j14_fsm_state
        if snapshot.j14_fault_flag not in ("NONE", ""):
            border = "#ef4444"
        elif "HOLD" in fsm:
            border = "#f59e0b"
        else:
            border = "#38bdf8"

        txt = fsm
        if snapshot.j14_hold_s > 0:
            txt += f" ({snapshot.j14_hold_s}s)"
        by = sy + (22.0 if scale < 1.5 else 28.0)
        pad_x = max(54.0, len(txt) * 3.1 + 8.0)
        self.canvas.create_rectangle(
            sx - pad_x,
            by - 8,
            sx + pad_x,
            by + 8,
            fill="#0f172a",
            outline=border,
            width=1.3,
            tags=("dynamic", "j14_fsm_badge"),
        )
        self.canvas.create_text(
            sx,
            by,
            text=txt,
            fill="#f8fafc",
            font=("Segoe UI", 7, "bold"),
            tags=("dynamic", "j14_fsm_badge"),
        )

    def _draw_live_car(self, veh: Any, scale: float) -> None:
        color = VIEWER_CAR_COLORS[sum(ord(c) for c in veh.veh_id) % len(VIEWER_CAR_COLORS)]
        # Keep front bumper at exact SUMO (wx, wy); larger minimum size so cars stay readable
        if scale < 1.15:
            len_m = max(veh.length_m, 14.0 / max(0.55, scale))
            half_w = max(0.5 * veh.width_m, 3.4 / max(0.55, scale))
        else:
            len_m = veh.length_m
            half_w = 0.5 * veh.width_m

        self.draw_oriented_box(
            veh.wx,
            veh.wy,
            veh.hx,
            veh.hy,
            -len_m,
            0.0,
            -half_w,
            half_w,
            fill=color,
            outline="#1e293b",
            width=1.0,
            tags=("dynamic", "car"),
        )
        # Light front windshield aligned with Levels 1–4 (tagged car_detail so 'car' count stays 1 per vehicle)
        self.draw_oriented_box(
            veh.wx,
            veh.wy,
            veh.hx,
            veh.hy,
            -len_m * 0.48,
            -len_m * 0.16,
            -half_w * 0.72,
            half_w * 0.72,
            fill="#cbd5e1",
            outline="",
            tags=("dynamic", "car_detail"),
        )
        # Real speed-driven rear brake lights at mid/close-up zoom
        if scale >= 1.2:
            brake_col = "#ff2e2e" if getattr(veh, "speed_mps", 1.0) < 0.3 else "#991b1b"
            for side in (-1.0, 1.0):
                n0 = side * half_w * 0.32
                n1 = side * half_w * 0.78
                self.draw_oriented_box(
                    veh.wx,
                    veh.wy,
                    veh.hx,
                    veh.hy,
                    -len_m * 0.99,
                    -len_m * 0.90,
                    min(n0, n1),
                    max(n0, n1),
                    fill=brake_col,
                    outline="",
                    tags=("dynamic", "car_detail"),
                )
            # Phase 2.1 headlights: warm-white front lamps, hidden by day
            # (light level 0), fading in through sunset to full at night.
            # Always created (hidden in day) so recorder item ids stay stable.
            _vl = float(self._env_palette.get("vehicle_light", 0.0))
            _head_col = _lerp_hex("#6b6248", "#fff3c4", _vl)
            _head_state = "normal" if _vl > 0.0 else "hidden"
            for side in (-1.0, 1.0):
                n0 = side * half_w * 0.32
                n1 = side * half_w * 0.78
                self.draw_oriented_box(
                    veh.wx,
                    veh.wy,
                    veh.hx,
                    veh.hy,
                    -len_m * 0.10,
                    0.0,
                    min(n0, n1),
                    max(n0, n1),
                    fill=_head_col,
                    outline="",
                    state=_head_state,
                    tags=("dynamic", "vehicle_light"),
                )

    def _draw_live_bus(self, veh: Any, scale: float) -> None:
        line_id = str(veh.veh_id)[:2]
        body_fill, roof_stripe, outline_col = BUS_LINE_STYLES.get(
            line_id, (VIEWER_PALETTE["bus_transit"], "#fbbf24", VIEWER_PALETTE["bus_outline"])
        )
        if scale < 1.2:
            len_m = max(veh.length_m, 30.0 / max(0.55, scale))
            half_w = max(0.5 * veh.width_m, 5.2 / max(0.55, scale))
        else:
            len_m = veh.length_m
            half_w = 0.5 * veh.width_m

        # 1. Bus body (preserves distinct B1/B2/B3 line colors)
        self.draw_oriented_box(
            veh.wx,
            veh.wy,
            veh.hx,
            veh.hy,
            -len_m,
            0.0,
            -half_w,
            half_w,
            fill=body_fill,
            outline=outline_col,
            width=1.8,
            tags=("dynamic", "bus"),
        )
        # 2. Roof livery stripe
        self.draw_oriented_box(
            veh.wx,
            veh.wy,
            veh.hx,
            veh.hy,
            -len_m * 0.86,
            -len_m * 0.24,
            -half_w * 0.58,
            half_w * 0.58,
            fill=roof_stripe,
            outline="",
            tags=("dynamic", "bus"),
        )
        # 3. Light panoramic front windshield aligned with Levels 1–4
        self.draw_oriented_box(
            veh.wx,
            veh.wy,
            veh.hx,
            veh.hy,
            -len_m * 0.18,
            -len_m * 0.03,
            -half_w * 0.80,
            half_w * 0.80,
            fill="#bae6fd",
            outline="#0f172a",
            width=0.6,
            tags=("dynamic", "bus"),
        )
        # Optional close-up/mid-zoom details aligned with Levels 1–4 (tagged bus_detail)
        if scale >= 1.0:
            for s0_frac, s1_frac in ((0.76, 0.64), (0.56, 0.44), (0.36, 0.26)):
                self.draw_oriented_box(
                    veh.wx,
                    veh.wy,
                    veh.hx,
                    veh.hy,
                    -len_m * s0_frac,
                    -len_m * s1_frac,
                    -half_w * 0.36,
                    half_w * 0.36,
                    fill="#e0f2fe",
                    outline="",
                    tags=("dynamic", "bus_detail"),
                )
            # Front corner lamps double as headlights: unchanged by day,
            # brightening toward warm white as vehicle_light rises.
            _bus_head_col = _lerp_hex(
                "#fef08a", "#ffffff", float(self._env_palette.get("vehicle_light", 0.0)) * 0.65
            )
            for side in (-1.0, 1.0):
                n0 = side * half_w * 0.36
                n1 = side * half_w * 0.78
                self.draw_oriented_box(
                    veh.wx,
                    veh.wy,
                    veh.hx,
                    veh.hy,
                    -len_m * 0.04,
                    0.0,
                    min(n0, n1),
                    max(n0, n1),
                    fill=_bus_head_col,
                    outline="",
                    tags=("dynamic", "bus_detail"),
                )
                self.draw_oriented_box(
                    veh.wx,
                    veh.wy,
                    veh.hx,
                    veh.hy,
                    -len_m,
                    -len_m * 0.95,
                    min(n0, n1),
                    max(n0, n1),
                    fill="#ef4444",
                    outline="",
                    tags=("dynamic", "bus_detail"),
                )

        if self._show_labels:
            nx, ny = -veh.hy, veh.hx
            cx = veh.wx - veh.hx * (0.5 * len_m) + nx * (half_w + 6.0)
            cy = veh.wy - veh.hy * (0.5 * len_m) + ny * (half_w + 6.0)
            sx, sy = self.camera.world_to_screen(cx, cy)
            line_id = next((line for line in BUS_LINE_STYLES if str(veh.veh_id).startswith(f"{line}_")), None)
            label = str(veh.veh_id) if self.camera.zoom >= 3.0 or line_id is None else line_id
            label_w = max(22.0, len(label) * 4.5 + 8.0)
            sx, sy = self._place_dynamic_label(
                sx,
                sy,
                label_w + 4.0,
                18.0,
                ((0.0, -13.0), (19.0, -7.0), (-19.0, -7.0), (0.0, 14.0), (19.0, 14.0), (-19.0, 14.0)),
            )
            self.canvas.create_rectangle(
                sx - label_w / 2,
                sy - 7,
                sx + label_w / 2,
                sy + 7,
                fill="#0f172a",
                outline=body_fill,
                width=1.4,
                tags=("dynamic", "bus_label"),
            )
            self.canvas.create_text(
                sx,
                sy,
                text=label,
                fill=roof_stripe,
                font=("Segoe UI", 7, "bold"),
                tags=("dynamic", "bus_label"),
            )

    def draw_static_scene(self) -> None:
        """Render the complete static Smart District map onto the 'static' Canvas tag."""
        cache_key = (
            id(self.network),
            self._env_bucket,
            self._show_labels,
            self._show_station_names,
            self._show_arrows,
            self._show_internal,
            self._show_env,
            self._selected_stop_id,
        )
        reuse_items = self._static_canvas_key == cache_key
        canvas = self.canvas
        if not reuse_items:
            canvas.delete("static")
            canvas.delete("static_label")
            canvas.delete("screen_ui")
            self._static_canvas_items = []

        class _CanvasItemRecorder:
            """Reuse static Canvas IDs when redraw creation order is unchanged."""

            def __init__(
                self,
                target: Any,
                previous: list[tuple[str, int, tuple[Any, ...], dict[str, Any]]],
                reuse: bool,
            ) -> None:
                self.target = target
                self.previous = previous
                self.reuse = reuse
                self.items: list[tuple[str, int, tuple[Any, ...], dict[str, Any]]] = []

            def __getattr__(self, name: str) -> Any:
                if not name.startswith("create_"):
                    return getattr(self.target, name)
                return lambda *args, **kwargs: self._create(name, args, kwargs)

            def _create(self, kind: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> int:
                index = len(self.items)
                coords = tuple(args)
                options = dict(kwargs)
                if self.reuse and index < len(self.previous) and self.previous[index][0] == kind:
                    _, item_id, previous_coords, previous_options = self.previous[index]
                    if coords != previous_coords:
                        self.target.coords(item_id, *coords)
                    if options != previous_options:
                        self.target.itemconfigure(item_id, **options)
                else:
                    item_id = getattr(self.target, kind)(*args, **kwargs)
                self.items.append((kind, item_id, coords, options))
                return item_id

        recorder = _CanvasItemRecorder(canvas, self._static_canvas_items, reuse_items)
        self.canvas = recorder
        self._static_label_rects = []
        s = self.camera.scale
        self._build_screen_road_segments(s)

        # 1. Living ground: soft grass patches + flowers (replaces the flat background grid)
        self._draw_ground_patches(s)

        # 1b. Urban environment layer (parks, plazas, buildings, roadside trees)
        if self._show_env:
            self._draw_urban_environment(s)

        # 2. Sidewalk / shoulder curb backing along normal edges (wider, lighter)
        for edge in self.network.normal_edges:
            for lane in edge.lanes:
                if len(lane.shape) < 2:
                    continue
                flat = self._to_screen_flat(lane.shape)
                curb_w = max(5.0, (lane.width_m + 4.4) * s)
                self.canvas.create_line(
                    *flat,
                    fill=self._env_palette["curb"],
                    width=curb_w,
                    capstyle="round",
                    joinstyle="round",
                    tags=("static", "road_curb"),
                )

        # 2b. Dark road edge outline (gives roads a crisp border)
        for edge in self.network.normal_edges:
            for lane in edge.lanes:
                if len(lane.shape) < 2:
                    continue
                flat = self._to_screen_flat(lane.shape)
                edge_w = max(4.0, (lane.width_m + 1.4) * s)
                self.canvas.create_line(
                    *flat,
                    fill=VIEWER_PALETTE["road_edge"],
                    width=edge_w,
                    capstyle="round",
                    joinstyle="round",
                    tags=("static", "road_edge"),
                )

        # 3. Asphalt lanes
        for edge in self.network.normal_edges:
            self._draw_edge_asphalt(edge, s)

        # 4. Junction fill, followed by connector lanes so their ends remain visible.
        for junc in self.network.junctions:
            self._draw_junction_polygon(junc)

        if self._show_internal:
            for edge in self.network.internal_edges:
                for lane in edge.lanes:
                    if len(lane.shape) < 2:
                        continue
                    flat = self._to_screen_flat(lane.shape)
                    self.canvas.create_line(
                        *flat,
                        fill=VIEWER_PALETTE["asphalt"],
                        width=max(2.0, lane.width_m * 1.0 * s),
                        capstyle="round",
                        joinstyle="round",
                        tags=("static", "internal_lane"),
                    )

        # 6. Lane markings & direction arrows
        for edge in self.network.normal_edges:
            self._draw_edge_markings(edge, s)

        # 7. Roundabouts (J4 and J11) distinct circular ring & landscaped island
        for rb in self.network.roundabouts:
            self._draw_roundabout_island(rb.center_wx, rb.center_wy, rb.radius_m, s)

        # 8. All 23 bus stops
        for bs in self.network.bus_stops:
            self._draw_bus_stop(bs, s)

        # 9. Junction ID badges intentionally not drawn: J1-J14 are internal
        # network identifiers with no passenger/viewer value. Junction
        # geometry (polygons, roundabout rings/islands, TLS lamps) is drawn
        # by the steps above and in the dynamic layer, unchanged.

        # MAP LEGEND overlay removed (owner request): no legend box on the map.
        self.canvas.tag_raise("static_label")
        self.canvas.tag_raise("screen_ui")
        self.canvas.tag_raise("dynamic")
        for tag in ("static", "static_label", "dynamic"):
            self.canvas.addtag_withtag(CAMERA_TRANSFORM_TAG, tag)
        self._camera_tag_dirty = False
        self.canvas = canvas
        if reuse_items:
            for _, obsolete_id, _, _ in self._static_canvas_items[len(recorder.items):]:
                canvas.delete(obsolete_id)
        self._static_canvas_items = recorder.items
        self._static_canvas_key = cache_key

    def _draw_map_legend(self) -> None:
        """Keep the simulated SUMO layer distinct from decorative urban context."""
        height = max(160, int(self.canvas.winfo_height()))
        x0, y0 = 12, height - 118
        x1, y1 = x0 + 276, height - 12
        tag = ("screen_ui", "urban_legend")
        self.canvas.create_rectangle(x0, y0, x1, y1, fill="#f8fafc", outline="#334155", width=1.2, tags=tag)
        self.canvas.create_text(x0 + 10, y0 + 12, text="MAP LEGEND", anchor="w", fill="#0f172a", font=("Segoe UI", 8, "bold"), tags=tag)
        self.canvas.create_line(x0 + 12, y0 + 30, x0 + 42, y0 + 30, fill=VIEWER_PALETTE["asphalt"], width=6, tags=tag)
        self.canvas.create_text(x0 + 50, y0 + 30, text="SUMO roads + live vehicles/buses", anchor="w", fill="#0f172a", font=("Segoe UI", 7), tags=tag)
        self.canvas.create_line(x0 + 12, y0 + 49, x0 + 42, y0 + 49, fill="#475569", width=5, tags=tag)
        self.canvas.create_line(x0 + 12, y0 + 49, x0 + 42, y0 + 49, fill="#94a3b8", width=1, dash=(3, 3), tags=tag)
        self.canvas.create_text(x0 + 50, y0 + 49, text="Visual-only local streets / driveways", anchor="w", fill="#0f172a", font=("Segoe UI", 7), tags=tag)
        self.canvas.create_oval(x0 + 22, y0 + 62, x0 + 32, y0 + 72, fill="#f59e0b", outline="#78350f", tags=tag)
        self.canvas.create_text(x0 + 50, y0 + 68, text="Decorative buildings & entrances", anchor="w", fill="#0f172a", font=("Segoe UI", 7), tags=tag)
        self.canvas.create_text(x0 + 50, y0 + 86, text="RB = roundabout (J4, J11)", anchor="w", fill="#0f172a", font=("Segoe UI", 7), tags=tag)

    def _draw_ground_patches(self, scale: float) -> None:
        """Soft, low-contrast grass patches in several greens, plus tiny flower dots."""
        step = 70.0
        min_x, max_x = self.network.world_min_x, self.network.world_max_x
        min_y, max_y = self.network.world_min_y, self.network.world_max_y
        n_i = int((max_x - min_x) // step) + 1
        n_j = int((max_y - min_y) // step) + 1
        for i in range(n_i):
            for j in range(n_j):
                h = _cell_hash(i, j)
                cx = min_x + (i + 0.5) * step + ((h % 1000) / 1000.0 - 0.5) * step * 0.6
                cy = min_y + (j + 0.5) * step + (((h >> 10) % 1000) / 1000.0 - 0.5) * step * 0.6
                rx = step * (0.45 + ((h >> 4) % 30) / 100.0)
                ry = step * (0.42 + ((h >> 14) % 30) / 100.0)
                x0, y0 = self.camera.world_to_screen(cx - rx, cy - ry)
                x1, y1 = self.camera.world_to_screen(cx + rx, cy + ry)
                self.canvas.create_oval(
                    x0, y0, x1, y1,
                    fill=self._env_palette["greens"][h % len(self._env_palette["greens"])],
                    outline="",
                    tags=("static", "ground_patch"),
                )

        # Flower dots (small clusters on some cells)
        flower_state = "normal" if scale >= 0.6 else "hidden"
        for i in range(n_i):
            for j in range(n_j):
                h = _cell_hash(i, j, 7)
                if h % 3 != 0:
                    continue
                fx = min_x + (i + 0.5) * step + ((h >> 3) % 100 - 50) * 0.5
                fy = min_y + (j + 0.5) * step + ((h >> 11) % 100 - 50) * 0.5
                sx, sy = self.camera.world_to_screen(fx, fy)
                color = self._env_palette["flowers"][(h >> 7) % len(self._env_palette["flowers"])]
                for k in range(3):
                    ox = ((h >> (2 + k * 3)) % 9 - 4) * 1.4
                    oy = ((h >> (5 + k * 3)) % 9 - 4) * 1.4
                    self.canvas.create_oval(
                        sx + ox - 1.2, sy + oy - 1.2, sx + ox + 1.2, sy + oy + 1.2,
                        fill=color, outline="", state=flower_state, tags=("static", "flower"),
                    )

    def _draw_urban_environment(self, scale: float) -> None:
        env = self._get_urban_env()
        # 1. Coherent city block parcels (grounding buildings & parks to street blocks)
        for pk in env.parcels:
            sx0, sy0 = self.camera.world_to_screen(pk.x0, pk.y0)
            sx1, sy1 = self.camera.world_to_screen(pk.x1, pk.y1)
            if pk.kind == "residential_block":
                self.canvas.create_rectangle(
                    sx0, sy0, sx1, sy1, fill=self._env_palette["parcel_res"], outline=self._env_palette["parcel_res_outline"], width=1.2, tags=("static", "urban_env")
                )
            elif pk.kind == "commercial_block":
                self.canvas.create_rectangle(
                    sx0, sy0, sx1, sy1, fill=self._env_palette["parcel_com"], outline=self._env_palette["parcel_com_outline"], width=1.4, tags=("static", "urban_env")
                )
            elif pk.kind == "park":
                self.canvas.create_rectangle(
                    sx0, sy0, sx1, sy1, fill=self._env_palette["park"], outline=self._env_palette["park_outline"], width=1.2, tags=("static", "urban_env")
                )
                self.canvas.create_line(
                    sx0 + 4, 0.5 * (sy0 + sy1), sx1 - 4, 0.5 * (sy0 + sy1),
                    fill=self._env_palette["park_path"], width=max(1.5, 2.6 * scale), tags=("static", "urban_env")
                )
                self.canvas.create_line(
                    0.5 * (sx0 + sx1), sy0 + 4, 0.5 * (sx0 + sx1), sy1 - 4,
                    fill=self._env_palette["park_path"], width=max(1.5, 2.2 * scale), tags=("static", "urban_env")
                )
                # Small pond / fountain in the middle of some parks
                if int(abs(pk.x0 * 7.0 + pk.y0 * 3.0)) % 3 == 0:
                    pcx, pcy = 0.5 * (sx0 + sx1), 0.5 * (sy0 + sy1)
                    pr = max(4.0, 0.14 * min(abs(sx1 - sx0), abs(sy1 - sy0)))
                    self.canvas.create_oval(
                        pcx - pr, pcy - pr * 0.8, pcx + pr, pcy + pr * 0.8,
                        fill=self._env_palette["pond"], outline=self._env_palette["pond_outline"], width=1.2, tags=("static", "urban_env"),
                    )
            elif pk.kind == "parking":
                self.canvas.create_rectangle(
                    sx0, sy0, sx1, sy1, fill=self._env_palette["parking"], outline=self._env_palette["parking_outline"], width=1.0, tags=("static", "urban_env")
                )
                parking_state = "normal" if scale >= 0.7 else "hidden"
                for frac in (0.25, 0.5, 0.75):
                    lx = sx0 + (sx1 - sx0) * frac
                    self.canvas.create_line(
                        lx, sy0 + 2, lx, sy1 - 2, fill="#e2e8f0", width=1,
                        state=parking_state, tags=("static", "urban_env"),
                    )
                # Parked cars (one per stall, some stalls left empty)
                top, bottom = min(sy0, sy1), max(sy0, sy1)
                for n, frac in enumerate((0.125, 0.375, 0.625, 0.875)):
                    key = int(abs(pk.x0 * 3.0 + pk.y0 * 5.0)) + n * 7
                    if key % 4 == 0:
                        continue
                    px = sx0 + (sx1 - sx0) * frac
                    half_w = abs(sx1 - sx0) * 0.07
                    self.canvas.create_rectangle(
                        px - half_w, top + 4, px + half_w, bottom - 4,
                        fill=VIEWER_CAR_COLORS[key % len(VIEWER_CAR_COLORS)],
                        outline="#0f172a", width=1, state=parking_state,
                        tags=("static", "urban_env"),
                    )

        # 2. Visual-only tie-ins terminate on recorded SUMO frontages; they are not SUMO edges.
        for connection in env.connections:
            x0, y0 = self.camera.world_to_screen(connection.street_wx, connection.street_wy)
            x1, y1 = self.camera.world_to_screen(connection.sumo_wx, connection.sumo_wy)
            self.canvas.create_line(
                x0, y0, x1, y1, fill="#d4dbe4", width=max(4.0, 8.8 * scale), capstyle="round",
                tags=("static", "urban_env", "visual_road_connection"),
            )
            self.canvas.create_line(
                x0, y0, x1, y1, fill="#475569", width=max(2.0, 6.2 * scale), capstyle="round",
                tags=("static", "urban_env", "visual_road_connection"),
            )

        # 3. Visual-only local access streets & building driveways
        for st in env.local_streets:
            flat = self._to_screen_flat(st.pts)
            self.canvas.create_line(
                *flat, fill="#d4dbe4", width=max(2.6, (st.width_m + 2.4) * scale), capstyle="round", tags=("static", "urban_env")
            )
            self.canvas.create_line(
                *flat, fill="#475569", width=max(1.6, st.width_m * scale), capstyle="round", tags=("static", "urban_env")
            )
            self.canvas.create_line(
                *flat, fill="#cbd5e1", width=1, dash=(4, 4),
                state="normal" if scale >= 0.85 else "hidden", tags=("static", "urban_env"),
            )

        for dw in env.driveways:
            x0, y0 = self.camera.world_to_screen(dw.x0, dw.y0)
            x1, y1 = self.camera.world_to_screen(dw.x1, dw.y1)
            self.canvas.create_line(
                x0, y0, x1, y1, fill="#94a3b8", width=max(1.2, dw.width_m * scale), tags=("static", "urban_env")
            )

        # 3. Buildings with height: long shadow, visible south/east walls, offset roof, lit windows
        items: list[tuple[float, float, float, float, float, Any]] = []
        for b in env.buildings:
            hw, hh = b.w * 0.5, b.h * 0.5
            ax, ay = self.camera.world_to_screen(b.cx - hw, b.cy - hh)
            cx2, cy2 = self.camera.world_to_screen(b.cx + hw, b.cy + hh)
            x0, x1 = min(ax, cx2), max(ax, cx2)
            y0, y1 = min(ay, cy2), max(ay, cy2)
            lift_px = (1.0 + 1.3 * b.levels) * scale
            items.append((y1, x0, y0, x1, lift_px, b))
        items.sort(key=lambda t: t[0])

        # 3a. Shadows first, so no building is covered by a neighbor's shadow
        for _y1, x0, y0, x1, lp, _b in items:
            self.canvas.create_rectangle(
                x0 + lp * 1.0, y0 + lp * 0.9, x1 + lp * 1.3, _y1 + lp * 1.0,
                fill=self._env_palette["env_shadow"], outline="", tags=("static", "urban_env"),
            )

        # 3b. Buildings (back to front)
        for y1, x0, y0, x1, lp, b in items:
            dx, dy = -lp * 0.35, -lp
            _rf = self._env_palette["roof_factor"]
            wall_s = _shade(b.roof_color, 0.62 * _rf)
            wall_e = _shade(b.roof_color, 0.46 * _rf)
            # Base footprint (acts as the south wall)
            self.canvas.create_rectangle(
                x0, y0, x1, y1, fill=wall_s, outline="#1e293b", width=1.0, tags=("static", "urban_env")
            )
            # East wall (darker, away from the light)
            self.canvas.create_polygon(
                x1 + dx, y0 + dy, x1, y0, x1, y1, x1 + dx, y1 + dy,
                fill=wall_e, outline="#1e293b", width=1.0, tags=("static", "urban_env"),
            )
            # Windows strip on the south wall
            win_col = _shade(
                "#fde68a" if b.kind == "residential" else "#bae6fd",
                0.35 + 0.65 * _rf,
            )
            wy_line = y1 + dy * 0.5
            self.canvas.create_line(
                x0 + dx + 3, wy_line, x1 - 3, wy_line,
                fill=win_col, width=max(1.0, lp * 0.3), dash=(3, 2),
                state="normal" if scale >= 0.65 and lp >= 4.0 else "hidden",
                tags=("static", "urban_env"),
            )
            # Roof
            rx0, ry0, rx1, ry1 = x0 + dx, y0 + dy, x1 + dx, y1 + dy
            self.canvas.create_rectangle(
                rx0, ry0, rx1, ry1, fill=_shade(b.roof_color, _rf), outline="#1e293b", width=1.1, tags=("static", "urban_env")
            )
            detail_state = "normal" if scale >= 0.65 else "hidden"
            if b.kind == "residential":
                ym = 0.5 * (ry0 + ry1)
                self.canvas.create_line(
                    rx0 + 2, ym, rx1 - 2, ym, fill=_shade(b.roof_color, 1.3 * _rf), width=1.2,
                    state=detail_state, tags=("static", "urban_env"),
                )
            else:
                ux0, ux1 = rx0 + (rx1 - rx0) * 0.24, rx0 + (rx1 - rx0) * 0.76
                uy0, uy1 = ry0 + (ry1 - ry0) * 0.26, ry0 + (ry1 - ry0) * 0.74
                self.canvas.create_rectangle(
                    ux0, uy0, ux1, uy1, fill=b.accent_color, outline="#64748b", width=1.0,
                    state=detail_state, tags=("static", "urban_env"),
                )

        # Entrances are marked above buildings as decorative access points, not SUMO stops/entities.
        for b in env.buildings:
            if b.entrance_wx is None or b.entrance_wy is None:
                continue
            ex, ey = self.camera.world_to_screen(b.entrance_wx, b.entrance_wy)
            r = max(2.2, min(4.2, 2.8 * scale))
            self.canvas.create_oval(
                ex - r, ey - r, ex + r, ey + r, fill="#f59e0b", outline="#78350f", width=0.8,
                tags=("static", "urban_env", "building_entrance"),
            )

        # 4. Trees: soft shadow, canopy, and a light highlight for volume.
        # LOD (item-id stable): below scale 0.6 the shadow/highlight ovals are
        # created hidden instead of normal, so far zoom-out draws canopy only
        # while every Canvas item keeps its recorded identity across zooms.
        for tr in env.trees:
            r = tr.radius_m
            sx0, sy0 = self.camera.world_to_screen(tr.wx - r + 1.6, tr.wy - r + 1.6)
            sx1, sy1 = self.camera.world_to_screen(tr.wx + r + 1.6, tr.wy + r + 1.6)
            _tree_detail_state = "normal" if scale >= 0.6 else "hidden"
            self.canvas.create_oval(sx0, sy0, sx1, sy1, fill=self._env_palette["env_shadow"], outline="", state=_tree_detail_state, tags=("static", "urban_env"))
            tx0, ty0 = self.camera.world_to_screen(tr.wx - r, tr.wy - r)
            tx1, ty1 = self.camera.world_to_screen(tr.wx + r, tr.wy + r)
            self.canvas.create_oval(tx0, ty0, tx1, ty1, fill=_shade(tr.shade, self._env_palette["tree_factor"]), outline="#1b4332", width=0.8, tags=("static", "urban_env"))
            hx0, hy0 = self.camera.world_to_screen(tr.wx - r * 0.75, tr.wy - r * 0.75)
            hx1, hy1 = self.camera.world_to_screen(tr.wx - r * 0.05, tr.wy - r * 0.05)
            self.canvas.create_oval(hx0, hy0, hx1, hy1, fill=_shade(tr.shade, 1.25 * self._env_palette["tree_factor"]), outline="", state=_tree_detail_state, tags=("static", "urban_env"))

    def _draw_background_grid(self) -> None:
        step = 200.0
        x0 = math.floor(self.network.world_min_x / step) * step
        x1 = math.ceil(self.network.world_max_x / step) * step
        y0 = math.floor(self.network.world_min_y / step) * step
        y1 = math.ceil(self.network.world_max_y / step) * step

        x = x0
        while x <= x1:
            sx0, sy0 = self.camera.world_to_screen(x, y0)
            sx1, sy1 = self.camera.world_to_screen(x, y1)
            self.canvas.create_line(sx0, sy0, sx1, sy1, fill="#d2decb", width=1, tags=("static", "grid"))
            x += step

        y = y0
        while y <= y1:
            sx0, sy0 = self.camera.world_to_screen(x0, y)
            sx1, sy1 = self.camera.world_to_screen(x1, y)
            self.canvas.create_line(sx0, sy0, sx1, sy1, fill="#d2decb", width=1, tags=("static", "grid"))
            y += step

    def _draw_edge_asphalt(self, edge: SumoEdge, scale: float) -> None:
        fill_col = VIEWER_PALETTE["asphalt"] if len(edge.lanes) >= 2 else VIEWER_PALETTE["asphalt_secondary"]
        for lane in edge.lanes:
            if len(lane.shape) < 2:
                continue
            flat = self._to_screen_flat(lane.shape)
            asphalt_w = max(3.2, (lane.width_m + 0.8) * scale)
            self.canvas.create_line(
                *flat,
                fill=fill_col,
                width=asphalt_w,
                capstyle="round",
                joinstyle="round",
                tags=("static", "road_asphalt"),
            )

    def _draw_junction_polygon(self, junc: SumoJunction) -> None:
        if len(junc.shape) < 3:
            return
        flat = self._to_screen_flat(junc.shape)
        # Outline matches the asphalt so junctions blend into the roads
        self.canvas.create_polygon(
            *flat,
            fill=VIEWER_PALETTE["asphalt"],
            outline=VIEWER_PALETTE["asphalt"],
            width=1,
            tags=("static", "junction_poly"),
        )

    def _draw_edge_markings(self, edge: SumoEdge, scale: float) -> None:
        if not edge.lanes:
            return

        # Dashed white lane divider between lane 0 and lane 1 on 2-lane carriageways
        if len(edge.lanes) >= 2:
            l0 = edge.lanes[0]
            l1 = edge.lanes[1]
            if len(l0.shape) >= 2 and len(l1.shape) >= 2:
                n = min(len(l0.shape), len(l1.shape))
                mid_pts = tuple(
                    (0.5 * (l0.shape[i][0] + l1.shape[i][0]), 0.5 * (l0.shape[i][1] + l1.shape[i][1]))
                    for i in range(n)
                )
                flat = self._to_screen_flat(mid_pts)
                self.canvas.create_line(
                    *flat,
                    fill=VIEWER_PALETTE["lane_dash"],
                    width=max(1.2, 0.3 * scale),
                    dash=(6, 6),
                    state="normal" if scale >= 0.45 else "hidden",
                    tags=("static", "lane_dash"),
                )

        # Subtle direction chevrons on each normal lane
        if self._show_arrows:
            for lane in edge.lanes:
                if lane.length_m < 24.0 or len(lane.shape) < 2:
                    continue
                wx, wy, tx, ty = sample_polyline_at(lane.shape, 0.5 * lane.length_m, lane.length_m)
                self._draw_direction_arrow(wx, wy, tx, ty, scale, state="normal" if scale >= 0.55 else "hidden")

    def _draw_direction_arrow(
        self, wx: float, wy: float, tx: float, ty: float, scale: float, *, state: str = "normal"
    ) -> None:
        nx, ny = -ty, tx
        tip_len = 3.2
        wing_back = -2.2
        wing_w = 1.15
        pts = (
            (wx + tx * tip_len, wy + ty * tip_len),
            (wx + tx * wing_back + nx * wing_w, wy + ty * wing_back + ny * wing_w),
            (wx + tx * wing_back - nx * wing_w, wy + ty * wing_back - ny * wing_w),
        )
        flat = self._to_screen_flat(pts)
        self.canvas.create_polygon(
            *flat,
            fill="#cbd5e1",
            outline="",
            state=state,
            tags=("static", "lane_arrow"),
        )

    def _draw_roundabout_island(self, cx: float, cy: float, radius_m: float, scale: float) -> None:
        # Outer circular asphalt ring highlight + landscaped green island
        outer_r = max(8.0, radius_m + 3.2)
        ox0, oy0 = self.camera.world_to_screen(cx - outer_r, cy - outer_r)
        ox1, oy1 = self.camera.world_to_screen(cx + outer_r, cy + outer_r)
        self.canvas.create_oval(
            ox0,
            oy0,
            ox1,
            oy1,
            fill="",
            outline="#94a3b8",
            width=max(0.9, 0.35 * scale),
            dash=(3, 5),
            tags=("static", "roundabout_ring"),
        )

        inner_r = max(4.5, radius_m - 2.6)
        sx0, sy0 = self.camera.world_to_screen(cx - inner_r, cy - inner_r)
        sx1, sy1 = self.camera.world_to_screen(cx + inner_r, cy + inner_r)
        self.canvas.create_oval(
            sx0,
            sy0,
            sx1,
            sy1,
            fill=VIEWER_PALETTE["divider_fill"],
            outline=VIEWER_PALETTE["edge_line"],
            width=max(1.4, 0.7 * scale),
            tags=("static", "roundabout_island"),
        )

    def _draw_bus_stop(self, bs: SumoBusStop, scale: float) -> None:
        # Visual furniture is offset from (but never changes) the authoritative SUMO stop.
        nx, ny = -bs.ty, bs.tx
        plat_cx = bs.wx + nx * 5.2
        plat_cy = bs.wy + ny * 5.2
        self.draw_oriented_box(
            plat_cx, plat_cy, bs.tx, bs.ty, -7.5, 7.5, -1.0, 1.0,
            fill="#dbe3e7", outline="#8b9aa3", width=1.0, tags=("static", "bus_stop", "bus_stop_platform"),
        )
        # Keep level-of-detail item positions stable in the static recorder.
        # Changing only state avoids shifting every later recorded item when a
        # zoom threshold is crossed.
        detail_state = "normal" if self.camera.zoom >= 1.7 else "hidden"
        self.draw_oriented_box(
            plat_cx, plat_cy, bs.tx, bs.ty, -2.2, 2.2, -0.68, 0.68,
            fill="#bfdbfe", outline="#7aa8c7", width=0.8, state=detail_state,
            tags=("static", "bus_stop", "bus_stop_shelter"),
        )
        self.draw_oriented_box(
            plat_cx, plat_cy, bs.tx, bs.ty, -1.6, 1.6, 0.70, 0.88,
            fill="#8b6b52", outline="", state=detail_state,
            tags=("static", "bus_stop", "bus_stop_bench"),
        )

        # One curbside pole and compact pictogram; its anchor follows the unchanged stop location.
        sign_wx = plat_cx + bs.tx * 5.5 + nx * 1.2
        sign_wy = plat_cy + bs.ty * 5.5 + ny * 1.2
        sx, sy = self.camera.world_to_screen(sign_wx, sign_wy)
        px, py = self.camera.world_to_screen(plat_cx, plat_cy)
        self.canvas.create_line(px, py, sx, sy + 7, fill="#64748b", width=1.2, tags=("static", "bus_stop"))
        if self._selected_stop_id == bs.stop_id:
            self.canvas.create_oval(sx - 10, sy - 10, sx + 10, sy + 10, outline="#f59e0b", width=1.5, tags=("static", "bus_stop", "selected_bus_stop"))
        self.canvas.create_rectangle(
            sx - 7, sy - 6, sx + 7, sy + 6,
            fill="#0879a8", outline="#f8fafc", width=1.0,
            tags=("static", "bus_stop", "bus_stop_marker", f"stop_id:{bs.stop_id}"),
        )
        self.canvas.create_rectangle(sx - 4.2, sy - 3.4, sx + 4.2, sy + 1.8, fill="#f8fafc", outline="", tags=("static", "bus_stop", "bus_stop_icon"))
        self.canvas.create_line(sx - 2.5, sy - 1.2, sx + 1.8, sy - 1.2, fill="#0879a8", width=1.0, tags=("static", "bus_stop", "bus_stop_icon"))
        self.canvas.create_oval(sx - 3.2, sy + 1.4, sx - 1.2, sy + 3.4, fill="#0f172a", outline="", tags=("static", "bus_stop", "bus_stop_icon"))
        self.canvas.create_oval(sx + 1.2, sy + 1.4, sx + 3.2, sy + 3.4, fill="#0f172a", outline="", tags=("static", "bus_stop", "bus_stop_icon"))

        selected = self._selected_stop_id == bs.stop_id
        # Passenger-facing name ONLY: approved Franco-Arabic name, never the
        # technical ID (IDs stay internal for lookup/routing/selection tags).
        label = _approved_station_display_name(bs.stop_id, bs.name)
        label_w = max(48.0, len(label) * 5.0 + 12.0)
        # No hard zoom gate: labels participate in collision-aware placement
        # at every supported zoom (down to the camera minimum); placement
        # itself hides only labels that genuinely cannot fit cleanly.
        label_visible = (
            self._show_labels
            and self._show_station_names
            and (self.camera.zoom >= float(getattr(self.camera, "min_zoom", 0.0)) or selected)
        )
        label_pos = None
        if label_visible:
            tangent_x, tangent_y = bs.tx, bs.ty
            offsets = (
                (nx * 23.0, ny * 23.0),
                (nx * 35.0 + tangent_x * 18.0, ny * 35.0 + tangent_y * 18.0),
                (nx * 35.0 - tangent_x * 18.0, ny * 35.0 - tangent_y * 18.0),
                (nx * 48.0, ny * 48.0),
                (-nx * 23.0, -ny * 23.0),
                (-nx * 35.0 + tangent_x * 18.0, -ny * 35.0 + tangent_y * 18.0),
                (-nx * 35.0 - tangent_x * 18.0, -ny * 35.0 - tangent_y * 18.0),
                (nx * 23.0 + tangent_x * 24.0, ny * 23.0 + tangent_y * 24.0),
                (nx * 23.0 - tangent_x * 24.0, ny * 23.0 - tangent_y * 24.0),
            )
            label_pos = self._place_static_label(sx, sy, label_w, 16.0, offsets, force=selected)
        placed = label_pos is not None
        lx, ly = label_pos if placed else (sx, sy)
        label_state = "normal" if placed else "hidden"
        rect_id = self.canvas.create_rectangle(
            lx - label_w / 2, ly - 7, lx + label_w / 2, ly + 7,
            fill="#f8fafc", outline="#5288a0" if not selected else "#0879a8", width=1.0,
            state=label_state, tags=("static", "bus_stop_label_item", f"stop_label_item:{bs.stop_id}"),
        )
        text_id = self.canvas.create_text(
            lx, ly, text=label, fill="#0f172a", font=("Segoe UI", 7, "bold"),
            state=label_state, tags=("static", "bus_stop_label_item", f"stop_label_item:{bs.stop_id}"),
        )
        for item_id in (rect_id, text_id):
            if placed:
                self.canvas.addtag_withtag("static_label", item_id)
                self.canvas.addtag_withtag("bus_stop_label", item_id)
                self.canvas.addtag_withtag(f"stop_label:{bs.stop_id}", item_id)
            else:
                self.canvas.dtag(item_id, "static_label")
                self.canvas.dtag(item_id, "bus_stop_label")
                self.canvas.dtag(item_id, f"stop_label:{bs.stop_id}")

