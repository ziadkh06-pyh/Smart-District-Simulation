# P2.5.24 — Naming Approval & Passenger Demand Design Preparation (Read-Only)

**Status: PREPARED FOR APPROVAL — nothing implemented.** No source, test, label, demand, route, engine, signal, geometry, or database changes were made in this phase; SUMO/TraCI was not launched; the protected E3/E4-J baseline asserts (`expected_*_sha256` in `network_profiles.py`) were not touched (read-only inspection only). Source of truth: `docs/P2_5_23_NAMING_AND_PASSENGER_DEMAND_AUDIT.md`; every “current label” below was re-verified against current source after P2.5.22.

## 1. Complete N1–N20 approval table

| # | Current exact label | Location & level | Proposed replacement | Meaning for a normal user | Ambiguity / dependency |
|---|---|---|---|---|---|
| N1 | `Accepted network (adaptive signals)` | L5 Profile combo + header pill (`level5_terminology.py:28`, adapter) | `Smart signals (respond to traffic)` | The default district where signals extend/skip phases based on detected vehicles | Final wording is a decision (D2). ID `j2_accepted_v5`, worker profile, run records unchanged |
| N2 | `Baseline network (fixed-time)` | L5 Profile combo (`level5_terminology.py:29`) | `Standard signals (fixed timing)` | Signal plan runs on a fixed timetable regardless of traffic | Paired with N1 for consistency |
| N3 | `R14 S-curve variant (isolated)` | L5 Profile combo (`level5_terminology.py:30`) | `Experimental S-curve route` | An alternative road layout still being evaluated | Drops internal road ID + dev status; “isolated/unpromoted” note moves to Details |
| N4 | `Profile:` | L5 control row (`level5_adapter.py`) | `Network:` | Which street network + signal plan loads | Combo values are N1–N3 labels; var still holds ID |
| N5 | `Simulation Pacing:` + `2x` (+ accurate tooltip) | L5 control row (`level5_adapter.py:449`) | `Step speed:` + `2×` (tooltip text kept) | How fast simulation steps advance wall-clock-wise | Tooltip already explains correctly — wording-only change; tests referencing the label text need updates |
| N6 | `VIEWPORT` | L5 layers row (`level5_adapter.py:528`) | `Map view` | Zoom/fit camera controls | None |
| N7 | `Buses in Network` tile | L5 Live Monitor (`live_dashboard.py:198`) | `Active buses` | Buses currently travelling in the district | Aligns vocabulary with L1–4 “in Service” family without merging meanings (no total exists on L5) |
| N8 | `● Passenger demand off` badge vs `Passengers: Off` checkbox | L5 dashboard badge (`level5_adapter.py:764`) vs control checkbox (P2.5.22) | Badge → `Passengers off` | One fact, one phrasing | Badge strings are test-asserted (`test_platform_shell`); update tests with the change |
| N9 | `● Counts reconciled` | L5 badge (`level5_adapter.py:775`) | `Passenger counts reconciled` | Tracker conservation check passed (tooltip keeps walking-residual disclosure) | Test-asserted string; wording-only |
| N10 | Level names differ by surface: registry/Home `Level 1 — Straight Corridor`, `Level 2 — Curved Corridor`, `Level 4 — Four-Way Junction` vs in-sim `urban_model.LEVEL_LABELS` `Level 1 — Straight Road`, `Level 2 — L-Shaped Road (90° Turn)`, `Level 4 — X-Junction (4-Way)`; L5 header `Level 5 — Smart District Traffic Network` vs registry `…Live Network` | Home/Simulation Center (`registry.py`) vs in-simulation headers (`urban_app.py`, adapter) | One canonical set (§2) everywhere | The card clicked and the window opened should carry the identical name | Decision D1. Display strings only; level IDs/keys unchanged. Some tests pin current strings in both forms |
| N11 | `SimPy simulation` / `SimPy bus and passenger simulation` / `SUMO and TraCI` / `SUMO / TraCI live`; subtitle `(SimPy / Deterministic) … (SUMO / TraCI 2D Live Viewer)` | Home spec strip, Simulation Center tags/subtitle (`pages.py`, `registry.py:27-67`) | `Bus & passenger simulation` · `Fixed timetable` · `Live traffic simulation` on primary surfaces; library names retained in Details/run records | What kind of model the user is about to run, in plain words | Decision D7 (professors may value engine transparency — Details keeps it) |
| N12 | `INTEGRATED · RUNNABLE`, `AVAILABLE · RUNNABLE`, `INTEGRATED  ·  SUMO / TRACI`, meta `ALL 5 LEVELS INTEGRATED · SIMPY / DETERMINISTIC / SUMO`, topbar `L1–L4 READY` / `L5 SUMO INTEGRATED` | Simulation Center pills/meta; shell topbar (`pages.py:390,465,524-526,577`, `shell.py:245-246`) | Remove status pills (or single probed `Ready`); meta → `Choose a simulation level` | Delivery-status jargon; topbar claims are hardcoded, not measured | Decision D3: removal vs probing (SUMO presence via `SUMO_HOME`/`shutil.which` at startup — presentation-only, no launch) |
| N13 | `Existing internal ID` / `Existing entry point` + module strings (L5 string `smart_district_2d_viewer.SmartDistrict2DViewerApp` is inaccurate — import needs the viewer dir on `sys.path`) | L5 Details page (`pages.py:595-597`, `registry.py:66`) | Labels → `Technical ID (for developers)` / `Technical entry point`; correct or drop the L5 module string | Keeps the technical surface honest without presenting internals as features | Details is the right home for internals — decision is label tone + correcting the inaccurate value |
| N14 | `S4 — Electronic-Payment Dwell-Time Proxy` (+ metrics dwell text) | L1–3 scenario combo (`urban_model.py:48`); metrics string (`urban_app.py:591`) | `S4 — Faster boarding & alighting` (definition kept in metrics/results text) | Scenario only changes seconds-per-passenger boarding/alighting times | Scenario ID `S4` and its deltas unchanged; combo width check on implementation |
| N15 | `Traffic (veh/h):` | L1–3 Scenario Settings drawer (`workspace_theme.py:324`) | `Traffic (vehicles/hour):` | Volume input unit spelled out | Drawer width is flexible (collapsed by default) |
| N16 | `DETERMINISTIC BASELINE` pill + `120s 4-Phase` | L4 in-sim bar (`workspace_theme.py:382,389`) | Pill → `Fixed timetable`; spec → `120-second signal cycle` | Timetable model + signal cycle length in plain words | None (display only) |
| N17 | `Current State` heading (L1–4); no `Live Monitor` title on L5 panel | `live_dashboard.py:154` (L1–4 only), `:190` | L1–4 → `Right now`; L5 → add `Live Monitor` overline | One panel identity across all five levels | L5 panel currently starts with scenario line + READY pill (screenshot-verified P2.5.21) |
| N18 | Queue pill `P:{n}` (L1–3 canvas, ×2 render paths); junction badge `{JID} RB` | `urban_renderer.py:945,1456`; `sumo_network_renderer.py:1437` | Pill → `{n} waiting` where zoom allows (dots already drawn); RB → legend gloss (preferred) or spelled badge at high zoom | Point-of-use explanations users currently must infer | Zoom-dependent pill text needs a size check; legend addition is the minimal variant |
| N19 | Footer `t = 0.0 s … Cars: 0 \| Buses: 0` | L5 footer (`level5_adapter.py` footer; format string in viewer `smart_district_2d_viewer.py:613`) | `Time 0.0 s` and drop duplicated counts — or remove footer counts entirely (dashboard tiles own them) | Deviation from plain English + duplication | Decision D4: the format string lives in the viewer (standalone-shared); adapter-side removal avoids touching it |
| N20 | `Launch level` vs `Open Level 1 →` | Simulation Center buttons (`pages.py:540`) vs Home CTA | `Open` everywhere (`Open level`) | One verb for the same action | Test-asserted button texts may need updates |

