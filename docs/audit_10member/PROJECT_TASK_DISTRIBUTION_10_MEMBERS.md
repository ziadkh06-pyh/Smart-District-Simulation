# Project Task Distribution — 10 Team Members

## Project Overview

Smart District Mobility Lab is a five-level urban transportation simulation platform
(single desktop application, Python/Tkinter). Levels 1–3 (Straight, Curved, T-Junction)
share one custom SimPy discrete-event engine over a 10 km, 20-stop corridor with three
different 2D layouts. Level 4 is a deterministic analytic timetable for a four-way
junction (3 routes, 6 buses, no passengers by design). Level 5 runs the real SUMO
microsimulator via TraCI: 14 junctions, 2 roundabouts, 23 bus stops, adaptive signal
supervision, continuous passenger demand, and full passenger tracking.

Every run is persisted to a SQLite run store and presented in a post-run Results
dashboard whose metrics distinguish measured, derived, and unavailable values.
The work below is the development allocation that produced this completed system,
organised by the actual architecture (evidence: `docs/audit_10member/`
architecture audit). It describes how the project was built, task by task —
it is not a future roadmap, and no task below claims functionality that does not exist.

---

## Team Task Distribution

### Member 1 — Simulation Engine and Core Modeling

**Main responsibility:** Build the two non-SUMO engines: the SimPy discrete-event core
(Levels 1–3) and the deterministic Level 4 timetable model.

**Development tasks**
1. Implement simulation initialization and time progression (prioritized event heap on a SimPy clock).
2. Implement bus, passenger, and bus-stop entities with FIFO directional queues.
3. Implement segment travel time (free-flow × BPR congestion) and dwell calculation.
4. Implement average-delay and phase-controlled signal waiting in the engine.
5. Encode the runtime contract (180 min horizon, 0.5 min sampling, 20 stops, 10 km) with validation.
6. Build the Level 4 analytic schedule: fixed-cruise trips, next-green junction entry, layovers.
7. Compute the 17 persisted KPIs and passenger statistics from raw engine output.

**Features covered:** seeded deterministic runs; capacity-checked boarding/alighting;
phase-mode holding at signal midpoints; pause-at-horizon output contract
(`metadata/passengers/buses/events/positions/queues/segment_traversals`); L4 trip/headway
records with passenger fields explicitly unavailable.

**Relevant files & technologies:** `simulation/engine.py`, `bus.py`, `passenger.py`,
`bus_stop.py`, `passenger_generator.py`; `models/traffic.py`, `models/signals.py`,
`models/dwell_time.py`, `models/route.py`; `analysis/metrics.py`,
`analysis/passenger_statistics.py`; `visualization/level4_network.py`. Python, SimPy.

**Expected output:** a deterministic engine whose same-seed output is byte-stable,
plus the L4 timetable engine whose trip times are reproducible by hand.

---

### Member 2 — Road Network and Infrastructure

**Main responsibility:** Define the city's geometry as data — corridor datasets,
Level 4 geometry, SUMO network parsing, pinned profiles, and the decorative streetscape.

**Development tasks**
1. Configure road connections and intersection topology for the 10 km corridor (19 segments, 20 stops).
2. Author the assumption-profile datasets (baseline config, route data, scenario deltas).
3. Define Level 4 geometry: 12 stops on four arms, routes R1/R2/R3, 6-bus fleet.
4. Implement SUMO `.net.xml` parsing (lanes, edges, junctions, roundabouts, bus stops, TLS links).
5. Pin three network profiles by SHA-256 and verify geometry counts (20 junctions, 23 stops).
6. Generate the visual-only urban environment (parcels, buildings, trees, driveways) with road-clearance checks.

**Features covered:** verified profile integrity (all hashes match); clearance-checked
decorative layer (150 parcels, 284 buildings, 1,482 trees) that never enters routing logic;
pending-canonical `data/*.json` placeholders rejected cleanly by the validator.

**Relevant files & technologies:** `data/assumption_profile/*.json`, `data/*.json`,
`sumo_network_parser.py`, `network_profiles.py`, `sumo_urban_env.py`,
`visualization/urban_model.py` (geometry), `visualization/level4_network.py` (definitions).

**Expected output:** one geometric source of truth consumed by every engine and renderer,
with tamper-evident network files.

---

### Member 3 — Traffic Signal Control

**Main responsibility:** Every signal mechanism, from textbook delay formulas to real-time
TraCI phase supervision at three adaptive junctions.

**Development tasks**
1. Implement Webster average-delay calculation for the SimPy engine.
2. Implement phase-controlled signal waiting (amber fraction, directional offsets, midpoint evaluation).
3. Synchronise the UI signal-phase evaluator with the engine formula.
4. Design the Level 4 120 s four-phase plan including protected-left and pedestrian scramble.
5. Implement the J14 clearance supervisor with guarded, verified phase writes.
6. Implement the J2 clearance supervisor and the J5/J10 adaptive controller (detector counts,
   spillback cutoff, gap-out, conditional bus extension, max-wait priority).
