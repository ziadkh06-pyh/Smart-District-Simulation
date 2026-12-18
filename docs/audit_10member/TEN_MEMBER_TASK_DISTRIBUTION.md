# Ten-Member Task Distribution — Smart District Mobility Lab

> Allocation is a **proposed future ownership plan**, not a record of who historically
> built what. "Existing" below means verified present in the current tree (see
> `COMPLETE_PROJECT_ARCHITECTURE_AUDIT.md` for evidence). Workloads are balanced by
> subsystem size × coupling × test burden.

| Member | Role | Complexity |
|---|---|---|
| 1 | Simulation Engine & Core Modeling (SimPy L1–L3 + L4 deterministic core) | Very High |
| 2 | Road Network & Urban Infrastructure | High |
| 3 | Traffic Management & Signal Control | High |
| 4 | Vehicles, Routing & Traffic Demand | High |
| 5 | Bus Operations & Passenger Management | Very High |
| 6 | Visualization & Rendering | Very High |
| 7 | User Interface & Application Layer | High |
| 8 | Dashboard & Data Analytics | Very High |
| 9 | Data Management & System Integration (integration coordinator) | High |
| 10 | Testing, Validation & Quality Assurance | High |

---

## Member 1 — Simulation Engine & Core Modeling

**1. Main Responsibility.** Owns the two non-SUMO engines: the SimPy discrete-event core
(L1–L3) and the deterministic L4 timetable mathematics. Owns engine contracts
(`SimulationOutput` keys, event vocabulary, validation rules).

**2. Existing Project Components.**
`simulation/engine.py` (843 lines; `PriorityEventScheduler:53`, `_Simulation:133`,
`run_simulation:790`), `simulation/bus.py`, `passenger.py`, `passenger_generator.py`,
`bus_stop.py`; `models/__init__.py` (validator 116–392, scenario deltas 594–680),
`models/traffic.py`, `signals.py`, `route.py`, `dwell_time.py`; `visualization/level4_network.py`
(`Level4NetworkSimulation:299`, signal plan 157–213, schedule 309–354, poses 382–456);
`analysis/passenger_statistics.py`, `analysis/metrics.py`.

**3. What Has Already Been Implemented.** Heap+SimPy DES with prioritized events, FIFO stop
queues, capacity-checked boarding/alighting, BPR + (average or phase) signal delay, snapshot/
queue/traversal outputs, seeded Poisson/OD generation, strict TASK-1 runtime validation
(180 min/0.5 min/20 stops/19 segments/10 km), 17 persisted KPIs + 2 UI operational extras.
L4: analytic 3-route/6-bus timetable, next-green signal waits, headway reports, explicit
passenger `None` honesty.

**4. What This Member Is Responsible For.** Maintain engine determinism and output contract;
resolve F-05 (L1–L3 are one linear engine — either implement per-level geometry in-engine or
label honestly), F-07 (`unboarded` never assigned), F-08/L4 layover enforcement decision
(`MIN_LAYOVER_MIN` currently reported, not enforced); keep `models/fleet.py`/`headway.py`
either wired or formally deprecated.

**5. Expected Deliverables.** Engine contract doc (output schema + event list); per-level
honesty note in UI/docs; enforced-or-removed layover rule; `unboarded` semantics fix;
regression tests for determinism (same seed ⇒ identical output hash).

**6. Dependencies.** Member 2 (route/network geometry inputs), Member 4 (demand configs),
Member 8 (metric definitions), Member 10 (engine tests).

**7. Integration Responsibilities.** Provides `SimulationOutput` dict + L4 `summary_metrics`
shapes consumed by Members 6/7/8/9. Any output-key change is a breaking contract: coordinate
with Members 8 (view-model) and 9 (persistence) before merging.

**8. Testing Responsibilities.** Unit: scheduler ordering, capacity invariant, dwell/BPR/Webster
formulas, validation rejections. Integration: seed determinism, cutoff behavior at 180 min,
L4 schedule golden values (trip records for seedless deterministic plan).

