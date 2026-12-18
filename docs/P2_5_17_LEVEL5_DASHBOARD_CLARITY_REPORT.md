# P2.5.17 — Level 5 Dashboard Clarity, Accuracy & Audit Remediation Report

**Status: PASS WITH FINDINGS** — the Level 5 dashboard correction is implemented and verified by executed tests; documented findings remain ( §6). The project is **not** declared complete by this task.
**Constraints honoured:** work only in `D:\unified_urban_simulation_ui_b`; canonical repo untouched; **SUMO/TraCI not launched** (verified: no `sumo` process after all test runs); no engine/demand/route/geometry changes; no packages installed; Tkinter architecture preserved; no Git claims (no Git metadata in working copy).

## 1. Root-cause report — every displayed value traced to source

| Displayed item (screenshot) | Source traced | Verdict |
|---|---|---|
| `RUNNING` badge | Worker snapshot `status_text="Running"` → viewer `status_var` → adapter `_sync` maps contains-“running” → `RUNNING` (`level5_adapter.py:844-845`) | Genuine engine state. Paused/completed/error/stopped map likewise. |
| Scenario subtitle `S3 — Peak Traffic Input` (screenshot “53” is the S3 glyph) | `scenario_display_label(app.scenario_var)` (`level5_adapter.py:832`), labels in `level5_terminology.py` | Correct; updated on scenario change via trace. |
| Simulation Time `70.0 s` | Viewer `stat_time_var = f"{snap.sim_time_s:.1f} s"` per applied snapshot (external var bound to tile) | Genuine SUMO clock. |
| Total Waiting 4 / Total Onboard 2 | `PassengerTracker` snapshot → adapter `_sync_passenger_panel` renders total **only if** per-stop/per-bus map sums equal the aggregate and no observation error; else `—` | Authoritative tracker values, display-gated. |
| `Counts reconciled` badge | Tracker `reconciliation_complete`: all channels present that step, zero inconsistencies, conservation equality holds | Supported within tracker semantics **with one caveat**: walking count is derived as residual `active−waiting−onboard` (worker supplies no explicit walking IDs), so equality is partly algebraic. Tooltip discloses this. Not a backend fabrication. |
| Buses in Network 2 | `snap.active_buses` = count of `is_bus` vehicles in `vehicle.getIDList()` loop (vType `smart_bus`/“bus” or `B1_/B2_/B3_` prefix), `sumo_live_worker.extract_live_snapshot` | Real active SUMO vehicles at that step (t=70: B1_1 + B2_1 have departed). |
| Bus-line speed `0.0 m/s` | Worker `bus_line_status[line]=(count, round(mean(current speeds),2))` → viewer `"cnt \| X.X m/s"` → adapter parse | **Legitimate instantaneous mean**, not a defect in arithmetic: 0.0 occurs when the line's active bus(es) are stopped (stop/signal) at that step. The defect was the *label* “avg speed”, implying a journey average. |
| B3 next-departure text | `_load_bus_schedule()` parses `depart` attributes of `bus_routes_e4j_p0.rou.xml`: B1 (0, 450), B2 (0, 480), B3 (456, 936) | Value correct; *format* defective (below). |
| Bus Line Operations “duplicated / overlapping” impression | One `StringVar` per line (`b1/b2/b3`), set once per sync (`set_value` no-ops when unchanged) — **no duplicated data**. Root causes are presentational: (a) verbose strings up to ~55 chars (“No active buses · next departure at 456 simulation seconds”, “Not yet active · 2 scheduled buses”) in a 320 px dashboard row whose value `Label` had **no `wraplength`** — Tk requests oversized width, the scroll-canvas clips it, text visually overflows/collides; (b) misleading words (“avg speed”, “0 (at stop)”); (c) inconsistent sentence formats per state. | Presentation defect, not backend defect. |

Additional defect found during trace: the fallback branch displayed `"0 (at stop) · —"` whenever a line had no active bus and no future-first-departure case matched — an **unverified vehicle state presented as fact** (its own code comment admitted this). Removed.

## 2. Modified files (exact list) and reasons

