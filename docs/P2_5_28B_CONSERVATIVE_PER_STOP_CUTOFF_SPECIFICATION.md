# P2.5.28B — Conservative Per-Stop Cutoff Specification (Level 5 Demand)

**Status: CONSERVATIVE CUTOFF DESIGN READY FOR HUMAN APPROVAL — NOT IMPLEMENTED.** Read-only design phase: no code, configuration, database, routes, stops, network, tracker, dashboard, or baseline changes; SUMO/TraCI not launched; no simulation started. Builds on P2.5.27 (design) and P2.5.28A (calibration). All pass times below are computed analytically from static XML (routes, network edge lengths, stop positions) — formulas are exact; their *interpretation* as bounds is labelled per term. **Hardened per P2.5.28D:** audit findings F-5a…F-5e from `P2_5_28C_FINAL_DEMAND_SPECIFICATION_AUDIT.md` incorporated (margin rationale, stable origin indexing, duplicate-edge rule, degenerate-distance/seed bounds, reproducibility scope). No cutoff value, rate, or expected-total figure was changed by the hardening.

## 1. Definitions (four distinct times that must not be conflated)

For bus line `L`, origin stop `s`, departing buses `b ∈ B_L` with XML departure times `dep_b`, route distance from route start to the stop midpoint `dist(s,L)` (sum of preceding edge lengths + stop midpoint offset — computed exactly as in P2.5.28A), and vehicle `maxSpeed` `v_max = 13.89 m/s`:

**Duplicate-edge rule (audit F-5c).** `dist(s,L)` today uses the **first occurrence** of the stop's edge in the route edge sequence. That is unambiguous for the current network — all three routes have only unique edges (verified in P2.5.28C: B1 20/20, B2 12/12, B3 8/8 unique). If a future route repeats an edge, first-occurrence matching is **forbidden**: the occurrence must be selected route-order-aware (the occurrence consistent with the stop sequence order for that line), and if no occurrence can be selected unambiguously the origin is excluded as unreliable (§7) — never guessed.

| Term | Formula | Meaning | Guarantee level |
|---|---|---|---|
| **Free-flow pass time** `t_ff(b,s)` | `dep_b + dist(s,L)/v_max` | Earliest physically possible arrival of bus `b` at stop `s` if it travelled the whole way at max speed | **Lower bound** on actual pass time (SUMO vehicles respect `maxSpeed` with default speed factor 1.0 — no `speedFactor` is set on `smart_bus`; acceleration, signals, stops, congestion only delay). Assumption flagged in §7 |
| **Conservative estimated pass time** `t_est(b,s)` | `dep_b + κ_hi · dist(s,L)/v_max`, `κ_hi ≥ 1` configurable (default 2.0, see §3) | *Estimate* of the real pass time for reporting/expected-span purposes | **No guarantee.** P2.5.28A records suggest real κ ≈1.3–2.0 varying by leg; κ_hi must never be used for generation cutoffs |
| **Last free-flow pass** `t_ff^last(s,L)` | `max_b t_ff(b,s)` (always the last-departing bus) | Earliest possible *last* boarding opportunity at `s` | Lower bound on the real last opportunity |
| **Last safe generation time** `t_safe(s,L)` | `t_ff^last(s,L) − B`, `B = W + M` (§2) | Latest permissible generated departure time for a passenger originating at `s` | **Conservative by construction:** generated at `t ≤ t_safe`, the passenger reaches the stop (walk allowance `W`) before the earliest possible last pass, with margin `M` covering walking-time and passenger-insertion variability beyond `W` — **not** free-flow pass-time estimation error (that error is one-sided: real passes are never earlier than `t_ff` under A1, §7; audit F-5a) |
| **Actual boarding opportunity** | Real SUMO pass time (unknown pre-launch) | When a passenger can truly board | ≥ `t_ff` per bus; ≥ `t_safe + B` for the last bus. The design guarantees an opportunity *exists at or after* stop arrival; it does not guarantee which bus, seat availability beyond capacity checks in §5, or trip completion time |

## 2. The cutoff rule (normative)

```
For each line L and origin stop s ∈ LINE_STOPS[L][:-1]  (last stop never originates: forward-span rule):
    t_safe(s,L) = max_b ( dep_b + dist(s,L)/v_max ) − (W + M)
    generate arrivals for origin s only while arrival_time ≤ t_safe(s,L)
    also bounded by global demand window:  demand_start_s ≤ arrival ≤ min(t_safe(s,L), demand_end_s)
```