7. Generate per-run detector files from profile bounds/templates.

**Features covered:** adaptive supervision at J14/J2/J5–J10 over fixed-time net programs
(J3/J6/J9 stay fixed); deterministic L4 signal waits; supervisor summaries surfaced to the
live dashboard (J5/J10 fallback labelling is a known cosmetic gap).

**Relevant files & technologies:** `models/signals.py`, `simulation/engine.py` (phase mode),
`visualization/urban_model.py` (260–347), `level4_network.py` (157–232),
`v5_b0_hardening/j14_clearance_supervisor_hardened.py`,
`v5_b1_2_j2_prototype/j2_clearance_supervisor.py`, `v5_full_validation/j5_j10_v5a_controller.py`,
`sumo_live_worker.py` (detectors/stepping). TraCI, lane-area detectors.

**Expected output:** signals that are provably safe under test (no conflicting greens) and
whose L4 timings any examiner can recompute from the published phase table.

---

### Member 4 — Vehicle Movement, Routing and Traffic Demand

**Main responsibility:** How vehicles move and are counted — SimPy segment travel inputs,
scenario batching, and the SUMO live worker (TraCI loop, snapshots, counters, lifecycle).

**Development tasks**
1. Apply scenario deltas to segment volumes/capacities and run seeded S0–S5 batches.
2. Implement the TraCI step loop with speed control, pause/resume, and supervised shutdown.
3. Extract per-step snapshots: vehicle poses, TLS states, cumulative departed/arrived counters.
4. Maintain counter semantics (cumulative throughput vs instantaneous speed/wait means).
5. Publish thread-safe latest-only snapshots to the UI poll loop.
6. Verify SUMO process cleanup on stop, error, and window close.

**Features covered:** batch experiments with S0-baseline comparisons; real SUMO runs whose
counters satisfy inserted = arrived + in-network exactly; fail-closed error snapshots.

**Relevant files & technologies:** `scenarios/runner.py`, `models/__init__.py` (deltas),
`sumo_live_worker.py`, `v5_b1_pilot/sumo_traci_runner.py`, scenario route files
(`routes_S{1..4}_*.rou.xml`). Python threading, TraCI.

**Expected output:** a snapshot contract (`LiveSimulationSnapshot`) that every other
subsystem can consume without knowing TraCI exists.

---

### Member 5 — Bus Operations and Passenger Management

**Main responsibility:** The complete passenger lifecycle on both engines — generation,
waiting, boarding/alighting, tracking, reconciliation, and demand continuity.

**Development tasks**
1. Implement seeded Poisson passenger generation with OD destination choice (Levels 1–3).
2. Implement FIFO stop queues and capacity-checked boarding/alighting with dwell accounting.
3. Implement continuous per-(line, origin) Poisson demand with per-line RNG streams.
4. Implement conservative per-stop service cutoffs `t_safe` (library feature; live UI currently runs with cutoffs disabled — documented behaviour gap).
5. Implement the Level 5 passenger tracker state machine with conservation reconciliation.
6. Implement the SUMO `personinfo.xml` parser and per-boarding-stop wait assignment via demand XML.
7. Derive post-run passenger analytics: waiting/journey distributions and per-stop waits with sample counts.

**Features covered:** end-to-end lifecycles; transfer waits attributed to their own boarding
stop; walking as a derived residual when no explicit channel exists; reconciliation gating
(unknown is labelled unknown, never guessed as boarded or zero).

**Relevant files & technologies:** `simulation/passenger_generator.py`, `simulation/bus_stop.py`,
`sumo_passenger_demand.py`, `sumo_passenger_tracker.py`, `run_results.py` (passenger-service builders).

**Expected output:** passenger accounting that always balances — departed equals the sum of
end states — verified on recorded runs (e.g. 55/55 completed, reconciliation true throughout).

---

### Member 6 — Visualization and Rendering

**Main responsibility:** All canvas rendering — corridor playback, the Level 5 static/dynamic
renderer, camera interaction, and render performance.

**Development tasks**
1. Build corridor geometry mapping (straight, bend, T, X layouts) from simulation distance.
2. Implement playback interpolation of bus poses, queues, and signal holds.
3. Implement visual-only decorative traffic controllers (main road, side road, X-junction).
4. Implement the Level 5 static-scene cache with positional Canvas-item reuse.
5. Implement the dynamic layer with per-vehicle/person/signal group reuse.
6. Implement camera preview transforms, debounced crisp redraws, and state-based level-of-detail.
7. Tune interaction performance: deferred tag ordering, 33 ms transform debounce,
   dynamic-draw deferral during pan/zoom, hidden-detail tree LOD at far zoom-out.

