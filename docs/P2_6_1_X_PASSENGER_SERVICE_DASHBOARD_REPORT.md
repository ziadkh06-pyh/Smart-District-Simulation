# P2.6.1-X — Passenger Service Analytics Dashboard Report

**Status: IMPLEMENTATION PASS — HUMAN VISUAL UAT PENDING.** Full presentation redesign of the Results Dashboard around the approved P2.6.1-W passenger-service contract. Presentation-layer work plus two contract corrections documented in §5. No engine/demand/tracker/routes/stops/signals/geometry/schema/baseline changes; no SUMO/TraCI launch and no new live SUMO simulation (the L1 screenshot uses the existing headless engine-completion flow in a temp store; L5/L4 screenshots use genuine historical records copied read-only into a temp store).

## 1. New dashboard structure (`platform_shell/pages.py::AnalyticsDashboardPage`)

1. **Compact header** — `Simulation Results`, status pill, Back to Live Simulation, and a one-line subline (level · scenario · seed · simulation time reached vs configured with duration-coverage % · started). Historical browsing stays secondary (slim Browse button; filter/Refresh inside the browse surface). This page's body padding was tightened to reclaim vertical space.
2. **Four hero KPIs** (deliberately unequal hierarchy, no identical small cards):
   - **Average Passenger Waiting Time** — largest type (30 pt), amber label; minutes display with seconds-precise source (`375.6 s → 6.3 min` on the verification run), population `n=61 completed journeys` always shown.
   - **Completed Passenger Journeys** — `61 / 61` with `passenger cohort · derived rate 100.0%` (derived explicitly labelled; cohort completion kept separate from duration coverage).
   - **Average Passenger Journey Duration**; **95th-Percentile Passenger Waiting Time**.
   - Supporting strip (small mono): median/longest waiting, journey p95, avg in-vehicle, avg walking (L5 only), peak waiting queue (supporting).
   - Collisions appear **nowhere** in hero/executive/summary/charts; they live only in the collapsed **Safety Diagnostics** group (with an exposure note: a recorded zero is genuine for that run, not proof of impossibility) alongside teleports.
