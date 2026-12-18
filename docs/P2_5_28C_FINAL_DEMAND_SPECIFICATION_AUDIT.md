# P2.5.28C — Final Passenger Demand Specification Audit (Read-Only)

**Executive verdict: PASS WITH FINDINGS.** The P2.5.28B specification is mathematically correct, internally consistent, deterministic as designed, and implementable within the stated boundaries without touching tracker, dashboard, worker observation, routes/stops/network, baselines, or the RunStore schema. Independent recomputation from authoritative XML reproduces every published example cutoff within rounding and the ~45-passenger expectation (45.6). Findings F-1…F-5 below are clarifications/hardening requirements for the implementation phase — none invalidates the design or its safety argument. No code, specification, database, route, stop, network, signal, geometry, or baseline changes were made; SUMO/TraCI was not launched and no simulation or demand generation was run (static XML arithmetic only).

## 1. Finding-by-finding audit table

| # | Area | Verdict | Evidence / required correction |
|---|---|---|---|
| F-1 | Free-flow formula & last-bus selection | ✅ PASS | `t_ff = dep + dist/13.89` recomputed for all 25 (line,stop) pairs; last pass always from the later departure (B1₂@450, B2₂@480, B3₂@936) — correct because distance is bus-independent. Units consistent (m ÷ (m/s) = s; departures in s). Signs correct; `t_safe = t_ff^last − (W+M)` with W=M=60 → B=120 s buffer composition is arithmetically sound |
| F-2 | Independent cutoff recomputation vs P2.5.28B examples | ✅ PASS (rounding only) | BS01 341.7 vs spec 342; BS05 430.6 vs 431; BS09 542.7 vs 543; B2 BS03 419.8 vs 420; B2 BS17 588.6 vs 589; B3 BS04 895.3 vs 895. All within ±0.5 s (spec rounds to integers; implementation should keep float and state rounding rule) |
| F-3 | Expected generation ≈45 | ✅ VERIFIED as expectation | Independent analytic sum: B1 14.65 + B2 15.88 + B3 15.03 = **45.55** (spec: 14.6/15.9/15.0 ≈45). It is a Poisson expectation (σ≈6.7 total), **not a cap** — individual runs vary; spec states this correctly |
| F-4 | Stop/route validity, destination-only stops | ✅ PASS with note | All 25 stops verified on-route with strictly increasing edge indices per line (B1: 1,2,3,4,5,11–15; B2: 0–7,10,11; B3: 0–7). Destination-only per line: BS10 (B1), BS18 (B2), BS23 (B3) — spec correctly lists BS23; note BS10 *originates* on B2 and BS09 originates on B3, so “destination-only” is per-line, which the spec's `(L,s)` indexing already expresses. No duplicate edges exist in any route (verified) — see F-5c |
| F-5 | Specification hardening (see §3) | ⚠ FINDINGS (non-blocking) | (a) margin rationale, (b) origin-index stability under exclusion, (c) duplicate-edge assumption, (d) seed bounds, (e) reproducibility scope — each with a one-line spec correction required before/at implementation |
| F-6 | RNG determinism & independence | ✅ PASS with note F-5e | Seed formula `seed*1_000_003 + line_idx*10_007 + origin_idx` is injective over tested range (0 collisions, seeds 0–4999 × 3 lines × 9 origins; offsets bounded by 20,022 ≪ 1,000,003 so cross-seed collision is arithmetically impossible for any seed range). Per-(line,origin) streams ⇒ excluding/re-rating one origin cannot perturb others **iff** origin_idx comes from the unfiltered sequence position (F-5b). Fixed iteration order (B1,B2,B3 × sequence order) + sorted output ⇒ identical inputs ⇒ identical schedules in the same Python environment (F-5e) |
| F-7 | Exclusion & failure behaviour | ✅ PASS with note F-5d | Spec §7: missing static data ⇒ origin excluded with reason in metadata; all-excluded ⇒ fail-fast (no silent zero-demand); `t_safe ≤ start` ⇒ zero generation for that origin (not an error) — all explicitly covered. Degenerate `dist=0` case not addressed (F-5d) |
| F-8 | Integration boundaries | ✅ PASS | Only generation (`sumo_passenger_demand.py`), Start wiring (viewer) and adapter UI/config persistence change; tracker accounting, dashboard cards, bus-row presentation, worker observation, routes/stops/signals/geometry, E3/E4-J baselines, RunStore schema/records all untouched by design. New config is additive inside the existing `record_json` blob |
| F-9 | Guarantee strength | ✅ PASS under stated assumptions | With A1 (maxSpeed bound), A2 (walk ≤ W; verified max walk distance 33.0 m ⇒ W=60 s covers ≥0.55 m/s walking), A3 (XML departures exact): passenger generated at `t ≤ t_safe` reaches the stop by `t_ff^last − M`, strictly before the earliest possible last pass. Errors in κ_hi, signals, dwell, congestion only delay passes further (safe direction). The guarantee is about *opportunity existence*, correctly not about wait duration or completion time |

## 2. Independently recalculated cutoffs (all origins; B=120 s, start=0)

