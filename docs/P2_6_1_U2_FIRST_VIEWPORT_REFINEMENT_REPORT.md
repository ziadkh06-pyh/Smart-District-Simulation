# P2.6.1-U2 — First-Viewport Dashboard Layout Refinement Report

**Final status: IMPLEMENTATION PASS — HUMAN VISUAL UAT PENDING.** Presentation-only refinement of the P2.6.1-S dashboard so the analytical story is visible in the first 1326×663 viewport. No engine, tracker, demand, worker, route/stop/signal/geometry, schema, record, baseline, navigation-architecture, or Live Monitor changes; no SUMO launch and no new live simulation (screenshots use the user's actual records copied read-only into temp stores).

## 1. Diagnosis (why the P2.6.1-T/S screenshots failed the first viewport)

- The static “Historical Runs” section header and the Level-filter/Refresh toolbar consumed the first ~90 px before any result content.
- Render order placed aggregate chart + capture charts *after* the journey panel and traffic-flow panel, so at 663 px the first chart's title barely entered the viewport and its axes/legend were below the fold.
- A genuine rendering bug compounded this: series canvases bound only to `<Configure>` could remain empty (0 canvas items verified programmatically) when bound after geometry settled. Fixed by drawing synchronously after `update_idletasks()` at creation (Configure binding retained for resizes) — verified drawn in final screenshots (vehicles series + personinfo histogram).
- Per-metric “Partial snapshot (run stopped)” notes repeated the global status on every row.

## 2. Layout changes implemented (`platform_shell/pages.py`, `run_results.py`, `level5_adapter.py` capture from P2.6.1-S retained)

- **Toolbar demoted:** Level filter + Refresh moved *inside* the browse surface; the default view shows only a slim secondary “Browse historical runs” button. History picker starts hidden (existing exact-run/`show_run` flow unchanged).
- **Compact header:** “Simulation Results” + status pill + Back button on row 1; subline on row 2 now states duration coverage explicitly — `Simulation time 2,036 s of 7,200 s configured (28.3% coverage)` on your latest run.
- **Cohort progress (passenger levels):** prominent `61 / 61` with progress bar, captioned *“passenger journeys completed · passenger cohort complete”* — cohort completion and duration coverage are separate labelled dimensions (the “not full-run completion” conflation is removed; stopped-partial qualification lives in the status pill, subline, and findings).
- **Hero KPIs:** borderless editorial columns (L5: vehicles arrived, peak waiting queue, collisions, sim time; progress keys not duplicated).
- **Passenger Outcomes strip:** one compact panel, two labelled groups — *Cumulative* (Departed · Completed · Failed) and *At stop* (Waiting · Onboard) — no arrow chain implying sequential stages.
- **Charts immediately after outcomes** (traffic-flow panel moved below them): L5 waiting/onboard-over-time (captured series when live, else **reconstructed from the run's own `personinfo.xml` stages** — new `passenger_series_from_personinfo` in `run_results.py`, labelled “reconstructed from run artefacts”), vehicles-in-network (`summary.xml`), journey-duration histogram. Upgraded axes: gridlines, tick labels, axis titles with units, legend box. Mixed-unit aggregate chart remains deleted.
- **Traffic Flow** panel below charts, rendered only when the record's own numbers verify `inserted = arrived + cars + buses` (your run: 511 = 415 + 90 + 6 ✓).
- KPI rows no longer repeat the partial-snapshot note (global status carries it); Technical Diagnostics remains collapsed; provenance footer retains record/engine identification.

## 3. Screenshot verification (1326×663, temp stores)

- **L5 (your pid 26740 record, copied read-only):** first viewport shows header/status, `61 / 61` cohort-complete progress, duration coverage 28.3%, hero KPIs (arrived 415, peak queue 37, collisions 0, time 2,036.00 s), outcomes strip (61 cumulative departed/completed, 0 waiting/onboard at stop, 0 failed), and the **Waiting & Onboard chart entering the viewport with legend/axes**; scrolled views show vehicles-in-network series, journey-duration histogram, Traffic Flow reconciliation (511 = 415+90+6), and findings incl. cohort-complete + duration-coverage statements.
- **L1 (auto-open flow):** redesigned header/progress/hero/outcomes render correctly for a non-passenger-chart level (captured series chart heading enters viewport).

## 4. Tests and preservation evidence

- New unit coverage: personinfo reconstruction (waiting/onboard step values at key times), journey-flow retention, bus-performance parsing (tmp artefacts) — focused suites green.
- **Full suite ×2: 279 passed in 17.04s and 16.15s** (278 + 1 reconstruction test; one intentional expectation update for the removed “Historical Runs” heading).
- **Baselines:** E3/E4-J hashes re-verified (`net_match=True, stops_match=True`). **Database:** 60 rows at end (57 at phase start; additions are concurrent operator activity — all tests/screenshots used isolated tmp stores), integrity `ok`; no record modified/deleted by this phase. No SUMO process afterwards; Start was never pressed for screenshots.
- Stop/natural-completion exact-run navigation, Back to Live Simulation, workspace-close suppression, L4 `Not simulated`, and Live Monitor behaviour: unchanged code paths, covered by the existing post-stop/platform suites (green above).

## 5. Remaining limitations for your UAT

1. Historical L5 records without captured series show the *reconstructed* passenger chart only when their `personinfo.xml` artefact survives under the recorded run directory; otherwise the chart is omitted with an on-page explanation (never fabricated).
2. First-viewport chart visibility at exactly 663 px shows the chart title/legend/axes entering with the plot partially below the fold on shorter windows — the full chart is one small scroll away; judge whether that meets your bar.
3. Human visual acceptance remains yours to give; automated tests passing is not claimed as visual acceptance. P2.6.2/P2.6.3 not started.
