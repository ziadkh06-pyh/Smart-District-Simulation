# P2.5.11 — Passenger Counts Accuracy Report

**Final status: READY FOR MANUAL ACCEPTANCE**

## 1. Data path and source observations

The live path is:

SUMO TraCI → sumo_live_worker.py::collect_passenger_observation → PassengerTracker.update → LiveSimulationSnapshot.passengers → Level5WorkspaceAdapter._sync_passenger_panel → UnifiedLiveDashboard._build_level5_status.

The worker obtains the configured stop IDs using _load_stop_ids(profile.stops_xml), which reads each busStop id verbatim from the selected additional XML. It calls busstop.getPersonIDs(stop_id) for every configured stop. The channel is published only if all configured stop queries succeed; on a query failure it remains None rather than presenting a partial set as complete.

For each active bus ID determined from the live vehicle list and is_bus_vehicle, the worker calls vehicle.getPersonNumber(bus_id). It also attempts vehicle.getPersonIDList(bus_id) when supported. Occupancy counts and individual IDs are separate channels: the former reports a count for a particular bus; the latter identifies individual people and supports cross-category deduplication.

## 2. Waiting Passengers by Stop

### Counting behavior

In PassengerTracker.update, each stop’s observed person IDs are filtered to exclude completed/failed persons, persons already identified onboard, and inactive IDs. A per-stop set removes duplicate IDs within a stop. A global waiting_ids set prevents the same person from being counted at multiple stops in one snapshot. A repeated ID across different stop lists is flagged as an inconsistency; the first occurrence in the observation order is counted and the later occurrence is skipped.

For each stop s:

    waiting_by_stop[s] = number of valid unique person IDs observed at stop s

The aggregate is:

    waiting_pax = len(global waiting_ids) when the complete waiting channel is available; otherwise it is None.

Therefore sum(waiting_by_stop.values()) == waiting_pax by construction for tracker-produced snapshots. A passenger who boards and appears in the authoritative onboard ID list is excluded from the waiting set. If the same passenger is observed at a different stop in a later snapshot, the tracker updates current_stop_id and assigns the passenger to the new stop. The current waiting count is based on that latest queue observation.

The adapter previously sorted the counts but displayed only three rows followed by “+N more stops”; it displayed no section total. This was a presentation defect, not a tracker sum defect. It now shows every nonzero stop in descending count order, uses stop ID as the stable tie-breaker, and appends the queue total. Zero-count stops are omitted; a known zero total is shown as “No passengers waiting / Total waiting: 0”. A missing map remains “—”.

### Stop identifiers

_load_stop_ids reads the exact XML id strings, collect_passenger_observation passes those strings to TraCI, and the adapter displays the received IDs without renaming them. Both configured sources, v5_visual_preview/inputs/busStops.add.xml and v5_r14_scurve_j2_variant/busStops_j2_r14.add.xml, contain IDs BS01 through BS23, including BS03. No B503 ID occurs in either source file. The UI formats this as “Stop BS03”; it does not convert or infer another identifier.

## 3. Onboard Passengers by Bus

### Counting behavior

The worker gathers the current active bus IDs from vehicle.getIDList and identifies buses with is_bus_vehicle. For each active bus it calls vehicle.getPersonNumber to get that bus’s current aggregate occupancy. If available, vehicle.getPersonIDList supplies individual passenger IDs.

PassengerTracker.update processes known onboard IDs as unique IDs across buses and flags duplicate or inactive IDs. For each bus with an aggregate occupancy:

    unknown_on_bus = max(0, aggregate occupancy - known IDs on that bus)
    bus occupancy = max(known IDs on that bus, aggregate occupancy)

The tracker’s onboard total is the sum of its per-bus occupancy map. If occupancy is unavailable but individual onboard IDs are available, the per-bus map is formed from those IDs. Fresh observations replace the previous snapshot; a known passenger no longer in the current onboard ID lists is transitioned out of the bus state. When only aggregate counts are available, current per-bus totals still reflect SUMO’s current occupancy, while individual alighting identity cannot be established.

### Confirmed defect and correction

Level5WorkspaceAdapter._format_bus_occupancy previously returned “Total N onboard; per-bus counts unavailable” whenever known individual IDs were zero and unknown occupancy was positive. That hid valid onboard_by_bus counts, even when the map came from vehicle.getPersonNumber for each named bus. The function now prioritizes a present per-bus map regardless of whether passenger IDs are known. It sorts all positive bus counts by descending occupancy and stable bus ID, shows every bus, omits zero-occupancy rows, and appends the sum. If only an aggregate total exists and no per-bus map exists, it truthfully reports per-bus counts unavailable. Missing total and map remain “—”.