## 2. Proposed canonical display names (for approval)

| Level ID (unchanged) | Canonical display name (all surfaces) | Short form (Home/cards) |
|---|---|---|
| `straight` | **Level 1 — Straight Corridor** | Straight Corridor |
| `l_shaped` | **Level 2 — Curved Corridor (90° turn)** | Curved Corridor |
| `t_junction` | **Level 3 — T-Junction** | T-Junction |
| `x_junction` | **Level 4 — Four-Way Junction** | Four-Way Junction |
| `level5` | **Level 5 — Smart District Traffic Network** | Smart District |

Rationale: Home/registry forms are the plainer set; L5 adopts its in-simulation header form (“Traffic Network” is accurate idle and running, unlike “Live”). Implementation would single-source these strings (one mapping consumed by Home, Simulation Center, in-sim headers, dashboard subtitles) instead of three independent copies (`registry.display_name`, `urban_model.LEVEL_LABELS`, adapter header). Keys/IDs (`straight`, `l_shaped`, …) and saved-run `level_id` values do not change.

## 3. Decisions requiring human approval before implementation

- **D1 — Canonical level names:** approve §2 set, including retiring `Straight Road` / `L-Shaped Road` / `X-Junction (4-Way)` / `Smart District Live Network` from user surfaces (standalone legacy app keeps its own cards unless separately approved — see D6).
- **D2 — N1 final wording:** `Smart signals (respond to traffic)` (recommended) vs `Traffic-responsive signals` vs keeping “adaptive” with a gloss.
- **D3 — Static status pills (N12):** remove outright (recommended) vs probe-at-startup truthful pills (SUMO presence check only; never launches anything).
- **D4 — L5 footer (N19):** rename-only (`Time …`) vs remove duplicated counts (recommended: keep renamed time, drop counts).
- **D5 — Scenario IDs:** keep bare `S3` etc. as-is (level context is on-screen) — P2.5.23 already scoped this; confirm no change.
- **D6 — Legacy surfaces:** standalone V2 app and standalone L5 viewer still show older wording/IDs. Align in the same pass or formally exclude? (P2.5.22 excluded them.)
- **D7 — Engine library names (N11):** plain-English on primary surfaces with SimPy/SUMO/TraCI retained in Details + run records (recommended), or keep library names visible for academic transparency.

