# Team A — Figma UI/UX Design Task Specification

**Project:** Passenger Journey & Bus Movement Simulation  
**Team:** Team A — Figma UI/UX Design  
**Version:** 1.0  
**Preparation Date:** 2026-12-07  
**Total Tasks:** 17 (`UI-A-01` through `UI-A-17`)

---

## 1. Team Mission & Existing Project Context

Team A designs the complete, implementation-ready UI/UX in Figma for the Streamlit web application before Team B builds it. Every screen must faithfully reflect the verified two-engine repository architecture documented in `PROJECT_UI_AUDIT.md` and `UI_INTEGRATION_CONTRACT.md`:
- **Existing Functionality (Levels 1–3):** 20-stop (`ST01–ST20`), 10.0 km SimPy corridor supporting scenarios `S0–S5`, 17 passenger/bus KPIs, operational breakdown (`avg_signal_delay_s`, `avg_dwell_s`), 6-file legacy export, and decorative visual-only cars.
- **Existing Functionality (Level 4):** Independent deterministic 12-stop / 24-bay / 3-route (`R1, R2, R3`) / 6-bus (`B01–B06`) X-Junction with 120 s 4-phase signals, causal playback metrics (`Now:` / `So far:`), full-run `level4.v1` 6-file export, disabled `S0–S5` selector, and unavailable passenger KPIs (`N/A`).
- **New Functionality (Owned by Team A):** Complete Figma design system, 17 screen/state specifications, reusable component library, interactive prototype, and `docs/ui_phase/design_handoff/` token exports.
- **Out of Scope:** Modifying Python code, designing unsupported Level 4 `S0–S5` controls, or inventing passenger KPIs for Level 4.

---

## 2. Task Breakdown (`UI-A-01` – `UI-A-17`)

### `UI-A-01` — Home Page (`P1`)
- **Objective:** Design the application landing page introducing the simulation platform, its two-engine architecture, and quick-launch entry points.
- **Screen & Components:** Hero header, architecture summary cards (Levels 1–3 SimPy Linear Corridor vs. Level 4 Deterministic X-Junction), 4-level quick-launch cards, recent-run status banner.
- **User Interactions & Navigation:** Clicking any level card routes directly to `Level Selection` pre-highlighted or opens `Live Simulation` for that level; CTA buttons route to `Scenario Comparison` and `Reports & Exports`.
- **Required Data Displayed:** Static project metadata (`180 min` horizon, `20` stops L1–L3 / `12` stops L4, `S0–S5` availability badges).
- **Required Files (Reference / Proposed):** Read `PROJECT_UI_AUDIT.md`; Output Figma frame `01_HomePage`.
- **Dependencies:** `UI-A-17` (Design System).
- **Acceptance Criteria:** Clearly distinguishes Levels 1–3 from Level 4 without implying shared passenger KPIs; clean hierarchy at `1440 px` and `1280 px`.
- **Testing / QA:** Design review against `PROJECT_UI_AUDIT.md` facts; prototype click-through to all main pages.
- **Deliverables:** Figma frame `01_HomePage`, responsive spec, prototype links.

### `UI-A-02` — Main Navigation & Sidebar (`P0`)
- **Objective:** Design persistent left sidebar navigation and top context bar showing active level, engine mode, and scenario badge.
- **Screen & Components:** Collapsible sidebar with 6 canonical routes (`Home`, `Level Selection`, `Live Simulation`, `Analytics & Statistics`, `Scenario Comparison`, `Reports & Exports`), active-level pill, engine-mode badge (`SimPy S0–S5` vs. `L4 Deterministic Baseline`).
- **User Interactions & Navigation:** Single-click page switching; visual disabled/info tooltip state on `Scenario Comparison` when Level 4 is active.
- **Required Data Displayed:** Active level label (`LEVEL_LABELS`), active scenario ID (`S0–S5` or `Deterministic Baseline`).
- **Required Files:** Read `UI_INTEGRATION_CONTRACT.md`; Output Figma component `Comp/SidebarNav` + `Comp/TopContextBar`.
- **Dependencies:** `UI-A-17`.
- **Acceptance Criteria:** Zero ambiguous navigation; active page clearly highlighted; Level 4 mode visibly distinct from L1–L3.
- **Testing / QA:** Prototype navigation audit across all 6 routes in both L1–L3 and L4 contexts.
- **Deliverables:** Reusable sidebar & header components with L1–L3 and L4 variants.

