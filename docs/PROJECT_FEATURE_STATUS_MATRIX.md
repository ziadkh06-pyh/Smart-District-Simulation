# Project Feature Status Matrix — Unified Urban Simulation

Audit date 2026-12-15. Status key: ✅ Implemented & verified (code + tests/execution) · 🟡 Partially implemented · 🔶 Implemented but not live-verified (mock/static only) · ⬜ Not implemented / placeholder · ❓ Unverifiable in this audit (SUMO launch prohibited / no visual inspection).

## Shell & navigation

| Feature | Status | Evidence |
|---|---|---|
| Unified single-root Tk shell (`run_platform.py`) | ✅ | `shell.py:396-400`; Tk construction exercised by tests |
| Home level explorer with static previews | ✅ | `pages.py:106-421`; preview draws geometry only, no engine (test passes in isolation) |
| Simulation Center catalog + Details | ✅ | `pages.py:424-620` |
| Analytics Dashboard page | ⬜ Placeholder (honestly labelled) | `pages.py:742-829`: KPI cards hardcode `—`/`Unavailable`; "NO RUN STORE CONNECTED" |
| Scenario Comparison page | ⬜ Placeholder | `pages.py:832-885`: comboboxes `state=disabled`, "Saved run records not connected" |
| Reports & Export page | ⬜ Placeholder | `pages.py:888-953`: all Export buttons disabled |
| Sidebar/topbar status indicators | 🟡 Misleading | Hardcoded strings (`shell.py:214-248`): "Run Store Offline" while store is in use; "L5 SUMO INTEGRATED" unprobed |
| Clean app close (all levels) | ✅ (unified shell) | `shell.py:386-393` → page cleanup → ≤15 s shutdown wait |
| Clean close (standalone L5 viewer) | 🟡 | `smart_district_2d_viewer.py:480-494,644-648`: stop joins worker on Tk thread (up to 8 s freeze) |

## Levels 1–3 — Straight / Curved / T-Junction (SimPy replay)

| Feature | Status | Evidence |
|---|---|---|
| Select level + scenario S0–S5 | ✅ | `urban_app._on_scenario_selected`, `select_scenario` (worker-based re-runs) |
| Overrides (traffic, buses, speed, green ratio) + Run | ✅ | Advanced Overrides drawer (`workspace_theme.py:311-362`) |
| Start / Pause / Resume | ✅ | `_start_or_resume/_pause`; dashboard state follows |
| Playback semantics | 🟡 | Engine pre-runs to completion at mount; playback **loops** at 180 min instead of finishing (`urban_app.py:959-965`) |
| Stop / Reset | ✅ | `_restart` resets time + decorative traffic |
| Timeline scrub | ✅ | `_on_scrub` (pauses while scrubbing) |
| Zoom / pan / fit | ✅ | Canvas bindings; viewport bar hidden by theme, compact controls substituted |
| Live dashboard (time, buses, queues, onboard, status split) | ✅ | `live_dashboard.update_from_urban_app` from interpolator state |
| Live metrics from real engine snapshot data | ✅ | `BusTrackInterpolator.state_at`, `QueueTrackInterpolator.queues_at` |
| Decorative cars labelled visual-only | ✅ | Legend "Car (Visual-Only, Not Simulated)"; excluded from KPIs |
| Final 17-KPI results in unified UI | 🟡 Computed, hidden | `compute_full_metrics` runs; metrics row forgotten by `workspace_theme.py:181-189` (visible in standalone app) |
| Persist run on engine completion | ✅ | `UrbanRunPersistence.complete_engine_run` → `RunStore` (record completes before playback) |

## Level 4 — Four-Way Junction (deterministic timetable)

| Feature | Status | Evidence |
|---|---|---|
| Fixed baseline 3 routes / 6 buses / 12 stops / 120 s signals | ✅ | `level4_network.py` `LEVEL4_*`, `evaluate_level4_signal_phases` |
| Start / Pause / Resume / Stop-Reset / scrub / zoom | ✅ | Same playback shell as L1–3 |
| Scenario/override isolation (controls disabled) | ✅ | `urban_app._sync_signal_control_visibility:502-514` |
| Passenger demand correctly absent from metrics/dashboard | ✅ | `summary_metrics` sets passenger KPIs `None`; footer states "Passenger Demand Not Simulated" |
| Bus occupancy badge | 🟡 **Fabricated** | `level4_network.py:473` hardcodes 28/16; renderer shows `B01 28/80` (`urban_renderer.py:1540`) — contradicts row above |
| Signal wait / headway / layover metrics | ✅ computed; 🟡 hidden in unified (same F-05 strip) | `summary_metrics`, `headway_report` |
| Mount efficiency/semantics | 🟡 | Mount first runs+discards a SimPy S0 run and persists it (`pages.py:648`) |

