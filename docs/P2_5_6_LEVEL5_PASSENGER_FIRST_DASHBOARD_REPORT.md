# Stage P2.5.6 — Level 5 Passenger-First Dashboard Report

**Workspace:** `D:\unified_urban_simulation_ui_b`  
**Canonical repository:** `D:\unified_urban_simulation` (not accessed)  
**Status:** Passenger-first dashboard changes are present and the focused Level 5 Tk integration test passed. Stage integrity is **not clean**: the full platform-shell test run wrote six records to the persistent application database through existing lifecycle hooks. Two other rows appeared in that database with a separate process ID and SUMO run directories. The database was not altered further. A full urban visualization run also remains blocked by a Windows Tk fatal exception in a separate Level 4 GUI test. No screenshot or manual desktop acceptance was performed.

## Before and After

Before, the Level 5 sidebar used a 220–240 px panel. Its top KPI grid gave cars and stopped vehicles the same emphasis as simulation time and bus count. Four passenger tiles, reconciliation status, wait time, stop queues, and bus occupancy then competed for the remaining narrow space. Stop and bus detail values were compressed into colon-delimited strings such as `BS03:5` and `B3_1:5`.

After, Level 5 uses a 320 px panel with a 280 px responsive minimum. The compact header shows scenario name, simulation time, run status, and buses in the network. The four large passenger values are waiting, onboard, estimated walking, and current average waiting time. Reconciliation appears on its own small status row with explanatory help. Stop queues and onboard counts have separate sections with explicit identifiers and counts. B1/B2/B3 service details are separate from passenger occupancy. Car counts, speed, stopped-vehicle count, network profile, and signal status are retained in a lower-priority traffic section. Levels 1–4 keep their previous dashboard widths and layout branches.

The network renderer and its geometry, vehicle animation, camera behavior, routes, signals, and simulation calculations were not changed. The existing unresolved bus-line fallback `0 (at stop) · —` is preserved.

## Source and Meaning of Displayed Values

| Display | Source and meaning |
|---|---|
| Scenario name | The original scenario ID in `app.scenario_var` is mapped for display by `scenario_display_label`; the ID itself is unchanged. |
| Simulation time | `app.stat_time_var`, updated from `LiveSimulationSnapshot.sim_time_s`. |
| Simulation status | `app.status_var`, mapped to the existing READY/STARTING/RUNNING/PAUSED/FINISHED/STOPPED/ERROR status presentation. |
| Buses in network | `LiveSimulationSnapshot.active_buses`, the live worker’s count of active bus vehicles. |
| Passengers waiting at stops | `LivePassengerSnapshot.waiting_pax`, derived by `PassengerTracker.update` from the observed waiting-person sets. `None` remains unavailable; observed zero remains `0`. |
| Passengers on buses | `LivePassengerSnapshot.onboard_pax`, combining identified onboard people with any aggregate occupancy not already represented by identified IDs. |
| Walking passengers | `LivePassengerSnapshot.walking_pax`. The current worker supplies active, waiting, and onboard observations but no explicit walking-person IDs; the tracker derives this value as `active − waiting − onboard` when those inputs are valid. The UI therefore labels it **Estimated** and provides the calculation in a tooltip. |
| Current average waiting time | `LivePassengerSnapshot.live_avg_wait_s`: mean elapsed wait for people currently waiting, using the tracker’s wait-start timestamps. A missing valid value displays as `—`; completed-passenger averages are not substituted. |
| Onboard passengers not individually identified | `LivePassengerSnapshot.unknown_onboard_pax`, the aggregate occupancy portion without individual passenger IDs. |
| Waiting passengers by stop | `waiting_by_stop`, collected by `collect_passenger_observation` using `busstop.getPersonIDs` for stop IDs from `_load_stop_ids`. The adapter sorts positive counts descending, shows up to three, and retains the actual stop IDs. No stop names are invented. |
| Onboard passengers by bus | `onboard_by_bus`, produced by the tracker from bus passenger IDs and/or aggregate occupancy. The adapter displays actual vehicle IDs separately from passenger counts; aggregate-only occupancy says per-bus counts are unavailable. |
| B1/B2/B3 service rows | Worker `bus_line_status` and viewer `stat_b1_var`/`stat_b2_var`/`stat_b3_var`: active buses and the line’s average speed. The adapter states these as “in service” and “avg speed.” When no bus is active, existing schedule/idle states and the unresolved fallback remain. These rows are not passenger occupancy. |
| Cars in network | `LiveSimulationSnapshot.active_cars`. |
| Average car speed | `LiveSimulationSnapshot.car_mean_speed_mps`, calculated from observed car speeds by `extract_live_snapshot`. |
| Average bus speed | Calculated from bus speeds in the current vehicle snapshot; the existing weighted `bus_line_status` fallback is used when individual bus frames are absent. |
| Vehicles below 0.3 m/s | Count of actual snapshot vehicles whose observed speed is below 0.3 m/s. When no vehicles are active, zero is shown; when the snapshot cannot support the count, it remains unavailable. |
| Signal-controller status | Existing adapter summary from snapshot controller states, with profile-based fixed-time/adaptive readiness when no snapshot exists. |
| Network profile | Existing `app.stat_profile_var`, moved to the lower-priority section to make scenario name explicit in the header. |

### Identifier audit

