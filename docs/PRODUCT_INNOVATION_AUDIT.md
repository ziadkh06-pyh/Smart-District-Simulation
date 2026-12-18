# Smart District Mobility Lab — Full Product Audit & Innovation Roadmap

> **Nature:** read-only product investigation. No code, configuration, network, demand,
> database, or baseline was modified; no simulation/SUMO run or test was executed for
> this report. Claims are traced to the current source and to the verified architecture
> audit in `docs/audit_10member/`. Facts, limitations, and suggestions are labelled as such.
> **Gate respected:** P2.6.1-Y human visual UAT is still pending; nothing here starts
> P2.6.2/P2.6.3 or any implementation.

---

## 1. Executive Summary

Smart District Mobility Lab is a five-level urban transport simulation platform with an
unusually honest data culture for an academic project: every displayed number traces to a
persisted field or a named artefact, unavailable is never rendered as zero, and Level 4
refuses to invent passengers. Its deepest asset is Level 5 — a real SUMO microsimulation
(14 logical junctions, 2 roundabouts, 23 bus stops) supervised per-step by three TraCI
adaptive-signal controllers, with continuously generated passengers tracked individually
and reconciled by conservation laws.

Its deepest weakness is the opposite of missing technology: **the intelligence already
inside Level 5 is largely invisible.** Adaptive signal decisions happen without explanation,
congestion has no face, passengers suffer queues the user cannot see forming, and there is
no way to ask "what if?" and compare two runs — the Comparison page is a placeholder.
A first-time user sees vehicles move; they do not see a city being *operated*.

The five highest-value additions (detailed in §9/§13) require **no new simulation
capability** — they surface, compare, and explain data the system already produces:
**(1)** a signal-decision explainer, **(2)** run comparison (baseline vs modified),
**(3)** a control-center overview with bottleneck identification, **(4)** stop/passenger
experience inspection, and **(5)** a guided first-run journey with a decision-oriented
home screen. Together they convert a correct simulator into a demonstrable smart-city
product, at presentation-layer cost and zero risk to protected baselines.

## 2. Verified Current Architecture

**Three engines, one shell.**
- **Levels 1–3:** one custom SimPy discrete-event engine (`simulation/engine.py`) —
  prioritized heap events, FIFO stop queues, analytic segment times (BPR congestion ×
  signal delay, average or phase mode). The three levels share the *same* linear
  10 km/20-stop simulation; L2's bend and L3's side road are layout mappings, and
  background cars are visual-only. Playback interpolates the finished run; scrubbing
  never re-simulates.
- **Level 4:** deterministic closed-form timetable (fixed cruise/dwell, 25-min departure
  grid, 120 s four-phase signal plan). No passengers, by explicit design.
- **Level 5:** real SUMO via TraCI. A worker thread steps the simulation, steps three
  supervisors (J14 clearance, J2 clearance, J5/J10 adaptive) in order, extracts snapshots
  (vehicles, walking persons, TLS states, cumulative departed/arrived counters,
  instantaneous car speed/waiting), collects passenger observations atomically per channel,
  and publishes the latest snapshot to the Tk viewer (40 ms poll, rendering deferred
  during pan/zoom). Skipped-network arithmetic is exact: counters satisfy
  inserted = arrived + in-network on sampled records.

**Rendering.** L1–L4: Tk Canvas corridor renderer with interpolators. L5: cached static
scene (~7,300 items incl. 1,482 trees, 284 buildings) with positional item reuse, dynamic
layer with per-object group reuse, affine camera preview + debounced crisp redraw, and
state-based level-of-detail. The map was recently restored to its light original ground
with the legend overlay removed; buses keep their original gold/cyan/magenta liveries.

**UI & lifecycle.** Single Tk root; Home (level cards + static previews), Simulation
Center (mount seam), Run Results (dashboard), Comparison/Reports (placeholders).
Post-stop contract (verified in code and tests): finish → capture extras → session
preserved → exact-run Results; workspace close finalizes silently without navigation;
Reset never saves. Back returns to the paused session.