**9. Acceptance Criteria.** `tests/test_simulation_engine.py`, `test_transport_models.py`,
`test_passenger_statistics.py` green; determinism test passes twice; no output-key change
without downstream sign-off recorded in the task list.

**10. Estimated Complexity: Very High** — core correctness for 4 of 5 levels; subtle ordering
invariants (same-time priority rules) break silently if touched casually.

---

## Member 2 — Road Network & Urban Infrastructure

**1. Main Responsibility.** Owns all network geometry: L1–L3 route data, L4 stop/route
definitions, L5 SUMO network parsing, profiles, hashes, and the decorative urban environment.

**2. Existing Project Components.**
`data/assumption_profile/*.json` (live), `data/*.json` (pending placeholders),
`visualization/urban_model.py` geometry/corridor (452–698), `visualization/level4_network.py`
stops/routes (115–154), `sumo_network_parser.py` (401), `network_profiles.py` (106;
3 profiles with SHA-256 pins), SUMO `.net.xml`/`busStops.add.xml` under
`v5_b1_2_j2_prototype/`, `v5_visual_preview/inputs/`, `v5_r14_scurve_j2_variant/`,
`sumo_urban_env.py` (668).

**3. What Has Already Been Implemented.** Linear 10 km/20-stop corridor data; L4 12-stop/
3-route geometry; SUMO net parsing (edges/lanes/junctions/roundabouts/stops/TLS links) with
locale-correct coordinates; three pinned profiles (hashes verified matching at audit);
decorative env builder (150 parcels, 284 buildings, 1,482 trees, clearance-checked).

**4. What This Member Is Responsible For.** Network data integrity (F-03: move hash
verification to startup with a soft-fail banner); profile promotion policy for the isolated
R14 variant; keeping decorative env strictly visual-only (no routing leakage); documenting
which `data/*.json` set is canonical (kill the pending-placeholder ambiguity, F-11/F-17).

**5. Expected Deliverables.** Startup profile verification; geometry regression fixtures
(stop positions, lane shapes, junction list per profile); env-builder clearance tests;
profile-change checklist (hash regeneration + baseline re-verification).

**6. Dependencies.** Member 1 (route_data contract), Member 3 (TLS/detector placement),
Member 6 (renderer consumes geometry), Member 10 (hash/baseline tests).

**7. Integration Responsibilities.** Owns the network file formats consumed by Members 1/3/6;
any geometry change must be coordinated with renderer (Member 6) and signal placement
(Member 3) and re-verify E3/E4-J baseline hashes.

**8. Testing Responsibilities.** Parser golden tests (counts, bounds, stop sampling),
profile hash tests, env clearance invariants (no building/tree/stop overlap with roads).

**9. Acceptance Criteria.** All profile hashes verify at startup; parser counts match
baselines (L5 default: 182 edges, 20 junctions, 23 stops); env clearance tests green.

**10. Estimated Complexity: High** — geometry correctness propagates everywhere; SUMO file
formats are unforgiving.

---

## Member 3 — Traffic Management & Signal Control

**1. Main Responsibility.** Owns every signal mechanism: SimPy average/phase delays, L4 signal
plan, SUMO fixed-time programs, and the three TraCI supervisors (J14, J2, J5/J10).

**2. Existing Project Components.**
`models/signals.py` (Webster), `simulation/engine.py` phase mode (247–286, 511–562),
`urban_model.py` phase evaluators (260–347), `level4_network.py:157-232` (plan + next-green),
`v5_b0_hardening/j14_clearance_supervisor_hardened.py`, `v5_b1_2_j2_prototype/j2_clearance_supervisor.py`,
`v5_full_validation/j5_j10_v5a_controller.py` (+ `v5_b1_pilot/j5_j10_adaptive_pilot.py` imports),
`sumo_live_worker.py` detector writing (197–232) and supervisor stepping (824–837),
net-file `<tlLogic>` programs per profile.

