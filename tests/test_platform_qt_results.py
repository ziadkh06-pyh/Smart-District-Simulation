"""Qt Results Dashboard (Phase 3): parity, integrity, charts, isolation."""

from __future__ import annotations

import os
import statistics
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

from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


def _imports():
    from platform_qt._bundle import load_platform_module
    from platform_qt.results_page import (
        ResultsPage,
        journey_breakdown_segments,
        prepare_stop_rows,
    )

    rr = load_platform_module("run_results")
    rs = load_platform_module("run_store")
    return rr, rs, ResultsPage, prepare_stop_rows, journey_breakdown_segments


def _record(level, status, metrics, mstatus=None, meta=None, cfg=None, scen="S3", run_id="qt-probe"):
    rr, rs, *_ = _imports()
    return rs.RunRecord(
        run_id=run_id, level_id=level, scenario_id=scen, completion_status=status,
        run_configuration=cfg or {}, metadata=meta or {}, available_metrics=metrics,
        metric_status=mstatus or {}, started_at_utc="2026-01-01T00:00:00+00:00", duration_s=12.0,
    )


SVC = {
    "waiting_s": {"mean": 120.0, "median": 90.0, "p95": 300.0, "max": 400.0},
    "journey_s": {"mean": 900.0, "median": 800.0, "p95": 1500.0},
    "avg_in_vehicle_s": 600.0, "avg_walking_s": 60.0, "eligible_completed": 3,
    "waiting_observations_s": [60.0, 120.0, 300.0],
    "journey_observations_s": [600.0, 900.0, 1200.0],
    "per_stop_waiting_s": {
        "BS03": {"mean_s": 300.0, "n": 2, "max_s": 300.0},
        "BS01": {"mean_s": 60.0, "n": 5, "max_s": 60.0},
        "BS17": {"mean_s": 600.0, "n": 3, "max_s": 600.0},
    },
}


def _l5_record(status="completed", sim_time=7200, states=None):
    return _record(
        "level5", status,
        {"sim_time_s": sim_time, "inserted_total": 1000, "arrived_total": 900,
         "active_cars": 90, "active_buses": 10, "collisions_total": 0, "peak_waiting_queue": 4},
        mstatus=states or {},
        cfg={"profile_id": "j2_accepted_v5", "passengers_enabled": True,
             "simulation_duration_s": 7200, "seed": 42},
        meta={"passenger_summary": {
            "departed_total": 4, "completed_total": 3, "failed_removed_total": 1,
            "still_waiting_at_end": 0, "still_onboard_at_end": 0, "still_walking_at_end": 0,
            "completed_avg_journey_s": 900.0, "completed_avg_wait_s": 240.0,
            "reconciliation_complete": True}},
        scen="F3",
    )


def _all_text(page) -> str:
    texts = [w.text() for w in page.findChildren(QLabel) if w.text()]
    texts += [w.text() for w in page.findChildren(QPushButton) if w.text()]
    return "\n".join(texts)


def test_extracted_helper_parity_against_tk_class():
    """Shared helpers in run_results match the Tk class delegations."""
    rr, _rs, _P, _prep, _seg = _imports()
    from platform_shell.pages import AnalyticsDashboardPage as TkPage

    rec = _l5_record()
    view = rr.build_run_view(rec)
    assert rr.passenger_hero_values(view, SVC) == TkPage._passenger_hero_values(view, SVC)
    assert rr.concise_findings(view, SVC) == TkPage._concise_findings(view, SVC)
    assert rr.stop_waiting_rows(SVC) == TkPage._stop_waiting_rows(SVC)
    assert rr.top_stop_rows(SVC) == TkPage._top_stop_rows(SVC)
    assert rr.waiting_histogram_bins([0, 60, 120, 121, 300, 721]) == TkPage._waiting_histogram_bins([0, 60, 120, 121, 300, 721])
    assert rr.journey_histogram_bins([60.0, 120.0]) == TkPage._journey_histogram_bins([60.0, 120.0])
    assert rr.format_minutes(90) == TkPage._fmt_min(90) == "1.5 min"
    assert rr.format_minutes(None) == "Unavailable"
    assert rr.stop_display_name("BS17") == "El Salam"


