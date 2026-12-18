# P2.6.0 — Results Analytics & Scenario Comparison: Product Design and Source Audit (Read-Only)

**Status: DESIGN READY FOR HUMAN APPROVAL — NOT IMPLEMENTED.** No source, configuration, schema, record, route, network, stop, signal, demand, tracker, dashboard, or baseline changes; SUMO/TraCI not launched; no simulation started; no tests run (read-only phase); no fake data created. Evidence: current source + read-only persisted-record inspection (`mode=ro`) + the P2.5.x audit chain.

## 1. Existing application architecture (verified)

- **Entry:** `run_platform.py` → `platform_shell.shell.launch_platform()` — one Tk root, one `mainloop`.
- **Navigation/pages:** `SmartDistrictPlatform` (`shell.py`) owns 5 pages in a `place`+`tkraise` stack: `home`, `simulation`, `analytics`, `comparison`, `reports` (`NAV_ITEMS`, collapsible rail). Placeholder pages are real classes with disabled widgets: `AnalyticsDashboardPage` (“READ-ONLY PLACEHOLDER · NO RUN STORE CONNECTED”, KPI cards hardcode `—`), `ScenarioComparisonPage` (disabled comboboxes, “Saved run records not connected”), `ReportsExportPage` (disabled Export buttons) — `platform_shell/pages.py:733,823,879`.
- **Live lifecycle:** Simulation Center mounts one level at a time; leaving the page (`on_hide → _leave_active_level`, `pages.py`) cleans up the app/adapter (L5: async supervised shutdown with ≤15 s join at app close). **Consequence for design:** today, navigating away from an active simulation stops it — see §7.
- **Completion handling:** L1–3 engine completes synchronously at mount (record completed before playback); L4 playback completion at horizon wrap; L5 completion via worker finished-snapshot → adapter `_finish_level5`. All three persist through the same `RunStore`.
- **Persistence:** `RunStore` (`platform_shell/run_store.py`) — SQLite v1, `runs(run_id PK, level_id, scenario_id, completion_status, started/ended, record_json)`, terminal records immutable, orphan recovery, `metric_status` per metric (`available/unavailable/not_collected/invalid_incomplete/invalid_failed`). Records carry `run_configuration`, `available_metrics`, `metadata`, `provenance`, `artifact_references` (currently always empty in observed records), duration.
- **Existing analytics code (unconnected):** `analysis/metrics.py` (17 KPIs + `compare_to_baseline`), `analysis/passenger_statistics.py`, `analytics_viz/` (`kpis.py` card builders incl. L4-aware unavailable handling; `charts.py` figure builders returning `FigureResult` with honest unavailable results; `loaders.py` expecting an exported 6-file bundle, not records), `integration/export_results.py` (deterministic JSON+CSV from a live `SimulationOutput` dict).

## 2. Existing persisted data — what the store actually contains today (read-only audit)

47 records: straight 4, l_shaped 3, t_junction 1 (all `completed`, all **S0 only**, seed 142, 6 buses — the only scenarios ever persisted are S0); x_junction 9; level5 30 (29 stopped, 1 failed, **0 completed**).

**Critical classification finding (verified):** x_junction records are two species —
- **Genuine deterministic** (3): `run_configuration.model == "deterministic_timetable"`, metadata `source=level4_deterministic_playback`; *all three are `stopped`* (users navigate away before the 180-min horizon); metrics = 12 timetable keys (`active_buses, avg_signal_wait_s, completed_trips, departed_trips_by_time, eligible_signal_entries, layover_buses, min_layover_min, route_headways, route_status, signal_waiting_buses, total_buses, completed_layover_count`).
- **Mount-pollution** (6): `completed` in 0.03–0.14 s with the full SimPy 17-metric passenger set — artefacts of mounting L4 (which first runs the discarded S0 SimPy engine, audit F-11). These durations alone betray them.

