# P2.5.27 — Continuous Passenger Demand Design & Approval (Level 5)

**Status: DESIGN READY FOR HUMAN APPROVAL — NOT IMPLEMENTED.** Read-only phase: no source, configuration, database, route, geometry, demand-file, tracker, or dashboard changes; SUMO/TraCI not launched; no simulation started; protected E3/E4-J baseline untouched (inspected only). Every integration point below was verified against current source.

## 1. Current architecture & verified behaviour (baseline for the design)

| Component | Verified current behaviour |
|---|---|
| Generation owner | `sumo_passenger_demand.py` — `generate_passenger_route_xml(profile, output_path, passenger_count=100, seed=42, scenario)` (`:103-206`), called synchronously at Start from `smart_district_2d_viewer.start_simulation` (`smart_district_2d_viewer.py:423-429`) when passengers are ON and no external XML was injected |
| Demand shape today | Fixed count allocated 40/40/20 to B1/B2/B3 (`:55-64`); departures evenly spaced in windows B1 10–560 s, B2 15–560 s, B3 420–740 s + ±3 s jitter (`LINE_WINDOWS :39-43`, `:147`); round-robin origins over each line's stop sequence (`:142`), destination 1–4 stops ahead (`:143`); one walk→ride→walk `<person>` per passenger (`:180-185`); `random.Random(seed)` (`:135`) |
| Compatibility gate | `is_passenger_demand_compatible` (`:67-100`): profile stops superset of all `LINE_STOPS`, all 6 bus IDs present in route file; `validate_passenger_route_xml` (worker) re-checks root/person presence before launch |
| Runtime wiring | Viewer builds `SumoLiveController(..., enable_passengers=True, passenger_route_xml=generated)` (`smart_district_2d_viewer.py:430-440`); worker appends the XML to `--route-files` only when enabled (`build_sumo_command`, `sumo_live_worker.py`) — **no worker/tracker change is needed for a new demand file of the same shape** |
| Tracker/dashboard | Per-step TraCI observation → `PassengerTracker` conservation accounting → adapter validated-sum display (P2.5.26 §2). Unchanged by this design |
| Persistence | Adapter stores `passengers_enabled`, `configured_passenger_count`, `passenger_demand_count`, generated meta, and final `passenger_summary` (`level5_adapter.py:1032-1074,1244-1250`) — the new design extends these keys (see §4) |
| L1–3 precedent | `simulation/passenger_generator.py:47-85`: Poisson (`expovariate`) arrivals per origin×direction through the full horizon — the in-product template for continuous generation semantics and per-minute rate units |

**Root cause recap (P2.5.26):** waiting→0 after ~743 s is finite-batch exhaustion (departures bounded by `LINE_WINDOWS`), proven by code and by persisted records (`departed_total` plateau at exactly the configured count, `failed=0`). Tracker/dashboard are correct; this design replaces only the generation model.

## 2. Proposed generation algorithm (replaces the fixed-count allocation)

```
For each line L in {B1,B2,B3} with independent RNG stream (§5):
  t = demand_start_s
  while True:
      rate = base_rate_per_min[L] * profile_multiplier(t)        # passengers/minute
      if rate <= 0: advance to next profile slice boundary; continue
      t += rng.expovariate(rate / 60.0)                            # seconds to next arrival
      if t > demand_end_s: break                                   # explicit end condition
      if max_passengers reached: break                             # optional safety cap (§3)
      origin  = weighted_choice(LINE_STOPS[L][:-1], stop_weights[L], rng)
      span    = rng.randint(1, min(4, len(seq)-1-origin_index))    # retained trip rule
      dest    = seq[origin_index+span]
      emit <person id="pax_L_{idx:04d}" depart=t …>                # existing walk/ride/walk shape,
                                                                    # departPos/arrivalPos logic reused verbatim
```

