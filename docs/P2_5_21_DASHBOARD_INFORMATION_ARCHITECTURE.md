# P2.5.21 — Dashboard Information Architecture (Three Types, Five Levels)

Conceptual recommendation only — nothing here is implemented. Grounded in data that exists today (traced in the main audit); “new calculation” flags anything requiring derivation beyond current outputs.

## 1. The three types and their contracts

| | Type 1 — Live Monitoring Dashboard | Type 2 — Simulation Results Dashboard | Type 3 — Scenario Comparison Dashboard |
|---|---|---|---|
| **Question answered** | “What is happening *right now*?” | “What happened in *that* run?” | “Which recorded scenario performed better, at what trade-offs?” |
| **When** | During playback/live run, beside the canvas | After finish/stop (or via saved run), replaces/overlays the live view | Offline, from saved `RunRecord`s; no simulation session needed |
| **Content grain** | Instantaneous state only | Whole-run aggregates + distributions | Cross-run deltas on identical-condition metrics |
| **Explicitly excluded** | Cumulative totals, averages-over-run, charts, rankings | Instantaneous “now” values presented as results | Re-simulation; cross-level comparisons; arbitrary composite scores |
| **Current state** | Exists for all 5 levels (lightweight) | Data computed/persisted; **no shell surface** (L1–4 metrics strip exists in standalone app but is hidden in unified shell; L5 summary persisted, never displayed) | Data persisted in `RunStore`; **no shell surface** (page is a disabled placeholder) |

The failure mode to avoid is merging types: enlarging Type 1 with results content (the pre-P2.5.16 L5 dashboard did this and was rightly cut back) or showing live snapshots as if they were final results.

## 2. Type 1 — Live Monitoring: recommended hierarchy (all levels)

**Essential (every level, always visible, top of panel):**
- Operational state pill (Ready / Running / Paused / Finished / Stopped / Error) — one instance only.
- Simulation clock with unit and horizon (`30.0 / 180 min` L1–4; `70.0 s` L5) + scenario/level context line.
- The 2–4 instantaneous quantities that define “current load” for that model (per-level lists in §5).

**Secondary (below essential, visually quieter):**
- Compact current-state breakdown (bus status counts L1–4; bus-line rows L5).
- One honest caveat line where semantics differ (L4 “no passenger simulation”; L1–3 “decorative cars excluded”).

**Never in Type 1:** run averages, completed-trip totals presented as results, charts, per-mode debug counters (FSM states, extensions/skips), internal IDs, coordinates readouts (L5 footer cursor), duplicate status pills.

