# P2.5.26 — Passenger Demand Continuity Investigation (Read-Only)

**Final status: DIAGNOSIS COMPLETE WITH FINDINGS.** Read-only throughout: no code, demand, route, signal, geometry, engine, or tracking changes; no database modifications (read-only queries only); SUMO/TraCI not launched and no new simulation started; canonical repository untouched. This investigation independently re-traces P2.5.23's conclusion on current source and adds fresh persisted-record evidence (2 additional passenger-ON runs since P2.5.23).

## 1. Executive answer

**Waiting passengers reach zero and stay there because Level 5 passenger demand is a finite, fixed-size batch whose last departure is scheduled at ≤743 s, inside a 7200 s simulation.** Once those passengers have boarded and completed, stops are legitimately empty and no new passengers are ever generated in that run. This is **option B (no new passengers are generated) + option A (all generated passengers legitimately boarded/completed)** — proven by generator code and by persisted records showing `departed_total` plateauing at exactly the configured count (100) with `failed_removed_total = 0` in every passenger-ON run. Options C (unassigned generation), D (tracker starved), E (dashboard misreporting), and F (unexpected removal/abandonment) are **ruled out** (§4).

Levels 1–3 do **not** share this behaviour: their SimPy demand is a continuous Poisson arrival process spanning the full 180-min horizon. Level 4 has no passenger demand by design.

## 2. Current passenger-demand architecture (Level 5, traced)

| Stage | Source (exact) | Behaviour |
|---|---|---|
| Configuration | `smart_district_2d_viewer.py:80-84,90-91,144-145` (defaults: seed 42, `end_s=7200`, `enable_passengers=False`, count=`DEFAULT_PASSENGER_COUNT`); adapter defaults mirror these (`level5_adapter.py` init/start) | Passenger mode OFF by default; count/seed exist as variables but have **no editable UI control** in the unified chrome (count shown in the ON checkbox label, P2.5.25) |
| Generation | `sumo_passenger_demand.py:103-206` `generate_passenger_route_xml`, called per Start at `smart_district_2d_viewer.py:423-429` | Deterministic (`random.Random(seed)`, seed 42): allocates the fixed count 40/40/20 across B1/B2/B3 (`_allocate_line_counts`, `:55-64`), round-robin origins `orig_i = k % (len(seq)-1)` (`:142`), destination 1–4 stops ahead (`:143`), depart times evenly spaced in per-line windows + `rng.uniform(-3,3)` jitter clamped ≥1 s (`:147-148`) |
| **Demand time horizon** | `LINE_WINDOWS` (`sumo_passenger_demand.py:39-43`): B1 10–560 s, B2 15–560 s, B3 420–740 s | **Last possible departure ≈743 s** (740 + 3 s jitter). No `<personFlow>`, no recurrence, no second batch — one `<person>` record per passenger, each a single walk→ride→walk trip (`:180-185`) |
| Scheduling in SUMO | Worker builds `--route-files` incl. the generated demand (`sumo_live_worker.py` `build_sumo_command`/`validate_passenger_route_xml`, `:235-254` in worker file lineage) | Each person departs once at their `depart` time, walks to the origin stop (`departPos` = 18 m before stop start, `:154`), waits, rides their line's buses to the destination stop, walks egress (`arrivalPos` 18 m past stop end, `:155`) |
| Waiting tracking | `collect_passenger_observation` (`sumo_live_worker.py:267ff`): `busstop.getPersonIDs` per stop (`:319-332`), `person.getIDList`, departed/arrived person lists (`:292-305`) | Per-step observation; any channel failure → that channel `None` (never fake 0) |
| Boarding/onboard | `vehicle.getPersonNumber` aggregate (`:336-349`) and `getPersonIDList` when supported (`:351-364`) → tracker (`sumo_passenger_tracker.py:405-431`) | Known IDs + `max(0, agg−known)`; never double-counted; unidentified boarders transition waiting→UNKNOWN internally (no guessed bus attribution) |
| Completion / failure | Tracker (`:225-257` arrivals→COMPLETED; `:189-205,:384-397` explicit/disappeared→FAILED_OR_REMOVED); conservation (`:457-480`) | Completed only via SUMO arrived list; failures only via conflicting/disappeared events |
| Dashboard aggregation | Adapter `_sync_passenger_panel` (`level5_adapter.py`): renders a total only if tracker map-sum == aggregate and no observation error; else `—` | Displayed `0` ⇒ observably empty queues. `Total Waiting/Onboard` are instantaneous; `departed/completed` totals exist only in persisted summaries, not on the live panel |

**Quantities distinguished (per mission §3):** *waiting* = currently at stops · *onboard* = currently riding · *walking* = en route to/from stops (residual) · *departed* = cumulative SUMO-inserted persons · *completed* = cumulative arrived · *failed* = cumulative removed. Only waiting+onboard are shown live; the others appear in the persisted `passenger_summary`.

## 3. Is demand finite or continuous? (exact values)

