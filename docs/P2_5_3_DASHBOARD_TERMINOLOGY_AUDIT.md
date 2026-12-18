# Stage P2.5.3 — Dashboard Terminology Audit (Levels 1–5)

**Audit date:** 14 December 2026  
**Scope:** Read-only source inspection of the active working copy `D:\unified_urban_simulation_ui_b`.  
**Status:** Audit report only. No application terminology or behavior was changed.

## A. Executive Summary

The dashboards distinguish live state from completed-run metrics in their data binding, but that distinction is not consistently obvious in labels. Levels 1–3 share a live corridor dashboard; Level 4 uses a deterministic timetable model; Level 5 combines SUMO vehicle, signal, and optional passenger monitoring.

The most serious terminology risks are:

1. **`STOPPED VEH` is a thresholded speed count**, not an engine “stopped” status: it counts snapshot vehicles below 0.3 m/s.
2. **`WAITING PAX`, `ONBOARD PAX`, `WALKING PAX`, `UNKNOWN ONB`** use unexplained abbreviations. Similar passenger labels across Levels 1–3 and 5 have different data lineage.
3. **`Avg wait now`** is the live mean elapsed waiting time among passengers currently waiting, in seconds. It is not a final or all-passenger average.
4. **Level 4 `Avg Sig Wait`** is the mean signal waiting among trips that entered the junction by the current model time. It is not the count or average for buses currently waiting.
5. **Units vary or are implicit:** simulation time is minutes in Levels 1–4 and seconds in Level 5; live speeds are m/s, configured bus speed is km/h, and Level 4 headway is minutes.
6. Scenario and profile codes (`S0`–`S5`, `j2_accepted_v5`) support reproducibility but need a plain-language name and description beside them.

Most confusing abbreviations: PAX, VEH, AVG, ONB, Jct HW, Deps, Sig, E-Pay, and sched. Level 4 has no passenger demand; its passenger metrics are not applicable, never zero.

### Method and limits

Inspected active-workspace source for `platform_shell/live_dashboard.py`, `level5_adapter.py`, `pages.py`, `registry.py`, `visualization/urban_app.py`, `urban_model.py`, `level4_network.py`, and Level 5 profile, viewer, worker, and passenger-tracker files. This covers the app shell, controls, live dashboards, metric strip, scenario/profile selectors, and monitoring text. Map topology IDs and decorative annotations are noted where relevant, not treated as dashboard KPIs. No desktop app, SUMO, or TraCI was launched. Labels/tooltips only visible at runtime and actual clipping/accessibility were not verified.

Priority: **Critical** could communicate incorrect information; **High** materially ambiguous; **Medium** correct but overly technical or abbreviated; **Low** minor wording consistency.

## B. Level-by-Level Audit

### Level 1 — Straight Corridor

Level 1 shares the corridor dashboard with Levels 2–3. Its live bus states come from `bus_interp.state_at(time_min)`; waiting-at-stop count sums two queue values from `queue_interp.queues_at(time_min)`. Decorative cars are excluded from live dashboard counts.