| Line | Origin | dist (m) | t_ff_last (s) | t_safe (s) | E[gen] |
|---|---|---|---|---|---|
| B1 (dep 450) | BS01 | 162.5 | 461.7 | 341.7 | 1.27 |
| | BS02 | 471.1 | 483.9 | 363.9 | 1.35 |
| | BS03 | 835.3 | 510.1 | 390.1 | 1.44 |
| | BS04 | 1134.5 | 531.7 | 411.7 | 1.52 |
| | BS05 | 1397.8 | 550.6 | 430.6 | 1.59 |
| | BS06 | 1935.6 | 589.4 | 469.4 | 1.74 |
| | BS07 | 2216.6 | 609.6 | 489.6 | 1.81 |
| | BS08 | 2579.9 | 635.7 | 515.7 | 1.91 |
| | BS09 | 2954.1 | 662.7 | 542.7 | 2.01 |
| B2 (dep 480) | BS11 | 167.5 | 492.1 | 372.1 | 1.38 |
| | BS12 | 468.1 | 513.7 | 393.7 | 1.46 |
| | BS03 | 830.2 | 539.8 | 419.8 | 1.55 |
| | BS13 | 1259.4 | 570.7 | 450.7 | 1.67 |
| | BS14 | 1632.3 | 597.5 | 477.5 | 1.77 |
| | BS15 | 1961.8 | 621.2 | 501.2 | 1.86 |
| | BS16 | 2384.5 | 651.7 | 531.7 | 1.97 |
| | BS10 | 2668.7 | 672.1 | 552.1 | 2.04 |
| | BS17 | 3175.4 | 708.6 | 588.6 | 2.18 |
| B3 (dep 936) | BS19 | 242.5 | 953.5 | 833.5 | 1.98 |
| | BS20 | 559.4 | 976.3 | 856.3 | 2.04 |
| | BS21 | 866.6 | 998.4 | 878.4 | 2.09 |
| | BS04 | 1100.8 | 1015.3 | 895.3 | 2.13 |
| | BS22 | 1514.1 | 1045.0 | 925.0 | 2.20 |
| | BS12 | 1861.5 | 1070.0 | 950.0 | 2.26 |
| | BS09 | 2168.6 | 1092.1 | 972.1 | 2.31 |

Line totals: B1 14.65, B2 15.88, B3 15.03 → **45.55 expected** (spec ≈45 ✓). Edge indices strictly increasing per line (verified) ⇒ forward-span destinations on the same traversal remain valid for every generated passenger. Rates applied per origin as `line_rate × weight/Σweights` (uniform default ⇒ ÷9, ÷9, ÷7) with units passengers/minute → per-second in `expovariate(rate/60)` ✓; profile slicing (300 s, rate at interval start) is a documented approximation with negligible boundary bias at these rates.

## 3. Required specification corrections before implementation (F-5 detail)

- **F-5a — Margin rationale:** `M=60 s` does not protect against pass-time estimation error (that error is one-sided-safe). Its real roles: walk-time variance beyond `W`, SUMO insertion delay at `depart`, and boundary rounding. Restate §2 rationale accordingly (implementation unchanged).
- **F-5b — Origin index stability:** mandate `origin_idx` = position in the full unfiltered `LINE_STOPS[L]` sequence, so excluding an origin (missing data) cannot renumber other streams. (Filtering-then-enumerating would shift subsequent streams when an early origin is excluded.)
- **F-5c — Duplicate-edge assumption:** current routes have unique edges (verified), so first-occurrence `index()` is unambiguous *today*. Spec must state: if a route ever repeats an edge, occurrence must be selected by stop-sequence order, or the stop excluded as unreliable.
- **F-5d — Degenerate geometry & seed bounds:** require `dist(s,L) > 0` and at least one positive-length edge on the path, else exclude origin as unreliable; bound config `seed` to a stated range (e.g. 0…2³¹−1) in validation (injectivity holds for all integers, but UI/record sanity needs a bound).
- **F-5e — Reproducibility scope:** identical-output guarantee is scoped to the same Python/`random` implementation; `random()` core sequences are stable, but `expovariate`/`randint` helpers are not contractually frozen across major Python versions. Acceptance hash tests must run in the project's pinned environment.

## 4. Explicit assumptions that remain unproven

1. **A1** — Vehicles never exceed `maxSpeed` (default speed factor; no `speedFactor` on `smart_bus` — verified in XML text, unverified in live SUMO behaviour).
2. **A2** — Walk time from `departPos` to boarding point ≤ W=60 s (distance verified ≤33.0 m ⇒ needs walking speed ≥0.55 m/s; SUMO person speed not live-verified).
3. **A3** — XML departure times are exact insertion times (standard SUMO semantics; insertion delays only help safety).
4. SUMO boarding semantics used in §5 of P2.5.28B (capacity-aware boarding, indefinite waiting, no abandonment) — inherited from current-config inspection + persisted records, not live-verified in this audit.
5. κ_hi=2.0 as a *typical* (not bounding) pass-time estimate — records suggest ≈1.3–2.0 by leg; used only for reporting under this spec.

## 5. Implementation-readiness recommendation

**Ready for implementation approval subject to incorporating F-5a…F-5e into the specification text.** The mathematics is correct, the safety direction is sound (all estimation error falls on the safe side under A1–A3), expected generation (≈45.6 at provisional rates 2/2/1 with B=120) is reproducible from authoritative data, RNG design is collision-free and exclusion-stable (with F-5b honoured), and integration boundaries require no changes to tracker, dashboard, worker observation, routes/stops/network/signals, baselines, or RunStore schema. Remaining live-verification items (true pass times, walk speed, boarding under load) belong to the future authorized implementation's acceptance trace (P2.5.28B §9), not as blockers to approving the design.

**Confirmations:** read-only audit — no application code, specification, database (no reads that mutate; record evidence reused from prior read-only queries), routes/stops/network/signals/geometry, demand files, or baselines were modified; SUMO/TraCI not launched; no simulation or demand generation run; canonical repository untouched; this report is the only file created. **Verdict: PASS WITH FINDINGS — specification is ready for implementation approval once F-5 corrections are folded in. Stopping here; no P2.5.29 started.**