Design choices and why:
- **Keep `<person>` records (not SUMO `<personFlow>`).** Flows would move trip generation inside SUMO's RNG (interleaved with traffic randomness, weaker seed control, and semantics we cannot verify without launching SUMO — prohibited in this phase). Explicit `<person>` records reuse the existing compatibility validation, XML shape, tracker inputs, and determinism strategy exactly. (If a future phase wants flows, it is a separate, live-validated change.)
- **Poisson arrivals mirror L1–3** (`expovariate` inter-arrivals) — one demand concept, two engines, consistent units (passengers/minute/line).
- **Time-varying profiles via 300 s slices:** within each slice the rate is constant (= base × profile multiplier at slice midpoint, with linear interpolation between profile anchors). Generation proceeds slice-by-slice per line; this is deterministic, simple to explain, and approximates smooth peaks without thinning machinery.
- **Trip validity preserved:** origins/destinations stay within the line's validated stop sequence; ride `lines=` stays the line's two bus IDs; walk edges/positions derived exactly as today (`sumo_passenger_demand.py:150-155` logic reused).
- **Generation remains a Start-time, pre-launch step** (same integration point, `smart_district_2d_viewer.py:423-429`): producing the XML completes before SUMO starts, so there is no runtime generation thread to stop, and “generation stops safely” is structural — the file simply contains no departures after `demand_end_s`.

## 3. Configuration schema proposal

```python
@dataclass(frozen=True)
class ContinuousDemandConfig:
    enabled: bool = False
    seed: int = 42
    demand_start_s: float = 0.0
    demand_end_s: float | None = None        # None → simulation end_s (7200)
    rates_per_min: dict[str, float] = {"B1": 2.0, "B2": 2.0, "B3": 1.0}   # per line
    profile: str = "flat"                    # "flat" | "two_peaks"
    stop_weights: dict[str, tuple[float, ...]] | None = None   # None → uniform (today's behaviour)
    max_passengers: int | None = None        # optional hard cap; None = uncapped within window
```

Persisted in `run_configuration` under a versioned key (e.g. `passenger_demand: {mode: "continuous_v1", seed, start_s, end_s, rates_per_min, profile, stop_weights?, max_passengers?}`) **in addition to** the existing `passengers_enabled` key; `configured_passenger_count` retained for backward readability of old records (new runs store `null` + the new block; Type-3 comparability diffs the new block).

**Validation (at generation time, fail-fast like today):** `0 ≤ start < end ≤ end_s`; each rate in `[0, 20]`/min; at least one positive rate when enabled; profile name known; stop-weight vectors match each line's origin count (`len(seq)-1`), all ≥0, at least one >0 per line; `max_passengers` ≥1 when set. Invalid → same `ValueError` path as today's compatibility failures (Start shows Error, no SUMO launch).

**Proposed defaults & justification:** start 0 s; **end 1800 s by default** (see §6 capacity finding — service span), editable to 7200 s; rates B1 2.0 / B2 2.0 / B3 1.0 passengers/min (≈120/120/60 per hour; total ≈150 expected over the default 1800 s window). Justification: preserves today's line split (40/40/20 proportions), sits below today's early intensity (B1 ≈4.4/min in the batch, which visibly outran service — 47 still waiting at 569 s in persisted records), and yields queues a single 80-capacity bus can absorb per pass at most stops. These are **starting points for calibration in an authorized live phase**, not validated optima (decision D-3).

**Profiles:** `flat` (multiplier 1.0). `two_peaks` (optional): anchors over the demand window — 1.0 at 0%, rising to 1.8 at 30%, falling to 0.7 at 55%, rising to 1.6 at 80%, 1.0 at 100% (linear between anchors, evaluated per 300 s slice). Named profiles keep run records self-describing; custom anchor editing is out of scope for v1.

## 4. UI integration proposal (minimum required)