## 4. Passenger-demand continuity — separate design proposal (no implementation)

Context (from P2.5.23, unchanged): Level 5 demand is a finite batch (default 100; departures 10–743 s) inside a 7200 s run; persisted records prove `departed_total` plateaus at the configured count with zero failures. The proposal below is generation-side only; **tracker, worker collection, and dashboard aggregation require no changes** (their semantics already support continuous arrivals, as L1–3's Poisson model demonstrates in-product).

| Design element | Options | Impact | Validation criteria (future implementation phase) |
|---|---|---|---|
| **A. Generation mechanism** | (i) SUMO `<personFlow>` recurring flows per line/stop-pair (recommended); (ii) repeated `<person>` batches every N minutes; (iii) keep batch, extend windows to `end_s` | (i) native recurring departures, smallest XML; (ii) reuses current generator shape, larger XML; (iii) minimal change but still a fixed total with tell-tale spacing artefacts | XML validates via existing `validate_passenger_route_xml` extended for flows; deterministic with seed |
| **B. Arrival rates** | Configurable passengers/hour: total-rate × line split (40/40/20 today) exposed as adapter spinbox when Passengers ON; persisted in `run_configuration` (replacing/augmenting fixed count) | UI control in L5 chrome; comparability gates (P2.5.21 Type 3) must diff rates like counts | Recorded config round-trips; same seed+rate → identical demand file hash |
| **C. Time-of-day profiles** | (i) Flat rate (v1, recommended first step); (ii) two-peak profile (AM/PM multipliers by sim-time segment); (iii) custom segments | (i) trivial; (ii) needs named demand scenarios + clearer results labelling; (iii) UI complexity — defer | Profile parameters stored in run config; departed-rate curve follows profile shape in a trace |
| **D. Per-stop weights** | (i) Uniform/round-robin origins (today); (ii) weighted origins (hub stops heavier) via generator weight table + existing stop-compatibility validation | (ii) needs weight config per profile; risk: weighting must respect line stop sequences (already validated per trip) | Origin distribution in generated XML matches weights (±sampling); all trips still completable (ride lines exist) |
| **E. End conditions** | (i) Generate until `end_s` (demand always active; recommended); (ii) explicit `demand_end_s` < `end_s` with UI label “Demand until …” for drain-down observation | (i) waiting only empties if service outpaces arrivals — honest steady-state; (ii) preserves an observable drain-down tail at the cost of a second horizon to explain | Labelled condition visible pre-Start; waiting>0 achievable at arbitrary late times under (i) |

**Cross-cutting requirements:** seed remains deterministic; synthetic-demand honesty labelling retained; high-rate saturation behaviour (bus capacity, `max-depart-delay`) documented rather than silently dropping passengers (SUMO-side delayed departures surface as later waiting — tracker already accounts them); Type-3 comparability treats rate/profile/weights as configuration dimensions.

**Acceptance trace for a future authorized implementation:** one live run (separately authorized) sampling `departed_total`/waiting over time showing (a) departures still occurring after 743 s, (b) waiting returning above zero after any drain-down, (c) reconciliation true and failed=0 at end, (d) identical repeat with same seed/config. Persisted `passenger_summary` must show `departed_total` consistent with rate×duration (±Poisson variation if stochastic flows are used).

## 5. Confirmations

- **No implementation occurred:** zero source/test/label/demand changes in this phase; the only file created is this preparation report. Internal IDs, database values, configuration keys, engines, demand generation, routes, signals, geometry, and passenger tracking are all untouched; the E3/E4-J baseline profile and its expected hashes were inspected read-only and not modified.
- **No SUMO/TraCI launch, no database modification** (not even read queries were needed beyond prior reports); canonical repository untouched.
- **Awaiting explicit approval** on §1–§3 (especially D1–D7) before any naming implementation; passenger-demand design (§4) is a separate future authorization. P2.5.23 demand findings remain as-is and are not altered by this preparation.