### `UI-A-03` — Simulation Level Selection (Levels 1–4) (`P0`)
- **Objective:** Design the 4-card Level Selection screen communicating topology, engine type, stop count, and scenario support per level.
- **Screen & Components:** 2×2 grid of level cards: Level 1 (`Straight Road`), Level 2 (`L-Shaped Road 90°`), Level 3 (`T-Junction` with visual-only side-road note), Level 4 (`X-Junction` 12 stops / R1–R3 / 6 buses / Deterministic Baseline badge).
- **User Interactions & Navigation:** Hover preview, "Open Level" primary button, capability chips (`S0–S5 Supported` vs. `Deterministic Baseline`).
- **Required Data Displayed:** Stop count (`20` vs `12`), route count (`1` vs `3`), fleet size (`6/8` vs `6`), engine type, scenario support.
- **Required Files:** Read `PROJECT_UI_AUDIT.md`; Output Figma frame `02_LevelSelection`.
- **Dependencies:** `UI-A-02`, `UI-A-17`.
- **Acceptance Criteria:** Users immediately understand why Level 4 has different metrics and disabled `S0–S5`.
- **Testing / QA:** Peer review confirming zero fabricated capabilities on any card.
- **Deliverables:** Figma frame `02_LevelSelection` + reusable `Comp/LevelCard`.

### `UI-A-04` — Simulation Settings Panel (`P1`)
- **Objective:** Design input controls for Levels 1–3 (`S0–S5` selector, traffic volume `0–1000 veh/h`, bus count `2–12`, bus speed `15–60 km/h`, green ratio `0.20–0.80`, random seed) and locked read-only view for Level 4.
- **Screen & Components:** Scenario dropdown (`S0`–`S5`), numeric steppers/sliders, seed selector (`142–151`), "Run Simulation" primary button, "Reset Defaults" button, and a Level 4 locked-state banner (`Deterministic Baseline — S0–S5 N/A`).
- **User Interactions & Navigation:** Changing scenario updates default values; switching to Level 4 disables inputs cleanly with explanatory helper text.
- **Required Data Displayed:** Exact defaults from `data/assumption_profile/baseline_config.json` and `scenario_parameters.json`.
- **Required Files:** Read `PROJECT_UI_AUDIT.md`; Output Figma component `Comp/SettingsPanel` (L1–L3 & L4 variants).
- **Dependencies:** `UI-A-16`, `UI-A-17`.
- **Acceptance Criteria:** Every control maps 1:1 to an existing engine parameter; zero invented parameters.
- **Testing / QA:** Parameter audit against `urban_app.py` and `baseline_config.json`.
- **Deliverables:** Dual-variant `Comp/SettingsPanel` + interaction spec.

### `UI-A-05` — Simulation Control Panel (`P1`)
- **Objective:** Design playback controls for stepping through the 180-minute timeline.
- **Screen & Components:** `Run / Resume`, `Pause`, `Reset`, playback speed selector (`0.5x`, `1x`, `2x`, `4x`), timeline scrubber (`0.0` to `180.0 min`, `0.5 min` step), simulation clock pill (`MM.MM / 180.0 min`).
- **User Interactions & Navigation:** Scrubbing updates current-time metrics; disabled states when simulation is running vs. paused.
- **Required Data Displayed:** Current `time_min`, `duration_min` (`180.0`), active playback state.
- **Required Files:** Output Figma component `Comp/PlaybackControls`.
- **Dependencies:** `UI-A-16`, `UI-A-17`.
- **Acceptance Criteria:** Clear active/disabled visual states for Run, Pause, Resume, and Reset.
- **Testing / QA:** Prototype state transitions (`Idle → Running → Paused → Reset`).
- **Deliverables:** Interactive `Comp/PlaybackControls` component set.

