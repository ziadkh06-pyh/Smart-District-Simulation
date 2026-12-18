# P2.6.1 — Run Results Dashboard Implementation Report

**Verdict: PASS.** The Run Results page (P2.6.0 Page A) is implemented inside the existing shell from persisted `RunStore` records only, with classification, honest metric-status handling, rule-based findings, aggregate-only Tk-native charts, and record-faithful export. Full suite: **265 passed, 0 failed** (two consecutive complete runs). Scenario Comparison, unified-navigation architecture, and active-simulation lifecycle were **not** changed. No SUMO/TraCI launch, no new simulation, no database/schema/record modifications.

## 1. Pre-implementation audit (current store, re-queried)

Read-only re-query at implementation start: **49 records** — straight 4 / l_shaped 3 / t_junction 1 (all `completed`, all S0, seed 142); x_junction 9 (**3 genuine** deterministic `stopped` + **6 mount-pollution** `completed` in 0.03–0.14 s); level5 32 (31 stopped, 1 failed, **0 completed**); running rows 0; integrity `ok`. `RunStore.list_runs/get_run` already provide the needed read APIs — no schema change required or made. Existing `analytics_viz` builders were inspected (`build_legacy_kpi_cards`/`build_level4_kpi_cards` shapes match persisted keys; `charts.py` requires matplotlib figures — P2.6.0 decision R-4 adopted Tk-native bars instead); `integration/export_results.py` requires a live `SimulationOutput` (not persisted), so record export is implemented from the record itself (§5). The placeholder page (`AnalyticsDashboardPage`, “NO RUN STORE CONNECTED”) was replaced in place; internal page id `analytics` retained.

## 2. Exact files changed

| File | Change |
|---|---|
| `platform_shell/run_results.py` *(new)* | Pure view-model: `classify_record` (genuine vs artefact vs status), `build_run_view` (summary, KPI groups, findings, aggregate chart data), `scenario_label`, `export_record_json`, `export_metrics_csv` |
| `platform_shell/pages.py` | `AnalyticsDashboardPage` rebuilt as Run Results: level filter, run list, summary header, findings, KPI card grids, Tk-native aggregate bar chart, JSON/CSV export buttons, honest empty/error states; `on_show` refresh. Scenario Comparison + Reports pages untouched |
| `platform_shell/shell.py` | Nav **label only**: “Analytics Dashboard” → “Run Results” (page id, structure, lifecycle unchanged) |
| `tests/test_run_results.py` *(new, 11 tests)* | tmp-isolated seeded records covering all §6 cases |
| `tests/test_platform_shell.py` | Home-honesty expectations updated to the real page (Historical Runs + empty state on isolated tmp store) |

## 3. Classification rules & evidence

Classification is by authoritative record fields only:
- **Level 4 artefact:** `level_id == "x_junction"` and `run_configuration.model != "deterministic_timetable"` ⇒ `artifact_excluded` (the 6 mount-pollution records; excluded from KPI groups/charts, labelled in the list and detail, **never deleted or altered**).
- **Genuine L4:** `model == "deterministic_timetable"` (+ playback provenance) ⇒ timetable KPIs; passenger rows rendered `Not simulated`.
- **Status:** `completed → valid_completed`; `stopped → partial_stopped` (metrics shown with per-metric `invalid_incomplete` notes, never labelled successful); `failed → failed`; `running → running`. Per-card honesty comes from the record's own `metric_status`; missing keys ⇒ `Unavailable` with reason; genuine `0` ⇒ displayed `0` with state `available` (tested).

## 4. KPI mapping by level (persisted sources only)