**3. What Has Already Been Implemented.** Real per-step TraCI phase overrides with guarded
writes and post-write verification (J14/J2), deterministic J5/J10 controller (detector counts,
spillback, gap-out, bus extension, fallbacks), L4 four-phase plan with pedestrian scramble,
SimPy phase mode synchronized with the UI evaluator.

**4. What This Member Is Responsible For.** Supervisor correctness and safety (never release
into conflict), fallback behavior honesty (F-09: J5/J10 "Adaptive" label during fixed
fallback; J2 missing from fallback TLS list), detector placement per profile, and documenting
which junctions are adaptive vs fixed per profile (J3/J6/J9 remain fixed-time).

**5. Expected Deliverables.** Per-profile signal matrix (junction × controller type);
supervisor unit tests with fake TraCI (existing) **plus** one live-SUMO smoke verification
per supervisor (currently **Requires Runtime Verification**); detector placement map.

**6. Dependencies.** Member 2 (net/TLS geometry, detector bounds), Member 4 (worker loop),
Member 10 (live validation harness).

**7. Integration Responsibilities.** Supervisor step order inside the worker loop is the
integration point (J14→J2→J5/J10, worker:833–837); phase overrides must never fight SUMO's
own program transitions — coordinate any change with Member 4.

**8. Testing Responsibilities.** Fake-TraCI unit tests (existing hardening suites), phase-plan
golden tests for L4, transition-audit assertions, cleanup/fail-closed verification.

**9. Acceptance Criteria.** No conflicting green releases in tests; supervisors fail closed
on TraCI errors; mode labels match internal controller state.

**10. Estimated Complexity: High** — safety-critical logic with real-time constraints; small
phase errors are visible system-wide.

---

## Member 4 — Vehicles, Routing & Traffic Demand

**1. Main Responsibility.** Owns vehicle movement and traffic demand on both engine families:
SimPy segment travel/BPR inputs and scenario traffic deltas; SUMO vehicle loop, counters,
snapshot extraction, and the live worker thread lifecycle.

**2. Existing Project Components.**
`simulation/engine.py` travel-time path (492–578), `models/traffic.py` (BPR),
`scenarios/runner.py` (batch S0–S5), `sumo_live_worker.py` (worker thread 650–960,
`extract_live_snapshot` 378–575, counters 479–497, `build_sumo_command` 578–647),
`v5_b1_pilot/sumo_traci_runner.py`, scenario route files `routes_S{1..4}_*.rou.xml`.

**3. What Has Already Been Implemented.** Analytic segment travel (BPR × signal), seeded
scenario batch repeats with S0-baseline comparison, real TraCI vehicle loop with cumulative
departed/arrived counters, instantaneous car speed/wait means, bus-line status aggregation,
fail-closed error snapshots, supervised shutdown with verified cleanup.

**4. What This Member Is Responsible For.** Counter semantics honesty (F-04: collision
halving, waiting-time 0.0 fallback), unbounded step-duration list (F-16: cap/aggregate),
departed/arrived classification consistency (ID-prefix split vs `is_bus_vehicle`), and
keeping the worker thread/UI thread contract (latest-snapshot publishing) intact.

**5. Expected Deliverables.** Counter-semantics note in code + dashboard labels; bounded
run-metrics storage; worker lifecycle tests (start/pause/speed/stop/cleanup with fake TraCI);
one live-SUMO smoke run evidence per release (manual, documented).

**6. Dependencies.** Member 2 (routes/detectors), Member 3 (supervisor stepping), Member 5
(passenger observation channels), Member 7 (poll/render cadence).

**7. Integration Responsibilities.** Owns the `LiveSimulationSnapshot` contract consumed by
viewer/adapter/dashboard; field changes require Member 7/8/9 coordination.

**8. Testing Responsibilities.** Fake-TraCI snapshot extraction tests (existing), counter
accumulation tests, command-builder tests per profile, shutdown/cleanup verification.