Parameters (new configuration, §6): `walk_allowance_s W` (default **60 s**) and `estimation_margin_s M` (default **60 s**), total default buffer **B = 120 s**, validated `0 ≤ W, M ≤ 600`, `B ≤ 900`.

**Why this is conservative.** Actual last pass `T_last ≥ t_ff^last` (lower-bound argument above). A passenger generated at `t ≤ t_safe` needs walk time `w ≤ W` (assumption §7: walk distance ≤ ~50 m at ≥0.85 m/s) to reach the stop, arriving by `t + W ≤ t_ff^last − M ≤ T_last − M < T_last`. So at least the last bus pass remains available even if every bound is tight. **Margin `M` protects against walking-time and passenger-insertion variability beyond allowance `W`** (slower walk than assumed, insertion delay at `departPos`) — it is *not* protection against free-flow pass-time estimation error, which needs no protection in this direction: errors in `κ_hi`, traffic, dwell, or signals only push `T_last` later, the safe direction (audit F-5a). The one unsafe direction would be a bus arriving *before* free-flow, which `maxSpeed` forbids under the stated assumption.

**Worked examples (B = 120 s, start = 0; distances/passes computed from static XML in P2.5.28A):**

| Line–stop | Bus passes (free-flow) | `t_ff^last` | `t_safe` (B=120) |
|---|---|---|---|
| B1 BS01 | 12 s, 462 s | 462 s | **342 s** |
| B1 BS05 | 101 s, 551 s | 551 s | **431 s** |
| B1 BS09 | 213 s, 663 s | 663 s | **543 s** |
| B2 BS03 | 60 s, 540 s | 540 s | **420 s** |
| B2 BS17 | 229 s, 709 s | 709 s | **589 s** |
| B3 BS04 | 535 s, 1015 s | 1015 s | **895 s** |
| B3 BS23 *(destination-only, never originates)* | 630 s, 1110 s | 1110 s | — (no cutoff needed) |

Expected generation under provisional rates (B1/B2 2.0/min, B3 1.0/min, uniform origins, `t_safe` cutoffs, start 0): **B1 ≈14.6, B2 ≈15.9, B3 ≈15.0 — total ≈45 passengers** (Poisson σ ≈ √45 ≈ 7). This is the honest cost of the guarantee: roughly half of P2.5.28A's global-end scenarios, because early stops (B1/B2 from ~340 s) stop generating long before B3's last passes (~970 s). Buffer sensitivity (same method): B=60 s → ≈52 total; B=0 → ≈58. Approving larger expected volumes requires higher rates (capacity allows it, §5) — not weaker cutoffs.

## 3. Reassessment of the 2.0× factor

P2.5.27/28A used `κ = 2.0` to estimate real pass times. **Verdict: keep `κ_hi = 2.0` only as a reporting estimate; remove it from any safety role.**
- As an *upper* estimate it is plausible but unproven: persisted runs show last boardings/alightings between free-flow and ~2× bounds (onboard still present at 1095 s; all complete by 1255–1539 s), and congestion/dwell could exceed 2× on individual legs. Treating 2.0× as a guaranteed pass time (as a cutoff based on `t_est` would) is anti-conservative: it permits generation up to that inflated time, stranding passengers whenever reality is faster than 2× (e.g. B1 BS01: `t_est^last` at κ=2 is 450+23=473 s… vs cutoff-safe 342 s — a 131 s stranding window).
- The specification therefore separates the two roles permanently: **`κ_low = 1.0` (physical lower bound) drives cutoffs; `κ_hi` (default 2.0, configurable 1.0–4.0) drives only expected-span reporting** in generation metadata (`expected_last_pass_est_s` per stop), never generation decisions.

## 4. Generation algorithm with per-stop cutoffs (design)

Per (line, origin) independent Poisson process — preferred over per-line rejection sampling because each origin gets its own clean stream and cutoff semantics:

