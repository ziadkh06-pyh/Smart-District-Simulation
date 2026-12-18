# Project UI Readiness Audit — Passenger Journey & Bus Movement Simulation

**Document Version:** 1.0  
**Preparation Date:** 2026-12-07  
**Repository Root:** `modeling project/` (not a Git repository)  
**Verified Runtime:** Python 3.14.7 | Dependencies (`requirements.txt`): `simpy==4.1.2`, `matplotlib>=3.8`, `pillow>=9`, `pytest>=8`, plus stdlib `tkinter`  
**Verified Automated Tests:** `135 passed, 0 failed, 0 skipped` (`pytest tests/ -q`)

---

## 1. Verified Project Architecture & Folder Structure

```text
modeling project/
├── analysis/
│   ├── metrics.py                 # compute_full_metrics(simulation_output), compare_to_baseline(...)
│   └── passenger_statistics.py    # compute_statistics(simulation_output)
├── data/
│   ├── baseline_config.json       # Top-level baseline config
│   ├── route_data.json            # Top-level 20-stop route
│   ├── scenario_parameters.json   # Top-level scenario wrapper
│   └── assumption_profile/        # Approved canonical profile (used by urban_app & runner)
│       ├── baseline_config.json   # 180m, 0.5m sample, seed 142, 10 repeats, 6 buses, 30 km/h
│       ├── route_data.json        # 20 stops (ST01–ST20), 19 segments (10.0 km), 4 signals
│       └── scenario_parameters.json # S0–S5 deltas (S3/S5: 8 buses @ [0,10,20,30] per terminal)
├── integration/
│   └── export_results.py          # Legacy 6-file exporter (JSON + CSV)
├── models/
│   ├── __init__.py                # validate_runtime_config, apply_scenario_deltas
│   ├── dwell_time.py, fleet.py, headway.py, route.py, signals.py, traffic.py
├── scenarios/
│   └── runner.py                  # run_scenarios(baseline_config, route_data, scenario_deltas, ...)
├── simulation/
│   └── engine.py                  # run_simulation(...) — SimPy discrete-event engine (Levels 1–3)
├── visualization/
│   ├── urban_model.py             # Corridor geometry, BusTrackInterpolator, decorative traffic
│   ├── urban_renderer.py          # Tkinter 2D canvas renderer (Levels 1–4)
│   ├── urban_app.py               # UrbanSession, UrbanVisualizationApp, UrbanLevelLauncher
│   ├── level4_network.py          # Level4NetworkSimulation (independent deterministic engine)
│   └── level4_export.py           # export_level4_results(...) — level4.v1 6-file exporter
├── tests/                         # 7 test suites (135 tests total)
├── run_urban_viz.py               # Main GUI entry point (Levels 1–4)
├── run_demo.py, run_full_demo.py, run_interactive.py, run_visualization_v2.py
└── requirements.txt
```

---

## 2. Two-Engine Architecture (Critical Distinction)

| Attribute | Levels 1–3 (`straight`, `l_shaped`, `t_junction`) | Level 4 (`x_junction`) |
| :--- | :--- | :--- |
| **Simulation Engine** | `simulation/engine.py` (`run_simulation`, SimPy discrete-event) | `visualization/level4_network.py` (`Level4NetworkSimulation`, deterministic) |
| **Network Topology** | 10.0 km linear corridor, 20 stops (`ST01–ST20`), 19 segments | 4-way X-Junction centered at `(0, 0)`, 12 stops / 24 bays (`W03..W01`, `E01..E03`, `N03..N01`, `S01..S03`) |
| **Routes & Fleet** | 1 bidirectional route; `6` buses (`S0,S1,S2,S4`), `8` buses (`S3,S5`) | 3 bidirectional routes (`R1: W03↔E03`, `R2: N03↔S03`, `R3: S03↔E03`); `6` buses (`B01–B06`) |
| **Signal Model** | 4 signalized segments (`seg 3,7,11,15`), `green_ratio = 0.50` (`0.65` in `S1`/`S5`) | 120 s fixed 4-phase plan: P1 EW (`0–40 s`), P2 `R3 E→S` left (`40–60 s`), P3 NS + `S→E` right (`60–100 s`), P4 All-Ped (`100–120 s`) |
| **Scenario Support (`S0–S5`)** | **Supported** (`S0`–`S5` via `apply_scenario_deltas`) | **Not supported** (selector disabled; explicitly labeled deterministic baseline) |
| **Passenger Demand & KPIs** | **Simulated** (Poisson arrivals, boarding/alighting, wait/journey/completion) | **Unavailable (`None` / `N/A`)** — never fabricate or display as `0` |
| **Decorative Traffic** | `VisualTrafficController` (L1–L3) + `SideRoadTrafficController` (L3 side road) — visual-only, excluded from KPIs | `XJunctionTrafficController` — visual-only, excluded from KPIs |
| **Export Contract** | `integration/export_results.py` (6 files) | `visualization/level4_export.py` (`level4.v1`, 6 distinct files) |

---

## 3. Verified Data Contracts & Exact Field Names

