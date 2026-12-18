# Retrospective 10-Member Task Distribution — Smart District Mobility Lab

> **Nature of this document.** This is a *retrospective responsibility allocation* for a
> completed project: it organises the **existing, verified implementation** into ten
> coherent work packages suitable for academic presentation. It is **not** a historical
> activity log — no commit history, meetings, or individual authorship is claimed or
> invented. Where a feature is incomplete, experimental, or library-only, that status is
> stated explicitly instead of being presented as delivered functionality.
>
> **Evidence base:** `docs/audit_10member/COMPLETE_PROJECT_ARCHITECTURE_AUDIT.md` and its
> companion reports (source-verified, with file/line citations), cross-checked against the
> current tree. No code was modified and no simulation/test was run for this document.

**Project in one paragraph.** A five-level urban transport simulation platform (single
Tkinter shell): Levels 1–3 share one SimPy discrete-event engine over a 10 km corridor
(levels differ in layout only); Level 4 is a deterministic analytic timetable with **no
passengers by design**; Level 5 runs real SUMO via TraCI with adaptive signal supervisors,
continuous Poisson passenger demand, full passenger tracking/reconciliation, and
artefact-derived analytics. Every finished run is persisted to SQLite and presented in a
results dashboard whose metrics distinguish *Unavailable* from genuine zero throughout.

---

## Member 1 — Simulation Engines & Core Modeling

**A. Assigned Project Area.** The two non-SUMO engines and the mathematical core:
the SimPy discrete-event engine for Levels 1–3 and the deterministic Level 4 timetable.

**B. Tasks and Responsibilities**
1. Design the prioritized discrete-event scheduler on a SimPy clock (event priorities 0–8).
2. Model bus/passenger/stop entities, FIFO queues, dwell, layover and direction reversal.
3. Implement segment travel time (free-flow × BPR congestion) and both signal-delay modes.
4. Encode the strict TASK-1 runtime contract (180 min, 0.5 min sampling, 20 stops, 10 km).
5. Build Level 4 schedule construction: fixed-cruise trips, next-green junction entry, poses.
6. Compute the 17 persisted KPIs and passenger statistics from raw engine output.

**C. Implemented Features.** Deterministic seeded runs; capacity-checked boarding/alighting;
phase-mode signal holding at segment midpoints; pause-at-horizon playback semantics;
L4 analytic trips/headways with passenger fields explicitly `None`.

**D. Technical Components.** `simulation/engine.py` (`run_simulation`, `PriorityEventScheduler`,
`_Simulation`), `simulation/bus.py`/`passenger.py`/`bus_stop.py`, `models/traffic.py` (BPR),
`models/signals.py` (Webster), `models/dwell_time.py`, `analysis/metrics.py`,
`analysis/passenger_statistics.py`, `visualization/level4_network.py`.

**E. Technical Contribution Description.** This package is the project's physics core:
a reproducible discrete-event engine whose event-priority discipline makes same-instant
arrivals, alighting, boarding and departures unambiguous, plus a closed-form timetable
engine for L4 whose every trip time is derivable by hand — deliberately trading microscopic
interaction for verifiability at these two levels.

**F. Integration With Other Components.** Engine output (`SimulationOutput` 7-key dict) feeds
Members 6/8/9; L4 `summary_metrics` feeds Members 6/8. Output-key changes are breaking
contracts owned jointly with Members 8/9.

**G. Demonstrable Results.** Seeded runs reproduce identical outputs; 17 KPIs persist per
record; L4 trip records show signal waits computed from the 120 s plan; engine tests
(`test_simulation_engine.py`, `test_passenger_statistics.py`) guard the invariants.

---

## Member 2 — Urban Network & Road Infrastructure

**A. Assigned Project Area.** All road-network geometry and data: corridor route data,
L4 stop/route definitions, SUMO network parsing, pinned network profiles, and the
decorative urban environment.

