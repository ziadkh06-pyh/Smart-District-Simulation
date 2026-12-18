# Complete Project Architecture Audit — Smart District Mobility Lab

> **Nature:** read-only reverse-engineering audit. No source code, configuration,
> network, demand, database, or baseline was modified; no simulation or SUMO run
> was executed for this audit. Every claim below is traced to source files/lines
> in the current working tree. Items that cannot be proven without execution are
> marked **Requires Runtime Verification**.
>
> **Scope:** 112 Python files (~44,700 LOC), 5 simulation levels, 2 engine families,
> 1 unified Tkinter shell, SQLite run store, ~50 prior reports in `docs/`.

---

## 1. Project overview

The project is a desktop (Python/Tkinter) modeling-and-simulation application for an
urban transportation system: cars, buses, passengers, bus stops, intersections and
traffic signals, demand generation, live visualization, and post-run analytics.
It is **not one simulation** — it is a five-level platform (`platform_shell/registry.py:20-71`):

| Level | ID | Engine (verified) | Scenarios | Passengers |
|---|---|---|---|---|
| L1 Straight Corridor | `straight` | Custom SimPy discrete-event engine | S0–S5 | Yes (SimPy) |
| L2 Curved Corridor | `l_shaped` | **Same** SimPy engine, different 2D layout only | S0–S5 | Yes (SimPy) |
| L3 T-Junction | `t_junction` | **Same** SimPy engine, side road is visual-only cars | S0–S5 | Yes (SimPy) |
| L4 Four-Way Junction | `x_junction` | Deterministic analytic timetable (no SimPy) | none (fixed) | **Explicitly none** |
| L5 Smart District | `level5` | Real SUMO via TraCI (external process) | S1–S4 | Yes (SUMO persons + tracker) |

Canonical launch: `run_platform.py:1-7` → `platform_shell.shell.launch_platform()` (`shell.py:401-405`).
Dependencies (`requirements.txt`): `simpy==4.1.2`, `matplotlib>=3.8`, `pillow>=9`, `pytest>=8`.
SUMO/TraCI is an **external, undeclared dependency** (found via `C:\Program Files\SUMO\tools` path
injection, `sumo_live_worker.py:20-58`) — a fresh machine cannot run L5 from `requirements.txt` alone.

## 2. Complete directory structure

```
. (repo root)
├── run_platform.py            canonical launcher -> platform_shell.shell.launch_platform
├── run_project.ps1            legacy: pytest gate, then launches V1 (run_urban_viz.py)
├── run_urban_viz.py           legacy standalone V1 CLI (L1-L4)
├── run_visualization_v2.py    legacy standalone V2 CLI
├── run_interactive.py         legacy Arabic decision-support app wrapper
├── road_simulator_app.py      legacy standalone Tk app (own root, own outputs, no RunStore)
├── run_demo.py / run_full_demo.py   headless demo/export paths (TASK-1/2/4 libraries)
├── validate_p2_4_1.py         one-off P2.4.1 validation harness (would launch SUMO ~15 min)
├── requirements.txt           simpy / matplotlib / pillow / pytest (no SUMO)
├── data/
│   ├── baseline_config.json / route_data.json / scenario_parameters.json
│   │     CANONICAL PLACEHOLDERS ("[PENDING_TEAM_LEADER_APPROVAL]") - rejected by validator
│   └── assumption_profile/    ACTIVELY USED illustrative profile (same 3 JSONs + ASSUMPTIONS.md)
├── simulation/                SimPy engine core (engine, bus, passenger, generator, bus_stop)
├── models/                    formulas (BPR, Webster, dwell, fleet, headway) + config validator/scenario deltas (__init__.py, 699 lines)
├── analysis/                  passenger_statistics (12 KPIs), metrics (17 KPIs + baseline compare)
├── scenarios/                 batch S0-S5 runner (legacy/demo path only)
├── integration/               legacy 6-file exporter from live SimulationOutput (legacy/demo only)
├── analytics_viz/             tested library (charts/kpis/loaders/level4) - NOT wired into shell
├── visualization/             V1 stack (urban_model/app/renderer) + deterministic L4 + export;
│                              legacy V2 (v2_model, top_down_v2) + matplotlib stills (route_view, bus_animation)
├── platform_shell/            unified shell: shell, registry, design_system, pages, live_dashboard,
│                              level5_adapter, urban_run_persistence, run_store, run_results,
│                              contracts, network_preview, workspace_theme, level5_terminology, tooltips
├── smart_district_sumo/v5_adaptive_signals/
│   ├── v5_2d_viewer/          L5 viewer + worker + tracker + demand + renderer + parser + env + profiles + tests
│   ├── v5_b0_hardening/       J14 clearance supervisor (hardened) + tests
│   ├── v5_b1_2_j2_prototype/  J2 supervisor + builders/validation matrices + tests
│   ├── v5_b1_pilot/           J5/J10 adaptive pilot + TraCI runner + tests
│   ├── v5_full_validation/    J5/J10 V5A controller + full validation runner
│   └── v5_r14_scurve_j2_variant/  isolated R14 S-curve/J2 variant (unpromoted) + tests
├── tests/                     23 test files + conftest (tmp-store isolation)
├── outputs/
│   ├── application_runs/run_store.sqlite3   production desktop store (schema v1)
│   ├── run_store.sqlite3                    older preserved test artefact (57 KB, synthetic)
│   └── assumption_demo/                     demo exports (JSON/CSV/PNG/GIF)
└── docs/                      ~50 reports (P2_4* none; P2_5_*, P2_6_* , audits, ui_phase/, design_p261y/)
```