In the existing L5 control row, passengers section grows only when ON (mirrors today's checkbox-label pattern):
- Existing toggle, relabelled state text: `Passengers: Off` / `Passengers: On (continuous)`.
- When ON: compact second row (or popover-free inline group) with: `Demand from [0] s` · `Demand until [1800] s` spinboxes; `B1 [2.0]` `B2 [2.0]` `B3 [1.0]` passengers/min spinboxes; `Profile [Flat ▾]` combo; `Seed [42]` spinbox. Stop weights: **no per-stop UI in v1** (config-file/advanced only, uniform default) — avoids cluttering the lightweight monitor chrome; the dashboard itself is unchanged (totals semantics identical).
- All controls disabled while running (same pattern as profile/scenario combos); values read at Start into the persisted config — editing mid-run remains impossible, matching today's passenger-count behaviour.
- Honesty label retained: generated XML header comment already states synthetic determinism; extend it with rate/profile/window parameters.

## 5. Determinism strategy

- Per-line independent streams: `random.Random(seed * 1000 + line_index)` (B1=0,B2=1,B3=2) — one line's parameter change cannot perturb another line's arrivals; global seed+config ⇒ identical XML (acceptance: byte-identical demand file hash across two generations, and across restarts).
- No dependence on wall-clock, dict iteration order (lines processed in fixed B1,B2,B3 order; records sorted by (depart, id) as today, `:172`), or SUMO randomness (all randomness is in our generator, pre-launch).
- Passenger IDs `pax_{line}_{idx:04d}` (widened padding; unique for any plausible volume; today's 3-digit form also stays unique — either is fine, decide in implementation).
- Restart: generator is a pure function of (profile, config, output_path) invoked fresh per Start — no carried state (same as today).

## 6. Capacity & queue behaviour analysis (verified inputs, no invented policy)

- **Bus capacity:** `smart_bus` vType `personCapacity=80` (verified in `bus_routes_e4j_p0.rou.xml`); 6 buses total (2/line), each **one traversal** of its route (departures 0/0/450/456/480/936 s; route lengths B1 3.53 km, B2 3.6 km, B3 2.54 km → free-flow traversal ≈3–4.5 min, realistically longer with stops/signals). **Service therefore effectively ends roughly within ~1500–2500 s** (exact span needs an authorized live observation; longest persisted run fully completed its passengers by 1539 s).
- **Consequence:** continuous demand beyond bus service does not get “lost” — under SUMO's default boarding, persons wait at stops for a bus with capacity on their line; with no further buses they simply remain waiting (tracker shows growing waiting, failed=0, reconciliation intact). The design must not promise service the fixed bus fleet cannot provide: hence the **default demand end of 1800 s**, with extension to 7200 s an explicit user choice whose effect (accumulating unserved waiting) is itself a legitimate demonstration.
- **Overcrowding:** with default rates, expected arrivals between successive bus passes per stop are in single digits (vs 80 seats/bus); sustained queues indicate rate≫service — the UI validation may warn (not block) when `rate × window` exceeds total fleet capacity (480 boardings), as a plain-language hint. No artificial queue cap: SUMO stop queues are unbounded in the current config and the tracker already reports them faithfully.
- **Boarding/alighting interaction:** unchanged — SUMO decides boarding by capacity/line/stop; tracker observes outcomes. This design invents no boarding policy.

## 7. Compatibility & regression risks

| Risk | Mitigation in design |
|---|---|
| Adapter start-wiring tests pin `passenger_count` plumbing (`configured_passenger_count`, generated meta keys) | Keep `total_passengers` meta key (now the generated count); extend — don't rename — config keys; update those tests deliberately |
| Old persisted records (fixed-count era) read by future Results/Comparison | New block is additive; old records lack it → labelled “legacy fixed-count demand” by absence, comparability gates treat as different configuration |
| Deterministic-demand tests (`test_level5_passenger_worker_integration.py:257-292` pin count=100/25 behaviours) | Those tests target the old function; implementation phase updates them to the new generator contract (count becomes rate-derived) — flagged, not silently weakened |
| Demand ≫ service ⇒ huge queues/XML size | Optional `max_passengers` cap + rate validation ≤20/min/line bounds worst case (≈144k over 7200 s at extremes — cap default None but validation warns >5,000 expected) |
| Tracker conservation under continuous arrivals | No tracker change; existing conservation tests + new generator-level tests cover the input side |
| Protected baselines (routes/networks/stops) | Generation reads them read-only exactly as today; hashes verified untouched at acceptance |

## 8. Minimal implementation plan (future phase, for approval sizing)

1. `sumo_passenger_demand.py`: add `ContinuousDemandConfig` + per-line Poisson/sliced-profile generator reusing existing stop/edge derivation and compatibility gate; keep old function during transition or replace behind the same `generate_passenger_route_xml`-style entry (decision in implementation PR).
2. `smart_district_2d_viewer.py`: Start wiring passes continuous config (from new vars) instead of `passenger_count_var`; keep external-XML injection path unchanged.
3. `level5_adapter.py`: demand controls when ON; persist new config block; update `_ActiveLevel5Run` fields additively.
4. `level5_terminology.py` (only if control labels need shared strings).
5. Tests: new generator tests (determinism/hash, window end enforcement, per-line streams independence, weights validation, profile slicing, cap), updated start-wiring tests.
   **Explicitly unchanged:** `sumo_passenger_tracker.py`, worker observation/snapshot code, dashboard, routes/networks/stops/baselines, L1–4 everything.

## 9. Future acceptance criteria (how implementation will be proven — not claimed now)

1. Generated demand contains departures **after 743 s** (the old cutoff) and **none after `demand_end_s`** (max `depart` ≤ end; count matches a seeded recount).
2. Same seed+config ⇒ byte-identical XML (hash equality, incl. across restarts); changing one line's rate leaves other lines' departures unchanged (stream independence).
3. Tracker reconciliation holds live (badge), `failed=0` expected, waiting/onboard/completed accounting consistent in the persisted summary.
4. Authorized live trace: waiting returns above zero after any drain-down while demand window is open; after `demand_end_s`, departed count frozen while completions converge.
5. Protected E3/E4-J hashes unchanged; dashboard still sourced solely from the tracker; exactly two passenger total cards.
6. Full test suite green (new + updated tests), DB untouched by tests (isolated stores).

## 10. Files that would change during a future implementation (exact list)

`smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_passenger_demand.py` · `…/smart_district_2d_viewer.py` · `platform_shell/level5_adapter.py` · (possibly) `platform_shell/level5_terminology.py` · `tests/test_level5_passenger_worker_integration.py` · new `tests/test_level5_continuous_demand.py` · `tests/test_platform_shell.py` (start-wiring expectations). **Would not change:** tracker, worker snapshot/observation, dashboard, network/route/stop inputs, baselines, L1–4 code.

## 11. Unresolved questions / decisions requiring human approval

- **D-1 Mechanism:** `<person>` Poisson generation (recommended) vs SUMO `<personFlow>` (rejected for v1: determinism/verification concerns).
- **D-2 Default demand end:** 1800 s service-aligned (recommended) vs full 7200 s with accumulation-by-design.
- **D-3 Default rates:** B1/B2 2.0/min, B3 1.0/min as starting calibration vs preserving today's early intensity (≈4.4/4.4/1.5 per min in-window).
- **D-4 Profiles in v1:** flat only vs flat + two-peaks toggle.
- **D-5 Stop weights:** uniform-only v1 (recommended) vs weighted origins in v1.
- **D-6 Destination rule:** retain forward 1–4-stop spans vs any-destination-along-line (loop routes make “ahead” wrap — needs a rule decision).
- **D-7 Safety cap:** optional `max_passengers` guard vs pure rate×window honouring.

**Confirmation:** this phase was read-only — no implementation, configuration, database, SUMO, or simulation activity occurred; the only file created is this design document. **Final status: DESIGN READY FOR HUMAN APPROVAL — NOT IMPLEMENTED.** Next step requires explicit authorization of §11 decisions and the §8 plan.
