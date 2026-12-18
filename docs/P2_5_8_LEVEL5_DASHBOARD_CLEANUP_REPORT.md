# P2.5.8 — Level 5 Dashboard Cleanup Report

**Final status: READY FOR MANUAL ACCEPTANCE**

The Level 5 sidebar now contains the requested scenario/time/status/bus summary, passenger overview, stop queue detail, vehicle occupancy detail, and B1/B2/B3 service rows. The removed traffic widgets and redundant headings are no longer constructed in the Level 5 presentation. The remaining content fits the focused compact-height fixture, so the sidebar scroll wrapper has also been removed.

## Changes

### Before

The Level 5 sidebar included a `Traffic and Signals` section with Network Profile, Cars in Network, Average Car Speed, Average Bus Speed, Vehicles below 0.3 m/s, and Signal Controllers. It also included a redundant `Live Monitor` heading and an `Onboard not individually identified` row. These items used space below the passenger and bus information.

### After

The Level 5 hierarchy is:

1. Scenario display name and compact READY/RUNNING status header.
2. Simulation Time and Buses in Network.
3. Passenger Overview with four large cards in a two-column grid: waiting, onboard, estimated walking, and current average waiting time.
4. Compact passenger reconciliation status, separate from the four cards.
5. Waiting Passengers by Stop.
6. Onboard Passengers by Bus.
7. Bus Line Operations with B1, B2, and B3.

The dark graphite palette and original passenger snapshot bindings remain. Unknown/missing values retain em-dash semantics; the adapter’s stop IDs, vehicle IDs, estimates, and counts were not changed. The removed labels have no widget constructors in `_build_level5_status`. Since the remaining content fits the compact-height test viewport, the Level 5 scroll canvas and scrollbar were removed rather than retained without a need.

## Files changed

Authored files:

- `platform_shell/live_dashboard.py` — removed Level 5-only traffic widgets, extra unknown-occupancy row, redundant `Live Monitor` label, and now-unneeded Level 5 scroll wrapper. The corridor and Level 4 dashboard branches were left unchanged.
- `tests/test_platform_shell.py` — asserted retained/removal labels, live passenger bindings, compact-height fit, and Level 1–4 dashboard mode separation.
- `tests/test_level5_dashboard_presentation.py` — added a headless source-level guard for the requested Level 5 sections and removed traffic labels.
- `docs/P2_5_8_LEVEL5_DASHBOARD_CLEANUP_REPORT.md` — this report.

Generated test artifacts updated by Python/pytest:

- `platform_shell/__pycache__/live_dashboard.cpython-314.pyc`
- `tests/__pycache__/test_platform_shell.cpython-314-pytest-8.4.2.pyc`
- `tests/__pycache__/test_level5_dashboard_presentation.cpython-314-pytest-8.4.2.pyc`
- `.pytest_cache/v/cache/nodeids`
- `.pytest_cache/v/cache/lastfailed`

`platform_shell/level5_adapter.py`, simulation/worker files, network renderer, scenario data, and database/run-output files were not modified.

## Passenger bindings and ON/OFF behavior

The existing adapter snapshot-to-dashboard binding was preserved. The passing Level 5 dashboard integration test verified Passenger OFF and stale-value clearing, unavailable versus observed-zero handling, synthetic Passenger ON values, stop-ID formatting, vehicle-ID occupancy formatting, and reconciliation status. The four requested metric labels and the stop, occupancy, and line sections remain constructed. No live SUMO run was used as evidence.

## Compact and larger layout checks

`test_zzzz_level5_dashboard_fits_compact_and_large_heights` passed. In its 1328×695 fixture, the 320-pixel dashboard’s requested height was below available height, no Level 5 canvas or scrollbar was constructed, Passenger Overview remained present, and the removed traffic labels were absent. The test also checked its larger geometry and that the Level 1–4 modes do not gain a canvas or scrollbar.

No application screenshot was captured. The prior P2.5.7 desktop inspection established that opening Level 5 can start SUMO automatically even when Start is not pressed. Under this stage’s instruction, Level 5 was not opened. The compact and larger geometry checks used the isolated Tk test fixture instead.

## Tests

Pytest’s autouse `tests/conftest.py` fixture redirects `SMART_DISTRICT_RUN_STORE_PATH` to a temporary database per test. Only focused tests were run.

| Command | Result |
|---|---:|
| `python3.14 -m py_compile platform_shell/live_dashboard.py` | Passed |
| `python3.14 -m pytest tests/test_level5_dashboard_presentation.py -q` | 4 passed |
| `python3.14 -m pytest tests/test_platform_shell.py::PlatformShellTests::test_zzzz_level5_passenger_live_dashboard_integration -q` | 1 passed |
| `python3.14 -m pytest tests/test_platform_shell.py::PlatformShellTests::test_zzzz_level5_dashboard_fits_compact_and_large_heights -q` | 1 passed |

The broader `test_z_levels_one_to_four_mount_real_visualizations_and_cleanup_on_navigation` did not run: Windows Tcl/Tk terminated with fatal exception `0xC0000008` at `Tk()` initialization, before test assertions. The passing Level 5 dashboard integration test separately instantiated corridor and Level 4 dashboard modes and confirmed those modes did not receive the Passenger Overview or Level 5-only widget structure. No full platform-shell or full visualization suite was run.

The compact-fit test was first run while it still expected a scroll canvas after the traffic rows had been removed; that assertion failed because the content fit. The test was then updated to assert compact fit and absence of the unnecessary scroll wrapper, and it passed. A later `Tk()` initialization attempt hit the same fatal exception; a subsequent isolated rerun passed.

## Database, run outputs, and simulation safety

Application database checks before and after testing were read-only:

- Path: `outputs/application_runs/run_store.sqlite3`
- SHA-256 before and after: `5AF4D16857FA5BB866EC052DC1DDEFC01467F3242B4C34B3E7C1D28AC72BA373`
- Row count before and after: 15
- SQLite integrity after: `ok`

No Level 5 application workspace was opened, no Start control was used, and no SUMO/TraCI process was launched in P2.5.8. The prior P2.5.7-generated run-output folders were left untouched. The canonical repository was not accessed.

## Acceptance note

Implementation and focused isolated checks are ready for manual acceptance. Manual visual review is still needed because the application’s Level 5 view was intentionally not opened under the no-SUMO constraint. No P2.6 or P2.7 work was started.