### `UI-A-06` — Live Simulation Screen (`P0`)
- **Objective:** Design the primary workspace combining Settings, Playback Controls, 2D Corridor/Junction Viewport, Legend, and Live Metrics Strip.
- **Screen & Components:** Top context bar, compact settings drawer/bar, main viewport canvas (`16:9` / flexible), legend distinguishing engine-simulated buses from decorative visual-only cars, live KPI strip.
- **User Interactions & Navigation:** Zoom/pan controls (`+`, `-`, `Reset View`), time scrubbing, scenario switch (L1–L3 only), link to full `Analytics`.
- **Required Data Displayed:** Bus statuses (`In Transit`, `Dwelling`, `Layover`, `Red Signal Wait`), stop IDs (`ST01–ST20` or `W01–S03`), signal phase lamps, live metrics.
- **Required Files:** Read `PROJECT_UI_AUDIT.md`; Output Figma frame `03_LiveSimulation_L1_L3`.
- **Dependencies:** `UI-A-02`, `UI-A-04`, `UI-A-05`, `UI-A-16`.
- **Acceptance Criteria:** Viewport receives ≥ 60% vertical space; decorative cars explicitly badged `Visual-Only (Not Simulated)`.
- **Testing / QA:** Layout audit at `1440 px` and `1280 px`; zero clipped legend or metrics bar.
- **Deliverables:** Figma frame `03_LiveSimulation_L1_L3` + annotations.

### `UI-A-07` — Analytics & Statistics Screen (`P1`)
- **Objective:** Design the deep-dive analytics page displaying Team C's KPI cards and charts for Levels 1–3.
- **Screen & Components:** Top KPI card row (Wait, Journey, Completed/Arrived Pax, Bus Delay, Signal Delay, Dwell, Headway CV, Load Factor), 2-column chart grid (Wait distribution, Journey distribution, Completion breakdown, Bus delay by segment, Headway analysis, Queue/Load time-series), data-scope filter (`Single Seed` vs. `10-Seed Mean`).
- **User Interactions & Navigation:** Tabbed or stacked sections (`Passenger KPIs`, `Bus & Signal Ops`, `Time-Series`), chart expand/inspect.
- **Required Data Displayed:** Exact 17 keys of `compute_full_metrics` + `avg_signal_delay_s` & `avg_dwell_s`.
- **Required Files:** Read `UI_INTEGRATION_CONTRACT.md`; Output Figma frame `04_Analytics_L1_L3`.
- **Dependencies:** `UI-A-02`, `UI-A-16`, `UI-A-17`.
- **Acceptance Criteria:** Every chart slot maps directly to a Team C `UI-C-*` visualization ID.
- **Testing / QA:** Field-name audit against `PROJECT_UI_AUDIT.md`.
- **Deliverables:** Figma frame `04_Analytics_L1_L3` + chart slot mapping table.

