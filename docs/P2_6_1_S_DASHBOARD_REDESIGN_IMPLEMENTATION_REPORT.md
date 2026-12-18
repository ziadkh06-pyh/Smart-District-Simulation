# P2.6.1-S Part B — Results Dashboard Visual Redesign Implementation Report

**Status: IMPLEMENTATION PASS — HUMAN VISUAL UAT PENDING.** Part A investigation: `P2_6_1_S_PASSENGER_THROUGHPUT_INVESTIGATION.md` (36 waiting/4 onboard at t=455 s is the expected mid-service state; no passenger-loss defect). This report covers the dashboard redesign built on it. No SUMO/TraCI launch, no new simulation, no demand/route/geometry/tracker/dashboard-logic (Live Monitor) changes.

## 1. Diagnosis carried into the redesign (from P2.6.1-T rejection)

The rejected layout's faults were structural, not cosmetic: “Historical Runs” as the page's first element with a default-visible picker; charts rendered *after* every KPI group (below the fold at 663 px); equal bordered cards for everything; a misleading sequential journey chain; every L5 metric tagged “Partial snapshot”; and a mixed-unit “Selected Aggregate Metrics” bar chart. One genuine rendering bug was also found and fixed: series canvases bound only to `<Configure>` could remain blank when bound after geometry settled (vehicles-in-network chart had 0 canvas items) — charts now draw synchronously after `update_idletasks()` at creation, with Configure redraws retained for resizes (verified drawn in final screenshots).

## 2. Interpretation correction (mission §2)