```
for line L in (B1, B2, B3):                      # fixed order
  for origin_idx, s in enumerate(LINE_STOPS[L][:-1]):   # index from the FULL unfiltered sequence (F-5b)
    stream = Random(seed*1_000_003 + line_idx*10_007 + origin_idx)   # §5
    rate_s(t) = (rates_per_min[L] * stop_weight[s] / Σweights) * profile_multiplier(t)   # per-minute → /60 per-second
    t = demand_start_s
    while True:
        t += stream.expovariate(rate_s(t)/60)    # rate evaluated at interval start (300 s profile slices; documented approximation)
        if t > min(t_safe(s,L), demand_end_s): break
        dest = forward span 1..min(4, ...) via stream.randint     # unchanged rule
        emit person(depart=t, walk→s, ride lines[L], walk)         # existing XML shape/positions
```

- **Stable origin indexing (audit F-5b):** `origin_idx` is the position in the full unfiltered `LINE_STOPS[L]` sequence. Excluding an origin (§7) removes only that origin's stream; it must never renumber later origins, so excluded/failed origins cannot alter any other origin's random sequence. (Inserting a new stop mid-sequence renumbers later origins by construction — that is a configuration change requiring a new demand version, not an exclusion side-effect.)
- Passengers generated before a cutoff always have a valid forward destination: the span rule and monotonic on-route order (verified P2.5.28A) are unchanged, and any bus boarding them at `s` traverses their destination later on the same pass.
- A passenger may miss earlier buses and board the last one — waiting time is whatever SUMO produces; accounting (tracker) already handles this. Cutoffs guarantee *opportunity*, not promptness.
- Profile slicing applies per origin process identically (multiplier at interval start), preserving determinism.

## 5. Capacity & queue behaviour under this specification

- Fleet capacity is unchanged: 6 buses × 80 = 480 boardings maximum, each bus one traversal. At provisional rates + cutoffs, expected total ≈45 passengers spread over ~970 s — per-pass stop queues of ~0–3. Capacity never binds; do not raise rates on capacity grounds alone.
- If a future configuration raises rates until queues approach bus capacity, SUMO boarding (capacity-aware) leaves excess passengers waiting for the next/last pass — and with per-stop cutoffs they were generated before that pass, so they board it if capacity remains; overflow beyond the last bus becomes still-waiting (conservation intact, failed=0). No new policy is invented here; the behaviour is SUMO's existing one, to be confirmed in an authorized live acceptance run.
- Accumulation risk is bounded by construction: generation at each stop stops `B` seconds before its earliest possible last pass, so post-service accumulation can only arise from walk-time/insertion variability beyond `W + M` (assumption §7) — not from pass-time estimation error, which is one-sided-safe (F-5a).

## 6. Configuration schema (proposed, additive)

```python
@dataclass(frozen=True)
class ContinuousDemandConfig:
    enabled: bool = False
    seed: int = 42
    demand_start_s: float = 0.0
    demand_end_s: float | None = None        # global cap; per-stop t_safe usually binds earlier
    rates_per_min: dict[str, float] = {"B1": 2.0, "B2": 2.0, "B3": 1.0}   # PROVISIONAL, unvalidated
    profile: str = "flat"                    # "flat" | "two_peaks"
    stop_weights: dict[str, tuple[float, ...]] | None = None   # per line, origins only; None=uniform
    walk_allowance_s: float = 60.0           # W
    estimation_margin_s: float = 60.0        # M
    estimate_factor_hi: float = 2.0          # κ_hi, reporting only — never cutoffs
    max_passengers: int | None = None        # optional hard cap across all lines
```

Persisted additively under `run_configuration.passenger_demand` (mode `continuous_v1`); legacy fixed-count records remain readable (absence ⇒ legacy). Validation: `0 ≤ start < end ≤ end_s`; rates ∈ [0, 20]/min, ≥1 positive when enabled; weights length/value rules per P2.5.27; `0≤W,M≤600`, `W+M≤900`; `1≤κ_hi≤4`; **`seed` ∈ [0, 2³¹−1]** (audit F-5d — the mixing formula is injective for any non-negative seed, but configuration/record sanity requires a stated bound; out-of-range seeds are rejected, never clamped). Failure ⇒ existing fail-fast Start error, no SUMO launch.

## 7. Assumptions, failure modes, and “no reliable estimate” handling

