# P2.5.6 — Acceptance & Integrity Closure

**Final status: BLOCKED — DATABASE PROVENANCE UNRESOLVED**

This closure preserves the existing application data and does not claim manual acceptance. Two items still need human review: the origin of eight records in the application run database cannot be established from available evidence, and live passenger values are not visible until a simulation is running. A short-height layout issue was also observed on the idle desktop view.

## Scope and safety

- Active workspace: `D:\unified_urban_simulation_ui_b`.
- Canonical repository: `D:\unified_urban_simulation` was not accessed.
- No application source, database, run record, or simulation output was edited in this closure.
- No SUMO or TraCI process was launched by this closure. The app was opened with its run store redirected to the existing `docs` directory; the resulting store initialization failed safely and displayed **Run Store Offline**. No database file was created there.
- The Level 5 Start control was not pressed. The desktop was left open on the idle Level 5 page.
- Only this closure report was created during this closure.

## Application database audit

The application database is `outputs/application_runs/run_store.sqlite3`. Its intended role is the persistent run store for actual application sessions. Tests must use temporary isolated databases; they must not use this application database.

Read-only inspection found:

- SHA-256: `5AF4D16857FA5BB866EC052DC1DDEFC01467F3242B4C34B3E7C1D28AC72BA373`
- Size: 73,728 bytes
- Rows: 15
- SQLite integrity check: `ok`
- Schema `user_version`: 1
- Status counts: 6 completed, 9 stopped, 0 running
- The hash and row count were unchanged after the safe tests in this closure.

The older `outputs/run_store.sqlite3` remains separate and unchanged; its SHA-256 is `8C03333C79DD30903CCEB98EF77CC01CC7249BB317BB6F74B184BD7BE51991CA`.

### Eight records added since the prior reported database state

The preceding P2.5.5 report described a seven-row database with hash `306BB1276C50C8430A9788A9D60B91E5DBD8A1297A3CA0AB388F265BBBA411C6`. The current application store has 15 rows. The records below account for the difference. Their existence is confirmed; their owner/origin is not necessarily confirmed.

| Record ID | Level / scenario | Recorded state and evidence | Provenance assessment |
|---|---|---|---|
| `1010f688-685c-4815-9d82-91925fc6410d` | Level 1, straight / S0 | Completed; 19:06:42.901–19:06:42.951 UTC; engine `simulation.engine.run_simulation`; PID 20020; no run directory | Origin unknown. PID alone does not establish a test or desktop run. |
| `5cca1299-d6e2-4d5a-a906-b2b97dbe07a3` | Level 2, l_shaped / S0 | Completed; 19:06:59.176–19:06:59.253 UTC; same engine and PID; no run directory | Origin unknown. |
| `8d98ae90-6afa-4099-9be8-42e2a08276e8` | Level 3, t_junction / S0 | Completed; 19:07:36.002–19:07:36.047 UTC; same engine and PID; no run directory | Origin unknown. |
| `06d78a13-3ffa-44d2-934f-ab19fe1e3197` | Level 3, x_junction / S0 | Completed; 19:08:11.528–19:08:11.585 UTC; same engine and PID; no run directory | Origin unknown. |
| `80b7a8d5-0818-4a6f-9aab-88ddaac48bdd` | Level 4, x_junction | Stopped; 19:08:13.393–19:08:35.866 UTC; `Level4NetworkSimulation`; termination `workspace_closed`; PID 20020 | Origin unknown. |
| `c5ac17e7-dfb3-4033-b58c-7ff4526abde1` | Level 5, S3, Passenger OFF | Stopped; 19:08:46.949–19:09:49.344 UTC; SUMO/TraCI adapter; termination `application_restart`; PID 20020; no run directory | Origin unknown. |
| `077a722d-2105-4d21-bec0-43069dfae691` | Level 5, S3, Passenger OFF | Stopped; 19:10:00.079–19:10:08.815 UTC; app PID 11008; run directory and SUMO log exist; configured for 7200 s at 2×; log ended at simulation time 58 s after TraCI requested termination | A real SUMO run is evidenced by the run files and log; who initiated it is unknown. It is incomplete and recorded as stopped. Child PID 6688 returned 0 and was verified terminated. |
| `18b317cb-af84-47aa-9afe-bc71471ecdc0` | Level 5, S3, Passenger ON | Stopped; 19:10:09.979–19:11:34.417 UTC; app PID 11008; run directory and SUMO log exist; configured for 7200 s at 2×; log ended at simulation time 536 s after TraCI requested termination | A real SUMO run is evidenced; who initiated it is unknown. It is incomplete and recorded as stopped. Child PID 13636 returned 0 and was verified terminated. Passenger snapshot recorded departed 82, completed 15, failed 0, waiting 42, onboard 21, walking 4, reconciliation true. |