def test_completed_l5_hero_and_no_bs_ids(qapp):
    rr, _rs, ResultsPage, _prep, _seg = _imports()
    page = ResultsPage()
    page._show_record(_l5_record())
    qapp.processEvents()
    text = _all_text(page)
    assert "Completed" in text
    assert "Normal Day" in text or "F3" in text  # scenario label via shared model
    assert "Unavailable" not in text.split("AVG WAITING TIME")[1].split("AVG JOURNEY")[0] if "AVG WAITING TIME" in text else True
    import re
    assert not re.search(r"BS\d{2}", text), text[:2000]
    hero = rr.passenger_hero_values(rr.build_run_view(_l5_record()), SVC)
    assert hero["avg_wait_s"] == 120.0 and hero["completion_rate_pct"] == 75.0


def test_stopped_and_failed_states_visible(qapp):
    _rr, _rs, ResultsPage, _prep, _seg = _imports()
    page = ResultsPage()
    page._show_record(_l5_record(status="stopped", sim_time=3600,
                                  states={"sim_time_s": "invalid_incomplete"}))
    qapp.processEvents()
    text = _all_text(page)
    assert "Stopped — Partial" in text
    assert "Stopped at 60.0 of 120 min" in text

    page._show_record(_record("level5", "failed", {"sim_time_s": None},
                              mstatus={"sim_time_s": "invalid_failed"}, scen="F3",
                              run_id="qt-probe-failed"))
    qapp.processEvents()
    assert "Failed" in _all_text(page)


def test_missing_vs_genuine_zero_and_l4_not_simulated(qapp):
    rr, _rs, ResultsPage, _prep, _seg = _imports()
    page = ResultsPage()
    rec = _l5_record()
    view = rr.build_run_view(rec)
    cards = {c["key"]: c for g in view["groups"] for c in g["cards"]}
    assert cards["collisions_total"]["raw"] == 0  # genuine zero preserved
    assert cards["collisions_total"]["display"] == "0"
    missing = cards.get("teleports_total")
    assert missing is None or missing["display"] == "Unavailable"

    l4 = _record("x_junction", "completed",
                {"completed_trips": 5, "departed_trips_by_time": 6, "avg_signal_wait_s": 42.0},
                cfg={"model": "deterministic_timetable", "horizon_min": 120})
    l4view = rr.build_run_view(l4)
    pax = [c for g in l4view["groups"] if g["title"] == "Passenger Demand" for c in g["cards"]]
    assert pax and all(c["display"] == "Not simulated" for c in pax)
    page._show_record(l4)
    qapp.processEvents()
    assert "Not simulated" in _all_text(page)


def test_stop_rows_top5_viewall_and_l5_eligibility():
    _rr, _rs, _P, prepare_stop_rows, _seg = _imports()
    rows_l5 = prepare_stop_rows(SVC, is_l5=True)
    # BS03 (n=2) filtered for L5; sorted by mean desc; approved names only
    assert [r[0] for r in rows_l5] == ["El Salam", "El Bawaba"]
    rows13 = prepare_stop_rows(SVC, is_l5=False)
    assert [r[0] for r in rows13] == ["El Salam", "El Gamea", "El Bawaba"]
    assert rows13[0][1] == 10.0  # 600s -> 10 min


def test_journey_breakdown_missing_component():
    _rr, _rs, _P, _prep, journey_breakdown_segments = _imports()
    full = {"avg_wait_s": 120.0, "avg_in_vehicle_s": 600.0, "avg_walking_s": 60.0, "avg_journey_s": 900.0}
    segs = journey_breakdown_segments(full)
    assert segs is not None and segs[0][0] == "Waiting"
    assert sum(s[3] for s in segs) == 100
    assert journey_breakdown_segments({**full, "avg_walking_s": None}) is None


def test_histogram_bins_sum_to_population():
    rr, *_ = _imports()
    wb = rr.waiting_histogram_bins(SVC["waiting_observations_s"])
    assert sum(c for _l, c, _p in wb) == 3
    jb = rr.journey_histogram_bins(SVC["journey_observations_s"])
    assert sum(c for _l, c in jb) == 3


