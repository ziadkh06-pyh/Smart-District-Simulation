# P2.6.1-R — Post-Stop Results Dashboard Implementation Report

**Verdict: PASS.** The approved P2.6.1-R design is implemented: Stop (and natural completion) on every level finalises the exact active run, preserves its ID, captures genuine finish data, and automatically opens the full-size Run Results dashboard on that run — no historical picker in the initial experience. Full suite **273 passed, 0 failed** (two consecutive complete runs). No SUMO/TraCI launch, no live simulation, no database/schema/record modifications by this implementation (see §5 provenance note); human desktop UAT remains outstanding and is **not** claimed.

## 1. Stop & natural-completion behaviour per level (implemented)

| Level | Stop press | Natural completion | Results auto-open |
|---|---|---|---|
| **L1–3** | New distinct **Stop** button: pauses playback, then opens Results for the already-completed engine record (`notify_playback_finished` → `last_finished_run_id`). **Reset to start unchanged** (rewind only, never finalises/opens) | First horizon reach in `_tick`: **pauses at end** (no silent loop, D-2), captures extras, opens Results once (`_finish_notified` guard; later replays loop without re-opening until Reset/new run re-arms it) | Exact engine run ID |
| **L4** | New distinct **Stop** button: `finalize_level4_stopped` finalises the playback record as `stopped` with snapshot metrics at current t (`invalid_incomplete`, reason `user_stop`), then opens Results. **Reset unchanged** (D-3) | Horizon reach: `complete_level4` as before, now pauses at end and opens Results for that record | Exact playback run ID |
| **L5** | Existing Stop → async verified shutdown → `_finish_level5("stopped")` → **only then** (D-5) callback opens Results for that run ID | Worker completion → `_sync` → `_finish_level5("completed")` → same callback. Failures do **not** auto-open (stay on Live page with error) | Exact adapter run ID |

Workspace-close suppression (verified by test): finalisation via `stop_open_runs` / adapter `cleanup→_finalize_level5` direct paths never invoke the navigation callback; only the `_finish_level5` choke point and the explicit L4/L1–3 finish paths do.

**Capture-before-navigate:** finish callbacks first capture bounded in-memory extras (L1–3 waiting/completed series downsampled to ≤360 pts from the live `SimulationOutput`; L4 trip records; L5 run-dir path), set the preserve flag so `shell.navigate`'s `on_hide` does **not** destroy the finished session (it stays mounted hidden; Back returns to it paused at the end; cleanup still occurs on next launch/app close), then navigate + `show_run(run_id, extras)`.

## 2. Dashboard (redesigned `AnalyticsDashboardPage`, page id unchanged)

- **Exact-run entry:** `show_run(run_id, extras)` loads that record via `RunStore.get_run`, hides the historical picker (demoted to a **“Browse historical runs”** toggle, records untouched), and renders: Back-to-Live button → header band (canonical level, scenario, honest status, seed, start, wall duration) → config/provenance panel → **hero KPI row** (up to 4 prioritised genuine metrics) → Findings → KPI groups (identical honest semantics as P2.6.1: status-tagged values, `Unavailable` with reasons, genuine zeros preserved, L4 `Not simulated` passenger rows, L4 artefacts excluded with notice) → charts → export actions.
- **Charts (genuine data only, Tk-native):** aggregate bars from persisted metrics (existing); corridor waiting-over-time + cumulative-completed lines from finish-captured session series; L4 per-trip signal-wait bars from captured `trip_records`; L5 artefact charts parsed lazily from the run's own `summary.xml` (vehicles-in-network series) and `personinfo.xml` (completed journey-duration histogram, existing parser) — each captioned with its source. No manufactured series anywhere.
- **Screenshot verification (1326×663, temp store):** real L1 horizon-finish auto-open captured (`current page: analytics` after tick, hero 36 completed / 7.77 min / 38.04 min, findings from persisted metrics); L5 view with P2.5.30 artefacts renders hero accounting values correctly. Two truncation/duplication defects found in first screenshots were fixed (list width, duplicated stopped-reason strip, artefact suffix).

## 3. Exact files changed

