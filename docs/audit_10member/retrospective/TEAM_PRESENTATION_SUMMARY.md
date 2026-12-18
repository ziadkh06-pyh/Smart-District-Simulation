# Team Presentation Summary — Smart District Mobility Lab (Retrospective)

*A presentation-ready narrative of the completed project and its ten-member work organisation.
Suitable for a university project evaluation committee. All statements are grounded in the
verified implementation (see `../COMPLETE_PROJECT_ARCHITECTURE_AUDIT.md`); incomplete items are
labelled as such rather than presented as delivered.*

---

## The project in one minute

Smart District Mobility Lab is a five-level urban transportation simulation platform.
A user selects a level, configures a traffic scenario, runs the simulation, watches it
live, and lands on an analytics dashboard after stopping. The five levels are not five
copies of one simulator — they are three engines under one shell:

- **Levels 1–3** run one custom discrete-event engine (SimPy) on a straight 10 km corridor;
  the curve and T-junction are presentation layouts over the same simulated physics.
- **Level 4** is a deterministic timetable model for a four-way junction — analytically
  solvable, and honest about having no passengers at all.
- **Level 5** runs the real SUMO microsimulator: 14 junctions, 2 roundabouts, 23 bus stops,
  adaptive traffic-light supervision, and passengers who walk, wait, board, and alight as
  individually tracked agents.

Every run is persisted (SQLite + SUMO artefacts), and the Results dashboard recomputes
passenger-service quality — waiting times, journey durations, per-stop and per-bus
performance — from the run's own records, distinguishing *measured*, *derived*, and
*unavailable* quantities at every step.

## The ten work packages

1. **Simulation Engines & Core Modeling** — the discrete-event core (prioritized event heap,
   FIFO queues, BPR travel times, dual signal-delay modes) and the closed-form Level 4
   timetable. Contribution: reproducibility — identical seeds give identical runs, and every
   Level 4 trip time is derivable by hand from the published signal plan.
2. **Urban Network & Road Infrastructure** — the city's geometry as data: corridor and
   assumption-profile datasets, the SUMO network parser, three SHA-256-pinned network
   profiles, and a clearance-checked decorative streetscape that never leaks into routing.
3. **Traffic Signals & Adaptive Control** — from textbook Webster delay to real-time TraCI
   supervision: the J14 and J2 clearance supervisors and the J5/J10 adaptive controller
   override signal phases from live detector data with verified, fail-closed writes.
4. **Vehicles, Routing & Traffic Demand** — the SUMO live worker: stepped simulation,
   thread-safe snapshot publishing, cumulative/instantaneous counter semantics kept strictly
   separate, and verified process cleanup on every stop path.
5. **Bus Operations & Passenger Management** — the passenger lifecycle end-to-end:
   Poisson generation (batch and continuous, with conservative per-stop service cutoffs in
   the library), capacity-checked boarding, and a reconciliation-gated tracker in which
   departed always equals the sum of end states — on sampled real runs, 55 of 55 departed
   passengers completed with conservation intact.
6. **Visualization & Rendering** — interpolation playback for Levels 1–4 and a cached,
   item-reusing Canvas renderer for Level 5 (~7,300 static items, camera preview transforms,
   debounced crisp redraws, state-based level-of-detail), keeping interaction fluid without
   external graphics dependencies.
7. **User Interface & Application Development** — the single-root shell: navigation, level
   mounting, embedded SUMO viewer with unified dark chrome, demand controls bound to real
   viewer variables, the Live Monitor, and the post-stop contract (exact-run results on
   stop/completion; silence on workspace close).
8. **Dashboard, Statistics & Analytics** — the Results page: genuine-vs-artefact record
   classification, honest unavailable-vs-zero KPI semantics, artefact-derived waiting and
   journey analytics with sample counts, journey breakdown, and JSON/CSV exports.
   (Scenario comparison remains a labelled placeholder — stated plainly.)
9. **Data Management & System Integration** — the SQLite run store (immutable terminals,
   orphan recovery), per-level finish observers, Level 5 finish merging, canonical launcher,
   and team-wide integration coordination.
10. **Testing, Validation & Quality Assurance** — a hermetic 305-test main suite, a 28-test
    viewer suite, supervisor hardening suites, baseline-hash governance, and a documented
    evidence chain (~50 reports). Two known imperfections are tracked openly: one stale
    passenger-default expectation and one stale visual-signature hash.

## How the pieces fit together

Configuration (Member 2) feeds engines (1, 4); signals (3) steer both engines; passengers
(5) ride whatever the engines move; rendering (6) displays engine state through interpolation
(L1–L4) or live snapshots (L5); the interface (7) owns mounting and navigation; finishing a
run flows through persistence (9) into analytics (8), which presents results inside the
interface (7). Member 10 gates every claim with a named test or recorded run. The tightest
couplings — engine outputs, snapshot dataclasses, the finish callback, and the view-model —
are treated as versioned contracts, which is what allows ten packages to evolve without
silently breaking each other's numbers.

## What to demonstrate live

1. **Level 5 run:** continuous passenger demand generating, buses serving stops unevenly
   (including a zero-boarding bus traced to stop-event evidence), adaptive signals holding
   and releasing — then Stop → Results: waiting distribution, per-stop waits with sample
   counts, per-line boardings, and the conservation statement, all from the run's own files.
2. **Level 4 run:** timetable determinism — same waits recomputed by hand from the 120 s plan;
   passenger metrics explicitly "Not simulated".
3. **Level 1 run:** seeded reproducibility and the 17 persisted KPIs; a historical record
   reopened from the store showing identical figures.

## Honest limitations (by design or pending)

- Levels 1–3 share one linear simulated corridor; their differences are presentational.
- Live Level 5 demand currently runs with service cutoffs disabled (library-supported).
- Scenario Comparison and Reports pages are placeholders; export lives in Results.
- Profile hashes are test-verified, not yet startup-verified.
- Two cosmetic test debts (passenger-default expectation, one visual-signature hash) are
  tracked with owners in the master task list.

*This retrospective allocates the completed implementation into ten academic responsibility
areas for presentation purposes; it does not claim any individual's coding history.*