Any Results/Comparison design that treats `level_id='x_junction'` uniformly will present fabricated passenger metrics for Level 4. Classification by `run_configuration.model` is therefore a **mandatory correctness gate**, and fixing the mount-time pollution is a prerequisite decision (§11, R-1).

## 3. Metric availability matrix

Reliability: **A** = persisted exactly as computed · **B** = persisted but partial-status (stopped/invalid) or derived · **C** = exists only in-session (not in records) · **D** = does not exist anywhere.

| Metric | Source | Persisted in RunRecord? | Available today? | Reliability |
|---|---|---|---|---|
| L1–3: 17 KPIs (avg/max/p95 wait & journey, bus delay/segment, in-vehicle time, headway CV, load factor, avg queue, arrived/boarded/completed/waiting/unboarded counts, min times) | `analysis/metrics.compute_full_metrics` | **Yes** (`available_metrics`, status `available` on completed records) | Yes — 8 completed S0 records | A |
| L1–3: avg signal delay, avg dwell (operational breakdown) | `urban_model.compute_operational_breakdown` (in-session) | **No** | Only live in session | C |
| L1–3: config (demand/dwell/fleet/simulation incl. seed 142, duration 180) | Engine boundary observer | Yes (`run_configuration`) | Yes | A |
| L4 genuine: trips, headways (nested per route), signal wait, layover, status counts | `Level4NetworkSimulation.summary_metrics` | Yes — but all 3 genuine records `stopped` ⇒ `invalid_incomplete` | Partial (snapshot-at-stop values) | B |
| L4 passenger KPIs | — (not simulated) | Polluted records wrongly carry SimPy values; genuine carry none | Must classify/exclude pollution | B (after classification) |
| L5: inserted/arrived vehicles, collisions, teleports, mean car speed/wait, active cars/buses, sim_time, step-overhead p95/mean, passenger query/tracker overheads, peak queue/occupancy | Worker snapshot + `run_metrics` at finalize | Yes (15 keys); `invalid_incomplete` whenever stopped (29/30 records) | Partial snapshots only; **no completed L5 run exists** | B |
| L5: passenger accounting (departed/completed/failed/still-*) | `PassengerTracker.finalize()` → metadata `passenger_summary` | Yes (18 ON records) | Yes, incl. reconciliation flag | A− (walking is residual-derived — label it) |
| L5: per-line passenger splits | Tracker knows buses; line via ID prefix (fragile, P2.5.21) | No (not persisted per-line) | No | D (needs derivation+validation if ever) |
| L5: per-stop waiting (end state) | Tracker snapshot at stop time | No (only peak queue scalar) | No | D from records; personinfo XML in run_dir could support post-hoc journey stats (parser exists, uncalled) |
| Time-series (positions/queues/trip records/snapshots) | L1–3 `SimulationOutput`, L4 `trip_records`, L5 snapshot stream | **No** (except L5 `run_dir` XML artefacts on disk, referenced by path in metadata) | In-session only | C — **no manufactured charts from aggregates** |
| Safety: collisions/teleports | L5 worker counters | Yes (L5 only) | Partial (stopped runs) | B |
| Safety: hard/emergency braking, critical intersections | — | No | No | D — do not invent |
| Export bundle (6 files) | `integration.export_results` from live output | Only if user exports in-session | Not in records | C |

**Schema verdict:** the existing persistence model **can support both dashboards without schema changes** for aggregate-KPI pages (records already carry config + metrics + statuses + provenance). Time-series charts and L1–3 breakdown metrics would require either new persisted artifacts (a behaviour decision, §11 R-2) or remain explicitly unavailable — the design below assumes **no schema change for v1**.

## 4. Page A — Run Results Dashboard specification