**9. Acceptance Criteria.** No unbounded in-memory growth on long runs; counters documented
and unit-verified; stop always terminates SUMO (verified cleanup in tests).

**10. Estimated Complexity: High** — threading + external process supervision + metric semantics.

---

## Member 5 — Bus Operations & Passenger Management

**1. Main Responsibility.** Owns the complete passenger lifecycle on both engines: generation,
waiting, boarding/alighting, capacity, tracking/reconciliation, demand continuity, and the
passenger-default contract (F-01).

**2. Existing Project Components.**
`simulation/passenger_generator.py`, `simulation/bus_stop.py`, engine boarding/alighting paths;
`sumo_passenger_demand.py` (legacy batch 47–206 — dead in production; continuous 224–593),
`sumo_passenger_tracker.py` (states 30–39, `update` 140–538, parser 626–742),
`analysis/passenger_statistics.py`, `platform_shell/run_results.py` passenger-service builders.

**3. What Has Already Been Implemented.** Seeded Poisson arrivals with OD destinations;
FIFO queues with capacity-checked boarding; SUMO continuous demand with per-(line,origin)
RNG streams and analytic `t_safe` cutoffs (library-level); full tracker state machine with
conservation reconciliation and unavailable-vs-zero discipline; artefact-derived waiting/
journey/per-stop analytics verified against personinfo (max diff 0.0s on sampled runs).

**4. What This Member Is Responsible For.** Resolve F-01 (always-on viewer default vs
`enable_passengers` param/test contract — pick one contract and align viewer, adapter, tests);
F-02 (live UI forces `respect_service_cutoffs=False` — re-enable or document as experiment);
F-06 (intermediate-stop demand profile); retire or wire the legacy batch generator.

**5. Expected Deliverables.** Passenger contract decision note; cutoff behavior in live runs
matches documentation; demand-continuity validation (departed = sum of end states) on a
recorded run; tracker unit coverage for transfer/aggregate-only paths.

**6. Dependencies.** Member 1 (SimPy passenger flow), Member 4 (worker observation channels),
Member 8 (dashboard passenger metrics), Member 10 (tracker/demand tests).

**7. Integration Responsibilities.** Owns `PassengerStepObservation` → snapshot → summary
contract (worker ↔ tracker ↔ adapter ↔ dashboard tables). Walking is a derived residual in
production by design — any change to channel supply requires Member 4 coordination.

**8. Testing Responsibilities.** Tracker scale/conservation tests (existing, incl. 100/500/1000),
parser edge cases, continuous-demand determinism/cutoff tests, passenger-default contract test.

**9. Acceptance Criteria.** Reconciliation holds on recorded runs; waiting averages trace to
individual ride stages (never queue snapshots); F-01/F-02 resolved with tests green.

**10. Estimated Complexity: Very High** — the most semantics-dense subsystem; silent miscounts
are the historical failure mode of this project.

---

## Member 6 — Visualization & Rendering

**1. Main Responsibility.** Owns all canvas rendering: V1 corridor renderer + interpolation,
L5 static/dynamic renderer + camera, decorative environment drawing, and render performance.

**2. Existing Project Components.**
`visualization/urban_renderer.py` (1553), `urban_model.py` interpolators/visual-car controllers
(701–2120), `visualization/level4_network.py` poses consumed by renderer,
`sumo_network_renderer.py` (1516; static recorder 817–849, dynamic recorder 84–175, camera
preview transform 386–434, LOD states), `sumo_urban_env.py` (668), `network_preview.py`,
legacy `v2_model.py`/`top_down_v2.py`/`route_view.py`/`bus_animation.py`.

**3. What Has Already Been Implemented.** Item-reuse recorders for static and dynamic layers,
debounced crisp redraws (90ms) with affine preview, item-id-stable LOD by state, interaction-aware
deferral of dynamic redraws (33ms transform debounce), oriented L2 bus/car drawing, L4 badge
without occupancy. Static inventory ≈7,300 items (trees dominate).