| File | Change | Reason |
|---|---|---|
| `platform_shell/level5_adapter.py` (`_sync`, bus-row block) | Active line → `"{cnt} active · {speed}"` or `"{cnt} active · —"`; inactive line → `"Next departure {int} s"` for the first scheduled departure ≥ current sim time (or first departure pre-start), else `"—"`. Removed now-unused `is_idle` local. | One clean, short, source-backed format per state; consistent spacing; no invented “at stop”; no unavailable-as-`0`. |
| `platform_shell/live_dashboard.py` (`_row`) | Value label gains `wraplength=168, justify="right"` | Any future long value wraps inside the row instead of clipping/overlapping in the fixed-width scroll dashboard. Other modes' short values unaffected. |
| `tests/test_platform_shell.py` (test maintenance only) | Updated bus-row expectations; replaced stale assertions for vars removed by the earlier totals-only redesign (`signal_status`, `active_cars`, `stopped_vehicles`, `car_speed`, `bus_speed`) with absence assertions | Those rows no longer exist by design (see `test_level5_dashboard_presentation` removed-list); the stale `KeyError`s prevented the test from ever reaching the bus-row assertions. This matches prior audit finding F-01 (stale assertions) — test-only change, no app behaviour snuck in. |

No other files modified. No passenger-card, tracker, worker, viewer, engine, or demand changes.

## 3. Before / after behaviour

| State | Before | After |
|---|---|---|
| Idle, B1 (departures 0, 450) | `Not yet active · 2 scheduled buses` | `Next departure 0 s` |
| Idle, B3 (456, 936) | `Not yet active · 2 scheduled buses` | `Next departure 456 s` |
| Running t=42, B1 active @8.1 m/s | `1 in service · avg speed 8.1 m/s` | `1 active · 8.1 m/s` |
| Running t=42, B2 none active, next 480 | `0 (at stop) · —` (invented state) | `Next departure 480 s` |
| Running, B3 none active | `No active buses · next departure at 456 simulation seconds` (clipped) | `Next departure 456 s` |
| Active but speed unavailable | `1 in service · average speed unavailable` | `1 active · —` |
| No future departure exists | invented `(at stop)` text | `—` |

Passenger section unchanged: exactly two persistent cards (Total Waiting / Total Onboard), `—` when unavailable, valid `0` shown as `0`, OFF → badge “Passenger demand off”.

## 4. Test results (executed, exact counts)

Focused Level 5 set — `test_zz_level5_embeds_..._without_sumo` + `test_level5_dashboard_presentation` + `test_level5_stable_passenger_rows` + `test_level5_passenger_tracker` + `test_level5_passenger_worker_integration` + `test_level5_real_person_visuals` + `test_level5_terminology`:

- **43 passed, 0 failed** (1.89 s). Covers: totals gating + valid zero + unavailable `—` + passenger OFF, B1/B2/B3 aggregation & new formats, no duplicated rows, RUNNING state from mocked snapshot, mount-without-SUMO (Popen patched to raise), tracker reconciliation edges, mocked worker observation channels.

Full suite — `python -m pytest tests/ -q`:

- **230 passed, 8 failed** (14.21 s), exit 1. Improvement vs pre-task baseline (229/9): `test_zz_level5...` now passes.
- Remaining 8 failures are **pre-existing, classified in the independent audit, untouched by this change**: 4× `test_visualization_v2` (missing generated fixture `outputs/interactive_runs/run_033/simulation_output.json`), 2× `test_platform_shell` import-isolation (`sys.modules` assertions — proven to pass in a fresh process during the audit), 1× stale L1–4 label expectation, 1× stale L4 metrics-string expectation.

No test was claimed passed without execution. SUMO was not launched by any test (worker tests use fake TraCI connections/mocks).

## 5. Database confirmation — honest discrepancy (no records edited by this task)

