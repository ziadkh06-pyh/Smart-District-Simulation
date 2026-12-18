"""Transit Network Explorer (R2): data derivation + page selection behaviour.

Data comes from the real routes/stops/network files (read-only parsing, no SUMO).
Page tests use a withdrawn Tk root; no simulation is started.
"""

from __future__ import annotations

import tkinter as tk

import pytest

pytest.importorskip("tkinter")

from platform_shell.transit_network_page import (  # noqa: E402
    APPROVED_STATION_DISPLAY_NAMES,
    TransitNetworkPage,
    load_transit_data,
    station_display_name,
)

EXPECTED_DISPLAY_NAMES = {
    "BS01": "El Bawaba", "BS02": "El Shazly", "BS03": "El Gamea",
    "BS04": "El Azhar", "BS05": "El Hadayek", "BS06": "El Nozha",
    "BS07": "El Yasmin", "BS08": "El Tahrir", "BS09": "El Nakheel",
    "BS10": "El Obour", "BS11": "El Zohour", "BS12": "El Moltaqa",
    "BS13": "El Amal", "BS14": "El Waha", "BS15": "El Rawda",
    "BS16": "El Nasr", "BS17": "El Salam", "BS18": "El Shorouk",
    "BS19": "El Mawqef", "BS20": "El Manara", "BS21": "El Mostashfa",
    "BS22": "El Qasr", "BS23": "El Madina",
}


def test_load_transit_data_sequences_interchanges_buses():
    data = load_transit_data("j2_accepted_v5")
    routes = {r["line"]: r for r in data["routes"]}
    assert routes["B1"]["stops"] == [f"BS{i:02d}" for i in range(1, 11)]
    assert routes["B2"]["stops"] == ["BS11", "BS12", "BS03", "BS13", "BS14", "BS15", "BS16", "BS10", "BS17", "BS18"]
    assert routes["B3"]["stops"] == ["BS19", "BS20", "BS21", "BS04", "BS22", "BS12", "BS09", "BS23"]
    assert routes["B1"]["kind"] == "Bidirectional loop"
    assert routes["B2"]["kind"] == "Loop" and routes["B3"]["kind"] == "Loop"
    assert [(b["id"], b["depart_s"]) for b in routes["B1"]["buses"]] == [("B1_1", 0.0), ("B1_2", 450.0)]
    assert [(b["id"], b["depart_s"]) for b in routes["B2"]["buses"]] == [("B2_1", 0.0), ("B2_2", 480.0)]
    assert [(b["id"], b["depart_s"]) for b in routes["B3"]["buses"]] == [("B3_1", 456.0), ("B3_2", 936.0)]
    assert len(data["stops"]) == 23
    assert data["interchanges"] == ["BS03", "BS04", "BS09", "BS10", "BS12"]
    # Bounds cover the full edge extent, including the southernmost road (y <= -1071).
    min_x, max_x, min_y, max_y = data["bounds"]
    assert min_y <= -1071 and max_y >= 0 and min_x <= 0 and max_x >= 1400


def test_approved_display_names_exact_and_fallback():
    assert APPROVED_STATION_DISPLAY_NAMES == EXPECTED_DISPLAY_NAMES
    assert len(set(APPROVED_STATION_DISPLAY_NAMES.values())) == 23
    for sid, expected in EXPECTED_DISPLAY_NAMES.items():
        assert station_display_name(sid, "Original Name") == expected
    # Unknown IDs fall back safely to the original label, then to the ID itself.
    assert station_display_name("BS99", "Original Name") == "Original Name"
    assert station_display_name("BS99") == "BS99"


def test_display_names_applied_in_data_without_changing_stored_names():
    data = load_transit_data("j2_accepted_v5")
    for sid, expected in EXPECTED_DISPLAY_NAMES.items():
        stop = data["stops"][sid]
        assert stop["display_name"] == expected
        assert stop["name"]  # stored SUMO name preserved untouched
        assert stop["name"] != expected or sid == "?"  # display layer is separate
    # All three lines keep their exact existing station order.
    routes = {r["line"]: r for r in data["routes"]}
    assert [EXPECTED_DISPLAY_NAMES[s] for s in routes["B1"]["stops"]][:3] == [
        "El Bawaba", "El Shazly", "El Gamea"]
    assert [EXPECTED_DISPLAY_NAMES[s] for s in routes["B3"]["stops"]][-1] == "El Madina"
    assert data["interchanges"] == ["BS03", "BS04", "BS09", "BS10", "BS12"]
    assert [EXPECTED_DISPLAY_NAMES[s] for s in data["interchanges"]] == [
        "El Gamea", "El Azhar", "El Nakheel", "El Obour", "El Moltaqa"]


def test_r14_profile_same_ids_different_geometry():
    default = load_transit_data("j2_accepted_v5")
    r14 = load_transit_data("j2_r14_scurve_isolated")
    assert set(r14["stops"]) == set(default["stops"])
    assert {r["line"]: r["stops"] for r in r14["routes"]} == {
        r["line"]: r["stops"] for r in default["routes"]
    }
    moved = [
        sid for sid in default["stops"]
        if (default["stops"][sid]["wx"], default["stops"][sid]["wy"])
        != (r14["stops"][sid]["wx"], r14["stops"][sid]["wy"])
    ]
    assert moved  # S-curve geometry moves at least one stop


def _collect_texts(widget) -> list[str]:
    texts: list[str] = []
    stack = [widget]
    while stack:
        w = stack.pop()
        try:
            if "text" in w.keys() and w.cget("text"):
                texts.append(str(w.cget("text")))
        except tk.TclError:
            pass
        stack.extend(w.winfo_children())
    return texts


def test_transit_page_selection_updates_panel_and_canvas():
    root = tk.Tk()
    root.geometry("1326x663")
    root.withdraw()
    try:
        page = TransitNetworkPage(root, open_live_view=lambda *a: None)
        for _ in range(6):
            root.update_idletasks(); root.update()

        page.select_line("B2")
        for _ in range(4):
            root.update_idletasks(); root.update()
        joined = " | ".join(_collect_texts(page))
        assert "Line B2" in joined
        assert "B2_2" in joined and "480 s" in joined
        assert "not a timetable" in joined
        assert "BS11" in joined and "BS18" in joined
        assert len(page._canvas.find_all()) > 50  # underlay + routes + stops drawn

        page.select_stop("BS12")
        for _ in range(4):
            root.update_idletasks(); root.update()
        joined = " | ".join(_collect_texts(page))
        assert "BS12" in joined
        assert "El Moltaqa" in joined
        assert "North Collector Shared" not in joined
        assert "Served by B2, B3" in joined
        assert "Stop 2 of 10 on B2" in joined

        # Default state: clearing selections returns to the overview texts.
        page.select_line(None)
        page.select_stop(None)
        joined = " | ".join(_collect_texts(page))
        assert "All three bus lines" in joined
        assert "INTERCHANGE STATIONS (5)" in joined
    finally:
        root.destroy()