- **Finite initial batch, hard generation horizon ≈743 s, fixed total = configured count (default 100).** No arrival-rate concept exists in the L5 generator; “rate” is an artefact of evenly spacing the batch across each line window (B1: 40 pax/550 s ≈ 0.073/s; B3: 20 pax/320 s). Per-stop demand is **uniform by construction** (round-robin origins), not weighted. Time-dependence exists only as the three fixed windows — demand intensity begins at 10 s, B3 starts only at 420 s, and everything ends by ~743 s of a 7200 s run (**~90% of the timeline has no demand generation**).
- Termination is **intentional in the generator's design** (module docstring: deterministic synthetic test demand for validation/UI integration, not a demand survey) but **misaligned with the default 7200 s duration** — the mismatch, not a coding error, is the product issue.
- After all generated passengers board: buses keep circulating their loops (vehicle routes are independent of the person list), stops stay empty, waiting/onboard decay to 0 as riders complete, and the run continues vehicle-only.

## 4. Zero-waiting observation: cause-by-cause verdict

| Hypothesis | Verdict | Evidence |
|---|---|---|
| A. All generated passengers legitimately boarded/completed | **CONFIRMED (consequence)** | Persisted summaries below end at waiting=0/onboard=0 with completed=100 |
| B. No new passengers generated after initial demand | **CONFIRMED (root cause)** | `LINE_WINDOWS` (`sumo_passenger_demand.py:39-43`); single `<person>` list (`:180-185`); no recurrence anywhere in generation path |
| C. Generated but never assigned to stops | RULED OUT | Every record carries origin stop + walk stage (`:182`); compatibility check requires all line stops/buses present (`:67-100`); records show waiting>0 for hundreds of seconds (below) |
| D. Tracker stopped receiving updates | RULED OUT | Per-step collection (`sumo_live_worker.py:267ff`); persisted snapshots keep evolving (departed/completed rise across records); channel failures surface as `—`, not frozen values |
| E. Dashboard incorrectly reports zero | RULED OUT | Validated-sum gate in `_sync_passenger_panel`; `0` requires observed empty queues (`busstop.getPersonIDs` empty for all stops + tracker aggregate 0); covered by dashboard tests |
| F. Removed/expired/abandoned unexpectedly | RULED OUT | `failed_removed_total = 0` in **all 18** summarized passenger-ON records; no abandonment mechanism in generator/tracker/worker; pedestrian model is `nonInteracting` (no removals) |

**Persisted-record evidence (read-only; 30 Level 5 runs total, 20 with passengers ON, 18 with summaries — the 2 without are the known synthetic S1 test rows):** `departed_total` by sim-time-reached: 8@59 s, 15@112 s, 22@162 s, 32@236 s, 50@360 s, 67@458 s, 82@536 s, 89@569 s, **100@1095 s, 100@1255 s (completed 99), 100@1539 s (completed 100, waiting/onboard/walking all 0)** — plateau at exactly the configured 100 in every long run, reconciliation true throughout. No run exceeds 1539 s of simulated time in the store, so a full-7200 s trace does not exist in records; none is needed — generator code bounds departures at ≤743 s regardless.

**Runtime observation still specified (only if a future authorized check is wanted):** sample `departed_total` + waiting every ~60 s sim-time in one passenger-ON run past 800 s; prediction under this diagnosis: `departed_total` frozen at configured count while waiting drains to/through 0 and stays 0, with completed converging to the same count. Any deviation (departed falling, failed rising) would reopen D/F. **Not run — requires separate authorization per constraints.**

## 5. Levels 1–4 comparison

| Level | Demand model | Horizon | Waiting→0 behaviour |
|---|---|---|---|
| **L1–3** (`simulation/passenger_generator.py:47-85`, engine `simulation/engine.py:347,379-391,397-419`) | **Continuous Poisson arrivals** (`rng.expovariate(rate)`, `:70`) generated for the **full 180-min horizon** (loop breaks only past `horizon_min`, `:71`); rates from assumption-profile config: ST01-outbound 0.12/min + ST20-inbound 0.12/min only (expected ≈43/run; observed 46 at S0) — terminal origins only, OD-weighted destinations | Arrivals scheduled by `arrival_time_min` through 180 min; engine: arrival→waiting queue (`:347`), boarding→`boarded` (`:419`), alighting→`completed` (`:391`); no abandonment path; at cutoff survivors remain `waiting`/`boarded` | Waiting can be 0 between sparse arrivals and is 0 at the S0 final snapshot (36 completed/10 onboard/0 waiting measured earlier) — but generation never exhausts before the horizon. **Same symptom, different cause: sparsity, not termination** |
| **L4** (`visualization/level4_network.py:476,534-535`) | **None by design**: deterministic timetable; `passenger_count=0/capacity=0` inert placeholders; all passenger KPIs `None` | n/a | Always “no passengers” — correct, not a continuity issue |

## 6. Realism assessment

The current Level 5 model **cannot represent a continuously operating transit system** over a 2-hour horizon: demand exists only in the first ~12 minutes, originates uniformly across stops, ignores time-of-day variation, and is identical on every run (seed fixed, no UI control). It is best understood as a *bounded functional test fixture* for passenger tracking/UI (its documented purpose), not a demand model. Levels 1–3 are structurally continuous (Poisson through the horizon) but likewise illustrative: terminal-only origins, constant rates, pending official inputs (assumption profile).

