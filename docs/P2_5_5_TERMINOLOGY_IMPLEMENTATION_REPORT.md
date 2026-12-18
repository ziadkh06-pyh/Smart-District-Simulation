# Stage P2.5.5 — Dashboard Terminology Implementation Report

**Date:** 14 December 2026  
**Workspace:** `D:\unified_urban_simulation_ui_b`  
**Status:** Terminology implementation is present. Automated non-GUI validation passed; final Tk-based UI verification is blocked by a Windows Tk fatal exception, so this report does not claim full UI acceptance.

## 1. Work State

### Completed before the interruption

The interrupted execution had already changed the shared dashboard vocabulary, Level 5 adapter vocabulary, Level 4 metric strip wording, and the Level 1–3 scenario display label for S4. The continuation inspected those changes and retained the valid work. It fixed one malformed indentation in the Level 5 adapter update branch.

### Completed during continuation

- Completed the shared Level 1–4 live-dashboard wording and Level 5 passenger/vehicle headings, with wrapping for longer labels.
- Added a shared Level 5 scenario display map. Both the platform adapter and standalone viewer show the approved readable scenario names while retaining S1–S4 in `scenario_var` for the worker.
- Updated the standalone Level 5 viewer’s pacing label and its statistics headings/units.
- Added the approved simulation-pacing hover help to both Level 5 control surfaces.
- Changed Level 4 result wording to identify the deterministic timetable, cumulative-to-time metrics, completed terminal layover, and the absence of passenger demand.
- Changed Level 1–3 result wording for segment capacity, per-passenger dwell parameters, S4’s dwell-time proxy, and result units. No metric calculations were changed.
- Updated only test expectations affected by presentation text and added focused scenario-ID/Level 4 wording tests.

## 2. Changed Files

| File | Change |
|---|---|
| `platform_shell/live_dashboard.py` | Shared Live Monitor, Simulation Time, bus-state, passenger, speed, and Level 5 section labels; wrap longer labels; Level 4 footer explicitly says passenger demand is not simulated. |
| `platform_shell/level5_adapter.py` | Readable scenario selector with stable IDs, Simulation Pacing label/help, passenger reconciliation/error labels, passenger messages, vehicle/speed headings, clearer bus-line states. The unresolved stop fallback is intentionally retained. |
| `platform_shell/level5_terminology.py` | New shared S1–S4 display-name/ID mapping and reversible lookup helpers. |
| `platform_shell/tooltips.py` | New compact tooltip helper, used only for the two Simulation Pacing labels. |
| `visualization/urban_app.py` | Level 4 metrics wording; Level 1–3 result descriptions/units; capacity and dwell terminology; expanded traffic unit; wrapping of the result strip. |
| `visualization/urban_model.py` | S4 display label changed to `Electronic-Payment Dwell-Time Proxy`; user-facing traffic-volume validation unit expanded. No simulation behavior changed. |
| `smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/smart_district_2d_viewer.py` | Standalone viewer scenario display/ID separation, Simulation Pacing label/help, expanded live-stat headings and units. Worker arguments continue to use the original scenario ID. |
| `tests/test_platform_shell.py` | Updated assertions for approved dashboard wording and bus/passenger statuses. |
| `tests/test_urban_visualization.py` | Updated assertions for Level 4 and Level 1–3 display text; calculation assertions remain. |
| `tests/test_level5_terminology.py` | New focused tests for scenario display-to-ID mapping, standalone viewer selection mapping, and Level 4 no-passenger wording. |
| `docs/P2_5_5_TERMINOLOGY_IMPLEMENTATION_REPORT.md` | This report. |

## 3. Terminology Coverage

### Levels 1–3

The shared live panel now uses `Live Monitor`, `Current State`, `Simulation Time`, `Buses in Service`, `Passengers Waiting at Stops`, `Passengers on Buses`, and explicit bus-state labels. Direction-specific queue aggregation is unchanged. The corridor result strip names its averages, units, segment capacity scope, and boarding/alighting time per passenger. S4 explicitly says that its electronic-payment dwell-time proxy does not simulate payment transactions.

### Level 4

The live bus panel uses the shared bus-state terminology. The result strip identifies the deterministic timetable and says `Passenger Demand Not Simulated`; no passenger count, metric, engine, or behavior was introduced. `Min Layover` is now `Minimum Completed Terminal Layover (min)`.

### Level 5 — Main platform and standalone viewer