**B. Tasks and Responsibilities**
1. Author the illustrative assumption-profile datasets (config, route, scenario deltas).
2. Define L4 geometry: 12 stops, 3 routes (R1/R2/R3), 6-bus fleet, arm lengths.
3. Implement the SUMO `.net.xml`/`busStops.add.xml` parser (lanes, junctions, roundabouts, TLS links).
4. Pin three network profiles by SHA-256 (default, E3/E4-J baseline, isolated R14 variant).
5. Generate the visual-only streetscape (parcels, buildings, trees, driveways) with road-clearance checks.
6. Maintain pending-canonical `data/*.json` placeholders with validator rejection.

**C. Implemented Features.** Verified profile hashes (all match), 182-edge default network
(56 normal + 126 internal), 23 stops sampled along lanes, clearance-indexed decorative
environment (150 parcels, 284 buildings, 1,482 trees) that never enters routing logic.

**D. Technical Components.** `data/assumption_profile/*.json`, `data/*.json`,
`sumo_network_parser.py`, `network_profiles.py`, `sumo_urban_env.py`,
`visualization/level4_network.py` geometry constants, `visualization/urban_model.py` corridor geometry.

**E. Technical Contribution Description.** This package turns files into a city: it owns the
single source of geometric truth that the engines, signals, and renderers all consume, and
the integrity pins that make "the same network" a checkable claim rather than an assumption
(startup verification of the pins is future work — currently test-enforced only).

**F. Integration With Other Components.** Geometry feeds Members 1/3/4/6; profile changes
require re-verification with Members 6/10 (renderer baselines, detector bounds).

**G. Demonstrable Results.** Hash verification passes for all three profiles; parser counts
(20 junctions, 2 roundabouts, 23 stops) are test-asserted; environment clearance tests pass.

---

## Member 3 — Traffic Signals & Adaptive Traffic Control

**A. Assigned Project Area.** Every signal mechanism: SimPy average/phase delays, the L4
four-phase plan, SUMO fixed-time programs, and the three TraCI adaptive supervisors.

**B. Tasks and Responsibilities**
1. Implement Webster average-delay and phase-controlled waiting in the SimPy engine.
2. Synchronise the UI phase evaluator with the engine formula.
3. Design the L4 120 s plan (EW → protected-left → NS/right → pedestrian scramble).
4. Implement the J14 clearance supervisor with guarded, verified phase writes.
5. Implement the J2 clearance supervisor and the J5/J10 adaptive controller (detectors,
   spillback cutoff, gap-out, conditional bus extension, max-wait priority).
6. Generate per-run detector files; document which junctions are adaptive vs fixed per profile.

**C. Implemented Features.** Real per-step TraCI phase overrides (not decoration) at J14/J2/J5/J10;
J3/J6/J9 remain fixed-time; deterministic L4 signal waits; supervisor summaries exposed to the
live dashboard. Known honesty gaps: J5/J10 label can read "Adaptive" during internal fallback;
fallback TLS list omits J2.

**D. Technical Components.** `models/signals.py`, `simulation/engine.py` (247–286, 511–562),
`visualization/urban_model.py` (260–347), `level4_network.py` (157–232),
`v5_b0_hardening/j14_clearance_supervisor_hardened.py`,
`v5_b1_2_j2_prototype/j2_clearance_supervisor.py`,
`v5_full_validation/j5_j10_v5a_controller.py`, `sumo_live_worker.py` detector/stepping code.

**E. Technical Contribution Description.** This package progresses from textbook delay formulas
to safety-interlocked real-time control: supervisors override signal phases from live detector
data with post-write verification and fail-closed behaviour, while the analytic levels keep
signal timing closed-form and auditable to the second.

**F. Integration With Other Components.** Supervisors step inside Member 4's worker loop
(J14→J2→J5/J10 order); detector placement depends on Member 2 geometry; states feed Member 6
badges and Member 7's signal status.