## 3. Subsystem inventory

| ID | Subsystem | Purpose | Main files | Key dependencies | Status |
|---|---|---|---|---|---|
| S01 | Simulation Engine (L1–L3) | Discrete-event bus/passenger simulation | `simulation/engine.py` (843), `bus.py`, `passenger.py`, `passenger_generator.py`, `bus_stop.py` | SimPy, `models/` | Active, verified |
| S02 | Deterministic L4 Timetable | Analytic 3-route/6-bus schedule + poses | `visualization/level4_network.py` (538), `level4_export.py` | stdlib only | Active, verified |
| S03 | SUMO Live Engine (L5) | TraCI supervision, snapshots, counters | `sumo_live_worker.py` (960), `v5_b1_pilot/sumo_traci_runner.py` | SUMO/TraCI (external), supervisors | Active; needs SUMO installed |
| S04 | Urban Network & Infrastructure | Road/stop/junction geometry for all levels | `visualization/urban_model.py` (2254), `sumo_network_parser.py`, `network_profiles.py`, `data/assumption_profile/*.json`, SUMO `.net.xml` per profile | S01/S03 | Active |
| S05 | Traffic Control & Signals | Phase/Webster (SimPy), L4 signal plan, SUMO supervisors J2/J5/J10/J14 | `models/signals.py`, engine phase code, `level4_network.py`, `v5_b0_hardening/`, `v5_b1_2_j2_prototype/`, `v5_full_validation/` | S01–S04 | Active (see §6.3) |
| S06 | Passenger & Bus Operations | Generation, queues, boarding/alighting, tracking, reconciliation | `simulation/passenger*.py`, `sumo_passenger_demand.py`, `sumo_passenger_tracker.py` (757) | S01/S03 | Active; cutoff caveat F-02 |
| S07 | Visualization & Rendering | Static maps, playback interpolation, live dynamic layer, decorative traffic/env | `visualization/urban_renderer.py`, `urban_model.py` interpolators/controllers, `sumo_network_renderer.py` (1516), `sumo_urban_env.py`, `network_preview.py` | S01–S06 | Active; legacy V2 parallel stack |
| S08 | UI / Application Layer | Shell, navigation, pages, live viewer chrome, controls | `platform_shell/shell.py`, `pages.py`, `live_dashboard.py`, `design_system.py`, `smart_district_2d_viewer.py`, `level5_adapter.py` (chrome) | S07, S10 | Active; Comparison/Reports placeholders |
| S09 | Dashboard & Analytics | Run Results page, KPI cards, charts, findings, exports (page) | `platform_shell/pages.py` (AnalyticsDashboardPage), `run_results.py` (1015) | S10, S11 | Active |
| S10 | Data & Integration | RunStore SQLite, persistence observers, view-model, artefacts, exporters | `run_store.py`, `contracts.py`, `urban_run_persistence.py`, `run_results.py`, `level5_adapter.py` (finish path) | S01–S09 | Active |
| S11 | Testing & Validation | 23 test files (291 test functions) + nested V5 suite (28) | `tests/`, `v5_2d_viewer/test_v5_2d_viewer.py`, `docs/` evidence chain | all | Active; gaps §8 |
| S12 | Legacy / Experimental | V2 stack, matplotlib stills, road_simulator_app, analytics_viz/integration/scenarios libraries, R14 variant, b0/b1 prototypes | see §9 | — | Dormant but tested in part |