**Data.** SQLite run store (JSON-blob records, terminal immutability, orphan recovery);
Level 5 runs also leave XML artefacts (`summary`, `tripinfo`, `stopinfo`, `personinfo`,
demand, detector outputs) discoverable via the record's `run_directory`. Results metrics
come from persisted fields plus artefact recomputation (waiting/journey/bus analytics),
each labelled measured vs derived vs unavailable.

## 3. Existing Features Inventory

| # | Capability | Status | Evidence note |
|---|---|---|---|
| 1 | Five levels in one shell, one canonical launcher | Fully implemented | `run_platform.py`, `shell.py`, `registry.py` |
| 2 | SimPy engine L1–L3 (events, queues, BPR, dual signal modes) | Fully implemented | `simulation/engine.py`, `models/` |
| 3 | Deterministic L4 timetable + signal plan | Fully implemented | `level4_network.py`; passengers explicitly none |
| 4 | SUMO L5 live run (vehicles, buses, TLS display) | Fully implemented | worker + viewer + renderer |
| 5 | Adaptive supervision J14/J2/J5-J10 (real TraCI overrides) | Implemented, limited visibility | supervisors real; decisions unexplained in UI (W2) |
| 6 | Continuous Poisson passenger demand + per-stop cutoffs (library) | Implemented but **disabled in live UI** | `respect_service_cutoffs=False` at both entry points (W5) |
| 7 | Individual passenger tracking & reconciliation | Fully implemented | tracker conservation gates; walking is a derived residual |
| 8 | Live Monitor (instantaneous KPIs, bus lines, signal FSM labels) | Implemented but limited | labels exist; no explanations, no history (W2/W4) |
| 9 | Results dashboard (hero KPIs, breakdown, bus lines, stops, dynamics, Technical Details) | Fully implemented | gold/blue KPI pairs; n≥3 stop filter; honest Unavailable |
| 10 | Run history browsing + exact-run post-stop open | Fully implemented | picker hidden by default; session preserved on Back |
| 11 | JSON/CSV export (inside Results) | Fully implemented (scoped) | JSON = verbatim record; CSV = KPI cards only |
| 12 | Scenario Comparison page | **Placeholder** | disabled combos, "not connected" (W1) |
| 13 | Reports page | **Placeholder** | all export buttons disabled on that page (W1) |
| 14 | What-if exploration beyond preset scenarios | Partially implemented | L5 demand controls + profiles; no closures/capacity edits, no comparison loop |
| 15 | Junction/stop inspection | Partially implemented | click selects a stop (name revealed); badges/labels by zoom; no detail panel |
| 16 | Analytics libraries (`analytics_viz`, legacy exporter, batch runner) | Implemented libraries, unwired | tested as libraries; canonical path uses `run_results` instead (duplication W9) |
| 17 | Legacy stacks (V2, matplotlib stills, standalone apps) | Existing but superseded | parallel implementations, demo/test surfaces only |
| 18 | Test evidence | Implemented with known debts | 305 collected main-suite executions at last verification (304 pass + 1 passenger-default expectation failure); viewer suite 27/28 (stale signature hash) |

## 4. Current Product Strengths

1. **Metric honesty as a feature.** Unavailable ≠ 0, cohort completion ≠ duration
   coverage, cumulative ≠ instantaneous — consistently labelled. This is rare and
   immediately credible to an examiner who probes numbers.
2. **Real adaptivity, not animation.** Level 5 signal supervision genuinely reads
   detectors and overrides phases per step, with fail-closed behaviour.
3. **Passenger-level truth.** Waiting times derive from individual ride stages in SUMO's
   own output files, cross-checked against timestamps (0.0 s max discrepancy sampled) —
   most student simulators estimate these from queue snapshots; this one cannot be accused of that.
4. **Lifecycle discipline.** Stop/Reset/Close mean exactly three different things, and the
   code enforces it; records are immutable once finished; orphans are recovered, not hidden.