| Current Label | Proposed Label | Meaning / Definition | Reason for Change | Priority |
|---|---|---|---|---|
| `Level 1 — Straight Road` / `Straight Corridor` | `Level 1 — Straight Corridor` | Selected two-way corridor geometry. | Shell and visualizer use inconsistent names. | Medium |
| `Urban Bus Corridor` | `Bus Corridor Simulation` | Levels 1–3 visualizer title. | Make the title match the selected level/layout. | Low |
| `Scenario:` | `Scenario` plus plain-language name and `(Sx)` | Selects scenario configuration S0–S5. | Keep ID for traceability but do not make it the only name. | Medium |
| `Traffic (veh/h):` | `Traffic demand (vehicles/hour)` | Configured traffic input rate. | Expand unit abbreviation and distinguish input from observed traffic. | Medium |
| `Buses:` | `Bus fleet size` | Configured bus count. | Distinguish fleet size from currently active buses. | Medium |
| `Bus Speed (km/h):` | `Configured bus speed (km/h)` | Configured operating-speed parameter. | Distinguishes control setting from observed speed. | Low |
| `Signal Green Ratio:` | `Signal green-time share` | Configured green ratio, displayed as a decimal. | “Ratio” alone does not state what the ratio describes. | Medium |
| `SIM TIME` (`x / ym`) | `Simulation time (min)` | Current simulated time and horizon, both in minutes. | Expand abbreviation and show unit; this is not real elapsed time. | Medium |
| `ACTIVE BUSES` (`a / n`) | `Buses in service` (`a of n`) | Buses currently travelling or dwelling; terminal layover excluded. | “Active” is vague; show the counted states and denominator. | High |
| `WAITING PAX` | `Passengers waiting at stops` | Current sum of two queue categories from the corridor queue interpolator. | Expand PAX and name location. | High |
| `ONBOARD PAX` | `Passengers on buses` | Sum of passenger counts across interpolated bus states. | Expand PAX. | Medium |
| `In Transit` | `Buses travelling` | Current buses with `in_transit` state. | Names the counted object in plain language. | Low |
| `At Stops` | `Buses stopped at stops` | Current buses with `dwelling` state. | Distinguishes stop dwelling from terminal layover. | Medium |
| `Waiting at Signal` | `Buses waiting at signals` | Current buses flagged as waiting at signals. | Names counted object; plural is clearer. | Medium |
| `At Terminal` | `Buses at terminal layover` | Current buses in `layover` state. | “At terminal” alone is ambiguous. | Medium |
| `OPERATIONAL STATUS` | `Current bus status` | Live state breakdown. | Signals this is current status, not run performance. | Medium |
| `LIVE MONITOR` / `LIVE NOW` | `Live monitor` / `Current state` | Instantaneous dashboard. | Sentence case and clearer section title. | Low |
| `READY`, `PLAYING`, `PAUSED`, `FINISHED`, `STOPPED`, `ERROR` | `Ready`, `Running`, `Paused`, `Completed`, `Stopped`, `Error` | Run/playback states. | “Playing” can mean animation only; “completed” is more formal. | Medium |
| `Wait`, `Journey`, `Bus Delay`, `Sig`, `Dwell`, `Pax` in results strip | `Average passenger wait (min)`; `Average passenger journey (min)`; `Average bus delay per segment (min/segment)`; `Average signal delay (s)`; `Average stop dwell (s)`; `Passengers completed` | Run results from session metrics and event/traversal breakdown, not current state. Signal delay is averaged over recorded segment traversals; dwell averages qualifying paired event intervals. | Current strip omits “average,” mixes short forms, and lacks a run-results heading. | High |
| `vs S0: Delay …%, Wait …%` | `Change from baseline (S0): bus delay …%; passenger wait …%` | Percent changes relative to S0 metrics. | Expand `vs` and state metric names. Explain direction in accompanying help. | High |
| `Dedicated Bus Lane (cap …)` / `Mixed (cap …)` | `Dedicated bus lane (capacity …)` / `Mixed traffic (capacity …)` | Lane configuration and a capacity parameter. | Expand abbreviation. Capacity unit/meaning is not established by displayed text. | High |
| `Green …%` | `Signal green time …%` | Configured green ratio × 100. | Clarifies this is a setting, not signal performance. | Medium |
| `E-Pay …/…s` | `Electronic payment boarding/alighting time: …/… s per passenger` | Configured boarding and alighting seconds per passenger. | “E-Pay” and slash are unclear; label both values. | High |
| `Simulation Metrics: unavailable` / `n/a` | `Run results unavailable` or `Not applicable` | Metric data absent or out of scope. | Unavailable, not applicable, and true zero must remain distinct. | Medium |
| `10 km Linear Corridor`, `20 Stops (ST01–ST20)`, `BUS LANE`, `Red Signal`, `Dwell`, `Layover` (map text) | `10 km corridor`, `20 stops`, `Bus lane`, `Red signal`, `At stop`, `Terminal layover` where space allows | Map scale, stop identifiers, lane and current bus annotation. | Improve casing and clarify state; retain stop IDs for traceability. | Low |

The exact public meaning of the two summed queue categories is not established here; do not name them separately without confirming the engine definition.

### Level 2 — Curved Corridor

Same controls, dashboard metrics, and definitions as Level 1; the difference is the 90-degree corridor bend.

| Current Label | Proposed Label | Meaning / Definition | Reason for Change | Priority |
|---|---|---|---|---|
| `Level 2 — L-Shaped Road (90° Turn)` / `Curved Corridor` | `Level 2 — Curved Corridor (90° turn)` | Corridor geometry with a right-angle turn. | Standardize name; “curved” alone might imply a smooth arc. | Medium |
| Shared Level 1 dashboard labels | Use the Level 1 wording verbatim | Same underlying metrics and states. | Equivalent metrics should have consistent names. | Medium |
| `Scenario Sx · source label` | `Scenario: [plain-language name] (Sx)` | Selected scenario and source. | Plain-language name first; retain ID. | Medium |