The Level 5 passenger-on record’s passenger summary is preserved in the record, but its run did not reach its configured duration and is not evidence of a completed experiment. Both Level 5 records are correctly `stopped`, not `completed`.

### Why test provenance remains unresolved

`tests/conftest.py` provides an autouse `isolate_run_store_path` fixture that sets `SMART_DISTRICT_RUN_STORE_PATH` to a `tmp_path` database. `RunStore.__init__` reads that setting, and the persistence adapter paths use the default `RunStore`. Pytest’s setup plan confirms the fixture applies to the relevant platform test. No test override clearing this variable was found.

This means a normal pytest execution should isolate writes from the application database. It does not identify who created records with PID 20020, nor prove that the previous run used pytest. The earlier attribution of those six records to tests is therefore unverified and is not repeated here as fact. Accessible process-creation history was unavailable (the query was denied), so the source of these rows remains unknown. The two PID 11008 entries have SUMO logs and run directories but likewise lack evidence tying them to a particular person or acceptance session.

## Test isolation and results

Safe, focused tests run in this closure:

| Command scope | Result |
|---|---:|
| `tests/test_level5_dashboard_presentation.py` | 3 passed |
| `tests/test_level5_terminology.py` | 3 passed |
| `tests/test_level5_passenger_tracker.py` | 17 passed |
| `tests/test_level5_passenger_worker_integration.py` | 10 passed |
| `tests/test_run_persistence.py::test_default_store_honors_test_isolation_path` | 1 passed |

The persistence test used the existing pytest autouse fixture and a temporary database. The production application store’s hash and row count were checked before and after and remained unchanged. `pytest --setup-plan` was also used to verify fixture setup without executing tests.

The full platform suite was not rerun in this closure because it had previously coincided with an application database hash change and the writer could not be attributed. A prior full `tests/test_urban_visualization.py` attempt ended in a fatal Windows Tk exception (`0xC0000008`) at `test_level4_2d_bus_proximity_ew_flow_and_4phase_gui_signals`; a separate non-GUI run reported 20 passed and 3 deselected. Those prior results are not promoted to a clean full regression pass. One initial persistence test node name was mistyped and yielded “not found/no tests ran”; the corrected targeted node passed.

## Desktop inspection

The actual desktop app was opened and navigated to Level 5 without pressing Start. The screenshot was captured through the desktop inspection session and was not saved as a workspace image.

At 1328×695:

- The Level 5 dashboard and network view were visible. Header showed S3’s existing display label, time `0.0 s`, status `READY`, and unavailable bus count as an em dash.
- Passenger Overview and the explicit Passenger OFF state were visible. With no live passenger snapshot, the four live passenger metric cards were not rendered. Therefore their live readability cannot be accepted from this idle screenshot.
- Stop detail and onboard occupancy were shown as unavailable, not fabricated zeroes.
- B1, B2, and B3 rows were all visible, each showing “not yet active” and two scheduled buses.
- Lower traffic content was clipped by the 695-pixel viewport: the slow-vehicle metric was cut off and signal-controller details were below the visible area. This is an observed compact-height layout limitation. No layout changes were made in this closure.
- The network visualization remained visible in its idle state; no simulation behavior was exercised.

### Manual acceptance still needed

After the database records’ origin is resolved, manual review should verify a genuine live Passenger ON session and inspect the four passenger values, stop counts and IDs, onboard vehicle IDs and counts, walking-estimate disclosure, reconciliation explanation, bus-line rows, lower traffic hierarchy, and clipping/overlap at the intended screen size. Passenger OFF should also be confirmed to remain free of passenger demand. Levels 1–4 should be checked for their existing presentation. This closure did not launch a simulation and makes no claim about those live behaviors.

## Process and integrity checks

- No SUMO/TraCI process was found running at the final process check.
- No SUMO/TraCI process was launched by this closure.
- The current Level 5 app was left open and idle with the run store redirected to `docs`; its UI showed Run Store Offline. No Start action was taken.
- The run store hash and row count remained stable during the safe test runs. No database restore, deletion, or overwrite was performed.
- The canonical repository was not accessed.
- Only this report was created as part of this closure. P2.5.6 implementation files from the earlier stage were not edited during this closure.
- The workspace directory did not expose Git metadata to the final status check, so no Git-based changed-file inventory is asserted. The closure’s own file actions were limited to this report; the database and source checks above provide the scoped integrity evidence.

## Acceptance decision

Acceptance is blocked until a human can establish the origin of the eight added records or explicitly classify them, and review the remaining live-only dashboard evidence. The observed lower-panel clipping at 695 px should also be considered during that review. No P2.6 or P2.7 work was started.
