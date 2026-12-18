# Executive Summary — Smart District Mobility Lab

*A one-page explanation for a professor, supervisor, or new team member. No source code required.*

## What the project does

It is a desktop application that simulates a small smart-city transport system at five
levels of fidelity, then lets the user watch the simulation live and analyse the results
afterwards. You pick a level, choose a traffic scenario, press Start, watch cars, buses,
passengers and traffic lights move, stop the run, and land on a results dashboard that
answers: *How long did passengers wait? How many completed their journeys? Which bus
stops and lines performed worst?*

## How it works (three different engines — this is the key fact)

- **Levels 1–3 (Straight / Curved / T-Junction)** share **one** custom simulation engine
  (SimPy-based discrete events). All three simulate the *same* straight 10 km corridor
  with 20 stops; the curve (L2) and side road (L3) are drawing layouts, not simulated
  geometry. Cars on screen are decorative — only buses and passengers are simulated.
- **Level 4 (Four-Way Junction)** is a **deterministic timetable calculator**: fixed
  speeds, fixed dwell, buses wait for the next green window. It deliberately has
  **no passengers** — the dashboard says "Not simulated" rather than inventing numbers.
- **Level 5 (Smart District)** runs the real **SUMO** traffic simulator through TraCI:
  14 junctions, 2 roundabouts, 23 bus stops, real car/bus flows, adaptive traffic-light
  supervisors at key junctions, and passengers generated on the fly who walk, wait,
  board, ride and alight, tracked individually the whole way.

Every finished run (any level) is saved to a small SQLite database. Stopping a run
opens its Results page automatically; historical runs can be browsed, and JSON/CSV
exports are available there.

## What has actually been implemented (verified)

- All five levels playable from one shell (`run_platform.py`); live monitoring during runs.
- Honest metrics: unavailable values show "Unavailable", never a fake zero; passenger
  waiting/journey times come from individual records (Level 5: SUMO's own per-passenger
  files, cross-checked two ways with 0.0s discrepancy on sampled runs).
- Level 5 specifics: continuous Poisson passenger demand, adaptive signals that really
  control phases via TraCI, full passenger reconciliation (departed = waiting + onboard +
  completed + failed), and performance-conscious rendering (~7,300 static map items with
  caching, reuse, and zoom-level detail rules).
- A 305-test main suite (headless, tmp-isolated) plus a 28-test viewer suite covering
  engines, tracking, storage, dashboard honesty, and renderer invariants.
- Deliberately unfinished: Scenario Comparison and Reports pages are labelled
  placeholders; the Level 5 demand service-cutoff is disabled in the live UI; profile
  hash checks run in tests but not yet at startup.

## What remains incomplete

Comparison between runs, a Reports page, honest level labelling for L1–L3 geometry,
startup integrity checks, a root README (the canonical launcher is currently
undocumented at the root), and cleanup of two legacy visualization stacks and three
unwired helper libraries. The full, severity-ranked list is in
`COMPLETE_PROJECT_ARCHITECTURE_AUDIT.md` (findings F-01…F-18).

## How the work is divided among 10 members

| Member | Owns |
|---|---|
| 1 | Simulation engines & core modeling (SimPy L1–L3 + deterministic L4) |
| 2 | Road network & urban infrastructure (geometry, profiles, hashes) |
| 3 | Traffic management & signal control (incl. SUMO supervisors) |
| 4 | Vehicles, routing & traffic demand (live worker, counters) |
| 5 | Bus operations & passenger management (demand, tracking, reconciliation) |
| 6 | Visualization & rendering (maps, cameras, performance) |
| 7 | User interface & application layer (shell, navigation, controls) |
| 8 | Dashboard & data analytics (KPIs, charts, findings, Comparison) |
| 9 | Data management & integration — also the team's integration coordinator |
| 10 | Testing, validation & quality assurance (suites, baselines, evidence) |

Details per member (existing components, deliverables, dependencies, acceptance
criteria) are in `TEN_MEMBER_TASK_DISTRIBUTION.md`; the actionable backlog with
55 tracked tasks is in `PROJECT_TASK_MASTER_LIST.md`; who depends on whom and in
what order to integrate is in `SYSTEM_INTEGRATION_AND_DEPENDENCY_MAP.md`.

**Bottom line:** a working, honestly-instrumented five-level simulation platform
whose main remaining risks are contract drift (passenger defaults, counter semantics),
two placeholder pages, and documentation/launcher sprawl — not missing core simulation.