No Level 2-specific dashboard KPI was identified; Level 1 metric definitions apply.

### Level 3 — T-Junction

Level 3 uses the corridor dashboard and run-result strip. The side-road depiction is described as visual context; no separate side-road dashboard count was established.

| Current Label | Proposed Label | Meaning / Definition | Reason for Change | Priority |
|---|---|---|---|---|
| `Level 3 — T-Junction` | `Level 3 — T-junction` | Corridor connected to a perpendicular side road. | Standard title casing. | Low |
| Shared Level 1 dashboard labels | Use the Level 1 wording verbatim | Same corridor metric definitions. | Cross-level consistency. | Medium |
| `Side Street (Visual Context)` | `Side street (visual context only)` | Side road drawn for context. | Preserve qualification so users do not infer measured side-road traffic. | High |
| Map `Red Signal`; dashboard `Waiting at Signal` | `Red signal`; `Buses waiting at signals` | Signal aspect and interpolated current bus state. | Align terminology; do not imply signal health. | Medium |

### Level 4 — Four-Way Junction

Level 4 uses a deterministic timetable model with six buses on routes R1–R3, two per route. Passenger-demand fields are explicitly `None` because Level 4 does not simulate passenger demand.

| Current Label | Proposed Label | Meaning / Definition | Reason for Change | Priority |
|---|---|---|---|---|
| `Level 4 — Four-Way Junction` / `X-Junction (4-Way)` | `Level 4 — Four-Way Junction` | Deterministic junction with three bus routes. | Consistent and immediately understandable public name. | Medium |
| `Deterministic Baseline — S0–S5 N/A` | `Deterministic timetable model (scenarios not applicable)` | Model type; corridor scenarios do not apply. | “Baseline” can imply an experiment baseline comparable to S0. | High |
| `SIM TIME` | `Simulation time (min)` | Current timetable-model time and horizon. | Expand abbreviation; not wall-clock time. | Medium |
| `ACTIVE BUSES` (`x/6`) | `Buses in service (x of 6)` | Travelling plus dwelling buses; layovers excluded. | State definition and denominator. | High |
| `WAITING SIGNAL` | `Buses waiting at signals` | Current number of bus states flagged at signal. | Add counted subject. | Medium |
| `SIGNAL PHASE` (`EW Green`, `R3 Left`, `All-Ped`, `All-Red`) | `Current signal phase` with expanded names | Current phase returned by deterministic phase evaluator. | Expand directional and route shorthand; preserve IDs in technical details. | Medium |
| `In Transit`, `At Stops`, `Waiting at Signal`, `At Terminal` | `Buses travelling`, `Buses stopped at stops`, `Buses waiting at signals`, `Buses at terminal layover` | Current bus-state counts. | Match the shared glossary and identify the object. | Medium |
| `Routes` with `R1:… · R2:… · R3:…` | `Buses in service by route` (`Route 1 (R1)…`) | Per-route travelling plus dwelling count divided by two scheduled buses. | Explain route IDs and denominator. | High |
| `Now: Active …, Layover …` | `Current: buses in service …; buses at terminal layover …` | Current state. | “Active” is vague. | Medium |
| `So far: Deps …, Completed …` | `By this time: departures …; completed trips …` | Cumulative departures by time and trips whose terminal arrival has occurred. | Expand abbreviation and identify completed items as trips. | High |
| `R1/R2/R3 Jct HW …` | `Average junction headway by route (min)` | Outbound route headway report evaluated through current model time; `jct_avg` is in minutes. | `Jct HW` is opaque; show statistic, scope, and unit. | High |
| `Avg Sig Wait …` | `Mean signal waiting time for trips that reached the junction (s)` | Mean stored signal waiting among trips with junction entry by current model time. | Not the current waiting-bus count; current wording invites that misreading. | Critical |
| `Min Layover …` | `Minimum completed terminal layover (min)` | Minimum actual layover among completed layovers by current model time. | Add unit and eligibility condition. | High |
| `Pax Wait/Journey/Comp: N/A` | `Passenger demand not simulated in Level 4` | Waiting, journey, and completed passenger metrics are `None`. | Avoid abbreviation and distinguish not simulated from zero. | Critical |
| `Deterministic timetable · No passenger demand.` | `Deterministic timetable model · Passenger demand not simulated` | Model scope note. | More explicit academic wording. | Medium |