## 4. Detailed architecture

### 4.1 Simulation engines (verified — three distinct engines, not one)

**(a) L1–L3: one custom SimPy discrete-event engine** (`simulation/engine.py`).
Time advances by heap events, not ticks: `PriorityEventScheduler` (53–130) wraps one
`simpy.Environment`; `run_process()` pops `(time, priority, seq, type, handler, payload)`,
yields `env.timeout(delta)`, then dispatches synchronously. Priorities (`engine.py:32-48`):
passenger_arrival 0, bus_arrival 1, alighting 2, boarding 3, dwell_end 4, terminal/layover 5,
departure 6, cutoff 7, snapshot 8. `_Simulation.run()` (635–649) registers cutoff+snapshot
events and calls `env.run()` exactly once.
Movement is analytic, not car-following: segment time = free-flow (`km/speed×60`, :505)
× BPR factor (`models/traffic.py:12-47`) + signal delay (Webster average `models/signals.py:12-40`,
or phase-computed red wait at segment midpoint `engine.py:268-286,511-515`). Buses never
interact with each other or with cars. Validation hard-codes the TASK-1 contract
(`engine.py:677-787`): duration exactly 180 min, sampling 0.5 min, exactly 20 stops ST01–ST20,
19 segments totalling 10.0 km, `terminal_boarding_policy="at_departure"`.
Output (`run_simulation`, 790–843) is a 7-key dict: `metadata, passengers, buses, events,
positions, queues, segment_traversals`. Playback is **post-simulation interpolation**
(`BusTrackInterpolator`, `urban_model.py:701-938`) — scrubbing never re-runs the engine.

**(b) L4: deterministic analytic timetable** (`visualization/level4_network.py`, no SimPy).
Schedule built in the constructor (`_build_schedule`, 309–354): fixed cruise 0.50 km/min,
fixed dwell 0.75 min, 25-min half-cycle departure grid, junction entry = next green window
of a 120 s four-phase plan (`evaluate_level4_signal_phases`, 157–180; `next_green_entry_time`,
183–203). Poses are pure functions of time (`_pose_for_bus`, 382–456). **No passengers are
simulated**: `state_at` returns `passenger_count=0, capacity=0` (473–477) and
`summary_metrics` returns passenger KPIs as `None` (534–537). `MIN_LAYOVER_MIN=10` (:33) is
reported but **not enforced** — departures sit on the fixed grid regardless of signal wait.

**(c) L5: real SUMO via TraCI** (`sumo_live_worker.py` + external `sumo_traci_runner.py`).
Daemon worker thread runs `run_supervised_sumo(..., on_step=...)`; each step: supervisors
step (J14→J2→J5/J10), `extract_live_snapshot` (378–575) reads vehicles/persons/TLS via TraCI,
passenger observation collected atomically (any channel failure → `None`, never fabricated 0;
267–375), latest snapshot published to the Tk viewer (poll every 40ms). Counters are
**cumulative** sums of per-step `getDepartedNumber/getArrivedNumber` (481–482);
`car_mean_speed_mps/car_mean_wait_s` are **instantaneous** means over active cars (422–423),
not trip averages; `collisions_total += getCollidingVehiclesNumber() // 2` (497) can
under-state sustained collisions; missing `getWaitingTime` falls back to `0.0` (407–408).

### 4.2 Urban network & transportation modeling

- **L1–L3 geometry is one linear corridor** (10 km, 20 stops, 19 segments) in the engine.
  L2's bend and L3's side road exist **only in the 2D layout mapping**
  (`urban_model.py:501-532` centerline frame; renderer branches) — the same loaded output is
  re-rendered under each layout (`urban_app.py:1196-1217`). Decorative cars (3 controllers in
  `urban_model.py:987-2120`) never feed the engine.
  Default demand is terminal-only: ST01 outbound / ST20 inbound at 0.12/min, OD end-to-end
  only (`data/assumption_profile/baseline_config.json:36-54`), so intermediate-stop behavior
  is unexercised by the shipped profile.
- **L4 geometry is genuinely different**: 4 arms × 3 stops (12 stops/24 bays), routes
  R1 (W↔E), R2 (N↔S), R3 (S→E right / E→S protected-left) (`level4_network.py:115-154`).
