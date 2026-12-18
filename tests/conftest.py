"""Keep every pytest-created run record out of the desktop persistence store."""

import pytest


@pytest.fixture(autouse=True)
def isolate_run_store_path(tmp_path, monkeypatch):
    monkeypatch.setenv("SMART_DISTRICT_RUN_STORE_PATH", str(tmp_path / "test_run_store.sqlite3"))