### Level 5 — Smart District

Level 5 dashboard values are derived from SUMO live snapshots and the passenger tracker when enabled. Before Start, in OFF mode, or during telemetry failure, passenger metrics may be unavailable (`—`); this is not zero.

| Current Label | Proposed Label | Meaning / Definition | Reason for Change | Priority |
|---|---|---|---|---|
| `Level 5 — Smart District Live Network` | `Level 5 — Smart District Traffic Network` | SUMO network with live traffic/signal visualization. | “Live Network” may imply live topology changes. | Low |
| `SIM TIME` | `Simulation time (s)` | SUMO simulation time and duration in seconds. | Unit differs from Levels 1–4; state it and distinguish from real elapsed time. | High |
| `ACTIVE CARS`, `ACTIVE BUSES` | `Cars in network`, `Buses in network` | Current active snapshot counts regardless of whether moving. | “Active” could be read as “moving.” | Medium |
| `STOPPED VEH` | `Vehicles below 0.3 m/s` | Snapshot vehicles (cars and buses) with speed `<0.3 m/s`. | Not a discrete stopped state; threshold must be visible. | Critical |
| `PASSENGER ACTIVITY · LIVE` | `Passenger activity (live)` | Current passenger tracker snapshot. | Sentence case. | Low |
| `Passenger mode: ON/OFF · N` | `Passenger demand: On/Off · N people` | Selected setting and configured count. | “Mode” is generic; number lacks unit. | Medium |
| `Disabled`, `Ready`, `Reconciled`, `Incomplete`, `Data Error` | `Off`, `Ready to start`, `Counts reconciled`, `Counts incomplete`, `Passenger data error` | Passenger data/run status. Reconciled is tracker conservation, not model validation. | Give badge enough context; explain what was reconciled. | High |
| `WAITING PAX` | `Passengers waiting at stops` | Current tracked passenger IDs at stops. | Expand abbreviation; note data lineage differs from L1–3 queues. | High |
| `ONBOARD PAX` | `Passengers on buses` | Current tracker onboard total, including known and unknown categories. | Expand abbreviation. | Medium |
| `WALKING PAX` | `Passengers walking to stops` | Explicit walking IDs when available; otherwise residual active minus waiting and onboard under tracker conditions. | Expand abbreviation and disclose possible inferred value. | High |
| `UNKNOWN ONB` | `Onboard passengers not identified` | Onboard count not matched to tracked passenger identities; per-bus attribution may be unavailable. | Both words are abbreviated and opaque. | High |
| `Avg wait now` | `Current average wait (waiting passengers)` | Mean elapsed wait in seconds for passengers waiting now, when all wait-start times are known. Not a final/all-passenger average. | Define population and time basis. | Critical |
| `Stops` | `Passengers waiting by stop` | Up to three highest positive queues; more are summarized as `+N more`. | Clarify values and truncation. | High |
| Passenger row `Buses` | `Passengers onboard by bus` | Up to three buses with positive known occupancy; aggregate-only occupancy can display `per-bus n/a`. | Distinguish from bus fleet rows. | High |
| `VEHICLE & SIGNAL STATUS` | `Vehicles, bus lines and signals` | Speed, signal summary, and line status rows. | Include bus lines in section heading. | Medium |
| `Avg car speed`, `Avg bus speed` | `Average car speed (m/s)`, `Average bus speed (m/s)` | Snapshot car mean; bus mean over active snapshot buses, with line-based weighted fallback. Live, not run-wide. | Expand abbreviation and mark unit/live scope. | Medium |
| `Signals` with `Ready · Adaptive`, `Ready · Fixed-Time`, `Normal · Adaptive`, `Fault Halted`, `Holding at J2/J14` | `Signal controllers` plus separate controller state and control method | Summary from profile/supervisor FSM: adaptive/fixed-time mode, normal/fault/hold. | Operating mode is not signal health. Separate the two concepts; expand J2/J14 in explanatory copy. | Critical |
| `Line B1/B2/B3` | `Bus line B1/B2/B3` | Scheduled bus-line status. | Explain that these are route/line summaries, not individual vehicles. | Medium |
| `Idle · 2 sched` | `Not yet active · 2 scheduled buses` | No live snapshot, schedule has two departures. | “Idle” implies stopped vehicles. | High |
| `0 · next Ns` | `No buses active · next departure in N s` | No active bus and next scheduled departure time is future. | Supply subject and clarify simulation seconds. | Medium |
| `0 (at stop) · —` | **Needs clarification before renaming** | Emitted after first scheduled departure when no active line count; UI does not establish exactly which buses/stops this means. | Current phrase conflicts with zero active count; no safe replacement can be inferred. | High |
| `Profile:` and raw IDs | `Network profile: [readable label] ([profile ID])` | Chooses network and controller features. Default `j2_accepted_v5`; other profiles include fixed-time E3/E4-J and isolated/unpromoted R14 S-curve. | Keep ID but pair with meaningful name/status. | High |
| `Scenario:` and S-code | `Traffic scenario: [verified plain-language name] (Sx)` | Selects traffic/demand scenario. | Codes alone are opaque; verify name against scenario definitions. | High |
| `Speed:` (`0.5x`, `1x`, …) | `Playback speed` or `Simulation speed` after verification | Current selected viewer speed setting. | Need confirm whether this alters only wall-clock pacing or simulation stepping. | High |
| `LAYERS`, `VIEWPORT`, `Fit View`, `−`, `+`, zoom, cursor coordinates | `Map layers`, `View controls`, `Fit network`, `Zoom out`, `Zoom in`, `Pointer location` | Display/camera controls and cursor readout, not simulation metrics. | Improve accessibility and avoid icon-only ambiguity. | Medium |
| Footer `Live SUMO state · Cars, buses & pax.` / `Vehicle-only model.` | `Live SUMO state · Cars and buses` / `Passenger demand is off` | Data-mode note. | Expand PAX; “vehicle-only model” could imply model type changed. | Medium |
| `Passengers enabled — press Start`; `Passenger simulation disabled`; `Passenger telemetry unavailable` | `Passenger demand is on; start the simulation`; `Passenger demand is off`; `Passenger data is unavailable` | Pre-start, OFF, and error/telemetry empty states. | Direct wording; distinguish OFF from failure. | Medium |
| `V5-B1.6`, `J2`, `J14`, stop/vehicle IDs | Preserve as technical identifiers; add a legend or technical-details line | Version, junction, stop and vehicle traceability. | Do not remove identifiers; separate them from ordinary-language description. | Low |