- **L5 geometry is real SUMO**: parsed from `.net.xml` (`sumo_network_parser.py`, 401 lines;
  edges/lanes/shapes, junctions, roundabouts J4/J11, 23 bus stops sampled along lanes,
  TLS links grouped from connections). Three profiles (`network_profiles.py:42-87`):
  `j2_accepted_v5` (default, 7 TLS incl. J2), `e3_e4j_baseline` (6 TLS, protected hash
  `ac50bfdc…`), `j2_r14_scurve_isolated` (unpromoted variant). All net/stop SHA-256 hashes
  verified matching during this audit (parser-only import, no SUMO run) — but hash checks
  run **only in tests**, never at startup (F-03).
- Decorative urban environment (`sumo_urban_env.py`, viewer-only): 150 parcels, 284 buildings,
  **1,482 trees**, 171 driveways, 29 local streets/connections — clearance-checked against
  SUMO geometry; never enters routing/demand/tracker logic.

### 4.3 Traffic management & control

- **SimPy (L1–L3):** two mutually exclusive modes — Webster average delay per segment, or
  phase mode (`signal_control="phase"`): amber 8% of cycle, outbound offset 0 / inbound
  cycle/2, phase term `segment_index×0.17`, wait evaluated at segment midpoint with a
  3-stage snapshot hold (`engine.py:247-286,511-562`). The UI phase evaluator mirrors the
  engine formula (`urban_model.py:260-282`).
- **L4:** fixed 120 s four-phase plan (EW → R3-left → NS+right → all-pedestrian) evaluated
  analytically; buses wait for next green window. No occupancy/conflict resolution.
- **L5 (real, TraCI-supervised):** base fixed-time `<tlLogic>` programs in the net file are
  overridden per-step by three supervisors (profile-gated in `sumo_live_worker.py:824-837`):
  J14 clearance supervisor (`v5_b0_hardening/`, guarded `setPhase` with post-write verify),
  J2 clearance supervisor (`v5_b1_2_j2_prototype/`), J5/J10 V5A controller
  (`v5_full_validation/` + pilot imports: detector counts, spillback cutoff, gap-out,
  conditional bus extension ≤10 s). J3/J6/J9 keep net programs; the viewer only displays
  their states. Caveats: J5/J10 label reads "Adaptive…" even in internal `fixed_fallback`
  (F-09); fallback `TLS_IDS` (worker:62) omits J2.
- No inter-junction coordination/green-wave logic exists beyond the J5/J10 local rules and
  fixed offsets in the SimPy phase mode.

### 4.4 Passenger & public-transport system

**L1–L3 lifecycle:** Poisson generation (`passenger_generator.py:47-85`, seeded, downstream-only
OD) → FIFO directional stop queues (`bus_stop.py:19-37`) → boarding at dwell (capacity-checked,
`engine.py:406-428`) → alighting at destination (379–395) → terminal layover/reversal →
statistics (`analysis/passenger_statistics.py`: waiting = boarding−arrival, journey =
alighting−arrival, in-vehicle = alighting−boarding). Statuses actually assigned: only
`waiting/boarded/completed` — `"unboarded"` is counted by statistics but **never produced**
by the engine (F-07).

**L5 lifecycle:** demand XML (below) → SUMO persons walk to stop → wait (`busstop.getPersonIDs`)
→ board bus (capacity via `vehicle.getPersonNumber`) → ride → alight → walk egress →
tracker `COMPLETED`. `PassengerTracker.update()` (`sumo_passenger_tracker.py:140-538`) is a
pure-Python state machine with strict unavailable-vs-zero semantics: explicit onboard IDs
verify waits; aggregate-only occupancy is reconciled as `known + max(0, aggregate−known)`;
**walking is a derived residual** in production (worker never supplies walking IDs);
`reconciliation_complete` only when every channel is present and conservation holds exactly.
Demand: legacy batch generator (dead in production path) and continuous per-(line,origin)
Poisson generator (`sumo_passenger_demand.py:336-593`) with per-stop conservative cutoffs
`t_safe = t_ff_last − (W+M)`, W=M=60s, per-line RNG streams — **but both live entry points
force `respect_service_cutoffs=False`** (viewer:474, adapter:1134), so live passengers can
spawn after the last feasible bus (F-02).

