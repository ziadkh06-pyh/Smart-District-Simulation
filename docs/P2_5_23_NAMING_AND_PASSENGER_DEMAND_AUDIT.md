# P2.5.23 — User-Facing Naming & Passenger Demand Continuity Audit (Read-Only)

**Final status: DIAGNOSIS COMPLETE WITH FINDINGS.** No source, tests, labels, demand, routes, engines, signals, geometry, or database records were modified; SUMO/TraCI was not launched; the canonical repository was not touched. Evidence: current UI source + P2.5.22 after-screenshots (1326×663, same session lineage), code traces of both demand systems, and **read-only persisted run records** (SQLite URI `mode=ro`; row count 40 before and after).

**Headline findings**
1. **Passenger waiting → 0 and staying there is genuine, expected behaviour of a finite demand batch — confirmed, not a dashboard or tracker defect.** Level 5 generates a fixed number of one-trip passengers (default 100) departing between 10 s and ~743 s of a **7200 s** simulation. After the last departures board and complete, stops are legitimately empty for the remaining ~85% of the run. Persisted records prove it: `departed_total` rises to exactly the configured 100 and plateaus, `failed_removed_total = 0` in every passenger-ON record, and the longest run ends `completed=100, still_waiting=0` with reconciliation true.
2. **Names:** the unified UI is much cleaner after P2.5.22, but 14 remaining items still expose technical/development vocabulary to end users (§2), headed by the Level 5 profile names — including the exact label you flagged, `Accepted network (adaptive signals)`.

---

## Part A — Complete remaining naming inventory

“Where” = surface(s) in the unified app unless stated. IDs/keys themselves are **not** proposed for renaming — only their presentation.

