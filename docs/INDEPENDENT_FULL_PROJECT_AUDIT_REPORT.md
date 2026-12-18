# Independent Full Project Audit — Unified Urban Simulation

**Audit date:** 2026-12-15
**Auditor role:** Independent Senior Software Architect / Python Performance Engineer / QA Lead / Simulation Systems Engineer / Desktop Application Reviewer
**Mode:** Read-only inspection. No source files modified, no database altered, SUMO/TraCI **not launched** (per instructions), no packages installed.
**Environment:** Windows 11 (build 26300), Python 3.14.7 (`C:\Users\EL11_gazy\AppData\Local\Python\pythoncore-3.14-64\python.exe`), `simpy 4.1.2`, `matplotlib 3.11.1`, `pillow 12.3.0`, `pytest 8.4.2`. SUMO binary present at `C:\Program Files\SUMO\bin\sumo.exe` (`SUMO_HOME` set) but **not executed** during this audit. The `traci` module was importable (the SUMO tools path is inserted by `sumo_live_worker.py`), which is why the mocked Level 5 worker tests could run — importing TraCI is not launching SUMO.

> Every statement below is labelled by evidence type: **verified by execution**, **verified by code inspection**, or **unverified**.

---

## 1. Executive summary

The unified desktop shell (`run_platform.py` → `platform_shell/shell.py`) genuinely embeds five different simulation back-ends in one Tk root: SimPy replay for Levels 1–3, a deterministic timetable model for Level 4, and SUMO/TraCI for Level 5. The three engines are not conflated in code, unavailable data is generally rendered as `—` rather than fabricated zeros, Level 5 passenger totals now follow the required "totals only" presentation, and the SQLite run store is transactional with immutable terminal records. These are real strengths, verified by inspection and by the test suite.

However, the project is **not yet genuinely ready for an unsupervised academic demonstration** without caveats:

1. The shell's **Analytics Dashboard, Scenario Comparison, and Reports & Export pages are explicit placeholders** (disabled widgets, "—" KPIs) even though real computation libraries (`analysis/`, `analytics_viz/`, `integration/export_results.py`) exist unconnected. For Levels 1–4 the full-run metrics strip is computed but **hidden by the unified theme**, so post-simulation results are effectively invisible in the unified UI.
2. **Level 4 bus badges display fabricated occupancy** (`28/80` in transit, `16/80` otherwise) while Level 4 correctly does not simulate passenger demand — a visible contradiction.
3. The test suite is **red out of the box**: 229 passed, **9 failed** (executed this audit). `run_project.ps1` gates launching on a green suite, so that script currently aborts before launching anything — and it launches the legacy app, not the unified platform, anyway.
4. **Live Level 5 SUMO behaviour was not verified in this audit** (SUMO launch was prohibited). Mocks verify the data plumbing, and prior `run_outputs/` artefacts exist in the tree, but a first-hand live run (Start → Pause → Resume → Stop, passenger ON) still needs to be demonstrated by the owner.
5. The production run-store database contains **3 synthetic test records** (documented in `docs/P2_5_16_PASSENGER_TOTALS_ONLY_REPORT.md`), including 2 still marked `running`. They must be dispositioned by the owner before the database is presented as evidence of real runs.

**Overall score: 62/100. Confidence: Medium-High for code behaviour and Levels 1–4; Medium for Level 5 live behaviour (mock-verified only).**

Answer to the final question is in §16.

---

## 2. Architecture assessment

### 2.1 Actual structure (verified by inspection)

```
run_platform.py ──► platform_shell/
                      shell.py            single Tk root, nav rail, page lifecycle
                      pages.py            Home / Simulation Center / 3 placeholder pages
                      level5_adapter.py   embeds SmartDistrict2DViewerApp via EmbeddedViewerHost
                      live_dashboard.py   UnifiedLiveDashboard (corridor / x_junction / level5)
                      run_store.py        SQLite RunStore (outputs/application_runs/)
                      urban_run_persistence.py  L1–4 lifecycle observer
                      workspace_theme.py  restyles legacy urban_app chrome by widget introspection
                      registry.py / contracts.py / design_system.py / network_preview.py
simulation/engine.py        SimPy discrete-event engine (Levels 1–3) + models/ formulas
visualization/
  urban_app.py              UrbanVisualizationApp (precomputed replay + playback tick)
  urban_model.py            interpolators, decorative traffic controllers, scenario inputs
  level4_network.py         Level 4 deterministic timetable/pose model (no passengers)
  urban_renderer.py         Canvas renderer for L1–4
  v2_model.py / top_down_v2.py   parallel V2 stack (legacy, separate entry point)
smart_district_sumo/v5_adaptive_signals/
  v5_2d_viewer/             SmartDistrict2DViewerApp, sumo_live_worker (TraCI thread),
                            sumo_passenger_tracker, sumo_passenger_demand, network profiles
  v5_b1_pilot/sumo_traci_runner.py   supervised SUMO subprocess + verified cleanup
  v5_b0_hardening/ v5_b1_2_j2_prototype/ v5_full_validation/ v5_r14_scurve_j2_variant/  (prototypes)
analysis/ (17-metric computation)  analytics_viz/ (KPI cards/charts, unconnected compile-time libs)
integration/export_results.py     scenarios/runner.py     data/assumption_profile/ (illustrative inputs)
Legacy: run_urban_viz.py, run_visualization_v2.py, run_interactive.py, run_demo.py,
        run_full_demo.py, road_simulator_app.py, run_project.ps1
106 Python files, ≈39,300 lines.
```

### 2.2 Strengths (verified)

