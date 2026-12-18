# P2.5.13 — Bus Line Onboard Aggregation Report

**Final status: READY FOR MANUAL ACCEPTANCE**

## Authoritative vehicle-to-line mapping

The existing `LivePassengerSnapshot.onboard_by_bus` values are keyed by physical SUMO vehicle ID. The passenger tracker builds that map from observed onboard person IDs and/or per-vehicle SUMO occupancy; it does not produce logical line keys.

The authoritative configured mapping is read from `smart_district_sumo/v5_adaptive_signals/v5_visual_preview/inputs/bus_routes_e4j_p0.rou.xml`. The adapter reads each `<vehicle>`'s `route` attribute and matches it against the referenced `<route id>`. It then applies this explicit route-to-line table:

| SUMO route ID | Dashboard line | Configured vehicles |
| --- | --- | --- |
| `route_B1_RT` | B1 | `B1_1`, `B1_2` |
| `route_B2_Loop` | B2 | `B2_1`, `B2_2` |
| `route_B3_Loop` | B3 | `B3_1`, `B3_2` |

The route comments and route definitions identify the three services, and each listed vehicle references the corresponding route. The aggregation does not derive line membership by splitting or interpreting vehicle ID text.

Source path details:

- `sumo_live_worker.py::collect_passenger_observation` queries current active bus IDs and their SUMO `getPersonNumber` occupancy.
- `sumo_passenger_tracker.py::PassengerTracker.update` publishes `onboard_by_bus` keyed by physical vehicle ID.
- `platform_shell/level5_adapter.py::Level5WorkspaceAdapter._load_bus_line_mapping` resolves the configured vehicle-to-route-to-line mapping.
- `platform_shell/level5_adapter.py::Level5WorkspaceAdapter._aggregate_onboard_by_line` performs the line aggregation and completeness checks.
- `platform_shell/level5_adapter.py::Level5WorkspaceAdapter._sync_passenger_panel` sends line values to the dashboard.
- `platform_shell/live_dashboard.py::UnifiedLiveDashboard._build_level5_status` constructs exactly three bus-line rows; `set_passenger_breakdowns` updates their existing values.

## Aggregation and availability behavior

For line `L`, the displayed value is:

`line occupancy(L) = sum(onboard_by_bus[vehicle_id] for each configured vehicle whose XML route maps to L)`

The adapter initializes B1, B2, and B3 to zero. Thus a confirmed, complete observation with no passengers on a configured line displays `0`. It returns unavailable line totals when the per-vehicle map or route mapping is missing, a nonzero unknown vehicle ID appears, an occupancy count is negative, a known occupancy quality defect is reported, the onboard query has an error, or the per-vehicle sum differs from the snapshot onboard total. The dashboard then displays `—` for all three line rows. The renderer also treats any individually missing line key as unavailable for that line rather than defaulting it to zero. Unknown zero-occupancy IDs do not affect the sum and are not assigned to a line.

All three line totals sum to the per-vehicle occupancy sum whenever the snapshot is complete and every nonzero observed vehicle has a confirmed route mapping. The dashboard's separate total continues to use the snapshot's existing `onboard_pax` value; passenger counting formulas and SUMO collection were not changed.

## Fixed row behavior

The dashboard constructs the B1, B2, and B3 rows once. Updates change only their value variables. Extra keys, including physical IDs such as `B1_1`, are ignored by the line-row renderer and cannot create rows. The passenger section does not display physical vehicle IDs.

## Validation evidence

- Actual route XML parsed to six explicit mappings: two vehicles each for B1, B2, and B3.
- Direct aggregation check: B1 vehicles with occupancies 12 and 8, B2 with 2 and 3, and B3 with 4 and 1 produced `{B1: 20, B2: 5, B3: 5}`; line sum 30 matched per-vehicle sum 30.
- Direct aggregation check: an unknown nonzero vehicle caused unavailable aggregation; no line was inferred from its ID.
- Direct aggregation check: all mapped vehicles at zero produced `{B1: 0, B2: 0, B3: 0}`.
- Direct Tk check across repeated updates confirmed exactly three line rows, unchanged widget count and row identities, correct updated values, and distinct `0` versus `—` behavior. An extra `B1_1` input key did not add a row.
- Python 3.13 `py_compile` passed for the changed application and test modules.
- Pytest suites were **not run**: Python 3.13 is available, but `pytest` is not installed; `py` reports no installed interpreter, and no project virtual environment was present. No packages were installed.
- No SUMO or TraCI simulation was launched. A final process check found no process whose name contains `sumo` or `traci`.
- No database or stored run record was read or changed.

## Files changed

- `platform_shell/level5_adapter.py` — explicit route-derived mapping and guarded line aggregation.
- `platform_shell/live_dashboard.py` — exactly three fixed logical line rows and in-place updates only.
- `tests/test_level5_stable_passenger_rows.py` — route mapping, aggregation, fixed-row identity/count, extra-key, zero, and unavailable checks.
- `tests/test_platform_shell.py` — integration assertions updated to expect B1/B2/B3 totals.
- `docs/P2_5_13_BUS_LINE_ONBOARD_AGGREGATION_REPORT.md` — this report.

## Integrity

Only the active workspace was used. The canonical repository was not accessed or modified. Levels 1–4, route definitions, SUMO worker, passenger tracker, databases, and stored run records were not edited. No before-edit hashes were recorded for this resumed workspace state; final SHA-256 hashes for the four code/test files are:

| File | SHA-256 |
| --- | --- |
| `platform_shell/level5_adapter.py` | `4BF4C709789EE48D57E0702A1FAFDD0F2EDA9796DA822CE5316D3094B0DC0955` |
| `platform_shell/live_dashboard.py` | `FFB7A5E8032E233C1B0A3E7318FDCCD69C9FFEBCD9E070441A777C2840FA397F` |
| `tests/test_level5_stable_passenger_rows.py` | `A2D8B645C243D5BBE468CCC30FE00FE06132D5EA7BC396D86078912E193CC380` |
| `tests/test_platform_shell.py` | `B3B07821CEAEB9E3C4FFDEB2715F4069011DA793684D69569FED7C3A1625F62B` |

**Remaining limitation:** pytest regression suites need to be run in an existing environment that has pytest available. The focused source and Tk behavior checks above passed, but they are not a substitute for that suite.
