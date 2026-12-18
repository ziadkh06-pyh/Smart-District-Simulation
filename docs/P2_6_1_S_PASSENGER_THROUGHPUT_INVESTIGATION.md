# P2.6.1-S Part A — Passenger Throughput Investigation (Read-Only)

**Question:** during a real Level 5 run at t=455 s the Live Monitor showed **36 waiting / 4 onboard**, 6 buses configured, counts reconciled — is boarding/service behaving correctly, or is something losing passengers?

**Answer: the observation is exactly what the verified demand+service system predicts. No passenger-loss defect is indicated.** At t=455 s only ~45 of 100 generated passengers had even departed; of those, only ~7–9 had boarded because the first buses had only just begun passing most stops (B1_2 departed at 450 s, B3_1 at 456 s, B2_2 at 480 s, B3_2 at 936 s). Waiting is supposed to be high at that moment; onboard is small because boarding had barely started. Every generated passenger in the reference run ultimately completed (55/55 in that run's demand file, failed=0).

**Provenance honesty:** the user's exact run **cannot be reconstructed from persisted records** — no per-time passenger series is stored in any RunRecord, and the closest candidate record (below) is a final summary, not a t=455 snapshot. This report therefore (a) identifies the candidate record without claiming identity, and (b) explains the mechanism using the P2.5.30 live reference trace (same generator, seed 42, same demand file — generation is scenario-independent), explicitly labelled as a *reference run*, never substituted for the user's run values.

## 1. Lifecycle trace (verified in current source)

Demand (`sumo_passenger_demand.py`, continuous generator since P2.5.29): per-(line,origin) Poisson arrivals, rates B1/B2 2.0/min, B3 1.0/min, seed 42, flat profile, per-stop conservative cutoffs `t_safe` (P2.5.28B/D). Each generated `<person>` departs SUMO at its `depart` time, walks to its origin stop, waits (`busstop.getPersonIDs`), boards its line's bus when it passes with capacity (`vehicle.getPersonNumber`/`getPersonIDList`), alights at destination, walks egress, and arrives → tracker COMPLETED. Tracker (`sumo_passenger_tracker.py`) maintains waiting/onboard(known+aggregate)/walking(residual)/completed/failed with conservation gating; dashboard (`_sync_passenger_panel`) displays waiting/onboard only when tracker map-sums match aggregates (else `—`). Full trace: P2.5.26 §2, re-verified unchanged by P2.5.29 (generator replaced, semantics identical).

## 2. The t=455 observation dissected

### 2.1 Candidate record & limits of reconstruction
Read-only store query: the only Level 5 passenger-ON record whose trajectory is compatible with “36 waiting / 4 onboard at 455 s” is the run started **2026-12-15T15:25:01Z (pid 29140, S3, stopped at 497 s, departed 48, completed 4, still-waiting 33, onboard 8 at stop)** — its final values are consistent with a t=455 reading of 36/4 moments earlier, but **identity cannot be proven** (no persisted time-series; final summary ≠ snapshot). Per instructions, its values are **not** substituted for the user's observation anywhere below.

### 2.2 Reference-run quantites at t=455 s (P2.5.30 run, S1, seed 42, same demand file)

| Quantity (distinct meanings!) | Value at t=455 s | Meaning |
|---|---|---|
| Generated & departed into SUMO | **45** | Cumulative insertions ≤455 s (from demand XML: B1 23, B2 15, B3 7) — of 55 total generated in this run (per-stop cutoffs bind ≤972 s, so the 7200 s default window produces the same total) |
| Waiting (instantaneous) | **36** | Travellers at stops awaiting a bus |
| Onboard (instantaneous) | **4** | Travellers currently riding (B1_1: 2, B2_1: 2; B1_2 has 0 — it departed at 450 s and had not yet reached a loaded stop) |
| Walking | 2 | To/from stops |
| Completed (cumulative) | 3 | Finished journeys by 455 s (B1: 2, B2: 1 per artefact parse) |
| Failed/removed (cumulative) | **0** | Nothing lost |
| **Cumulative boarded** (derived bounds) | **7–9** | completed(3) + onboard(4) + alighted-still-walking(0–2 of the walking 2) — the tracker does not expose this cumulative directly in snapshots; bounds stated, not invented as a point value |

Conservation at 455 s: 45 departed = 36 waiting + 4 onboard + 2 walking + 3 completed + 0 failed ✓ (reconciled badge was truthful).

### 2.3 Why so few had boarded — service timing, verified
Buses are the constraint, not demand or tracking: by 455 s only **B1_1 and B2_1** (departed t=0) had traversed most of their routes; B1_2 departed at 450 s (just entered), B3_1 at 456 s (not yet), B2_2 at 480 s, B3_2 at 936 s. Per-stop last-pass times (P2.5.28A/C) show first passes spread over ~12–250 s (free-flow) but real signalised passes later; waiting accumulated because demand front-loads (B1/B2 windows open at 10–15 s, arrivals Poisson from t=0) while line service is two departures per line. Boarding events therefore cluster after each bus arrival at a stop — exactly the trace pattern (onboard first >0 at 191 s; B1_2's entry at 451 s lifts onboard 3→4).

### 2.4 Distribution across lines / buses / stops (reference run)
- **Waiting by stop at 455 s:** spread across 17 stops (BS16: 5; BS02/07/08/09/10: 3 each; B3 stops BS19: 2, BS22: 1 even though B3_1 hadn't departed — those travellers' first opportunity is B3_1 at ≥953 s free-flow). No single-stop pathology; accumulation is line-wide, driven by departure spacing.
- **Boardings per bus (whole reference run, personinfo ride stages):** B1_1 16, B1_2 8, B2_1 17, **B2_2 0**, B3_1 13, B3_2 1. Unevenness is structural: second buses depart at 450–936 s after most demand departures have already been collected by first buses, and B2_2 (480 s) apparently passed stops after their queues had drained / its ride stages recorded no boardings in this run. This is a service-pattern observation, not a tracking loss (completed = departed = 55, failed = 0).
- **Waiting times (reference run, personinfo):** completed journeys' SUMO `waitingTime` mean **415.6 s** — long waits are real and explained by ~450 s bus spacing per line, not by stalls.
- **Per-line waiting at 455 s** is not directly observable from the snapshot (waiting_by_stop aggregates shared stops; persons are line-assigned internally): onboard-by-bus *is* exact per bus (above). Any per-line waiting split for the user's run would be an estimate — not presented as one.

### 2.5 Verdicts on the six candidate explanations (mission §3)
**A** partially (by end of run all board; at 455 s most had *not yet* boarded — correctly waiting) · **B** no (demand was still generating: departed rises to 55 by 747 s in reference; user's run at 497 s had departed 48 and rising) · **C** no (stops assigned and queues observed per stop) · **D** no (tracker snapshots evolve every sample; reconciled 548/548 in reference) · **E** no (display gate + conservation; 36+4+2+3+0=45=departed) · **F** no (failed=0 everywhere; no abandonment mechanism exists).

## 3. Realism assessment

The system now behaves like a sparse-headway bus service with continuous demand — **operationally coherent**, which is why waiting peaks mid-run and drains as buses pass. Remaining realism gaps (design-level, not defects): (1) only two departures per line all run (loop routes keep those same buses circulating — observed present through 1500 s in P2.5.30 — so “departures” are first-entry times, not headways); (2) uniform stop weights and forward-only destinations; (3) flat profile default; (4) waiting-time experience is dominated by first-bus arrival times, so average waits of ~7 min are structural at current frequencies. A configurable continuous model (rates/profiles/weights/windows per P2.5.27–28D) is implemented; making waits *shorter* would require service changes (more departures/buses) — protected network/schedule territory, explicitly out of scope here.

## 4. Evidence & uncertainties

- **Code:** generator (`sumo_passenger_demand.py` continuous section), worker observation (`sumo_live_worker.py:267ff`), tracker accounting (`sumo_passenger_tracker.py:405-480`), dashboard gating (`level5_adapter.py` `_sync_passenger_panel`), bus departures/capacity (`bus_routes_e4j_p0.rou.xml`).
- **Persisted records (read-only):** candidate-run identification and its limits above; 18–20 summarized ON runs all `failed=0`, departed plateaus at configured counts.
- **Reference live run (P2.5.30):** 548-sample trace + demand XML + personinfo artefacts — used *only* for mechanism/quantities at t=455 s, labelled everywhere as reference, never as the user's values.
- **Unverified:** the user's exact run identity/scenario at t=455 (no persisted series to match 36/4 against); live boarding micro-behaviour at individual stops (inferred from snapshots/artefacts, not observed curbside).

**Investigation confirmation:** read-only — no code, demand, routes, signals, geometry, tracker, dashboard, or database changes; no SUMO launch or new simulation in this part. Part B (dashboard redesign) follows separately in the implementation report.
