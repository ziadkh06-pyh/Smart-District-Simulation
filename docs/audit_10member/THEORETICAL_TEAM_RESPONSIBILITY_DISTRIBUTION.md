# Smart District Mobility Lab — Theoretical Team Responsibility Distribution

> **Purpose.** The project is already completed. This document divides the *existing*
> system into ten areas for **study and explanation** during the university project
> discussion. Nobody is claimed to have personally developed these parts; each member
> owns one area well enough to explain it confidently, answer questions about it, and
> connect it to the whole system. Explanations stay conceptual — no code details.

## Project Overview (60 seconds)

Smart District Mobility Lab is a desktop simulation platform for urban transportation,
organised as **five levels of increasing realism** in one application:

- **Levels 1–3** (Straight Corridor, Curved Corridor, T-Junction) share one custom
  discrete-event simulator on a straight 10 km corridor with 20 stops; the curve and
  the T-junction are presentation layouts of the same simulated road.
- **Level 4** (Four-Way Junction) is a deterministic timetable model for a 3-route,
  6-bus junction — it deliberately simulates **no passengers**.
- **Level 5** (Smart District) runs the real **SUMO** microsimulator: 14 junctions,
  2 roundabouts, 23 bus stops, adaptive signal supervision, and passengers generated
  continuously who walk, wait, board, ride, and alight as individually tracked agents.

The user chooses a level and scenario, presses Start, watches the city live, stops,
and is taken automatically to results: how long passengers waited, how long journeys
took, which stops and lines performed worst. Every run is saved, and its numbers can
be reopened, exported, and checked. Three ideas run through the whole system:
**(1)** measured, derived, and unavailable values are never confused;
**(2)** passengers are individual accountable agents, not statistics sprinkled on top;
**(3)** decoratives (buildings, trees, background cars) exist for the eye and never
feed the physics.

---

## Member 0 — Team Leader

**Overall responsibility:** the whole system — architecture, integration, testing and
quality assurance, simulation validation, final results, and explaining the complete
project end-to-end. (Testing/QA intentionally live here, not with a separate member.)

**What this component does.** The leader is the only person who must answer *any*
question about the project, including "why is it built in three engines?", "how do you
know the numbers are right?", and "what would you do next?".

**How it works (the integrated workflow).** Configuration and networks are loaded →
the chosen level's engine initialises vehicles, buses, signals, and passengers →
the run executes (simulated time advancing event-by-event, step-by-step in SUMO, or by
formula in Level 4) → the interface renders it live → Stop/Completion saves the record →
the dashboard recomputes and presents results from persisted data and run artefacts.
Testing runs in parallel throughout: unit tests per component, mocked-integration tests
for the SUMO boundary, and recorded live validations as the final evidence layer.

**Main features to be able to state confidently**
- Five levels, three engines, one shell, one store, one results experience.
- Exact-run navigation: stopping always lands on *that* run's results; closing the
  workspace never triggers a fake "finish".
- Validation culture: seeded reproducibility, conservation checks (every departed
  passenger is accounted for), pinned network hashes, and a 305-test main suite.

**Connection to other components.** All of them: the leader owns the contracts between
engines, rendering, UI, dashboard, and storage, and the test evidence for each seam.

**What the member should understand.** The full narrative of this document, plus:
why three engines coexist; where every headline number comes from; which features are
deliberately absent (Level 4 passengers, Level 5 live demand cutoffs, Comparison page).

**Possible professor questions**
1. *Why three engines instead of one?* — Each level answers a different modelling
   question: fast analytic experiments (L1–L3), exact timetable reasoning (L4), and
   microscopic realism (L5). One engine would force one level of fidelity on all.
2. *How do you know the dashboard numbers are correct?* — Each metric traces to a
   persisted field or a named artefact (e.g. waiting times from per-passenger files,
   cross-checked two independent ways with 0.0 s discrepancy on sampled runs).
3. *What happens if a run's files are deleted?* — Aggregate counters survive in the
   store; artefact-derived charts honestly become "Unavailable" instead of fabricated.
4. *How was the system tested without launching SUMO in CI?* — Unit tests plus fake-TraCI
   integration tests in the main suite; real SUMO is exercised in separate recorded
   validation campaigns with cleanup verification.