## Level 5 — Smart District SUMO/TraCI

| Feature | Status | Evidence |
|---|---|---|
| Open level without starting SUMO | ✅ | `level5_adapter.mount()`; Popen-guard Tk test fails only on stale assertion |
| Start (only via Start button) | 🔶 | `adapter.start()` → viewer → `SumoLiveController.start()` thread; mock-tested, **no live run this audit** |
| Pause / Resume | 🔶 | Worker `_pause_event` loop; `toggle_pause` wiring mock-tested |
| Stop (unified, non-blocking) | 🔶 | Async shutdown thread + 200 ms watch + persistence finalize; mock-tested |
| Reset | 🟡 | "Reset"-equivalent is Stop + Start again (no dedicated reset in unified chrome; standalone has Fit/Reset view only) |
| Sim time / counts / speeds live | 🔶 | From `LiveSimulationSnapshot` via StringVars → adapter `_sync` |
| Vehicle/TLS rendering from SUMO | 🔶 | `render_dynamic_frame` vehicles+tls_states; item-reuse recorder |
| Pedestrians = real SUMO persons only | 🟡 Suspected defect | Worker builds from `person.getPosition`, but queries `getStage(pid, 0)` not current stage (`sumo_live_worker.py:455`) — needs live confirmation |
| Decorative pedestrians | ✅ Removed | No decorative pedestrian generator in current dynamic layer (grep-verified); legend text stale |
| Passenger ON/OFF | ✅ | Default OFF; validated demand XML generated on ON (seed 42, 100 default) |
| Passenger count editing in UI | ⬜ | Count shown in checkbox label; no editable widget (fixed default 100) |
| Total Waiting / Total Onboard cards (only) | ✅ | `live_dashboard._build_level5_status` two persistent cards; adapter validates map-sum == aggregate else `—` |
| Per-stop / per-bus passenger lists in UI | ✅ Absent (as required) | Removed; helper methods remain unused in adapter (dead code) |
| Exactly 3 lines B1/B2/B3, 2 buses each | ✅ (fleet file) | Parsed `bus_routes_e4j_p0.rou.xml`: 6 vehicles; dashboard grouping by ID prefix 🟡 (route mapper unused) |
| Reconciliation badge | 🟡 | Badge reflects tracker flag; walking is residual-derived (tooltip discloses) |
| Post-run passenger summary displayed | ⬜ | Computed + persisted (`FinalizedPassengerSummary`, `run_metrics`); no UI surface; `parse_personinfo_xml` has no production caller |
| SUMO cleanup verification | 🔶 | `sumo_traci_runner.cleanup_sumo_process` terminate/kill escalation; mock/unit-tested |
| Scenarios S1–S4, profiles, pacing speeds | ✅ labels/wiring | `level5_terminology`, `SCENARIO_FILES`, `SPEED_STEP_DELAYS_S` |
| Default duration demo-friendliness | 🟡 | 7200 s @2× ⇒ ≥~15 min wall to natural completion |

## Persistence, analytics, export (cross-level)

| Feature | Status | Evidence |
|---|---|---|
| RunStore create/finish/list/get, immutable terminals, orphan recovery | ✅ | `run_store.py`; unit tests pass; integrity_check ok (read-only) |
| Saved-run browsing UI | ⬜ | API exists; no shell page calls `list_runs` |
| 17-KPI computation (L1–3) | ✅ library | `analysis/metrics.py` + `passenger_statistics.py`; executed headless (0.004 s) |
| Baseline comparison computation | ✅ library | `compare_to_baseline`; not wired to Comparison page |
| KPI cards / charts libraries | ✅ library, ⬜ shell | `analytics_viz/` tested; unconnected (`tests/test_analytics_viz.py` passes) |
| Deterministic JSON/CSV export | ✅ library, ⬜ shell | `integration/export_results.py`; Reports page disabled |
| Production DB free of test artefacts | 🟡 | 31 rows incl. 3 documented synthetic test rows (2 still `running`) — owner disposition needed |

## Entry points

| Entry | Status |
|---|---|
| `run_platform.py` (unified shell) | ✅ canonical — but undocumented in root README (none exists) |
| `run_project.ps1` | 🟡 Runs suite (currently red ⇒ aborts), then launches legacy `run_urban_viz.py`, not unified |
| `run_urban_viz.py` / `run_visualization_v2.py` / `run_interactive.py` / `run_demo.py` / `run_full_demo.py` / `road_simulator_app.py` | 🟡 Legacy/standalone paths still functional per tests; maintenance duplication |