**G. Demonstrable Results.** Hardening suites in `v5_b0_hardening/`, `v5_b1_2_j2_prototype/`,
`v5_b1_pilot/`; L4 signal-wait values reproducible from the published phase table;
transition auditing inside the J5/J10 controller.

---

## Member 4 — Vehicle Movement, Routing & Traffic Demand

**A. Assigned Project Area.** How vehicles move and are counted: SimPy segment travel and
scenario batching, and the SUMO live worker (TraCI loop, snapshots, counters, lifecycle).

**B. Tasks and Responsibilities**
1. Implement segment travel time (free-flow × BPR) and scenario traffic deltas (S0–S5).
2. Build the batch scenario runner (repeated seeded runs, S0-baseline comparison).
3. Implement the TraCI supervision loop: step-length control, speed/pause/stop, snapshot publishing.
4. Extract per-step snapshots (vehicles, TLS states, counters, bus-line status) atomically.
5. Maintain counter semantics (cumulative departed/arrived; instantaneous speed/wait means).
6. Guarantee verified SUMO shutdown/cleanup on stop, errors, and window close.

**C. Implemented Features.** Deterministic batch experiments; real SUMO runs with
fail-closed error snapshots (`FAULT_HALTED`, vehicles emptied); cumulative throughput
counters with conservation identity (inserted = arrived + in-network, verified on records);
bounded latest-snapshot publishing to the UI thread.

**D. Technical Components.** `simulation/engine.py` travel path, `models/traffic.py`,
`scenarios/runner.py`, `sumo_live_worker.py` (960 lines: `_worker_main`, counters 125–497,
`build_sumo_command` 578–647), `v5_b1_pilot/sumo_traci_runner.py`, scenario route files.

**E. Technical Contribution Description.** This package is the boundary between model and
external simulator: it turns SUMO's per-step TraCI state into a typed, thread-safe snapshot
contract the whole application consumes, with explicit semantics for every counter
(cumulative vs instantaneous) so downstream analytics never misread an average as a total.

**F. Integration With Other Components.** Snapshot contract feeds Members 5/6/7/8; supervisor
stepping order is shared with Member 3; finish metrics feed Member 9's persistence merge.

**G. Demonstrable Results.** Fake-TraCI snapshot/counter tests; supervised-run cleanup
verification; recorded runs whose counters satisfy the conservation identity exactly
(e.g. 349 = 296 + 47 + 6).

---

## Member 5 — Bus Operations & Passenger Management

**A. Assigned Project Area.** The complete passenger lifecycle on both engine families:
generation, waiting, boarding/alighting, capacity, tracking, reconciliation, and demand continuity.

**B. Tasks and Responsibilities**
1. Implement seeded Poisson passenger generation with OD destination choice (L1–L3).
2. Implement directional FIFO stop queues and capacity-checked boarding/alighting.
3. Implement continuous per-(line, origin) Poisson demand with conservative per-stop
   service cutoffs `t_safe` (library-level; live UI currently disables cutoffs — documented).
4. Implement the Level 5 passenger tracker: state machine, aggregate/people reconciliation,
   residual walking, conservation gating (unavailable ≠ zero throughout).
5. Implement the SUMO `personinfo.xml` parser and boarding-event stop assignment via demand XML.
6. Maintain the passenger-default contract (viewer always-on vs adapter parameter — open item F-01).

**C. Implemented Features.** End-to-end lifecycles on both engines; transfer waits attributed
to their own boarding stop (never the journey origin); artefact-derived waiting/journey
analytics cross-checked against stage timestamps (max diff 0.0 s on sampled runs);
retirement of the legacy batch generator from the production path (still present as library).

**D. Technical Components.** `simulation/passenger_generator.py`, `simulation/bus_stop.py`,
`sumo_passenger_demand.py`, `sumo_passenger_tracker.py` (tracker 140–538, parser 626–742),
`run_results.py` passenger-service builders (shared with Member 8).

