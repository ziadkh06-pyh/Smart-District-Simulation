# Team B — Streamlit Application Development Task Specification

**Project:** Passenger Journey & Bus Movement Simulation  
**Team:** Team B — Streamlit Application Development  
**Version:** 1.0  
**Preparation Date:** 2026-12-07  
**Total Tasks:** 20 (`UI-B-01` through `UI-B-20`)

---

## 1. Team Mission & Architecture Boundaries

Team B builds the Streamlit web application under the **proposed new directory `ui_streamlit/`**, implementing Team A's approved Figma design and integrating Team C's `analytics_viz/` visualization package with the existing simulation engines.
- **Existing Files to Integrate (Read-Only):** `models/__init__.py` (`apply_scenario_deltas`), `simulation/engine.py` (`run_simulation`), `scenarios/runner.py` (`run_scenarios`), `analysis/metrics.py` (`compute_full_metrics`, `compare_to_baseline`), `integration/export_results.py` (`export_results`), `visualization/urban_model.py` (`UrbanCorridorModel`, `BusTrackInterpolator`, `QueueTrackInterpolator`, `compute_operational_breakdown`), `visualization/level4_network.py` (`Level4NetworkSimulation`, `evaluate_level4_signal_phases`), `visualization/level4_export.py` (`export_level4_results`).
- **Prohibited Modifications:** Do NOT modify `simulation/`, `models/`, `data/`, `integration/`, `visualization/`, `analytics_viz/`, or existing tests. Do NOT create a second simulation engine.
- **Pending Decision:** Adding `streamlit` to `requirements.txt` requires project-lead approval before installation.

---

## 2. Proposed Folder Structure (`ui_streamlit/`)

```text
ui_streamlit/                      # [PROPOSED NEW PACKAGE — Owned by Team B]
├── app.py                         # Entry point (st.set_page_config, sidebar router)
├── state.py                       # Typed session-state manager & level-switch reset
├── services.py                    # Engine execution & export wrappers (L1–L3 & L4)
├── theme.py                       # Design tokens CSS loader from Team A handoff
├── components/
│   ├── kpi_strip.py               # Renders list[KpiCardSpec] from Team C
│   ├── playback_bar.py            # Run / Pause / Reset / Speed / Timeline controls
│   ├── settings_panel.py          # L1–L3 editable inputs & L4 locked baseline panel
│   └── states.py                  # Loading, Empty, Error, Unavailable UI components
└── pages/
    ├── home.py, level_select.py, live_sim.py, analytics.py,
    ├── scenario_compare.py, reports_exports.py
```

---

## 3. Task Breakdown (`UI-B-01` – `UI-B-20`)

### `UI-B-01` — Streamlit Project Setup (`P0`)
- **Objective:** Configure Streamlit entry point, wide layout, page title/icon, and theme CSS injection matching Team A tokens.
- **Files:** Create `ui_streamlit/app.py`, `ui_streamlit/theme.py`, `.streamlit/config.toml` (proposed).
- **Expected Functions:** `main()`, `inject_theme_css(tokens_path)`.
- **Dependencies:** `UI-A-17` (tokens), approval to add `streamlit` to `requirements.txt`.
- **Acceptance Criteria:** `streamlit run ui_streamlit/app.py` starts cleanly from `modeling project/` with zero import errors.
- **Tests:** Smoke import test in `tests/test_streamlit_app.py`.

### `UI-B-02` — Application Folder Structure (`P0`)
- **Objective:** Scaffold modular `ui_streamlit/` package with clean separation of `state`, `services`, `components`, and `pages`.
- **Files:** Create `ui_streamlit/__init__.py`, `components/__init__.py`, `pages/__init__.py`.
- **Dependencies:** `UI-B-01`.
- **Acceptance Criteria:** Zero circular imports; `ui_streamlit` imports existing project modules cleanly without mutating `sys.path` destructively.
- **Tests:** Package import test.

### `UI-B-03` — Home Page Implementation (`P1`)
- **Objective:** Implement the landing page (`UI-A-01`) with architecture overview cards and level quick-launch actions.
- **Files:** Create `ui_streamlit/pages/home.py`; integrate `LEVEL_LABELS` from `visualization/urban_model.py`.
- **Expected Functions:** `render_home_page(state)`.
- **Dependencies:** `UI-A-01`, `UI-B-02`, `UI-B-09`.
- **Acceptance Criteria:** Clicking a level CTA sets `active_level` cleanly and navigates to `Live Simulation`.
- **Tests:** Verify navigation state update on level click.

