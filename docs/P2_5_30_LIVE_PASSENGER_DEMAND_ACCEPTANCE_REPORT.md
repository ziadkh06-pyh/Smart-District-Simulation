# P2.5.30 — Live Continuous Passenger Demand Acceptance Validation Report

**Verdict: PASS WITH FINDINGS.** A controlled live SUMO/TraCI run of the implemented continuous demand (P2.5.29) satisfies every acceptance criterion §3 below on real execution evidence. Findings are harness/provenance notes, not demand-system defects (see §6). No code, configuration, routes, stops, signals, geometry, demand parameters, tracker, dashboard logic, or baselines were changed during validation; rates were not tuned; historical records were not modified (provenance in §5).

## 1. Exact configuration and run identity

| Item | Value |
|---|---|
| Path exercised | Real `SmartDistrict2DViewerApp.start_simulation` → continuous generator → `SumoLiveController` (TraCI worker thread) → `PassengerTracker` → viewer poll (standalone viewer surface; unified adapter shares the same viewer/worker/tracker code paths) |
| Profile | `j2_accepted_v5` — protected hashes verified pre-run: net `f67d2870…` match, stops `21536777…` match (§1 of session log) |
| Scenario / speed | S1 (low traffic input) · Max step speed |
| Simulation end | 1500 s (controlled short run; demand end var = 0 ⇒ resolves to sim end, per-stop cutoffs bind first) |
| Demand config (defaults, untuned) | seed 42 · start 0 s · rates **B1 2.0 / B2 2.0 / B3 1.0 passengers/min** · profile flat · W=60 s, M=60 s · κ_hi 2.0 (reporting only) |
| Run identity | `run_outputs/j2_accepted_v5_S1_seed42_20261215_024121` (contains generated `passengers_demand.rou.xml` + SUMO outputs); worker: 1500 steps, internal elapsed 29.7 s, **cleanup terminated_verified = True** |
| Harness note | The Tk polling harness hit its 600 s wall-clock safeguard *after* the worker had completed the sim (Tk update/render pumping in the headless script is slow); the final tracker summary and a t=1500 snapshot were nevertheless captured complete (see §6, Finding 1). The simulation itself finished cleanly inside SUMO. |

## 2. Live trace evidence (548 sampled snapshots, t = 2…1500 s)

- **Generation:** generated total **55** (B1 24 / B2 17 / B3 14; analytic expectation 45.6, Poisson-consistent). Max generated departure **747.36 s — beyond the legacy 743 s cutoff** ✓. Regenerating the same config offline produced a **byte-identical** demand XML to the live run's file ✓ (determinism in the live path, not just unit tests).
- **Departed (SUMO insertions):** rises to 53 by ~743 s and to the full **55 by t=751 s**, then flat — exactly the designed behaviour (last generated departure 747 s).
- **Waiting:** peaks **37 at t=463 s**, remains >0 until **t=1214 s** (long waits for late B3 passes), then 0 — genuine queue drainage, not disappearance.
- **Onboard:** first >0 at t=191 s, peaks **27 at t=782 s**.
- **Completed:** first >0 at t=283 s, reaches **55 by t=1311 s**.
- **Failed/removed:** **0 in every sample and in the final summary.**
- **Reconciliation:** `reconciliation_complete = True` in **548/548** sampled snapshots.
- **Buses:** all six observed from their departures (B1_1/B2_1 @2 s sampled, B1_2 @451 s, B3_1 @457 s, B2_2 @481 s, B3_2 @938 s) and present in snapshots through t=1500 s — empirically, the loop routes keep buses circulating beyond a single traversal (a positive deviation from P2.5.28A's single-traversal assumption; see Finding 2).

## 3. Per-origin cutoff verification (from the live run's own XML)

Recomputed `t_safe` per origin from static data (P2.5.28C method) and compared with actual generated departures in the run's XML: **22 of 25 origins generated ≥1 passenger; 0 cutoff violations** (every departure ≤ its origin's `t_safe`, closest margin 0.35 s at B1/BS01: 341.35 ≤ 341.7). The 3 zero-generation origins (B2/BS03, B2/BS14, B3/BS09; expectations 1.55/1.77/2.31) are ordinary Poisson zeros. **Excluded origins: none** in this run (all static data present) — exclusion behaviour itself remains unit-test-verified (P2.5.29), not live-exercised, and is recorded as such under criterion 4.

## 4. Passenger accounting reconciliation (final summary, from the live tracker)