def test_empty_store_and_refresh(qapp, tmp_path, monkeypatch):
    _rr, rs, ResultsPage, _prep, _seg = _imports()
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "empty.sqlite3"))
    page = ResultsPage()
    qapp.processEvents()
    assert "No recorded runs yet" in _all_text(page)
    # refresh after a record appears in the same store
    store = rs.RunStore(recover_orphans=False)
    store.create_run("level5", scenario_id="F3", run_configuration={"simulation_duration_s": 7200})
    page.refresh()
    qapp.processEvents()
    assert _all_text(page)
    assert page._run_list.count() == 1


def test_show_run_exact_and_missing(qapp, tmp_path, monkeypatch):
    _rr, rs, ResultsPage, _prep, _seg = _imports()
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "show.sqlite3"))
    store = rs.RunStore(recover_orphans=False)
    rec = store.create_run(
        "level5", scenario_id="F3",
        run_configuration={"profile_id": "j2_accepted_v5", "passengers_enabled": True,
                           "simulation_duration_s": 7200, "seed": 1},
        metadata={"passenger_summary": {"departed_total": 1, "completed_total": 1}},
    )
    store.finish_run(rec.run_id, "completed", available_metrics={"sim_time_s": 7200},
                     metric_status={"sim_time_s": "available"})
    page = ResultsPage()
    page.show_run(rec.run_id)
    qapp.processEvents()
    assert "Completed" in _all_text(page)
    page.show_run("no-such-run-id")
    qapp.processEvents()
    assert "could not be loaded" in _all_text(page)


def test_export_json_csv_compatibility(qapp, tmp_path):
    rr, _rs, ResultsPage, _prep, _seg = _imports()
    rec = _l5_record()
    view = rr.build_run_view(rec)
    jp = tmp_path / "r.json"
    rr.export_record_json(rec, jp)
    import json as _json
    data = _json.loads(jp.read_text(encoding="utf-8"))
    assert data["run_id"] == rec.run_id and data["available_metrics"]["sim_time_s"] == 7200
    cp = tmp_path / "r.csv"
    rr.export_metrics_csv(rec, view, cp)
    text = cp.read_text(encoding="utf-8")
    assert "metric_key,label,value,unit,state,note" in text
    assert "sim_time_s" in text


def test_shell_navigation_analytics(qapp):
    from platform_qt.shell import SmartDistrictQtWindow

    win = SmartDistrictQtWindow()
    try:
        win.navigate("analytics")
        qapp.processEvents()
        from platform_qt.results_page import ResultsPage as RP
        from platform_qt.results_hybrid_page import HybridResultsPage

        # Hybrid pilot: shell hosts the hybrid page wrapping the native one
        assert isinstance(win.pages["analytics"], HybridResultsPage)
        assert isinstance(win.pages["analytics"]._native, RP)
        assert win._stack.currentWidget() is win.pages["analytics"]
        # Transit page still functional (Phase 2 intact)
        win.navigate("transit")
        qapp.processEvents()
        assert win._stack.currentWidget() is win.pages["transit"]
    finally:
        win.close()
        win.deleteLater()


def test_collisions_not_promoted_anywhere_visible(qapp):
    _rr, _rs, ResultsPage, _prep, _seg = _imports()
    page = ResultsPage()
    page._show_record(_l5_record())
    qapp.processEvents()
    # Phase 3.1: Safety Diagnostics (incl. Collisions) is not rendered in
    # the visible dashboard at all; Technical Details toggle still exists.
    assert "Collision" not in _all_text(page)
    assert any("Technical Details" in b.text() for b in page.findChildren(QPushButton))