**Features covered:** ~7,300-item static scene drawn once and reused; dynamic items updated
in place; item identities stable across zoom thresholds (test-guarded); restored light map
with no legend overlay.

**Relevant files & technologies:** `visualization/urban_renderer.py`, `urban_model.py`
(interpolators/controllers), `sumo_network_renderer.py`, `sumo_urban_env.py` (drawing side),
`network_preview.py`. Tkinter Canvas only.

**Expected output:** smooth pan/zoom over a decorated city, with full detail at normal/close
zoom and graceful simplification only at far zoom-out.

---

### Member 7 — User Interface and Application Development

**Main responsibility:** The unified desktop application — shell, navigation, level mounting,
live viewer chrome, controls, Live Monitor, and view-state lifecycle.

**Development tasks**
1. Build the single-root shell with collapsible rail, topbar, and five-page navigation.
2. Implement Home (level selector with static network previews) and Simulation Center (mount seam).
3. Embed the unmodified SUMO viewer behind a fake-root host with unified dark chrome.
4. Wire simulation controls: profile/scenario/speed, layer toggles, camera buttons, demand row
   (from/until seconds, per-line rates, profile, seed) bound to real viewer variables.
5. Build the Live Monitor with instantaneous-only semantics ("—" when unavailable).
6. Implement post-stop session preservation and exact-run Results navigation, with
   workspace-close suppression at every level.

**Features covered:** one Tk root for the whole platform; no engine import at shell import;
stop/completion lands on the exact run's Results while Back returns to the preserved session.

**Relevant files & technologies:** `platform_shell/shell.py`, `pages.py` (shell pages),
`live_dashboard.py`, `design_system.py`, `workspace_theme.py`, `level5_adapter.py` (chrome),
`smart_district_2d_viewer.py` (vars/controls). Tkinter/ttk.

**Expected output:** one coherent application in which five simulation levels share
navigation, lifecycle, and visual language.

---

### Member 8 — Dashboard, Statistics and Analytics

**Main responsibility:** Metric truth on screen — KPI catalogues, record classification,
the Results page, generated findings, charts, and export semantics.

**Development tasks**
1. Define per-level KPI catalogues with honest states (available / unavailable / not simulated).
2. Implement genuine-vs-artefact Level 4 classification from the timetable marker.
3. Build the view-model: journey flow, derived cohort-completion rate (labelled derived),
   duration-coverage statements kept separate from cohort completion.
4. Derive Level 5 analytics from artefacts: waiting/journey distributions, per-stop waits
   with sample counts, per-bus boardings and passenger-seconds.
5. Build the Results page sections: gold/blue KPI cards, Journey Breakdown, Passengers per
   Bus Line, Longest Waiting Stops (n≥3, Top-5 + View All), dynamics, Technical Details.
6. Implement JSON (verbatim record) and CSV (view cards) exports via save dialogs.

**Features covered:** genuine zeros preserved, missing metrics shown as Unavailable;
Level 4 passenger metrics explicitly "Not simulated"; Technical Details segregates all
diagnostics behind one collapsed toggle. (Scenario Comparison is a labelled placeholder —
not claimed as delivered.)

**Relevant files & technologies:** `platform_shell/run_results.py`, Results section of
`platform_shell/pages.py`, `analysis/metrics.py`, `analysis/passenger_statistics.py`,
`analytics_viz/` (tested library, unwired), `integration/export_results.py` (legacy path).

**Expected output:** a dashboard whose every number can be traced to a persisted field
or a named artefact derivation.

---

### Member 9 — Data Management and System Integration

**Main responsibility:** Persistence, record lifecycle, artefact discoverability,
launchers/configuration, and integration coordination across the team.

**Development tasks**
1. Design the SQLite run store (single-table JSON-blob records, terminal immutability, orphan recovery).
2. Implement finish observers for Levels 1–4 (complete/fail, additive passenger-service capture).
3. Implement the Level 5 finish merge (metrics + passenger summary + run_directory pointer).
4. Define the env-var store override that keeps tests out of the production store.
5. Consolidate launchers around the canonical `run_platform.py` path; document prerequisites.
6. Coordinate contracts (record, snapshot, view dict) and merge order across members.

**Features covered:** every finished run queryable months later; Level 5 artefacts
discoverable from the record alone; exports byte-stable for unchanged inputs.

**Relevant files & technologies:** `platform_shell/run_store.py`, `contracts.py`,
`urban_run_persistence.py`, `level5_adapter.py` (finish path), root launchers,
`requirements.txt`, `outputs/` layout. SQLite, JSON.

