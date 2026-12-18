# P2.6.1-Y — Passenger Analytics Dashboard: Direct UI Implementation Report

**Status: IMPLEMENTATION PASS — HUMAN VISUAL UAT PENDING.** Implements the human-feedback redesign directly in the Tkinter Results Dashboard (`platform_shell/pages.py`), adopting the brief's mandatory palette in `platform_shell/design_system.py`. No HTML prototype, no engine/demand/tracker/geometry/schema/baseline changes, no SUMO launch. Before-state: P2.6.1-X screenshots (`p261x_l5_top.png` etc. — 20-stop chart, teal-dominant charts, small mono labels, accounting line + full KPI tables at the bottom). After-state: `p261y_l5_top.png`, `p261y_l5_expanded.png`, `p261y_f*.png`, `p261yb_bottom1.png`, `p261y_l1_top.png` (all 1326×663, temp-isolated stores).

## 1. Acceptance evidence (per brief criterion)

| # | Criterion | Evidence |
|---|---|---|
| 3 | Typography/hierarchy | Page title 20 pt bold; hero waiting numeral 34 pt amber bold, supporting 26 pt; section titles 15 pt bold; stop/value labels 10 pt bold Segoe UI (mono replaced in all passenger charts); axis/legend 9 pt. Verified in `p261y_l5_top.png`. |
| 4 | Header | Simulation Results + status pill + Back + duration-coverage subline; Browse secondary; no filters/Refresh on this screen (unchanged from X). |
| 5 | Hero metrics | Avg waiting **6.3 min amber** dominant with `n=61 · individual passenger records` source tag; Completed **61/61 teal** with “derived cohort rate 100.0%”; Journey **9.4 min blue**; P95 **12.0 min amber**. Editorial grid (featured + hairline-separated supports), not four cards. Supporting strip is one compact line (median/longest/journey-p95/in-vehicle/walking/peak queue). |
| 6 | **Exactly five stops by default** | Title “Top 5 Longest Passenger Waiting Stops”; subtitle states “Showing the 5 highest of 20 stops…”. Amber bars, 10 pt stop/value labels (average · n=, low-sample text for n≤2 without changing bar colour), gridlines + numeric ticks. **View All Stops** button expands to all 20 sorted stops with title switch and “Show Top 5 Only” collapse (`p261y_l5_expanded.png`). L1 shows only its 2 valid stops with an explicit fewer-than-five explanation. Recalculated per selected run; nothing hardcoded. |
| 7A | Waiting distribution | **Amber** histogram from individual observations; counts+% above bars (11·18.0 / 14·23.0 / 13·21.3 / 20·32.8 / 3·4.9 = 61); axes “Total passenger waiting time (minutes)” × “Completed passengers (count)”. |
| 7B | Boardings by line | **Teal family**, distinct shade per line (accent / darker / lighter teal); exact counts with shares (**26·42% / 18·28% / 17·27%**); caption defines denominator as total recorded boarding events, not completion. |
| 7C | Boardings by bus | Teal bars; includes **B2_2 = 0** with evidence note (stopped in service, zero boardings ≠ defect); passenger-seconds rows retained with definition; no utilization %. |
| 7D | Journey duration | **Blue** histogram, “Journey duration (minutes)” × “Completed journeys (count)”, counts labelled, component means in caption (waiting/in-vehicle/walking). |
| 7E | Dynamics | Waiting=amber / Onboard=teal series (captured or artefact-reconstructed, source-captioned); L1–L3 waiting=amber, completed=teal; vehicles-in-network now blue. Axes/legend/ticks retained. |
| 8 | Removed from main composition | Passenger accounting line/panel, repeated departed/completed rows, traffic & passenger-peaks tables, repetitive findings, technical overheads, callback/tracker rows, traffic-flow panel, collision KPI — **all moved into one collapsed “Technical Details”** section (data preserved, exports unchanged). Bottom screenshot shows only the collapsed toggle + exports. |
| 9 | Concise findings | Generated (max 3, no invented thresholds): “All 61 eligible passengers completed…”, “Highest average waiting was at BS21 (11.7 min, n=1). Low observation count — interpret cautiously.”, “Stopped at 28.3% of configured duration — cohort completion separate from duration coverage.” |
| 10 | First viewport | Header + 4 hero metrics + full Top-5 chart (+ next section title) visible at 1326×663 (`p261y_l5_top.png`); lower analytics scroll naturally (see §3 scroll fix). |
| 11 | Consistency | Hero waiting source is tagged (“individual passenger records”); tracker averages, where present, sit only in Technical Details under their own labels — no contradictory same-metric values on the main surface. Cohort vs duration coverage kept distinct in hero subtext and findings. |