5. *What is the single biggest limitation?* — Levels 1–3 share one linear simulated
   corridor (their geometry differences are visual), and live Level 5 demand currently
   runs without the conservative service cutoffs the demand library supports.

---

## Member 1 — Simulation Engine and Core Modeling

**Assigned Area.** The mathematical heart of Levels 1–4: how simulated time advances,
how events are ordered, and how travel times are calculated.

**What This Component Does.** It decides *what happens next* — the next passenger arrival,
the next bus departure, the next signal change — and computes how long each road segment
takes, including congestion and signal delay.

**How It Works.** Time does not tick uniformly; it jumps from event to event.
Events carry priorities (arrivals before boarding, boarding before departure, end-of-run
last) so simultaneous happenings resolve unambiguously. A bus's segment time is its
free-flow time multiplied by a congestion factor (busier road ⇒ slower), plus signal delay —
either a fixed average delay, or, in phase mode, the actual wait for the next green window
computed at the segment's midpoint signal. Level 4 replaces the event engine entirely with
published formulas: fixed cruising speed, fixed dwell, departures on a fixed grid, and
waiting for the next green window of a 120-second signal plan.

**Main Features**
- Seeded, fully reproducible runs (same seed ⇒ identical output).
- Two signal-delay regimes (average Webster delay vs true phase waiting).
- Strict runtime contract for Levels 1–3 (180 minutes, 20 stops, 10 km).
- Level 4 timetables whose every arrival can be recomputed by hand.

**Connection to Other Components.** The engine produces the recorded timeline that
rendering (Member 6) plays back, statistics (Member 8) aggregate, and the store (Member 9)
persists. Signal formulas are shared with Member 3's control logic.

**What the Member Should Understand.** Event-driven vs time-stepped simulation; why event
priorities exist; how congestion and signal delay compose; why Level 4 needs no event
queue (its future is computable in closed form).

**Possible Professor Questions**
1. *How does simulated time advance?* — Event to event, not frame by frame; the clock
   jumps to the next scheduled occurrence, which is why long runs stay fast.
2. *Why do events at the same instant need priorities?* — So alighting finishing before
   boarding starts, and departures happen after dwell, deterministically.
3. *How is congestion modelled without car-by-car interaction?* — By a volume/capacity
   curve per segment (BPR function): busier segments cost more time, precomputed per run.
4. *Average delay vs phase mode — what's the difference?* — Average mode adds one constant
   delay per segment; phase mode computes the real wait for the next green at the arrival
   moment, so buses can visibly stop at red.
5. *Why is Level 4 not simulated with the same engine?* — Its question is timetable
   feasibility under a fixed signal plan; closed-form times answer it exactly, with no
   randomness to manage.

---

## Member 2 — Road Network and Urban Infrastructure

**Assigned Area.** The city's physical data: road layouts, stops, junctions, roundabouts,
network files, and the decorative streetscape.

**What This Component Does.** It defines *where everything is*: corridor geometry for
Levels 1–4 and the real SUMO street network with three pinned profiles for Level 5
(default, protected baseline, and an isolated experimental variant).

**How It Works.** Level 1–3 geometry comes from configuration data (20 stops, 19 segments,
signals at fixed segments). Level 4 geometry is defined in code (four arms, 12 stops,
3 routes). Level 5 geometry is parsed from SUMO network files — lanes carry their shapes,
junctions their polygons, stops their positions along lanes, signals their connections —
and each profile's files are pinned by cryptographic hashes so "the same network" is a
checkable claim. Streetscape decoration (blocks, parks, buildings, trees) is generated
around the roads with clearance rules and is explicitly non-functional.

**Main Features**
- Three hash-verified SUMO profiles (all hashes match at audit time).
- Logical structure on top of raw SUMO geometry (14 logical junctions, 23 roads, 2 roundabouts).
- Decorative environment guaranteed not to overlap roads or stops.

**Connection to Other Components.** Geometry feeds the engines (1), signal placement (3),
vehicle movement (4), and every renderer (6). Profile quality gates the whole Level 5 stack.

**What the Member Should Understand.** The difference between *simulated* geometry (drives
timing) and *decorative* geometry (drives pixels); why Level 2's bend and Level 3's side
road don't change simulated travel times; what a network hash protects against.