| # | Current label | Where it appears | What it actually means | Why it confuses | Proposed user-facing label |
|---|---|---|---|---|---|
| N1 | `Accepted network (adaptive signals)` | L5 Profile combo + header pill (P2.5.22 wording) | Default SUMO network profile (`j2_accepted_v5`) with adaptive signal supervisors at J5/J10 (plus clearance supervisors J2/J14) | “Accepted” is project-approval jargon; “adaptive signals” is engineering shorthand a lay user can't picture. This was your flagged example and P2.5.22's wording did not go far enough | `Smart signals (respond to traffic)` |
| N2 | `Baseline network (fixed-time)` | L5 Profile combo (second option) | `e3_e4j_baseline`: fixed-time signal plan + J14 supervisor | “Fixed-time” is understandable only to traffic engineers | `Standard signals (fixed timing)` |
| N3 | `R14 S-curve variant (isolated)` | L5 Profile combo (third option) | Experimental alternative geometry around internal road “R14”, deliberately unpromoted | `R14` is an internal road ID; “isolated” is development status, not a user property | `Experimental S-curve route` (keep “isolated/unpromoted” note in Details only) |
| N4 | `Profile:` (combo label) | L5 control row | Which SUMO network/signal configuration to load | “Profile” is configuration jargon; users think “user profile” | `Network:` |
| N5 | `Simulation Pacing: 2x` | L5 control row (tooltip correctly explains step delay) | Artificial delay inserted between SUMO steps (playback speed for a live sim) | “Pacing” is unusual English here; `2x` reads like video speed | `Step speed: 2×` (keep existing tooltip text, which is accurate) |
| N6 | `VIEWPORT` (section heading) | L5 layers row, right side | Camera zoom controls | All-caps systems jargon | `Map view` |
| N7 | `Buses in Network` tile | L5 Live Monitor | Count of buses currently active in SUMO | Same concept family as L1–4 “Buses in Service” but different name/denominator (P2.5.21 Naming #6, not yet applied) | `Active buses` |
| N8 | `● Passenger demand off` (badge) vs `Passengers: Off` (checkbox) | L5 dashboard badge vs control row | Same state, two phrasings on one screen | Inconsistent wording for one fact | Badge → `Passengers off` (match the control) |
| N9 | `Counts reconciled` | L5 Passenger Overview badge | Tracker conservation check passed (tooltip discloses walking-is-residual) | Subject-less shorthand | `Passenger counts reconciled` (tooltip unchanged) |
| N10 | Three name variants per level: Home/registry `Level 2 — Curved Corridor` / in-sim header `Level 2 — L-Shaped Road (90° Turn)`; L4 `Four-Way Junction` vs `X-Junction (4-Way)`; L1 `Straight Corridor` vs `Straight Road` | Home & Simulation Center vs in-simulation headers (`LEVEL_LABELS`) | Same levels, different names depending on surface | Users cannot match the card they clicked to the window that opened; screenshots/exports become ambiguous | One canonical name everywhere — recommend the Home forms, with the geometry clarifier kept: `Level 2 — Curved Corridor (90° turn)`, `Level 4 — Four-Way Junction` |
| N11 | `SimPy simulation` (Home spec), `SimPy bus and passenger simulation` / `SUMO and TraCI` / `SUMO / TraCI live` (Simulation Center tags, subtitles) | Home spec strip; Simulation Center tags & page subtitle | Implementation libraries driving each model | Library names are not user concepts; “TraCI” in particular means nothing outside SUMO specialists | `Bus & passenger simulation` · `Fixed timetable` · `Live traffic simulation` (keep library names in Details/run records only) |
| N12 | `INTEGRATED · RUNNABLE`, `AVAILABLE · RUNNABLE`, `ALL 5 LEVELS INTEGRATED · SIMPY / DETERMINISTIC / SUMO`, topbar `L1–L4 READY` / `L5 SUMO INTEGRATED` | Simulation Center pills/meta; Home topbar (screenshot-verified) | Development-integration status; topbar pills are hardcoded, not probed (audit-confirmed) | “Runnable/Integrated” is delivery-status language; static pills assert health without checking (e.g. SUMO presence) | Remove pills, or replace with probed truth (`Ready`); meta line → `Choose a simulation level` |
| N13 | `Existing internal ID`, `Existing entry point` + module paths (incl. the inaccurate L5 `smart_district_2d_viewer.…` string) | Simulation Center → Level 5 Details page | Internal identifiers/entry modules for maintainers | Acceptable on a deliberate “Details” surface, but labels present them as features; the L5 module string is also wrong (actual import needs the viewer dir on `sys.path`) | Rename labels `Technical ID (for developers)` / `Technical entry point`; correct the L5 string or remove the row |
| N14 | `S4 — Electronic-Payment Dwell-Time Proxy` | L1–3 scenario combo; also in standalone metrics text (`Electronic-Payment Dwell-Time Proxy: Boarding … (payment transactions are not simulated)`) | Scenario that only changes boarding/alighting seconds-per-passenger as a proxy for faster payment | Three jargon nouns; the pick-list name hides the actual modelled effect | `S4 — Faster boarding & alighting` (keep the accurate parenthetical definition in Results/metrics text) |
| N15 | `Traffic (veh/h):` | L1–3 Scenario Settings drawer | Vehicles per hour per direction volume input | `veh/h` abbreviation (drawer has room to spell out) | `Traffic (vehicles/hour):` |
| N16 | `DETERMINISTIC BASELINE` pill + `120s 4-Phase` spec | L4 in-simulation bar | Fixed timetable model; 120-second, four-phase signal plan | Compressed technical shorthand in a primary bar | Pill → `Fixed timetable`; spec → `120-second signal cycle` |
| N17 | `Current State` (section title) | L1–4 Live Monitor | Heading over instantaneous tiles | Vague (“state” of what?) — L5 dashboard instead has no `Live Monitor` title at all (starts with scenario + READY pill) | L1–4 → `Right now`; L5 → add the same `Live Monitor` overline (one panel identity across levels) |
| N18 | `P:12` queue pills on canvas; `J4 RB` / `J11 RB` map badges | L1–3 canvas; L5 map | Waiting-passenger count pill; roundabout junction badges | Single-letter code + unexplained `RB` abbreviation at the point of use | Canvas pill → `12 waiting` (room permitting by zoom); legend already defines roundabouts — spell badge `J4` + legend entry, or `J4 (roundabout)` at higher zoom. Low priority |
| N19 | `t = 0.0 s   Cars: 0 \| Buses: 0` footer | L5 footer bar | Sim clock + vehicle counts (duplicates the dashboard tiles) | Lowercase `t =` is notation, not English; counts duplicate the monitor | `Time 0.0 s · Cars 0 · Buses 0` — or remove counts (monitor owns them) |
| N20 | `Launch level` (Simulation Center) vs `Open Level 1 →` (Home) | Buttons | Same action, two verbs | Minor inconsistency | Pick `Open` everywhere |

**Verified clean (do not rename):** `Total Waiting Passengers`, `Total Onboard Passengers`, `Next departure … s`, `Active` bus-row format, L5 scenario names (`S3 — Peak Traffic Input` etc. — level is unambiguous from the L5 page header/title on the same screen; bare IDs also appear in run records, where level context is stored), L1–3 `S0–S3/S5` names, `Current Signal Phase`/`EW Green`, all honesty lines, and the two explanatory tooltips (pacing, reconciliation).

## Part B — Passenger lifecycle & continuity investigation

### B1. Level 5 lifecycle (traced end-to-end)

1. **Configuration:** passenger mode OFF by default; when ON, count = `passenger_count_var` (default **100**, seed **42** — neither editable in the unified UI; count only displayed in the checkbox label while ON). End time `end_s = 7200` s.
2. **Generation (finite batch):** on each Start, `generate_passenger_route_xml` (`sumo_passenger_demand.py`) builds a **fixed list** of `<person>` trips: allocation 40% B1 / 40% B2 / 20% B3; departure windows **B1 10–560 s, B2 15–560 s, B3 420–740 s** (`LINE_WINDOWS`), evenly spaced with ±3 s jitter (`random.Random(42)`, deterministic — same people every run). Each person: one walk→ride→walk trip, origin cycling round-robin over the line's stops, destination 1–4 stops ahead. **No `<personFlow>`, no recurrence, no generation after ~743 s — by construction.**
3. **Scheduling in SUMO:** each person departs once at their `depart` time (`--max-depart-delay 300` applies to vehicles), walks to the origin stop, waits (`busstop.getPersonIDs`), boards a bus of their line (`vehicle.getPersonNumber` aggregate and/or `getPersonIDList`), alights, walks egress, and arrives → completed (`simulation.getArrivedPersonIDList`). Buses circulate their loops for the full 7200 s, so latecomers *could* still be served — there simply are no latecomers after 743 s.
4. **Tracking:** `PassengerTracker.update()` per SUMO step from those TraCI channels; waiting = current stop queues, onboard = known IDs + aggregate remainder (never double-counted), walking = residual, completed/failed from arrived/disappearance events; conservation gated (see prior audits).
5. **Display:** adapter renders waiting/onboard **only** when tracker map-sums match aggregates (else `—`); a displayed `0` therefore means “queues observably empty”, never a stale/fallback zero. Pre-departure future passengers (depart > now) are invisible to SUMO and correctly absent from waiting.

### B2. Root cause — confirmed

| Suspected cause | Verdict | Evidence |
|---|---|---|
| **Finite demand horizon / fixed count exhausted** | **CONFIRMED — the root cause** | `LINE_WINDOWS` end at 560/560/743 s; fixed allocation of the configured count; persisted records (below) show `departed_total` plateauing at exactly 100 |
| All initial passengers board/complete, leaving empty stops | CONFIRMED as the expected consequence | Longest persisted ON run (1539 s): `completed=100, still_waiting=0, still_onboard=0, still_walking=0, failed=0, reconciliation_complete=True` |
| Passengers removed/abandoned unexpectedly | **RULED OUT** | `failed_removed_total = 0` in **every** passenger-ON persisted record (20 runs); no abandonment mechanism exists in generator/tracker/SUMO config (`nonInteracting` pedestrian model) |
| Tracker stops receiving arrivals | **RULED OUT** | Per-step TraCI collection in worker; tracker tests pass; persisted `departed_total` demonstrably grows 8→22→54→82→89→100 with sim time across records |
| Dashboard stale/incorrect zero | **RULED OUT** | Display gate renders `—` on any channel error/mismatch (tests `test_passenger_totals_require_matching…`); `0` requires observed empty queues summing to aggregate 0 |
| Generator ↔ aggregation mismatch | **Ruled out as accounting bug; real as UX gap** | Accounting conserves exactly (records reconcile). UX gap: dashboard has no concept of “passengers not yet departed” — after ~743 s a user reasonably asks “where did demand go?” and the UI silently shows empty stops |

**Persisted-record evidence (read-only, 20 passenger-ON Level 5 runs):** departed grows monotonically with sim time reached (8 @59 s, 22 @162 s, 50 @360 s, 82 @536 s, 89 @569 s, **100 @1095 s and @1539 s**), completed lags (buses collect slowly — e.g. 47 still waiting @569 s), failed always 0, reconciliation always true. This is a finite batch draining, exactly as the generator code predicts. **No runtime observation is needed to prove the mechanism** (code + records suffice); one optional confirmation during manual acceptance: watch waiting/onboard stay at 0 after ~800 s while buses keep circulating — expected under this diagnosis.

**Distinction (per mission):** zero waiting after ~800 s is a *legitimately empty queue*, but the *system* has also stopped producing passengers — both statements are true. The behaviour is intentional in the generator's design (bounded synthetic test demand, explicitly documented as such in its module docstring) but **misaligned with a 7200 s default runtime**: for ~85% of a full run, passenger features are inert while vehicle traffic continues.

### B3. Levels 1–3 and Level 4

- **L1–3 — continuous, not finite-batch:** `PassengerGenerator` (`simulation/passenger_generator.py:47-85`) generates Poisson arrivals (`expovariate` inter-arrivals) per origin-stop×direction **throughout the 180-min horizon** (loop until arrival > horizon). Assumption-profile rates: ST01-outbound 0.12/min + ST20-inbound 0.12/min only (terminal origins; expected ≈43 passengers/run, observed 46 at S0). Waiting therefore fluctuates and can legitimately sit at 0 between sparse arrivals (and at the final snapshot S0 shows 0 waiting / 10 still onboard / 36 completed, freeze-framed at cutoff) — but demand never “runs out” before the horizon. No continuity defect; note intermediate stops never originate passengers in the illustrative profile (queues form only at terminals) — an input-data characteristic, already flagged in prior audits as pending official inputs.
- **L4 — none by design:** deterministic timetable, no passenger generation at any time (unchanged, correct).

## Recommendations

### Naming cleanup (Part A)
Apply table N1–N20 in a single future presentation pass (display strings + the `level5_terminology.py` mapping pattern; internal IDs/DB values/run-record contents untouched). Priority order: N1 (your flagged label — `Smart signals (respond to traffic)`), N10 (one name per level everywhere), N4/N7/N8/N9 (L5 panel consistency), N12 (remove/replace static status pills), then the remainder. The standalone legacy V2 app and standalone L5 viewer chrome still use older wording — align or formally retire those surfaces separately.

### Passenger demand continuity (NOT implemented — design requirements for a future approved phase)
A realistic continuous model for Level 5 would require, in `sumo_passenger_demand.py` (generation side only):
1. **Recurring generation:** `<personFlow>` elements (or repeated batches) spanning the configured simulation end, instead of one `<person>` list — preserving the existing walk-ride-walk trip shape and stop/line compatibility checks.
2. **Configurable arrival rates:** passengers/hour (total and/or per line), exposed in the adapter UI alongside the existing ON/OFF toggle (count becomes a rate×duration consequence, not a fixed batch).
3. **Time-dependent variation:** flat rate v1; optional morning-peak profile (rate multiplier by time-of-day segment) as a named demand scenario — keep deterministic seeding.
4. **Per-stop demand weights:** replace round-robin origin cycling with weights (major stops attract more origins), reusing the existing stop-compatibility validation.
5. **Clear start/end conditions:** generation from t=0 to `end_s` (or an explicit demand end time shown in the UI header, e.g. “Demand until 7200 s”), so “empty stops” always has a stated reason.
6. **Accounting unchanged:** tracker/dashboard need no changes — waiting/onboard/completed semantics already handle continuous arrivals (L1–3's Poisson model is the in-product precedent); validation via a live trace showing `departed_total` still rising after 743 s and waiting returning above zero after drain-down.
7. **Scope guardrails:** demand level must stay clearly labelled synthetic/illustrative (existing docstring honesty), and count/rate choices must persist into `run_configuration` for comparability (Type-3 gates from P2.5.21).

## Confirmations & approval items

- **No files modified** other than this report; no database records modified/deleted by this audit (all queries via SQLite URI `mode=ro`). Note: the row count rose 40 → 44 during this session from concurrent interactive app use outside this audit (same pattern documented in P2.5.17/P2.5.18); integrity remains `ok`. SUMO/TraCI not launched; canonical repo untouched.
- **Requires human approval before any implementation:** (a) the Naming table replacements (especially N1 profile display names and N10 canonical level names); (b) the continuous-demand redesign parameters (default rate, time-of-day profile or flat, UI exposure of rate controls, demand end condition); (c) whether the legacy standalone surfaces get aligned or retired.
- **Status: DIAGNOSIS COMPLETE WITH FINDINGS** — passenger continuity root cause proven (finite batch by design, misaligned with 7200 s default duration); naming inventory complete with proposed labels; nothing implemented.
