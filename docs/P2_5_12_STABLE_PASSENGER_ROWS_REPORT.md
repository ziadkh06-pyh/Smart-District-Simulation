# P2.5.12 — Stable Passenger Dashboard Rows Report

**Final status: READY FOR MANUAL ACCEPTANCE**

## Implementation

Level 5 now creates keyed stop and bus row widgets once and updates their value variables in place through UnifiedLiveDashboard.set_passenger_breakdowns.

- Stop row keys come from the parsed profile network’s configured bus-stop IDs.
- Bus row keys come from the common Level 5 bus route XML. Any newly recognized runtime key is added once, then reused on later snapshots.
- Each row contains a stable ID label and a persistent count variable/label. Snapshot updates do not recreate the row, reorder it, or append snapshot history.
- A known zero is displayed as 0. Missing count maps display — for every corresponding row. With a valid bus map, a configured bus absent from that map is empty and displays 0.
- Section total labels are persistent and update in place.
- The Level 5 dashboard content is vertically scrollable so all configured rows remain reachable at compact window heights. Levels 1–4 retain their prior non-scrollable dashboard.

## Widget-count evidence

The configured inputs provide 23 stop IDs and six bus IDs. The test recorded these counts before and after three successive updates (two valid snapshots and one unavailable snapshot):

| Section | Keyed rows | Child widgets including divider and total | Before | After |
| --- | ---: | ---: | ---: | ---: |
| Stops | 23 | 25 | 25 | 25 |
| Buses | 6 | 8 | 8 | 8 |

The test also compares row order and the Python identities of every row frame, numeric label, and StringVar before and after updates. They remain unchanged. It checks valid zero, positive counts, unavailable values, totals, and that each configured ID occurs exactly once.

## Validation

Focused tests were run without launching SUMO or TraCI:

| Test selection | Result |
| --- | --- |
| tests/test_level5_stable_passenger_rows.py | 1 passed |
| tests/test_level5_dashboard_presentation.py | 5 passed |
| Level 5 passenger integration and compact-height scrolling tests in tests/test_platform_shell.py | 2 passed |

The platform integration test had one Windows fatal process exit (0xC0000008) during Tk initialization before its assertions. The same focused test passed on rerun, and the final two-test platform selection passed 2/2.

## Files changed

- platform_shell/live_dashboard.py — persistent keyed stop/bus rows, in-place value and total updates, and a Level 5 scroll viewport.
- platform_shell/level5_adapter.py — supplies configured stop and bus IDs at dashboard construction and forwards snapshot maps to the row updater.
- tests/test_level5_stable_passenger_rows.py — verifies configured row counts, identities, ordering, repeated updates, zero, and unavailable states.
- tests/test_platform_shell.py — verifies adapter updates against persistent rows and the compact-height scroll behavior.
- docs/P2_5_12_STABLE_PASSENGER_ROWS_REPORT.md — this report.

## Integrity and scope

- Passenger count formulas, PassengerTracker, TraCI collection, boarding/alighting, demand, routes, and waiting-time calculations were not modified.
- Passenger ON/OFF handling remains in the existing adapter path; focused platform integration passed.
- No database or stored run record was accessed or changed.
- No SUMO or TraCI process was launched.
- No Levels 1–4 implementation was changed; their dashboard modes remain non-scrollable.
- The workspace has no .git metadata, so a repository-wide baseline diff is unavailable. The list above records the intentional source and test edits for this stage.