**Possible Professor Questions**
1. *Is the Level 2 curve simulated or just drawn?* — Drawn: the engine's 1-D distances are
   unchanged; the bend is a coordinate mapping of the same route.
2. *How many roads/junctions does Level 5 have?* — 56 normal + 126 internal edges, 20 SUMO
   junctions forming 14 logical junctions, 2 roundabouts, 23 bus stops.
3. *Why pin networks by hash?* — So a changed network file can never silently invalidate
   comparisons with the protected baseline profile.
4. *What does the decorative layer do to the simulation?* — Nothing: buildings and trees are
   clearance-checked scenery; removing them changes pixels, not a single metric.
5. *Which data file set is actually used?* — The illustrative assumption profile; the
   root `data/*.json` files are intentional placeholders the validator rejects.

---

## Member 3 — Traffic Lights and Traffic Control

**Assigned Area.** Signal timing and adaptive control across all levels — from formulas to
real-time supervision of the SUMO network.

**What This Component Does.** Decides when each movement may go: fixed cycles, phase plans,
and adaptive supervisors that override phases from live detector measurements.

**How It Works.** In Levels 1–3 each signal is either an average delay or a phase window
(buses arriving on red wait at the segment midpoint, then proceed). Level 4 uses a published
120-second plan: east–west green, protected left turn, north–south green, pedestrian
scramble, with all-red clearances. In Level 5 the network's built-in fixed programs run
underneath, while three supervisors intervene per step: a clearance supervisor at J14, a
clearance supervisor at J2, and an adaptive controller at J5/J10 that reads approach counts,
exit occupancy and bus presence, applies spillback and gap-out rules, extends green for
buses within limits, and guarantees a maximum wait. Only J3/J6/J9 simply run their built-in
programs untouched.

**Main Features**
- Adaptive control that is real (TraCI phase overrides with post-write verification), not animated decoration.
- Fail-closed behaviour: on controller errors the simulation halts into a labelled fault state.
- Deterministic, examinable L4 plan versus measurement-driven L5 supervision.

**Connection to Other Components.** Signals gate vehicle movement (Member 4) and bus
travel times (Members 1/5); detector placement depends on Member 2's geometry; states are
displayed by Members 6/7.

**What the Member Should Understand.** Fixed-time vs actuated vs adaptive control;
why clearance intervals exist; what spillback and gap-out mean; why supervision is
profile-gated (the baseline profile deliberately has no J2 controller).

**Possible Professor Questions**
1. *Which junctions are actually adaptive in Level 5?* — J14, J2 (default profile), and
   J5/J10; J3, J6, J9 run their network programs unchanged.
2. *Is the adaptivity built into SUMO?* — No: SUMO runs fixed programs underneath;
   external supervisors override phase and duration each step from detector data.
3. *How is safety preserved when overriding phases?* — Guarded writes with verification,
   clearance phases kept, and a fail-closed halt on error instead of guessing.
4. *Why does J5/J10 extend green for buses only conditionally?* — Extensions are capped
   and still subject to spillback cutoffs and maximum waits for other approaches.
5. *What would break if detectors were misplaced?* — Counts would mislead the controller;
   hence detectors are generated per profile from explicit bounds and reviewed as data.

---

## Member 4 — Vehicles and Traffic Flow

**Assigned Area.** Vehicle movement and counting: how traffic demand is specified,
how vehicles travel, and how throughput is measured on both engine families.

**What This Component Does.** It turns demand (how many vehicles, on which routes, when)
into movement, and movement into trustworthy counters.

**How It Works.** Levels 1–3: buses traverse segments in analytic time (free-flow ×
congestion + signal delay); there is deliberately no car-following — decorative cars are
Member 6's concern. Scenarios S0–S5 scale signals, capacity, fleet, or dwell times and can
be batch-repeated with different seeds for comparison against the S0 baseline. Level 5:
SUMO moves every vehicle microscopically; the worker reads departed/arrived counts each
second and accumulates them (cumulative totals), while mean speed/waiting are instantaneous
averages over vehicles currently in the network — two deliberately different semantics that
the dashboard labels carefully.

