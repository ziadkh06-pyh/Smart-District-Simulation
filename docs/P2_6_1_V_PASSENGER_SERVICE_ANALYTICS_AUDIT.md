# P2.6.1-V — Passenger Service Analytics Audit & Results Dashboard Specification (Read-Only)

**Final status: DESIGN READY FOR APPROVAL — NOT IMPLEMENTED.** No code, demand, routes, stops, signals, geometry, tracker, dashboard, schema, record, or baseline changes; SUMO/TraCI not launched; no simulation started. Evidence: current source traces + read-only parsing of your latest run's own artefacts (`j2_r14_scurve_isolated_…_20261215_180818`: departed 61, completed 61, failed 0, sim 2036/7200 s) — every number below is either computed from that run's artefacts in this audit or labelled as a definition for future computation. Nothing is invented.

## 1. Executive summary

The dashboard's core problem is not missing passengers — it is that **the best passenger evidence (SUMO `personinfo.xml` + `stopinfo.xml` in the run directory) was never mined**, while the page foregrounded traffic counters and a mixed-unit chart. Those artefacts contain, per completed journey, exact waiting times, ride durations, and per-stop boarding events. With them, the service-quality questions you asked can be answered *exactly* for Level 5 historical runs today — no new capture needed. Headline verified results for your latest run (61 completed journeys): **mean waiting 375.6 s, median 377 s, p95 718 s, max 1019 s; mean journey duration 561.3 s**; boardings B1_1 21 / B1_2 5 / B2_1 18 / B2_2 **0** / B3_1 16 / B3_2 1 — unevenness is real, structural (departure spacing), and traceable stop by stop (worst avg waits: BS21 704 s n=1, BS10 596 s, BS17 573 s, BS19 544 s; best: BS11 34 s, BS05 51 s).

## 2. Dimension discipline (applies to every metric below)

- **Cumulative** (ever, up to stop point) ≠ **instantaneous/at-stop** (waiting/onboard right now) ≠ **per-journey** (completed journeys only). Every dashboard number must carry its dimension in the label.
- **Passenger cohort completion** (completed ÷ departed) ≠ **duration coverage** (sim time ÷ configured). Your run: cohort 61/61 = 100%, coverage 2036/7200 = 28.3% — both displayed, never conflated (P2.6.1-U fix retained).
- **Waiting time** ≠ queue size. Queue snapshots must never be averaged into a waiting-time claim.

## 3. Metric definitions (exact, with sources)

### 3.1 Level 5 — from SUMO artefacts (preferred) and tracker (secondary)

| Metric | Exact definition & formula | Source fields | Population / exclusions | Your run (computed in this audit) |
|---|---|---|---|---|
| **Average total waiting time (completed journeys)** | For each completed journey *j*: `wait_j = Σ_ride stages waitingTime` (= Σ (ride.depart − preceding walk.arrival), verified identical, max diff 0.0 s on 61 journeys). Metric = mean(wait_j) | `personinfo.xml` ride-stage `waitingTime` (or stage timestamps) | Completed journeys with ≥1 ride; incomplete journeys excluded (stated denominator) | **375.6 s** (n=61) |
| **Average waiting per boarding event** | Per ride stage: `wait = ride.waitingTime` (= ride.depart − walk.arrival). Mean over ride stages | `personinfo.xml` ride stages | All ride stages of completed journeys (single-ride trips today ⇒ identical distribution to per-journey) | 375.6 s (same, single-ride demand) |
| **Average waiting by stop** | Mean of per-boarding waits grouped by origin stop. Origin stop is **not** in personinfo stages (verified attrs) — join by passenger ID to the run's `passengers_demand.rou.xml` walk `busStop` | personinfo (wait) + demand XML (origin stop), same run_dir | Completed journeys' boardings only; stops with n=1 flagged as anecdotal (show n beside every average) | Worst: BS21 704 s (n=1), BS10 596 s (n=4), BS17 573 s (n=1), BS19 544 s (n=2); best: BS11 34 s (n=1), BS05 51 s (n=3) |
| **Waiting distribution** | Median / p95 / max of per-journey `wait_j` | as above | Completed journeys | median **377 s**, p95 **718 s**, max **1019 s** |
| **Journey duration** | `duration` per personinfo (depart→arrival incl. walk+wait+ride) | personinfo attrs | Completed journeys | mean **561.3 s**, median 567 s, p95 972 s |
| **In-vehicle time** | Σ ride-stage `duration` | personinfo ride stages | Completed journeys | mean ≈ journey − wait − walks (per-stage fields available; compute at display time from stages, never assumed) |
| **Walking time** | Σ walk-stage `duration` | personinfo walk stages | Completed journeys | available per stage |
| **Completion rate** | completed ÷ departed (both cumulative from tracker summary) | `passenger_summary` metadata | Departed>0 required, else Unavailable | 61/61 = 100% |
| **Boardings per bus / per line** | Count ride stages by `vehicle` / line prefix | personinfo ride stages (cross-check: `stopinfo.xml` Σ`loadedPersons` per bus) | All ride stages (incl. incomplete journeys if present) | B1_1 21, B1_2 5, B2_1 18, B2_2 **0**, B3_1 16, B3_2 1; lines B1 26 / B2 18 / B3 17 |
| **Passenger-seconds per bus** | Σ ride `duration` over that bus's ride stages | personinfo | — | B1_1 ≈2393 s (21×113.9) in the P2.5.30 reference; compute per run at display time |
| **Peak occupancy** | Persisted scalar `peak_bus_occupancy` (max single-bus, tracker) | RunRecord metrics | Whole run | 37→(your run 37 peak *queue*; occupancy peak from record) |
| **Bus utilization %** | `passenger-seconds ÷ (80 × bus_active_seconds)` only if active span is defined from stopinfo first-event→run-end; otherwise **do not show %** — report boardings + passenger-seconds (defensible, no invented denominator) | personinfo + stopinfo | Per bus | Computable in future display from artefacts; denominator definition needs approval (§10 D-3) |
| **Passengers served per stop** | Σ `loadedPersons` (+ separately `unloadedPersons`) per `busStop` | `stopinfo.xml` (95 bus-stop events in your run; B2_2 has 16 stop events with 0 loaded — it ran and stopped, nobody boarded: timing, not a tracking loss) | All stop events | per-stop table available; worst-served = demand origins with 0 served (join demand XML) |