### `UI-A-08` — Scenario Comparison Screen (`S0–S5`) (`P1`)
- **Objective:** Design the side-by-side `S0–S5` comparison page for Levels 1–3, plus an explicit unavailable/unsupported notice if accessed from Level 4.
- **Screen & Components:** Scenario multi-select (`S0–S5`), seed mode toggle (`Seed 142` vs. `10-Seed 142–151`), delta-vs-`S0` comparison table (`compare_to_baseline`), grouped bar charts (Wait, Journey, Bus Delay, Headway CV), explanatory callout noting `S2`/`S4` low-demand sensitivity.
- **User Interactions & Navigation:** Toggle scenarios, sort table by metric, export comparison CSV.
- **Required Data Displayed:** Real `S0–S5` metrics and `% vs S0` deltas.
- **Required Files:** Read `PROJECT_UI_AUDIT.md`; Output Figma frame `05_ScenarioComparison` (+ L4 disabled variant).
- **Dependencies:** `UI-A-02`, `UI-A-14`, `UI-A-16`.
- **Acceptance Criteria:** Accurately shows positive, negative, and near-zero deltas without hiding weak `S2`/`S4` effects; Level 4 variant clearly explains `S0–S5` is N/A.
- **Testing / QA:** Cross-check against 10-seed audit table in `PROJECT_UI_AUDIT.md`.
- **Deliverables:** Figma frame `05_ScenarioComparison` (L1–L3 & L4 notice).

### `UI-A-09` — Reports & Exports Screen (`P1`)
- **Objective:** Design the download and export inspection page supporting both the 6-file legacy bundle and the 6-file `level4.v1` bundle.
- **Screen & Components:** Active-contract header (`Legacy 6-File Bundle` vs. `level4.v1 Bundle`), file table listing all 6 artifacts with format badges (`JSON`/`CSV`), schema version, `metric_scope: "full_run"` badge, individual download buttons, "Export All" CTA, and inline preview tabs.
- **User Interactions & Navigation:** Trigger export, preview JSON/CSV table, download individual files.
- **Required Data Displayed:** Exact 6 legacy filenames or exact 6 `level4_*` filenames, `schema_version`, `horizon_min`, `generated_at_utc`.
- **Required Files:** Read `UI_INTEGRATION_CONTRACT.md`; Output Figma frame `06_ReportsExports`.
- **Dependencies:** `UI-A-02`, `UI-A-16`.
- **Acceptance Criteria:** Clearly separates `full_run` exported metrics from playback `so_far` metrics; zero mixing of legacy and Level 4 filenames.
- **Testing / QA:** Filename & schema verification against `export_results.py` and `level4_export.py`.
- **Deliverables:** Figma frame `06_ReportsExports` (Legacy & Level 4 states).

### `UI-A-10` — Level 4-Specific Interface & Metrics (`P0`)
- **Objective:** Design the dedicated Level 4 X-Junction live and analytics views highlighting its 4-way topology, 3 routes (`R1, R2, R3`), 6 buses, 4-phase 120 s signals, causal playback metrics, and unavailable passenger KPIs.
- **Screen & Components:** X-Junction viewport with 4-phase signal status bar (`P1 EW`, `P2 R3 E→S Left`, `P3 NS + S→E`, `P4 PED`), `Now:` state cards (`Active/6`, `Layover`, per-route `R1/R2/R3`), `So far:` causal cards (`Deps`, `Completed`, `Jct HW`, `Avg Sig Wait`, `Min Layover`), explicit `Passenger KPIs: N/A` card, and Level 4 chart slots (`UI-C-10..13`).
- **User Interactions & Navigation:** Scrubbing timeline updates `Now:` and `So far:` cards causally (`N/A` before events occur).
- **Required Data Displayed:** Exact fields from `Level4NetworkSimulation.summary_metrics(time_min)` and `level4.v1`.
- **Required Files:** Read `PROJECT_UI_AUDIT.md`, `UI_INTEGRATION_CONTRACT.md`; Output Figma frames `07_LiveSimulation_L4` & `08_Analytics_L4`.
- **Dependencies:** `UI-A-02`, `UI-A-06`, `UI-A-14`.
- **Acceptance Criteria:** Zero legacy 20-stop metrics; `Now:` vs `So far:` vs `Full Run` clearly labeled; `N/A` never styled as `0`.
- **Testing / QA:** Strict causal audit at `t = 0.0` (showing `N/A` for HW/Sig/Layover) and `t = 50.0`.
- **Deliverables:** Figma frames `07_LiveSimulation_L4` & `08_Analytics_L4`.