`departed_total=55, completed_total=55, failed_removed_total=0, still_waiting=0, still_onboard=0, still_walking=0, reconciliation_complete=True` at t=1500 s: 55 = 0+0+0+55+0 ✓. Every generated passenger boarded (onboard peak 27) and completed (by 1311 s) — the conservative cutoffs delivered genuine boarding opportunities for 100% of generated demand in this run, with the longest waits explained by B3's late departures (456/936 s), exactly as designed.

## 5. Live Monitor observation & provenance

- A mid-run **real snapshot** (t=463 s: waiting 37, onboard 4, reconciled) was fed through the unified adapter's `_sync_passenger_panel` into a mounted Live Monitor: cards displayed **37 / 4** with badge `Passenger counts reconciled`, exactly two persistent total cards, layout unchanged (screenshot inspected; other tiles were not driven in this injection check — they are driven live by the viewer poll in the actual run, whose trace carries the same underlying snapshot fields).
- **Provenance:** the acceptance run used the standalone viewer path, which writes **no RunStore records** (records are created only by the unified adapter at Start). The run is identifiable by its `run_outputs/…20261215_024121` directory and this report. Production DB: 47 rows at session start; 49 at end — the two additions (00:38:52Z/00:38:56Z, interactive PID 33568, durations 2.0 s/88.2 s) **predate this run's launch (00:41Z)** and match the concurrent-operator pattern documented since P2.5.17; no validation activity wrote to the production store (screenshot/dashboard checks used temp stores). Integrity `ok`; no SUMO process remains.

## 6. Acceptance criteria verdicts & findings

| # | Criterion | Verdict | Evidence |
|---|---|---|---|
| 1 | Passengers generated continuously within windows | ✅ PASS | Departures from t≈90 s (first waits observed within minutes) through 747 s; departed rises monotonically to 55 by 751 s |
| 2 | No origin generates after its cutoff | ✅ PASS | 0 violations across 22 generating origins (recomputed `t_safe` vs live XML) |
| 3 | None after global demand end | ✅ PASS | Global end resolved to sim end 1500 s; max departure 747 s ≤ end; per-stop cutoffs bind earlier by design |
| 4 | Excluded origins = 0 generated + reasons | ✅ PASS (vacuous live) | No exclusions occurred (all data present); metadata `excluded_origins=[]`; exclusion semantics unit-verified in P2.5.29 |
| 5 | Genuine boarding opportunities | ✅ PASS | Onboard>0 from 191 s; all 55 generated passengers completed by 1311 s; buses present throughout |
| 6 | Tracker accounting consistent | ✅ PASS | Reconciled in 548/548 samples; final conservation exact |
| 7 | Totals reconcile (gen/wait/onboard/completed/removed) | ✅ PASS | 55 departed = 55 completed, failed 0, still_* 0 at end |
| 8 | Live Monitor real totals, two-card layout | ✅ PASS | Real t=463 snapshot displayed 37/4 with reconciled badge; card structure unchanged |
| 9 | No tracking/dashboard regression | ✅ PASS | Tracker/dashboard/worker code untouched by P2.5.29; live behaviour matches prior suites (254 passed pre-run) |

**Findings (non-blocking):**
1. *Harness timeout artifact:* the headless Tk polling loop hit its 600 s safeguard after the worker had already finished (worker elapsed 29.7 s; cleanup verified). Trace/summary capture was complete; the missed item is only the viewer's final `finished` flag in the harness, not sim completion. Future live harnesses should poll the controller directly or budget render pumping.
2. *Service-span assumption superseded (positive):* buses remained present through t=1500 s on loop routes, contradicting P2.5.28A's single-traversal assumption. Cutoffs remain safe (they bound generation by earliest-possible last pass), but expected unserved fractions in P2.5.28A were pessimistic — real service is longer. Calibration of demand end (P2.5.28A decision) should be revisited with this empirical span in a future phase; no change made now.
3. *Run-store provenance:* standalone-viewer live runs leave no RunRecord (by existing design); acceptance runs intended as evidence should use the unified adapter path or accept run-dir provenance as this report does.

**Final verdict: PASS WITH FINDINGS** — continuous demand is live-validated end-to-end (generation → SUMO → tracker → dashboard display path) with exact reconciliation; findings above are harness/provenance/service-span notes, none affecting demand correctness. No code, configuration, route, stop, signal, geometry, baseline, tracker, dashboard, or database changes were made during validation; rates were not tuned. Stopping here — P2.6 implementation not begun.