**E. Technical Contribution Description.** This is the project's semantic core for public
transport: every passenger is an accountable individual from generation to arrival, with
conservation enforced at each step (`departed = walking + waiting + onboard + completed +
failed`) and explicit unknowns instead of invented boardings — the property that makes the
dashboard's waiting-time claims auditable.

**F. Integration With Other Components.** Observation channels come from Member 4's worker;
demand XML and personinfo artefacts feed Member 8's analytics; tracker summaries persist via
Member 9.

**G. Demonstrable Results.** Tracker scale tests (conservation at 100/500/1,000 passengers);
continuous-demand determinism/cutoff tests; sampled real runs with `reconciliation_complete`
and waiting distributions that sum exactly to the eligible population.

---

## Member 6 — Visualization & Rendering

**A. Assigned Project Area.** All canvas rendering: V1 corridor playback, the L5 static/dynamic
renderer, camera transforms, decorative traffic, and render performance.

**B. Tasks and Responsibilities**
1. Build corridor geometry mapping (straight/bent/T/X layouts) and playback interpolation.
2. Implement visual-only traffic (main-road, side-road, and X-junction car controllers).
3. Implement the L5 static-scene cache with positional Canvas-item reuse.
4. Implement the dynamic layer with per-object group reuse (vehicles, persons, signals, J14 badge).
5. Implement camera preview transforms with debounced crisp redraws and state-based LOD.
6. Tune interaction performance: dirty-flag tag handling, 33 ms transform debounce,
   dynamic-draw deferral during pan/zoom, hidden-detail LOD for trees/flowers.

**C. Implemented Features.** ~7,300-item static scene rendered from cache; dynamic items reused
by identity across frames; zoom/pan preview via tagged affine transforms; LOD by item *state*
(absence of recreation preserves item IDs across zoom thresholds — a tested invariant).

**D. Technical Components.** `visualization/urban_renderer.py`, `urban_model.py` (interpolators
701–2120), `sumo_network_renderer.py` (1516 lines: recorders 84–175/817–849, transforms 386–434,
static scene 833–981), `sumo_urban_env.py` drawing consumption, `network_preview.py`.
Legacy V2 (`v2_model.py`, `top_down_v2.py`) and matplotlib stills are separate, non-canonical stacks.

**E. Technical Contribution Description.** This package solves the rendering problem of a
decorated city at interactive rates: heavy static geometry is drawn once and reused by item
identity, live entities update in place, and camera motion is previewed by transforming
tagged items while a debounced crisp rebuild restores exact label/line metrics — all in
permanent Tkinter Canvas without external rendering dependencies.

**F. Integration With Other Components.** Consumes Member 1 interpolators / Member 4 snapshots;
camera handlers live in Member 7's viewer shell and call this package's transform/redraw APIs.

**G. Demonstrable Results.** Renderer lifecycle/LOD/id-stability tests (viewer suite 27/28;
one pre-existing visual-signature hash drift documented, F-13); headless captures of the
restored light map at 1326×663; interactive pan/zoom verified smooth enough for live use.

---

## Member 7 — User Interface & Application Development

**A. Assigned Project Area.** The unified desktop application: shell/navigation, page chrome,
simulation mounting, live viewer embedding, controls, and view-state lifecycle.

**B. Tasks and Responsibilities**
1. Build the single-root shell: collapsible rail, topbar, five-page navigation.
2. Implement Home (level selector + static previews) and Simulation Center (mount seam).
3. Embed the unmodified SUMO viewer behind a fake-root host with unified dark chrome.
4. Wire simulation controls: profile/scenario/speed, layer toggles, camera, demand row.
5. Implement the Live Monitor (instantaneous-only semantics; unavailable renders "—").
6. Own post-stop session preservation and the exact-run Results navigation contract.

**C. Implemented Features.** Five pages (Home, Simulation Center, Run Results functional;
Comparison/Reports are labelled placeholders); workspace-close suppression of navigation at
every level; demand controls bound to real viewer variables; passenger-mode label with traces.