### `UI-A-11` — Loading States (`P2`)
- **Objective:** Design consistent loading skeletons and progress indicators for single simulation runs, 10-seed batch comparisons, and export generation.
- **Screen & Components:** KPI card skeleton, chart shimmer placeholder, determinate progress bar (`Running seed 4 of 10...`), inline button spinner.
- **User Interactions & Navigation:** Prevents duplicate clicks during runs; allows cancel where supported.
- **Required Data Displayed:** Current step/scenario label and elapsed progress.
- **Required Files:** Output Figma component `Comp/LoadingStates`.
- **Dependencies:** `UI-A-17`.
- **Acceptance Criteria:** Covers single-run, 60-run batch comparison, and export states cleanly.
- **Testing / QA:** Visual consistency check across dark/light surfaces.
- **Deliverables:** `Comp/LoadingStates` variants.

### `UI-A-12` — Empty Data States (`P2`)
- **Objective:** Design helpful empty states before any simulation has been run or when a filtered subset has zero records.
- **Screen & Components:** Empty state container with icon, concise explanation, and primary action button (e.g., "Run S0 Baseline" or "Return to Level Selection").
- **User Interactions & Navigation:** One-click recovery to run a simulation.
- **Required Data Displayed:** Context-specific message (no run loaded, zero records at `t = 0`).
- **Required Files:** Output Figma component `Comp/EmptyState`.
- **Dependencies:** `UI-A-17`.
- **Acceptance Criteria:** Distinct from `ErrorState` and `UnavailableMetricState`.
- **Testing / QA:** Review across Analytics, Scenario Comparison, and Exports pages.
- **Deliverables:** `Comp/EmptyState` variants.

### `UI-A-13` — Error States (`P2`)
- **Objective:** Design clear error banners and inline validation alerts for invalid inputs, failed simulation runs, or corrupted/missing export files.
- **Screen & Components:** Inline field validation error, page-level dismissible error banner with technical details accordion, "Retry" / "Reset Defaults" CTA.
- **User Interactions & Navigation:** Non-destructive recovery without losing user's selected level.
- **Required Data Displayed:** Human-readable message + collapsible error detail.
- **Required Files:** Output Figma component `Comp/ErrorState`.
- **Dependencies:** `UI-A-17`.
- **Acceptance Criteria:** High contrast (WCAG AA), clearly distinguishable from warnings and empty states.
- **Testing / QA:** Contrast and copy review.
- **Deliverables:** `Comp/ErrorState` variants.

### `UI-A-14` — Unavailable Metrics States (`P1`)
- **Objective:** Design standardized `N/A` metric cards, chart placeholders, and disabled-feature badges for Level 4 passenger KPIs, `S0–S5` in Level 4, and early-playback (`t = 0`) causal metrics.
- **Screen & Components:** `Comp/KpiCard_Unavailable` (`N/A` value, muted badge, tooltip reason), `Comp/Chart_Unavailable` (dashed frame, reason text), `Comp/FeatureDisabledBanner`.
- **User Interactions & Navigation:** Hover/click info tooltip explaining why data is unavailable (e.g., "Level 4 deterministic baseline does not simulate passenger demand" or "Requires ≥ 2 junction crossings").
- **Required Data Displayed:** Exact `unavailable_reason` string from `FigureResult` / `KpiCardSpec`.
- **Required Files:** Read `UI_INTEGRATION_CONTRACT.md`; Output Figma component `Comp/UnavailableStates`.
- **Dependencies:** `UI-A-17`.
- **Acceptance Criteria:** Impossible to confuse `N/A` with numeric `0` or an application error.
- **Testing / QA:** Review against Level 4 `t = 0` and `passenger_metrics.status == "unavailable"`.
- **Deliverables:** `Comp/UnavailableStates` component set.