**A realistic continuous arrival model would require** (design only — cf. P2.5.24 §4 for options): recurring generation (`<personFlow>` or repeated batches) spanning the configured duration; configurable arrival rates (total and/or per line, with UI exposure and run-config persistence); time-dependent profiles (flat v1; peak/off-peak multipliers per sim-time segment); per-stop origin weights; explicit generation start/end conditions surfaced in the UI; seed-deterministic reproducibility; unchanged tracker accounting (waiting/onboard/completed conservation already handles continuous arrivals); saturation behaviour made visible (delayed departures appear as later waiting, never silent loss).

## 7. Recommended next implementation phase (separate approval required)

1. **Generation redesign (L5 only):** recurring flows/batches until `end_s` (or explicit labelled `demand_end_s`), rate-based config replacing fixed count, per-line split retained initially.
2. **UI/config:** rate (and later profile/weights) controls beside the existing Passengers toggle; persist into `run_configuration`; keep honesty labelling (“synthetic demand”).
3. **Validation:** generator unit tests (rate→expected departed curve, determinism, stop-compatibility), tracker/dashboard unchanged regression suite, then **one separately authorized live trace** accepting only if departures continue past 743 s, waiting recovers after drain-down, reconciliation holds, failed=0.
4. Levels 1–3: no continuity change needed; address only via future official demand inputs (separate data programme).

## 8. Evidence map & remaining uncertainties

- **Proven by code:** finite windows/count (demand file `:23-43,55-64,138-185`), per-Start regeneration (`smart_district_2d_viewer.py:423-429`), per-step observation (`sumo_live_worker.py:267-375`), tracker accounting (`sumo_passenger_tracker.py:405-480`), display gating (`level5_adapter.py` `_sync_passenger_panel`), L1–3 Poisson-through-horizon (`passenger_generator.py:47-85`), L1–3 lifecycle (`engine.py:347-419`), L4 passenger absence (`level4_network.py:476,534`).
- **Proven by persisted records (read-only):** departed plateau at exactly configured counts (100, and 40-config synthetic rows have no summaries), failed=0 universally, reconciliation true, longest run fully completed at 1539 s.
- **Supporting tests (existing, previously executed green in P2.5.20/P2.5.25 suites; not re-run in this read-only phase):** deterministic demand generation + configurable count (`test_level5_passenger_worker_integration.py:257-292`), tracker conservation/inconsistency suites, dashboard validated-totals suites, L1–3 engine determinism/horizon suites.
- **Uncertainties:** behaviour past 1539 s sim-time rests on code (no record that long; generation bound makes late arrivals impossible regardless); live SUMO pedestrian/boarding micro-behaviour unverified (launch prohibited); L5 bus capacity effects at current low volumes are unobservable in records (completed lags waiting mainly due to fixed bus departure times 0/450/456/480/936 s).

## 9. Confirmations

No code, demand, route, signal, geometry, engine, or tracking modifications; no database modifications or deletions (queries via `mode=ro` URI; row count 44 at investigation end including concurrent operator sessions noted in P2.5.23 — none caused by this audit); SUMO/TraCI not launched and no new simulation started; canonical repository untouched; this report is the only file created. **Status: DIAGNOSIS COMPLETE WITH FINDINGS** — waiting→0 is proven finite-demand exhaustion (by design), not a tracking/dashboard defect; fix belongs to a future, separately approved demand-continuity phase (§7), not to corrections in this investigation.

## 10. Re-verification addendum (task re-issued; findings re-checked against current tree)

The investigation was re-issued verbatim after P2.5.27–P2.5.28D (design/audit phases only — no demand implementation was authorized or performed). Re-verification this session, read-only:

- **Generator unchanged:** `sumo_passenger_demand.py` still defines `DEFAULT_PASSENGER_COUNT = 100` (`:23`), `DEFAULT_PASSENGER_SEED = 42` (`:24`), and the same `LINE_WINDOWS` (`:39-43`, B1 10–560 s / B2 15–560 s / B3 420–740 s). The hardened continuous-demand design (P2.5.28B as amended by P2.5.28D) remains **unimplemented** pending explicit approval.
- **Persisted evidence unchanged:** read-only aggregate re-query — 47 total rows, 30 Level 5 (20 passenger-ON, 18 with summaries), max summary sim-time **1539 s**, **3 summaries plateaued at `departed_total = 100`**, summed `failed_removed_total = 0`, integrity `ok`; latest Level 5 record predates this session (2026-12-14T23:28:57Z, stopped). No new long-run record contradicts or extends §4.
- **Conclusion stands:** Level 5 demand is a finite batch exhausted by ~743 s of departures (last arrivals at stops later via walking); zero waiting thereafter is genuine completion, with tracker/dashboard proven correct. Levels 1–3 remain continuous-Poisson; Level 4 remains passenger-free. No files were modified by this re-verification other than this addendum; no SUMO/TraCI launch, no simulation, no database writes.