**D. Technical Components.** `platform_shell/shell.py`, `pages.py` (shell pages),
`live_dashboard.py`, `design_system.py`, `workspace_theme.py`, `level5_adapter.py` (chrome),
`smart_district_2d_viewer.py` (toolbar/stats wiring).

**E. Technical Contribution Description.** This package makes five heterogeneous simulators
feel like one application: one navigation model, one lifecycle contract (mount → run →
finish-or-close → results-or-suppress), and one visual language — including the discipline
that leaving a page never silently kills a run or navigates without user intent.

**F. Integration With Other Components.** Owns callback signatures connecting Members 1/4/5
finish paths to Member 8's Results page; embeds Member 6's canvas inside Member 7 chrome.

**G. Demonstrable Results.** Shell/navigation/mount tests (SUMO launch mocked out),
post-stop contract tests, close-cleanup verification; screenshots of Home, Live, and Results.

---

## Member 8 — Dashboard, Statistics & Analytics

**A. Assigned Project Area.** Metric truth on screen: KPI catalogues, classification,
the Results page content (hero, charts, findings, Technical Details), and export semantics.

**B. Tasks and Responsibilities**
1. Define per-level KPI catalogues with honest unavailable/zero/not-simulated states.
2. Implement genuine-vs-artefact L4 classification (`model="deterministic_timetable"` rule).
3. Build the view-model: groups, journey flow, derived cohort rate (labelled derived),
   generated findings, and KPI cards for the gold/blue hero pairs.
4. Derive Level 5 passenger analytics from run artefacts (waiting/journey distributions,
   per-stop waits with sample counts, per-bus boardings/passenger-seconds).
5. Implement JSON (verbatim record) and CSV (view cards) exports with documented scope.
6. Maintain the unwired analytics libraries' disposition (tested libraries, not in shell path).

**C. Implemented Features.** Classification excludes mount-pollution L4 artefacts without
deleting them; every card traceable to a persisted field or named artefact derivation;
concise generated findings (L1–L4; not rendered for L5); Technical Details segregation of
diagnostics. Comparison page remains a placeholder (future work, not claimed here).

**D. Technical Components.** `platform_shell/run_results.py` (1015 lines),
AnalyticsDashboardPage section of `pages.py`, `analysis/metrics.py`,
`analysis/passenger_statistics.py`, `analytics_viz/` (library), `integration/export_results.py` (legacy).

**E. Technical Contribution Description.** This package turns stored records and XML artefacts
into accountable numbers: it refuses to mix cumulative with instantaneous values, cohort
completion with duration coverage, or measured with derived quantities — and labels each
such case on screen. That honesty discipline is the dashboard's main technical contribution.

**F. Integration With Other Components.** Consumes Member 9's store and Member 5's tracker/
artefact derivations; presents through Member 7's page shell; export formats are contracts
owned jointly with Member 9.

**G. Demonstrable Results.** Dashboard rendering tests (hero texts, chart presence, scroll
regions, toggle behaviour); sampled runs where histogram bins sum exactly to eligible
populations and per-stop means carry their sample counts.

---

## Member 9 — Data Management & System Integration

**A. Assigned Project Area.** Persistence, record lifecycle, artefact discoverability,
launchers/configuration, and overall integration coordination for the team.

**B. Tasks and Responsibilities**
1. Design the single-table SQLite run store (JSON-blob records, terminal immutability).
2. Implement per-level finish observers (complete/fail/L4 stop/cleanup-suppression paths).
3. Merge Level 5 finish data (metrics + passenger summary + run_directory pointer).
4. Define export formats and the store's env-var override used by tests.
5. Consolidate launchers into one canonical path (`run_platform.py`) and document setup.
6. Coordinate integration order and breaking-contract arbitration across members.

**C. Implemented Features.** Orphan recovery on open (other-process `running` → `stopped`);
additive forward-only `passenger_service` capture for L1–L3; exhaustive finish merging for
L5; exact-run navigation support (`last_finished_run_id`, finish callbacks).