**Selection:** left run list (newest first) from `RunStore.list_runs()` with level filter chips (All / L1 / L2 / L3 / L4 / L5), each row: canonical level name, scenario display name, status pill (Completed / Stopped — incomplete / Failed), date, seed. **Classification gate:** x_junction rows split into “Deterministic timetable” (genuine) vs “Mount artefact — excluded” (polluted; shown greyed with explanation toggle, never mixed into KPIs).

**Header (Run Summary):** Run ID (short + copyable full), level, scenario, status + validation line (e.g. “17/17 metrics available” or “Partial run — metrics marked incomplete”), sim duration reached vs configured, wall duration, seed, Expandable “Configuration reference” (humanised summary + raw JSON toggle for auditors). Provenance line: engine + adapter + process (no personal data implications; PID shown only in technical view).

**KPI groups (from persisted metrics only, per §3):** Traffic Performance · Public Transportation · Operations/Safety where they exist for that level (table in §3 is the authority; absent groups render an explicit “Not recorded for this run type” note, never fabricated zeros). L4 genuine view adds the prominent “Passenger demand is not simulated in Level 4” banner. L5 view adds reconciliation line from `passenger_summary` with the walking-residual caveat in the definitions footer.

**Run Findings:** rule-generated, labelled *measured* vs *interpretation*: validation failures (count of non-available metrics), incomplete-run warning (stopped), L5 `failed>0` or reconciliation=false warnings, L4 artefact notice, demand-exhaustion note for L5 (`departed == configured` and sim_time ≫ 743 s ⇒ “passenger demand ended at ~743 s by design”), queue-pressure note when peak queue high relative to capacity. No free-text AI findings; deterministic rules only.

**Actions:** `Open this level in Live Simulation` (starts a *new* session — labelled as such, never implies replay), `Compare with another run…` (deep-link preselecting this run), `Export record (JSON)` + `Export metrics (CSV)` (generated from the record itself — always available). Full legacy bundle export remains a live-session action (output exists only in-session) and is linked/explained, not faked from records.

## 5. Page B — Scenario Comparison specification

**Selection:** two run slots (extensible to n, v1 = 2) populated **only** from persisted records; slot cards show level, scenario display name, seed, status, sim duration, passenger mode/demand summary. Cross-level pairing is prevented in the picker (same-level only) but legacy artefacts are excluded with explanation.

**Integrity gate (mandatory, computed before any delta renders):**
- **Directly comparable:** same level · both `completed` (L4: genuine deterministic; L5: completed) · same seed · same sim duration · same profile (L5) · same passenger mode & demand config (L5) · configs differ only in scenario-delta fields (L1–3). Deltas + trade-off sentences enabled.
- **Comparable with documented differences:** same level/genuineness but seed, duration, or demand settings differ (differences listed verbatim); deltas shown greyed with qualifications; winner language suppressed.
- **Not comparable:** different levels · polluted L4 involved · either failed · L5 profile/passenger-mode mismatch · duration mismatch beyond tolerance for L5 stopped pairs. Page shows the reasons, no numbers.
- L5 stopped-vs-stopped pairs default to “Comparable with documented differences” only when sim times are within 10% (snapshot metrics at similar exposure); otherwise Not comparable. L4 genuine stopped runs: comparable-with-differences (snapshot-at-stop nature labelled). **No universal score is computed anywhere.**

**Layout:** integrity banner first; side-by-side KPI cards grouped (Traffic Efficiency / Congestion / Throughput / Public Transportation / Passenger Waiting & Completion / Safety / Operations — groups render only where both runs have the metric); delta table with Δ and Δ% (Δ% suppressed when base is 0 or counts are exposure-dependent — collisions shown as counts with sim-time exposure note, never as a bare “safer” claim); trade-off sentences generated from sign conflicts. Charts: grouped bars from the two records' aggregates only (existing `analytics_viz.charts.plot_scenario_comparison` shape); **no trend charts** (no persisted time-series — §3).

## 6. Unified navigation design

