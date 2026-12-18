# P2.6.1-W — Passenger Service Analytics Implementation Report (Data Layer Only)

**Status: IMPLEMENTATION PASS — HUMAN DATA UAT PENDING.** Implements the approved P2.6.1-V decisions D-1…D-4 as a metric data layer and view-model contract only. No dashboard visual redesign in this phase; no SUMO/TraCI launch; no new live simulation; production DB untouched by this phase's tests (isolated tmp stores throughout).

## 1. Implemented data layer

### Level 5 — artefact-authoritative waiting/journey analytics (D-1)
`platform_shell/run_results.py::_passenger_service_l5(record)` parses the run's own `personinfo.xml` (via the verified `parse_personinfo_xml`) and joins demand-XML boarding stops by passenger ID:

- **Per-journey total waiting** = Σ ride-stage `waitingTime` over the journey's ride stages (equivalently Σ(ride.depart − preceding walk.arrival); both computed, max abs difference exposed as `waiting_attr_vs_stage_max_diff_s`).
- **Per-boarding waiting** = each ride stage's `waitingTime`; exposed as `avg_wait_per_boarding_s` + `boarding_events`.
- **Per-stop waiting is per boarding event, never per journey origin:** the *i*-th ride stage is assigned to the *i*-th `<walk busStop=…>` entry for that passenger in `passengers_demand.rou.xml` (the stop walked to before that ride). A transfer wait is attributed to its own boarding stop; when the demand XML does not prove a boarding stop for a leg, the wait is counted in `boarding_events_without_stop_assignment` and assigned to **no** stop. Every per-stop entry carries `mean_s`, `n` (sample count) and `max_s`.
- **Journey duration** = personinfo `duration`; **in-vehicle** = Σ ride-stage durations; **walking** = Σ walk-stage durations (separately averaged, never merged).
- Population: `completed` journeys only (parser-verified), with ≥1 ride stage; per-journey waiting included only when every ride stage reports `waitingTime`. Incomplete journeys are excluded and the denominator (`eligible_completed`) is always exposed.
- Missing `run_directory`, missing/unparseable `personinfo.xml` ⇒ `passenger_service is None` (dashboard contract: Unavailable). Queue snapshots are never used.

### Levels 1–3 — additive end-of-run capture (D-4)
`compute_l13_passenger_service(output)` derives, from genuine passenger event times (`arrival_time_min`, `boarding_time_min`, `alighting_time_min`, `origin_stop_id`, completed population only): waiting mean/median/p95/max, journey mean/median/p95, average in-vehicle time, and per-stop waiting `mean_s`/`n`/`max_s`. Percentiles use linear interpolation (rank = q·(n−1)). Incomplete passengers are counted (`excluded_incomplete`), completed-but-unusable event times are counted separately (`excluded_completed_unusable`), and eligible waits with unknown origin are counted (`boarding_events_without_stop_assignment`) instead of being bucketed under a fake stop.

`UrbanRunPersistence.complete_engine_run` stores the payload additively as nested `available_metrics["passenger_service"]` (existing record structure, **no RunStore schema change**); a capture failure degrades to `metadata["passenger_service_unavailable_reason"]` and never blocks run completion. Historical L1–L3 records predating this phase have no payload → Unavailable (forward-only by design).

### Completion rate (D-2)
Existing derived card retained with the approved label **“Derived — Passenger Cohort Completion Rate”**, computed as `completed ÷ departed × 100`, guarded (departed > 0 required, otherwise Unavailable), with the note that cohort completion is not simulation duration completion.

### Bus service (D-3)
`_bus_performance` reports genuine per-bus boardings (personinfo ride stages), average ride duration, and **passenger-seconds** (Σ ride durations — verified source; `0.0` only when the bus has zero ride stages, `None` when rides exist but durations are missing). **No utilization percentage is calculated or displayed.** Trip duration/average speed come from `tripinfo.xml` (real SUMO `<tripinfo>` elements parsed; `<vehicle>` retained as a compatibility fallback). Buses present in `stopinfo.xml` but with zero ride stages are reported with `boardings=0` instead of being omitted (e.g. B2_2 in the audited run). Line rollups sum boardings over buses present in evidence; no line passenger-seconds total is published (a partial sum would be misleading).

### Level 4
`passenger_service` is forced to `None` in the view-model for `x_junction` regardless of record contents — all passenger-demand metrics remain **Not simulated**.

## 2. Exact formulas (as implemented)

| Metric | Formula | Numerator / denominator | Source |
|---|---|---|---|
| L5 avg total waiting | mean over completed journeys of Σ_ride `waitingTime` | Σ per-journey waits / completed journeys with all ride waits present | `personinfo.xml` |
| L5 avg wait per boarding | mean over ride stages of `waitingTime` | Σ stage waits / ride stages with wait present | `personinfo.xml` |
| L5 avg waiting by stop | mean of boarding waits assigned to that stop (`n` always shown) | Σ waits at stop / assigned boarding events at stop | personinfo × demand XML (per-leg walk `busStop`) |
| L5 journey / in-vehicle / walking | personinfo `duration`; Σ ride durations; Σ walk durations | per completed journey, then averaged | `personinfo.xml` |
| L1–L3 waiting per passenger | `boarding − arrival` (single boarding; no transfers modeled) | completed passengers with usable times | engine passenger records |
| L1–L3 journey / in-vehicle | `alighting − arrival` / `alighting − boarding` | same population | engine passenger records |
| Cohort completion rate | `completed ÷ departed × 100` | both cumulative from tracker summary; departed > 0 required | `passenger_summary` metadata |
| Boardings per bus/line | count of ride stages by `vehicle` / line prefix | all ride stages in personinfo | `personinfo.xml` (+ `stopinfo.xml` presence for zero-boarding buses) |
| Passenger-seconds per bus | Σ ride-stage durations for that bus | — (secondary metric, verified source) | `personinfo.xml` |

