# P2.5.21 — Complete Five-Level UX, Visualization & Dashboard Audit (Main Report)

**Mode:** READ-ONLY. No source, test, label, engine, route, demand, or database changes. SUMO/TraCI **not launched**.
**Evidence base:** (1) full source inspection of shell, pages, dashboards, renderers, viewer, adapter, terminology; (2) **actual screenshots captured this audit** at 1326×663 (Home, Simulation Center, Levels 1–4 at t=30 painted frames, Level 5 idle mounted — run with an isolated temp run-store via `SMART_DISTRICT_RUN_STORE_PATH`, then discarded); (3) prior executed tests (241 passing) and audit reports P2.5.19/P2.5.20.
**Confidence:** High for shell/static/idle and painted-frame visuals (screenshot-verified). Medium for motion quality (playback mechanics are test-covered, but natural motion was not watched live). **Low/none for Level 5 live motion** (idle mount only; SUMO launch prohibited).

## 1. Overall product experience

The application **does read as one coherent product**: a single Dark Graphite shell (graphite surfaces `#171C22/#222A33`, teal `#39A99B`, amber `#E5A34B`, Segoe UI/Consolas pairing in `design_system.py`) wraps all five levels, collapses the rail to 52 px icons inside simulations, and gives every level the same skeleton — header, control row, dominant canvas, right-hand live monitor, transport controls. A first-time user can move Home → level card → simulation without relearning the layout. Honesty labelling is a genuine strength: static-preview notices, “Visual-Only (Not Simulated)” cars, “Passenger Demand Not Simulated” (L4), “Passenger demand off”, and `—` for unavailable values.

That coherence is skin-deep in three places: (a) the simulation canvases themselves are pale, thin-strip scenes inside large empty fields (Levels 1–4) or a busy illustrative district (Level 5) — the *shell* is dark-graphite professional, the *simulation pictures* are a different, lighter visual world; (b) terminology leaks internal vocabulary (`j2_accepted_v5`, “Internal”, “Urban Env”, “Integrated in Phase B2”, `PROFILE / ID: straight`); (c) proven from screenshots, two dashboard values are **visually clipped** in Levels 1–4 (details below) — the only outright readability defects found, both cheap to fix in a future phase.

Scoring snapshot for §8 of the final response: Shell/Home **strong**; Live Monitors **adequate-to-good** (L5 best-shaped after P2.5.17, L1–4 serviceable but clipped/wasteful); Simulation pictures **weak at fit-view** (legibility of buses/stops relies on zooming); Results/Comparison **absent in shell** (separate future types, per mission framing — not counted against Live Monitor quality).

## 2. Shell, Home, and level selection (screenshot-verified)

- **Home:** clean two-pane workbench. Left rail lists five levels with topology one-liners; right stage shows name, status pill (`AVAILABLE · RUNNABLE` / `INTEGRATED · SUMO / TRACI`), static CAD preview, 4-spec strip (Topology/Engine/Secenarios/Profile-ID), description, and a clear primary `Open Level N →` button. The honesty strip (“STATIC GEOMETRY PREVIEWS · …No simulation engine…active on this screen”) is exemplary.
- **Defects:** the L1 preview road is a thin strip occupying ~15% of the preview height — names/topology are learned from text, not the picture. `Status: Integrated in Phase B2` and `PROFILE / ID: straight` are internal-project vocabulary a professor should never see. Sidebar footer hardcodes `Levels 1–4 Runnable / Level 5 SUMO Integrated / Run Store Offline` — the last is false (the store is in active use) and all three are static claims, not probed status (audit F-04 lineage).
- **Simulation Center:** catalog rows with thumbnails, engine tags, and `Launch level` buttons are clear; at 663 px height the Level 5 card sits **below the fold** (page scrolls — acceptable, but the flagship level is the one hidden). Repeated `INTEGRATED · RUNNABLE` pills add noise, not information.
- **Navigation:** rail labels Home / Simulation Center / Analytics Dashboard / Scenario Comparison / Reports & Export under a “FUTURE PHASES” heading. The placeholder pages are honestly labelled inside, but primary navigation still advertises them as present features (see Architecture doc for the Type-2/3 remedy).
- **Window behaviour:** shell minimum 1040×640; all screenshots at 1326×663 were fully usable with no control clipping at shell level. Embedded simulations hide the topbar and compact the rail (good focus), restoring both on exit.

## 3. Levels 1–3 — corridor family (shared renderer, three geometries)

**Visualization (screenshot-verified at t=30).** One consistent top-down language: dark asphalt carriageways on a pale `#dce7d5`-ish ground, colour-coded buses with ID+load badges (`B04 0/80` — genuine SimPy counts here), stop shelters with `ST01…ST20` badges, signal heads, yellow waiting-passenger dots + `P:n` queue pills, reason badges (`Layover ST20`, `Dwell ST…`, `Red Signal`), and decorative cars honestly legended as visual-only. Differentiation is by geometry only: straight strip (L1), 90° bend with oriented buses (L2 — bend reads clearly, buses align to the curve, identity preserved), corridor + perpendicular side road (L3 — T legible, side traffic present but decorative).

