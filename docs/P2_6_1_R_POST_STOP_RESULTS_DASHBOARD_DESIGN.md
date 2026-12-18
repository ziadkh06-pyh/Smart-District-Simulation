# P2.6.1-R — Post-Stop Results Dashboard Redesign (Read-Only Design)

**Status: DESIGN READY FOR HUMAN APPROVAL — NOT IMPLEMENTED.** No source, UI, configuration, database, schema, records, engines, trackers, workers, routes, stops, signals, geometry, demand, or baselines were modified; SUMO/TraCI was not launched and no simulation was started for this design (one pre-existing live run's artefacts from P2.5.30 were inspected read-only as evidence). The existing Live Monitoring experience is untouched by this document and must remain so.

## 1. Current workflow and root cause of the mismatch

Today the flow is: Live Simulation → user presses **← Levels** (or navigates away) → session is cleaned up → user *manually* opens the **Run Results** page → a historical-list picker shows every past run → user hunts for the run they just finished. P2.6.1 built exactly that record-browser. It answers “show me saved runs”, not the intended workflow “*show me the results of the run I just stopped*”.

Root causes, verified in source:
1. **No completion→navigation wiring exists.** Nothing connects a finished run to the Results page: `shell.navigate()` is only invoked by nav buttons/Home; `AnalyticsDashboardPage` has no `show_run(run_id)` entry point (it always reloads the full list in `on_show`).
2. **Run IDs are consumed internally and discarded.** L1–3: `UrbanRunPersistence._finish` pops `_active_runs[run_id]` (no last-finished id retained). L4: `complete_level4` clears `_level4_run_id` (`urban_run_persistence.py:177-183`). L5: `_finish_level5` clears `_active_run` (`level5_adapter.py:1277-1280`). The navigation layer cannot learn which run just finished.
3. **“Stop” means three different things** (see §2), and for L1–3 playback there is no finish event at all (the tick silently loops).
4. **Leaving the live page destroys the session.** `SimulationCenterPage.on_hide → _leave_active_level` cleans up the app/adapter (`pages.py:450-451,700ff`). Any in-memory extras (time-series, trip records) would be lost at the moment of navigation unless captured *before* the transition — the redesign must order capture → navigate explicitly.

## 2. Stop and natural-completion lifecycle per level (verified)

| Level | “Stop” press today | Natural completion today | Record creation/finalisation | Run ID availability to navigation |
|---|---|---|---|---|
| **L1–3** | No stop-finalise exists. Bottom button is **Reset to start** (`_restart`, `urban_app.py:935`): pauses + rewinds playback only; record already `completed` since engine ran at mount/rerun (`complete_engine_run`, before any playback) | Playback `_tick` (`urban_app.py:989-1002`): at horizon it silently wraps to t=0 and loops forever — **no finish event, no pause-at-end** | Created at engine start; **completed at engine end** (pre-playback) via `_run_engine_with_lifecycle` → `complete_engine_run` | ID exists only transiently in `_active_runs` (popped at finish). **Not exposed** |
| **L4** | Reset to start: playback only; the playback record stays `running` until horizon or workspace close (`stop_open_runs` finalises as stopped then) | `_tick` wrap calls `complete_level4(app)` **once** (`urban_app.py:994-996`) → record `completed` with horizon metrics, then playback continues looping without a new record | Created at first Play (`start_level4`, `urban_run_persistence.py:155-175`); completed at horizon (`:177-183`); stopped at workspace close (`:185-204`, metrics snapshot at current t) | `_level4_run_id` held while running, cleared at completion — **not exposed after** |
| **L5** | **Stop** button → async supervised shutdown → `_watch_shutdown` → `_finish_level5("stopped")` (`level5_adapter.py:1171ff,1264-1265,1273ff`) | Worker finishes → snapshot `finished` → `_sync` detects “completed” → `_finish_level5("completed")` (`:917-918`); errors → `failed` (`:919-920`) | Created at Start (adapter `start()`, before SUMO confirms); finalised exactly once at the `_finish_level5` choke point with immutable context snapshot (safe across UI teardown) | `_active_run.run_id` held while running, cleared in `_finish_level5` — **not exposed after** |

Common pattern worth preserving: L5's single `_finish_level5` choke point and L4's `complete_level4/stop_open_runs` are exactly where a finish callback belongs; L1–3 need a new finish signal at first horizon reach.

## 3. Exact available metrics & sources per level (at the stop moment)

| Level | From the RunRecord (persisted, survives everything) | In-session at finish (captured-then-lost unless taken before navigation) | On-disk artefacts (survive, referenced by record metadata) |
|---|---|---|---|
| L1–3 | 17 KPIs + config (seed/duration/fleet/demand) — P2.6.1 groups | `SimulationOutput.positions` (0.5-min snapshots × buses), `queues` (per stop×time — real waiting time-series), passenger records (alighting times → cumulative completions), segment traversals; breakdown (signal delay/dwell) computed in-session | None by default (`artifact_references` empty) unless user exported during session |
| L4 (genuine) | 12 timetable metrics + nested `route_headways` | `trip_records` (per-trip dep/signal-wait/arrival/layover — chartable), `summary_metrics(t)` at any t | None (level4_export exists as a library, writes only when invoked) |
| L5 | 15 metrics (status-tagged) + `passenger_summary` + peaks/overheads | Final snapshot (waiting/onboard/completed at stop), step-duration series in worker (bounded list) | **Run directory files**: `summary.xml` (per-second aggregates — verified 1500 steps in P2.5.30 run), `tripinfo.xml` (93 vehicles), `personinfo.xml` (55 journeys), `stopinfo.xml`, detector outputs, `collisions.xml` — all survive worker shutdown |
| Live Monitor | — | **Unchanged by this design** (its values remain the on-screen source during the run) | — |

Unavailable everywhere (must be labelled, never fabricated): L1–3 signal/dwell breakdowns *in records* (in-session computable), L5 per-line passenger splits (prefix-derived, unreliable), hard-braking/emergency metrics (no source anywhere), any time-series for runs whose session already closed.

## 4. Proposed dashboard (full-size, post-stop, exact-run)

**Entry contract:** `AnalyticsDashboardPage.show_run(run_id, captured_extras=None)` — opens that exact record (via `RunStore.get_run`), no picker shown initially. The existing picker/list moves into a collapsed **“Browse historical runs”** disclosure at the page foot (demoted, not deleted; records untouched). Header breadcrumb/nav unchanged (`analytics` page id kept).

**Layout (scrollable `WorkspacePage`, Dark Graphite tokens, no new framework):**
1. **Header band:** canonical level name · scenario display name · status pill (Completed / Stopped — incomplete / Failed) · seed · sim duration reached vs configured · wall duration · “Back to Live Simulation” button (returns to the still-mounted live page when the session is alive; to Simulation Center catalog after cleanup — see §5 ordering).
2. **Hero KPI row (4–6 big cards, level-specific primaries):** L1–3: avg wait, avg journey, completed, load factor. L4: completed trips, avg signal wait, min layover, headway avg. L5: completed passengers, peak waiting, sim time reached, collisions (with exposure note).
3. **Charts row (Tk-native canvas bars/lines, aggregate or genuinely captured series only):** aggregate KPI bars (existing P2.6.1 chart, restyled larger); *captured-at-finish* panels when available — L1–3 waiting-queue-over-time line (from `queues`, downsampled ≤720 pts), L4 per-trip signal-wait bars (from `trip_records`), L5 waiting/onboard-over-time polyline **only if** captured during the run by the finish-time snapshot series the adapter already polls (bounded ring, see §6) — otherwise L5 charts come from run-dir artefacts: personinfo journey-duration/waiting histograms (parser exists: `parse_personinfo_xml`) and summary.xml vehicle-count-over-time. Each chart caption states its source (“from run record” / “captured at finish” / “from run artefacts”).
4. **Detail sections:** reuse P2.6.1 KPI groups verbatim (provenance/status honesty identical), plus L4 “Passenger Demand — Not simulated” banner retained; L5 Passenger Accounting unchanged.
5. **Findings:** P2.6.1 rules unchanged + finish-specific notes (e.g. L5 demand-exhaustion, L4 stopped-at-reset snapshot labelling).
6. **Data availability footer:** per-metric source tags; metrics not in the record show `Unavailable — not stored in run records` (existing behaviour preserved).

## 5. Exact navigation behaviour after Stop / completion (proposed)

**Plumbing (implementation phase):** `UrbanRunPersistence.last_finished_run_id` (set in `_finish`) + `on_run_finished(run_id, classification)` callback; adapter `last_finished_run_id` (set in `_finish_level5` from the immutable context) + same callback; `SimulationCenterPage` wires both to `shell.open_results_for(run_id)`: capture extras → `navigate("analytics")` → `page.show_run(run_id)`. Suppressed when finalisation is caused by workspace close/back-navigation (app is leaving anyway).

**Per-level triggers:**
- **L5 Stop:** confirmation copy “Finalising run…”; on `_finish_level5("stopped")` completion (async shutdown verified, ~seconds) → auto-open Results for that ID. **Natural completion:** same path via `_finish_level5("completed")`. **Failed:** stay on Live page with error (Results reachable manually; no auto-open).
- **L1–3:** engine already completed at mount — the finish moment is **first playback horizon reach**: pause at end (replace silent loop-wrap on first reach; subsequent plays still loop after leaving+returning is a behaviour decision, D-2) → capture session extras → auto-open Results for the already-completed record ID. **Reset to start does not auto-open** (user is inspecting/replaying); a `View results` button appears on the live page once playback has reached the end or the record exists (it always exists post-mount) — decision D-1.
- **L4:** horizon reach (`complete_level4`) → pause at end + auto-open with captured `trip_records` summary. **Reset press while a playback record is running:** proposed semantics — finalise as `stopped` (snapshot metrics at current t, mirroring `stop_open_runs`) then auto-open Results (decision D-3; today Reset silently leaves the record running).

**Ordering guarantee:** capture-before-navigate is mandatory because `navigate → on_hide → _leave_active_level` destroys the session. The finish callbacks fire *before* any navigation is requested (they originate inside the live page), so: capture extras (bounded, in-memory dict) → then navigate. Core KPIs always load from the record by ID, so even if extras capture is skipped/failed the page is correct.

## 6. Data-persistence requirements

- **No schema change required for v1:** exact-run display needs only `get_run(run_id)` (exists). L5 artefact charts read files already referenced by `metadata.run_directory`.
- **Optional capture (in-memory only):** L1–3 queue series + passenger alighting curve (from the live `SimulationOutput`, already in memory — downsampled copies), L4 trip-record table, L5 snapshot series ring (adapter already receives every snapshot via traces; storing a bounded every-change series ≤ ~2000 points is trivial). These die with the app session and are labelled “captured at finish” — honest provenance, no persistence claims.
- **Explicitly deferred (decision D-4):** persisting series/artefact references into `artifact_references` for restart-surviving charts. Recommend deferring; v1 charts from records + run-dir artefacts (L5) + finish-capture (L1–4) cover the workflow without schema risk.

## 7. Minimal implementation phases & risks

1. **Phase A — plumbing:** `last_finished_run_id` + finish callbacks (persistence observer, L5 adapter), `show_run(run_id)` on Results page, capture-before-navigate ordering, suppression on workspace-close. *Risk:* callback loops (Results `on_show` refresh must not re-trigger navigation) — mitigated by explicit `show_run` bypassing list-refresh selection.
2. **Phase B — dashboard redesign:** header band, hero KPIs, demoted history disclosure, findings carry-over, restyled aggregate chart. *Risk:* layout regressions at minimum window — screenshot gate at 1326×663 + minimum size.
3. **Phase C — captured/artefact charts:** L1–3 queue series, L4 trip bars, L5 personinfo/summary artefact parsing. *Risk:* parser cost on large artefacts (personinfo is small; summary.xml per-second parse is linear — sample/cap rows); label every chart's source.
4. **Phase D — lifecycle semantics:** L1–3 pause-at-first-horizon (D-2), L4 reset-finalises-stopped (D-3). *Risk:* user-visible playback change; needs explicit approval below.
Each phase: focused tests (tmp stores, synthetic records, finish-callback unit tests with fake observers — no SUMO), full suite, screenshots. Live Monitor untouched throughout; Comparison page untouched.

## 8. Acceptance criteria (future implementation; none claimed now)

1. Stopping an L5 run (or natural completion) opens Results on *that* run ID with no picker interaction; same for L4 horizon/reset-finalise and L1–3 first-horizon finish (per D-1…D-3 decisions).
2. Dashboard values match the persisted record exactly (spot-checked fields), stopped runs never labelled completed, L4 shows no passenger metrics, genuine zeros preserved.
3. Every chart's data traces to record aggregates, finish-captured session series, or run-dir artefacts — captions state which; no manufactured series.
4. Historical records remain listed (collapsed), unmodified; DB count unchanged by viewing; artefacts still excluded from KPIs.
5. Back navigation returns to the live page/session when alive; app close from Results finalises nothing incorrectly; full suite green; screenshots at normal + minimum window show no clipping.

## 9. Decisions requiring human approval

- **D-1** L1–3 trigger: auto-open at first horizon reach (recommended) vs manual `View results` button only.
- **D-2** L1–3 playback at horizon: pause-at-end on first reach (recommended) vs keep silent loop + button-only results access.
- **D-3** L4 Reset while recording: finalise-as-stopped + open results (recommended, mirrors L5 Stop) vs keep today's silent non-finalising reset.
- **D-4** Persist captured series/artefact references for restart-surviving charts (defer recommended) vs in-memory-only v1.
- **D-5** L5 auto-open timing: immediately on Stop press with “Finalising…” state (recommended) vs only after shutdown verified (current proposal: after `_finish_level5`, i.e. verified).

**Confirmation:** read-only design only — no code, UI, configuration, database, schema, record, engine, tracker, worker, route, stop, signal, geometry, demand, or baseline changes; SUMO/TraCI not launched and no simulation started; Live Monitoring experience untouched; canonical repository untouched. **Final status: DESIGN READY FOR HUMAN APPROVAL — NOT IMPLEMENTED.** Stopping here; no implementation without explicit approval.