| File | Change |
|---|---|
| `platform_shell/urban_run_persistence.py` | `last_finished_run_id` (set in `_finish`), `on_run_finished` callback (invoked only from `complete_level4`, new `finalize_level4_stopped`, and `notify_playback_finished`; never from `stop_open_runs`) |
| `platform_shell/level5_adapter.py` | `last_finished_run_id` set in `_finish_level5`; callback invoked there for completed/stopped only (D-5 verified-shutdown timing preserved) |
| `visualization/urban_app.py` | `_finish_notified` guard (reset in `_restart`/`_apply_simulation_result`); `_tick` pause-at-first-horizon + notify (L1–3) / complete-then-pause (L4), loop only on subsequent reaches; distinct **Stop** button + `_stop_and_view_results` (Reset semantics untouched) |
| `platform_shell/pages.py` | `SimulationCenterPage`: finish-callback wiring for both persistence and adapter, `_handle_run_finished` (capture → preserve → shell callback), `_capture_extras`, preserve-aware `on_hide`; `AnalyticsDashboardPage`: `show_run`, hero row, capture/artefact charts, back button, browse-history disclosure |
| `platform_shell/shell.py` | `_open_results_for_run(run_id, extras)` handler (navigate + `show_run`); constructor wiring. No navigation-structure change |
| `tests/test_post_stop_results.py` *(new, 8 tests)* | Callback semantics (complete/finalize/notify fire; workspace-close suppressed; adapter choke-point vs direct-finalize), L4 tick pause-at-horizon + exact-record completion, capture-extras correctness, exact-run `show_run` + picker hiding |
| `tests/test_platform_shell.py`, `tests/test_run_results.py`, `tests/test_visual_naming_cleanup.py` | Expectations updated only where labels/behaviour intentionally changed in P2.6.1-R (none weakened) |

## 4. Test results (executed)

- New post-stop suite: **8 passed** (callback firing/suppression, L4 tick pause + exact completed record in store, capture series correctness, show_run picker-hidden render).
- Focused regression sets (platform shell, run results, naming cleanup, L5 suites): green within full runs.
- **Full suite ×2: 273 passed in 16.56s, then 273 passed in 16.47s** (265 baseline + 8 new). One pre-existing test needed a defensive `getattr` in product wiring for its bare fake page object (product code now tolerates duck-typed hosts; assertion intent unchanged).
- Visual: L1 auto-open flow exercised end-to-end in the screenshot harness (horizon tick → `current page: analytics`), L5 artefact view rendered from the real P2.5.30 run directory.

## 5. Preservation checks & database provenance

- Engines/model semantics, L4 timetable logic, SUMO network/routes/stops/signals, tracker/demand generation, Live Monitor calculations/layout, E3/E4-J baselines (**hashes re-verified: net_match=True, stops_match=True**), RunStore schema, and Scenario Comparison placeholder: **unchanged**. No schema change (D-4: captured series are in-memory only, labelled as such).
- **Database:** 49 rows at phase start → 53 at end, integrity `ok`. The 4 additions are a single interactive PID (26472, 01:49–01:50Z, four short stopped L5 runs) — consistent with concurrent operator desktop use during this session, **not** this implementation's tests/screenshots (all tmp-isolated stores; standalone test processes would also appear as many distinct PIDs). No historical record was modified/deleted by this phase; viewing/finishing callbacks only *read* records or finalise the live run's own record through the existing store APIs.
- **No SUMO/TraCI launch and no new live simulation** in this phase (screenshot harness used painted frames/horizon tick on the precomputed L1 engine session in a temp store; L5 screenshot used the prior P2.5.30 artefacts). No `sumo` process afterwards.

## 6. Remaining limitations (for manual UAT)

1. L5 auto-open occurs after verified shutdown (seconds after Stop on slow cleanup) — by D-5 design; a “Finalising…” state is the live page's existing status text during that window.
2. Captured series (L1–4) exist only for the just-finished run display; reopening the same record later from history shows aggregate charts only (honestly, per D-4).
3. L1–3 records complete at engine time (mount), so their Results are available before playback finishes via Browse/Stop — Stop during playback opens the completed engine record (status remains `completed`, correctly reflecting engine semantics).
4. Human desktop UAT outstanding: recommended checks are in the session summary accompanying this report; **no user acceptance is claimed**. P2.6.2/P2.6.3 not started.