I did **not** delete, edit, or clean any records. Read-only counts: **31 rows at audit/task start → 35 rows at end.** Four new `level5 / S3 / stopped` rows appeared during this session with real-run metadata (durations 14–49 s, `sim_time_s` 104–360, 15 metrics, `termination_reason=workspace_closed`; passenger modes OFF×1/ON×3), and the two pre-existing synthetic S1 `running` rows were flipped to `stopped` by orphan recovery (`application_restart`) — the automatic behaviour of any new production `RunStore` init. This pattern is consistent with **interactive desktop app use during the session** (the operator's own S3 run in the screenshot), and inconsistent with the mocked tests (which are tmp-DB-isolated via `tests/conftest.py` and whose Level 5 start-wiring test uses scenario S1). Stored provenance contains only PID/timestamps, so attribution cannot be proven from the DB alone; therefore I **cannot confirm “production database untouched” in absolute terms** — I confirm only that this task issued no DB writes/deletes/edits and that test runs used isolated tmp stores. Integrity check still `ok`.

## 6. Remaining independent-audit findings — prioritized remediation plan (not implemented here)

| Pri | Finding | Root cause (file) | Risk if deferred | Acceptance criteria |
|---|---|---|---|---|
| P1 | Analytics/Comparison/Reports placeholders | `platform_shell/pages.py:742-953` never wired to `RunStore.list_runs` / `analytics_viz` / `compare_to_baseline` | Demo promises unmet; primary nav dead-ends | Pages show real saved runs; comparison only between compatible runs; export produces files; tests for wiring |
| P1 | L1–4 final KPIs hidden in unified UI | `workspace_theme.py:181-189` forgets metrics row | Results invisible; users drop to legacy app | KPI strip/panel visible & bound to `session.metrics`/`level4_metrics`; GUI test asserts visibility |
| P1 | Level 4 fabricated occupancy badges | `level4_network.py:473` hardcodes 28/16; `urban_renderer.py:1540` badges it | Credibility: invented passengers where none simulated | Badges show no occupancy (or `—`); regression test on `state_at` |
| P1 | Suite red (8 failures) | V2 fixture path `test_visualization_v2.py:22`; `sys.modules` isolation `test_platform_shell.py:138`; stale strings (`test_z_...`, `test_level4_metrics_...:1234`) | Launcher aborts; failures stop signalling | Hermetic fixtures; subprocess-isolated import tests; updated assertions; `pytest tests/` green |
| P1 (suspected) | Pedestrian stage query may use stage 0, not current stage | `sumo_live_worker.py:455` `getStage(pid, 0)`; mock encodes same | Riding passengers drawn as pedestrians (unverified live) | One short **authorized** live run: classification matches current stage after fix; mock updated to current-stage semantics |
| P1 | Synthetic+orphan-flipped rows in prod DB (now 35 rows) | `P2_5_16` incident + orphan recovery on each prod init; conftest covers pytest only | Run history citable as evidence is tainted | Owner-directed disposition under change control (this task model must not edit DB); document final row provenance |

Each item is a separate controlled change; none was bundled into this dashboard fix.

## 7. Manual acceptance instructions (for the operator)

1. Check no `sumo.exe` is running (Task Manager). Launch `python run_platform.py`, open **Level 5**.
2. **Idle:** Bus Line Operations should read B1 `Next departure 0 s`, B2 `Next departure 0 s`, B3 `Next departure 456 s`; passenger totals `—`, badge “Passenger demand off”, state `READY`. Confirm SUMO still not running.
3. Press **Start** (passengers OFF): state `RUNNING`, clock advances; B1/B2 become `1 active · X.X m/s` (0.0 is legitimate while dwelling at a stop/signal), B3 stays `Next departure 456 s`; Buses in Network counts up as buses depart. Rows must not clip or overlap at window minimum size.
4. **Pause:** state `PAUSED`, clock frozen. **Resume:** continues.
5. Stop; restart with **Passenger ON**: totals update live, badge reflects tracker state, valid zeros show `0`, unavailable shows `—`. Confirm `sumo.exe` disappears after Stop.
6. Switch to Level 1 and back: no leftover Level 5 process or stale dashboard values.

## 8. Final status

**PASS WITH FINDINGS** — Level 5 dashboard clarity/accuracy correction implemented and verified (43/43 focused, full suite 230 passed with 8 pre-existing unrelated failures). Remaining audit findings (§6) and the database provenance caveat (§5) stay open. This task does not declare the project complete.