5. **Performance engineering that respects identity.** Item-reuse renderers, debounced
   transforms, interaction-aware dynamic deferral — smooth pan/zoom over ~7,300 items
   without sacrificing the stable visuals.

## 5. Top 10 Product Weaknesses (ordered by impact)

**W1 — The decision loop doesn't exist (Comparison is a placeholder).**
*Where:* Comparison page (disabled combos, "not connected"); Results has no cross-run view.
*Why it matters:* The central promise — *explore a change, see its impact* — terminates at
single-run description. A user can run peak demand, but cannot answer "was it better?"
without eyeballing two dashboards from memory. *Fix:* implement Comparison over persisted
records (see P1-1). This is the single largest product gap.

**W2 — Adaptive signals are invisible intelligence.**
*Where:* Live view (signal states shown as lamps/badges; J2/J14/J5/J10 text labels in the
monitor) with no reason attached. *Why it matters:* The project's most distinctive
technology reads as decoration; nobody can tell a held green from a default green.
*Fix:* decision explainer tying each phase change to its observed trigger (P1-2).

**W3 — No first-60-seconds story.**
*Where:* Home presents five level cards; nothing states the problem ("a district's buses
carry people through congestion — can signals and service design fix the waits?"), what to
run first, or what to look at. *Why it matters:* First-time users watch traffic move
without forming the question the project answers. *Fix:* narrative home + guided first run (P1-5).

**W4 — Congestion has no face.**
*Where:* Live map renders vehicles uniformly; no junction/segment load, queue, or delay
indication; post-run, only aggregate counters survive. *Why it matters:* Users cannot find
*where* the city hurts, which is the entire point of a smart-city overview.
*Fix:* Control-Center overview + hotspot layer from existing snapshot/detector data (P1-3).

**W5 — Passenger experience is aggregated away live.**
*Where:* Live Monitor shows waiting/onboard totals only; the per-stop pain (which stop,
how long, crowding) appears only after stopping (and stops with <3 passengers are filtered
even then). *Why it matters:* passengers are the project's moral centre, yet live they are
invisible as individuals; the user cannot feel a queue forming at BS10. *Fix:* live per-stop
crowding indicators + post-run stop inspection from tracked data (P1-4).

**W6 — The live→results connection is a leap, not a thread.**
*Where:* a run's live journey (vehicles moving, queues forming) and its dashboard (static
cards/charts) share numbers but no visual thread — you cannot click a past moment or a
stop and see its evidence. *Why it matters:* credibility suffers; users must take charts
on faith. *Fix:* stop/junction inspection that jumps between map, live state, and the
same run's results (P1-3/P1-4).

**W7 — What-if is configuration without consequences.**
*Where:* L5 demand row (from/until, per-line rates, profile, seed) and L1–L3 scenarios
change inputs, but nothing frames the experiment ("peak hour: +50% demand — what breaks?")
or compares outcomes. *Why it matters:* the simulation answers questions nobody asked it.
*Fix:* named what-if presets + Comparison (P1-1, P2-1).

**W8 — First-run friction and silent failure modes.**
*Where:* SUMO absence, profile mismatch, or missing artefacts degrade to text notes;
there is no setup check, no "your environment is ready" state, and no guided first run.
*Why it matters:* the first experience of the flagship level can be a dead Start button.
*Fix:* readiness check surface (SUMO present, profile hash OK) in the L5 mount (P1-5).

**W9 — Duplicated legacy stacks dilute the story.**
*Where:* V2 visualization, matplotlib stills, standalone interactive app, and three
unwired libraries (`analytics_viz`, legacy exporter, batch runner) all exist beside the
canonical path. *Why it matters:* reviewers cannot tell which surface is *the product*;
maintenance effort splits. *Fix:* archive/label legacy paths; one canonical story (P2-5).