**4. What This Member Is Responsible For.** Render performance budget (transform flush and
static rebuild costs), LOD policy (state-hidden pattern — creation-skipping was tried and
reverted this audit cycle because it breaks recorder item-id stability), legacy V2/matplotlib
stack disposition (archive or remove), duplicate `XJunctionCar` cleanup.

**5. Expected Deliverables.** Render-perf note with measured flush/rebuild timings;
LOD policy documented (what hides at which scale, item-id invariant preserved);
legacy-stack decision executed (archive label or deletion with test updates).

**6. Dependencies.** Member 2 (geometry/env), Member 4 (snapshot cadence), Member 7 (viewer chrome),
Member 10 (renderer tests incl. visual-signature governance, F-13).

**7. Integration Responsibilities.** Owns the `render_dynamic_frame(snapshot)` and
`draw_static_scene()` contracts used by viewer/adapter; camera transform semantics
(`transform_world_layers`) are shared with Member 7's handlers.

**8. Testing Responsibilities.** Renderer lifecycle tests (reuse, removal, LOD id stability),
camera transform coalescing tests, label-clearance tests, env clearance tests.

**9. Acceptance Criteria.** Viewer suite renderer tests green (except the documented
pre-existing signature drift, F-13, until re-captured); no per-event full redraws;
item-id stability across zoom thresholds maintained.

**10. Estimated Complexity: Very High** — largest single rendering surface; perf traps are
structural (item count × transform frequency), not incidental.

---

## Member 7 — User Interface & Application Layer

**1. Main Responsibility.** Owns the Tkinter shell experience: navigation, pages, live viewer
chrome/controls, Live Monitor, theming, and view-state management (incl. post-stop session
preservation).

**2. Existing Project Components.**
`platform_shell/shell.py` (405), `pages.py` (2554: Home, Simulation Center, Results page shell,
Comparison/Reports placeholders), `live_dashboard.py` (562), `design_system.py` (466),
`workspace_theme.py` (409), `level5_adapter.py` chrome-building (mount 208–252, unified chrome
254–645), viewer toolbar/demand controls (`smart_district_2d_viewer.py`).

**3. What Has Already Been Implemented.** Single-root shell with collapsible rail, mount/unmount
lifecycle, post-stop exact-run navigation with workspace-close suppression, browse-history
picker (hidden by default), Live Monitor with instantaneous-only semantics, dark graphite
theme system, demand controls bound to viewer vars.

**4. What This Member Is Responsible For.** Placeholder pages decision (F-08: implement
Comparison/Reports or remove/relabel), the double-render flash on post-stop arrival
(`on_show` renders newest then `show_run` overwrites), failed-pill tone (F-15: `"error"`
tone falls back to neutral), stale registry metadata (F-14), passenger-default UI contract
(shared with Member 5, F-01).

**5. Expected Deliverables.** Navigation/page inventory matching reality (no dead placeholders
without labels); error tone in StatusPill; single-render post-stop arrival;
shell-import-graph stays engine-free at import (existing subprocess test).

**6. Dependencies.** Member 6 (rendering inside pages), Member 8 (Results page content),
Member 9 (persistence callbacks), Member 5 (passenger controls).

**7. Integration Responsibilities.** Owns `navigate/show_run/on_hide` lifecycle contracts and
the callback signatures (`on_run_finished(run_id, extras)`) connecting Members 1/4/5 finish
paths to Member 8's page. Any signature change is a breaking change for all levels.

**8. Testing Responsibilities.** Shell/navigation tests, mount-without-SUMO test (Popen patched),
post-stop contract tests (`test_post_stop_results.py`), cleanup-on-close tests.

**9. Acceptance Criteria.** Post-stop tests green; no engine import at shell import;
placeholders either functional or clearly labelled; close always cleans up SUMO (verified).

**10. Estimated Complexity: High** — wide surface, but mostly composition; risk concentrated
in lifecycle/callback edges.

