# Project Performance Review — Unified Urban Simulation

Audit date 2026-12-15. **Partly measured, partly static** — each claim is labelled. No performance numbers are invented; anything requiring a live SUMO process or timed GUI interaction is explicitly marked unverified.

## 1. Measured results (executed this audit)

Environment: Windows 11 build 26300, Python 3.14.7 (64-bit), this workstation. Headless Python (no Tk event loop timing, no SUMO).

| # | Measurement | Method | Result |
|---|---|---|---|
| M1 | SimPy engine, scenarios S0–S5 (full 180 min horizon, phase signals) | `build_urban_simulation_inputs(sid)` → `run_simulation(...)`, 1 run each | **0.028–0.034 s per scenario** (S0 0.030, S1 0.033, S2 0.028, S3 0.034, S4 0.028, S5 0.034) |
| M2 | S0 output volume | len() of result dict | 46 passengers, 2,640 events, 2,574 position snapshots, 8,580 queue snapshots |
| M3 | Engine memory (tracemalloc peak, S0, 3 runs) | `tracemalloc.start()` around run | ≈ **4.8–5.1 MB** traced peak (excludes interpreter baseline) |
| M4 | `compute_full_metrics` (17 KPIs) on S0 | timed call | **0.004 s** |
| M5 | Level 4 model build + repeated summaries | `Level4NetworkSimulation()` (41 trip records); `summary_metrics()` at t=0/45/90/135/180 | build+5 summaries **< 0.001 s total** (build 0.0003 s) |
| M6 | PassengerTracker throughput, empty observations (23 stops, 1 bus) | 3,600 `update()` calls, synthetic observations | **0.037 s total ≈ 10 µs/step** |
| M7 | Full test suite wall time | `python -m pytest tests/ -q` | 238 tests in **16.26 s** (229 passed, 9 failed) — includes Tk construction without SUMO |

Warm-up note: the first-ever S0 run in a fresh interpreter measured 0.112 s (imports/JIT-less warm paths); steady-state is M1. Either way the L1–3 engine is **not** a performance risk at default scenario sizes.

## 2. Static assessment (code-inspected, not benchmarked)

### 2.1 Tk main-thread behaviour

- **Initial L1–4 mount is synchronous on the Tk thread** (`pages.py:648-652` calls `load_or_run_urban_simulation` inside the Launch handler). At measured engine cost (~30 ms) plus interpolator/metric construction this is a sub-second hitch today — but it is architecturally the wrong thread and scales linearly with scenario/passenger load. The same file already implements the correct pattern for re-runs (daemon thread + `queue.Queue` + sequence guard + 60 ms poll, `urban_app.py:677-751`). *Severity: low now, fragile.*
- **Level 5 adapter trace storm:** `_bind_level5_dashboard_traces` registers one `_sync` on 11 StringVars. One viewer poll applies a snapshot by setting ~14 vars; each set re-enters `_sync` (schedule XML already parsed once, but per-call work includes bus-schedule lookups, snapshot vehicle scans for stopped/speed computation, and status-string parsing). At 2× pacing (0.12 s/step) this multiplies trivial work ~10× on the UI thread. Likely still far below frame budget for the default fleet, but it is O(traces × snapshot) with no coalescing. *Severity: low–medium; fix = sync once per poll, not per var.*
- **Playback tick (L1–4):** 33 ms `after` loop; per frame `_render_frame` → `state_at` (interpolation over precomputed snapshots) + decorative-traffic update + dynamic redraw. Level 4 additionally recomputes `summary_metrics` every frame (which re-runs `state_at` and three `headway_report` sorts). Measured M5 shows the L4 maths itself is sub-ms; the cost is canvas redraw, not model. *Severity: low.*
- **Level 5 poll:** 40 ms `after` poll against a lock-protected latest-snapshot slot — correct decoupling; worker pacing (0–0.5 s/step) dominates. *Severity: none.*

### 2.2 Rendering

- **Level 5 (good):** static scene cached with an item-reuse recorder; dynamic layer reuses canvas items per vehicle/person/TLS group (`sumo_network_renderer._DynamicCanvasRecorder`); camera pan/zoom uses transient canvas transforms with debounced (16 ms/90 ms) crisp redraws (`smart_district_2d_viewer.py:652-719`).
- **Levels 1–4 (weak):** `_on_canvas_resize` rebuilds the renderer and redraws the whole static scene on **every** `<Configure>` event — window-drag resizing generates a redraw storm. Drag-pan and wheel-zoom also call `draw_static_scene()` per event (`urban_app.py:810-851`). A 10 km corridor static layer is not huge, but this is the main UI-jank risk for L1–4. The L5 recorder pattern could be ported. *Severity: medium (perceived smoothness).*
- Static Level 5 scene rebuilds on layer toggles/profile change only — appropriate.

### 2.3 TraCI / worker overhead (passengers ON)

Per simulation step the worker performs (code-counted): vehicle list + per-vehicle type/position/angle/speed/wait; TLS state+phase per TLS (6–7); departed/arrived vehicle counters; **passenger channel: departed/arrived person lists, `person.getIDList`, `busstop.getPersonIDs` ×23 stops, `vehicle.getPersonNumber` (and optionally `getPersonIDList`) per active bus**; plus a **second** `person.getIDList` + per-person `getStage`/`getPosition` pass for pedestrian visuals. The code already instruments query and tracker elapsed per step and accumulates them into run metrics — good — but counts at 1 step/s keep this bounded; at Max pacing the worker simply runs as fast as TraCI+S​UMO allow (by design). **Live overhead at 100 passengers: unverified** (SUMO launch prohibited this audit). Static risk: moderate — 23 stop queries/step is the obvious optimisation target (query only stops on active lines, or every N steps with tracker tolerance), but the tracker requires per-step stop observations for exact waiting counts, so any sampling must be a product decision, not a silent change. *Severity: medium, unverified.*

### 2.4 Memory & growth

- No unbounded structures found on normal paths: tracker records bounded by departed passengers; controller `_step_durations_s` ≤7200 floats/run (reset per start); snapshot slot holds exactly one immutable snapshot; Tk traces/jobs are removed on cleanup (verified in adapter/dashboard `detach` paths).
- L1–3 hold one full `SimulationOutput` (≈11k snapshot records at defaults) per mounted app; mounting destroys the previous app — bounded unless a user mounts many in parallel (UI prevents this).
- SQLite: one short connection per operation, FULL synchronous — negligible overhead, safe defaults.

### 2.5 Startup

Unified shell startup constructs 5 pages eagerly (`shell.py:331-352`) including static previews (one PIL-cropped PNG cached via `lru_cache`). No engine/SUMO import at startup (lazy imports verified). **Unmeasured** (no timed cold-start run executed); static expectation: fast (<1 s to interactive on this class of machine) — marked unverified rather than asserted.

## 3. Conclusions

1. Compute cores (SimPy engine, metrics, tracker, Level 4 model) are comfortably fast — measured, not assumed.
2. All meaningful performance risks are **UI-thread scheduling and redraw discipline**, not algorithms: sync mount engine call, adapter trace multiplication, L1–4 resize/drag full redraws, standalone-viewer blocking stop.
3. Level 5 live overhead is instrumented but **unmeasured live**; first live passenger run should record `passenger_query_overhead_s`/`tracker_overhead_s` from the persisted run metrics before optimising anything.
4. No memory-leak or unbounded-growth defect was found by inspection; long-run stability (multi-hour Level 5 at Max) remains unverified.