- **Engine isolation is real.** Levels 1–3 run `simulation.engine.run_simulation`; Level 4 never touches that engine for its poses (`Level4NetworkSimulation.state_at`); Level 5 runs in a worker thread (`SumoLiveController._worker_main`) publishing immutable snapshots. Switching to Level 4 with a scenario selected returns early (`UrbanVisualizationApp.select_scenario`), and Level 4 controls are disabled in the UI.
- **Single-root shell with lifecycle seams.** `SmartDistrictPlatform.close()` calls `on_hide()` on pages, which cleans up the mounted level and waits up to 15 s for pending Level 5 shutdown threads before destroying the root — verified in `shell.py:386-393`, `pages.py:708-739`, `level5_adapter.py:73-112`.
- **Opening Level 5 does not start SUMO** (verified by inspection + test `test_zz_level5_embeds_..._without_sumo`, which patches `subprocess.Popen` to fail if called during mount; the test's only failure was a stale dashboard assertion, not a SUMO launch). `Level5WorkspaceAdapter.mount()` parses the network and builds the viewer; SUMO starts only from `adapter.start()` → `app.start_simulation()` → `SumoLiveController.start()`.
- **Honest unavailable-data semantics** in the core: `None` ≠ `0` in `PassengerTracker`, `RunStore.metric_states`, `analytics_viz.kpis._format_value`, and the adapter's totals validation.

### 2.3 Architectural weaknesses and practical consequences

| # | Weakness | Evidence | Consequence |
|---|---|---|---|
| A1 | `sys.path` mutation + hardcoded SUMO paths everywhere in the viewer stack | `sumo_live_worker.py:29-37,61`, `sumo_traci_runner.py:14,54-57`, `smart_district_2d_viewer.py:26-29` | App only works on a machine with SUMO at `C:\Program Files\SUMO`; import order fragile; `sys.path` pollution affects the whole process. |
| A2 | Legacy chrome restyled by **widget introspection** (hex-colour matching, `pack_slaves()` index assumptions) | `workspace_theme.py:40-195`, `level5_adapter.py:254-269` | Any change to `urban_app._build_ui` widget order/colours silently breaks the unified look or crashes mounting. High maintenance coupling disguised as decoupling. |
| A3 | **8 root entry points** + parallel V1/V2 visualization stacks | `run_*.py`, `road_simulator_app.py`, `visualization/v2_model.py` duplicates `BusTrackInterpolator` of `urban_model.py` | Users/graders cannot tell which app is canonical; `run_project.ps1` launches the legacy V1 app. Bugs fixed in one stack do not propagate. |
| A4 | Registry metadata inaccurate | `registry.py:66` (`smart_district_2d_viewer.SmartDistrict2DViewerApp` — real import needs dir on `sys.path`) | Misleads maintainers; Details page displays it as "Existing entry point". |
| A5 | Circular-ish imports viewer→platform | `smart_district_2d_viewer.py:32-36` imports `platform_shell.level5_terminology/tooltips` | The supposedly "unmodified" viewer depends on the shell package; the shell depends on the viewer. Neither is independently reusable. |
| A6 | Dead presentation code kept alive by tests | `level5_adapter._format_top_stops/_format_bus_occupancy/_aggregate_onboard_by_line` have **no production callers** (grep-verified) but are asserted in `test_level5_dashboard_presentation.py` | Tests protect code that does nothing; future changes may wire it back accidentally. |
| A7 | New `RunStore()` (with orphan recovery scan) constructed per mount | `pages.py:647`, `level5_adapter.py:191`, `workspace_theme.py:204` | Repeated DB scans; orphan recovery of a *second* app instance's runs can mark a concurrently running instance's records `stopped` (guard only skips own PID — `run_store.py:280`). |

---

## 3. Five-level functional assessment (code-traced; GUI construction exercised by tests)

Common shell behaviour: Home shows **static geometry previews only** (honest notice strip; `StaticNetworkPreview` draws route_data geometry / a cropped PNG — never an engine). Simulation Center cards launch levels; `launch_level` destroys any active app first. Navigating away calls `_leave_active_level()` → app `cleanup()`.

### Levels 1–3 — Straight / Curved / T-Junction (SimPy, precomputed replay)

- **Start/Pause/Resume/Stop-Reset:** real playback controls in `UrbanVisualizationApp` (`_start_or_resume`, `_pause`, `_restart`, timeline scrub). Verified by code + GUI tests (`test_urban_visualization`, `test_interactive_simulator` pass).
- **Important semantics:** the SimPy engine runs **to completion up-front** (at mount, synchronously on the Tk thread, `pages.py:648-652`; 180 min simulated, ~0.03 s measured headless for S0–S5 defaults). "Start" therefore plays back a finished simulation; at t=180 the tick **loops to 0 and keeps playing** (`urban_app.py:959-965`) instead of finishing — the live dashboard can never reach `FINISHED` for L1–3. This is demo-surprising but benign.
- **Re-runs** (scenario change / overrides) correctly use a daemon worker + queue + sequence guard (`_launch_simulation_worker`), with stale-result discarding. Good pattern — but the *initial* mount does not use it (minor, given measured 30 ms engine time).
- **Time/metrics:** clock, timeline, and live dashboard (`state_at`, `queues_at`) are driven by real interpolator state. Full-run metrics are computed (`compute_full_metrics`, 17 metrics) but the metrics label is **hidden by `workspace_theme` in the unified shell** (see F-05).
- **Decorative cars** are visual-only, explicitly badged in the legend ("Car (Visual-Only, Not Simulated)") and excluded from KPIs — acceptable and honestly labelled.
- **Scenario inputs** come from `data/assumption_profile/` (explicitly *illustrative*, pending official values per `TASK_1_STATUS.md`). All six scenarios generate the same 46 passengers (verified headless); scenarios differ in traffic volumes/capacities/signals/dwell, so demand-side claims must not be overstated.

### Level 4 — Four-Way Junction (deterministic timetable, no passengers)

- **Correct core:** 12 stops, routes R1–R3, 6 buses (2/route), 120 s 4-phase signals, signal-wait/headway/layover computed from trip records (`level4_network.py`). Passenger KPIs are `None` in metrics and dashboard footer states "Passenger Demand Not Simulated". Scenario/override controls disabled. ✓
- **Defect:** `state_at()` hardcodes `passenger_count=28 if in_transit else 16` (line 473) and the renderer badges every bus `B01 28/80` etc. (`urban_renderer.py:1540`). **Fabricated occupancy is displayed** while the UI simultaneously claims passengers are not simulated (Finding F-02, P1).
- **Waste:** mounting Level 4 first runs the full SimPy S0 engine and builds queues from its output, then discards it (`pages.py:648` + `urban_app.py:219-231,246`). Harmless but pointless work and a wrong persistence record is created for that throwaway engine run (see §10).
- **Lifecycle:** playback Start creates a run record; reaching the horizon completes it; the tick then loops (same issue as L1–3).

### Level 5 — Smart District SUMO (see §4)

Mount, chrome, dashboard binding, Start/Pause/Resume/Stop wiring, async shutdown, and persistence are code-verified and mock-tested. Live SUMO execution is **unverified by this audit**.

### Cross-level switching / stale state

- `_leave_active_level` detaches dashboard traces, cleans up apps/adapters, destroys the level frame, restores scrolling/topbar — verified. Tk tests mount all levels and navigate away without errors (except the stale assertions in §9).
- L1–4 worker results in flight at switch time are discarded via `_run_seq` invalidation (`urban_app.cleanup`). The engine thread itself is not cancellable (daemon, result dropped) — acceptable.
- One residual stale-state risk: `UrbanRunPersistence` is created fresh per mount; if a previous mount's engine run is still `running` in its `_active_runs`, `cleanup()` finalizes it as `stopped` — intended.

---

## 4. Level 5 deep audit (SUMO + passengers)

### 4.1 Data path traced end-to-end (code-verified)

```
SUMO/TraCI (worker thread, sumo_live_worker._worker_main → run_supervised_sumo)
  → collect_passenger_observation(): simulation.getDeparted/ArrivedPersonIDList,
    person.getIDList, busstop.getPersonIDs x23 stops, vehicle.getPersonNumber /
    getPersonIDList per active bus
  → PassengerTracker.update() → LivePassengerSnapshot (immutable)
  → LiveSimulationSnapshot.passengers on controller._latest (lock-protected)
  → viewer._poll_live_frame (40 ms) → _apply_snapshot → stat_*_var StringVars
  → adapter trace _sync() → _sync_passenger_panel()
  → UnifiedLiveDashboard cards pax_waiting / pax_onboard
  → renderer.render_dynamic_frame(): vehicles, TLS, walking_persons only
```

### 4.2 Passenger counting — mostly rigorous, one tautology

- Tracker distinguishes unavailable (`None`) from observed zero everywhere; duplicate IDs, non-active IDs, negative occupancy, and occupancy<known-IDs are flagged in `data_quality_notes` and block `reconciliation_complete`. Aggregate (`getPersonNumber`) and identified (`getPersonIDList`) occupancy are **never double-counted** (`known + max(0, agg−known)`). Waiting→boarding transitions without identified IDs correctly go to `UNKNOWN`, never guessed. This is the strongest subsystem in the project (mock-tested extensively).
- **Walking semantics:** the worker never supplies explicit walking IDs, so `walking_pax` is the residual `active − waiting − onboard`. Consequently the conservation check `departed = walking+waiting+onboard+completed+failed` is **algebraically near-tautological** when channels are complete — it mostly proves `departed = active+completed+failed`, not that walking was independently observed. The dashboard no longer displays walking, and the badge tooltip discloses the residual derivation, so user impact is low; auditors/professors should not cite "reconciled" as independent validation of categories.
- **Adapter display gate:** totals render only when the per-stop/per-bus map sums match the aggregate and no observation error occurred; otherwise `—`. Verified by tests (`test_passenger_totals_require_matching_authoritative_breakdown_sums`). **Matches the required totals-only presentation**: exactly two cards, *Total Waiting Passengers* / *Total Onboard Passengers*, created once, updated in place.
- **Caveat vs requirement:** below the Passenger Overview there is still a *Bus Line Operations* section (B1/B2/B3 active count + avg speed) — that is fleet status, not passenger breakdown, so the passenger-specific requirement is met; but anyone reading "only aggregate totals, nothing else" strictly should note the extra fleet rows and the reconciliation badge. Dead helpers `_format_top_stops/_format_bus_occupancy` (stop lists, per-bus lists) remain in the adapter but are **not displayed anywhere** (grep-verified) — presentation compliant, code not clean.
- **Passenger ON/OFF:** default OFF in the unified shell; checkbox label shows mode + configured count (fixed default 100; **no UI to change the count** — `passenger_count_var` has no editable widget in the unified chrome). With OFF, badge = "Passenger demand off", totals `—`. With ON but pre-start, badge = "Ready". Demand XML is generated deterministically (seed 42, 40/40/20 split B1/B2/B3, walk-ride-walk) and validated before launch (`validate_passenger_route_xml` fails fast). Verified by inspection + mocked tests.

### 4.3 Bus operations

- Fleet file defines exactly 3 routes (`route_B1_RT`, `route_B2_Loop`, `route_B3_Loop`) × 2 physical vehicles (`B1_1,B1_2,B2_1,B2_2,B3_1,B3_2`) — verified by parsing the XML. Demand generator targets only these IDs.
- **Dashboard line grouping uses vehicle-ID prefix** (`vid[:2]` → `bus_line_status`), although a route-based mapper exists in the adapter (`_load_bus_line_mapping`, currently unused for display). Correct for the present fleet, brittle for any future renaming. Onboard-by-line aggregation helper exists but is unused/dead (A6).
- Bus status text logic includes an unverified branch: `"0 (at stop) · —"` is displayed when a line has no active buses mid-run, with a code comment admitting the viewer supplies no verified at-stop state (adapter line 913-914). Misleading label (P2).

### 4.4 Pedestrian visualisation — one suspect API use (unverified live)

- Displayed pedestrians come **only** from `LiveSimulationSnapshot.walking_persons`, built from real SUMO persons: `person.getIDList` → stage filter → `person.getPosition` → `sumo_to_world` (worker lines 440-467). No decorative pedestrian generator remains in the dynamic layer (the old `_get_pedestrians` decorative figures described in `P2_5_9` are gone from current code — grep-verified). Test `test_level5_real_person_visuals` passes with mocks.
- **Suspect:** the stage query is `getStage(person_id, 0)` — stage index **0**, i.e. the *first* stage, not the current stage (TraCI's default/current is −1). If SUMO semantics are as documented, a person who has boarded would still report stage-0 = walking while riding (drawn at the bus), and egress walking would be classified by their first stage. The mock test encodes the same index-0 assumption, so it cannot catch this. **Must be verified with one short live run** (F-03, P1 suspected). Waiting and riding persons are *intended* to be omitted — with index 0 that intent is not guaranteed.
- The map legend still says "Decorative buildings, entrances, people" — stale text (there are decorative entrance dots, but no decorative people). P3.

### 4.5 SUMO lifecycle

- **Mount does not start SUMO** (§2.2). Only Start does. ✓
- Supervised runner: free TCP port, tracked `Popen`, guaranteed cleanup (`close` → wait → terminate → kill, `terminated_verified`), exception carries `cleanup_result`. Per-run directory with timestamp (`run_outputs/<profile>_<scenario>_seed<seed>_<ts>`) — two runs in the same second with same profile/scenario/seed could collide on directory name (P3).
- Unified Stop is non-blocking: shutdown runs on a daemon thread (`shutdown_controller_async`), UI polls (`_watch_shutdown`, 200 ms), app-close waits ≤15 s. Standalone viewer Stop/close calls `controller.stop()` **on the Tk thread** (join up to 8 s) — UI freeze in standalone mode only (P2).
- Start retry: if a previous shutdown is pending, Start defers and retries every 250 ms, preventing port/run-dir interference. Multiple simultaneous runs are otherwise prevented by `is_running` guards + per-run ports/dirs.
- Default run length 7200 s at 2× pacing (0.12 s/step delay + TraCI overhead) means a *complete* Level 5 run takes ≥ ~15 min wall-clock even before overhead; demo operators must use Max speed or stop manually. P2 (demo ergonomics), not correctness.
- Failure handling: worker publishes a fail-closed `FAULT_HALTED` snapshot; dashboard shows ERROR; adapter finalizes the run as `failed`. Code-verified; live behaviour unverified.

---

## 5. Performance audit (measured where safe; static otherwise)

**Measured (executed this audit, headless, Python 3.14.7, this machine):**

| Benchmark | Method | Result |
|---|---|---|
| SimPy engine S0–S5 (full 180 min) | `build_urban_simulation_inputs` + `run_simulation`, 1 run each | 0.028–0.034 s per scenario; 46 passengers, ~2,640 events, 2,574 position + 8,580 queue snapshots (S0) |
| `compute_full_metrics` (17 KPIs) | on S0 output | 0.004 s |
| Level 4 build + 5× `summary_metrics(0..180)` | headless | <0.001 s total; 41 trip records |
| PassengerTracker, empty observations, 23 stops | 3,600 synthetic steps | 0.037 s (≈10 µs/step) |
| Engine memory (tracemalloc, S0) | 3 runs | peak ≈4.8–5.1 MB traced allocations |

No UI-responsiveness benchmark was executed (no timed GUI interaction); statements below are **static assessment**.

**Findings:**

- *Not a bottleneck:* engine, metrics, tracker, Level 4 model — all cheap. Snapshot data volume for L1–3 is modest (≈11k records/run held in memory).
- **Initial L1–4 mount runs the engine synchronously on the Tk thread** (`pages.py:648`). With measured ~30 ms engine + interpolator/metrics build this is a brief hitch today, but it scales with scenario heaviness and blocks window paints; re-runs already use the correct worker pattern in the same file. (P2)
- **Level 5 trace storm:** the adapter traces 11 viewer `StringVar`s; each `_apply_snapshot` sets ~14 vars, each firing the full `_sync()` (schedule parse, schedule-time lookups, snapshot scans). At 2× pacing this is redundant work several times per sim-second on the Tk thread. Cheap per call, wasteful in aggregate. (P2)
- **Per-step TraCI cost (passengers ON):** ≥23 `busstop.getPersonIDs` + per-bus occupancy/ID calls + a *second* `person.getIDList` pass for visuals, every simulation step. The worker measures query/tracker elapsed and accumulates overhead into run metrics (good instrumentation), but values are only persisted, never surfaced live. Static estimate: fine at 100 passengers; untested at large counts. (P2, unverified live)
- **L1–4 resize:** `_on_canvas_resize` rebuilds the entire renderer + static scene on every `<Configure>` (drag = storm). Level 5 by contrast reuses canvas items via recorder classes — the better pattern already exists in-tree. (P2)
- **Unbounded growth:** none found in normal paths. `_step_durations_s` grows per run (7200 entries max, cleared on start). Tracker records bounded by departed passengers. Tk traces are removed on cleanup (`_dash_traces`, dashboard `detach`) — verified.
- **Widget recreation:** dashboard cards are persistent (good); `HomePage.select_level` destroys/recreates the spec strip per selection (trivial).

See `docs/PROJECT_PERFORMANCE_REVIEW.md`.

---

## 6. Visualization & UX audit

- **Dark Graphite consistency:** strong in the shell (single palette/typography in `design_system.py`); embedded legacy apps are recoloured by introspection (A2) — mostly successful per tests, inherently fragile.
- **Honesty of placeholders:** Analytics/Comparison/Reports state plainly "READ-ONLY PLACEHOLDER · NO RUN STORE CONNECTED" / "EXPORT DISABLED". Good practice; but they occupy primary navigation for a professor audience expecting the promised analytics (see §7).
- **Misleading static status:** sidebar footer hardcodes `Run Store · Offline` while the store is in active use for every level; topbar pills hardcode `L1–L4 READY / L5 SUMO INTEGRATED` regardless of SUMO presence (on a machine without SUMO at the hardcoded path, Level 5 Start would fail while the pill still says integrated). (P2)
- **Layout/resizing:** shell `minsize` 1040×640; content scrolls (custom Canvas pages); embedded sims suspend page scrolling. Level 5 dashboard adapts 320→280 px with internal scroll. Text wrapping is hand-tuned per widget (many fixed `wraplength`s) — compact/125 % DPI behaviour is **unverified visually** (no screenshot inspection this audit; GUI *construction* was exercised by Tk tests). No Windows DPI-awareness call in the unified shell.
- **New-user comprehensibility:** Home + level cards are clear; internal IDs are shown in Details (mono) but primary labels are plain-English since the P2.5 terminology phases. Level 5 "Simulation Pacing" has a tooltip explaining it does not change step size — good. Level 4's contradictory occupancy badge (F-02) is the main comprehension hazard.
- **Error surfaces:** mount errors show a labelled panel with Back button (`_show_mount_error`); persistence failures overwrite the status/source var (visible but easy to miss). Live-unavailable vs final results are separated for L1–3 *in code*, but the unified theme hides the final-metrics strip (F-05), so in practice only live values remain.

---

## 7. Results, analytics & scenario comparison

| Capability | Reality |
|---|---|
| L1–3 full-run metrics (17 KPIs: waits, journey, delay, headway CV, load factor, queue…) | **Computed** (`analysis/metrics.py`, `passenger_statistics.py`), shown in standalone app's metrics strip, **hidden in unified shell** (F-05). Persisted to run store on engine completion. |
| L1–3 scenario deltas vs S0 | Displayed in standalone metrics string; baseline captured in-session only. |
| Level 4 metrics (trips, headways, signal wait, layover) | Computed (`summary_metrics`), shown in standalone metrics var — also under the hidden strip in unified mode; live dashboard shows instantaneous subsets. Passenger KPIs correctly `None`. |
| Level 5 post-run analytics | Worker computes `run_metrics` + `FinalizedPassengerSummary` (completed/waiting/onboard/walking-at-end, avg journey/wait when fully identified); adapter persists them as `available_metrics`/metadata. **No UI displays them after completion** — dashboard resets to ready values. Personinfo XML parser exists (`parse_personinfo_xml`) but has **no production caller** in the worker finalization path (grep: only tests). |
| Charts (`analytics_viz/charts.py`, `level4_charts.py`) | Real library code + tests, **not connected** to any shell page. |
| Scenario comparison | `analysis.metrics.compare_to_baseline` real; shell Comparison page is a disabled placeholder. Saved-run retrieval exists in `RunStore.list_runs/get_run` but **no page calls it**. |
| Export | `integration/export_results.py` (deterministic JSON+CSV) real and tested; shell Reports page disabled; standalone flows can export. |

Conclusion: analytics *computation* is largely real; analytics *presentation in the unified app* is not implemented. Do not demo the Analytics/Comparison/Reports tabs as working features.

---

## 8. Testing & QA (executed this audit)

**Commands executed:**
- `python -m pytest tests/ -q` → **229 passed, 9 failed, 0 skipped** in 16.26 s (exit 1).
- Re-runs: the 5 non-visualization failures individually; `test_home_master_detail_...` alone in a fresh process → **passed** (proves in-process isolation failure).

**Failure classification (all 9):**

| Failure | Root cause | Type |
|---|---|---|
| `test_visualization_v2` ×4 | Fixture `outputs/interactive_runs/run_033/simulation_output.json` absent from tree (generated artefact, traced to an external OneDrive path in traceback) | Non-hermetic test (F-06) |
| `test_home_master_detail_...`, `test_navigation_and_level_detail_...` | Assert `simulation.engine not in sys.modules`; fails only when earlier tests in same process imported it | Test isolation (F-07) |
| `test_z_levels_one_to_four_mount_...` | Expects old label "Total Waiting Passengers" on L1–4 dashboard (now "Passengers Waiting at Stops") | Stale assertion |
| `test_zz_level5_embeds_...` | Expects removed `signal_status` dashboard var (totals-only redesign) | Stale assertion |
| `test_level4_metrics_...isolation` | Expects old metrics-string format `[S2] Dedicated Bus Lane` | Stale assertion |

No failure indicates a broken engine. But a red suite that gates `run_project.ps1` is a release blocker in practice.

**Coverage shape (224 test functions, 18 files in `tests/`):** strong unit coverage of SimPy engine determinism, models, metrics, tracker (incl. inconsistency/reconciliation edges), worker observation collection with fake TraCI connections, adapter totals gating, run-store transactions/orphan recovery, and Tk construction/mount/cleanup. Gaps: no live-SUMO test in `tests/` (nested `smart_district_sumo/**/test_*.py` exist but were **not run** — several launch real SUMO, prohibited here); V2 stack tests non-hermetic; GUI tests assert widget text/vars, not screenshots; no coverage plugin installed (not installed per rules) so no % number is claimed. Mocking quality is generally good (fake connection objects implementing the exact TraCI surface used), with the stage-index caveat in §4.4.

DB isolation: `tests/conftest.py` forces `SMART_DISTRICT_RUN_STORE_PATH` to a tmp path — verified effective (production DB count unchanged by this audit's test run: 31 rows before and after). The historical P2.5.16 incident (test records in prod DB) predates/ bypassed this guard via a differently-invoked test — see §10.

See `docs/PROJECT_TESTING_COVERAGE_REVIEW.md`.

---

## 9. Data integrity & persistence (read-only DB inspection)

- **Schema:** `runs(run_id PK, level_id, scenario_id, completion_status, started/ended, record_json)`, `PRAGMA user_version=1`, index on (level,status,started). `integrity_check = ok` (verified read-only, URI `mode=ro`). No migration framework beyond reject-newer-version (acceptable at v1, noted as debt).
- **Write discipline:** new connection per op, `BEGIN IMMEDIATE`, `synchronous=FULL`, terminal records immutable (first terminal write wins; duplicates return existing). Orphan `running` rows from dead PIDs are recovered to `stopped/invalid_incomplete` at `RunStore` init. Solid design.
- **Current contents (aggregate only; provenance not attributed):** 31 rows — l_shaped completed 1; straight completed 2; t_junction completed 1; x_junction completed 4 / stopped 2; level5 stopped 18 / failed 1 / **running 2**. Per `P2_5_16` report (historical evidence, consistent with stored timestamps 2026-12-14T21:57:45Z, scenario S1), the 2 `running` + 1 `failed` Level 5 rows are **synthetic test records**, not desktop runs. The remaining rows' provenance cannot be established from this audit (stored `process_id` only) and is not attributed here.
- **Semantics caveats:** L1–3 records become `completed` when the precomputed engine finishes — before any playback. Level 4's throwaway SimPy run at mount also creates a completed L1-style record before the deterministic playback record exists (mount-time pollution of counts). Level 5 records are created at Start (before SUMO confirms launch) — a Start that fails pre-launch still leaves a `failed`/`running` row to be finalized by callbacks.
- **Concurrency:** safe for single-process use; multi-instance desktop use risks orphan-recovery interference (A7). No WAL; `timeout=10s` mitigates lock contention.

---

## 10. Security & reliability (desktop-appropriate)

- No `shell=True`, `eval/exec`, `pickle`, or `os.system` in application code (grep-verified). Subprocess use is confined to the supervised SUMO runner with an argv list (no shell), tracked PID, and verified terminate/kill escalation.
- Paths: SUMO binary/tools hardcoded to `C:\Program Files\SUMO` (portability defect, not a vuln). Per-run output dirs are timestamp-derived under the viewer dir; passenger XML generation writes only inside the run dir/showcase paths. XML parsing uses `ElementTree` on local files (no external entity risk in stdlib ET default config for these inputs).
- Input validation is unusually thorough in the SimPy boundary (`run_simulation` type/range checks, pending-config rejection) and in passenger-XML validation. Spinbox ranges bound UI inputs.
- Thread safety: controller state under `threading.Lock`; snapshots immutable dataclasses; Tk touched only from main thread in unified mode (worker→UI via `after` polling). Standalone viewer's blocking stop (join on Tk thread) is a reliability/UX defect, not data corruption.
- Secrets: none found. Dependencies pinned loosely (`matplotlib>=3.8` etc.); SUMO/TraCI version coupling is implicit (personinfo parser written against SUMO 1.29.0) — version drift risk, P3.

---

## 11. Documentation accuracy

| Claim/source | Reality |
|---|---|
| Shell Analytics/Comparison/Reports pages | Honestly labelled placeholders in-app; but sidebar grouping "FUTURE PHASES" + any external claim of a complete platform overstates. |
| `run_project.ps1` | Runs tests (currently fails → aborts) then launches **legacy** `run_urban_viz.py`, not the unified platform. No doc in root explains `run_platform.py` as canonical. **No root `README.md` exists.** |
| `TASK_1_STATUS.md` | Internally contradictory (TASK-3/4 "not part of this implementation" vs "IMPLEMENTED AND VERIFIED" later), and stale re pending canonical inputs. Historical only. |
| `registry.py` Level 5 module name; sidebar "Run Store Offline" | Wrong/stale (§6, A4). |
| `P2_5_9` decorative-pedestrian description | Was accurate then; **no longer true** — decorative pedestrians were removed (real-person visuals now). Reports must be read as dated. |
| `P2_5_16` totals-only report | Accurate about current presentation; its disclosed DB-pollution incident is corroborated by current DB state. Credible, and commendably transparent. |
| `VISUALIZATION_V2_GUIDE.md`, `INTERACTIVE_SIMULATOR_GUIDE.md` | Document legacy V1/V2 apps, not the unified shell a grader will open. |
| Level 5 scenario names (Low/Normal/Peak/Oversaturated) | Match `SCENARIO_FILES` route files. ✓ |

---

## 12. Scorecard

| Category | Score /100 | Basis (short) |
|---|---:|---|
| Architecture and code quality | **58** | Sound engine isolation & lifecycle; undermined by sys.path/hardcoded paths, introspection restyling, duplicate stacks/entry points, dead code. |
| Functional correctness | **65** | L1–4 mount/playback real; L5 wiring mock-verified; analytics pages placeholders; L4 badge defect; loop-at-end playback. |
| Simulation correctness | **68** | SimPy engine deterministic & well-tested; L4 timetable coherent; illustrative (not official) demand inputs; L4 occupancy fabrication is presentation, not model. |
| Level 5 SUMO integration | **60** | Supervised runner, async unified stop, fail-closed errors — but live run unverified by this audit, hardcoded SUMO path, stage-index suspicion, 7200 s default. |
| Passenger tracking accuracy | **70** | Rigorous None/zero discipline, no double-counting, gated totals; walking-residual tautology in reconciliation; live accuracy unverified. |
| Visualization and UI/UX | **66** | Cohesive Dark Graphite, honest placeholders, totals-only cards; misleading static status pills, hidden final metrics, fake L4 badges, DPI/resize unverified. |
| Performance and responsiveness | **65** | Measured engine/tracker cheap; Tk-thread mount, trace storm, L1–4 resize rebuilds, per-step TraCI polling unmeasured live. |
| Analytics and results | **40** | Computation libraries real; unified presentation absent (hidden strip, placeholder pages, unconnected charts/export). |
| Testing and regression protection | **55** | 229 pass / 9 fail out of box; failures are fixture/isolation/staleness, not engine bugs — but suite-red blocks the provided launcher. |
| Data integrity and persistence | **70** | Transactional immutable-terminal store, integrity ok; prod DB contains 3 synthetic test rows (2 `running`); mount-time record semantics noisy. |
| Documentation and maintainability | **48** | No README/quickstart for unified app; `run_project.ps1` misdirects; dated phase reports of mixed currency; excellent incident transparency in P2.5.16. |
| **Overall** | **62** | Unweighted mean ≈ 61.5, rounded. **Confidence: Medium-High** (static + executed tests/benchmarks); **Medium** for anything requiring a live SUMO process. |

**Feature buckets:** Working — L1–3 engine+playback+live dashboard, L4 deterministic model+playback, L5 mount/chrome/dashboard/start-stop wiring (mock), run store, totals-only passenger cards, supervised cleanup design. Partially working — L5 live simulation (unverified here), L1–4 final-metrics display (computed, hidden), analytics libraries (unconnected), pedestrian visuals (stage-index suspicion). Not implemented — shell Analytics/Comparison/Reports pages, saved-run browsing UI, passenger-count editing, personinfo-based final L5 analytics display. Cannot verify — live SUMO accuracy, GUI visual polish/DPI, TraCI overhead at scale.

---

## 13. Prioritized findings

Severity: **P0** critical · **P1** high · **P2** medium · **P3** low. "Arch?" = correction needs architectural change.

**F-01 (P1) Test suite red out of the box; provided launcher therefore cannot launch.**
Files: `tests/test_visualization_v2.py:22` (missing generated fixture), `tests/test_platform_shell.py:138` & navigation test (sys.modules isolation), 3 stale assertions; `run_project.ps1` gates on suite and targets legacy app. *Evidence:* executed 229 passed / 9 failed (§8). *Impact:* first-run experience broken; regression signal distrusted. *Fix:* hermetic fixtures (generate sample output in-test), subprocess-isolate import tests, update stale assertions, point launcher at `run_platform.py`. Arch? No (launcher target: minor).

**F-02 (P1) Level 4 displays fabricated bus occupancy.**
File: `visualization/level4_network.py:473` (`28 if in_transit else 16`), rendered `visualization/urban_renderer.py:1540`. *Impact:* contradicts "Passenger Demand Not Simulated" everywhere else; a professor spotting `B01 28/80` reasonably asks what else is invented. *Fix:* render no occupancy (or `—`) for Level 4 poses. Arch? No.

**F-03 (P1, suspected — requires one live run to confirm) Pedestrian stage query uses stage index 0, not current stage.**
File: `sumo_live_worker.py:455` `getStage(person_id, 0)`; mock in `test_level5_real_person_visuals.py:53-55` encodes index 0. *Impact if real:* riding passengers drawn as pedestrians at bus position; egress walkers misclassified; visual counts disagree with dashboard. *Fix:* query current stage (−1/default) and re-verify with a short live passenger run. Arch? No.

**F-04 (P1) Unified shell ships placeholder Analytics / Comparison / Reports.**
Files: `platform_shell/pages.py:742-953`. Disabled comboboxes, `—` KPIs, disabled export buttons — honestly labelled, but these are primary-nav promises of the platform. *Fix:* wire `RunStore.list_runs` + existing `analytics_viz`/`compare_to_baseline`/`export_results`, or remove from primary nav until ready. Arch? Minor (pages only; libraries exist).

**F-05 (P1) Full-run results computed but hidden in unified Levels 1–4.**
File: `workspace_theme.py:181-189` forgets the metrics-strip row. *Impact:* the headline KPIs (avg wait/journey/delay…) are invisible in the unified app; only instantaneous live values show. *Fix:* restore a results strip/panel bound to `session.metrics`/`level4_metrics`. Arch? No.

**F-06 (P2) Production DB polluted with synthetic test records.**
Evidence: DB read-only counts + `P2_5_16` incident table (2×`running`, 1×`failed`, S1, 2026-12-14T21:57:45Z). *Impact:* any "saved runs" evidence is tainted; next `RunStore` init from another PID will flip them to `stopped`. *Fix (owner-directed):* disposition/clear test rows under change control; keep conftest isolation mandatory incl. unittest entry points. Arch? No.

**F-07 (P2) Level 5 "reconciled" badge overstates independence.**
Files: `sumo_passenger_tracker.py:436-480` (walking residual), `live_dashboard.py:367-370` tooltip (discloses residual ✓). *Fix:* badge wording "categories balance (walking estimated)" in UI, not only tooltip. Arch? No.

**F-08 (P2) Tk-thread blocking & redundant refresh work.**
Files: `pages.py:648` (sync engine at mount; ~30 ms today, unbounded by scenario size), `level5_adapter.py:942-944` trace storm, `urban_app.py:810-812` full renderer rebuild per Configure, standalone viewer blocking stop (`smart_district_2d_viewer.py:480-494`). *Fix:* mount via existing worker pattern; debounce/coalesce adapter sync to poll tick; reuse-item renderer pattern from L5; async stop in standalone. Arch? Minor.

**F-09 (P2) Hardcoded SUMO installation paths; no fallback.**
Files: `sumo_live_worker.py:34,61`, `sumo_traci_runner.py:14,54`. *Impact:* breaks on any machine where SUMO isn't at `C:\Program Files\SUMO` (grader's machine risk), while shell still claims "L5 SUMO INTEGRATED". *Fix:* resolve via `SUMO_HOME`/shutil.which with env override + startup probe shown in UI. Arch? Minor.

**F-10 (P2) Misleading Level 5 bus-status fallback.**
File: `level5_adapter.py:913-914` — `"0 (at stop)"` admitted-unverified label. *Fix:* "0 in service · status unavailable". Arch? No.

**F-11 (P2) Level 4 mount runs/discards SimPy and writes a misleading completed record.**
Files: `pages.py:648-652`, `urban_app.py:219-246`. *Fix:* skip engine for `x_junction` (construct session directly); don't persist the throwaway run. Arch? Minor.

**F-12 (P2) Playback loops forever at horizon (L1–4) instead of finishing.**
File: `urban_app.py:954-967`. Dashboard `FINISHED` unreachable; Level 4 completion record fires at first wrap only. *Fix:* stop at duration, set finished state, offer replay. Arch? No.

**F-13 (P3) Dead/duplicated code:** adapter `_format_top_stops/_format_bus_occupancy/_aggregate_onboard_by_line/_load_bus_line_mapping` unused in production; V2 stack duplicates V1 model; `tempCodeRunnerFile.py`; stale legend text (`sumo_network_renderer.py:962`); run-dir same-second collision risk (`sumo_live_worker.py:681-682`). *Fix:* delete or quarantine legacy stacks behind one archived entry point. Arch? Yes for stack consolidation (organisational, not code).

**F-14 (P3) Documentation/start-up:** no root README; `run_project.ps1` → legacy app; `TASK_1_STATUS.md` contradictory/stale; registry module string wrong. *Fix:* one README (install, SUMO prerequisite, `python run_platform.py`, demo script, known limitations). Arch? No.

No P0 findings: nothing found corrupts simulation data silently at scale, crashes the unified shell on tested paths, or risks safety. The P1s are about *displayed truthfulness and completeness*, which matter most for academic evaluation.

---

## 14. Recommended next steps (in order; none performed by this audit)

1. **Live-verify Level 5 once** (owner-run, ~10 min): passengers ON, short end time or Max speed; confirm Start/Pause/Resume/Stop, totals behaviour, pedestrian drawing vs dashboard (closes F-03, F-07 live uncertainty, and the unverified-live caveat).
2. Fix F-02 (Level 4 badge) and F-10 — trivial, high credibility value.
3. Restore L1–4 results visibility (F-05); decide wire-or-remove for Analytics/Comparison/Reports (F-04).
4. Make the suite green hermetically (F-01) and fix `run_project.ps1` to launch the unified platform; add root README (F-14).
5. Owner-disposition the 3 synthetic DB rows (F-06) under change control; never present current DB counts as run evidence until then.
6. SUMO path resolution + startup probe (F-09); async mount/stop polish (F-08); Level 4 mount shortcut (F-11); playback finish state (F-12).
7. Quarantine legacy stacks/entry points (F-13) so the demo path is unambiguous.

---

## 15. Methodology & limitations

Read-only inspection of all 106 Python files' structure with deep reads of the shell, adapter, dashboard, both engines, tracker, worker, viewer, renderer, demand generator, run store, metrics, and tests; grep-traced data paths; read-only SQLite inspection (`mode=ro`); executed `pytest tests/` (229/9) plus targeted re-runs; executed headless benchmarks (engine ×6 scenarios, metrics, Level 4, tracker). **Not done (by instruction or feasibility):** launching SUMO/TraCI, launching interactive GUI sessions for visual/DPI inspection, modifying/attacking the DB, installing `pytest-cov` (no coverage % claimed), running nested `smart_district_sumo` tests (several launch SUMO). Sentiment of prior phase reports was treated as historical evidence only and re-derived where load-bearing.

## 16. Final conclusion

**Is this project genuinely ready for demonstration and academic evaluation?**

**Conditionally — as a supervised live demo of Levels 1–5 simulation and live monitoring, yes; as a complete platform including analytics/comparison/reporting or as unattended evidence, not yet.**

What prevents full readiness, exactly: (1) the Analytics/Comparison/Reports tabs are placeholders and L1–4 final results are hidden in the unified UI, so post-simulation analysis cannot be shown without dropping to legacy apps; (2) Level 4 visibly fabricates passenger occupancy on bus badges, undermining the otherwise careful honesty; (3) the shipped test/lauch path is red out of the box (9 failures: missing fixture, isolation, stale assertions) and the launcher script points at the legacy app; (4) Level 5's live behaviour — including a suspected pedestrian-stage defect — has not been demonstrated first-hand in this audit (SUMO was not launched per instructions; mock evidence is strong but is not a live run); and (5) the production database still contains synthetic test records that must be dispositioned before run history is cited.

With items (1)–(3) fixed at the presentation layer (the underlying computation largely exists), one owner-run live Level 5 verification, and a cleaned/annotated database, this would be a credible academic demonstration artefact. Until then, present it as *"five working simulation environments with live monitoring; analytics suite in progress"* — which is, to its credit, mostly what the in-app labels already say.
