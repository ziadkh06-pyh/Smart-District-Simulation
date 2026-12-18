# P2.5.16 — Passenger Totals Only Report

**Final status: BLOCKED — UNAVAILABLE DATA MISREPRESENTED**

The requested Level 5 presentation is implemented and its focused display checks passed. This status is blocked because a platform integration test inadvertently used the production run store and left synthetic test runs in it. That violates the no-database-change requirement. The status label is the closest available blocked option; the dashboard's unavailable metric rendering itself passed.

## Dashboard change

The Level 5 Passenger Overview now renders exactly two persistent numeric cards:

- **Total Waiting Passengers** — the sum of `waiting_by_stop` when it is available and agrees with `waiting_pax`.
- **Total Onboard Passengers** — the sum of `onboard_by_bus` when it is available and agrees with `onboard_pax`.

The adapter leaves a total at `—` when its per-stop/per-vehicle map or expected aggregate is missing, any value is invalid or negative, the sum does not match the snapshot aggregate, or passenger observation reported an error. A valid empty map with a valid aggregate of zero displays `0`. When Passenger Demand is OFF, the status badge says `Passenger demand off` and both totals show `—`.

The two card widgets are created once and updated through their existing `StringVar`s. Stop rows, bus-line passenger rows, vehicle occupancy rows, walking count, and waiting-time metric are no longer built or bound in this Level 5 overview. Passenger tracking and calculation code was not changed.

## Source and data checks

- `sumo_passenger_tracker.py::PassengerTracker.update` constructs `waiting_by_stop` from the currently observed waiting people by stop, then sets `waiting_pax` to the number of distinct current waiting people when the stop observation is available. The tracker also constructs `onboard_by_bus` from per-vehicle occupancy observations and sets `onboard_pax` to the total onboard count.
- `platform_shell/level5_adapter.py::Level5WorkspaceAdapter._sync_passenger_panel` passes only the two aggregate values to the display. Before rendering each total, it confirms that the corresponding existing map sum equals the tracker aggregate. No metric formula was changed.
- `platform_shell/live_dashboard.py::UnifiedLiveDashboard._build_level5_status` creates the two cards. Its passenger status updater changes the status text without rebuilding or hiding/recreating the cards.

## Validation

- Python 3.13 syntax compilation passed for the changed source and test files.
- Direct execution of the focused persistent-card Tk test and all functions in `test_level5_dashboard_presentation.py` passed.
- Focused adapter/Tk checks passed for matching waiting and onboard sums, mismatch to unavailable, Passenger OFF, exactly two visible totals, no stop/bus breakdown labels or IDs, stable widget identity, repeated in-place updates, and zero values.
- `unittest` passed `test_zzzz_level5_passenger_live_dashboard_integration` and `test_zzzzz_level5_start_wiring_passengers_on_off_and_validation`. The latter used a mocked controller and did **not** launch SUMO/TraCI, but it did use the adapter's default persistent run store; see the integrity incident below.
- `pytest` could not run because the available Python 3.13 installation has no pytest module. No dependencies were installed.
- Final process check found no SUMO or TraCI process.

## Integrity incident — persistent run store

I should have inspected the integration test's persistence path before running it. The test calls the real adapter `start()` method, which writes through the default `RunStore`; its mocked controller prevents SUMO launch but does not isolate database writes. A read-only inspection of `outputs/application_runs/run_store.sqlite3` found three Level 5 S1 records created at the test time (2026-12-14 21:57:45 UTC):

| Run ID | Mode | Stored status |
| --- | --- | --- |
| `01656e9d-2c3e-4aa7-a766-d58b6db32e62` | Passenger OFF | `running` |
| `35ce167a-e33b-41bd-92b6-1f7c6a01b15b` | Passenger ON, configured count 40 | `running` |
| `11f39c6b-8913-45c3-9275-0f06c659d7d7` | Passenger ON, configured count 40 | `failed` |

The database showed 31 rows at inspection. No database repair, deletion, or further write was attempted, in keeping with the instruction not to modify run records. These test records are not genuine desktop runs. This unintended database change means the no-database-change requirement was not met and needs user-directed handling outside this stage.

## Files changed

- `platform_shell/live_dashboard.py` — two persistent total cards; removed Level 5 passenger breakdown widgets.
- `platform_shell/level5_adapter.py` — binds only validated aggregate totals and clears them when unavailable or Passenger Demand is OFF.
- `tests/test_level5_stable_passenger_rows.py` — replaced row-list assertions with two-card persistence checks.
- `tests/test_level5_dashboard_presentation.py` — asserts the reduced presentation and aggregate validation.
- `tests/test_platform_shell.py` — updates Level 5 assertions to cover the two totals.
- `docs/P2_5_16_PASSENGER_TOTALS_ONLY_REPORT.md` — this report.

## Integrity record

No Levels 1–4 presentation or simulation logic was changed. No SUMO/TraCI process was launched. The canonical repository was not accessed. No before-edit hashes were recorded for this resumed workspace state. Final SHA-256 values for changed source and test files:

| File | SHA-256 |
| --- | --- |
| `platform_shell/live_dashboard.py` | `63FCA848D268B3D6E2DEA256F7405C3CE5DE64674E3F0DEC3077274675F8536A` |
| `platform_shell/level5_adapter.py` | `24AE4DAE8E20B737CC0C0C6C77D31596FCD0DEFEE276D4AA8F537722B9EB1246` |
| `tests/test_level5_stable_passenger_rows.py` | `84FF65F387D33DAF31EA2F889C64F15C1568D76303C19F7A3E1C444B71ED3B2E` |
| `tests/test_level5_dashboard_presentation.py` | `1A9331291F7F774678C82F5C3994D52BE8CE364065BEA5828C0605D7792D816C` |
| `tests/test_platform_shell.py` | `75E22805102386BABA30EC6ADE71A69C28AEEA3EED912E50A8579874C8166054` |