**Tracker counterparts (live, not historical):** `verified_wait_duration_s` accumulates only when individual boarding is observed (WAITING→ONBOARD transition); with aggregate-only occupancy (the observed SUMO mode — completed_avg_wait_s is `None` in your record) tracker waiting averages are **unavailable**, and `live_avg_wait_s` is an instantaneous mean over *currently waiting* passengers — a different metric that must never be presented as journey waiting time. Personinfo artefacts are therefore the authoritative historical source for L5 waiting analytics.

### 3.2 Levels 1–3 — engine passenger records (in-session) + persisted aggregates

Definitions from `analysis/passenger_statistics.py` (verified): generated = `arrived_passengers` (all passenger records); per passenger: **waiting = boarding_time − arrival_time**, **in-vehicle = alighting − boarding**, **journey = alighting − arrival** (no walking modeled, no transfers — single boarding per passenger). Persisted record carries avg/min/max waiting, avg/min/max/p95 journey, and avg in-vehicle (exact means over completed passengers per existing tested code) — note there is **no persisted p95 waiting** key, so p95 waiting is in-session-only for L1–3. Per-stop waiting = group completed passengers by `origin_stop_id` — computable **in-session** from the output dict; **not persisted** (historical records lack it → requires the §9 capture decision). Queue snapshots must not be used as waiting-time proxies.

### 3.3 Level 4
All passenger metrics: **Not simulated** (unchanged). Timetable metrics as in P2.6.1 (genuine records only).

## 4. Traffic & safety availability

- **L5 persisted:** inserted/arrived (cumulative counters), active cars/buses (end snapshot), end mean car speed/wait (snapshot, not trip averages), collisions/teleports (cumulative). **Artefacts:** `tripinfo.xml` per-arrived-vehicle duration/routeLength (your run: 415 trips, mean duration 204.5 s, mean length 1698 m → per-trip avg speeds computable; buses absent because still circulating at stop — tripinfo contains only arrived vehicles), `summary.xml` per-second series (loaded/arrived/running/meanSpeed/meanWaitingTime — genuine time-series, in-network = loaded−arrived verified identity this run 511=415+90+6).
- **L1–3:** segment traversals in-session (per-segment travel/signal-delay/free-flow → trip speeds derivable in-session); persisted: only `avg_bus_delay_min` aggregate.
- **L4 genuine:** trip records in-session (signal waits per trip); persisted aggregates only.
- **Collisions (explicit decision, mission §6):** removed from hero and executive summary; no collision chart; retained only inside collapsed **Safety Diagnostics** (collisions + teleports with exposure note) in detailed statistics. Zero remains displayed there as a genuine recorded zero; no claim that collisions are structurally impossible. Detection logic untouched.

## 5. Metric availability matrix

Key: **P** persisted · **A** artefact-reconstructable · **C** captured-in-session only · **U** unavailable.