```
Smart District Mobility Lab
├─ SIMULATION
│   ├─ Home                  (existing: level explorer)
│   └─ Live Simulation       (existing Simulation Center, display-renamed)
└─ ANALYSIS
    ├─ Run Results           (repurposed Analytics page)   ── new
    ├─ Scenario Comparison   (existing placeholder rebuilt) ── new
    └─ Reports & Export      (existing placeholder rebuilt) ── export center for selected run
```
- Internal page IDs unchanged (`analytics`→Run Results display) to minimise churn; section heading `FUTURE PHASES` → `ANALYSIS`.
- **Active-simulation guard (decision R-3):** navigation from Live Simulation while a sim is active currently tears it down via `on_hide`. v1 design: confirm dialog (“A simulation is running. Leaving will stop it.” → Stop & leave / Stay). Results/Comparison themselves are read-only record viewers and never launch anything.
- **Empty states:** no runs → “No recorded runs yet — complete a simulation to see results here” + button to Live Simulation; level with no comparable pair → picker explains what is missing (e.g. “Only S0 runs are recorded for Level 1” — true today); incomplete/failed runs selectable but badged, with metrics shown under their `metric_status` honesty rules.
- **Back/deep-link:** Results → Compare preselects the run; Compare → Results selects a slot's run; both restore on return.

## 7. Wireframes (text form; dark theme tokens from `design_system.py`)

```
RUN RESULTS                                                     [level filter ▾]
┌ Runs (280px) ─────────┬──────────────────────────────────────────────────┐
│ ● L5 S3 stopped 23:28 │ Run Summary                                        │
│ ○ L1 S0 completed ..  │ Level 5 · S3 Peak · Stopped (incomplete) · seed 42 │
│ ○ L4 artefact (grey)  │ Sim reached 1539s / 7200s · Wall 25.9s             │
│                       ├──────────────────────────────────────────────────┤
│                       │ Public Transportation      Traffic & Safety      │
│                       │ [Completed 100] [Failed 0] [Inserted 1234]       │
│                       │ [Peak queue 47]            [Collisions 0]        │
│                       ├──────────────────────────────────────────────────┤
│                       │ Findings  ⚠ Partial run — metrics incomplete     │
│                       │           ℹ Demand ended ~743s by design         │
│                       │ [Export JSON] [Export metrics CSV] [Compare…]    │
└───────────────────────┴──────────────────────────────────────────────────┘

SCENARIO COMPARISON
┌ Slot A (run picker) ─┬─ Integrity: DIRECTLY COMPARABLE ✓ ────────────────┐
│ Slot B (run picker) ─┤ Seed 142=142 · Duration 180=180 · Config Δ listed │
├──────────────────────┴───────────────────────────────────────────────────┤
│ KPI cards A | B | Δ        Delta table (grouped)     Trade-offs (text)   │
└──────────────────────────────────────────────────────────────────────────┘
```
Responsive: at minimum window (1040px) the run list collapses above the detail (stacked), KPI grid 2-col; page scrolls (existing `WorkspacePage` pattern). Colours/fonts strictly from `PALETTE/FONTS`; status tones from `STATE_TONES`; no new widgets beyond tables/cards/buttons/combos already in the design system.

## 8. Data-integrity & comparability rules (normative for implementation)

1. Records are read-only in both pages (`list_runs/get_run` only; orphan recovery side-effect of `RunStore()` construction already exists and is documented, not worsened).
2. `metric_status` drives display: `available` → value; `invalid_incomplete/invalid_failed` → value greyed with “partial/invalid” tag; `None` → `—`/“Unavailable” with reason where known. Never coerce null→0, never average across statuses.
3. L4 artefact classification (config `model` absent + SimPy provenance) excludes records from KPIs/comparison and labels them in the picker. (Root fix of the mount pollution is R-1, separate approval.)
4. Deltas only under §5 gates; Δ% suppressed for zero bases and exposure-dependent counts; no composite score; winner language only when *all* comparable primary metrics favour one run — otherwise “trade-off” text.
5. Definitions footer on both pages: every KPI carries unit + population (e.g. onboard=instantaneous vs completed=cumulative), walking-residual caveat for L5 reconciliation, L4 no-passenger banner.