**Weaknesses (all levels):**
1. **Fit-view emptiness (main visual defect).** “Fit View” frames the entire 10 km world, so the road+buses occupy a thin horizontal band and >60% of the canvas is blank pale ground. Buses, signals, and queue dots are a few pixels tall at the default view; a first-time user sees mostly empty beige. The buildings layer (pale rectangles) adds clutter without information at this zoom. Zooming in fixes legibility, but the *default first impression* is weak.
2. **Dashboard tile clipping (proven).** The corridor tile title wraps at 96 px and clips: screenshot reads `Passengers on Buser` (final “s” cut). Labels are manually `wraplength`-tuned per widget; this one loses.
3. **Dashboard vertical waste.** The 240 px right panel fills the window height but its content ends ~40% down; the footer note sits alone at the bottom (“Live state only · Decorative cars excluded”, faint 7 px). The panel reads as half-empty and the sim canvas pays for it.
4. **Duplication.** The header source pill (`S0 Live | 6 buses, 30 km/h, 320 vehicles/hour/direction`) repeats the dashboard subtitle (`Scenario S0 · S0 Live | 6 buses…`) almost verbatim — two lines saying the same configuration.
5. **Legend legibility.** 7 pt legend row (bus states, cars, stops, waiting passengers) is honest but tiny; `P:n` pills on canvas are unexplained anywhere except this legend's “Waiting Passengers (Sim Queue)” (the `(Sim Queue)` qualifier is internal vocabulary).

**Live Monitor (all three identical structure).** Tiles: Simulation Time `30.0 / 180m`, Buses in Service `5/6`, Passengers Waiting at Stops, Passengers on Buses (clipped title); rows: Travelling / Stopped at Stops / Waiting at Signals / At Terminal Layover. Values are instantaneous, real, and correctly sourced (`BusTrackInterpolator.state_at` + `QueueTrackInterpolator.queues_at` via `live_dashboard.update_from_urban_app`). Comprehension is fast **except** the clipped tile and the jargon (“Dwelling” is used on canvas; “Layover” unexplained). Missing-but-supported live items are assessed in the Gap Analysis (e.g. no “next departure / how long to next bus” — derivable, results-type rather than live-type).