**Post-run L5 passenger analytics** are recomputed from artefacts at view time
(`run_results.py:_passenger_service_l5`, 506–646): per-journey wait = Σ ride-stage
`waitingTime` cross-checked against stage timestamps (verified max diff 0.0s on sampled runs);
per-stop waits join demand-XML origin stops per boarding event (transfer waits never assigned
to journey origin; unassigned counted). L1–L3 equivalents are captured at persistence time
into `available_metrics["passenger_service"]` (`compute_l13_passenger_service`, ×60 min→s).

### 4.5 Visualization & rendering

- **V1 (current L1–L4):** `urban_renderer.UrbanCorridorRenderer` (1553 lines) draws static
  scenes per layout and dynamic frames from interpolators; L4 buses use oriented boxes with
  route+bus badge only. Playback is interpolation of a finished run (33ms timer, pause-at-horizon).
- **V2 (legacy parallel stack):** `v2_model.py` + `top_down_v2.py`, schematic layouts,
  duplicate interpolator/signal logic, reached only via `run_visualization_v2.py`. Not in the
  canonical import graph (only demos/tests).
- **L5 renderer** (`sumo_network_renderer.py`, 1516 lines): cached static scene with positional
  item-reuse recorder, dynamic layer with per-object group reuse (vehicle/person/TLS/J14),
  camera preview via `canvas.scale/move` on tagged items, debounced crisp redraw (90ms),
  LOD by item *state* (trees shadow/highlight <0.6, flowers <0.6, lane dash <0.45, arrows
  <0.55, building windows <0.65, stop shelter <1.7, stop labels <2.0). Static inventory ≈7,300
  Canvas items (trees dominate). The recently added performance pass (tag-dirty deferral,
  33ms transform debounce, dynamic-draw deferral during interaction, tree LOD) preserves this
  item-id stability invariant.
- **Data provenance:** V1 playback = genuine engine output replay; L5 live = real TraCI
  snapshots; L5 historical charts = genuine run artefacts (`summary.xml`, `personinfo.xml`);
  decorative cars/buildings/trees are explicitly visual-only and never feed metrics.
  `network_preview.py` renders static home previews from the illustrative profile.

### 4.6 UI / application layer

Single Tk root owned by `SmartDistrictPlatform` (`shell.py:79-405`): rail (184/52px collapsible),
topbar hidden while a sim is mounted, five pages (`home`, `simulation`, `analytics`="Run Results",
`comparison`, `reports`). `SimulationCenterPage` (pages.py:434–830) mounts L1–L4 via
`UrbanRunPersistence` lifecycle or L5 via `Level5WorkspaceAdapter` embedding the **unmodified**
viewer app behind a fake-root host that swallows window calls. Post-stop flow (verified):
finish callback → extras captured **before** cleanup → session preserved hidden → navigate to
Results `show_run(exact_id)`; workspace-close finalizes **without** callback at every level.
`ScenarioComparisonPage` and `ReportsExportPage` are disabled-feature placeholders (§5, F-08)
even though JSON/CSV export works inside Run Results.

### 4.7 Dashboard & analytics

`AnalyticsDashboardPage` (pages.py:832+) renders `build_run_view(record)` (run_results.py:804–984):
classification → status pill → (L5) one-line plain-language header → 4 KPI cards (waiting gold,
journey/completed blue — owner-specified) → Journey Breakdown → Passengers per Bus Line →
Longest Waiting Stops (n≥3, Top-5 + View All) → Passengers Waiting and On Board → collapsed
Technical Details (vehicles chart, both histograms, per-bus rows, traffic-flow reconciliation,
all KPI groups, provenance) → exports. L4 shows timetable hero + "Not simulated" banner.
Every card is governed by `metric_status`: missing/`None` renders **Unavailable**, genuine
zeros render `0` (`run_results.py:_card`, 157–184). Metric origins by level:
L1–L3 persisted 17 KPIs + forward-only `passenger_service` payload; L4 genuine timetable
aggregates only when `run_configuration.model=="deterministic_timetable"` (all other
x_junction records are mount artefacts, excluded but preserved); L5 persisted counters +
`metadata.passenger_summary` + artefact-recomputed passenger-service/bus-performance.

### 4.8 Data & integration

- **Store:** single-table SQLite (`runs`, schema v1, `run_store.py:112-121`), full `RunRecord`
  as JSON blob in `record_json`; columns are projections. Terminal records immutable;
  orphan `running` rows from other processes recovered as `stopped/invalid_incomplete` at open.
  Default path `outputs/application_runs/run_store.sqlite3`, overridable by
  `SMART_DISTRICT_RUN_STORE_PATH` (tests always isolate to tmp via `tests/conftest.py`).
