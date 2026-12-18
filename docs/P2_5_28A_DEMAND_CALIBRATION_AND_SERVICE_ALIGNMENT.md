# P2.5.28A — Demand Calibration & Service Alignment Investigation (Level 5)

**Final status: CALIBRATION INVESTIGATION COMPLETE — AWAITING HUMAN APPROVAL.** Read-only: no source, configuration, database, route, network, stop, tracker, dashboard, or baseline changes; SUMO/TraCI not launched; no simulation started. All times below are computed analytically from static files (`bus_routes_e4j_p0.rou.xml`, profile net/stops XML) plus read-only persisted run records — **not** from a live run. Free-flow times are lower bounds; “scaled” rows are explicitly-labelled estimates.

## 1. Verified bus service coverage (facts)

Fleet (from `bus_routes_e4j_p0.rou.xml`, verified by parsing): 6 buses, 2 per line, `smart_bus` **personCapacity = 80**, maxSpeed 13.89 m/s. Each bus runs its route **once** (SUMO vehicles do not repeat a route); there is no later service after a bus finishes.

| Line | Buses (departures) | Route length | Free-flow traversal |
|---|---|---|---|
| B1 `route_B1_RT` (20 edges) | B1_1 @0 s, B1_2 @450 s | 3.53 km | 254 s |
| B2 `route_B2_Loop` (12 edges) | B2_1 @0 s, B2_2 @480 s | 3.60 km | 259 s |
| B3 `route_B3_Loop` (8 edges) | B3_1 @456 s, B3_2 @936 s | 2.54 km | 183 s |

**Stop coverage verified:** every stop in each line's demand sequence (`LINE_STOPS`, `sumo_passenger_demand.py:26-30`) lies on that line's route edges, in strictly increasing route order — forward-span trips (origin → 1–4 stops ahead) are always rideable on the same bus traversal. No stop is unreachable; no stop is permanently unserved *before* its line's buses pass — but **every stop becomes permanently unserved after its last bus pass**, and last-pass times differ by ~450 s between a line's first and last stops (table below). Stops are shared between lines (BS03 on B1+B2, BS04 B1+B3, BS09 B1+B3, BS10 B1+B2, BS12 B2+B3) — a passenger only boards their own line's buses, so the relevant last-pass is per (line, stop), not per stop.

**Last boarding opportunity per (line, stop)** — free-flow (depart + distance/13.89, stop midpoint), verified arithmetic from static data:

| Line | First stop last-pass | Last stop last-pass | Range |
|---|---|---|---|
| B1 | BS01: 462 s | BS10: 678 s | 462–678 s |
| B2 | BS11: 492 s | BS18: 733 s | 492–733 s |
| B3 | BS19: 953 s | BS23: 1110 s | 953–1110 s |

Real SUMO pass times will be later (signals, dwell, acceleration — magnitude unknown without a live run; records bound them: a run still had 10 onboard at 1095 s and 99–100 completed by 1255–1539 s, so real last boardings lie roughly within the free-flow-to-≈2× window). Estimates below therefore show factor 1.0 (free-flow bound) and 2.0 (illustrative slower bound) on travel time; departures themselves are exact.

## 2. Demand-end calibration (proposed rates B1 2/min, B2 2/min, B3 1/min from t=0)

Expected generated = 5 passengers/min × end(s)/60 (Poisson σ = √N per line). “Unserved” = expected arrivals at an origin stop *after* that stop's last pass on their line (uniform origins over `seq[:-1]`, as today) — they would wait forever (tracker honestly shows them; failed stays 0).