### `UI-A-15` — Desktop Layout & Responsive Behavior (`P2`)
- **Objective:** Define grid rules, breakpoints (`1440 px`, `1280 px`, `1024 px`), sidebar collapse behavior, and chart-grid wrapping for Streamlit wide mode.
- **Screen & Components:** 12-column desktop grid specs, KPI card reflow (`4-col → 2-col`), chart grid reflow (`2-col → 1-col`).
- **User Interactions & Navigation:** Sidebar collapses gracefully at `1024 px` without clipping canvas or tables.
- **Required Data Displayed:** Grid spacing tokens (`16 px` gutter, `24 px` section gap).
- **Required Files:** Output Figma frame `09_ResponsiveSpecs`.
- **Dependencies:** `UI-A-06..10`, `UI-A-17`.
- **Acceptance Criteria:** Zero horizontal overflow at `1024 px` and `1280 px`.
- **Testing / QA:** Frame resize test in Figma Auto Layout.
- **Deliverables:** `09_ResponsiveSpecs` + Auto Layout constraints.

### `UI-A-16` — Reusable UI Components (`P1`)
- **Objective:** Build the master Auto Layout component library used across all screens.
- **Screen & Components:** `KpiCard` (`Default`, `DeltaPositive`, `DeltaNegative`, `Unavailable`), `ChartCard`, `StatusBadge` (`InTransit`, `Dwelling`, `Layover`, `RedSignal`, `VisualOnly`, `FullRun`, `SoFar`), `DataTable`, `DownloadRow`, `SignalPhasePill`.
- **User Interactions & Navigation:** Hover, focus, active, and disabled states for every interactive component.
- **Required Data Displayed:** Maps 1:1 to `KpiCardSpec` and `FigureResult` properties.
- **Required Files:** Output Figma page `Components_Library`.
- **Dependencies:** `UI-A-17`.
- **Acceptance Criteria:** All screens compose strictly from library instances with consistent naming.
- **Testing / QA:** Component property audit against `UI_INTEGRATION_CONTRACT.md`.
- **Deliverables:** Published Figma Component Library.

### `UI-A-17` — Design System (`P0`)
- **Objective:** Establish the foundational visual identity, color tokens, typography scale, spacing scale, iconography, and accessibility rules.
- **Screen & Components:** Color styles (`#0f172a` bg, `#1e293b` surface, `#3b82f6` transit, `#10b981` green, `#f59e0b` amber, `#ef4444` red, `#0f766e` layover, `#64748b` muted), Typography (`Inter`/`Segoe UI` + `JetBrains Mono`/`Consolas`), Spacing (`4/8/12/16/24/32 px`), Elevation/Borders, Status Color Semantics.
- **User Interactions & Navigation:** N/A (foundational tokens).
- **Required Data Displayed:** Token names, hex codes, contrast ratios (`≥ 4.5:1`), font sizes/weights.
- **Required Files:** Output Figma page `00_DesignSystem` + proposed `docs/ui_phase/design_handoff/tokens.json`.
- **Dependencies:** None (critical path starter).
- **Acceptance Criteria:** All color pairs pass WCAG AA contrast; tokens exported as clean JSON for Team B CSS/Streamlit theming.
- **Testing / QA:** Contrast checker audit + Team B sign-off.
- **Deliverables:** Figma Design System page + `tokens.json` handoff file.

---

## 3. Team A Final Deliverables & Handoff Checklist
- [ ] Complete Figma file covering `UI-A-01` through `UI-A-17`.
- [ ] Interactive clickable prototype (L1–L3 flow + L4 isolated flow).
- [ ] Published Design System + `tokens.json` in `docs/ui_phase/design_handoff/`.
- [ ] Reusable Component Library with all states (`Loading`, `Empty`, `Error`, `Unavailable`).
- [ ] Developer handoff notes mapping every screen slot to `UI_INTEGRATION_CONTRACT.md`.