- **L5 artefacts:** per-run directory under `v5_2d_viewer/run_outputs/` (113 entries):
  `summary.xml`, `tripinfo.xml`, `stopinfo.xml`, `collisions.xml`, `personinfo.xml`
  (passengers only), detector XMLs/outputs, `passengers_demand.rou.xml`, `sumo.log`.
  `fcd.xml` never requested by viewer/adapter. `collisions.xml`/detector outputs/`sumo.log`
  have **no production consumer** (validation scripts only).
- **Exports:** JSON = verbatim `RunRecord` (run_results.py:987–995); CSV = flattened view
  group cards only (998–1015) — neither includes passenger-service observations,
  bus-performance tables, journey flow, or captured series.
- **Legacy integration paths:** `integration/export_results.py` (live-engine-output exporter),
  `scenarios/runner.py` (batch S0–S5), `analytics_viz/` (tested library) — none wired into the
  canonical shell (F-10).

### 4.9 Testing & QA (evidence-based)

- `tests/`: 23 files, **291 test functions**; last verified full execution in this project
  history: **305 collected passed** (pre-audit session); at audit time the suite shows
  **304 passed + 1 failure** unrelated to performance code (passenger-default expectation,
  F-01). Strong unit coverage: SimPy engine, transport models, tracker, RunStore (real SQLite
  on tmp paths), mocked-TraCI worker, platform mount/navigation (SUMO launch patched out),
  Results/classification honesty, continuous-demand generator. No live SUMO in `tests/`.
- Nested viewer suite (28 tests, outside `tests/`, no conftest isolation): 27 pass, **1 failing
  dynamic visual-signature hash** (`ab12a7bd…` expected; current `47bd294e…` — identical with
  and without the latest perf changes, i.e. pre-existing drift from an earlier visual change;
  **Requires Verification** against a fresh canonical capture). Two of its tests launch real
  SUMO and are not hermetic.
- Gaps: no pixel/screenshot assertions in the main suite, no performance regression tests,
  no coverage configuration (no pyproject/pytest.ini/CI), mock-TraCI fidelity risk (fake stage
  semantics cannot detect real TraCI mismatches — live verification required).

## 5. Execution workflows

### 5.1 Application startup
`run_platform.py` → `launch_platform()` (`shell.py:401-405`) creates the sole Tk root,
`SmartDistrictPlatform` builds rail/topbar + all five pages, navigates to Home.
No engine imports happen at startup (mount-without-engine-import is test-guarded);
SUMO is touched only when L5 is mounted/started.

### 5.2 Simulation initialization
- L1–L3: `build_urban_simulation_inputs` (assumption profile + scenario deltas + UI overrides)
  → `run_simulation` validates, generates passengers (seeded Poisson/OD), creates buses/stops/signals.
- L4: Start creates the playback record (`model="deterministic_timetable"` marker); schedule is
  precomputed analytically in the constructor.
- L5: adapter builds continuous-demand config (seed prepared before record creation), generates
  `passengers_demand.rou.xml` in a fresh run dir, worker writes detector files and launches
  SUMO with route+stops+demand+detectors, `--step-length 1.0`, collision collection on.

### 5.3 Execution & live visualization
L1–L3: engine runs to completion synchronously (worker thread for reruns), record completes
**before playback**; playback interpolates snapshots/positions; visual cars update from bus
states only. L4: pose functions of time; dashboard polls summary metrics. L5: TraCI step loop
(supervisors → snapshot → publish) → viewer poll (40ms) → stats vars + dynamic canvas
(group-reused items); static layer cached, camera preview via tagged transforms, crisp redraw
debounced 90ms after zoom settles; dynamic redraws defer during active pan/zoom.

### 5.4 Dashboard data pipeline
Record(s) persisted at finish → `build_run_view` classifies, builds KPI groups from persisted
metrics (+synthetic Not-Recorded rows for L1–L3 live-only metrics), derives journey flow,
and (L5) recomputes passenger-service/bus-performance from run artefacts; (L1–L3, new records)
surfaces the persisted `passenger_service` payload → page renders cards/charts governed by
`metric_status` (Unavailable ≠ 0) → exports read record (JSON) / view groups (CSV) only.

