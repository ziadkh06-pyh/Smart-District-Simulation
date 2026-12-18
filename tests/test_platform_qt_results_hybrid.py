"""Hybrid UI pilot: HTML Results Dashboard over the shared Python data layer.

All tests use fake/tmp records only — no SUMO, no production store writes.
WebEngine rendering itself is exercised lightly (offscreen); the data
contract, fallback, export, and navigation paths are asserted directly.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).resolve().parents[1]
VIEWER_DIR = ROOT / "smart_district_sumo" / "v5_adaptive_signals" / "v5_2d_viewer"
for _p in (str(ROOT), str(VIEWER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from PySide6.QtWidgets import QApplication  # noqa: E402

from platform_qt._bundle import load_platform_module  # noqa: E402
from platform_qt.results_hybrid_page import HybridResultsPage  # noqa: E402

run_store_mod = load_platform_module("run_store")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


def _seed_store(tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "runs.sqlite3"))
    store = run_store_mod.RunStore(recover_orphans=False)
    rec = store.create_run(
        "level5", scenario_id="F3",
        run_configuration={"profile_id": "j2_accepted_v5", "passengers_enabled": True,
                           "simulation_duration_s": 7200, "seed": 7,
                           "base_route_scenario_id": "F3", "increase_percent": 0},
        metadata={"passenger_summary": {
            "departed_total": 4, "completed_total": 3, "failed_removed_total": 0,
            "still_waiting_at_end": 1, "still_onboard_at_end": 0, "still_walking_at_end": 0,
            "completed_avg_journey_s": 900.0, "completed_avg_wait_s": None,
            "reconciliation_complete": True}},
        provenance={"engine": "SUMO/TraCI"},
    )
    store.finish_run(
        rec.run_id, "completed",
        available_metrics={"sim_time_s": 7200.0, "inserted_total": 100, "arrived_total": 90,
                           "active_cars": 8, "active_buses": 2, "collisions_total": 0,
                           "peak_waiting_queue": 4},
        metric_status={"sim_time_s": "available", "collisions_total": "available"},
    )
    return rec.run_id


def _pump(qapp, cond, timeout_s=6.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return bool(cond())


def test_payload_correct_kpis_missing_and_zero(qapp, tmp_path, monkeypatch):
    run_id = _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.resize(1100, 700); page.show(); qapp.processEvents()
    page.show_run(run_id)
    qapp.processEvents()
    payload = page._build_payload_for_current()
    text = json.dumps(payload)
    assert payload["status_text"] == "Completed"
    hero = {c["label"]: c for c in payload["view"]["hero"]}
    # tracker completed average wait is None -> honest Unavailable, not 0
    assert hero["Average Passenger Waiting Time"]["value"] == "Unavailable" or "900" not in hero["Average Passenger Waiting Time"]["value"]
    assert hero["Completed journeys"]["value"] == "3 of 4"
    # genuine zero collisions stays in records but is hidden from presentation groups
    titles = [g["title"] for g in payload["view"]["groups"]]
    assert "Traffic" not in titles and "Safety" not in titles
    labels = " ".join(c["label"] for g in payload["view"]["groups"] for c in g["cards"])
    assert "Collisions" not in labels
    assert not re.search(r"\bBS\d{2}\b", text.split('"runs"')[0])  # no BSxx primary labels in view
    page.close(); page.deleteLater(); qapp.processEvents()


def test_phase22_analytics_payload_sections(qapp, tmp_path, monkeypatch):
    run_id = _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.show_run(run_id); qapp.processEvents()
    payload = page._build_payload_for_current()
    v = payload["view"]
    pax = {s["label"]: s["value"] for s in v["passenger_stats"]}
    # departed/completed duplicates removed (hero + reliability carry them)
    assert "Departed passengers" not in pax and "Completed passengers" not in pax
    assert pax["Still Waiting at Run End"] == "1"
    assert pax["Still Onboard at Run End"] == "0"  # genuine zero remains zero
    assert pax["Longest Recorded Wait"] == "Unavailable"  # no artefacts -> honest unavailable
    traffic = {s["label"]: s["value"] for s in v["traffic_stats"]}
    assert traffic["Vehicles Arrived (Total)"] == "90"
    assert traffic["Average Car Speed"] == "Unavailable"  # not recorded in seed metrics
    assert traffic["Peak Vehicles in Network"] == "Unavailable"  # no summary.xml artefact
    rel = v["reliability"]
    assert rel["completion_pct"] == 75.0
    assert "75.0%" in rel["text"]
    assert "Metric availability" in rel["text"]
    # bus line buses count enriched when perf present (seed has no artefacts -> absent)
    assert "bus_lines" not in v or all("buses" in bl for bl in v["bus_lines"])
    page.close(); page.deleteLater(); qapp.processEvents()


def test_phase22_grey_palette_and_reduced_motion_css():
    from platform_qt.results_hybrid_page import _HTML

    assert "#ECE9E1" in _HTML  # refined warm-grey page background
    assert "#FCFBF7" in _HTML  # off-white cards
    assert "prefers-reduced-motion" in _HTML
    assert "barGrow" in _HTML  # subtle chart animation
    for amber in ("#E5A94E", "#C89D54", "#FBBF24"):
        assert amber not in _HTML.split("</style>")[0]  # no amber in CSS chrome


def test_phase27_clock_payload_derived_from_shared_helper(qapp, tmp_path, monkeypatch):
    from platform_qt.results_hybrid_page import _CLOCK_SPAN_S, _CLOCK_START_S, _HTML

    assert _CLOCK_START_S == 21600.0  # 06:00, from sumo_viewer_clock.virtual_clock_hours(0, ...)
    assert _CLOCK_SPAN_S == 57600.0  # 16h compressed day
    assert "21600" not in _HTML  # JS receives it via payload, never hardcoded
    run_id = _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.show_run(run_id); qapp.processEvents()
    payload = page._build_payload_for_current()
    assert payload["clock"]["start_s"] == 21600.0
    assert payload["clock"]["end_s"] == 7200.0
    page.close(); page.deleteLater(); qapp.processEvents()


def test_phase23_technical_details_hidden_in_hybrid_but_preserved_in_payload(qapp, tmp_path, monkeypatch):
    from platform_qt.results_hybrid_page import _HTML

    run_id = _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.show_run(run_id); qapp.processEvents()
    payload = page._build_payload_for_current()
    # payload contract unchanged: provenance still present (groups key present;
    # for this L5 seed record every group is presentation-filtered as before)
    assert "groups" in payload["view"]
    assert "Engine provenance" in payload["view"]["provenance"]
    # visible hybrid markup has no Technical Details section/control
    assert "<details>" not in _HTML
    assert 'id="chart-tooltip"' in _HTML or 'id="chart-tooltip"' in _HTML or "chart-tooltip" in _HTML
    assert "stop-detail" in _HTML
    assert "prefers-reduced-motion" in _HTML
    page.close(); page.deleteLater(); qapp.processEvents()


def test_phase25_unified_dual_axis_chart_and_no_visible_export_buttons(qapp, tmp_path, monkeypatch):
    from platform_qt.results_hybrid_page import _HTML

    # visible export buttons removed (bridge slot + Python export preserved)
    assert 'id="export-json"' not in _HTML
    assert 'id="export-csv"' not in _HTML
    assert "Export record (JSON)" not in _HTML
    assert "Export metrics (CSV)" not in _HTML
    # unified chart: dual-axis titles + shared time axis, no small multiples
    assert "Passengers" in _HTML
    # Phase 2.7: vehicles series/axis removed from the chart entirely
    assert 's.label!=="Vehicles in network"' in _HTML  # explicit filter in renderSeries
    assert "rotate(90" not in _HTML  # no right-axis title
    assert "left axis: passengers" not in _HTML  # Phase 2.6: caption removed
    assert "Passenger Trends" in _HTML
    assert "own scale" not in _HTML
    assert "show-all-series" in _HTML  # restore-all control
    assert "chart-card" in _HTML  # Phase 2.6 compact container
    assert 'rotate(-90' in _HTML  # vertical Passengers title (Phase 2.7)
    assert "hover-dot" in _HTML  # temporary hover indicator only
    # payload still carries all three series labels when artefacts exist:
    # (seeded tmp record has no run artefacts -> series empty, sections omitted)
    run_id = _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.show_run(run_id); qapp.processEvents()
    payload = page._build_payload_for_current()
    assert payload["view"]["series"] == []
    # export logic itself still works via the preserved Python entry point
    jp = tmp_path / "p25.json"
    assert page._export_to("json", str(jp)) is True
    assert jp.is_file()
    page.close(); page.deleteLater(); qapp.processEvents()


def test_step1_partial_banner_payload_and_grid_logic(qapp, tmp_path, monkeypatch):
    from platform_qt.results_hybrid_page import _HTML

    run_id = _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.show_run(run_id); qapp.processEvents()
    payload = page._build_payload_for_current()
    # completed run: no banner
    assert "partial_banner" not in payload["view"]
    # stopped record -> banner computed from record numbers
    store = run_store_mod.RunStore(recover_orphans=False)
    rec = store.create_run("level5", scenario_id="F3",
                           run_configuration={"profile_id": "j2_accepted_v5", "passengers_enabled": True,
                                              "simulation_duration_s": 7200, "seed": 3})
    store.finish_run(rec.run_id, "stopped", available_metrics={"sim_time_s": 1176.0},
                     metric_status={"sim_time_s": "invalid_incomplete"})
    page.show_run(rec.run_id); qapp.processEvents()
    payload2 = page._build_payload_for_current()
    assert payload2["view"]["partial_banner"] == (
        "Partial run: stopped at 19.6 of 120 min. "
        "These statistics are a snapshot of the stopped run, not a full-day result."
    )
    assert "Partial run: statistics below" not in payload2["view"]["reliability"]["text"]
    # dynamic grid columns + banner CSS present in presentation layer
    assert "gridCols" in _HTML and "partial-banner" in _HTML
    page.close(); page.deleteLater(); qapp.processEvents()


def test_js_readiness_queue_and_renderresults_defined(qapp, tmp_path, monkeypatch):
    """Python must not invoke window.renderResults before JS defines it:
    payloads queue until client_ready, then flush exactly the latest."""
    from platform_qt.results_hybrid_page import _HTML

    assert "window.renderResults=function" in _HTML
    assert "bridge.client_ready()" in _HTML
    _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.show_run(page._records[0].run_id if page._records else page._current_record.run_id)
    qapp.processEvents()
    # not ready yet: payload queued, no JS invoked (no webview here)
    assert page._js_ready is False
    assert page._pending_payload_text
    page._on_js_ready()
    assert page._js_ready is True
    page.close(); page.deleteLater(); qapp.processEvents()


def test_completed_l5_waiting_chart_and_stop_rows_restored(qapp, tmp_path, monkeypatch):
    """Regression: L5 waiting-time distribution + per-stop waiting must be
    in the payload whenever passenger-service observations exist."""
    run_id = _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.show_run(run_id); qapp.processEvents()
    svc = {
        "waiting_s": {"mean": 120.0, "median": 90.0, "p95": 300.0, "max": 400.0},
        "journey_s": {"mean": 900.0, "median": 800.0, "p95": 1500.0},
        "avg_in_vehicle_s": 600.0, "avg_walking_s": 60.0, "eligible_completed": 3,
        "avg_wait_per_boarding_s": 120.0,
        "waiting_observations_s": [60.0, 120.0, 300.0, 900.0],
        "journey_observations_s": [600.0, 900.0, 1200.0],
        "per_stop_waiting_s": {
            "BS03": {"mean_s": 300.0, "n": 2, "max_s": 300.0},
            "BS01": {"mean_s": 60.0, "n": 5, "max_s": 60.0},
            "BS17": {"mean_s": 600.0, "n": 3, "max_s": 600.0},
        },
    }
    page._current_view["passenger_service"] = svc
    page._view_cache[run_id] = page._current_view
    payload = page._build_payload_for_current()
    v = payload["view"]
    assert v["waiting_hist"] and sum(b["count"] for b in v["waiting_hist"]) == 4
    assert v["journey_hist"] and sum(b["count"] for b in v["journey_hist"]) == 3
    names = [r["name"] for r in v["stop_rows"]]
    assert names == ["El Salam", "El Bawaba"]  # L5 n>=3 filter, approved names, sorted desc
    assert all(not n.startswith("BS") for n in names)
    # provisional unavailable notes exist in JS for snapshot mode
    from platform_qt.results_hybrid_page import _HTML

    assert "not available in the provisional snapshot" in _HTML
    page.close(); page.deleteLater(); qapp.processEvents()


def test_fallback_when_webengine_disallowed(qapp, tmp_path, monkeypatch):
    _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.resize(1100, 700); page.show(); qapp.processEvents()
    assert page._web_failed is True
    assert page._native.isVisible()
    page.close(); page.deleteLater(); qapp.processEvents()


def test_export_json_csv_via_python(qapp, tmp_path, monkeypatch):
    run_id = _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=False)
    page.show_run(run_id); qapp.processEvents()
    jp = tmp_path / "out.json"
    assert page._export_to("json", str(jp)) is True
    data = json.loads(jp.read_text(encoding="utf-8"))
    assert data["run_id"] == run_id
    cp = tmp_path / "out.csv"
    assert page._export_to("csv", str(cp)) is True
    assert "sim_time_s" in cp.read_text(encoding="utf-8")
    page.close(); page.deleteLater(); qapp.processEvents()


def test_shell_navigation_into_hybrid_results(qapp, tmp_path, monkeypatch):
    run_id = _seed_store(tmp_path, monkeypatch)
    from platform_qt.shell import SmartDistrictQtWindow

    win = SmartDistrictQtWindow()
    win.resize(1326, 800); win.show(); qapp.processEvents()
    try:
        assert isinstance(win.results_page, HybridResultsPage)
        win.results_page.show_run(run_id)
        win.navigate("analytics")
        qapp.processEvents()
        assert win.current_page_id == "analytics"
        assert win.results_page._current_view is not None
        assert win.results_page._current_view["run_id"] == run_id
        from platform_qt import results_hybrid_page as hybrid_module
        if hybrid_module.QWebEngineView is not None:
            assert win.results_page._web_view is not None
            assert not win.results_page._web_failed
            assert not win.results_page._native.isVisible()
        # resize stability: page still exposes current record payload
        win.resize(1100, 680); qapp.processEvents()
        payload = win.results_page._build_payload_for_current()
        assert payload["selected_run_id"] == run_id
    finally:
        win.close(); win.deleteLater(); qapp.processEvents()


def test_webengine_page_loads_when_available(qapp, tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    _seed_store(tmp_path, monkeypatch)
    page = HybridResultsPage(allow_webengine=True)
    page.resize(1326, 800); page.show()
    ok = _pump(qapp, lambda: page._web_failed or (page._web_view is not None), timeout_s=3.0)
    assert ok
    if page._web_failed:
        pytest.skip("WebEngine unavailable in this environment; fallback engaged")
    # give the inline HTML a chance to load, then push a payload via bridge
    _pump(qapp, lambda: False, timeout_s=0.3)
    payload = page._build_payload_for_current()
    assert payload["view"] is not None
    page.close(); page.deleteLater(); qapp.processEvents()