- The source loads stop IDs such as `BS02`, `BS03`, and `BS04`; it does not define stop identifiers `B502`, `B503`, or `B504`. The old format `BS03:5` means stop `BS03` with five waiting passengers. A compact rendering could make the colon and `S` difficult to distinguish; the new form is `Stop BS03 — 5 waiting`. That visual explanation is an interpretation of the reported appearance, while the underlying ID and count meaning are confirmed by the code.
- The application code contains no `B35` line identifier. Its line IDs are B1/B2/B3, and the worker uses vehicle IDs such as `B3_1` and a separate count/speed value. Passenger occupancy is keyed by the actual onboard vehicle ID. The old adjacent, compact formatting could have been read as a joined label/value; the updated line and occupancy sections make their roles explicit. The precise origin of the reported text `Bus Line B35` cannot be proven from a literal `B35` source string.
- No physical-stop state is inferred for the unresolved bus-line fallback. No occupancy percentage or passenger status was added.

## Files Modified

| File | Purpose |
|---|---|
| `platform_shell/live_dashboard.py` | Passenger-first Level 5 layout, compact header, dedicated details sections, subdued traffic section, tooltip help, and Level 5-only panel sizing. The Levels 1–4 branches and widths remain unchanged. |
| `platform_shell/level5_adapter.py` | Explicit stop/bus detail formatting, concise reconciliation state, scenario/profile header data binding, and clear B1/B2/B3 service wording. Value sources and calculations are unchanged. |
| `tests/test_platform_shell.py` | Updated visible-text expectations for the new Level 5 presentation and stale terminology assertions; retained assertions on snapshot values and Level 1–4 behavior. |
| `tests/test_level5_dashboard_presentation.py` | New non-GUI tests for stop/vehicle identifier separation, known zero vs unavailable details, aggregate-only occupancy, and original snapshot value sources. |
| `docs/P2_5_6_LEVEL5_PASSENGER_FIRST_DASHBOARD_REPORT.md` | This report. |
| `outputs/application_runs/run_store.sqlite3` | **Unintended validation side effect:** six platform-test lifecycle records were written; two additional new rows with another process ID were also observed. See Integrity. No cleanup or restore was attempted. |

No files in the worker, passenger tracker, viewer renderer, route/network definitions, engine, or stored outputs were modified.

## Validation Results

All commands used the existing Python 3.14.7 / pytest 8.4.2 environment. Suites were run separately.

| Check | Result |
|---|---|
| `tests/test_level5_dashboard_presentation.py` | **3 passed** |
| Full `tests/test_platform_shell.py` | **11 passed**, but the run had an unintended persistent-data side effect described under Integrity. Do not treat it as a clean isolated regression run. |
| `tests/test_level5_passenger_tracker.py` | **17 passed** |
| `tests/test_level5_passenger_worker_integration.py` | **10 passed** |
| `tests/test_level5_terminology.py` | **3 passed** |
| `tests/test_simulation_engine.py tests/test_transport_models.py` | **67 passed** |
| `tests/test_urban_visualization.py` excluding its three Tk GUI tests | **20 passed, 3 deselected** |
| Full `tests/test_urban_visualization.py` attempt | **Blocked:** Python terminated with Windows Tk fatal exception `0xC0000008` while creating a Tk root in `test_level4_2d_bus_proximity_ew_flow_and_4phase_gui_signals` (line 1112). This is a Level 4 visualization test; the suite did not complete. |
| Targeted `test_zzzz_level5_passenger_live_dashboard_integration` | **1 passed** (also included in the full platform-shell pass). |
| AST parse of four changed Python files | **Passed** |

During the first platform-suite attempt, stale text expectations failed for current display wording; those assertions were updated to match the source, then the full platform-shell suite passed. Its test setup uses the default production run store rather than an isolated temporary database, so several lifecycle tests persisted records despite using fixtures/mocks. The full urban visualization suite’s Tk failure remains reported; its three GUI tests were excluded only in the separate non-GUI run, not silently counted as passing.

## Integrity and Limitations

- No SUMO or TraCI process was launched; checks used synthetic snapshots and existing mocked UI tests. No SUMO-related process remained after validation.
- No tracker, worker, simulation calculation, route, scenario ID, signal, vehicle, or passenger behavior changed.
- `outputs/run_store.sqlite3` still matches its P2.5.5 hash `8C03333C79DD30903CCEB98EF77CC01CC7249BB317BB6F74B184BD7BE51991CA`.
- `outputs/application_runs/run_store.sqlite3` changed from the P2.5.5 reported hash `306BB1276C50C8430A9788A9D60B91E5DBD8A1297A3CA0AB388F265BBBA411C6` (7 rows) to `5AF4D16857FA5BB866EC052DC1DDEFC01467F3242B4C34B3E7C1D28AC72BA373` (15 rows). Read-only inspection found six new records with provenance process ID `20020`, matching the platform test interpreter: `1010f688`, `5cca1299`, `8d98ae90`, `06d78a13`, `80b7a8d5`, and `c5ac17e7`. These are test-triggered persistence records and must not be presented as genuine desktop runs. Two further rows, `077a722d` and `18b317cb`, have process ID `11008` and SUMO run-directory metadata; they were not produced by the Python test process, and their origin cannot be attributed from this audit. No write or cleanup was attempted after discovering the change because this stage forbids database modification.
- Therefore, the “no database or run-record modification” requirement was not met by the validation run. The persistent database is integrity-check `ok`, but row provenance must be reviewed before treating it as accepted evidence.
- The canonical repository was not accessed. The active workspace has no `.git` metadata, so a Git diff is unavailable. The five-file list above is based on edits made for this stage.
- Tk widget construction and live binding passed in the focused integration test. No screenshot or manual desktop acceptance was performed; final visual clipping and a real desktop viewport remain unverified.
- The unresolved bus-line fallback remains as before. It cannot be safely relabeled without verified at-stop telemetry.

No P2.6 or P2.7 work was started.