---

## Member 8 — Dashboard & Data Analytics

**1. Main Responsibility.** Owns metric truth on screen: KPI catalogues, classification,
findings, charts, exports' semantics, and the unwired analytics libraries' disposition.

**2. Existing Project Components.**
`platform_shell/run_results.py` (1015), Results section of `pages.py` (AnalyticsDashboardPage
832–2431), `analysis/metrics.py` + `passenger_statistics.py`, `analytics_viz/` (library),
`integration/export_results.py` (legacy exporter), `docs/P2_6_*` analytics evidence chain.

**3. What Has Already Been Implemented.** Honest card semantics (Unavailable ≠ 0, genuine
zeros preserved), L4 genuine-vs-artefact classification, L5 artefact-derived passenger
analytics with reconciliation cross-checks, derived cohort-rate labelling distinct from
duration coverage, concise generated findings, JSON (verbatim record) + CSV (view cards)
exports, Technical Details segregation of diagnostics.

**4. What This Member Is Responsible For.** F-12 (artefact recomputation per view with silent
degradation → surface reason codes or persist derived payload), F-08 (Comparison page using
existing records), F-10 (wire or archive `analytics_viz`/`integration`), export completeness
decision (passenger-service/bus tables currently excluded from CSV).

**5. Expected Deliverables.** Metric provenance table (every KPI → source field → level);
Comparison page functional or removed; export contract documented in UI (what JSON/CSV
contain); L5 derived payload persisted or reason-coded unavailability.

**6. Dependencies.** Member 1 (SimPy KPIs), Member 4/5 (L5 counters/summaries), Member 9
(store schema), Member 7 (page chrome).

**7. Integration Responsibilities.** Owns `build_run_view` output contract consumed by the
page; group/card key changes are breaking for CSV export and tests — coordinate with Member 9.

**8. Testing Responsibilities.** Classification honesty tests, zero-vs-unavailable tests,
artefact-fixture analytics tests (tmp XML), export round-trip tests, findings traceability.

**9. Acceptance Criteria.** Every displayed number traceable to a persisted field or a named
artefact derivation; no fabricated series; L4 artefacts excluded with notice; exports match
their in-UI description.

**10. Estimated Complexity: Very High** — metric semantics are the project's credibility core;
every change risks silent misstatement.

---

## Member 9 — Data Management & System Integration (Integration Coordinator)

**1. Main Responsibility.** Owns persistence, record lifecycle, artefact discoverability,
launchers/configuration, and **overall integration coordination** for the team.

**2. Existing Project Components.**
`platform_shell/run_store.py` (304), `contracts.py` (40), `urban_run_persistence.py` (269),
`level5_adapter.py` finish path (1298–1398), `run_results.py` exports, root launchers
(8 entry points + `run_project.ps1`), `requirements.txt`, `data/*.json`, `outputs/` layout.

**3. What Has Already Been Implemented.** Single-table JSON-blob SQLite store with
terminal immutability and orphan recovery, per-level finish observers with additive
`passenger_service` capture (L1–L3), L5 finish merge (`passenger_summary` + `run_directory`),
env-var store override used by tests, deterministic legacy exporters.

**4. What This Member Is Responsible For.** F-11 (launcher sprawl: canonical `run_platform.py`
documented, `run_project.ps1` fixed or retired, README, SUMO prerequisite documented in
requirements/setup); F-10 integration decisions; store growth/list limits (F-18 in audit §8
terms: unbounded `list_runs()` + fresh store per load); run-directory retention policy for
artefact-dependent analytics.

**5. Expected Deliverables.** Root README (canonical runbook incl. SUMO install);
launcher consolidation; store listing pagination/limit; artefact retention note;
integration checkpoint schedule (see dependency map report).

**6. Dependencies.** All members (integration points); Member 10 (evidence).

**7. Integration Responsibilities.** **Integration coordinator:** owns the contracts
(`RunRecord`, snapshot dataclasses, view dict), merge order (engines → data → UI → dashboard),
and cross-member reviews. Final arbiter for breaking contract changes.