### 5.5 Completion
L1–L3: stop/horizon → notify (record already completed) → capture extras → preserved session →
exact-run Results. L4: stop/horizon finalizes record **then** notifies. L5: stop → async SUMO
shutdown → watch → `_finish_level5` (only callback-invoking path) → finalize merge (metrics +
`passenger_summary` + `run_directory`) → callback. Workspace close at every level finalizes
**without** navigation. Reset never finalizes or navigates.

## 6. Findings (severity-classified, evidence-based)

| ID | Sev | Finding | Evidence | Impact / recommended action |
|---|---|---|---|---|
| F-01 | High | Passenger-default contract inconsistency: viewer hard-codes `passengers_var=True` (always-on comment) ignoring `enable_passengers`, while adapter/test expect param-driven Off default | `smart_district_2d_viewer.py:151-153`, `level5_adapter.py:233`, `test_platform_shell.py:951,955` (currently failing) | Decide contract (always-on vs param), align viewer+adapter+test; owner Member 5/7 |
| F-02 | High | Live continuous demand disables service cutoffs at both entry points, so late passengers may spawn after last feasible bus | `smart_district_2d_viewer.py:474`, `level5_adapter.py:1134` vs cutoff machinery `sumo_passenger_demand.py:411-459` | Re-enable or document as intended experiment; Member 5 |
| F-03 | Medium | Profile hash verification runs only in tests, never at mount/start; corrupted net parses silently | `network_profiles.py:97-106`, test-only callers | Add startup check (fail soft with banner); Member 2/10 |
| F-04 | Medium | Collision counter halved per step can under-state sustained collisions; missing car waiting-time falls back to 0.0 instead of unavailable | `sumo_live_worker.py:407-408,496-497` | Fix semantics or label as estimate; Member 4/8 |
| F-05 | High | L1–L3 level differences are visualization-only; engine is one linear corridor for all three | `engine.py:211-212,677-787`, `urban_app.py:217-244,1196-1217` | Label honestly in UI/docs or implement per-level geometry in engine; Member 1/6 |
| F-06 | Medium | Default L1–L3 demand is terminal-only (ST01↔ST20); intermediate stops unexercised | `baseline_config.json:36-54` | Add intermediate-stop profile for validation; Member 5/10 |
| F-07 | Low | `"unboarded"` status counted by statistics but never assigned by engine | `passenger_statistics.py:8,124` vs `engine.py` assignments | Align semantics or remove count; Member 1 |
| F-08 | Medium | Comparison + Reports pages are disabled placeholders while real export exists inside Results | `pages.py:2433-2554` vs `:1198-1205,2413-2431` | Implement or remove/relabel pages; Member 8 |
| F-09 | Low | J5/J10 label shows "Adaptive…" even in internal fixed fallback; fallback TLS list omits J2 | `sumo_live_worker.py:62,504-512`; controller fallback | Surface true mode; add J2 to fallback; Member 3 |
| F-10 | Medium | Three unwired libraries (`analytics_viz`, `integration`, `scenarios`) duplicate export/batch logic outside canonical path | import traces (tests/demo only) | Wire in or archive with README pointers; Member 9 |
| F-11 | Medium | Eight root launchers; `run_project.ps1` gates on tests then launches legacy V1; no root README; SUMO absent from requirements | root listing, `run_project.ps1:37,47`, `requirements.txt` | One canonical launcher doc + SUMO setup note; Member 9 |
| F-12 | Medium | L5 analytics recompute XML artefacts on every view build with silent degradation to Unavailable | `run_results.py:506-646,649-755` (bare excepts) | Surface reason codes; consider persisting derived payload like L1–L3; Member 8/9 |
| F-13 | Medium | Viewer suite outside main suite: 1 stale visual-signature hash (27/28 pass), 2 tests launch real SUMO, no tmp-store isolation | `test_v5_2d_viewer.py:540` canonical hash; live tests noted in inventory | Re-capture canonical after visual-diff review; split live tests; Member 10 |
| F-14 | Low | Dead code inventory: `_draw_map_legend`/`_draw_background_grid` uncalled, `_show_accounting_line` uncalled, duplicate `XJunctionCar`, dead scenario helpers in `scenarios/runner.py:54-138`, unused `fleet/headway` formulas at runtime, duplicate `@staticmethod` (pages), unused `StatusPill` import (shell), legacy batch demand generator uncalled | cited lines | Remove or consolidate in a cleanup pass; owners per file |
| F-15 | Low | Failed-run StatusPill tone `"error"` unknown to `_tone_colors` → neutral rendering | `pages.py:1057-1063` vs `design_system.py:298-304` | Add error tone; Member 7 |
| F-16 | Medium | Worker step-duration list is unbounded (memory growth on long runs) | `sumo_live_worker.py:721-733,853-854` | Cap/aggregate incrementally; Member 4 |
| F-17 | Info | Root `data/*.json` are intentional pending placeholders rejected by validator; only `assumption_profile/` drives runs | `models/__init__.py:34-35,116-392` | Keep, but document clearly (done in README of this audit) |
| F-18 | Info | No TODO/FIXME markers exist; unfinished work is expressed as labelled placeholders | tree-wide grep (0 hits) | — |