Passenger-cohort completion and simulation-duration coverage are now **separate, explicitly labelled dimensions** everywhere:
- Progress presentation reads e.g. `55 / 55 · passenger cohort complete` (cohort = departed passengers) — the old “not full-run completion” conflation is removed.
- Duration coverage is stated in the header subline (`Simulation time 1,213 s of 7,200 s configured`) and as a finding (`…36.8% duration coverage — traffic metrics are a partial-run snapshot` on the user's run shape; cohort-complete finding fires independently: “All 55 departed passengers completed their journeys”).
- Your latest run (pid 9904, S3, stopped at 2648 s: departed 55, completed 55, waiting 0, onboard 0, failed 0; inserted 773, arrived 662, cars 105, buses 6, collisions 0, peak queue 37) was located in the store read-only and copied into a temp store for the verification screenshots; the dashboard renders the *record's* values verbatim.

## 3. New dashboard structure (all levels, scrollable, full-width)

1. **Header band:** `Simulation Results` title, Back-to-Live button, honest status pill (Completed / Stopped — Partial / Failed), subline (level · scenario · seed · reached-vs-configured duration · started). No Historical Runs heading anywhere on the initial view.
2. **Completion progress + hero stats:** large fraction + progress bar (passenger levels) and borderless editorial hero columns (level-prioritised keys; L5: arrived 662-class metrics, peak queue, collisions; L1–3: wait/journey; L4: trips/signal-wait/layover). No boxed card grid.
3. **Passenger Outcomes panel** (replaces the arrow chain): two labelled groups — *Cumulative* (Departed/Generated, Completed, Failed/Never-boarded) and *At stop* (Waiting, Onboard) — each value captioned with its meaning; L4 shows no passenger section (rows remain `Not simulated` in detail groups).
4. **Traffic Flow reconciliation (L5 only, when identity verifies):** `773 inserted → 662 arrived + 105 cars remaining + 6 buses remaining` with the conservation note — rendered only when inserted = arrived + in-network exactly for that record (worker cumulative counters `getDepartedNumber`/`getArrivedNumber` + end snapshot occupancy, verified in source); otherwise figures stand independently in Traffic group.
5. **Charts near the top** (each captioned with provenance): waiting+onboard over time (captured series), completed cumulative (captured), vehicles-in-network over time (run `summary.xml` artefacts), journey-duration distribution (personinfo artefacts), L1–3 waiting/completed captured series, L4 per-trip signal-wait bars. Upgraded rendering: gridlines, y/x tick labels, axis titles with units (`Simulation time (s)`, `Passengers`, `Vehicles`), legend box for multi-series. **Mixed-unit aggregate chart removed entirely.** Series unavailable ⇒ chart omitted with an honest note, never fabricated.
6. **Findings** (rule-based, traceable; incl. cohort-complete and duration-coverage findings).
7. **KPI groups** as compact label/value rows (partial-snapshot repetition removed; global status carries it); **Bus Performance** (L5 artefact-derived per bus/line); **Technical Diagnostics collapsed** by default; provenance footer; export actions.
8. **History demoted:** picker hidden by default behind `Browse historical runs`; exact-run auto-open (P2.6.1-R) unchanged.

## 4. Exact files changed

| File | Change |
|---|---|
| `platform_shell/pages.py` | `AnalyticsDashboardPage` redesign (header band, progress, hero prioritisation, outcomes panel, traffic-flow panel, chart placement, row-style KPI groups, collapsed Technical Diagnostics, hidden-by-default history picker); chart canvases draw synchronously at creation + on Configure |
| `platform_shell/run_results.py` | Cohort-complete + duration-coverage findings; completion-rate card semantics unchanged (labelled derived) |
| `platform_shell/level5_adapter.py` | Bounded in-memory passenger-series capture in the existing `_sync` snapshot path (display-only; reset per Start) |
| `tests/test_run_results.py` | +4 tests (journey flow forms, completion rate, artefact bus performance) |
| `tests/test_post_stop_results.py` | +1 test (L5 capture extras carry the passenger series) |
| `tests/test_platform_shell.py` | Home-honesty expectation updated to the redesigned page (secondary browse control + empty state) |

Unchanged: engines/semantics, tracker, demand generation, worker observation, Live Monitor layout/calculations, routes/stops/network/signals, baselines, RunStore schema/records, Comparison placeholder, navigation architecture/lifecycle.

## 5. Test & verification evidence

- Focused: new/extended suites green (journey-flow forms incl. L4=None, completion-rate derivation, artefact bus performance incl. B2_2-style absence handling, L5 capture extras); stop/completion auto-open and workspace-close suppression suites unchanged and green.
- **Full suite ×2: 278 passed in 16.53s / 16.77s** (273 at redesign start + 5 new), exit 0. One intermediate failure was the intentional heading-removal expectation, updated (not weakened).
- **Screenshots (1326×663, temp-isolated stores):** (1) L5 user-run view — header/status, 52/55→55/55-style progress (this record: 55/55 cohort complete), hero stats, outcomes panel, aggregate-free chart zone entering viewport; (2) L5 scrolled — vehicles-in-network series chart drawn with gridlines/axis titles, journey-duration histogram from personinfo, findings incl. cohort-complete; (3) L1 auto-open view (real horizon-tick flow) — 36/46 progress, hero wait/journey, outcomes panel, captured waiting-series chart heading at viewport edge. A blank-canvas defect in (2)'s series chart was diagnosed (Configure-binding timing), fixed by synchronous draw, and re-verified drawn before final capture.
- **Preservation:** E3/E4-J hashes re-verified (`net_match=True, stops_match=True`); production DB 56 rows integrity `ok` (one addition during the broader session from concurrent operator activity; all tests/screenshots used tmp-isolated stores); no SUMO process afterwards; no live simulation launched this phase.

## 6. Remaining limitations (for your UAT judgement)

1. Captured series exist only for the just-finished run; historical records show artefact/aggregate charts only, with the limitation stated on-page.
2. Per-line waiting splits remain unavailable (shared-stop aggregates) — bus performance is per-bus/line from artefacts.
3. L5 production records are still all stopped-partials; the dashboard presents them honestly as such rather than hiding them.
4. Y-axis title on series charts is rotated text at the left edge (minor clipping risk at extreme aspect ratios — verify on your desktop).

**Final status: IMPLEMENTATION PASS — HUMAN VISUAL UAT PENDING.** No acceptance claimed; P2.6.2/P2.6.3 not started.