## 3. Verification against your actual latest run (read-only)

Recomputed through the new code from `j2_r14_scurve_isolated_S3_seed42_20261215_180818` artefacts (record untouched):

- Eligible completed journeys **61**; waiting **mean 375.557 s, median 377.0 s, p95 718.0 s, max 1019.0 s**; avg wait per boarding 375.557 s (61 events, single-ride demand); journey **mean 561.344 s**, median 567.0 s, p95 972.0 s; avg in-vehicle 153.049 s; avg walking 32.738 s; `waiting_attr_vs_stage_max_diff_s = 0.0`.
- Per-stop (mean s, n): BS21 (704, 1), BS10 (596, 4), BS17 (573, 1), BS19 (544.5, 2) worst; BS11 (34, 1), BS05 (51, 3) best; 61/61 boarding waits assigned, 0 unassigned — matching the P2.6.1-V audit values.
- Boardings: B1_1 21 (3629 passenger-seconds), B1_2 5 (714), B2_1 18 (2611), **B2_2 0 (0.0)**, B3_1 16 (2170), B3_2 1 (212); lines B1 26 / B2 18 / B3 17.

## 4. Tests executed (exact results)

- `test_l5_waiting_analytics_from_personinfo_with_transfer` — known waits incl. a two-ride transfer journey (total 260 = 200+60): per-journey mean/median/max, per-boarding mean 120 over 3 events, per-stop BS01 100 / BS03 200 / BS07 60 (transfer wait attributed to its own stop), attr-vs-stage diff 0.0.
- `test_l5_transfer_wait_without_proven_stop_is_not_assigned_to_origin` — transfer leg with no demand-proven boarding stop: origin stop keeps only its own 200 s wait, 1 boarding wait unassigned, per-journey total still 260 s.
- `test_l5_waiting_analytics_unavailable_without_artifacts` — missing run artefacts ⇒ `passenger_service is None`.
- `test_l4_passenger_service_is_none_not_simulated` — L4 view-model `passenger_service is None` even with a stray payload present.
- `test_l13_passenger_service_capture_from_real_engine_output` — real SimPy output through `UrbanRunPersistence` into a tmp store: nested payload present, eligible == persisted completed count, per-stop keys ⊆ {ST01, ST20}, view-model surfaces it unchanged.
- `test_bus_performance_from_run_artifacts` (updated to the real `<tripinfo>` tag) + new `test_bus_performance_zero_boarding_bus_from_stopinfo` — boardings, passenger-seconds, zero-boarding bus from stopinfo evidence.
- Focused suites (run_results + post_stop + persistence): **52 passed**.
- **Full suite ×2: 285 passed in 16.90s and 17.39s**, exit 0 both.

## 5. Corrections made during this phase's verification

Independent re-verification of the first implementation draft found and fixed three defects before reporting (no visual/dashboard changes were made):

1. **Transfer waits were assigned to the journey origin stop** (total wait bucketed under the origin). Fixed to per-boarding-event assignment from demand-XML walk stops, with unassigned counting (see §1). The previous expectation (BS03 mean 260 s for a 200+60 transfer) is deliberately superseded.
2. **Bus tripinfo parsing used `<vehicle>` elements**, which do not exist in real SUMO `tripinfo.xml` (elements are `<tripinfo>`); the branch was dead on real artefacts. Fixed, with the test fixture corrected to the real tag.
3. **Completion-rate label** did not match the approved D-2 wording; relabelled exactly, and L4 `passenger_service` is now hard-forced to `None` in the view-model.

## 6. Preservation evidence

- Scope: `platform_shell/run_results.py` (data layer), `platform_shell/urban_run_persistence.py` (additive capture only), `tests/test_run_results.py`. Engines/semantics, L4 timetable, tracker, demand generation/rates, worker observation, routes/stops/signals/geometry, Live Monitor calculations, stop/completion navigation, and the Comparison page: **untouched**. No dashboard visual redesign in this phase.
- **E3/E4-J baselines:** `verify_profile_hashes` → `net_match=True, stops_match=True` after implementation.
- **Database:** 62 rows (read-only count at phase end, integrity `ok`); all tests used tmp-isolated stores; no historical record modified, rewritten, or deleted; additive capture applies only to records completed after this change.
- **No SUMO/TraCI launch, no live simulation** in this phase.
- **Reporting incident (transparent):** an early draft of this report was mistakenly written over `docs/P2_5_29_CONTINUOUS_PASSENGER_DEMAND_IMPLEMENTATION_REPORT.md`. That file has been restored as a clearly-labelled reconstruction from verified facts (see its header); the authoritative P2.6.1-W report is this file at the specified path. No code or data was affected.

## 7. Limitations & next step (separate approval)

- Historical L1–L3 records predating this phase: per-stop/percentile waiting = Unavailable (forward-only capture, D-4).
- L5 artefact analytics require the run directory to survive; cleaned/missing artefacts degrade to Unavailable with reason. Per-stop assignment additionally requires the run's demand XML; without it, overall waits are still computed and all boarding waits are counted unassigned per stop.
- Completed-only averages exclude still-waiting/incomplete passengers (stopped runs understate eventual waits) — the denominator (`eligible_completed`, per-stop `n`) must be displayed by the future dashboard, which is the next presentation phase and was deliberately **not** done here. P2.6.2/P2.6.3 not started.

**Final status: IMPLEMENTATION PASS — HUMAN DATA UAT PENDING.** Stopping here for your review of the data contracts before any dashboard visual work.