## C. Cross-Level Terminology Standard

| Preferred term | Definition | Unit | Levels | Data character |
|---|---|---|---|---|
| Simulation time | Engine/model time reached, not real elapsed time. | min (1–4); s (5), unless deliberately standardized | 1–5 | Current plus horizon |
| Buses in service | Travelling or dwelling buses; terminal layover excluded. | buses; show `x of fleet` | 1–4 | Live |
| Buses travelling | Current `in_transit` buses. | buses | 1–4 | Live |
| Buses stopped at stops | Current `dwelling` buses. | buses | 1–4 | Live |
| Buses waiting at signals | Current buses flagged at signal. | buses | 1–4 | Live |
| Buses at terminal layover | Current buses in terminal layover. | buses | 1–4 | Live |
| Passengers waiting at stops | Current queue/tracker waiting persons; source differs by level. | passengers | 1–3, 5 | Live |
| Passengers on buses | Current onboard count; data lineage differs between corridor interpolation and Level 5 tracker. | passengers | 1–3, 5 | Live |
| Passengers walking to stops | Tracker walking state, explicit or residual-derived. | passengers | 5 | Live; may be inferred/unavailable |
| Current average wait (waiting passengers) | Average elapsed wait among passengers still waiting now. | seconds | 5 | Live population average |
| Average passenger wait | Corridor run-result average, not Level 5 live waiting average. | minutes | 1–3 | Final/run result |
| Average passenger journey | Corridor run-result journey average. | minutes | 1–3 | Final/run result |
| Average bus delay per segment | Engine’s average bus delay per traversed segment. | min/segment | 1–3 | Run result |
| Average signal delay | L1–3 traversal mean; L4 mean among trips reaching junction by current time. Definitions must be separately stated. | seconds | 1–4 | Run result in 1–3; cumulative-to-time in 4 |
| Average stop dwell | Mean of qualifying paired dwell event intervals. | seconds | 1–3 | Run result |
| Vehicles below 0.3 m/s | Snapshot vehicles under the speed threshold. | vehicles | 5 | Live threshold count |
| Average car/bus speed | Snapshot mean speeds; bus value may use weighted line fallback. | m/s | 5 | Live average |
| Passenger counts reconciled | Tracker conservation check passed for available categories. Not scientific/model validation. | status | 5 | Current quality/status flag |
| Passenger demand not simulated | Level 4 has no passenger-demand model. | n/a | 4 | Scope statement |
| Run results unavailable | A value cannot be supplied; distinct from zero and not applicable. | n/a | 1–5 | Availability state |