| Metric | L1 | L2 | L3 | L4 | L5 |
|---|---|---|---|---|---|
| Avg waiting (completed) | P | P | P | Not simulated | A (personinfo); tracker usually None |
| Waiting median/p95/max | P (min/max/p95 journey; wait p95 in metrics set) | P | P | Not simulated | A |
| Avg journey / in-vehicle | P | P | P | Not simulated | A |
| Per-stop avg waiting | C | C | C | Not simulated | A (personinfo × demand join) |
| Boardings per bus/line | C (output bus_id per passenger) | C | C | Not simulated (trips ≠ boardings) | A (personinfo/stopinfo) |
| Peak occupancy | C (positions) | C | C | n/a | P (scalar) |
| Waiting/onboard time-series | C (queues/positions) | C | C | n/a | C (captured series) / A-partial (personinfo reconstruction) |
| Vehicle trip times/speeds | C (traversals) | C | C | n/a | A (tripinfo/summary.xml) |
| Collisions/teleports | U (no model) | U | U | U | P (counters) |

## 6. Proposed L5 dashboard hierarchy (specification, not implemented)

1. **Header:** Simulation Results · status pill · coverage subline (as P2.6.1-U, retained).
2. **Executive summary:** completion progress (cohort) + duration coverage as separate labelled facts; hero stats: **Average Passenger Waiting Time (completed)** (artefact-derived, n stated), **Completed journeys / completion rate**, **Average Journey Duration**, **Peak Waiting Queue** (supporting). Collisions/teleports absent from hero.
3. **Passenger Outcomes + Journey flow** (P2.6.1-U outcomes panel retained, values from summary; completion rate card retained labelled derived).
4. **Primary charts** (near top, axes/units/legends/source captions): Waiting-by-stop (horizontal bars with n labels, worst-first), Waiting-time distribution (histogram from personinfo waits), Waiting+Onboard over time (captured or personinfo-reconstructed, source-labelled), Journey-duration distribution (personinfo), Boardings per bus/line (personinfo/stopinfo).
5. **Traffic & Safety (secondary):** flow reconciliation panel, vehicles-in-network series (summary.xml), trip speed/time stats (tripinfo), then collapsed Safety Diagnostics incl. collisions/teleports.
6. **Bus Performance:** per-bus boardings/passenger-seconds/avg ride (artefacts), per-line rollups, zero-boarding buses called out factually with stop-event evidence (e.g. “B2_2: 16 stop events, 0 boardings — ran after queues drained; traced, not assumed defect”).
7. Findings (waiting-time leaders, uneven boardings, cohort/duration statements) → Technical Diagnostics collapsed → provenance footer → export.

L1–3 adaptation: hero = avg waiting, avg journey, completed, added travel time; outcomes from persisted counts; charts = captured queue series + persisted aggregate bars only where series unavailable; per-stop waiting section appears only when captured (just-finished run) with “not stored for historical records” note otherwise. L4: trips/signal-wait/layover/headway story; passenger sections absent with the Not-simulated banner.

## 7. Minimal additional capture required (future, separately approved)

- **L5:** none — artefacts already persist per run (demand XML + personinfo + stopinfo + summary + tripinfo in run_dir; record metadata carries `run_directory`). Historical runs whose directories were cleaned lose A-tier metrics (honest Unavailable).
- **L1–3 per-stop waiting (historical):** persist per-stop waiting aggregates (nested dict in `available_metrics`, precedent: L4 `route_headways`) computed at engine completion in the persistence observer — additive record content, no schema change. Until then: captured-session only.
- **L5 captured waiting/onboard series:** already captured in-memory (P2.6.1-S); persisting it (artefact reference) is optional D-4 territory from P2.5.28D — not required for artefact-reconstructed charts.

## 8. Risks & unresolved decisions

- **D-1:** adopt personinfo as authoritative L5 waiting source (artefact-derived section) vs tracker-only (usually unavailable) — recommended artefact-primary with tracker values shown only when `available`.
- **D-2:** completion-rate display (derived ratio) — retain labelled-derived or drop.
- **D-3:** bus utilization % denominator definition (active span source) vs boardings+passenger-seconds only (recommended v1: counts/seconds, no %).
- **D-4:** L1–3 per-stop capture into records (additive nested metrics) yes/no.
- Bias notes: completed-only averages exclude still-waiting passengers (stopped runs understate eventual waits — denominator must always print); per-stop n=1 averages are anecdotal (show n); artefact reconstruction requires matching demand XML in same run_dir.

**Confirmation:** read-only audit — engine, tracker, demand, routes/stops/signals/geometry, dashboard logic, RunStore schema/records, and baselines unchanged; SUMO not launched; no simulation started; the only file created is this report. **Final status: DESIGN READY FOR APPROVAL — NOT IMPLEMENTED.** Stop here for your approval of §8 decisions before any capture/dashboard implementation.