**Main Features**
- Cumulative throughput with an exact conservation identity (inserted = arrived + in network).
- Fail-closed snapshot extraction: a TraCI failure yields a labelled fault state, not zeros.
- Verified process cleanup for every stop path (no orphaned SUMO processes).

**Connection to Other Components.** Vehicle snapshots feed rendering (6), passenger
observation (5), signal supervision (3), and the persisted counters the dashboard (8) shows.

**What the Member Should Understand.** Cumulative vs instantaneous metrics; why the
conservation identity is a powerful correctness check; the difference between analytic
segment time and microscopic car-following.

**Possible Professor Questions**
1. *What does "vehicles inserted" actually count?* — Vehicles that entered the network up
   to now (cumulative), computed by summing SUMO's per-second departures.
2. *Is average car speed a trip average?* — No: it is the mean speed of cars in the
   network at that instant; the dashboard labels it as such.
3. *How do Levels 1–3 handle congestion without car-following?* — By a volume/capacity
   curve per segment applied analytically; interactions are statistical, not physical.
4. *How do you know no SUMO process leaks after stopping?* — Supervised shutdown with
   verified termination, exercised by tests including forced connection loss.
5. *Why does conservation hold exactly in the dashboard?* — Because counters are cumulative
   sums of the same events that move vehicles in/out; any drift would surface immediately.

---

## Member 5 — Buses and Passenger Management

**Assigned Area.** The complete passenger lifecycle: generation, waiting, boarding,
riding, alighting, tracking, and demand continuity.

**What This Component Does.** It treats passengers as accountable individuals: every
departed passenger must end up exactly one of walking-to-stop, waiting, onboard,
completed, or failed/removed — and the system proves it.

**How It Works.** Levels 1–3: seeded Poisson arrivals per stop/direction join FIFO queues;
buses board in arrival order up to capacity, dwell depends on boardings/alightings, and
statistics measure waiting (arrival→boarding) and journey (arrival→alighting) per person.
Level 5: continuous Poisson demand per line and origin (with a conservative last-feasible-
bus cutoff in the library; the live UI currently disables cutoffs — a documented open item),
SUMO persons walk to stops and wait, and a tracker reconciles four evidence channels
(departures, stop queues, onboard identities/counts, arrivals) every second. Waiting times
are verified per boarding from timestamps, never inferred from queue sizes; post-run,
waiting-time distributions are recomputed from SUMO's per-passenger files and cross-checked
two independent ways.

**Main Features**
- Conservation-gated accounting (`reconciliation_complete` only when identities balance exactly).
- Aggregate-only periods handled honestly (known IDs + remainder, never double-counted).
- Per-stop waiting averages always shown with their sample counts; stops with fewer than
  3 passengers are excluded from the headline chart rather than ranked on anecdotes.

**Connection to Other Components.** Observation channels come from Member 4's worker;
demand XML and personinfo artefacts feed Member 8's analytics; summaries persist via Member 9.

**What the Member Should Understand.** The passenger state machine end-to-end; why walking
is a derived residual in production; what "fail-closed" means for passenger channels;
how continuous demand differs from finite-batch demand.

**Possible Professor Questions**
1. *How do you know no passenger is lost?* — The tracker enforces departed = walking +
   waiting + onboard + completed + failed every step, and flags any inconsistency.
2. *Where do waiting times in the dashboard come from?* — Per-passenger ride-stage waiting
   times in SUMO's output files, cross-checked against stage timestamps (0.0 s max diff).
3. *What happens when only aggregate onboard counts are visible?* — Known IDs take precedence;
   aggregates fill the remainder; if they conflict, the snapshot is flagged incomplete.
4. *How is demand generated continuously without stranding early stops?* — Per-stop cutoffs
   derived from free-flow last-bus times minus walking/insertion margins (library-verified;
   live UI currently opts out — our known gap F-02).
5. *Why must per-stop averages carry sample counts?* — A stop with one passenger can top the
   chart by chance; the dashboard therefore filters the headline chart to n≥3.

---

## Member 6 — Visualization and Rendering

**Assigned Area.** Everything drawn: corridor playback, the Level 5 map renderer, camera
interaction, decorative traffic, and render performance.