### `UI-B-04` — Sidebar & Navigation (`P0`)
- **Objective:** Implement persistent sidebar navigation (`UI-A-02`) and top context bar displaying active level, engine type, and scenario badge.
- **Files:** Update `ui_streamlit/app.py`.
- **Expected Functions:** `render_sidebar(state)`, `render_context_header(state)`.
- **Dependencies:** `UI-A-02`, `UI-B-09`.
- **Acceptance Criteria:** All 6 pages reachable; Level 4 displays `Deterministic Baseline` badge and marks `Scenario Comparison` unavailable.
- **Tests:** Verify active-page routing and Level 4 context badge.

### `UI-B-05` — Level Selection Page (`P0`)
- **Objective:** Implement the 4-level selection grid (`UI-A-03`) accurately presenting stop count, route count, fleet size, and `S0–S5` support.
- **Files:** Create `ui_streamlit/pages/level_select.py`.
- **Expected Functions:** `render_level_select_page(state)`.
- **Dependencies:** `UI-A-03`, `UI-B-09`.
- **Acceptance Criteria:** Selecting any level triggers full session-state reset so zero stale data carries over from the prior level.
- **Tests:** Switch `straight → x_junction → t_junction` and assert clean state reset.

### `UI-B-06` — Simulation Settings Panel (`P1`)
- **Objective:** Implement settings controls (`UI-A-04`) for Levels 1–3 (`S0–S5`, traffic volume, buses, speed, green ratio, seed) and read-only locked panel for Level 4.
- **Files:** Create `ui_streamlit/components/settings_panel.py`; read `data/assumption_profile/`.
- **Expected Functions:** `render_settings_panel(state) -> dict | None`.
- **Dependencies:** `UI-A-04`, `UI-B-08`, `UI-B-09`.
- **Acceptance Criteria:** In Level 4, `S0–S5` dropdown and SimPy sliders are disabled with `Deterministic Baseline (S0–S5 N/A)` label.
- **Tests:** Assert disabled state in Level 4 and valid parameter bounds in Levels 1–3.

### `UI-B-07` — Run / Pause / Reset Playback Controls (`P1`)
- **Objective:** Implement timeline playback controls (`UI-A-05`): Run/Resume, Pause, Reset, Speed (`0.5x–4x`), and `0.0–180.0 min` scrubber.
- **Files:** Create `ui_streamlit/components/playback_bar.py`.
- **Expected Functions:** `render_playback_bar(state)`.
- **Dependencies:** `UI-A-05`, `UI-B-09`.
- **Acceptance Criteria:** Reset sets `time_min = 0.0` and `is_playing = False`; scrubber clamps strictly to `[0.0, 180.0]`.
- **Tests:** Unit tests for play/pause/reset/scrub state transitions.

### `UI-B-08` — Simulation Execution Integration (`P0`)
- **Objective:** Build clean service wrappers invoking existing engines read-only (`run_simulation`, `run_scenarios`, `Level4NetworkSimulation`).
- **Files:** Create `ui_streamlit/services.py`; integrate `models`, `simulation.engine`, `scenarios.runner`, `analysis.metrics`, `visualization.urban_model`, `visualization.level4_network`.
- **Expected Functions:** `run_legacy_scenario(scenario_id, overrides, seed)`, `run_legacy_batch_s0_s5(num_repeats, base_seed)`, `build_level4_simulation(horizon_min=180.0)`.
- **Dependencies:** `UI-B-02`.
- **Acceptance Criteria:** Deterministic results matching CLI/pytest runs; zero mutation of canonical config dicts.
- **Tests:** Compare `services.run_legacy_scenario("S0", seed=142)` output directly against `run_simulation`.

### `UI-B-09` — Session State Management (`P0`)
- **Objective:** Implement typed `AppSessionState` managing `active_level`, `active_page`, `scenario_id`, `time_min`, `legacy_run`, `batch_results`, `level4_sim`, and `error_message`.
- **Files:** Create `ui_streamlit/state.py`.
- **Expected Classes/Functions:** `AppSessionState`, `get_state()`, `switch_level(new_level)`, `clear_legacy_results()`, `clear_level4_results()`.
- **Dependencies:** `UI-B-02`.
- **Acceptance Criteria:** Switching between L1–L3 and L4 wipes incompatible run objects so Level 4 can never read `legacy_run` and vice versa.
- **Tests:** State-isolation unit tests across all level-switch permutations.