def test_phase31_hidden_sections_absent_but_data_and_exports_intact(qapp, tmp_path):
    rr, _rs, ResultsPage, _prep, _seg = _imports()
    page = ResultsPage()
    rec = _l5_record()
    page._show_record(rec)
    qapp.processEvents()
    text = _all_text(page)
    for absent in (
        "TRAFFIC FLOW (SECONDARY)",
        "conservation verified for this record",
        "SAFETY DIAGNOSTICS",
        "Vehicles Inserted",
        "Vehicles Arrived",
        "Simulation Time Reached",
        "Cars in Network",
        "Buses in Network",
        "Mean Car Speed",
        "Mean Car Waiting Time",
        "Collisions",
        "Teleports",
        "Passenger-seconds",
        "Avg ride",
        "Avg trip speed",
        "Trip duration",
    ):
        assert absent not in text, absent
    # Useful passenger KPIs remain visible (chart sections require
    # artefacts, covered by the artefact-backed screenshot validation)
    for present in ("AVG WAITING TIME", "COMPLETED JOURNEYS", "Technical Details"):
        assert present in text, present
    # Source data + exports unchanged (presentation-only hiding)
    view = rr.build_run_view(rec)
    titles = [g["title"] for g in view["groups"]]
    assert "Traffic" in titles and "Safety" in titles
    cp = tmp_path / "m.csv"
    rr.export_metrics_csv(rec, view, cp)
    csv_text = cp.read_text(encoding="utf-8")
    assert "inserted_total" in csv_text and "collisions_total" in csv_text
    jp = tmp_path / "r.json"
    rr.export_record_json(rec, jp)
    assert "collisions_total" in jp.read_text(encoding="utf-8")


def test_record_switch_clears_previous_and_viewall_toggle(qapp):
    _rr, _rs, ResultsPage, _prep, _seg = _imports()
    page = ResultsPage()
    page._show_record(_l5_record())
    qapp.processEvents()
    assert "AVG WAITING TIME" in _all_text(page)
    # artifact record must not leave previous hero/chart widgets behind
    artifact = _record("x_junction", "completed", {"completed_trips": 1},
                       cfg={"horizon_min": 120}, scen="S0", run_id="qt-probe-artifact")
    page._show_record(artifact)
    qapp.processEvents()
    text = _all_text(page)
    assert "Excluded Artefact" in text
    assert "43fddc" not in text
    assert "AVG WAITING TIME" not in text
    # back to L5: View All toggle expands and stays expanded after re-render
    page._show_record(_l5_record())
    qapp.processEvents()
    page._toggle_stop_chart()
    qapp.processEvents()
    assert page._stop_chart_expanded is True
    # (synthetic record has no artefacts -> no stop chart/toggle rendered;
    # Top5/ViewAll rendering itself is covered by prepare_stop_rows tests
    # and the artefact-backed screenshot in visual validation)


def test_phase32_hidden_sections_absent_but_data_intact(qapp, tmp_path):
    rr, _rs, ResultsPage, _prep, _seg = _imports()
    page = ResultsPage()
    rec = _l5_record()
    page._show_record(rec)
    qapp.processEvents()
    text = _all_text(page)
    for absent in (
        "Peak Waiting Queue",
        "Peak Bus Occupancy",
        "Mean Step Callback Duration",
        "95th-Percentile Step Duration",
        "Passenger Query Overhead",
        "Passenger Tracker Overhead",
        "Departed Passengers (cumulative)",
        "Failed / Removed Passengers",
        "Still Waiting (at end)",
        "Still Onboard (at end)",
        "Still Walking (at end)",
        "Average Journey Time (completed)",
        "Average Waiting Time (completed)",
        "Passenger Accounting Reconciled",
        "Derived — Passenger Cohort Completion Rate",
        "Engine provenance",
        "Run ID:",
        "Wall duration",
    ):
        assert absent not in text, absent
    # view-model + exports still carry everything (presentation-only)
    view = rr.build_run_view(rec)
    titles = [g["title"] for g in view["groups"]]
    for t in ("Passenger Peaks", "Technical Overheads", "Passenger Accounting"):
        assert t in titles
    cp = tmp_path / "m32.csv"
    rr.export_metrics_csv(rec, view, cp)
    csv_text = cp.read_text(encoding="utf-8")
    for key in ("peak_waiting_queue", "departed_total", "completed_avg_wait_s", "tracker_overhead_s"):
        assert key in csv_text, key
    assert view["provenance_engine"] is not None
    assert rr.passenger_hero_values(view, None)["completed"] == 3