**Assumptions (each labelled, each falsifiable in a future authorized live run):**
A1. Buses never exceed `maxSpeed` 13.89 m/s (no `speedFactor>1` configured on `smart_bus` — verified in route XML). *If violated, free-flow stops being a lower bound and cutoffs lose their guarantee.*
A2. Walk time from generated `departPos` to stop boarding point ≤ `W` (60 s): walk distance ≤ ~50 m (18 m approach + within-stop travel; `departPos` derivation `sumo_passenger_demand.py:154`) at pedestrian speed ≥0.85 m/s. SUMO default walking speed is not asserted here — `W` is configurable precisely because this needs live confirmation.
A3. Departure times in route XML are exact insertion times (they are the XML source of truth; SUMO `departLane/departPos` delays are outside generation control but only delay passes further — safe direction, except congestion-driven *earlier* arrival is impossible per A1).

**No reliable estimate for a stop** (missing stop/edge-length/route membership, unparsable static data, ambiguous duplicate-edge occurrence per §1, **degenerate distance `dist(s,L) = 0` or a route path with no positive-length edge (reason `degenerate_zero_distance`, audit F-5d)**, or `t_safe ≤ demand_start`): that origin is **excluded** (generates nobody), recorded in generation metadata as `excluded_origins: [{stop, line, reason}]`; other origins proceed on their unrenumbered streams (§4, F-5b). If every origin of a line is excluded, the line generates nobody (warning in meta). If all origins are excluded, generation fails fast (same error path as today's compatibility failures). A pass-time estimate is **never fabricated** (no network-average or guessed defaults), and `κ_hi` is never substituted for a missing lower bound.

## 8. Determinism (preserved, strengthened)

Per-(line, origin) streams seeded by integer mixing of the master seed (formula in §4) — streams are independent of profile/rate changes on other lines/stops, and of origin exclusions (§4 numbering rule); draw order per stream is fixed (arrival → span); generation is a pure function of (profile static data, config) computed synchronously at Start; identical config+seed ⇒ byte-identical XML (acceptance via hash). Tracker/dashboard/worker untouched, so their determinism/conservation behaviour is inherited unchanged.

**Reproducibility scope (audit F-5e).** The byte-identical guarantee applies **within the project's pinned Python/runtime environment**. CPython's Mersenne-Twister core (`random()`) is stable across versions for a given seed, but helper distributions used here (`expovariate`, `randint`) are not contractually frozen across major Python versions — no cross-version bit-for-bit equivalence is promised for generated schedules. Acceptance hash tests must run in the pinned environment, and the environment version belongs in the generated metadata for provenance. Excluding this caveat would overstate the guarantee; including it does not weaken determinism where it matters (same environment, same inputs ⇒ identical demand).

## 9. Future acceptance criteria (not claimed)

1. XML audit: every emitted departure ≤ its origin's `t_safe` (recomputed independently from static XML) and ≤ `demand_end_s`; excluded origins listed with reasons; no origin emits after its last free-flow pass minus buffer.
2. Determinism: two generations (same process and restarted) byte-identical; changing B1 rate leaves B2/B3 departure lists unchanged.
3. Expected-count sanity: generated totals within Poisson tolerance of analytic expectations (≈45 at defaults, B=120).
4. Authorized live run (separate approval): departures continue past 743 s; no generated passenger misses their line's last pass due to generation timing (still-waiting at end ≈ only those generated within margin error, with failed=0 and reconciliation true); dashboard still tracker-sourced, exactly two passenger cards.
5. Protected baselines/routes/stops hashes unchanged; full test suite green with new generator tests; production DB untouched by tests.

## 10. Decisions requiring human approval

- **C-1 Buffer split:** W=60 s + M=60 s (total 120 s) defaults — accept walk/margin assumptions (A2) pending live confirmation?
- **C-2 κ_hi role:** reporting-only at default 2.0 (recommended) vs removing the estimate entirely.
- **C-3 Provisional rates:** 2.0/2.0/1.0 passengers/min accepted as *starting* calibration (≈45 expected under cutoffs), with live recalibration expected.
- **C-4 Exclusion policy:** silently-excluded origins with metadata (recommended) vs fail-fast on any missing estimate.
- **C-5 Global end default:** `demand_end_s=None` (sim end; per-stop cutoffs bind) vs explicit 1800 s cap now redundant under cutoffs.

**Confirmation:** read-only design only — no implementation, configuration, database, SUMO, simulation, or baseline changes occurred; only this specification was created. **CONSERVATIVE CUTOFF DESIGN READY FOR HUMAN APPROVAL — NOT IMPLEMENTED.**