### `UI-B-10` — Live Simulation Interface (`P1`)
- **Objective:** Implement `Live Simulation` page (`UI-A-06`) combining Settings, Playback Bar, 2D frame render, legend, and live KPI strip.
- **Files:** Create `ui_streamlit/pages/live_sim.py`, `ui_streamlit/components/kpi_strip.py`.
- **Expected Functions:** `render_live_sim_page(state)`, `render_kpi_strip(cards: list[KpiCardSpec])`.
- **Dependencies:** `UI-B-06..09`, `UI-C-01`.
- **Acceptance Criteria:** Displays current bus positions, stop labels, signal states, explicit `Visual-Only` decorative car badge, and live KPIs.
- **Tests:** Smoke render at `t = 0.0` and `t = 50.0` for Levels 1, 2, 3, and 4.

### `UI-B-11` — Analytics Page Integration (`P1`)
- **Objective:** Implement `Analytics & Statistics` (`UI-A-07`) consuming Team C's `analytics_viz` KPI cards and charts for L1–L3 and Level 4.
- **Files:** Create `ui_streamlit/pages/analytics.py`; integrate `analytics_viz.kpis`, `analytics_viz.charts`, `analytics_viz.level4_charts`.
- **Expected Functions:** `render_analytics_page(state)`.
- **Dependencies:** `UI-B-09`, `UI-C-01..14`.
- **Acceptance Criteria:** Renders `st.pyplot(res.figure)` when `res.available` is `True` and `render_unavailable_state(res.unavailable_reason)` when `False`.
- **Tests:** Verify all available charts render for `S0` (L1–L3) and Level 4 without exceptions.

### `UI-B-12` — Scenario Comparison Page (`P1`)
- **Objective:** Implement `Scenario Comparison` (`UI-A-08`) executing `run_scenarios` (`S0–S5`) for Levels 1–3, showing delta table (`compare_to_baseline`) and Team C bar charts; display unavailable notice for Level 4.
- **Files:** Create `ui_streamlit/pages/scenario_compare.py`; integrate `scenarios.runner.run_scenarios`, `analytics_viz.charts`.
- **Expected Functions:** `render_scenario_compare_page(state)`.
- **Dependencies:** `UI-B-08`, `UI-B-09`, `UI-C-02`.
- **Acceptance Criteria:** Supports single-seed (`142`) and 10-seed (`142–151`) comparison; never runs `S0–S5` against Level 4.
- **Tests:** Verify `S0–S5` comparison table values match `run_scenarios` and Level 4 shows disabled notice.

### `UI-B-13` — Reports & Exports Page (`P1`)
- **Objective:** Implement `Reports & Exports` (`UI-A-09`) generating and previewing the 6 legacy files (`export_results`) for L1–L3 or the 6 `level4.v1` files (`export_level4_results`) for Level 4.
- **Files:** Create `ui_streamlit/pages/reports_exports.py`; integrate `integration.export_results`, `visualization.level4_export`.
- **Expected Functions:** `render_reports_exports_page(state)`.
- **Dependencies:** `UI-B-08`, `UI-B-09`.
- **Acceptance Criteria:** Writes exports only to temp/user-selected download buffers (never pollutes repo root); displays `metric_scope: "full_run"` badge clearly.
- **Tests:** Verify all 6 filenames per contract appear and preview tables load cleanly.

### `UI-B-14` — Level 4-Specific Behavior & Isolation (`P0`)
- **Objective:** Enforce strict Level 4 behavior across all pages: causal playback metrics (`Now:` / `So far:`), `N/A` passenger metrics, disabled `S0–S5`, and 4-phase signal display.
- **Files:** `ui_streamlit/state.py`, `ui_streamlit/pages/live_sim.py`, `ui_streamlit/pages/analytics.py`.
- **Dependencies:** `UI-B-08`, `UI-B-09`, `UI-C-10..13`.
- **Acceptance Criteria:** At `t = 0.0`, Level 4 displays `Completed: 0`, `Avg Sig Wait: N/A`, `Min Layover: N/A`, `Pax: N/A`; never displays `0` for unavailable passenger KPIs.
- **Tests:** Automated check verifying zero legacy keys or `0` passenger KPIs in Level 4 UI state.