bus_total = sum(onboard_by_bus.values()) for tracker-produced snapshots. This equals onboard_pax by tracker construction. If a supplied snapshot’s displayed total disagrees with the sum, the adapter reports both values with a mismatch marker rather than forcing them to agree.

## 4. Cross-checks and limits

- Waiting total and stop-map sum describe the same waiting IDs; they are different from onboard totals.
- Onboard total and bus-map sum describe the same onboard category; they are different from waiting totals.
- When individual IDs are available, the tracker prevents an identified onboard person from also being counted as waiting, and flags duplicate onboard/waiting identities.
- In an inconsistent observation that reports one person at multiple stops, that person is counted once and the tracker records an inconsistency; the first stop in observation order wins. TraCI is expected to report a person in one current queue, but a contradictory snapshot does not identify which stop is correct.
- When individual onboard IDs are unsupported, per-bus aggregate occupancy remains available from getPersonNumber. The system cannot cross-check those aggregate occupants by identity against stop queues. It does not fabricate individual bus attribution when no per-bus map exists.
- Missing waiting or occupancy channels remain unavailable. A known zero is distinct from None. The dashboard shows totals of zero only when a known source map/count exists.

## 5. Before and after

| Case | Before | After |
| --- | --- | --- |
| Five nonzero stop queues: BS03=9, BS12=7, BS04=5, BS10=4, BS14=4 | First three rows and “+2 more stops”; no displayed total. | All five rows, sorted by count and ID, followed by “Total waiting: 29”. |
| Per-bus map B1_1=14, aggregate onboard=14, known individual IDs=0 | “Total 14 onboard; per-bus counts unavailable”, despite a per-bus map. | “Bus B1_1 — 14 onboard” and “Total onboard: 14”. |
| Complete known zero observations | “No passengers waiting” / “No passengers onboard” without section totals. | The same empty-state text plus explicit total zero. |

## 6. Dashboard presentation

Section headers are now:

- Passengers Waiting at Each Stop
- Passengers Inside Each Bus

Every nonzero row is rendered in the existing scrollable detail area using the actual source identifier and count. Totals remain explicit even when no positive rows exist. The Level 5 dark graphite styles, passenger KPI cards, B1/B2/B3 service rows, and existing scrollable sidebar were preserved.

## 7. Tests

Focused tests were run separately with mocked observations; no SUMO process was launched:

| Suite | Result |
| --- | --- |
| tests/test_level5_dashboard_presentation.py | 5 passed |
| tests/test_level5_passenger_tracker.py | 18 passed |
| tests/test_level5_passenger_worker_integration.py | 10 passed |
| Selected Level 5 passenger dashboard integration and compact/large-height layout tests in tests/test_platform_shell.py | 2 passed |

Coverage includes more than three stops and buses, stable ordering, section totals, aggregate-only per-bus counts, zero rows, unavailable values, stop/bus sums equaling their independent category totals, boarding, alighting, deduplication, and Passenger ON/OFF bindings. Existing tracker tests cover the case where a passenger boards and the case where a known passenger leaves a bus. The selected platform tests confirmed the accepted dashboard layout.

During validation, the existing platform integration test first failed because it expected the old no-total output. After that assertion was updated, it exposed the hidden per-bus-map behavior through an old expectation of “per-bus unavailable” despite an explicit B1_1 occupancy map. Both tests were updated to assert the requested, source-backed output; the final selected run passed 2/2. No failing behavior was hidden or deselected.

## 8. Files changed

- platform_shell/level5_adapter.py — complete stop/bus formatting, section totals, stable sorting, and per-bus occupancy display when aggregate passenger identities are unavailable but per-bus counts exist.
- platform_shell/live_dashboard.py — updated the two section headings.
- tests/test_level5_dashboard_presentation.py — added full-list, tie-order, totals, aggregate-only per-bus, zero, and mismatch assertions.
- tests/test_level5_passenger_tracker.py — added a mocked snapshot asserting stop and bus sums equal their independent category totals.
- tests/test_platform_shell.py — updated presentation expectations, including known zeros and aggregate-only per-bus map display.
- docs/P2_5_11_PASSENGER_COUNTS_ACCURACY_REPORT.md — this report.

No tracker, worker, Level 1–4 source, scenario, route, passenger demand, signals, database, or stored run records were modified.

## 9. Integrity and simulation safety

- Tests used synthetic in-memory observations and existing temporary test fixtures. No database or stored run record was accessed or changed.
- No SUMO or TraCI process was launched. Tests exercised mocked connections or dashboard formatting only.
- No Levels 1–4 source files were modified.
- This workspace has no .git metadata, so a repository-wide baseline diff is unavailable; the intentional files changed in this stage are listed above. Test execution may refresh local Python/pytest caches.
- The workspace has no .git metadata, so a repository-wide baseline diff is unavailable; the intentional files changed in this stage are listed above. Test execution may refresh local Python/pytest caches.