Use shared wording only where the measured population is genuinely equivalent. In particular, L1–3 waiting comes from interpolated queue outputs, while L5 counts tracked passenger IDs at stops.

## D. Scenario and Technical Naming Audit

Present these as separate fields:

1. **Scenario name:** readable, e.g. “Signal priority” only after checking the scenario definition.
2. **Short description:** one sentence about the changed condition, without asserting benefit.
3. **Technical configuration:** profile, fleet, speed, signal control, passenger setting/count, seed, and duration as applicable.
4. **Traceability ID:** retain S-codes, profile IDs, V5 version, and run/seed identifiers in secondary text or exports.

Level 4 should say “Deterministic timetable model” and mark corridor scenario IDs not applicable. Level 5 should distinguish **network profile** (network/controller setup) from **traffic scenario** (demand conditions). Preserve “Isolated / Unpromoted” for the R14 profile.

## E. Academic Presentation Review

- **Professor:** identify the counted entity, population, aggregation period, and unit. Clarify the Level 4 signal-wait statistic and Level 5 speed-threshold count. Describe reconciliation as a conservation/accounting check, not scientific validation.
- **Student presenter:** distinguish live state from final results; call the clock simulation time; explain that Level 5 walking may be inferred and unavailable metrics are not zero.
- **Ordinary user:** expand PAX/VEH/AVG/ONB/HW/Deps/Sig/E-Pay/sched. Keep route, stop, junction, scenario, profile, and version IDs in parentheses or a technical-detail area.

## F. Final Prioritized Rename List

### Critical corrections

1. `STOPPED VEH` → `Vehicles below 0.3 m/s` with threshold visible.
2. Level 4 `Avg Sig Wait` → `Mean signal waiting time for trips that reached the junction (s)`.
3. Level 4 `Pax Wait/Journey/Comp: N/A` → `Passenger demand not simulated in Level 4`.
4. Separate Level 5 signal controller operating state from adaptive/fixed-time control mode.
5. Distinguish Level 5 current passenger waiting average from L1–3 run-result average wait.

### High-priority clarity improvements

1. Expand all identified abbreviations.
2. Label live versus run-result values and show material units.
3. Replace `ACTIVE BUSES` with `Buses in service`, with denominator.
4. Clarify bus-line status values and scheduled-departure units.
5. Explain “counts reconciled” and its limited meaning.
6. Pair scenario/profile names with short verified descriptions while retaining IDs.

### Cross-level consistency improvements

1. Standardize level names: Straight Corridor; Curved Corridor (90° turn); T-junction; Four-Way Junction; Smart District Traffic Network.
2. Use `Simulation time` with unit; never call it real elapsed time.
3. Standardize bus states: travelling, stopped at stops, waiting at signals, terminal layover, in service.
4. Distinguish current state from run results through headings.
5. Use sentence case.

### Minor wording refinements

1. `Fit View` → `Fit network`; `VIEWPORT` → `View controls`; `LAYERS` → `Map layers`.
2. Use `Running` for engine execution; reserve `Playback speed` for animation pacing.
3. Keep stable IDs but add explanatory legends/technical details.

## G. Unresolved Questions

1. What are the exact meanings of the two L1–3 queue values summed into “waiting queue”?
2. What unit and scope define the capacity values displayed with lane mode?
3. Are the corridor boarding/alighting time parameters exactly per passenger as the label suggests, and what does “E-Pay” mean in user-facing context?
4. What verified plain-language names describe Level 5 scenarios S1–S4?
5. Does Level 5 `Speed` change wall-clock viewer pacing only or simulation stepping too?
6. What exact operating condition produces the bus-line fallback `0 (at stop) · —`?
7. When the tracker derives walking passengers as a residual, how should the UI disclose that source?
8. Which tracker categories and missing-data cases allow the reconciliation flag to become true?
9. Does Level 4 “Min Layover” mean minimum completed terminal layover or a separate recovery-time concept?

## Integrity and Coverage

- This requested report is the only file created for this task; no source/UI file, database, or run record was written.
- No SUMO or TraCI process was launched.
- The canonical repository was not accessed.
- No materially necessary dashboard source area was inaccessible. Runtime-only clipping, tooltips, and screen-reader behavior remain unverified because the app was not launched.