The adapter-built dashboard uses expanded passenger names, `Passenger Counts Reconciled`, `Average Car Speed (m/s)`, `Average Bus Speed (m/s)`, and `Simulation Pacing`. The standalone viewer’s statistics headings and pacing control use consistent plain-language terms. Scenario choices show:

- `S1 — Low Traffic Input`
- `S2 — Normal Traffic Input`
- `S3 — Peak Traffic Input`
- `S4 — Oversaturated Traffic Input`

The original `S1`–`S4` values remain in the viewer’s scenario variable and are passed unchanged to the SUMO worker. Focused tests verify the mapping and standalone selection handler.

## 4. Intentionally Retained Labels

- **`0 (at stop) · —`** remains in the adapter’s final bus-line fallback. The branch does not verify a physical stop location, and its parsed line speed is not sufficient to support a universally accurate replacement. This preserves the P2.5.4 safeguard; the wording remains unresolved.
- Internal IDs such as `S1`–`S4`, `B1`–`B3`, `J2`, `J14`, profile IDs, and viewer version details remain for traceability.
- `N/A` remains for Level 4 historical metrics that do not yet have eligible observations. This is availability status, not a zero result.
- The standalone viewer has no separate passenger dashboard; passenger telemetry labels are in the platform adapter dashboard where those values are presented.

## 5. Validation Results

All commands used the existing Python 3.14.7 / pytest 8.4.2 environment. Suites were kept separate where useful.

| Check | Result |
|---|---|
| `tests/test_level5_terminology.py` | **3 passed** |
| Selected non-GUI `tests/test_platform_shell.py` design/registry/record tests | **3 passed, 8 deselected** |
| `tests/test_simulation_engine.py tests/test_transport_models.py` | **67 passed** |
| `tests/test_level5_passenger_worker_integration.py` | **10 passed** |
| `tests/test_level5_passenger_tracker.py` | **17 passed** |
| `tests/test_urban_visualization.py`, excluding its three Tk UI tests | **20 passed, 3 deselected** |
| `test_level4_causal_playback_metrics_and_monotonicity` | **1 passed, 22 deselected** |
| AST parse of ten changed Python files and import of the Level 1–5 UI modules without creating a Tk root | **Passed** |
| Level 5 adapter-built dashboard Tk integration test | **Blocked:** interpreter terminated with Windows Tk fatal exception `0xC0000008` while creating `tk.Tk()`; no test assertion result. |
| Level 4 GUI terminology test | **Blocked:** an initial attempt exposed a stale expected-string assertion, which was updated; a subsequent run terminated with the same Tk fatal exception before a complete pass result. |
| Full platform/UI suite | **Not run to completion** because the focused UI test already terminates in Tk. |

The first Level 4 focused assertion failure was a stale test expectation for the changed display string, not a metric mismatch. The assertion was updated. Later Tk fatal termination prevents claiming the GUI test passes. No failing test was skipped or weakened to claim a pass; the three UI tests were explicitly excluded only from the non-GUI visualization regression run and are listed as blocked.

## 6. Behavior and Integrity

- No simulation calculation, engine, random seed, timetable, route, passenger tracker, SUMO worker, or scenario ID/file mapping was changed.
- Level 4 still has no passenger-demand simulation; wording only states that scope.
- The original Level 5 scenario IDs are preserved and remain the values passed to the worker.
- No SUMO or TraCI process was launched. No simulation experiment was run. No such process remained after checks.
- No database or run record was written. Read-only inspection found the existing `outputs/run_store.sqlite3` still has SHA-256 `8C03333C79DD30903CCEB98EF77CC01CC7249BB317BB6F74B184BD7BE51991CA` and 16 rows. The separate `outputs/application_runs/run_store.sqlite3` existed with 7 rows before these final checks; it was opened read-only and not modified by this work.
- The canonical repository was not accessed. The active workspace has no `.git` metadata, so a Git diff is unavailable. The modified-file list above is based on the edits made in this P2.5.5 execution and continuation.
- No screenshot or actual desktop layout acceptance was performed. Longer labels wrap at the existing dashboard font size; visual clipping remains unverified because Tk UI initialization failed.

## 7. Remaining Limitation

Source and non-GUI checks cover all five levels, and the Level 5 ID mapping is tested. However, required graphical validation of both Level 5 dashboard surfaces and Level 4 UI remains incomplete because Python/Tk terminates with `0xC0000008` when the UI test creates a Tk root. Manual desktop acceptance or a functioning Tk test environment is required before claiming full P2.5.5 UI verification.