**What This Component Does.** It turns simulation state into a legible city at interactive
rates — including when the user zooms and pans continuously.

**How It Works.** Levels 1–4 playback interpolates recorded bus poses between engine
snapshots (scrubbing never re-runs physics), and background cars are steered visually
around buses and red lights without ever affecting timings. Level 5 renders a cached
static layer (roads, junctions, stops, scenery — roughly 7,300 canvas items) plus a
dynamic layer whose per-vehicle items are reused frame to frame. Zoom/pan preview by
transforming tagged items, then a debounced crisp rebuild restores exact label sizes;
at far zoom-out, fine details (tree shadows/highlights, flowers) switch off by state
while item identities stay stable.

**Main Features**
- Item-reuse recorders: no wholesale delete/recreate per frame.
- Interaction-aware scheduling: dynamic redraws defer during pan/zoom and render the
  latest buffered frame on settle.
- Honest separation: decorative cars/buildings are labelled visual-only in effect —
  they cannot change a single metric.

**Connection to Other Components.** Consumes engine output (Levels 1–4) and live snapshots
(Level 5) from Members 1 and 4; geometry from Member 2; presented inside Member 7's shell.

**What the Member Should Understand.** Why memoised static geometry + reused dynamic items
beat naive redraws; what the affine camera preview distorts temporarily (text and line
widths) and how the debounced rebuild corrects it; the item-id stability invariant.

**Possible Professor Questions**
1. *Why doesn't zooming redraw everything every wheel tick?* — A cheap affine preview
   moves tagged items every 33 ms; the expensive exact rebuild is debounced to 90 ms
   after the last input.
2. *What is level-of-detail here, concretely?* — State-based: below scale thresholds,
   tree shadows/highlights, flowers, and roof details switch off while canopy/roofs stay.
3. *Do background cars affect bus times?* — No; they react to buses visually, never vice-versa.
4. *How are labels kept readable at all zooms?* — Junction/stop labels appear only above
   zoom thresholds and are placed clear of roads and each other at rebuild time.
5. *What is the heaviest part of the Level 5 scene?* — Decorative trees (1,482 × 3 items)
   and buildings (~284 × ~6 items) — static, cached, and reused rather than recreated.

---

## Member 7 — User Interface and Application

**Assigned Area.** The desktop application experience: shell, navigation, level mounting,
live-view chrome, controls, Live Monitor, and view lifecycle.

**What This Component Does.** Makes five different simulators feel like one application
with one navigation model, one theme, and one set of promises about what Stop, Back,
and closing the window actually do.

**How It Works.** A single window hosts five pages (Home, Simulation Center, Run Results,
plus Comparison and Reports, which are honestly labelled placeholders). Mounting a level
embeds its app — Levels 1–4 through a lifecycle observer, Level 5 by embedding the
SUMO viewer behind a host that replaces its standalone chrome with unified controls
(profile, scenario, speed, layers, camera, demand row with per-line rates, profile, seed).
The Live Monitor shows only instantaneous state ("happening now"), never full-run averages.
When a run finishes, the session is preserved hidden; the user lands on that exact run's
results and **Back** returns to the paused session. Closing the workspace finalizes
records silently — it never navigates.

**Main Features**
- Mount-without-launch discipline: opening the shell imports no engine and starts no SUMO.
- Post-stop exact-run navigation with in-memory chart extras captured before cleanup.
- Demand controls bound live to the viewer's variables (read at Start).

**Connection to Other Components.** Owns the finish-callback contract connecting engines
(1, 4) to the dashboard (8); hosts rendering (6); reads persistence (9) for history browsing.

**What the Member Should Understand.** The page lifecycle (show/hide/preserve), why the
Level 5 viewer is embedded rather than rewritten, and the exact semantics of Stop vs
Reset vs Close — three actions users routinely confuse.

**Possible Professor Questions**
1. *Why embed the SUMO viewer instead of rebuilding it in the shell?* — The viewer is a
   complete app; embedding preserves its tested behaviour while unifying chrome and lifecycle.
2. *What happens to my run if I navigate away mid-simulation?* — Post-stop sessions are
   preserved; leaving via workspace close finalizes the record *without* navigating.
