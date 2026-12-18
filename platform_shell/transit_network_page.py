"""Transit Network Explorer (R2) — pre-simulation bus network map page.

Read-only visualisation fed by the existing SUMO artefacts: the active network
profile's parsed geometry (``sumo_network_parser``), the shared bus-routes file
and the profile's bus-stop definitions. No SUMO process is started and no
simulation behaviour is touched; routes/stops arrive exactly as stored.
"""

from __future__ import annotations

import math
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from tkinter import font as tkfont
from typing import Any, Callable
import xml.etree.ElementTree as ET

from .design_system import FONTS, PALETTE, SurfacePanel
from .pages import WorkspacePage

from .transit_data import (
    APPROVED_STATION_DISPLAY_NAMES,
    ROUTE_COLORS,
    _BUS_ROUTES_XML,
    _LABEL_CANDIDATES,
    _PAIR_OFFSETS,
    _ROUTE_DIM,
    _UNDERLAY_COLOR,
    _VIEWER_DIR,
    _ensure_viewer_path,
    _seg_dist,
    load_transit_data,
    station_display_name,
)



class TransitNetworkPage(WorkspacePage):
    """Pre-simulation bus-network explorer (read-only; no SUMO involved)."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        open_live_view: Callable[[float, float, float], None] | None = None,
    ) -> None:
        super().__init__(
            parent,
            title="Transit Network",
            subtitle="District bus network preview — no simulation running",
        )
        self.body.configure(padding=(18, 12))
        self._open_live_view = open_live_view
        self._data: dict[str, Any] | None = None
        self._profile_id = "j2_accepted_v5"
        self._selected_line: str | None = None
        self._selected_stop: str | None = None
        self._stop_screen_pos: dict[str, tuple[float, float]] = {}
        self._resize_job: str | None = None
        self._build_ui()
        self._load_profile(self._profile_id)

    # ── data ────────────────────────────────────────────────────────────────
    def _load_profile(self, profile_id: str) -> None:
        self._profile_id = profile_id
        self._data = load_transit_data(profile_id)
        self._selected_line = None
        self._selected_stop = None
        self._refresh_chips()
        self._refresh_panel()
        self._draw_map()

    def _routes(self) -> list[dict[str, Any]]:
        return list((self._data or {}).get("routes") or [])

    def _route(self, line: str) -> dict[str, Any] | None:
        return next((r for r in self._routes() if r["line"] == line), None)

    # ── layout ──────────────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        header = tk.Frame(self.body, background=PALETTE["canvas"])
        header.pack(fill="x", pady=(0, 10))
        tk.Label(
            header, text="Transit Network Explorer", background=PALETTE["canvas"],
            foreground=PALETTE["ink"], font=("Segoe UI", 20, "bold"), anchor="w",
        ).pack(side="left")
        tk.Label(
            header, text="  Bus network preview  ·  no simulation running",
            background=PALETTE["canvas"], foreground=PALETTE["ink_muted"],
            font=("Segoe UI", 10), anchor="w",
        ).pack(side="left", pady=(6, 0))
        _ensure_viewer_path()
        from network_profiles import NETWORK_PROFILES

        right = tk.Frame(header, background=PALETTE["canvas"])
        right.pack(side="right")
        tk.Label(right, text="Profile:", background=PALETTE["canvas"],
                 foreground=PALETTE["ink_muted"], font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        labels = [NETWORK_PROFILES[pid].label for pid in NETWORK_PROFILES]
        self._profile_ids = list(NETWORK_PROFILES.keys())
        self._profile_var = tk.StringVar(
            value=NETWORK_PROFILES[self._profile_id].label)
        combo = ttk.Combobox(right, textvariable=self._profile_var, state="readonly",
                             values=labels, width=34)
        combo.pack(side="left")
        combo.bind("<<ComboboxSelected>>", self._on_profile_selected)

        split = tk.Frame(self.body, background=PALETTE["canvas"])
        split.pack(fill="both", expand=True)

        map_area = tk.Frame(split, background=PALETTE["canvas"])
        map_area.pack(side="left", fill="both", expand=True, padx=(0, 14))
        chips = tk.Frame(map_area, background=PALETTE["canvas"])
        chips.pack(fill="x", pady=(0, 8))
        self._chip_btns: dict[str, ttk.Button] = {}
        all_btn = ttk.Button(chips, text="All lines", style="Secondary.TButton", cursor="hand2",
                             command=lambda: self.select_line(None))
        all_btn.pack(side="left", padx=(0, 8))
        self._chip_btns[""] = all_btn
        for line in ("B1", "B2", "B3"):
            btn = ttk.Button(chips, text=line, style="Secondary.TButton", cursor="hand2",
                             command=lambda l=line: self.select_line(l))
            btn.pack(side="left", padx=(0, 8))
            self._chip_btns[line] = btn
        tk.Label(chips, text="◉ interchange (5)", background=PALETTE["canvas"],
                 foreground=PALETTE["ink_muted"], font=("Segoe UI", 10)).pack(side="right")
        self._canvas = tk.Canvas(map_area, background=PALETTE["surface"], highlightthickness=0, width=640, height=470)
        self._canvas.pack(fill="both", expand=True)
        self._canvas.bind("<Configure>", self._on_canvas_resize)
        self._canvas.bind("<Button-1>", self._on_canvas_click)
        tk.Label(
            map_area,
            text="Geographic layout from the active network profile · loop arrows show direction of travel",
            background=PALETTE["canvas"], foreground=PALETTE["ink_faint"], font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill="x", pady=(6, 0))

        panel = SurfacePanel(split, bg=PALETTE["surface"], border_color=PALETTE["border"], padx=16, pady=14)
        panel.pack(side="right", fill="y")
        panel.configure(width=348)
        panel.pack_propagate(False)
        self._panel_inner = panel.inner
        self._panel_body = tk.Frame(panel.inner, background=PALETTE["surface"])
        self._panel_body.pack(fill="both", expand=True)

    def _on_profile_selected(self, _event: Any = None) -> None:
        label = self._profile_var.get()
        for pid in self._profile_ids:
            _ensure_viewer_path()
            from network_profiles import NETWORK_PROFILES

            if NETWORK_PROFILES[pid].label == label:
                self._load_profile(pid)
                return

    def on_show(self) -> None:
        self._draw_map()

    # ── selection ───────────────────────────────────────────────────────────
    def select_line(self, line: str | None) -> None:
        self._selected_line = line
        if line is not None:
            route = self._route(line)
            if route is not None and self._selected_stop not in route["stops"]:
                self._selected_stop = None
        self._refresh_chips()
        self._refresh_panel()
        self._draw_map()

    def select_stop(self, stop_id: str | None) -> None:
        self._selected_stop = stop_id
        if stop_id and self._selected_line:
            route = self._route(self._selected_line)
            if route is not None and stop_id not in route["stops"]:
                self._selected_line = None
        self._refresh_chips()
        self._refresh_panel()
        self._draw_map()

    def _refresh_chips(self) -> None:
        for key, btn in getattr(self, "_chip_btns", {}).items():
            active = (key or None) == self._selected_line
            btn.configure(style="Primary.TButton" if active else "Secondary.TButton")

    # ── panel ───────────────────────────────────────────────────────────────
    def _refresh_panel(self) -> None:
        for child in self._panel_body.winfo_children():
            child.destroy()
        inner = self._panel_body
        data = self._data or {}
        routes = self._routes()
        stops: dict[str, Any] = data.get("stops") or {}

        def _label(text, *, size=11, bold=False, fg=None, pady=(0, 0), anchor="w"):
            lbl = tk.Label(inner, text=text, background=PALETTE["surface"],
                           foreground=fg or PALETTE["ink_secondary"],
                           font=("Segoe UI", size, "bold" if bold else "normal"),
                           anchor=anchor, justify="left", wraplength=310)
            lbl.pack(fill="x", pady=pady)
            return lbl

        line = self._selected_line
        route = self._route(line) if line else None
        if route is None:
            _label("All three bus lines", size=15, bold=True, fg=PALETTE["ink"], pady=(0, 2))
            _label("Select a line above, or click a route / stop on the map.", size=11)
            for r in routes:
                _label(f"{r['line']} — {r['kind']} · {len(r['buses'])} buses · {len(r['stops'])} stops",
                       size=11, pady=(4, 0))
        else:
            _label(f"Line {route['line']} — {route['kind']}", size=15, bold=True, fg=PALETTE["ink"], pady=(0, 2))
            buses_txt = " · ".join(f"{b['id']} @ {b['depart_s']:,.0f} s" for b in route["buses"]) or "—"
            _label(f"{len(route['buses'])} buses · configured departures {buses_txt}", size=11)
            _label("Configured departures — configuration data, not a timetable.", size=9,
                   fg=PALETTE["ink_faint"], pady=(2, 6))
            for idx, sid in enumerate(route["stops"], start=1):
                stop = stops.get(sid, {})
                others = [ln for ln in stop.get("lines", []) if ln != route["line"]]
                suffix = f"   ⇄ {'/'.join(others)}" if others else ""
                row = tk.Label(
                    inner, text=f"{idx}. {station_display_name(sid, stop.get('name'))} ({sid}){suffix}",
                    background=PALETTE["surface_elevated"] if sid == self._selected_stop else PALETTE["surface"],
                    foreground=PALETTE["ink"] if sid == self._selected_stop else PALETTE["ink_secondary"],
                    font=("Segoe UI", 10, "bold" if sid == self._selected_stop else "normal"),
                    anchor="w", justify="left", wraplength=310, cursor="hand2",
                )
                row.pack(fill="x", pady=1)
                row.bind("<Button-1>", lambda _e, s=sid: self.select_stop(s))

        _label("INTERCHANGE STATIONS (5)", size=9, bold=True, fg=PALETTE["ink_muted"], pady=(12, 4))
        for sid in data.get("interchanges") or []:
            stop = stops.get(sid, {})
            lines_txt = " ⇄ ".join(stop.get("lines") or [])
            row = tk.Label(inner, text=f"{station_display_name(sid, stop.get('name'))} ({sid}) — {lines_txt}",
                           background=PALETTE["surface"], foreground=PALETTE["ink_secondary"],
                           font=("Segoe UI", 10), anchor="w", justify="left", wraplength=310, cursor="hand2")
            row.pack(fill="x", pady=1)
            row.bind("<Button-1>", lambda _e, s=sid: self.select_stop(s))

        station = stops.get(self._selected_stop or "")
        if station:
            box = tk.Frame(inner, background=PALETTE["surface"])
            box.pack(fill="x", side="bottom", pady=(10, 0))
            tk.Label(box, text="SELECTED STATION", background=PALETTE["surface"],
                     foreground=PALETTE["ink_muted"], font=("Segoe UI", 9, "bold")).pack(anchor="w")
            tk.Label(box, text=f"{station_display_name(station['id'], station.get('name'))} · {station['id']}", background=PALETTE["surface"],
                     foreground=PALETTE["ink"], font=("Segoe UI", 14, "bold"),
                     anchor="w", wraplength=310, justify="left").pack(fill="x", pady=(3, 0))
            seq_bits = []
            for ln in station.get("lines") or []:
                r = self._route(ln)
                if r and station["id"] in r["stops"]:
                    seq_bits.append(f"Stop {r['stops'].index(station['id']) + 1} of {len(r['stops'])} on {ln}")
            tk.Label(
                box,
                text=(f"Road {station['edge_id']} · {station['from_node']} → {station['to_node']}\n"
                      f"Served by {', '.join(station.get('lines') or [])}"
                      + (f" · {' · '.join(seq_bits)}" if seq_bits else "")),
                background=PALETTE["surface"], foreground=PALETTE["ink_secondary"],
                font=("Segoe UI", 10), anchor="w", justify="left", wraplength=310,
            ).pack(fill="x", pady=(3, 0))
            if self._open_live_view is not None:
                ttk.Button(box, text="Show in Live View", style="Secondary.TButton", cursor="hand2",
                           command=self._focus_live).pack(anchor="w", pady=(8, 0))

    def _focus_live(self) -> None:
        if self._open_live_view is None:
            return
        stop = (self._data or {}).get("stops", {}).get(self._selected_stop or "")
        if stop:
            self._open_live_view(float(stop["wx"]), float(stop["wy"]), 2.6)
            return
        route = self._route(self._selected_line or "")
        if route:
            pts = [p for edge in route["edge_polylines"] for p in edge]
            if pts:
                cx = (min(p[0] for p in pts) + max(p[0] for p in pts)) / 2
                cy = (min(p[1] for p in pts) + max(p[1] for p in pts)) / 2
                self._open_live_view(cx, cy, 1.15)

    # ── map drawing ─────────────────────────────────────────────────────────
    def _on_canvas_resize(self, _event: Any) -> None:
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except tk.TclError:
                pass
        self._resize_job = self.after(50, self._draw_map)

    def _on_canvas_click(self, event: Any) -> None:
        best: str | None = None
        best_d = 14.0
        for sid, (sx, sy) in self._stop_screen_pos.items():
            d = math.hypot(sx - float(event.x), sy - float(event.y))
            if d < best_d:
                best, best_d = sid, d
        if best:
            self.select_stop(best)

    def _draw_map(self) -> None:
        canvas = getattr(self, "_canvas", None)
        if canvas is None or self._data is None:
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except tk.TclError:
                pass
            self._resize_job = None
        canvas.delete("all")
        self._stop_screen_pos = {}
        canvas.update_idletasks()
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 200:
            width = int(canvas.cget("width") or 0)
        if height < 150:
            height = int(canvas.cget("height") or 0)
        if width < 200 or height < 150:
            return
        data = self._data
        min_x, max_x, min_y, max_y = data["bounds"]
        span_x = max(1.0, max_x - min_x)
        span_y = max(1.0, max_y - min_y)
        pad = 26.0
        scale = min((width - 2 * pad) / span_x, (height - 2 * pad) / span_y)
        off_x = pad + ((width - 2 * pad) - span_x * scale) / 2
        off_y = pad + ((height - 2 * pad) - span_y * scale) / 2

        def to_screen(wx: float, wy: float) -> tuple[float, float]:
            return (off_x + (wx - min_x) * scale, off_y + (max_y - wy) * scale)

        # Road underlay (all edges, faint).
        for pts in data["underlay"]:
            flat = [c for x, y in pts for c in to_screen(x, y)]
            if len(flat) >= 4:
                canvas.create_line(*flat, fill="#33414F", width=2, capstyle="round", joinstyle="round")

        stops: dict[str, Any] = data["stops"]
        # Route polylines along real edge shapes.
        flat_by_line: dict[str, list[tuple[float, float]]] = {}
        for route in self._routes():
            line = route["line"]
            selected = self._selected_line is None or self._selected_line == line
            color = ROUTE_COLORS.get(line, PALETTE["accent"]) if selected else _ROUTE_DIM.get(line, PALETTE["ink_muted"])
            flat_all: list[tuple[float, float]] = []
            for edge_pts in route["edge_polylines"]:
                flat = [c for x, y in edge_pts for c in to_screen(x, y)]
                if len(flat) >= 4:
                    canvas.create_line(*flat, fill=color, width=6 if selected else 4,
                                       capstyle="round", joinstyle="round")
                for x, y in edge_pts:
                    pt = to_screen(x, y)
                    if not flat_all or flat_all[-1] != pt:
                        flat_all.append(pt)
            flat_by_line[line] = flat_all
            self._draw_direction_arrows(canvas, line, flat_all, route["stops"], to_screen, color, selected)

        # Stop dots (paired stops offset perpendicular; data coordinates unchanged).
        for sid, stop in stops.items():
            sx, sy = to_screen(float(stop["wx"]), float(stop["wy"]))
            ox, oy = _PAIR_OFFSETS.get(sid, (0.0, 0.0))
            sx, sy = sx + ox, sy + oy
            self._stop_screen_pos[sid] = (sx, sy)
        interchanges = set(data["interchanges"])
        for sid, (sx, sy) in self._stop_screen_pos.items():
            stop = stops[sid]
            first_line = (stop.get("lines") or [""])[0]
            if sid in interchanges:
                canvas.create_oval(sx - 8, sy - 8, sx + 8, sy + 8, fill="#F4F6F8", outline="#10171D", width=2)
                canvas.create_oval(sx - 3.5, sy - 3.5, sx + 3.5, sy + 3.5, fill="#10171D", outline="")
            else:
                canvas.create_oval(sx - 5.5, sy - 5.5, sx + 5.5, sy + 5.5,
                                   fill=ROUTE_COLORS.get(first_line, PALETTE["accent"]), outline="#10171D", width=2)
            if sid == self._selected_stop:
                canvas.create_oval(sx - 13, sy - 13, sx + 13, sy + 13, fill="", outline="#F4F6F8",
                                   width=1, dash=(4, 3))
        self._draw_stop_labels(canvas, flat_by_line)

    def _draw_direction_arrows(self, canvas, line, flat_pts, stop_ids, to_screen, color, selected) -> None:
        if len(flat_pts) < 3:
            return
        stops_xy = []
        stops = (self._data or {}).get("stops") or {}
        for sid in stop_ids:
            st = stops.get(sid)
            if st:
                ox, oy = _PAIR_OFFSETS.get(sid, (0.0, 0.0))
                stops_xy.append((to_screen(float(st["wx"]), float(st["wy"]))[0] + ox,
                                  to_screen(float(st["wx"]), float(st["wy"]))[1] + oy))
        cum = [0.0]
        for i in range(1, len(flat_pts)):
            cum.append(cum[-1] + math.hypot(flat_pts[i][0] - flat_pts[i - 1][0], flat_pts[i][1] - flat_pts[i - 1][1]))
        total = cum[-1]
        if total <= 0:
            return
        for frac in (0.33, 0.66):
            placed = None
            for shift in (0.0, 0.03, -0.03, 0.06, -0.06, 0.09, -0.09, 0.12, -0.12):
                target = (frac + shift) * total
                idx = next((i for i in range(1, len(cum)) if cum[i] >= target), len(cum) - 1)
                if idx <= 0 or idx >= len(flat_pts):
                    continue
                seg_len = cum[idx] - cum[idx - 1]
                if seg_len < 28:
                    continue
                t = (target - cum[idx - 1]) / seg_len if seg_len else 0.0
                ax = flat_pts[idx - 1][0] + t * (flat_pts[idx][0] - flat_pts[idx - 1][0])
                ay = flat_pts[idx - 1][1] + t * (flat_pts[idx][1] - flat_pts[idx - 1][1])
                if any(math.hypot(sx - ax, sy - ay) < 34 for sx, sy in stops_xy):
                    continue
                ang = math.degrees(math.atan2(flat_pts[idx][1] - flat_pts[idx - 1][1],
                                               flat_pts[idx][0] - flat_pts[idx - 1][0]))
                placed = (ax, ay, ang)
                break
            if placed:
                ax, ay, ang = placed
                rad = math.radians(ang)
                tip = (ax + 8 * math.cos(rad), ay + 8 * math.sin(rad))
                left = (ax - 6 * math.cos(rad) - 5 * math.sin(rad), ay - 6 * math.sin(rad) + 5 * math.cos(rad))
                right = (ax - 6 * math.cos(rad) + 5 * math.sin(rad), ay - 6 * math.sin(rad) - 5 * math.cos(rad))
                canvas.create_polygon(tip[0], tip[1], left[0], left[1], right[0], right[1],
                                      fill=color, outline="")

    def _draw_stop_labels(self, canvas, flat_by_line: dict[str, list[tuple[float, float]]]) -> None:
        stops: dict[str, Any] = (self._data or {}).get("stops") or {}
        font = tkfont.Font(font=("Segoe UI", 10, "bold"))
        segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for pts in flat_by_line.values():
            segments.extend(zip(pts, pts[1:]))

        def overlaps(a, b):
            return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

        placed: list[tuple[float, float, float, float]] = []
        for sid in sorted(stops):
            sx, sy = self._stop_screen_pos.get(sid, (0.0, 0.0))
            selected = sid == self._selected_stop
            text_w = font.measure(sid) + 8
            text_h = 16.0
            chosen = None
            for dx, dy in _LABEL_CANDIDATES:
                lx, ly = sx + dx, sy + dy
                anchor = "e" if dx < 0 else "w"
                x0 = lx - text_w if anchor == "e" else lx
                rect = (x0, ly - text_h / 2, x0 + text_w, ly + text_h / 2)
                cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
                hit_stop = any(
                    not (rect[2] < ox - 6 or rect[0] > ox + 6 or rect[3] > oy + 6 or rect[1] < oy - 6)
                    for ox, oy in self._stop_screen_pos.values()
                )
                hit_label = any(overlaps((rect[0] - 3, rect[1] - 3, rect[2] + 3, rect[3] + 3), r) for r in placed)
                hit_line = any(_seg_dist(cx, cy, a[0], a[1], b[0], b[1]) < 9 for a, b in segments)
                if not hit_stop and not hit_label and not hit_line:
                    chosen = (lx, ly, anchor, rect)
                    break
            if chosen is None:
                dx, dy = _LABEL_CANDIDATES[0]
                lx, ly = sx + dx, sy + dy
                anchor = "w"
                chosen = (lx, ly, anchor, (lx, ly - text_h / 2, lx + text_w, ly + text_h / 2))
            lx, ly, anchor, rect = chosen
            placed.append(rect)
            if selected:
                name = station_display_name(sid, stops[sid].get("name"))
                name_w = tkfont.Font(font=("Segoe UI", 10)).measure(name) + 12
                nx0 = rect[0] if anchor == "w" else rect[2] - name_w
                canvas.create_rectangle(nx0, rect[3] + 2, nx0 + name_w, rect[3] + 20,
                                        fill=PALETTE["surface"], outline=PALETTE["border"])
                canvas.create_text(nx0 + 6, rect[3] + 11, text=name, anchor="w",
                                   fill=PALETTE["ink"], font=("Segoe UI", 10))
            canvas.create_text(lx, ly, text=sid, anchor=anchor,
                               fill=PALETTE["ink"] if selected else PALETTE["ink_secondary"],
                               font=("Segoe UI", 11, "bold") if selected else ("Segoe UI", 10, "bold"))