- **L1–3:** 17 persisted KPIs grouped Passenger Outcomes / Waiting & Journey Time / Operations (bus-delay card labelled by its P2.5.25 name “Average Added Travel Time per Segment”); signal-delay/dwell shown as explicit `Unavailable — not stored in run records` rows (they exist only in-session — not fabricated).
- **L4 genuine:** Timetable Operations + Fleet at End + per-route headway averages (from nested `route_headways`) + Passenger Demand group showing `Not simulated` for waiting/journey/completed.
- **L5:** Traffic / Safety / Passenger Peaks / Technical Overheads from the 15 persisted metrics, plus Passenger Accounting from `metadata.passenger_summary` (departed/completed/failed/still-*/reconciliation; completed averages `Unavailable` when any completed passenger lacks verified values, per tracker semantics). Stopped runs (all 31 current L5 records) display under the partial-snapshot warning; a completed L5 record (none in production today) renders as valid — covered by synthetic tmp-store test.
- **Findings (rule-based, traceable):** stopped/failed warnings; unavailable-count note; L1–3 added-travel-time, headway-CV (>0.35), not-completed-at-cutoff counts; L4 signal-wait/layover (<10 min) notes + not-simulated statement; L5 failed>0, non-reconciled, demand-exhausted, and collision-with-exposure notes. No scores, no invented conclusions.
- **Charts:** Tk-native horizontal bars over ≤6 already-persisted aggregate metric values (no time-series field exists in the view-model by construction; tested).

## 5. Export behaviour

`Export record (JSON)` writes the persisted `RunRecord` verbatim (values + statuses preserved). `Export metrics (CSV)` writes flattened KPI rows (key, label, value, unit, state, note) directly from the view-model — unavailable/not-simulated rows carry empty values with their state, never invented numbers. Export acts only on the explicit selected run. No schema change; nothing is recomputed with different semantics.

## 6. Tests executed (exact results)

- New `tests/test_run_results.py`: **11 passed** — valid completed selection + genuine-zero preservation; missing→Unavailable; stopped/failed classification; L4 artefact exclusion + genuine `Not simulated`; L5 completed accounting; L5 incomplete handling (partial states, unavailable avg-wait); findings traceability (exact metric numbers in text); no-time-series + chart-values-subset-of-persisted; JSON/CSV round-trip fidelity; empty-store page state; record immutability through view building.
- Focused regression sets: platform/L5/analytics suites green within the full runs below.
- **Full suite ×2:** **265 passed in 16.38s**, then **265 passed in 16.27s** (254 baseline + 11 new), exit 0. (One intermediate run surfaced the expected placeholder-text assertion in the home-honesty test; updated to the new honest empty state — not weakened.)
- **Visual:** same-size (1326×663) screenshots from a temp-seeded store show the page rendering correctly (list, summary, findings, KPI cards); two label-truncation defects found in screenshots were fixed (list width/suffix, duplicate stopped-reason strip).

## 7. Protected boundaries & confirmations

- No changes to SimPy engine/model semantics, L4 timetable logic, SUMO network/routes/stops/signals, passenger tracker/demand generation, Live Monitor calculations/layout, E3/E4-J baselines (**hashes re-verified after implementation: net_match=True, stops_match=True**), RunStore schema, historical records, Scenario Comparison placeholder, or navigation architecture/lifecycle (label text only).
- **Database:** 49 rows before and after (read-only count), integrity `ok`; all test/screenshot stores were isolated tmp paths; no record was deleted, repaired, or altered — artefacts are classified in UI only.
- **No SUMO/TraCI launch and no new simulation** in this phase (screenshot session mounted pages only, temp store, Start never pressed; no `sumo` process afterwards).
- Live Monitor and its passenger tests remain green within the unchanged suite totals.

## 8. Known limitations & manual UAT instructions

Limitations: (1) L5 has no completed production run, so its Results view currently shows partial snapshots by design; (2) L1–3 breakdown metrics (signal delay/dwell) and all time-series are unavailable from records and shown as such; (3) L4 genuine runs are all stopped-snapshots until a user lets playback reach the horizon; (4) chart is aggregate bars only (no trend data exists to chart honestly).

UAT (manual, ~5 minutes): launch `python run_platform.py` → **Run Results** (nav). Verify: the list shows all 49 records with artefacts labelled; select a Level 1 completed run (17 KPIs, zeros preserved); select a genuine Level 4 run (Passenger Demand = “Not simulated”; an artefact row shows the exclusion notice and no KPIs); select a Level 5 stopped run (partial warnings, Passenger Accounting from its summary); filter by level; export JSON + CSV for one run and confirm values match the screen; confirm Live Simulation still launches/plays normally afterwards. No user acceptance is claimed by this report; awaiting manual review. **P2.6.2/P2.6.3 not started.**