3. *Stop vs Reset — difference?* — Stop finalizes and opens results; Reset only rewinds
   playback and never saves or navigates.
4. *Why does the Live Monitor avoid averages?* — It answers "what is happening now";
   cumulative questions belong to the Results dashboard, avoiding dual truths.
5. *Which pages are placeholders?* — Scenario Comparison and Reports; export lives inside
   Run Results today, and the placeholders say so rather than pretending.

---

## Member 8 — Dashboard and Statistics

**Assigned Area.** Post-run truth-telling: KPI catalogues, classification, the Results
page, generated findings, charts, and exports.

**What This Component Does.** Turns a stored record (and, for Level 5, its artefact files)
into accountable numbers: what happened, how passengers were served, and what stands out.

**How It Works.** Each record is first classified (notably: a Level 4 record is genuine
only if it carries the deterministic-timetable marker; SimPy mount artefacts are excluded
from analytics but preserved). KPI cards then render persisted values governed by per-metric
status — missing is "Unavailable", present zero is "0", Level 4 passenger metrics are
"Not simulated". Level 5 waiting/journey analytics are recomputed from the run's own
passenger files; the headline chart today shows only stops with at least 3 observed
passengers (Top-5 + View All). Findings are generated from the numbers (waiting share of
the average journey, worst adequately-sampled stop, coverage) — never templated claims.
Exports: JSON is the verbatim record; CSV is the flattened KPI cards.

**Main Features**
- Cohort completion (≈100% of departed) strictly separated from duration coverage (e.g. 29.1%).
- Every displayed number traceable to a persisted field or a named artefact derivation.
- Technical diagnostics (traffic counters, safety, overheads) collapsed below the story.

**Connection to Other Components.** Consumes Member 9's store and Member 5's derivations;
presents inside Member 7's page; export formats are a contract with Member 9.

**What the Member Should Understand.** Metric provenance per level; why Level 4 artefacts
are excluded rather than deleted; what the two exports do and do not contain.

**Possible Professor Questions**
1. *A run shows 100% completion but stopped at 29% — contradiction?* — No: 100% is the
   passenger cohort (everyone who departed finished); 29% is wall-clock coverage of the
   configured duration. The dashboard labels both, separately.
2. *Where does average waiting time come from in Level 5?* — Per-passenger waiting times
   in SUMO's output, summed per journey and averaged over completed journeys (n shown).
3. *Why are some Level 4 records excluded?* — Six early records were SimPy mount artefacts
   stored under Level 4; classification excludes them from analytics but preserves them.
4. *What does the CSV export contain?* — The KPI cards (key, label, value, unit, status, note);
   the JSON export contains the full record. Neither contains chart series.
5. *How are findings generated?* — From recorded values only (shares, worst adequately
   sampled stop, coverage), capped at three statements, with no invented thresholds.

---

## Member 9 — Data Management and Simulation Results

**Assigned Area.** Persistence and integration: the run store, finish observers, artefact
discoverability, launchers/configuration, and the contracts between subsystems.

**What This Component Does.** Guarantees that every finished run becomes one immutable,
queryable record — and that later analysis can find everything that record references.

**How It Works.** One SQLite table stores each record (metadata columns plus the full
record as JSON). Records are created "running", finished exactly once (terminal states are
immutable; repeated finishes return the first result), and orphaned running records from
crashed sessions are recovered as stopped-with-invalid-metrics on next open. Levels 1–3
persist engine metrics plus an additive passenger-service payload; Level 4 persists
timetable metrics with the genuine-model marker; Level 5 merges worker metrics, the
final passenger summary, and the run-directory pointer that makes artefact analytics
possible later. Tests always run against temporary stores via an environment override,
so the production history is never polluted by CI.

**Main Features**
- Zero-vs-unavailable discipline at rest: missing metrics store `null` with a status,
  genuine zeros store `0` with status available.
- One canonical launcher (`run_platform.py`); legacy launchers remain for reference.
- Artefact pointers (`run_directory`, demand metadata) make historical Level 5 runs
  re-analysable months later — until artefacts are cleaned, which the dashboard then
  reports as Unavailable rather than guessing.

**Connection to Other Components.** The hub: engines write through observers (1, 4, 5),
the dashboard (8) and exports read, the shell (7) supplies callbacks and navigation.

