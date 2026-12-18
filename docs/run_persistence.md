# Run persistence paths

- Desktop application runs are stored in `outputs/application_runs/run_store.sqlite3`.
- Pytest runs receive a per-test database at `tmp_path/test_run_store.sqlite3` through `tests/conftest.py`. The same path can be selected outside pytest with `SMART_DISTRICT_RUN_STORE_PATH`.
- `outputs/run_store.sqlite3` is the earlier P2.5 test artifact. It contains synthetic records and is intentionally preserved; it is not the desktop application's default store.

The SQLite `user_version` field records the store schema version. Run records are retrieved through `RunStore.list_runs()` and `RunStore.get_run()`.