**D. Technical Components.** `platform_shell/run_store.py`, `contracts.py`,
`urban_run_persistence.py`, `level5_adapter.py` finish path (1298–1398),
`run_results.py` exporters, root launchers, `requirements.txt`, `outputs/` layout.

**E. Technical Contribution Description.** This package is the system's memory and its
integration spine: one append-only record format, one finalize-once discipline per level,
and one canonical launch path — so twenty months of runs remain queryable and every other
member's outputs land in the same place with the same guarantees.

**F. Integration With hazards.** Owns `RunRecord`, snapshot, and view-dict contracts;
merge order (engines → data → UI → dashboard) and the evidence gate with Member 10.

**G. Demonstrable Results.** Store round-trip/immutability/recovery tests; persistence
lifecycle tests per level; sampled production records opening directly in Results.

---

## Member 10 — Testing, Validation & Quality Assurance

**A. Assigned Project Area.** Test strategy and evidence: unit/integration suites, baseline
governance, validation harnesses, and the rule that no claim ships without a named test or run.

**B. Tasks and Responsibilities**
1. Maintain tmp-store isolation for the whole main suite (`tests/conftest.py`).
2. Cover engines/models/tracker/store/shell/dashboard/renderer with unit and mocked-integration tests.
3. Govern protected baselines (E3/E4-J network hashes) and deterministic artifacts.
4. Run and record live-SUMO validation campaigns (supervisor hardening, demand acceptance).
5. Keep the nested viewer suite's scope honest (hermetic vs live-launch tests separated).
6. Track known failures transparently (passenger-default expectation, stale dynamic signature).

**C. Implemented Features.** 23 main-suite files (291 test functions; 305 collected executions
at last full verification, 304 passing with one unrelated passenger-default failure);
28-test viewer suite (27 passing); supervisor hardening suites; P2.4.1 controlled
validation harness; SHA manifests.

**D. Technical Components.** `tests/`, `smart_district_2d_viewer/test_v5_2d_viewer.py`,
`v5_b0_hardening/`/`v5_b1_2_j2_prototype/`/`v5_b1_pilot/` test modules,
`validate_p2_4_1.py`, root `*_SHA256_MANIFEST.csv`, `docs/` evidence chain (~50 reports).

**E. Technical Contribution Description.** This package converts engineering claims into
evidence: hermetic suites that cannot touch the production store, fake-TraCI contracts for
worker/supervisor logic, golden hashes for networks, and an explicit line between
unit-verified, mock-verified, and live-verified behaviour.

**F. Integration With Other Members.** Provides the acceptance gate for every other package;
owns suite layout disputes (e.g. viewer-suite isolation) with Member 9.

**G. Demonstrable Results.** Green suites as above; recorded live acceptance (continuous
demand: 55/55 completed, reconciliation true in 548/548 samples); baseline hashes verified
matching at audit time.

---

## Balance and boundary summary

- **No subsystem is omitted:** engines (1), networks (2), signals (3), vehicles/demand (4),
  passengers (5), rendering (6), UI (7), analytics (8), data/integration (9), QA (10).
- **Shared-file boundaries are explicit:** `pages.py` splits 7 (shell/pages) vs 8 (Results
  content); `run_results.py` splits 8 (view-model) vs 9 (export formats); the worker loop
  splits 3 (supervisor logic) vs 4 (loop/counters). Collaboration points are named per member.
- **Complexity is intentional, not equal:** Members 1/5/6/8 carry the deepest semantics;
  Members 2/9/10 carry breadth and gates. Every member owns at least one tested, demonstrable
  deliverable.
- **Honesty register (not claimed as delivered):** Comparison/Reports pages (placeholders),
  live demand cutoffs (library-only, disabled in UI), startup hash verification (test-only),
  L1–L3 per-level simulated geometry (layout-only), analytics_viz/integration wiring (libraries).