**8. Testing Responsibilities.** Store round-trip/immutability/recovery tests, persistence
lifecycle tests per level, export-format tests, launcher smoke (import-only) checks.

**9. Acceptance Criteria.** Fresh-clone setup documented and verified by Member 10;
no record mutation paths outside observers; exports byte-stable for unchanged inputs.

**10. Estimated Complexity: High** — breadth over depth; risk is coordination bottlenecks,
mitigated by explicit contracts below.

---

## Member 10 — Testing, Validation & Quality Assurance

**1. Main Responsibility.** Owns test strategy, suites, fixtures, baseline governance
(E3/E4-J hashes), and evidence standards for every claim the team makes.

**2. Existing Project Components.**
`tests/` (23 files, 291 test functions, `conftest.py` tmp-store isolation),
`smart_district_sumo/.../test_v5_2d_viewer.py` (28 tests), supervisor hardening suites
(`v5_b0_hardening`, `v5_b1_2_j2_prototype`, `v5_b1_pilot`, `v5_r14...`),
`validate_p2_4_1.py`, SHA manifests at root, `docs/*_REVIEW.md` evidence chain.

**3. What Has Already Been Implemented.** Hermetic main suite (tmp stores, fake TraCI,
patched process launch), subprocess import-graph isolation, deterministic engine/tracker
unit coverage at scale (tracker conservation to 1,000 passengers), renderer lifecycle/LOD
tests, post-stop contract tests. Last verified main-suite state: 304 passed + 1 unrelated
failure (F-01 passenger-default expectation); viewer suite 27/28 (F-13 signature drift).

**4. What This Member Is Responsible For.** F-01 test alignment (with Members 5/7);
F-13 (re-capture dynamic signature after visual-diff review; split live-SUMO tests out of
the hermetic suite; bring viewer suite under `tests/conftest` isolation or document why not);
coverage configuration (pytest-cov or equivalent), a live-smoke checklist (SUMO present,
profile hashes, one short run, cleanup verified) run manually per release.

**5. Expected Deliverables.** Green main suite (305+ with F-01 resolved); viewer suite
green or explicitly quarantined with reasons; coverage report; baseline-hash gate in CI/manual
checklist; mock-fidelity risk note (fake TraCI cannot prove live semantics).

**6. Dependencies.** All members (test input), Member 2 (baselines), Member 9 (store isolation).

**7. Integration Responsibilities.** Owns the definition of "verified": no acceptance claim
without a named test/run artifact; coordinates evidence for integration checkpoints.

**8. Testing Responsibilities.** Everything in this section — plus regression gates for
perf changes (item-count stability, transform coalescing) and screenshot/visual checks where
pixel claims are made.

**9. Acceptance Criteria.** Suites green (or failures documented with owners/dates);
fresh-clone setup verified; every release claim traceable to a test or recorded run.

**10. Estimated Complexity: High** — breadth across all subsystems; depth demands live-SUMO
judgment that unit mocks cannot supply.

---

## Cross-member boundary notes

- **Members 5 ↔ 7 (passenger default):** one contract, two owners — Member 5 owns semantics
  (always-on vs param), Member 7 owns the label/checkbox UX, Member 10 owns the test.
- **Members 6 ↔ 7:** rendering mechanics (6) vs page composition/lifecycle (7); shared files
  `pages.py` (Results) is Member 8's content inside Member 7's shell — coordinate merges there.
- **Members 1 ↔ 8:** KPI definitions flow 1→8; whenever Member 1 changes output keys,
  Member 8's view-model and Member 9's exports must move together.
- **Members 3 ↔ 4:** supervisor stepping lives in Member 4's worker loop; Member 3 owns
  supervisor logic, Member 4 owns loop/timing safety.
- **Members 2 ↔ 6:** geometry formats (2) vs drawing (6); LOD/culling decisions need both.