### `UI-B-15` — JSON & CSV Downloads (`P1`)
- **Objective:** Wire `st.download_button` for every JSON and CSV artifact (6 legacy or 6 `level4.v1`) plus a ZIP bundle download.
- **Files:** Update `ui_streamlit/pages/reports_exports.py` and `ui_streamlit/services.py`.
- **Expected Functions:** `build_export_zip_bytes(exported_files: dict[str, str]) -> bytes`.
- **Dependencies:** `UI-B-13`.
- **Acceptance Criteria:** Downloaded bytes match exported UTF-8 files identically; valid JSON/CSV headers verified.
- **Tests:** Round-trip ZIP and file-byte validation test.

### `UI-B-16` — Loading & Progress Indicators (`P2`)
- **Objective:** Implement spinners and progress bars (`UI-A-11`) for simulation runs, 10-seed batch comparisons, and export builds.
- **Files:** `ui_streamlit/components/states.py`.
- **Expected Functions:** `render_loading_state(message, progress=None)`.
- **Dependencies:** `UI-A-11`, `UI-B-08`.
- **Acceptance Criteria:** UI remains responsive and prevents duplicate submissions during 60-run batch execution.
- **Tests:** State guard test verifying clean progress completion.

### `UI-B-17` — Error Handling (`P2`)
- **Objective:** Implement graceful exception catching and user-friendly `ErrorState` rendering (`UI-A-13`) for invalid configs, missing files, or failed runs.
- **Files:** `ui_streamlit/components/states.py`, `ui_streamlit/services.py`.
- **Expected Functions:** `render_error_state(title, message, detail=None)`.
- **Dependencies:** `UI-A-13`.
- **Acceptance Criteria:** No raw Python tracebacks leak to end users; user can recover via Reset/Retry.
- **Tests:** Inject invalid `scenario_id` / empty bundle and verify graceful error capture.

### `UI-B-18` — Empty & Unavailable-Data States (`P2`)
- **Objective:** Implement `EmptyState` (`UI-A-12`) and `UnavailableState` (`UI-A-14`) components across all pages.
- **Files:** `ui_streamlit/components/states.py`.
- **Expected Functions:** `render_empty_state(title, message, cta_label=None)`, `render_unavailable_state(reason)`.
- **Dependencies:** `UI-A-12`, `UI-A-14`.
- **Acceptance Criteria:** Clearly separates "no run yet" from "metric unsupported for this level".
- **Tests:** Verify rendering when `legacy_run is None` and when `FigureResult.available is False`.

### `UI-B-19` — Application Unit & Component Testing (`P2`)
- **Objective:** Write unit tests covering `state.py`, `services.py`, download builders, and Level 4 isolation without needing a live browser.
- **Files:** Create `tests/test_streamlit_app.py`.
- **Dependencies:** `UI-B-01..18`.
- **Acceptance Criteria:** All new Streamlit service/state tests pass alongside the existing `135` tests.
- **Tests:** `pytest tests/test_streamlit_app.py -v`.

### `UI-B-20` — Final End-to-End Integration Testing (`P2`)
- **Objective:** Validate full cross-team integration (Team A tokens + Team B app + Team C charts + existing engines) across all 4 levels and both export contracts.
- **Files:** Update `tests/test_streamlit_app.py`, create `ui_streamlit/README.md` (run instructions).
- **Dependencies:** `UI-B-19`, all Team C tests passing.
- **Acceptance Criteria:** Full `pytest tests/ -q` passes (`135 + Team B + Team C tests`); manual walkthrough checklist signed off.
- **Tests:** Full regression suite + level-switch + export-download verification.

---

## 4. Team B Final Deliverables
- Complete `ui_streamlit/` application matching Team A's Figma handoff.
- Integration with existing SimPy & Level 4 engines and Team C's `analytics_viz/`.
- `tests/test_streamlit_app.py` passing with zero regressions to existing `135` tests.
- Run instructions (`streamlit run ui_streamlit/app.py`) and technical handoff notes.