**What the Member Should Understand.** Finalize-once semantics; why the JSON blob design
was chosen (schema flexibility for five levels); the exact contents of each export.

**Possible Professor Questions**
1. *Why store the whole record as JSON in one table?* — Five levels have disjoint metric
   sets; one versioned blob with projected columns evolves without migrations per level.
2. *What happens if the app crashes mid-run?* — The orphaned "running" record is recovered
   as stopped with invalid metrics on next open — visible, not silently deleted.
3. *Can a finished record be edited?* — No: terminal records are immutable by design.
4. *How do tests avoid polluting the real history?* — An environment override redirects
   every test to a temporary store (enforced by an autouse fixture).
5. *What breaks if run artefact files are deleted?* — Only artefact-derived Level 5 charts;
   persisted counters and summaries remain, and the dashboard says so (Unavailable).

---

## Member 10 — Simulation Levels and Scenarios

**Assigned Area.** The level/scenario matrix itself: what each level models, which
scenarios exist per level, and how to choose and interpret them in discussion.

**What This Component Does.** Owns the comparative story: five levels, three engines,
scenario sets S0–S5 (Levels 1–3), S1–S4 (Level 5), and a fixed baseline (Level 4) —
and what each combination can and cannot prove.

**How It Works.** Levels 1–3 share scenarios: S0 baseline, S1 signal priority (greener
split), S2 dedicated bus lane (capacity effect), S3 larger fleet, S4 faster boarding/
alighting, S5 the composition of S1–S4. Level 5 scenarios are traffic-intensity route
files (S1–S4) over one of three pinned networks. Level 4 has no scenarios: it is the
fixed deterministic baseline against which signal-plan questions are posed analytically.
Choosing a level is choosing an evidence type: statistical (1–3), exact (4), or
microscopic-realistic (5).

**Main Features**
- Scenario deltas applied uniformly and validated (conflicting S5 leaves are rejected).
- Baseline-anchored comparison: batch runs report means spread across repeats vs S0.
- Profile choice at Level 5 (default adaptive-ready, protected baseline, experimental variant).

**Connection to Other Components.** Scenario definitions live in Member 2's datasets and are
applied by Member 1's modelling rules; interpretation belongs to Member 8's dashboard.

**What the Member Should Understand.** Why S5 composes without conflicts; why Level 4
refuses scenarios; what each Level 5 scenario file actually changes (vehicle demand mix,
not signals or passengers).

**Possible Professor Questions**
1. *What does each scenario change, concretely?* — S1 green split, S2 segment capacity,
   S3 fleet size/schedule, S4 dwell times; S5 composes S1–S4 with conflict rejection.
2. *Why does Level 4 have no scenarios?* — It is the fixed reference timetable; varying it
   would destroy its role as the analytic baseline.
3. *Are Levels 1–3 three different simulations?* — One engine, three layouts: geometry of
   presentation differs, simulated physics does not — and we say so openly.
4. *What do Level 5 scenarios S1–S4 change?* — Car route/demand files per scenario;
   passenger demand is configured separately (rates, window, profile, seed).
5. *How would you compare two scenarios fairly?* — Same engine/profile, multiple seeds,
   persisted records, then dashboard metrics with sample counts — never single-run anecdotes.

---

## How All Components Work Together (closing narrative)

Start at the shell (Member 7): the user picks a level and scenario (Member 10's matrix,
Member 2's data). The level's engine (Member 1 for Levels 1–4; Member 4's SUMO worker for
Level 5) runs the city — signals governed by Member 3's rules, buses and passengers by
Member 5's lifecycle, everything drawn by Member 6. Finishing — by completion or by Stop —
flows through Member 9's finish path into the store, preserves the live session, and opens
Member 8's dashboard on exactly that record. There, persisted metrics and (for Level 5)
the run's own artefacts are recomputed into the story: how long people waited, how long
journeys took, which stops and lines served them worst, and how much of the intended
run actually happened. The Team Leader (Member 0) owns the seams between all of the above
and the evidence that each seam holds.

*Retrospective note: this allocation describes how the completed project's responsibilities
can be organised for study and presentation. It does not claim any member personally
implemented the part assigned to them.*
