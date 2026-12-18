# P2.5.9 — Passenger Metrics Accuracy Audit

**Final status: FINDINGS — METRIC SEMANTICS NEED CLARIFICATION**

## Scope and method

This is a read-only source and existing-test audit. No simulation was launched, no tests or experiments were run, and no database or run output was accessed or changed. Findings describe what the implementation computes; they do not validate an actual SUMO run.

## A. Walking Passengers (Estimated)

### Data path

1. `sumo_live_worker.py::collect_passenger_observation` queries active person IDs through `person.getIDList()`, waiting IDs at configured bus stops through `busstop.getPersonIDs()`, and bus occupancy through `vehicle.getPersonNumber()` (plus individual onboard IDs only if `vehicle.getPersonIDList()` is available). It does not populate `walking_person_ids`; the observation field remains `None`.
2. `sumo_live_worker.py::extract_live_snapshot` passes that observation to `PassengerTracker.update` and publishes the resulting passenger snapshot.
3. `sumo_passenger_tracker.py::PassengerTracker.update` computes walking as a residual when explicit walking IDs are absent and all three source totals are available:

   `walking_pax = active_pax - waiting_pax - onboard_pax`

   The value is emitted only when the residual is nonnegative. A negative residual sets an inconsistency and leaves walking unavailable (`None`). If any required source total is missing, walking is also unavailable (`None`).

4. `platform_shell/level5_adapter.py::Level5Adapter._sync_passenger_panel` binds `pax.walking_pax` directly to `pax_walking`; `None` is displayed as `—`. `platform_shell/live_dashboard.py::_build_level5_status` labels it “Walking Passengers (Estimated)” and provides a tooltip describing the residual calculation.

### Confirmed behavior and interpretation

- **It is not based on directly observed walking-person IDs in the live worker.** The tracker supports explicit IDs in its input contract, but the production worker does not supply them.
- The residual means **active persons not accounted for by the observed waiting and onboard totals**. The tracker does not observe their SUMO stage or prove they are walking. They may include walk-to-stop or walk-from-bus states, but the implementation cannot identify those separately or establish that every residual person is walking.
- The measure can be lower than the number of pedestrian figures visible in the 2D viewer. In `sumo_network_renderer.py::SumoNetworkRenderer._get_pedestrians` and `::_draw_pedestrians`, sidewalk walkers and bus-stop standers are explicitly decorative and “not SUMO data”; their positions/counts are generated from network geometry and deterministic hashes, and their animation uses simulation time. Those figures are not the population counted by the dashboard. The viewer code generates up to 90 decorative sidewalk walkers, plus 2–5 decorative standers per bus stop; this is not a SUMO person count.
- The dashboard calls the value “Estimated” and explains the residual in a tooltip. That is accurate about estimation, but does not say that the estimate is an unclassified residual or that viewer pedestrians are decorative. This distinction is easy to miss when comparing the number with the map.
- A missing required observation channel results in `None`, not zero. The adapter shows `—`; if the overall passenger snapshot is absent, it also shows unavailable/ready/off state as applicable.
- The worker publishes observations during simulation steps. The inspected adapter uses the current snapshot and does not substitute an older value when the walking field is unavailable. The calculation cannot identity-deduplicate aggregate bus occupancy against waiting IDs when individual onboard IDs are unsupported; inconsistent totals may produce a negative residual and unavailable result. A nonnegative residual can still absorb undercounts or other source discrepancies, so nonnegative does not prove the walking classification is correct.

### Assessment

The residual arithmetic is implemented consistently with its formula, but it is **not a directly measured walking count**. “Walking Passengers (Estimated)” is directionally appropriate, yet the population/source semantics need clearer disclosure. This audit cannot confirm that the residual equals the true number of people in SUMO walking stages.

## B. Current Average Waiting Time

### Data path and formula

`PassengerTracker.update` builds a unique set of passengers currently observed in all available stop queues. When a passenger first appears in a stop queue, or is observed at a different stop, the tracker records the current simulation time as `wait_start_time_s`. While the same passenger remains at the same stop, that timestamp is retained.

For current waiting set `W_t`, the calculation is:

`live_avg_wait_s = round(mean(max(0, t - wait_start_time_i) for i in W_t), 3)`

It is produced only when the waiting observation channel exists, `W_t` is nonempty, and every current waiting passenger has a known wait-start timestamp. Otherwise it remains unavailable (`None`). The adapter displays it to one decimal place with `s`; the dashboard label is “Current Average Waiting Time (s)”.

### What is included

- Only passengers currently present in the observed stop queues, with a known current-stop wait start.
- It uses absolute simulation time minus the recorded start of the current observed queue interval. It does not sum snapshot intervals, so repeated snapshots do not repeatedly add elapsed time.
- A passenger who boards and is identified onboard leaves the current waiting set and therefore leaves this average. Historical verified wait is handled separately from this live metric.
- When a passenger changes observed stop, the current wait timestamp is reset to that observation time. The live value therefore measures the current observed queue interval, not necessarily all waiting accumulated across transfers.
- Duplicate IDs in a stop queue are set-deduplicated and recorded as an inconsistency. If any current waiting passenger lacks a timestamp, the average is unavailable rather than averaging only a subset. The `max(0, …)` prevents a negative age if timestamps are out of order; the tracker rejects a globally out-of-order simulation-time update by returning the prior snapshot with reconciliation incomplete.