**Expected output:** one append-only history that all levels write and the dashboard reads.

---

### Member 10 — Testing, Validation and Quality Assurance

**Main responsibility:** Evidence standards — suites, fixtures, baseline governance,
live-validation campaigns, and the rule that no claim ships without a named test or run.

**Development tasks**
1. Isolate the main suite with per-test temp stores (`tests/conftest.py`) so production data is never touched.
2. Cover engine, models, tracker, store, shell, dashboard, and renderer with unit and mocked-integration tests.
3. Govern protected baselines (E3/E4-J network hashes) and deterministic artifact checks.
4. Run/harden supervisor suites against fake TraCI; plan live-SUMO smoke verification separately.
5. Maintain the nested viewer suite (renderer lifecycle, zoom-LOD id stability, camera coalescing).
6. Record acceptance evidence (validation harness, demand-acceptance run, hash manifests) in `docs/`.

**Features covered:** 305 collected main-suite executions at last full verification
(304 passing; one unrelated passenger-default expectation currently failing and tracked);
viewer suite 27/28 (one pre-existing visual-signature drift). Known gaps are documented
in the audit (F-01, F-13), not hidden.

**Relevant files & technologies:** `tests/` (23 files), `test_v5_2d_viewer.py`,
supervisor hardening suites, `validate_p2_4_1.py`, root `*_SHA256_MANIFEST.csv`, pytest/Tk test harness.

**Expected output:** a green, hermetic regression gate plus an evidence chain a reviewer
can re-run or inspect without trusting anyone's word.

---

## Summary Table

| Member | Assigned Tasks | Main Project Component | Technologies |
|---|---|---|---|
| 1 | DES engine (heap/SimPy), entities & queues, BPR+dual signal modes, runtime validation, L4 timetable, 17-KPI computation | Simulation engines & core modeling | Python, SimPy, analytic timetable math |
| 2 | Corridor datasets, L4 geometry, SUMO net parser, 3 SHA-256-pinned profiles, decorative environment, clearance checks | Road network & infrastructure | JSON, SUMO `.net.xml`, XML parsing, spatial index |
| 3 | Webster/phase delays, L4 120 s plan, J14/J2 supervisors, J5/J10 adaptive controller, detector generation | Traffic signal control | TraCI phase overrides, lane-area detectors |
| 4 | Segment travel & scenario batches, TraCI live loop, snapshot/counter extraction, verified shutdown | Vehicle movement, routing & traffic demand | SUMO/TraCI, threading, frozen dataclasses |
| 5 | Poisson generation (both engines), boarding/alighting, continuous demand + cutoffs, tracker reconciliation, personinfo parsing | Bus operations & passenger management | Poisson processes, state machines, XML |
| 6 | Playback interpolation, visual traffic controllers, static cache, dynamic reuse, camera transforms, LOD & interaction tuning | Visualization & rendering | Tkinter Canvas, item recorders, affine transforms |
| 7 | Shell & navigation, Home/Simulation Center, viewer embedding, demand controls, Live Monitor, post-stop lifecycle | User interface & application layer | Tkinter/ttk, fake-root embedding, trace binding |
| 8 | KPI catalogues, L4 classification, view-model, artefact analytics, KPI cards/charts/findings, JSON/CSV exports | Dashboard & analytics | Tk Canvas charts, derived-metric labelling |
| 9 | SQLite store, finish observers, L5 finish merge, launchers/setup, integration coordination | Data management & integration | SQLite, JSON, observer pattern |
| 10 | Hermetic suites, baseline governance, supervisor/viewer suites, live-validation evidence, coverage tracking | Testing & validation | pytest/unittest, fake TraCI, SHA-256 manifests |

## Development Contribution Summary

Together, the ten packages cover the complete development arc of the project with no
major subsystem omitted and no duplicated ownership:

- **Make the city (2), move vehicles through it (4), control its signals (3), and move
  passengers on buses (5)** — the simulation itself, built on two engines (1) that share
  one philosophy: deterministic where possible, explicitly unavailable where not.
- **Show it (6, 7)** — interpolation playback and cached live rendering present the same
  city through one shell, with the lifecycle discipline that a run is never silently
  lost or navigated away from.
- **Prove it (8, 9, 10)** — every run is persisted once (9), analysed honestly (8), and
  gated by tests and baselines (10) whose failures are tracked in the open rather than
  smoothed over.

The deliberately unglamorous choices are the point: unavailable is never rendered as zero,
Level 4 never invents passengers, decorative traffic never feeds the engines, and a
finished run's numbers can always be traced back to a named field or artefact. That
traceability — more than any single feature — is what the ten packages collectively deliver,
and it is what an examiner can verify end-to-end from this document, the audit reports in
`docs/audit_10member/`, and the test suites themselves.
