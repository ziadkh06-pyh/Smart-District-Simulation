# P2.5.21 — Naming & Terminology Audit

Every user-facing name below was inventoried from source (shell, pages, dashboards, adapter chrome, urban app, renderers, viewer) and, where marked 📸, confirmed visually in this audit's screenshots. Recommendations follow the mission rules: plain professional English, internal IDs kept behind display names, scientifically accurate definitions preserved, and no renaming for taste alone — each row states a concrete misunderstanding the current name causes or risks.

## 1. Renaming table

| # | Current Name (where) | Problem | Recommended Name | Reason |
|---|---|---|---|---|
| 1 | `j2_accepted_v5` — Profile combo + header pill, L5 📸 | Raw internal profile ID in a primary control; meaningless to users | Combo shows profile **label** (`V5-B1.6 Accepted (J2 + Adaptive J5/J10 + J14)` → plainer: `Accepted network — adaptive signals`); keep ID in tooltip/details only | Users choose by meaning; IDs stay available for reproducibility in Details/run records |
| 2 | `Internal` (layer checkbox, L5) 📸 | Jargon: SUMO connector/internal lanes, unexplained | `Connector roads` | Says what the toggle draws; matches the map legend's visual-only distinction |
| 3 | `Urban Env` (layer checkbox, L5) 📸 | Abbreviation of “environment” | `Buildings & parks` | Describes the actual decorative layer contents |
| 4 | `Passenger mode: OFF · 100` checkbox (L5) 📸 | Trailing `100` unexplained; visible even when OFF | `Passengers: Off` / `Passengers: On (100 passengers)` | Count only when meaningful; states the toggle's effect first |
| 5 | `Simulation Pacing:` (L5) vs `Playback speed:` (L1–4) | Same-looking concept, two names across levels (tooltip on L5 explains correctly) | Keep both — they genuinely differ (live-step delay vs replay speed) — but align formats: `Playback speed` L1–4, `Step delay (pacing)` L5 with existing tooltip retained | Prevents users equating SUMO step delay with replay speed; preserves scientific accuracy |
| 6 | `Buses in Network` (L5 tile) vs `Buses in Service` (L1–4 tiles) | Near-identical names, different denominators (active SUMO vehicles vs in-service of fleet); L5 tile has no total | L5: `Active buses` — L1–4 keep `Buses in Service (x/y)` | One concept word (“active”) for instantaneous presence; “in service” reserved for fleet-of-total phrasing |
| 7 | `Passengers on Buses` tile (L1–3) 📸 clipped | Title clipped to “Passengers on Buser” at current panel width; also collides conceptually with results-metric “Passengers Completed” | `Onboard passengers` (shorter, fits tile; footnote not needed at this width) | Readability + distinguishes instantaneous onboard count from cumulative completions |
| 8 | `Buses in Service by Route` row (L4) 📸 clipped | Label+value overflow the 240 px panel; `R1:2/2 · R2:0/2 · R3:0/2` loses its first entry off-screen | `Buses by route` with value `R1 2/2 · R2 0/2 · R3 0/2` on one line (shorter label frees value width) | Fixes proven clipping; same information, fits |
| 9 | `Dwell ST05` canvas badge / `Buses Stopped at Stops` dashboard row (L1–4) | “Dwell/dwelling” is transit jargon; badge abbreviation unexplained | Badge: `At stop ST05`; row: keep `Buses Stopped at Stops` | Plain verb phrase users parse instantly; busy-stop meaning preserved |
| 10 | `Layover ST20` badge / `Buses at Terminal Layover` row (L1–4) | “Layover” unknown to many users (scheduled idle at terminus) | Row: `Buses idle at terminals`; badge: `Idle ST20` — or keep “Layover” **with** a one-line tooltip/legend gloss on first use | Either rename (preferred for lay users) or gloss; current form is the worst of both (jargon without explanation) |
| 11 | `P:12` queue pill on canvas (L1–3) | Single-letter code; legend says “Waiting Passengers (Sim Queue)” — “Sim” is internal speak | `12 waiting` at larger zooms; legend: `Waiting passengers` | Self-explanatory at the point of use; removes internal qualifier |
| 12 | `Travelling` (dashboard row, L1–4) vs legend `Bus (In Transit)` | Two words for the same state across dashboard/canvas | Pick `In transit` everywhere (legend wording) | One state, one name (consistency); also matches engine status string |
| 13 | `Current State` section + `READY` pill (L1–4); duplicated `Ready` pill + `READY` pill (L5) 📸 | Two status instances on L5; section title is vague | L5: single status pill (keep dashboard's). L1–4: section title → `Now` or keep — low priority | Duplicated status reads as two systems disagreeing; one source of truth |
| 14 | `S0…S5` bare scenario IDs in headers/pills (all levels) | Same ID means different things per level (L1–3 S3 = fleet increase; L5 S3 = peak traffic) — bare `S3` in a shared screenshot/export misleads | Always display `Level N · S3 — Peak Traffic Input` (level-scoped display names already exist) | IDs are level-local keys; the level qualifier is part of the name |
| 15 | `S4 — Electronic-Payment Dwell-Time Proxy` (L1–3 scenario) | Three jargon words; hides that both values are just seconds/passenger | `S4 — Faster boarding (480… )` → precisely: `S4 — Reduced boarding/alighting times (proxy)` with the s/passenger values in the results header | States the modelled effect; “proxy” honesty retained in results definitions, not needed in the pick-list name |
| 16 | `Integrated in Phase B2` status (Home), `PROFILE / ID: straight`, engine tags `SimPy discrete-event` (Home/SimCenter) 📸 | Project-phase and implementation jargon presented as user status | Status: `Ready to run`; drop Profile/ID from Home (keep in Details); engine tag: `SimPy simulation` / `Timetable model` / `SUMO traffic model` | Users need readiness + model family, not development history or library names |
| 17 | `SUMO: (---, ---)` cursor readout (L5 footer) 📸 | Developer coordinate readout, also duplicates footer counts | Remove from footer (cursor position is available on hover behaviour only if wanted); footer keeps time + vehicle counts | Not a user question; was the only raw-coordinate element in an otherwise plain-English UI |
| 18 | `Counts reconciled` badge (L5) | Accurate but cryptic without tooltip; subject missing | `Passenger counts reconciled` (badge) — tooltip unchanged (it correctly discloses walking-as-residual) | Self-contained subject; definition preserved |
| 19 | `Average Bus Delay per Segment` (min/segment) adjacent to `Average Signal Delay` (s) (results strip, standalone) | Two “delay” averages, different bases/units, names don't say how they differ | `Average added travel time per segment` + definition line “vs free-flow segment time”; signal delay → `Average signal waiting time` | Names must carry the basis; prevents false equivalence (mission rule) |
| 20 | `Stop / Reset` button (L1–4) | Two actions, one button — resets timeline but reads like “stop the simulation (discard)” | `Reset to start` | Matches actual behaviour (playback state reset; precomputed results unaffected) |
| 21 | `Advanced Overrides` (L1–4 drawer) | “Overrides” is developer vocabulary | `Scenario settings` | Users adjust settings; nothing is being “overridden” from their perspective |
| 22 | `Live Monitor` title absent on L5 dashboard (starts with READY pill + scenario) 📸 | Inconsistent panel identity vs L1–4 (`Live Monitor` + `Current State`) | Add the same `Live Monitor` overline to L5 panel | One product, one panel name — users transfer learning between levels |

## 2. Names verified as good (keep verbatim)

- Level display names (`Level 1 — Straight Corridor`, …, `Level 5 — Smart District Live Network`) and Home selector rows with topology one-liners.
- `Total Waiting Passengers` / `Total Onboard Passengers` (L5 cards) — exact, aggregate, unmistakable (P2.5.16 outcome).
- `Next departure 456 s` / `1 active · 8.1 m/s` (L5 rows, P2.5.17) — source-backed and now consistent.
- `Current Signal Phase` + `EW Green` (L4) — plain and correct.
- Scenario display names at L5 (`S3 — Peak Traffic Input` etc. via `level5_terminology.py`) and L1–3 `S0 — Baseline`, `S1 — Signal Priority`, `S2 — Dedicated Bus Lane`, `S3 — Increased Bus Fleet`, `S5 — Combined (S1–S4)` — only S4 (row 15) needs work.
- Honesty lines: `Passenger Demand Not Simulated` (keep the words; fix only its visual prominence — see main audit), `Car (Visual-Only, Not Simulated)`, `Live state only · Decorative cars excluded`.
- Tooltips that already carry definitions: Simulation Pacing (step-delay disclaimer), reconciliation badge (walking-residual disclosure). Model for future terms (Layover, Headway in results).

## 3. Metric-definition corrections to carry into the future Results dashboard

These are naming/definition repairs for Type 2/3 surfaces (data unchanged):

1. **Onboard vs completed vs waiting** must always be qualified as *instantaneous* (live) or *cumulative/end-of-run* (results) — the current tile/strip vocabulary uses bare nouns for both.
2. **Bus delay (min/segment)** = mean (actual − free-flow) segment traversal time; **signal delay/waiting (s)** = mean red-phase wait. Never present side-by-side without bases/units.
3. **Headway** (results, L1–3 CV and L4 junction/arrival headways) needs a one-line definition wherever first shown (“time gap between consecutive buses at the junction/terminal”).
4. **L5 completed-passenger averages** must state their population (“passengers with verified individual boarding/alighting”) and show Unavailable — with reason — when occupancy observations were aggregate-only; the tracker already enforces the `None`.
5. **Walking passengers (L5 internal)** must never appear as a user metric without “estimated (residual)” — currently correctly absent from Type 1; keep it that way in Types 2/3 except inside the reconciliation explanation.