| Candidate end | Expected generated (σ) | Buses available? | Expected unserved @free-flow | @2× travel | Assessment |
|---|---|---|---|---|---|
| 743 s (today's cutoff) | 62 (±8) | Yes — all passes pending for B3; B1/B2 early stops already passed | 18% | 10% | Safest, but recreates today's mismatch in reverse: demand ends while B3 service (to ≥1110 s free-flow) still runs; early B1/B2 stops still strand ~1 in 10 generated |
| 1200 s | 100 (±10) | B1/B2 done (free-flow) but likely still running at 2×; B3 active | 44% | 36% | Volume matches today's 100, but over a third expected unserved — the end time, not generation, strands them |
| 1500 s | 125 (±11) | Only B3 tail (free-flow) / possibly still running at 2× | 56% | 48% | Majority unserved; waiting accumulation becomes the dominant visual |
| 1800 s (P2.5.27 proposed default) | 150 (±12) | No (free-flow); late B3 only under slow estimates | 63% | 57% | **Not defensible as a silent default**: most generated passengers could never board. P2.5.27's 1800 s default was sized before per-stop pass times were computed — this investigation supersedes it |
| 2400 s | 200 (±14) | No | 72% | 68% | Demand mostly post-service |
| 3600 s | 300 (±17) | No | 81% | 78% | A waiting-accumulation demonstration, not a service simulation |

**Structural conclusion (verified):** there is no single global end time that both (a) uses the B3 service window (last passes ≥953 s free-flow) and (b) avoids stranding early B1/B2 stops (last passes from 462 s). The spread is intrinsic to 2 departures/line spaced 450–480 s apart. Any honest design must either accept a quantified unserved tail, end demand per line/per stop, or change service (routes/departures — protected baseline, out of scope).

## 3. Arrival-rate calibration (2 / 2 / 1 per minute)

- **Expected demand by line** (per 1200 s window): B1 40, B2 40, B3 20 (Poisson σ ≈ 6.3/6.3/4.5) — deliberately the same totals as today's batch (40/40/20), redistributed continuously.
- **Queue pressure at proposed rates is negligible against capacity:** expected arrivals per stop between the two bus passes ≈ (2/min ÷ 9 origins) × ~7.5 min ≈ **1.7 passengers** (B1/B2), B3 ≈1.1 — versus 80 seats per bus. Even doubling rates keeps per-pass queues in single digits. **Capacity is not the binding constraint at any candidate rate ≤4/min/line; service span is.** (Contrast today: batch fronts loaded 40 passengers/line into 550 s windows *before* the second bus departed, producing the observed 47-person waiting peak — the continuous model's spreading is precisely what fixes that pressure.)
- **Variability:** Poisson per-line counts vary ±~15% at these volumes; per-stop-per-interval counts are small integers (0–5 typical), so waiting traces will look sparse/steppy at proposed rates — realistic for 2 buses/line headways of ~450 s, and preferable to today's artificial platoons.
- Rates above ~4/min/line would still fit capacity per pass but worsen post-service accumulation proportionally; rates below 1/min/line make the passenger feature nearly invisible. **2/2/1 is defensible as a starting calibration**, subject to live verification (D-3 from P2.5.27 stands).

## 4. Passenger distribution & feasibility (verified)

- **Forward-span validity:** origin→destination pairs (1–4 stops ahead in `LINE_STOPS` order) are monotonic along each route's edge sequence (verified programmatically for all 25 line-stops) — every generated trip is rideable by a single bus traversal in order. No invalid/unreachable trips under the retained rule.
- **Stop coverage:** 23 distinct stops (BS01–BS23 all used across lines); shared stops receive demand from each serving line independently — correct semantics, no double-counting (tracker counts persons, not line-stop pairs).
- **Uniform weighting:** origins round-robin today ⇒ each origin stop gets `rate/(n−1)` (B1/B2: 0.22/min, B3: 0.14/min). No unrealistic concentration arises (max per-stop rate is small in absolute terms); uniformity is unrealistic only in the mild sense that real demand favours hubs/terminals — a refinement (weighted origins, P2.5.27 §D), not a feasibility blocker. Destinations uniform over span 1–4 is likewise neutral.
- **Boarding/alighting feasibility:** alighting occurs at destination stop on the same traversal (stop order verified); boarding requires the passenger to have walked to the stop before the bus pass — generator depart times + walk from `departPos` (18 m before stop start) make most waits short; persons arriving after the *last* pass are the unserved tail quantified in §2 (they wait indefinitely per SUMO default; no abandonment configured anywhere — tracker would report them as still-waiting, failed=0).

## 5. Recommendations

1. **Default demand end: per-stop generation cutoff (recommended) or 1200 s global.** Preferred design: end generation *at each origin stop* when that stop's last bus pass time is reached, computed at generation time from the static route/net/stop data already parsed by the generator, using free-flow times × a documented safety factor (recommend 2.0, labelled an estimate; generation cutoff = last-pass estimate). Every generated passenger then has a boarding opportunity by construction, B3's later window is fully used, and no artificial global horizon strands early stops. Fallback if per-stop cutoffs are rejected: global end **1200 s** (≈100 expected passengers — today's volume — with a quantified ~⅓ unserved tail that must be labelled in the UI/results as “demand after last bus ≈ unserved”, not hidden).
2. **Rates: approve 2.0 / 2.0 / 1.0 passengers/min** as starting defaults (capacity-safe, volume-preserving); expose per line in UI (P2.5.27 §4) for calibration once live traces exist.
3. **Demand should end before/at last boarding opportunity per stop** — never silently after it. Where a global end is used instead, it must be ≤ the earliest relevant last-pass or explicitly documented as generating unserved waiting.
4. **Configuration to expose:** per-line rates, demand start/end (global) , profile (flat/two-peaks), seed; stop weights only when weighted origins are approved. Per-stop cutoffs (recommendation 1) need no UI — derived from protected static data at generation.
5. **Explicitly not recommended:** 1800 s silent default (P2.5.27) — superseded by §2 numbers; 2400/3600 s ends in any default role.

## 6. Facts vs estimates & remaining uncertainties

- **Verified facts:** fleet/departures/capacity (route XML), route lengths & stop positions/insertion order (net+stops XML), last-pass free-flow times (arithmetic), all stops on-route monotonic, current batch windows/counts, persisted departed-plateau/completion evidence (P2.5.26).
- **Estimates:** scaled pass times (factors 1.0/2.0 bound the plausible range; records suggest reality lies between, nearer ~1.3–2× for late B3 passes); unserved expectations assume uniform origins + Poisson arrivals + boarding iff arrival ≤ last pass (capacity never binding at these rates).
- **Needs an authorized live run to resolve (not requested/run here):** true per-stop pass times and dwell behaviour, hence the exact safety factor for per-stop cutoffs; whether SUMO bus-stop dwell under load shifts later passes materially.
- **No files, database records, routes, stops, baselines, tracker, or dashboard were modified**; SUMO/TraCI was not launched and no simulation was started. **CALIBRATION INVESTIGATION COMPLETE — AWAITING HUMAN APPROVAL** (decisions: per-stop cutoff vs 1200 s global default; rate defaults 2/2/1; safety factor for pass-time estimates).