def test_phase32_toggle_states_and_button_styles(qapp):
    from platform_qt import theme

    _rr, _rs, ResultsPage, _prep, _seg = _imports()
    sheet = theme.build_stylesheet()
    for rule in ("SecondaryButton:hover", "SecondaryButton:pressed",
                 "SecondaryButton:disabled", "SecondaryButton:focus",
                 'SecondaryButton[active="true"]', "QListWidget#RunList::item:selected",
                 "QListWidget#RunList::item:hover", "QComboBox:focus"):
        assert rule in sheet, rule

    page = ResultsPage()
    page.resize(1100, 700)
    page.show()
    qapp.processEvents()
    # Browse toggle: persistent active indication flips with state
    assert page._browse_btn.property("active") in (None, "false")
    page._browse_btn.click()
    qapp.processEvents()
    assert page._browse_btn.property("active") == "true"
    assert page._list_panel.isVisible()
    page._browse_btn.click()
    qapp.processEvents()
    assert page._browse_btn.property("active") == "false"
    # Keyboard focus indication path: button accepts and shows focus
    page._browse_btn.setFocus()
    qapp.processEvents()
    assert page._browse_btn.hasFocus()
    # Disabled appearance state is style-driven; verify property/style rule
    page._browse_btn.setEnabled(False)
    qapp.processEvents()
    assert not page._browse_btn.isEnabled()
    page._browse_btn.setEnabled(True)


def test_phase32_technical_details_toggle_active_state(qapp):
    _rr, _rs, ResultsPage, _prep, _seg = _imports()
    page = ResultsPage()
    page._show_record(_l5_record())
    qapp.processEvents()
    btn = next(b for b in page.findChildren(QPushButton) if b.text().startswith("Technical Details"))
    assert btn.property("active") in (None, "false")
    btn.click()
    qapp.processEvents()
    assert "▾" in btn.text()
    assert btn.property("active") == "true"
    btn.click()
    qapp.processEvents()
    assert btn.property("active") == "false"


def test_phase32_run_list_selection_highlight(qapp, tmp_path, monkeypatch):
    _rr, rs, ResultsPage, _prep, _seg = _imports()
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "sel.sqlite3"))
    store = rs.RunStore(recover_orphans=False)
    for i in range(2):
        r = store.create_run("level5", scenario_id="F3",
                             run_configuration={"simulation_duration_s": 7200, "seed": i})
        store.finish_run(r.run_id, "completed", available_metrics={"sim_time_s": 7200},
                         metric_status={"sim_time_s": "available"})
    page = ResultsPage()
    page.resize(1100, 700)
    page.show()
    page._toggle_browse()
    qapp.processEvents()
    assert page._run_list.objectName() == "RunList"
    assert page._run_list.count() == 2
    page._run_list.setCurrentRow(1)
    qapp.processEvents()
    assert page._run_list.currentRow() == 1
    item = page._run_list.item(1)
    assert item is not None and item.isSelected()


def test_phase32_viewall_toggle_active_with_service_data(qapp):
    rr, _rs, ResultsPage, _prep, _seg = _imports()
    page = ResultsPage()
    rec = _l5_record()
    view = rr.build_run_view(rec)
    view["passenger_service"] = SVC  # inject prepared model (cache path)
    page._view_cache[rec.run_id] = view
    page._show_record(rec)
    qapp.processEvents()
    btn = next((b for b in page.findChildren(QPushButton) if b.text() == "View All Stops"), None)
    assert btn is not None
    assert btn.property("active") == "false"
    btn.click()
    qapp.processEvents()
    assert page._stop_chart_expanded is True
    btn2 = next(b for b in page.findChildren(QPushButton) if b.text() == "Show Top 5 Only")
    assert btn2.property("active") == "true"


def test_no_tkinter_imported_by_qt_results_subprocess():
    code = (
        "import sys; sys.path.insert(0, r'" + str(ROOT) + "'); "
        "import platform_qt.results_page, platform_qt.results_charts; "
        "assert 'tkinter' not in sys.modules, 'tkinter leaked into Qt results'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen",
             "SMART_DISTRICT_RUN_STORE_PATH": str(ROOT / "outputs" / "nonexistent_probe.sqlite3")},
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert statistics.median([1]) == 1  # keep statistics import used