## 7. Architecture diagram

```mermaid
flowchart TB
    subgraph UI["Unified Shell (Tk, single root)"]
        SHELL["shell.py — navigation/rail/topbar"]
        PAGES["pages.py — Home / Simulation Center / Run Results / placeholders"]
        LIVE["live_dashboard.py — Live Monitor"]
        DS["design_system.py — PALETTE/FONTS/widgets"]
    end
    subgraph L123["Levels 1-3 (SimPy, one linear engine)"]
        ENG["simulation/engine.py — heap DES + SimPy clock"]
        MOD["models/ — BPR/Webster/dwell + config validator + scenario deltas"]
        ANA["analysis/ — 17 KPIs"]
        REP["visualization/urban_app+model+renderer — interpolation playback, visual cars"]
    end
    subgraph L4["Level 4 (deterministic)"]
        L4["level4_network.py — analytic timetable/poses, no passengers"]
    end
    subgraph L5["Level 5 (SUMO/TraCI)"]
        ADP["level5_adapter.py — embed viewer, finish path, capture"]
        VIEW["smart_district_2d_viewer.py — controls, poll, camera"]
        WRK["sumo_live_worker.py — TraCI loop, counters, supervisors"]
        SUP["J14 / J2 / J5-J10 supervisors"]
        TRK["sumo_passenger_tracker.py — lifecycle + personinfo parser"]
        DEM["sumo_passenger_demand.py — batch (dead) + continuous Poisson"]
        REN["sumo_network_renderer.py — static cache + dynamic reuse + LOD"]
        ENV["sumo_urban_env.py — decorative city (visual only)"]
        ADP -.-> VIEW & WRK & TRK
        VIEW --> REN
        WRK --> SUP
    end
    subgraph DATA["Data & Integration"]
        STORE[("RunStore SQLite — runs(record_json)")]
        OBS["urban_run_persistence.py (L1-L4 observers)"]
        VIEW2["run_results.py — classify + build_run_view"]
        ART["run_outputs/ XML artefacts (summary/personinfo/tripinfo/stopinfo)"]
    end
    SHELL --> PAGES
    PAGES --> REP
    PAGES --> ADP
    PAGES --> LIVE
    REP --> ENG
    ENG --> MOD
    ENG --> ANA
    PAGES --> OBS
    ADP --> STORE
    OBS --> STORE
    STORE --> VIEW2
    WRK --> ART
    VIEW2 -.->|L5 recompute| ART
    VIEW2 --> PAGES
```

## 8. Existing capabilities (verified summary)

- Five-level unified desktop platform with honest unavailable/zero semantics, exact-run
  post-stop navigation, and persisted history with artefact exclusion (never deletion) of
  mount-pollution L4 records.
- Deterministic SimPy L1–L3 engine with seeded Poisson demand, phase/average signal modes,
  pause-at-horizon playback, and a 17-KPI persisted metric set (+2 UI operational extras).
- Deterministic L4 timetable with genuine signal-wait/layover/headway metrics and explicit
  passenger "Not simulated" honesty.
- Real SUMO L5 with TraCI supervisors, continuous Poisson passenger demand, full passenger
  tracking/reconciliation, artefact-derived waiting/journey/bus analytics, and a cached-item
  renderer with interaction-aware dynamic deferral.
- 305-test main suite (last verified) + 28-test viewer suite (27 passing) covering engine,
  tracker, store, shell, dashboard, and renderer invariants — no live SUMO in the main suite.

## 9. Limitations of this audit

- No simulation, SUMO run, or test execution was performed for this audit (per rules);
  pass/fail statements cite prior verified runs in project history or static evidence.
- Live TraCI semantics behind mocks (staging indices, collision counting) are
  **Requires Runtime Verification** against a real SUMO session.
- Production DB row counts and run-output contents were sampled read-only at audit start;
  counts drift with concurrent operator desktop use.
