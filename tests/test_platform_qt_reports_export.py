"""Reports & Export page and CSV export tests (offscreen Qt, no simulation).

Records are created in a temporary run store; nothing touches the real
run database and no SUMO process is started.
"""

from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from platform_qt import theme  # noqa: E402
from platform_qt.reports_export_page import (
    ReportsExportPage,
    csv_columns,
    export_run_to_csv,
)
from platform_qt.shell import SmartDistrictQtWindow  # noqa: E402
from platform_shell.run_store import RunStore  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(theme.build_stylesheet())
    yield app


@pytest.fixture()
def store(tmp_path):
    return RunStore(tmp_path / "runs.sqlite3")


def _completed_record(store, *, scenario_id="HIGH_PASSENGER_DEMAND", metrics=None, metadata=None):
    rec = store.create_run("level5", scenario_id=scenario_id, run_configuration={"seed": 7})
    return store.finish_run(
        rec.run_id,
        "completed",
        available_metrics=metrics
        if metrics is not None
        else {"car_mean_speed_mps": 8.5, "car_mean_wait_s": None, "inserted_total": 120},
        metadata=metadata or {"passenger_summary": {"completed_total": 42}},
    )


def _read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        return list(csv.reader(handle))


# -- CSV core ---------------------------------------------------------------

def test_export_uses_actual_values_and_blanks_missing(store, tmp_path):
    record = _completed_record(store)
    dest = tmp_path / "out.csv"
    export_run_to_csv(record, dest)

    rows = _read_csv(dest)
    assert rows[0] == csv_columns()
    assert len(rows) == 2
    row = dict(zip(rows[0], rows[1]))
    assert row["Run ID"] == record.run_id
    assert row["Scenario"] == "High Passenger Demand"
    assert row["Status"] == "Completed"
    assert row["Started (UTC)"] == record.started_at_utc
    assert row["Duration (s)"] not in ("", None)
    headers = rows[0]
    speed = row["Average car speed (at end)"]
    assert speed == "8.5"
    # Unavailable metric stays blank -- never fabricated as zero.
    assert row["Average car waiting (at end)"] == ""
    assert row["Passengers completed"] == "42"
    # Metric absent from this record entirely is blank too.
    assert row["Peak passenger queue"] == ""


def test_export_refuses_silent_overwrite(store, tmp_path):
    record = _completed_record(store)
    dest = tmp_path / "out.csv"
    export_run_to_csv(record, dest)
    before = dest.read_bytes()
    with pytest.raises(FileExistsError):
        export_run_to_csv(record, dest)
    assert dest.read_bytes() == before
    # Explicit overwrite is honored.
    export_run_to_csv(record, dest, overwrite=True)


def test_export_rejects_missing_record(tmp_path):
    with pytest.raises(ValueError):
        export_run_to_csv(None, tmp_path / "out.csv")


def test_export_preserves_unicode_and_special_characters(store, tmp_path):
    weird = 'Sc\u00e9nario, "Sp\u00e9cial" \\ test'
    record = _completed_record(store, scenario_id=weird)
    dest = tmp_path / "unicode.csv"
    export_run_to_csv(record, dest)
    rows = _read_csv(dest)
    assert dict(zip(rows[0], rows[1]))["Scenario"] == weird


def test_export_write_failure_raises_oserror(store, tmp_path):
    record = _completed_record(store)
    with pytest.raises(OSError):
        export_run_to_csv(record, tmp_path, overwrite=True)  # a directory


# -- Page behaviour -----------------------------------------------------------

def test_empty_store_page_is_honest(qapp, store):
    page = ReportsExportPage(store_factory=lambda: store)
    page.show()
    qapp.processEvents()
    assert page.run_combo.currentData() is None
    assert not page.export_button.isEnabled()
    assert "No completed runs" in page.status_label.text()
    assert page.export_selected() is False
    assert "No completed run is available" in page.status_label.text()
    page.close()


def test_page_export_cancel_is_harmless(qapp, store, tmp_path, monkeypatch):
    _completed_record(store)
    page = ReportsExportPage(store_factory=lambda: store)
    page.show()
    qapp.processEvents()
    assert page.export_button.isEnabled()
    monkeypatch.setattr(
        "platform_qt.reports_export_page.QFileDialog.getSaveFileName",
        staticmethod(lambda *a, **k: ("", "")),
    )
    assert page.export_selected() is False
    assert "cancelled" in page.status_label.text().lower()
    assert [p for p in tmp_path.iterdir() if p.suffix == ".csv"] == []
    page.close()


def test_page_export_success_and_failure_reporting(qapp, store, tmp_path, monkeypatch):
    _completed_record(store)
    page = ReportsExportPage(store_factory=lambda: store)
    page.show()
    qapp.processEvents()

    dest = tmp_path / "my-run.csv"
    monkeypatch.setattr(
        "platform_qt.reports_export_page.QFileDialog.getSaveFileName",
        staticmethod(lambda *a, **k: (str(dest), "CSV files (*.csv)")),
    )
    assert page.export_selected() is True
    assert dest.is_file()
    assert "my-run.csv" in page.status_label.text()
    rows = _read_csv(dest)
    assert rows[0] == csv_columns()
    assert dict(zip(rows[0], rows[1]))["Passengers completed"] == "42"

    # A destination that cannot be written reports failure, not success.
    monkeypatch.setattr(
        "platform_qt.reports_export_page.QFileDialog.getSaveFileName",
        staticmethod(lambda *a, **k: (str(tmp_path), "CSV files (*.csv)")),
    )
    assert page.export_selected() is False
    assert "Export failed" in page.status_label.text()
    page.close()


# -- Navigation -----------------------------------------------------------------

def test_reports_navigation_opens_real_export_page(qapp):
    window = SmartDistrictQtWindow()
    window.show()
    qapp.processEvents()
    try:
        window.navigate("reports")
        qapp.processEvents()
        assert window.current_page_id == "reports"
        assert isinstance(window.reports_page, ReportsExportPage)
        assert window._stack.currentWidget() is window._stack_widgets["reports"]
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()


def test_simulation_opens_scenario_center_directly_without_catalog(qapp):
    window = SmartDistrictQtWindow()
    window.show()
    qapp.processEvents()
    try:
        window.navigate("simulation")
        qapp.processEvents()
        page = window.simulation_page
        assert page.at_scenario_center()
        assert not hasattr(page, "catalog")
        visible = " ".join(
            w.text() for w in page.findChildren(type(page.center.launch_button)) if w.isVisible()
        )
        assert "not migrated" not in visible
        assert "Open level" not in visible
    finally:
        window.close()
        window.deleteLater()
        qapp.processEvents()