### Why it increases and how it can decrease

For a stable group that remains waiting, each passenger’s elapsed time increases as simulation time advances, so their mean naturally increases. It can decrease when new passengers join the current queues with smaller elapsed waits, older passengers board/leave/complete and are removed, or the membership/current-stop intervals change. Thus a steadily rising value is expected for a waiting cohort that is not boarding; it is not evidence by itself of a calculation defect.

Existing unit test `tests/test_level5_passenger_tracker.py::test_22_23_live_waiting_time_and_journey_time` supplies a numerical example: at `t=10`, `p1` first appears waiting; at `t=40`, `p1` has waited 30 seconds and `p2` first appears waiting with 0 seconds. The implementation and assertion calculate `(30 + 0) / 2 = 15.0` seconds.

### Assessment

The calculation is mathematically consistent for **mean elapsed wait of passengers currently observed waiting**, not completed-trip average wait and not a cumulative historical average. The word “Current” and its tooltip support that meaning, though a more explicit label such as “Avg elapsed wait — current stop queues (s)” would reduce ambiguity. Missing timestamps do not inflate the result; they make it unavailable.

## C. “Counts reconciled”

In `PassengerTracker.update`, reconciliation can become true only when the current departed and arrived ID channels are available, cumulative departed and arrived totals are known, walking/waiting/onboard totals are known, no tracked inconsistency was detected, and the accounting equality holds:

`departed_total = walking_pax + waiting_pax + onboard_pax + completed_total + failed_total`

The adapter maps this boolean to “Counts reconciled”; otherwise it shows “Counts incomplete” (or a data-unavailable badge when the worker reports an error).

This checks completeness and equality of the tracker’s passenger accounting categories under the observed channels. It does **not** independently verify SUMO pedestrian stages, establish that the walking residual represents walking persons, validate the scientific meaning of each category, or validate the waiting-time formula. In the production worker, walking is calculated as the residual from active/waiting/onboard, so the conservation badge is not independent evidence that the residual’s semantic classification is correct. Treat it as an accounting/reconciliation status, not as scientific validation of either metric.

## D. Findings and recommended wording

| Metric or status | Confirmed finding | Assessment | Recommended clarification (not implemented) |
| --- | --- | --- | --- |
| Walking Passengers (Estimated) | Live value is active minus waiting minus onboard; worker supplies no explicit walking IDs. | Arithmetic is implemented; actual walking-state meaning is not verified. | Explain that this is an unclassified residual estimate. Where useful, disclose that map pedestrians are decorative and not SUMO counts. |
| Current Average Waiting Time | Mean elapsed time for the current observed waiting queue, from each passenger’s current queue-entry observation. | Correct for that definition; potentially ambiguous if read as historical/completed wait. | Use “Avg elapsed wait — current stop queues (s)” or equivalent. |
| Counts reconciled | Required channels complete, no detected inconsistencies, and passenger accounting totals equal. | Accounting check only; does not validate either metric’s scientific accuracy. | Describe it as passenger-count accounting reconciliation, not data/metric validation. |

## E. Source references

- `smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_live_worker.py::collect_passenger_observation` — TraCI passenger channels and constructed observation.
- `smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_live_worker.py::extract_live_snapshot` — tracker update and live snapshot path.
- `smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_passenger_tracker.py::PassengerTracker.update` — active/waiting/onboard state, waiting timestamps, residual walking formula, reconciliation predicate, and live average formula.
- `platform_shell/level5_adapter.py::Level5Adapter._sync_passenger_panel` — snapshot-to-dashboard bindings and unavailable display.
- `platform_shell/live_dashboard.py::UnifiedLiveDashboard._build_level5_status` — visible metric labels and tooltips.
- `smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_network_renderer.py::SumoNetworkRenderer._get_pedestrians` and `::_draw_pedestrians` — decorative visual pedestrians.
- `tests/test_level5_passenger_tracker.py::test_22_23_live_waiting_time_and_journey_time` — synthetic 15-second example; inspected, not run for this audit.
- `tests/test_level5_passenger_tracker.py::test_34_negative_walking_residual_produces_none_and_incomplete_reconciliation` — test name and assertions cover negative residual behavior; inspected, not run.

## F. Confirmed versus unresolved

**Confirmed from implementation:** the live production walking count is residual-derived; the worker does not supply direct walking IDs; the viewer’s visible pedestrians are decorative; missing required channels yield unavailable walking data; live average wait is computed from current queue membership and tracked wait-start timestamps; reconciliation is a passenger accounting equality with completeness and inconsistency gates.

**Unresolved from available source:** the actual SUMO stage/state of each residual person; whether every active/waiting/onboard API count is complete and mutually exclusive for a real run; how closely the residual matches a scientifically defined walking population; and whether the increasing values in the user’s observed run match actual queue membership/timestamps. No runtime evidence was collected under the read-only/no-SUMO constraint.

## G. Integrity

- Only this requested audit report was created in this stage.
- No application source, UI, tests, database, run records, or simulation outputs were modified.
- No SUMO or TraCI process was launched; no experiments were run.
- The canonical repository was not accessed or changed.