Per-level notes: **L1** is the clearest (pure strip). **L2** preserves consistency while the bend is genuinely readable; oriented drawing keeps buses on-lane through the turn (screenshot + `test_urban_visualization` oriented tests). **L3** communicates the junction shape well, but congestion on the side road cannot be read from the dashboard (side cars are decorative; the monitor describes only the main corridor — correct, but a user may expect junction-level information; the side road's role should be labelled in-scene or in the dashboard subtitle).

## 4. Level 4 — Four-Way Junction (deterministic timetable)

**Visualization.** The cross is instantly legible; all 12 stops (`W01…S03`), route/bus badges (`R1 B01` — occupancy-free since P2.5.18, screenshot-confirmed), and the central signal box read well at fit-view (this level's world is compact, so fit-view suffers far less emptiness than L1–3). The amber `DETERMINISTIC BASELINE` bar + spec line (`3 Routes (R1–R3) · 12 Stops · 6 Buses @ 30 km/h · 120s 4-Phase · 180 min`) is exactly the right framing.

**Live Monitor.** Tiles: Simulation Time, Buses in Service, Buses Waiting at Signals, Current Signal Phase (`EW Green` shorthand from a phase-name map — clear). Rows mirror L1–3 plus `Buses in Service by Route`. **Proven defect:** that row's value (`R1:2/2 · R2:0/2 · R3:0/2`) is **clipped on the left** in the screenshot — only `R2:0/2 · R3:0/2` is visible because the long label + long value collide in the 240 px panel (the P2.5.17 `wraplength=168` guard helps Level 5's 320 px panel; this 240 px row still overflows). Footer honesty line (“Deterministic timetable · Passenger Demand Not Simulated”) is present but rendered in the faintest tiny style at the panel bottom — the single most important caveat of this level is the least visible text on screen.

**Legend bug (minor):** the bottom legend still lists `Waiting Passengers (Sim Queue)` with a yellow swatch although Level 4 draws no queues — a leftover generic legend item that contradicts the level's model.

Metrics appropriateness: timetable-native and correct (trips, headways, signal wait, layover in `summary_metrics`); passenger KPIs correctly `None`. No passenger information should be added (mission restriction, endorsed).

## 5. Level 5 — Smart District (SUMO)

**Visualization (idle screenshot; live motion unverified).** The district reads as a real network: dark SUMO roads, junction badges J1–J14, roundabout badges (`J4 RB`, `J11 RB`), blue bus-stop markers, and a rich but arguably over-decorative urban layer (orange buildings, green tree speckle, parks) that competes with the road network for attention at fit-view. The white MAP LEGEND box is readable and properly separates SUMO roads from visual-only streets — but its third line (“Decorative buildings, entrances, people”) is stale: decorative pedestrians were removed in earlier phases; real walking persons are the only dynamic pedestrians now. Signal heads and vehicle/bus rendering are test-covered; colours per bus line (B1 amber/B2 cyan/B3 magenta) match dashboard dots — a good consistency detail.

**Chrome defects (screenshot-proven):** Profile combo exposes the raw internal ID `j2_accepted_v5`; header pill repeats it with counts (`14 Junctions | 23 Roads | 2 Roundabouts | 23 Bus Stops` — true but engineer-facing); layer toggles `Internal` and `Urban Env` are unexplained abbreviations; `Passenger mode: OFF · 100` shows an unexplained count while OFF; status is duplicated (`Ready` pill in the control row **and** `READY` pill atop the dashboard); footer shows developer readout `SUMO: (---, ---)` coordinates.

**Live Monitor (Type 1, judged as a monitor — not as analytics).** Structure is now the best of the five: scenario subtitle, Simulation Time + Buses in Network tiles, Passenger Overview with exactly two aggregate cards and a status badge (`Passenger demand off` idle), then Bus Line Operations with the clean P2.5.17 rows (`Next departure 0 s / 0 s / 456 s` idle — screenshot-confirmed). Traffic detail is correctly secondary (and mostly removed). Remaining clarity items: `—` values render as small white/teal dashes (low contrast at 18 pt Consolas bold they are fine, but the *badge* grey text is faint); `Buses in Network` vs L1–4 “in Service” wording for a similar-but-distinct concept (see Naming doc); no passenger-count affordance explanation when OFF vs ON (tooltip only on badge). Per mission framing, absence of charts/KPIs here is **correct for Type 1** and is not counted as a defect.

## 6. Cross-cutting findings

- **Typography:** shell/dashboard use 7–10 pt with 18 pt KPI numerals — professional but caption text (footer notes, legends, tiles at 7–8 px-equivalent) is at the edge of comfortable reading, especially the L4 caveat line and L1–4 footer. Canvas labels 7 pt Consolas.
- **Colour/status consistency:** teal = ready/accent, amber = pending/L5, red = error/signal-wait — broadly consistent; L5 bus-line colours are consistently mapped between map, badges, and dashboard dots (good). Status vocabulary is consistent across levels (READY/PLAYING/PAUSED/FINISHED… in the monitor) except L5's duplicated Ready pills.
- **Space competition:** L1–4 monitor (240 px) is proportionate; the waste is *inside* it (vertical emptiness, clipped tile). L5 monitor (320 px, scrollable) is filled appropriately. Home/SimCenter previews underuse their frames (thin road strip; small thumbnails) — the pictures undersell the simulations.
- **Repeated information:** header configuration pill vs dashboard subtitle (L1–4); L5 footer counts vs dashboard tiles; duplicate Ready pills (L5). Each duplication is minor alone; together they dilute the hierarchy.
- **Resize behaviour:** shell scrolls pages gracefully; L5 dashboard adapts width (320→280 px) with internal scroll; L1–4 canvas rebuilds renderer on resize (functional; performance noted in prior audit). At minimum window (1040×640) no shell controls clip in tests/screenshots; dashboard-internal clipping (F7-area tiles, L4 route row) is the exception.

## 7. What “good” looks like before redesign (decision inputs, not implementation)

Keep the skeleton (shell, one monitor per level, totals-only L5 passenger cards, honest labelling). The improvements that matter are targeted: un-clip the two proven label overflows; give fit-view a road-band framing so buses are legible by default; promote the L4 no-passenger caveat from faint footer to visible subtitle area; replace internal-ID jargon with display names; remove the three duplications above. Everything else — results and comparison experiences — should be built as the separate Type 2/Type 3 surfaces specified in the companion architecture document, from data that already exists (see Gap Analysis), rather than by enlarging the live monitors.

## 8. Evidence map & confidence

| Claim class | Basis |
|---|---|
| Shell/Home/SimCenter quality, clipped tile, clipped L4 route row, L5 idle chrome/duplicates, fit-view emptiness, legend items | **Screenshot-verified this audit** (1326×663, temp DB, SUMO never started) |
| Dashboard value correctness/sources, metric definitions | Code-traced + 241 passing tests (P2.5.20) |
| Motion/animation quality L1–4 | Test-covered mechanics + painted t=30 frames; **not watched live** (medium confidence) |
| L5 live motion, signal readability in motion, pedestrian rendering | **Unverified** (idle mount only; start prohibited) — no claims made |
| Results/comparison data availability | Code + RunStore schema + prior audit traces (§§ in companion docs) |