### A. Legacy SimPy Metrics (`analysis/metrics.py::compute_full_metrics`)
Exact 17 returned keys:
- `arrived_passengers`, `boarded_passengers`, `completed_passengers`, `waiting_passengers`, `unboarded_passengers`
- `avg_waiting_time_min`, `min_waiting_time_min`, `max_waiting_time_min`
- `avg_in_vehicle_time_min`, `avg_journey_time_min`, `min_journey_time_min`, `max_journey_time_min`, `p95_journey_time_min`
- `avg_bus_delay_min`, `avg_passenger_queue`, `headway_cv`, `load_factor`

Operational breakdown (`visualization/urban_model.py::compute_operational_breakdown`):
- `avg_signal_delay_s`, `avg_dwell_s`

### B. Legacy Export Files (`integration/export_results.py::export_results`)
1. `simulation_output.json` (keys: `events`, `passengers`, `positions`, `queues`, `segment_traversals`, `metadata`)
2. `metrics_summary.json` (17 keys above)
3. `passengers.csv`: `passenger_id, origin_stop_id, destination_stop_id, direction, arrival_time_min, boarding_time_min, alighting_time_min, bus_id, status`
4. `positions.csv`: `time_min, bus_id, direction, distance_km, status, passenger_count, capacity, current_stop_id`
5. `queues.csv`: `time_min, stop_id, outbound_queue_count, inbound_queue_count, total_queue_count`
6. `segment_traversals.csv`: `bus_id, segment_index, from_stop_id, to_stop_id, direction, entry_time_min, exit_time_min, travel_time_min, signal_delay_min, total_time_min, scheduled_time_min`

### C. Level 4 Export Contract (`visualization/level4_export.py::export_level4_results`, `schema_version = "level4.v1"`)
1. `level4_simulation_output.json` (`schema_version`, `simulation_level`, `mode`, `horizon_min`, `generated_at_utc`, `baseline_config`, `stops`, `routes`, `fleet`, `signal_phases`, `trips`, `headways`)
2. `level4_metrics_summary.json` (`schema_version`, `simulation_level`, `metric_scope: "full_run"`, `horizon_min`, `generated_at_utc`, `fleet_and_operations`, `passenger_metrics` with `status: "unavailable"`)
3. `level4_routes_stops.csv`: `route_id, direction, stop_order, stop_id, arm, dist_from_center_km, is_terminal, bays`
4. `level4_trips.csv`: `bus_id, route_id, trip_number, direction, origin_stop, dest_stop, dep_time_min, stop_bar_arr_min, signal_wait_min, jct_enter_min, jct_exit_min, far_stop_arr_min, term_arr_min, actual_layover_min`
5. `level4_headways.csv`: `route_id, direction, junction_entry_count, jct_min, jct_max, jct_avg, terminal_arrival_count, arr_min, arr_max, arr_avg`
6. `level4_signal_phases.csv`: `phase_index, phase_name, start_sec, end_sec, green_sec, amber_sec, all_red_sec, ew_phase, r3_ib_phase, ns_phase, ped_phase`

### D. Verified 10-Seed S0–S5 Baseline Benchmarks (Seeds `142–151`)
- `S0`: Wait `7.402 m`, Journey `36.157 m`, Comp `33.9/45.1`, Bus Delay `0.0547 m/seg`, Sig `3.04 s`, Dwell `25.19 s`, HW CV `0.338`
- `S1`: Wait `7.119 m`, Journey `35.487 m`, Comp `33.7/45.1`, Bus Delay `0.0312 m/seg`, Sig `1.63 s`, Dwell `25.19 s`, HW CV `0.325`
- `S2`: Wait `7.475 m`, Journey `36.137 m`, Comp `33.8/45.1`, Bus Delay `0.0527 m/seg`, Sig `3.06 s`, Dwell `25.19 s`, HW CV `0.337` *(small effect under low `V/C=0.40`)*
- `S3`: Wait `5.160 m`, Journey `34.165 m`, Comp `37.5/45.1`, Bus Delay `0.0548 m/seg`, Sig `3.04 s`, Dwell `25.15 s`, HW CV `0.029`
- `S4`: Wait `7.451 m`, Journey `36.169 m`, Comp `33.8/45.1`, Bus Delay `0.0550 m/seg`, Sig `3.06 s`, Dwell `25.13 s`, HW CV `0.337` *(small effect under low demand)*
- `S5`: Wait `4.846 m`, Journey `33.346 m`, Comp `37.3/45.1`, Bus Delay `0.0291 m/seg`, Sig `1.65 s`, Dwell `25.10 s`, HW CV `0.049`

---

## 4. Existing Tests & Known Limitations Relevant to UI
- **Test files (`135` tests):** `test_full_project.py`, `test_interactive_simulator.py`, `test_level4_export.py`, `test_passenger_statistics.py`, `test_simulation_engine.py`, `test_transport_models.py`, `test_urban_visualization.py`, `test_visualization_v2.py`.
- **Run command:** `pytest tests/ -q` (run from `modeling project/`).
- **UI-relevant limitations:**
  1. `streamlit` and `plotly` (if chosen) are **not** yet in `requirements.txt` (pending environment approval before Team B/C installation).
  2. Level 4 does not support `S0–S5` or passenger KPIs; UI must disable `S0–S5` and render `N/A` cleanly.
  3. Level 4 playback metrics (`summary_metrics(time_min)`) are strictly causal (`≤ time_min`), whereas exported `level4_metrics_summary.json` is `metric_scope: "full_run"`.
  4. Desktop visual UAT of the legacy Tkinter app has not yet been performed by a human reviewer.