**W10 — No narrative of consequence.**
*Where:* findings are three terse lines after stopping; signals, congestion, and passenger
pain are never causally linked on screen ("this junction held the bus → that stop's queue
grew → average wait rose"). *Why it matters:* the project *demonstrates* a mechanism but
never *narrates* it. *Fix:* explainable highlights tying detector events → signal decisions
→ bus/passenger effects (P1-2, P2-2).

## 6. Level 5 Deep Evaluation

**What Level 5 genuinely is today.** A real SUMO microsimulation (3 pinned network
profiles; default 182 edges, 20 junctions/14 logical, 2 roundabouts, 23 stops, 7 signal
controllers) driven through TraCI by a supervised worker: three adaptive supervisors
(J14 clearance, J2 clearance, J5/J10 adaptive) override fixed-time programs per step;
continuous Poisson passenger demand feeds a conservation-gated tracker; the Tk renderer
draws ~7,300 cached static items plus reused dynamic items at interactive rates; every run
persists counters + passenger summary + artefact pointer to SQLite.

**Where it is strong.** Microscopic realism (car-following, lane discipline, roundabouts,
turning traffic) that no analytic level can fake; genuine adaptivity with fail-closed
supervision; artefact-grade passenger analytics; performance engineering that keeps
pan/zoom fluid.

**Where it falls short as a product.**
1. *Intelligence without explanation* (W2): supervisors act, nobody narrates.
2. *No operational picture* (W4): no congestion/hotspot view despite detector data existing.
3. *Passengers invisible until the end* (W5): queues form off-screen; per-stop pain is
   post-hoc only, and small-n stops are filtered from the headline chart.
4. *Demand experiment half-wired* (W7/F-02): conservative per-stop cutoffs exist in the
   library but both live entry points disable them, so late demand can spawn after the
   last feasible bus — waiting analytics then measure a known artefact of configuration.
5. *No comparison loop* (W1): peak-vs-normal, adaptive-vs-fixed, demand +50% — all runnable,
   none comparable within the product.
6. *Fragile edges* (W8): SUMO missing from requirements, profile hashes verified only in
   tests, artefact analytics silently degrade when run directories are cleaned.

**Verdict:** Level 5 is a credible smart-city *engine* wearing a traffic-animation *interface*.
Closing that gap is presentation/integration work on existing data — not new simulation.

## 7. Proposed New Features

*Type key: NEW = genuinely new capability · IMP = improvement to existing capability ·
UI = UI/UX improvement · DOC = documentation/presentation improvement.*

### F1 — Signal Decision Explainer (Type C) · IMP/UI
1. **Name:** Signal Decision Explainer. 2. **What:** per-supervised-junction panel showing
current phase, observed conditions (approach counts, occupancy, bus approaching), the last
decision and its plain-language reason, plus a short rolling decision history.
3. **Problem:** adaptivity is invisible (W2). 4. **Interaction:** click a junction badge →
panel docks beside the map; history scrubs with simulation time. 5. **User sees:** "J5 held
green 6 s longer — bus approaching, exit clear" instead of a lamp changing colour.
6. **Uses:** existing supervisor summaries already in snapshots (FSM state, holds, blocked
counters, detector-derived counts the controllers already compute). 7. **New sim capability?**
No — presentation of existing controller state. 8. **Complexity:** Low–Medium.
9. **Impact:** High. 10. **Risks:** supervisor summary fields are terse; wording must stay
faithful (no invented reasons) — display observed condition + action, not motive.

### F2 — Run Comparison (Type F) · IMP (existing placeholder page)
1. **Name:** Compare Runs. 2. **What:** pick any two persisted runs (same level enforced);
side-by-side KPI deltas with % change, highlighted most-improved/most-degraded metrics,
and per-stop/per-line deltas for Level 5. 3. **Problem:** no decision loop (W1).
4. **Interaction:** two-slot picker on the existing Comparison page → delta dashboard.
5. **User sees:** "Peak demand: avg wait 6.3→9.1 min (+44%), BS10 9.9→13.2 min, completions
55→58" instead of two screenshots compared from memory. 6. **Uses:** `RunStore` records +
`build_run_view` (both exist); percentage-change helper already exists in analysis code.
7. **New sim capability?** No. 8. **Complexity:** Medium. 9. **Impact:** High.
10. **Risks:** cross-level comparisons must be blocked; artefact-derived metrics need both
runs' artefacts present (label Unavailable honestly).

### F3 — Smart City Control Center (Type A) · IMP/UI
1. **Name:** City Overview. 2. **What:** one-glance panel: network load, slowest junctions,
worst stops right now, bus service health (active buses, headway regularity), passenger
pressure (total waiting), each with a one-line cause hint from existing signals
("J5 saturated — exit occupancy 84%"). 3. **Problem:** no operational picture (W4).
4. **Interaction:** pinned beside the map / as Home's Level-5 card expansion; click a row →
zoom the map there. 5. **User sees:** the city as an operator sees it, not as a driver does.
6. **Uses:** snapshot counters, detector summaries, tracker aggregates — all already live.
7. **New sim capability?** No (ranking/hotspot = presentation of existing per-junction data;
full segment utilisation would need detector aggregation — medium). 8. **Complexity:** Medium.
9. **Impact:** High. 10. **Risks:** ranking must be labelled by its exact definition
(e.g. "by current queue estimate from tracker") to avoid implying new measurement.

### F4 — Stop & Passenger Inspection (Type D) · IMP/UI
1. **Name:** Stop Inspector. 2. **What:** click any stop (live or in Results) → live queue,
boardings/alightings so far, average wait of completed journeys from that stop, and — post-run —
its waiting distribution. 3. **Problem:** passenger pain is aggregated away (W5).
4. **Interaction:** map click or stops-chart row click. 5. **User sees:** "BS10 now: 9 waiting,
oldest 6 min; today: 4 boarded, avg wait 9.9 min". 6. **Uses:** tracker per-stop queues live;
personinfo-derived per-stop stats post-run (both exist). 7. **New sim capability?** No.
8. **Complexity:** Low–Medium. 9. **Impact:** High. 10. **Risks:** live per-stop waits for
still-waiting passengers are elapsed-so-far, must be labelled as such.

### F5 — Guided First Run & Product Narrative (Type G) · DOC/UI
1. **Name:** Guided First Run. 2. **What:** Home states the problem in one sentence, offers
"Run the 5-minute tour" (Level 5, peak scenario pre-set, passengers on), then routes the
user Stop → Results with the three findings highlighted. 3. **Problem:** no first-60-seconds
story (W3). 4. **Interaction:** one button on Home; dismissible, remember choice.
5. **User sees:** observe → understand → explore → analyse, without a developer narrating.
6. **Uses:** existing navigation, scenario presets, post-stop flow. 7. **New sim capability?** No.
8. **Complexity:** Low. 9. **Impact:** High (first impressions/demo judgement).
10. **Risks:** guided defaults must be labelled as presets, not hidden configuration.

### F6 — Named What-If Presets (Type B) · IMP
1. **Name:** What-If Presets. 2. **What:** one-click experiments — "Peak hour (+50% demand)",
"Quiet Sunday (−40%)", "More buses" (where fleet is configurable), each with a plain-language
expectation line and auto-suggestion to compare afterwards. 3. **Problem:** raw spinboxes pose
no question (W7). 4. **Interaction:** preset chips in the demand row / scenario picker.
5. **User sees:** named experiments whose consequences Comparison (F2) then judges.
6. **Uses:** existing demand vars, scenario files, profile/speed controls. 7. **New sim?** No
(road closures would be — excluded, see Rejected). 8. **Complexity:** Low.
9. **Impact:** Medium–High. 10. **Risks:** presets must not silently override user's manual edits.

### F7 — Congestion Hotspot Layer (Type E) · IMP/UI
1. **Name:** Hotspot Overlay toggle. 2. **What:** colour junctions/segments by current
queue/load estimate on the live map. 3. **Problem:** congestion has no face (W4).
4. **Interaction:** layer toggle beside Labels/Arrows. 5. **User sees:** red-rated junctions
without hunting vehicles. 6. **Uses:** detector occupancy + vehicle counts already in snapshots.
7. **New sim?** No. 8. **Complexity:** Medium. 9. **Impact:** Medium–High.
10. **Risks:** colour must not imply measurement where only estimates exist — legend states definition.

### F8 — Bus Service Health (Type A/D) · IMP
1. **Name:** Bus Service Panel. 2. **What:** per-line live boardings, onboard, headway
regularity, and buses-with-zero-boardings flagged with evidence (stop events present).
3. **Problem:** bus service quality is post-hoc only. 4. **Interaction:** Live Monitor section.
5. **User sees:** "B2: 2 active, 17 boarded, B2_2 ran 16 stops, 0 boardings (late rotation)".
6. **Uses:** tracker onboard/boarded counts, stop-event data. 7. **New sim?** No.
8. **Complexity:** Medium. 9. **Impact:** Medium. 10. **Risks:** zero-boardings must never be
labelled a defect without timing evidence (existing dashboard already follows this rule).

### F9 — Passenger Journey Replay (Type D) · IMP
1. **Name:** Journey Replay. 2. **What:** post-run, pick a completed journey and watch its
walk→wait→ride→walk path replayed on the map with its stage times. 3. **Problem:** journeys
are statistics, not experiences (W5/W6). 4. **Interaction:** Results → journey list → replay on map.
5. **User sees:** one passenger's 9.8-minute door-to-door story, stage by stage.
6. **Uses:** personinfo stages (already parsed for analytics). 7. **New sim?** No.
8. **Complexity:** Medium. 9. **Impact:** Medium (high demo value). 10. **Risks:** replay timing
must use recorded stage times only — no invented interpolation presented as observation.

### F10 — Network Performance Indicators (Type E) · IMP
1. **Name:** Junction Performance Table (post-run). 2. **What:** per-junction entries,
average wait, and throughput from detector/summary artefacts, worst-first.
3. **Problem:** results describe passengers/buses but not junctions. 4. **Interaction:** Results → Technical Details sibling section.
5. **User sees:** which junctions cost the city time. 6. **Uses:** detector outputs +
summary.xml (written today; currently unconsumed). 7. **New sim?** No, but new artefact
parsing. 8. **Complexity:** Medium. 9. **Impact:** Medium. 10. **Risks:** detector-output
formats are SUMO-version-specific; validate against recorded artefacts first.

### Rejected candidates (considered and deliberately NOT recommended)
- **Generic AI chatbot assistant** — decorative, ungrounded in sim state, high hallucination risk. Rejected.
- **3D/SUMO-GUI replacement** — breaks the preserved Tk architecture and baselines for spectacle. Rejected.
- **Road-closure what-ifs** — would require network/route edits to protected profiles. Deferred until a non-protected overlay mechanism exists (P3).
- **Procedural city generation / new networks** — high cost, dilutes the verified baseline story. Rejected for this roadmap.

## 8. Improvements to User Experience and Project Explanation

**The missing narrative.** Today the app opens on level cards. Nothing says: *"A district's
buses carry people through congestion. Signals and service design decide whether those
people wait. This lab lets you run the district, watch it struggle, change one thing,
and measure whether people were better served."* That single sentence, plus the guided
first run (F5), converts browsing into a story.

**User journey audit (target: Observe → Understand → Explore → Run → Analyse):**

| Stage | Supported today? | Gap |
|---|---|---|
| Observe the city | Yes — live map + monitor | No hotspot/operator layer (F3/F7) |
| Understand its problems | Partial — post-run charts only | Nothing live/causal (F1/F4/F8) |
| Explore possible changes | Partial — demand/scenario knobs | No named experiments, no closures/new fleets in L5 UI (F6) |
| Run the simulation | Yes | First-run friction (SUMO setup invisible) (W8) |
| Analyse the impact | Single-run only | No comparison (F2) — the loop is open |

**Smallest set to close the journey:** F5 (enter with a story) + F1 (signals explain
themselves) + F2 (judge the change) + F4 (passenger evidence) — all presentation over
existing data, in that dependency order.

## 9. Top 5 Recommended Features

1. **Signal Decision Explainer (F1)** — the project's most distinctive technology finally
   becomes visible: every adaptive decision carries its observed reason. Highest
   demo-differentiation per unit effort; zero simulation risk.
2. **Run Comparison (F2)** — closes the decision loop the whole product implies. Without
   it, every what-if (correctly) ends in "…and I can't tell if it helped."
3. **Smart City Control Center (F3)** — reframes the product from "traffic animation"
   to "city operations": the overview an examiner expects from a smart-city platform.
4. **Stop & Passenger Inspection (F4)** — puts the passenger — the project's moral
   centre — on screen while it happens, using data already tracked.
5. **Guided First Run (F5)** — cheapest item on the list; fixes first impressions and
   guarantees every evaluator experiences the full loop at least once.

These five beat flashier candidates (replay, hotspots, junction tables) because each
removes a *comprehension* blocker rather than adding a measurement: the data already
exists, the interfaces are localised, and together they complete the product narrative.

## 10. Prioritized Implementation Roadmap

### Priority 1 — High Impact, Practical (presentation over existing data; no sim-logic change)

| # | Feature | User value | Complexity | Dependencies | Affects L5 logic? | Independent? | Validation |
|---|---|---|---|---|---|---|---|
| P1-1 | Run Comparison (F2) | Decision loop closed | Medium | Store records; artefact presence checks | No | Yes (new page over existing store) | Two recorded runs diff vs manual recomputation; cross-level blocked |
| P1-2 | Signal Decision Explainer (F1) | Adaptivity becomes legible | Low–Med | Supervisor summary fields already in snapshots | No | Yes | Live session: every listed reason matches controller state at that step |
| P1-3 | Control-Center Overview (F3) | Operator's city picture | Medium | Snapshot/detector aggregates | No | Yes (panel beside monitor) | Values cross-checked vs monitor + trip artefacts |
| P1-4 | Stop/Passenger Inspection (F4) | Passenger pain visible live | Low–Med | Tracker per-stop queues (exist live) | No | Yes | Live counts vs post-run per-stop stats on same run |
| P1-5 | Guided First Run + narrative Home (F5) | First-60-seconds clarity | Low | Existing navigation/presets | No | Yes | Fresh-user walkthrough timed; no developer narration needed |

### Priority 2 — Strong Product Enhancements

| # | Feature | User value | Complexity | Dependencies | Affects L5 logic? | Independent? | Validation |
|---|---|---|---|---|---|---|---|
| P2-1 | Named What-If Presets (F6) | Experiments pose questions | Low | Demand vars; feeds P1-1 | No (values only) | Yes | Preset vs manual values identical at Start |
| P2-2 | Causal Findings (W10) | Results explain *why* | Medium | P1-2/P1-3 data | No | After P1-2 | Each claim traces to a recorded event/metric |
| P2-3 | Hotspot Overlay (F7) | Congestion becomes visible | Medium | Detector occupancy in snapshots | No | Yes | Hotspots match detector outputs on recorded run |
| P2-4 | Bus Service Health (F8) | Service quality live | Medium | Tracker + stop events | No | Yes | Zero-boarding flags carry timing evidence |
| P2-5 | Legacy disposition + startup hash check | Trust & clarity | Low–Med | Member 9/10 items | No | Yes | Hash banner test; legacy paths labelled |

### Priority 3 — Ambitious Future Ideas (require approval; some touch protected components)

| # | Feature | User value | Complexity | Dependencies | Affects L5 logic? | Independent? | Validation |
|---|---|---|---|---|---|---|---|
| P3-1 | Journey Replay (F9) | Experiential passenger story | Medium | Personinfo parsing (exists) | No | Yes | Replay stage times == personinfo stages |
| P3-2 | Junction Performance Analytics (F10) | Network diagnosis post-run | Medium | Detector artefact parsing (new) | No | Yes | Cross-checked vs summary.xml on recorded runs |
| P3-3 | Temporary closures / capacity edits | True what-if infrastructure | High | **Protected network changes — explicit approval required** | **Yes** | No | Baseline hashes unchanged for protected profile; variant profile only |
| P3-4 | Multi-seed scenario batches in UI | Statistical confidence in comparisons | Medium | Existing batch runner (library) | No | After P1-1 | Seed-spread reported, not single-run claims |

## 11. Risks, Dependencies, and Protected Components

- **Protected (do not touch without explicit approval):** E3/E4-J and default network
  profiles + hashes; accepted SUMO experiments (b0/b1/R14 lineages); signal programs in
  net files; demand/tracker semantics; production run store and its schema.
- **Approval gate:** P2.6.1-Y human visual UAT is pending — all P1 items are sequenced
  *after* it; this report starts no implementation and no P2.6.2/P2.6.3 work.
- **Data-availability risks:** artefact-derived features (F2/F4 post-run views) degrade to
  Unavailable when run directories are cleaned — UI must say so (existing honesty pattern).
- **Semantic risks:** cumulative-vs-instantaneous counters (already labelled), collision
  halving, waiting-time 0.0 fallback, J5/J10 fallback labelling — fixes belong to the
  data layer owners, flagged in the audit (F-04/F-09), before any explainer quotes them.
- **Contract risks:** snapshot/view/record shapes are consumed across members; additive
  changes only, coordinated via the integration owner.
- **Fidelity risk:** fake-TraCI tests cannot prove live semantics; every explainer claim
  must be validated against a recorded live session (P1-2 validation row).

## 12. Recommended Product Vision

> **Smart District Mobility Lab — a city operations sandbox:** run the district,
> watch it struggle, understand why, change one thing, and prove whether people
> were better served.

Concretely: Home states the problem and offers the guided run; the live view is an
operations floor (map + control center + signal explanations + passenger pressure);
what-if presets pose named experiments; running one and stopping lands on results that
both describe the run *and* compare it with its baseline. Level 5 is the flagship;
Levels 1–4 remain the teaching ramp that explains, in order, events → layouts →
deterministic timetables → microscopic reality. Nothing in this vision requires new
simulation capability in the near term — it requires completing the last mile between
capability and comprehension.

## 13. Final Recommendation: What Should We Build First, and Why?

**Build P1-2 (Signal Decision Explainer) first, then P1-1 (Run Comparison), then
P1-5/P1-4/P1-3 — in that order.** The explainer is the cheapest item (controller state
already flows in every snapshot), it is demonstrable in the first minute of any review,
and it de-risks everything downstream: once signal decisions are legible, the control
center (P1-3), causal findings (P2-2), and comparison narratives all have trustworthy
material to present. Comparison follows because it converts the whole product from
observation to decision-making. The guided first run (P1-5) should land before any
external demonstration, since it is the only item that fixes first impressions.

### The five things (final answer)

If only five additions are allowed, add, in order:
1. **Signal Decision Explainer** — because unexplained intelligence is indistinguishable
   from animation, and this project's adaptivity is real.
2. **Run Comparison** — because a mobility lab that cannot answer "did it help?" fails
   its central purpose.
3. **Smart City Control Center** — because operators think in hotspots and health, and
   the data to show both already exists.
4. **Stop/Passenger Inspection** — because passengers are the reason the system exists,
   and today they are invisible until afterwards.
5. **Guided First Run** — because comprehension is the multiplier on everything above:
   five features nobody discovers might as well not exist.

Each is presentation over existing, verified data; none touches a protected baseline,
none alters simulation logic, and together they complete the journey the product already
promises: **observe the city → understand its problems → explore possible changes →
run the simulation → analyze the impact.**


...[truncated 21648 chars]