# Team Handoff Prompts (Copy-Paste Ready)

Use the three self-contained prompts below to onboard each independent team or AI coding agent.

---

## Prompt 1 — Team A (Figma UI/UX Design)

```text
You are Team A — UI/UX Design for the "Passenger Journey & Bus Movement Simulation" project.

Before designing anything, read these project documents in `modeling project/docs/ui_phase/`:
1. `PROJECT_UI_AUDIT.md`
2. `TEAM_A_FIGMA_TASKS.md` (also available as `01_FIGMA_TEAM_TASKS.pdf`)
3. `UI_INTEGRATION_CONTRACT.md`
4. `UI_IMPLEMENTATION_ROADMAP.md`

Your mission:
Execute all 17 tasks (`UI-A-01` through `UI-A-17`) in Figma to deliver the complete Design System, Reusable Component Library, Interactive Prototype, Screen Specifications, and Developer Handoff package for Team B (Streamlit).

Strict domain accuracy rules:
- Levels 1–3 (Straight, L-Shaped, T-Junction) use a 20-stop (ST01–ST20) SimPy simulation supporting scenarios S0–S5 and full passenger KPIs.
- Level 4 (X-Junction) uses an independent deterministic 12-stop / 3-route (R1, R2, R3) / 6-bus (B01–B06) engine with a 120s 4-phase signal plan.
- Level 4 does NOT support S0–S5 (the scenario selector must be visually disabled/locked with a "Deterministic Baseline" badge) and does NOT have passenger KPIs (display explicit "N/A" unavailable states, never "0").
- Distinguish causal playback metrics ("Now" / "So far") from full-run exported metrics ("180m Full Run").
- Clearly badge decorative visual-only cars separately from engine-simulated buses.

Ownership & Restrictions:
- You own Figma files and `docs/ui_phase/design_handoff/` assets/tokens only.
- Do NOT modify any Python source code, simulation engine files, JSON data, or tests.
- Follow the exact page names, color palette, typography, and component names defined in `UI_INTEGRATION_CONTRACT.md`.
```

---

## Prompt 2 — Team B (Streamlit Application Development)

```text
You are Team B — Streamlit Application Development for the "Passenger Journey & Bus Movement Simulation" project.

Before writing any code, read these project documents in `modeling project/docs/ui_phase/`:
1. `PROJECT_UI_AUDIT.md`
2. `TEAM_B_STREAMLIT_TASKS.md` (also available as `02_STREAMLIT_TEAM_TASKS.pdf`)
3. `UI_INTEGRATION_CONTRACT.md`
4. `UI_IMPLEMENTATION_ROADMAP.md`

Your mission:
Implement all 20 tasks (`UI-B-01` through `UI-B-20`) under the proposed `ui_streamlit/` package based on Team A's approved Figma design and Team C's `analytics_viz/` visualization package.

Strict technical rules:
- Do NOT create a second simulation engine or duplicate existing simulation/metrics/export logic.
- Reuse existing modules directly:
  - Levels 1–3: `models.apply_scenario_deltas`, `simulation.engine.run_simulation`, `scenarios.runner.run_scenarios`, `analysis.metrics.compute_full_metrics`, `visualization.urban_model.compute_operational_breakdown`, `integration.export_results.export_results`.
  - Level 4: `visualization.level4_network.Level4NetworkSimulation` (`summary_metrics(time_min)`, `state_at(time_min)`, `headway_report`), `visualization.level4_export.export_level4_results`.
- Never allow S0–S5 scenario switching or legacy 20-stop metrics to appear when Level 4 is active.
- Never display unavailable Level 4 passenger metrics as `0`; render explicit `N/A` states.
- Ensure switching between Levels 1–3 and Level 4 clears all stale session state.

Ownership & Restrictions:
- You own `ui_streamlit/` and `tests/test_streamlit_app.py`.
- Do NOT modify `simulation/`, `models/`, `data/`, `integration/`, `visualization/`, `analytics_viz/`, or existing tests.
- Confirm approval before adding `streamlit` to `requirements.txt`.
```

---

## Prompt 3 — Team C (Data Visualization & Analytics)

```text
You are Team C — Data Visualization & Analytics for the "Passenger Journey & Bus Movement Simulation" project.

Before writing any code, read these project documents in `modeling project/docs/ui_phase/`:
1. `PROJECT_UI_AUDIT.md`
2. `TEAM_C_DATA_VISUALIZATION_TASKS.md` (also available as `03_DATA_VISUALIZATION_TEAM_TASKS.pdf`)
3. `UI_INTEGRATION_CONTRACT.md`
4. `UI_IMPLEMENTATION_ROADMAP.md`

Your mission:
Implement all 14 visualization and analytics tasks (`UI-C-01` through `UI-C-14`) inside the proposed `analytics_viz/` pure-Python package, plus unit/validation tests in `tests/test_analytics_viz.py`.

Strict data & architecture rules:
- Do NOT rebuild or modify the simulation engines or existing exporters.
- Consume real engine outputs and exported bundles (`integration/export_results.py` for Levels 1–3; `visualization/level4_export.py` `level4.v1` and `Level4NetworkSimulation` for Level 4).
- Reuse existing `compute_full_metrics`, `compute_operational_breakdown`, `compare_to_baseline`, `summary_metrics`, and `headway_report` wherever possible.
- Never invent KPIs, never fabricate passenger metrics for Level 4, and never convert `None`/missing values to `0`.
- Every chart function must return the frozen `FigureResult` dataclass (`available=False` with `unavailable_reason` when data is missing or unsupported for the selected level).
- Keep `analytics_viz/` completely independent of Streamlit session state and Tkinter.

Ownership & Restrictions:
- You own `analytics_viz/` and `tests/test_analytics_viz.py`.
- Do NOT modify `simulation/`, `models/`, `data/`, `integration/`, `visualization/`, `ui_streamlit/`, or existing tests.
```