## 9. Exact proposed implementation files (future phase; none changed now)

- `platform_shell/pages.py` — replace the three placeholder page classes (Results/Comparison/Export) within the existing `WorkspacePage` scaffold.
- `platform_shell/shell.py` — nav labels (`Simulation Center`→`Live Simulation`, `Analytics Dashboard`→`Run Results`), section heading, active-simulation navigation guard.
- **New** `platform_shell/run_results.py` — record→view-model classification (genuine vs artefact, status honesty), findings rules, export serialisation from records.
- **New** `platform_shell/comparison.py` — comparability gates + delta/trade-off derivation (pure functions over `RunRecord`s).
- Reuse (no rewrite): `run_store.py` read APIs; `analytics_viz/kpis.py` card builders fed from records (breakdown metrics absent ⇒ honest N/A); `analytics_viz/charts.py` aggregate bar builder behind a Tk figure embed decision (R-4).
- Tests: new `tests/test_run_results_page.py`, `tests/test_scenario_comparison.py` (gate classification incl. L4 artefact pair, stopped-L5 pair, cross-level prevention, empty states) with tmp-isolated stores seeded from synthetic records constructed in-test (never production rows).
- Prerequisite candidate (separate approval): `platform_shell/pages.py` L4 mount path — stop persisting the discarded SimPy run as an x_junction record (audit F-11/R-1).

## 10. Risks & unresolved questions

- **R-1 (prerequisite decision):** fix L4 mount pollution now (behaviour change in persistence, stops creating artefact records) vs classify-and-hide in UI only. Recommended: fix + classify (belt and braces); existing artefact rows remain untouched either way.
- **R-2:** time-series persistence (schema/artifact decision) — v1 design needs none; revisit only with explicit approval.
- **R-3:** active-simulation navigation behaviour (confirm-stop vs block vs keep-alive) — recommend confirm-stop for v1.
- **R-4:** matplotlib figure embedding (`FigureCanvasTkAgg`) vs pure-Tk bar rendering — dependency already present (matplotlib in requirements); recommend Tk-native bars for v1 to avoid embedding risk, charts later.
- **R-5:** L5 has **zero completed runs** — Results page will predominantly show partial snapshots; expectations must be set accordingly (the page is honest about it, but stakeholders should not expect completed-L5 analytics until a full run exists).
- **R-6:** L1–3 records cover S0 only — Comparison's L1–3 value is near-zero until other scenarios are run and recorded (by the operator, outside any analytics phase).

## 11. Minimal phased implementation plan (for later approval)

**Phase 1:** classification/view-model + Results page (records only, no charts) → **Phase 2:** Comparison gates + delta table → **Phase 3:** export-from-record + navigation polish/guard. Each phase test-gated (tmp stores, synthetic records in-test); live simulation untouched throughout; R-1 fix as its own reviewed change before Phase 1 ships.

## 12. Confirmations

Read-only investigation only: no source/configuration/schema/record/route/stop/signal/demand/tracker/dashboard/baseline modifications; no fake scenarios or sample production records created (records were inspected via `mode=ro` queries); no SUMO/TraCI launch and no simulation started; no tests run; no dependencies installed. Acceptance criteria in the mission (preserve Live, display real persisted results, retrieve history unchanged, compare existing only, prevent misleading comparisons, preserve provenance, honest missing-data handling, avoid DB changes, protect baselines) are **designed-for, not claimed as passed** — they become testable only in an implementation phase.

**Final status: DESIGN READY FOR HUMAN APPROVAL — NOT IMPLEMENTED.** Stopping here; no implementation without explicit authorization, and no Results/Comparison work proceeds from this document alone.