2b. **Passenger accounting line** (secondary, one wrapped line) replaces the removed standalone Passenger Outcomes panel: departed/generated, waiting-at-stop, onboard-at-stop, completed, failed/never-boarded with cumulative vs at-stop captions preserved.
3. **Primary chart immediately below the hero: Average Waiting Time by Bus Stop** — horizontal bars sorted worst-first, x-axis in **minutes** with gridlines/ticks, exact `value · n=` labels at bar ends, amber colour + `low sample` flag for stops with n ≤ 2 (sample-size annotation only; no good/poor performance threshold is implied and n=1 averages are explicitly called anecdotal in the caption).
4. **Passenger Waiting-Time Distribution** — genuine histogram from individual per-journey total waiting observations; spec bins `0–2 / >2–5 / >5–8 / >8–12 / >12 min`, each labelled `count · %`; bins sum to the eligible completed population.
5. **Bus & Bus-Line Performance** (L5) — boardings-by-line and boardings-by-bus horizontal bar charts with count axes; zero-boarding buses in evidence are shown with `0` and a factual note (not classified as a defect). Passenger-seconds shown in the detail rows with its definition (Σ ride durations, seconds); **no utilization % anywhere**.
6. **Passenger Journey Duration** histogram (x = minutes, y = completed journeys) from individual journey observations, with mean component line (waiting / in-vehicle / walking where separable) so journey ≠ waiting ≠ in-vehicle is explicit.
7. **System dynamics (secondary)** — Waiting & Onboard over time (captured series or personinfo reconstruction, source-captioned, legend/gridlines/axes) and Vehicles-in-Network; then the compact **Traffic Flow** reconciliation (only when the record's counters verify `inserted = arrived + cars + buses`).
8. Findings → KPI groups as compact rows (Safety + Technical Overheads collapsed) → provenance footer → export. Exact-run post-stop navigation and Back behaviour unchanged.

**Level adaptation.** L1–L3 use the same hero/charts from captured `passenger_service` payloads (per-stop chart has 2 stops there). L4 shows a timetable hero (completed/departed trips, avg signal wait, min layover, layovers), a **Not simulated** passenger banner, no passenger charts, and its captured per-trip signal-wait chart when extras exist. Unsupported sections are omitted with a one-line honest note, never empty panels or fabricated series.

## 2. Data binding & integrity

- All values bind to the selected run via `build_run_view`/`passenger_service` (W contract): L5 from the run's own `personinfo.xml`+demand artefacts; L1–L3 from payloads captured at engine completion, falling back (clearly sourced in code) to persisted record averages when no payload exists. Fallback p95-waiting remains Unavailable for historical L1–L3 (never estimated), and per-stop/distribution/histogram sections are omitted for such records.
- Genuine zeros preserved; unavailable stays `Unavailable`; incomplete journeys excluded from completed-only statistics with denominators (`n=`) displayed everywhere; per-stop `n` always displayed.
- No audit example values are hardcoded; screenshots below are computed live from the selected records.

## 3. Screenshot verification (1326×663, temp-isolated stores)

- **L5 first viewport** (`p261x_l5_top.png`, your pid-26740-class run: 2036/7200 s, cohort 61/61): header/status, hero (**6.3 min** avg wait prominently, 61/61, 9.4 min journey, 12.0 min p95), accounting line, and the by-stop chart with 11 bars visible incl. values/n/low-sample flags.
- **By-stop close-up** (`p261x_f1.png`): all 22 stops, worst BS21 11.7 min (n=1, low sample) → best BS11 0.6 min (n=1); axis in minutes.
- **Waiting distribution** (`p261x_f1.png` lower): bins 11·18.0% / 14·23.0% / 13·21.3% / 20·32.8% / 3·4.9% = **61**.
- **Bus performance** (`p261x_f3.png`): lines B1 26 / B2 18 / B3 17; buses B1_1 21, B2_1 18, B3_1 16, B1_2 5, B3_2 1, **B2_2 0** with evidence note; passenger-seconds rows beneath.
- **Journey duration** (`p261x_f5.png`): 8-bin histogram (counts sum 61), component means waiting 6.3 · in-vehicle 2.6 · walking 0.5 min; dynamics chart begins below.
- **L1 auto-open** (`p261x_l1_top.png`, real horizon-tick completion): hero 8.6 min / 36–46 (derived 78.3%) / 38.0 min / 18.2 min p95; stop chart ST20 9.8 min (n=11), ST01 8.0 min (n=25); distribution entering viewport.
- **L4 genuine** (`p261x_l4_top.png`): timetable hero, Not-simulated banner, no passenger charts, honest missing-chart note for the historical record.

## 4. Tests executed

New coverage (`tests/test_run_results.py`, +7): L1–L3 minutes→seconds conversion with known waits (600/1200 s, excluded incomplete); L5 observation exposure; waiting-histogram bin boundaries (edge values fall in the lower bin; counts/pcts sum checked); journey-histogram population sum; hero fallback to persisted averages (7.5 min → 450 s) with p95 correctly unavailable; rendered-text tests (hero labels, all section headings, Safety Diagnostics collapsed toggle, Outcomes panel absent); L4 Not-simulated rendering with no passenger chart. Focused suites 71 passed.
**Full suite ×2: 292 passed in 19.55s and 19.60s** (285 + 7 new), exit 0.

## 5. Contract corrections made during X verification (transparency)

1. **Units bug found:** the W-draft L1–L3 capture subtracted engine times stored in **minutes** but labelled results as seconds. Fixed in `compute_l13_passenger_service` (×60 to true seconds; `time_unit` marker added). Verified: **zero** production records carried the mislabelled payload (read-only check), so no historical record is affected; the X L1 screenshot hero (8.6 min) matches the persisted `avg_waiting_time_min` semantics.
2. **Observations added:** histograms require individual durations, which the W aggregates lacked. Both payloads now also expose `waiting_observations_s`/`journey_observations_s` (eligible completed only) — same sources/populations, no calculation changed. Historical L1–L3 records without payloads simply omit distribution sections.
3. Two rendering defects found by screenshot: a pack/grid conflict in the hero supporting strip (fixed) and long mono lines overflowing at 1250 px wrap (fixed to the detail width). All canvases draw synchronously at creation plus on `<Configure>` (resize-safe).

## 6. Preservation evidence

- Changed files: `platform_shell/pages.py` (presentation), `platform_shell/run_results.py` (unit/observation contract corrections only), `tests/test_run_results.py`. Engines, tracker, demand, worker, routes/stops/signals/geometry, RunStore schema/records, baselines, Live Monitor, navigation lifecycle, Comparison: untouched.
- **E3/E4-J:** `net_match=True, stops_match=True`. **DB:** 63 rows, integrity `ok` (read-only count; all tests/screenshots used tmp-isolated stores; L5/L4 evidence records were copied read-only, prod rows never modified). No SUMO process afterwards.
- Known limitations for your UAT: historical L1–L3 records pre-dating capture show hero averages from persisted metrics but no per-stop/distribution charts (honest omission); L5 artefact sections require the run directory to survive; the by-stop chart for 22 stops extends below the first viewport by design (title + worst stops visible first, full chart one scroll away — chart is not shrunk to force-fit).

**Final status: IMPLEMENTATION PASS — HUMAN VISUAL UAT PENDING.** P2.6.2/P2.6.3 not started.
