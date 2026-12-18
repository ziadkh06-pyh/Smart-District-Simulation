# UI Phase Integration Contract

**Document Version:** 1.0  
**Preparation Date:** 2026-12-07  
**Applies To:** Team A (Figma UI/UX), Team B (Streamlit App), Team C (Data Visualization & Analytics)

---

## A. Engine-to-Visualization Data Contract

### 1. Levels 1–3 (`straight`, `l_shaped`, `t_junction`) — Legacy SimPy Contract
- **Execution Entry:** `simulation.engine.run_simulation(config, route_data, scenario_id, run_id, random_seed)` or batch `scenarios.runner.run_scenarios(baseline_config, route_data, scenario_deltas, num_repeats=10, base_seed=142)`.
- **Scenarios:** `"S0"`, `"S1"`, `"S2"`, `"S3"`, `"S4"`, `"S5"`.
- **Time Unit:** `time_min` (`float`, `0.0` to `180.0`, sampled every `0.5 min`).
- **Metrics Source:** `analysis.metrics.compute_full_metrics(simulation_output)` (17 canonical keys) + `visualization.urban_model.compute_operational_breakdown(simulation_output)` (`avg_signal_delay_s`, `avg_dwell_s`).
- **Export Bundle (`integration/export_results.py`):** `simulation_output.json`, `metrics_summary.json`, `passengers.csv`, `positions.csv`, `queues.csv`, `segment_traversals.csv`.
- **Missing / Empty Values:** `None` in JSON, `""` in CSV (e.g., `boarding_time_min` for unboarded passengers). Never coerce `None` to `0.0`.

### 2. Level 4 (`x_junction`) — `level4.v1` Deterministic Contract
- **Execution Entry:** `visualization.level4_network.Level4NetworkSimulation(horizon_min=180.0)`.
- **Scenarios:** Not supported (`"deterministic_baseline"` only).
- **Playback Metrics (Causal `≤ time_min`):** `sim.summary_metrics(time_min)` returning `active_buses`, `layover_buses`, `signal_waiting_buses`, `route_status`, `departed_trips_by_time`, `completed_trips`, `eligible_signal_entries`, `completed_layover_count`, `avg_signal_wait_s` (`float | None`), `min_layover_min` (`float | None`), `route_headways` (`jct_min/max/avg: float | None`), and `avg_waiting_time_min = None`, `avg_journey_time_min = None`, `completed_passengers = None`.
- **Export Bundle (`visualization/level4_export.py`, `schema_version = "level4.v1"`):** `level4_simulation_output.json`, `level4_metrics_summary.json` (`metric_scope: "full_run"`), `level4_routes_stops.csv`, `level4_trips.csv`, `level4_headways.csv`, `level4_signal_phases.csv`.
- **Unavailable Values:** `passenger_metrics.status == "unavailable"` with `null` values; UI & charts must display `"N/A"` with explanatory tooltip/note.

---

## B. Streamlit-to-Visualization Python Interface Contract (Proposed)

Team C exposes a pure-Python package at **`analytics_viz/`** (proposed new directory) consumed by Team B (`ui_streamlit/`, proposed new directory). Team C must **not** call `st.set_page_config`, manage Streamlit session state, or run simulations.

```python
# Proposed module: analytics_viz/loaders.py
def load_legacy_bundle(output_dir: str) -> dict[str, Any]: ...
def load_level4_bundle(output_dir: str) -> dict[str, Any]: ...
def normalize_legacy_run(simulation_output: dict, metrics: dict, breakdown: dict) -> dict[str, Any]: ...
def normalize_level4_run(sim: Level4NetworkSimulation, time_min: float | None = None) -> dict[str, Any]: ...

# Proposed module: analytics_viz/kpis.py
@dataclass(frozen=True)
class KpiCardSpec:
    kpi_id: str
    label: str
    value_display: str          # Formatted string or "N/A"
    raw_value: float | int | None
    unit: str
    delta_display: str | None   # e.g. "-30.3% vs S0" or None
    scope_tag: str              # "full_run" | "so_far" | "now" | "unavailable"
    available: bool
    note: str = ""

def build_legacy_kpi_cards(metrics: dict, breakdown: dict, baseline_metrics: dict | None = None) -> list[KpiCardSpec]: ...
def build_level4_kpi_cards(l4_metrics: dict, *, scope: str = "so_far") -> list[KpiCardSpec]: ...

# Proposed module: analytics_viz/charts.py
# Every chart function returns a FigureResult(figure, title, subtitle, available, unavailable_reason)
@dataclass(frozen=True)
class FigureResult:
    viz_id: str
    title: str
    figure: Any | None          # matplotlib.figure.Figure (compatible with st.pyplot)
    available: bool
    unavailable_reason: str | None = None
    data_scope: str = "full_run"
```