**Per-level essential sets (recommended end-state):**
- **L1–3:** Clock · Buses in Service (n/total) · Passengers Waiting (total) · Passengers Onboard · Bus-status split (travelling/dwelling/at signal/layover). *(Today: exactly this, modulo the clipped tile title — fix wording/layout, not content.)*
- **L4:** Clock · Buses in Service · Buses Waiting at Signals · Current Signal Phase · Route service counts (R1/R2/R3 of 2) · departure/arrival counts *to date* only if labelled “so far” (today's standalone metrics do this; live monitor correctly omits).
- **L5:** Clock · Buses in Network · Total Waiting · Total Onboard · Per-line `active · instantaneous speed` or `Next departure … s` · reconciliation badge (with its walking-estimate tooltip).

## 3. Type 2 — Simulation Results: proposed content per level

Sources are existing calculations unless flagged. Units/definitions must travel with each KPI (see Naming doc).

**L1–3 (from `analysis.metrics.compute_full_metrics` — 17 KPIs already computed; plus operational breakdown):**
- Passenger outcomes: completed / still waiting / still onboard at horizon; avg waiting time, avg journey time, avg in-vehicle time (min).
- Service quality: avg bus delay per segment (min/segment — rename/define carefully), avg signal delay (s), avg dwell (s), headway CV, avg load factor, avg passenger queue.
- Conditions header (mandatory for interpretation): scenario, traffic volume, bus count/speed, green ratio, seed, assumption-profile provenance (“illustrative inputs” honesty line).
- *New-calculation candidates (flagged):* percentile waits (needs distribution capture — engine records per-passenger times exist in output, so this is aggregation, not engine work); per-stop boarding/alighting table (passenger records exist).

**L4 (from `Level4NetworkSimulation.summary_metrics` — all timetable-native):**
- Trips: departed/completed by horizon; per-route junction headways (min/avg/max) and terminal-arrival headways; mean signal wait for trips reaching the junction (s); minimum completed layover (min); buses in service/layover at end.
- Header: “Deterministic timetable baseline — passenger demand is not simulated” as a **prominent** banner, not a footer; routes/stops/fleet/signal-plan spec.
- Passenger KPIs: displayed as **Not simulated** (never 0, never blank-without-explanation).

**L5 (from worker `run_metrics` + `FinalizedPassengerSummary` + persisted snapshot, all already stored on the run record):**
- Completion accounting: departed / completed / failed-or-removed / still walking-waiting-onboard at end; reconciliation status with the walking-residual caveat stated in words.
- Completed-passenger averages (journey/wait) **only when every completed passenger has verified values** — the tracker already enforces this (returns `None` otherwise); results view must show “Unavailable — occupancy was aggregate-only” rather than dropping the row.
- Operations: inserted/arrived vehicles, collisions/teleports, mean car speed/wait (end snapshot), peak waiting queue, peak bus occupancy, per-run detector-independent step overheads (technical appendix, collapsed).
- *Flagged:* SUMO `personinfo.xml` post-parse (parser exists, currently uncalled in production) would upgrade completed-journey accuracy from tracker lifetimes to SUMO's own stage records — a results-phase enhancement, not Type 1.

## 4. Type 3 — Scenario Comparison: rules for fair, honest comparison

**Comparable only within the same level/build.** Never compare L1 vs L5 numbers directly (different engines, semantics, horizons: 180 min replay vs 7200 s live). Within L1–3, scenarios S0–S5 share the base config/seed with applied deltas — structurally comparable **iff** overrides (traffic/buses/speed/green) match; the comparison must display and verify those conditions from `run_configuration`. Within L5, comparability requires same profile + scenario route file + seed + passenger mode/count + completed status. L4 has one baseline (no scenarios) — comparison is **across saved L4 runs only** (e.g. playback stop times are not comparable as “results”; only horizon-completed records compare).

**Required metadata per run (exists in `RunRecord` today):** level, scenario, full `run_configuration`, completion status, metric availability states, started/ended/duration, provenance (engine, process). Data-quality gates before any delta is shown:
- both runs `completed` (stopped/failed runs: show metrics as invalid-incomplete, exclude from ranking — the store already tags `metric_status` accordingly);
- same level + compatible configuration (diff the config dicts; list mismatches explicitly instead of refusing silently);
- metric present (not `None`/`unavailable`) in both — otherwise show “Unavailable in run B”, never 0-filled.

**“Best scenario” presentation:** no single score. Show a delta table (metric, run A, run B, Δ, Δ%) sorted by user-chosen primary metric, with trade-offs called out in plain sentences generated from sign conflicts (e.g. “S2 improves bus delay by X% but passenger wait is unchanged; signal delay worsens by Y s”). Where all comparable KPIs favour one run, say so; where they conflict, say “no dominant scenario” and show the frontier. Include conditions header + honesty notes (illustrative inputs L1–3; synthetic demand L5 ON; deterministic L4).

**Per-level comparable KPI sets:**
- L1–3: avg wait, avg journey, avg bus delay/segment, avg signal delay, avg dwell, completed passengers, load factor, headway CV.
- L4: completed trips, avg signal wait, headway averages per route, min layover. (No passenger KPIs — show the Not-simulated row explicitly so absence is a stated fact, not a gap.)
- L5: completed passengers + reconciliation status, avg journey/wait when available, inserted/arrived, collisions/teleports (safety-style counts — compare as “lower is better”, with exposure caveat), peak queue/occupancy. Passenger OFF runs compare only on vehicle metrics.

## 5. Placement recommendation

- **Type 1** stays docked right, ≤320 px, as today (L1–4 panel should use its vertical space better — see Gap Analysis — but not widen).
- **Type 2** should be a distinct post-run surface (full-width page replacing the canvas area, entered from a “View results” action on completion/stop and from saved runs), *not* an enlarged dock — this preserves the proven Type-1 lightness while giving results room for tables/definitions.
- **Type 3** reuses the existing (placeholder) Comparison page slot, fed by `RunStore.list_runs/get_run` — the API already exists; only the surface and fairness gates are new.