## 2. Palette & colour semantics (design_system.py)
Adopted brief-exact tokens app-wide: canvas `#151A20`, surface `#202A34`, elevated `#26323D`,
border `#35414C`, ink `#F4F6F8`, secondary `#A4AFBA`, teal `#37B69D`, amber `#E5A94E`,
blue `#82ADE2` (route colours updated to match). Semantic mapping is enforced in the chart
helpers: waiting/distribution/P95 = amber, completed/boardings = teal (line shades), journey
duration = blue, technical metadata muted gray. A canvas-fill unit test asserts these fills
and that low-sample stop bars stay amber.

## 3. Scroll defect found and fixed (load-bearing)
Screenshot verification exposed a pre-existing `WorkspacePage` bug: the body window height
froze at first mapping (~949 px) while Results content requests ~2649 px; the scroll region
never grew because body `<Configure>` fires on size change, not requested-height growth —
lower sections were unreachable without a window resize. Fixed by sizing the window/scroll
region from requested height in `_update_scroll_region` and explicitly refreshing it at the
end of `_show_record`, on browse toggle, and on stop-chart expand/collapse. Regression test
`test_dashboard_scroll_region_covers_full_content` asserts scrollregion ≥ requested height;
bottom screenshot (`p261yb_bottom1.png`) shows dynamics → Key Findings → Technical Details.

## 4. Tests and preservation
- New/updated tests (+5): Top-5 selection (exactly five, sorted), rendered default-five +
  View All expansion via the real button (canvas-label count 5 → 6 on a 6-stop fixture),
  semantic canvas fills, concise-findings generation, scroll-region regression; X render
  expectations updated (Top-5 title, Technical Details, accounting line absent).
- Focused suites: **76 passed**. **Full suite ×2: 297 passed in 18.01s / 18.04s.**
- Screenshots: L5 first viewport, expanded stops, distribution/bus/journey close-ups, bottom
  (findings/technical), and L1 auto-open top (2-stop explanation, correct semantics) — all
  temp-store; L5 record copied read-only from prod, L1 from the real completion flow.
- **Baselines/DB:** `net_match=True, stops_match=True`; DB 65 rows integrity `ok` (63 at phase
  start — additions are concurrent operator desktop activity seen throughout prior phases;
  this phase's tests/screenshots exclusively used tmp-isolated stores, no SUMO launched).
- Changed files: `platform_shell/pages.py`, `platform_shell/design_system.py`,
  `tests/test_run_results.py`, `tests/test_platform_shell.py` (palette expectations).
  Engines, demand, tracker, routes/stops/signals/geometry, RunStore schema/records,
  Live Monitor behaviour, navigation/Back, Comparison: untouched (post-stop + platform
  suites green).

## 5. Limitations for your UAT
- Historical L1–L3 records without captured payloads still omit per-stop/distribution charts
  (honest omission; hero falls back to persisted averages).
- Teal line shades are intentionally close (same family); shares are printed numerically so
  distinction never depends on shade alone.
- The global palette refresh shifts every page's tones slightly (same graphite identity,
  brief-exact values) — check Live Monitor/Home screens look right to you.

**Final status: IMPLEMENTATION PASS — HUMAN VISUAL UAT PENDING.** P2.6.2/P2.6.3 not started.