- **Error & Missing-Data Contract:**
  - If input data is empty or a metric is `None`, chart functions return `FigureResult(viz_id=..., title=..., figure=None, available=False, unavailable_reason="...")` instead of raising unhandled exceptions or plotting fabricated zeros.
  - Team B checks `res.available`: if `True`, renders `st.pyplot(res.figure)`; if `False`, renders the Team A `UnavailableState` / `EmptyState` component with `res.unavailable_reason`.

---

## C. Figma-to-Streamlit Design Contract

- **Canonical Pages (Sidebar Navigation):**
  1. `Home` (`HomePage`)
  2. `Level Selection` (`LevelSelectPage`)
  3. `Live Simulation` (`LiveSimPage`)
  4. `Analytics & Statistics` (`AnalyticsPage`)
  5. `Scenario Comparison` (`ScenarioComparePage` — Levels 1–3 only; disabled notice in Level 4)
  6. `Reports & Exports` (`ReportsExportsPage`)
- **Design Tokens (Frozen in Phase 1 by Team A):**
  - **Palette:** Slate Dark / Clean Light theme aligned with existing renderer (`#0f172a` Primary Dark, `#1e293b` Surface, `#3b82f6` Transit Blue, `#10b981` Active/Green, `#f59e0b` Amber/Warning, `#ef4444` Red/Signal Wait, `#0f766e` Layover Teal, `#64748b` Muted/Unavailable).
  - **Typography:** Sans-serif UI (`Inter` / `Segoe UI`) + Monospace numeric KPIs & IDs (`JetBrains Mono` / `Consolas`).
  - **Standard States (Required on every data view):** `LoadingState`, `EmptyState`, `ErrorState`, `UnavailableMetricBadge` (`N/A`).
  - **Responsive Breakpoints:** Desktop Wide (`≥ 1440 px`), Desktop Standard (`1280 px`), Laptop (`1024 px`).

---

## D. File Ownership Matrix

| Team | Owned New Paths (Proposed) | Allowed to Read | Prohibited from Modifying | Requires Integration Approval |
| :--- | :--- | :--- | :--- | :--- |
| **Team A — Figma UI/UX** | Figma files + `docs/ui_phase/design_handoff/` (assets/tokens JSON) | `docs/ui_phase/*` | All Python code, `data/`, `tests/` | Token changes affecting `UI_INTEGRATION_CONTRACT.md` |
| **Team B — Streamlit App** | `ui_streamlit/` (`app.py`, `pages/`, `state.py`, `services.py`, `components/`), `tests/test_streamlit_app.py` | `simulation/`, `models/`, `scenarios/`, `analysis/`, `integration/`, `visualization/`, `analytics_viz/` | `simulation/`, `models/`, `data/`, `integration/`, `visualization/level4_network.py`, `visualization/level4_export.py`, `analytics_viz/` | `requirements.txt` (adding `streamlit`) |
| **Team C — Data Viz & Analytics** | `analytics_viz/` (`__init__.py`, `loaders.py`, `kpis.py`, `charts.py`, `level4_charts.py`), `tests/test_analytics_viz.py` | `analysis/`, `integration/`, `visualization/level4_network.py`, `visualization/level4_export.py`, `data/assumption_profile/` | `simulation/`, `models/`, `data/`, `ui_streamlit/`, `visualization/` | Changes to `KpiCardSpec` or `FigureResult` signatures |

---

## E. Integration Sequence & Freeze Gates

1. **Gate 0 (Pre-Start — Already Complete):** Simulation audit passed (`135` tests), `level4.v1` export contract frozen, documentation & PDFs delivered.
2. **Parallel Track 1 (Immediate Start):**
   - **Team A** designs wireframes, Design System tokens, and all 17 screen/state specs in Figma.
   - **Team C** builds `analytics_viz/` (`loaders.py`, `kpis.py`, `charts.py`, `level4_charts.py`) and unit tests against real `run_simulation` / `Level4NetworkSimulation` outputs.
   - **Team B** scaffolds `ui_streamlit/` project structure, `state.py`, and engine service wrappers (`services.py`) against the frozen Python interfaces.
3. **Gate 1 (Design & Interface Freeze):** Team A delivers Figma handoff & tokens; Team C freezes `KpiCardSpec` and `FigureResult` signatures.
4. **Parallel Track 2 (UI Assembly):** Team B implements all pages using Team A's layout tokens and imports Team C's `analytics_viz` components.
5. **Gate 2 (End-to-End Integration & Acceptance):** Combined verification of Levels 1–4, `S0–S5` (L1–L3), Level 4 isolation (`N/A` pax, causal playback), JSON/CSV downloads, and full `pytest` suite (`existing 135 + new Team B/C tests`).
