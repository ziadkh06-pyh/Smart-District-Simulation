# P2.5.10 — Real SUMO Pedestrians & Waiting-Time Label Correction

**Final status: READY FOR MANUAL ACCEPTANCE**

## Summary

The Level 5 network view now renders only persons that TraCI reports in a current walking stage, at their SUMO-reported positions. The previous generated sidewalk walkers and bus-stop standers were removed. The dashboard waiting metric now uses the requested label and explains its current-queue meaning in the tooltip. The waiting-time calculation and passenger tracker were not changed.

## Source-to-renderer flow

1. sumo_live_worker.py::extract_live_snapshot reads the current person ID list from conn.person.getIDList().
2. For each ID, it reads conn.person.getStage(person_id, 0). Only a walking stage (STAGE_WALKING, value 2) or foot-access stage (STAGE_ACCESS, value 4) proceeds. Waiting and driving stages are skipped before position lookup.
3. For a walking-stage person, the worker reads conn.person.getPosition(person_id), converts SUMO coordinates using sumo_to_world, and stores LivePersonFrame(person_id, wx, wy) in LiveSimulationSnapshot.walking_persons.
4. SumoNetworkRenderer.render_dynamic_frame draws those snapshot frames only. Each pair of canvas ovals is positioned from the frame coordinates and tagged with the real person ID (person:<id>). An empty or unavailable walking-person observation produces no pedestrian drawing.

The worker does not use the passenger tracker’s residual walking estimate or stop queue counts to decide what to draw. If person APIs are absent or a per-person stage/position query fails, that person is omitted rather than assigned a guessed position. This is read-only observation; no TraCI setters or simulation configuration were added. SUMO documents getStage(..., 0) as the current stage and getPosition as the person position from the last step: [Person Value Retrieval](https://sumo.dlr.de/docs/TraCI/Person_Value_Retrieval.html).

## Waiting-time label

The visible label is now **“Avg Elapsed Wait — Current Stop Queues (s)”**. Its tooltip says the value is the average elapsed wait for passengers currently observed in stop queues, is not the historical average for completed passengers, may rise while the same people keep waiting, and may fall when people board or new passengers join. It also retains the note that valid observations are needed before a value is available.

No formula, timestamp, tracker, adapter value binding, or formatting change was made. The existing PassengerTracker.update calculation remains the mean of elapsed time from each current waiting passenger’s recorded queue-entry time. Existing value and unavailable-value bindings remain in Level5WorkspaceAdapter._sync_passenger_panel.

## Files changed

Intentional changes for this stage:

- smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_live_worker.py — added immutable person frames and read-only walking-stage position collection in snapshot extraction; copied frames into finalized snapshots.
- smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_network_renderer.py — removed generated pedestrian cache, generation and animation; renders snapshot walking persons at their real positions with their IDs.
- platform_shell/live_dashboard.py — changed the waiting-time label and tooltip only.
- tests/test_level5_real_person_visuals.py — added four mocked worker/render tests, including real coordinate conversion, ID tags, waiting/riding exclusion, and empty data.
- tests/test_level5_dashboard_presentation.py — updated the approved label expectation and checks the tooltip’s required meaning.
- tests/test_platform_shell.py — updated the visible-label assertion.
- docs/P2_5_10_REAL_PEDESTRIANS_AND_WAIT_LABEL_REPORT.md — this report.

No passenger tracker, passenger formula, Levels 1–4 source, scenario, route, demand, bus, signal, database, or run-output file was intentionally changed.

## Validation

Focused tests were run without launching SUMO/TraCI:

| Command / scope | Result |
| --- | --- |
| python3 -m pytest -q tests/test_level5_real_person_visuals.py | 4 passed |
| python3 -m pytest -q tests/test_level5_dashboard_presentation.py | 4 passed |
| python3 -m pytest -q tests/test_level5_passenger_worker_integration.py | 10 passed |
| python3 -m pytest -q tests/test_level5_passenger_tracker.py | 17 passed |
| Level 5 passenger adapter integration and compact/large-height layout tests, selected individually | 2 passed |

Together these cover real-position snapshots and rendering, no pedestrian output for empty/no-walking snapshots, exclusion of waiting/riding stages, the exact label and tooltip, unchanged waiting calculation (including the existing 15-second synthetic example), Passenger ON/OFF display, unavailable values, and the accepted compact dashboard content/layout checks.

One initial focused platform test selection used the wrong test class name and returned “not found” with no tests run. The corrected selection was then run; both intended tests passed. No test was skipped to hide a failure. Full-suite and live SUMO/desktop validation were not run because this stage forbids launching SUMO and only focused validation was needed.

## Integrity and limits

- The implementation changes are limited to the Level 5 worker snapshot seam, Level 5 renderer, waiting-time label/help text, focused tests, and this report.
- No Levels 1–4 source path was edited.
- Passenger ON/OFF handling and unavailable values passed existing mocked integration coverage.
- No SUMO or TraCI process was launched by implementation or tests. No live desktop evidence was collected.
- No database or existing run record was accessed or modified. Worker integration tests use mocked connections and temporary test data.
- This workspace has no .git metadata (git status reports that it is not a repository), so a repository-wide baseline diff and automated changed-file inventory are unavailable. The file list above records the intentional edits made in this stage; test execution may refresh local Python/pytest caches.

## Acceptance note

Manual acceptance should confirm that the application’s SUMO build exposes person.getStage and person.getPosition as expected, and that real walking persons appear at their actual locations while waiting and riding persons do not appear as walkers. No live run was used to claim that evidence.
