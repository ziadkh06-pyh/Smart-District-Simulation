# P2.6.1-T — Results Dashboard Visual Rework Report

**Final status: IMPLEMENTATION PASS — HUMAN VISUAL UAT PENDING.** The post-stop Results page was redesigned from a record-browser layout into an editorial analytics dashboard. Automated tests pass (278, twice) — that is **not** claimed as visual acceptance; the previous implementation's tests also passed while the user rightly rejected its visuals. Final judgement is yours on the desktop.

## 1. Diagnosis of the rejected rendering (evidence first)

Inspected the live widget tree and screenshots (1326×663) before changing anything:
- **“Historical Runs” was the page's first heading** because the P2.6.1 page opened with a static `SectionHeader("Historical Runs")` above the toolbar/list/detail split — the picker literally framed the page. **Root cause:** layout order, not data.
- **Historical controls dominated** because the run list panel was packed visible by default at left, beside the detail.
- **Charts were buried:** render order was header → config panel → findings → *all* KPI groups → aggregate chart → capture charts. At 663 px height nothing chart-like was in the first viewport.
- **Series chart drawn empty (real bug found):** the vehicles-in-network canvas existed but contained 0 items — its `<Configure>` binding fired only while the canvas was 1×1/at creation size and never refired at final width (proven by canvas-item inspection: manual draw produced items, bound draws at w=1 early-returned). Fixed by drawing synchronously after `update_idletasks()` at creation (bind retained for resizes) — verified drawn in the final screenshots.
- **Equal-weight cards/rows:** hero cards and every KPI group used identical bordered cards/rows; per-card “Partial snapshot (run stopped)” notes repeated on every L5 metric (screenshot-confirmed clutter).

## 2. Redesign implemented (this phase)

**Hierarchy now:** slim toolbar (secondary) → **“Simulation Results” header band** (20 pt title, Back button, honest status pill, level/scenario/seed/duration subline — no Historical Runs heading) → **completion progress** (`52 / 55` + progress bar + “progress at stop — not full-run completion” caption for stopped passenger runs) → **hero KPI columns** (borderless, large numerals) → **Passenger Journey integrated flow panel** (single panel, arrow chain, cumulative vs at-end vs derived captions) → **charts near the top** (aggregate bars; captured/artefact series with source captions) → Findings → compact label/value KPI rows (partial-snapshot notes suppressed — global status carries it) → **Bus Performance** (L5 artefact-derived) → collapsed **Technical Diagnostics** → provenance footer → export actions. Historical picker starts **hidden** behind “Browse historical runs”.

**Level adaptations:** L5 hero = completed/departed progress, peak queue, sim time (+ collisions in KPI rows); L1–3 hero = completed/waiting/journey; L4 hero = trips/signal-wait/layover with `Not simulated` passenger rows retained. Journey flow appears only where passenger data genuinely exists (L1–3, L5); L4 has none.

**Chart provenance (exact):** aggregate bars ← persisted record metrics · corridor series ← finish-captured session queues/completions · L4 signal-wait bars ← captured trip records · L5 waiting/onboard ← adapter-captured series during the just-finished run only · L5 vehicles-in-network + journey histogram ← the run's own `summary.xml`/`personinfo.xml` artefacts. Historical records without capture/artifacts show aggregate charts only, with the limitation stated on-page.

## 3. Files changed

- `platform_shell/pages.py` — `AnalyticsDashboardPage` rebuilt (header band, progress, hero, journey panel, chart placement, row-style KPI groups, collapsed Technical Diagnostics, bus-performance section, hidden-by-default history picker); chart canvases draw synchronously after `update_idtasks()` + retained Configure bindings (fixes the empty-series bug above).
- `platform_shell/run_results.py` — `journey_flow` + derived completion-rate card + artefact-based `bus_performance` view-model (P2.6.1-S Part B, unchanged in this phase except as consumed here).
- `platform_shell/level5_adapter.py` — bounded in-memory passenger-series capture in the existing `_sync` snapshot path (P2.6.1-S; unchanged semantics otherwise).
- `tests/test_run_results.py`, `tests/test_post_stop_results.py` — journey/bus-performance/capture coverage (P2.6.1-S).
- `tests/test_platform_shell.py` — one expectation updated: removed “Historical Runs” heading assertion → secondary “Browse historical runs” control (intentional redesign, not a weakening).

Preserved untouched: engines/semantics, L4 timetable logic, SUMO network/routes/stops/signals, tracker/demand generation, Live Monitor layout/calculations, baselines, RunStore schema/records, Scenario Comparison placeholder, exact-run post-stop navigation and Back behaviour.

## 4. Verification evidence

- **Focused:** run-results + post-stop suites green (24 + 8-class tests within full runs below); L4 `Not simulated` and artifact exclusion still asserted; stop/completion auto-open still covered.
- **Full suite ×2:** **278 passed in 18.29s**, then **278 passed in 18.85s** (one intermediate failure was the intentional heading-removal expectation above, updated and re-verified).
- **Screenshots (1326×663, temp-isolated store seeded with the user's actual t=1213 s record copied read-only + its real artefact dir):** top viewport shows Simulation Results header, `Stopped — Partial` pill, **52/55 progress bar**, hero stats (52 completed, 55 departed, peak 37, 1,213 s), journey chain (55→1→2→52→0 with cumulative/at-end captions), aggregate bars entering the viewport; scrolled views show the vehicles-in-network series chart (now drawn), personinfo duration histogram, findings, compact KPI rows, and artefact bus performance (B1_1 16 boardings … B3_2 1; B2_2 absent — it never inserted in that run, itself artefact-verified). No launch of SUMO occurred for screenshots (mounts only, Start never pressed in the unified app).
- **Preservation:** E3/E4-J hashes re-verified after redesign (`net_match=True, stops_match=True`); production DB 55 rows, integrity `ok` (one addition during the broader session from concurrent operator activity, none from tests/screenshots which used tmp stores); no `sumo` process afterwards.

## 5. Remaining limitations for your UAT judgement

1. Captured time-series (L5 waiting/onboard, L1–3 queues, L4 trips) exist only for the just-finished run displayed immediately after Stop/completion; historical records show aggregate + artefact charts only (stated on-page).
2. Per-line waiting splits remain unavailable (shared-stop aggregates) — bus performance is per-bus/line from artefacts.
3. The slim toolbar (level filter/refresh/browse) still sits above the dashboard header by design (secondary, one row); if you want it gone entirely when arriving via Stop, that is a one-line follow-up.
4. This report claims implementation and automated/visual-screenshot verification only — **human visual UAT is pending yours**. P2.6.2/P2.6.3 not started.
