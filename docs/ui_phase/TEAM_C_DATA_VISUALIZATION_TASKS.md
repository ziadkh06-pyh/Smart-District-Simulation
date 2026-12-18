# Team C — Data Visualization & Analytics Task Specification

**Project:** Passenger Journey & Bus Movement Simulation  
**Team:** Team C — Data Visualization & Analytics  
**Version:** 1.0  
**Preparation Date:** 2026-12-07  
**Total Tasks:** 14 (`UI-C-01` through `UI-C-14`)

---

## 1. Team Mission & Strict Data Integrity Rules

Team C builds a standalone, pure-Python visualization and analytics package at **`analytics_viz/`** (proposed new directory) using `matplotlib` (already in `requirements.txt`), consuming real engine outputs and export bundles without modifying simulation code or touching Streamlit session state.

**Mandatory Data Rules:**
1. Never invent KPIs or fabricate passenger metrics for Level 4.
2. Never convert `None` / unavailable values to `0`. Return `FigureResult(available=False, unavailable_reason=...)`.
3. Reuse existing calculations (`compute_full_metrics`, `compute_operational_breakdown`, `compare_to_baseline`, `Level4NetworkSimulation.summary_metrics`, `headway_report`).
4. Clearly label decorative visual-only traffic as excluded from engine KPIs.
5. Keep all chart functions returning `FigureResult` and all KPI builders returning `list[KpiCardSpec]` as frozen in `UI_INTEGRATION_CONTRACT.md`.

**Proposed Package Layout (`analytics_viz/`):**
- `analytics_viz/__init__.py`
- `analytics_viz/loaders.py` — `load_legacy_bundle`, `load_level4_bundle`, `normalize_legacy_run`, `normalize_level4_run`
- `analytics_viz/kpis.py` — `KpiCardSpec`, `build_legacy_kpi_cards`, `build_level4_kpi_cards`
- `analytics_viz/charts.py` — `FigureResult`, Legacy L1–L3 & `S0–S5` charts (`UI-C-02`–`UI-C-09`, `UI-C-14`)
- `analytics_viz/level4_charts.py` — Level 4 charts (`UI-C-10`–`UI-C-13`, `UI-C-14` L4 variant)

---

## 2. Visualization Task Breakdown (`UI-C-01` – `UI-C-14`)

### `UI-C-01` — KPI Cards (`P0`, Levels 1–4)
- **Analytical Purpose:** Present top-level operational and passenger KPIs with units, `vs S0` deltas (L1–L3), and explicit `N/A` states (L4).
- **Data Source & Exact Fields:**
  - L1–L3: `compute_full_metrics` (`avg_waiting_time_min`, `avg_journey_time_min`, `completed_passengers`, `arrived_passengers`, `avg_bus_delay_min`, `headway_cv`, `load_factor`) + `compute_operational_breakdown` (`avg_signal_delay_s`, `avg_dwell_s`) + `compare_to_baseline`.
  - L4: `Level4NetworkSimulation.summary_metrics(time_min)` (`active_buses`, `total_buses`, `layover_buses`, `departed_trips_by_time`, `completed_trips`, `avg_signal_wait_s`, `min_layover_min`, `route_headways`) + unavailable `avg_waiting_time_min=None`, `avg_journey_time_min=None`, `completed_passengers=None`.
- **Calculations / Formulas:** Reuse `compare_to_baseline` for `% delta`; format `None` strictly as `"N/A"`.
- **Component Type & Signature:** `build_legacy_kpi_cards(metrics, breakdown, baseline_metrics=None) -> list[KpiCardSpec]`; `build_level4_kpi_cards(l4_metrics, *, scope="so_far") -> list[KpiCardSpec]`.
- **Streamlit Integration:** Passed directly to Team B's `render_kpi_strip(cards)`.
- **Missing-Data Behavior:** `available=False`, `value_display="N/A"`, explicit `note`.
- **Acceptance Criteria & Tests:** Verify exact formatting, zero `None → 0` coercion, and `N/A` on Level 4 passenger cards and `t = 0` causal metrics.

### `UI-C-02` — Scenario Comparison Bar Charts (`P0`, Levels 1–3 Only)
- **Analytical Purpose:** Compare `S0–S5` across Wait Time, Journey Time, Bus Delay, Signal Delay, and Headway CV.
- **Data Source & Exact Fields:** `scenarios/runner.py::run_scenarios` summaries or dict of `{scenario_id: metrics}` (`avg_waiting_time_min`, `avg_journey_time_min`, `avg_bus_delay_min`, `headway_cv`).
- **Calculations / Formulas:** Group means (single-seed or 10-seed `142–151`) + `% change vs S0 = ((val - s0) / s0) * 100`.
- **Chart Type & Signature:** Grouped / faceted bar chart with data labels; `plot_scenario_comparison(scenario_metrics_map, metric_key) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` if called for Level 4 (`"S0–S5 scenarios are not supported in Level 4"`) or if `< 2` scenarios provided.
- **Acceptance Criteria & Tests:** Verify `S1` signal-delay drop, `S3`/`S5` wait & CV improvement, and clean `available=False` on Level 4.

### `UI-C-03` — Passenger Waiting-Time Charts (`P1`, Levels 1–3 Only)
- **Analytical Purpose:** Show distribution and summary percentiles (`min`, `avg`, `max`) of passenger waiting times.
- **Data Source & Exact Fields:** `passengers.csv` / `simulation_output["passengers"]` (`arrival_time_min`, `boarding_time_min`, `status`) + `metrics` (`avg_waiting_time_min`, `min_waiting_time_min`, `max_waiting_time_min`).
- **Calculations / Formulas:** `wait_i = boarding_time_min - arrival_time_min` for passengers where `boarding_time_min is not None`.
- **Chart Type & Signature:** Histogram + mean/median markers; `plot_passenger_waiting_distribution(passengers, metrics) -> FigureResult`.
- **Missing-Data Behavior:** Excludes unboarded (`boarding_time_min is None`) from histogram while annotating unboarded count; returns `available=False` for Level 4 or empty list.
- **Acceptance Criteria & Tests:** Assert `all(w >= 0)` and mean matches `metrics["avg_waiting_time_min"]`.

### `UI-C-04` — Journey-Time Charts (`P1`, Levels 1–3 Only)
- **Analytical Purpose:** Decompose total passenger journey time into waiting time vs. in-vehicle ride time and show `p95` tail.
- **Data Source & Exact Fields:** `passengers.csv` (`arrival_time_min`, `boarding_time_min`, `alighting_time_min`, `status`) + `metrics` (`avg_waiting_time_min`, `avg_in_vehicle_time_min`, `avg_journey_time_min`, `p95_journey_time_min`).
- **Calculations / Formulas:** `journey_i = alighting_time_min - arrival_time_min` for `status == "completed"`; `in_vehicle_i = alighting_time_min - boarding_time_min`.
- **Chart Type & Signature:** Distribution histogram with `avg` and `p95` vertical lines + stacked mean breakdown bar; `plot_journey_time_analysis(passengers, metrics) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` if `completed_passengers == 0` or Level 4.
- **Acceptance Criteria & Tests:** Verify `avg_wait + avg_in_vehicle ≈ avg_journey` and `p95` line matches `metrics["p95_journey_time_min"]`.

### `UI-C-05` — Passenger Service & Completion Charts (`P1`, Levels 1–3 Only)
- **Analytical Purpose:** Visualize passenger funnel (`arrived`, `boarded`, `completed`, `waiting`, `unboarded`) and completion rate.
- **Data Source & Exact Fields:** `metrics_summary.json` (`arrived_passengers`, `boarded_passengers`, `completed_passengers`, `waiting_passengers`, `unboarded_passengers`).
- **Calculations / Formulas:** `completion_rate_pct = (completed_passengers / arrived_passengers) * 100` when `arrived_passengers > 0`.
- **Chart Type & Signature:** Horizontal funnel/stacked status bar; `plot_passenger_completion(metrics) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` if `arrived_passengers == 0` or Level 4.
- **Acceptance Criteria & Tests:** Verify counts sum accurately and percentages lie in `[0, 100]`.

### `UI-C-06` — Bus Delay Charts (`P1`, Levels 1–3 Only)
- **Analytical Purpose:** Pinpoint which corridor segments (`0–18`) generate the highest total delay and signal delay.
- **Data Source & Exact Fields:** `segment_traversals.csv` (`segment_index`, `from_stop_id`, `to_stop_id`, `direction`, `travel_time_min`, `signal_delay_min`, `total_time_min`, `scheduled_time_min`).
- **Calculations / Formulas:** `seg_delay = total_time_min - scheduled_time_min`; mean per `segment_index` split by `signal_delay_min` vs. non-signal delay.
- **Chart Type & Signature:** Stacked bar chart by segment (`ST01–ST02` … `ST19–ST20`) highlighting signalized segments `3, 7, 11, 15`; `plot_bus_delay_by_segment(segment_traversals) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` if `segment_traversals` is empty or Level 4.
- **Acceptance Criteria & Tests:** Verify all 19 segments represented and signalized segments `3, 7, 11, 15` show non-zero signal delay in `S0`.

### `UI-C-07` — Headway Analysis (Legacy Corridor) (`P1`, Levels 1–3 Only)
- **Analytical Purpose:** Inspect actual bus departure headways at `ST01` (outbound) and `ST20` (inbound), highlighting bunching vs. uniformity (`headway_cv`).
- **Data Source & Exact Fields:** `simulation_output["events"]` (`event_type == "bus_departure"`, `stop_id`, `direction`, `time_min`) or `segment_traversals.csv` (`from_stop_id in ("ST01","ST20")`, `entry_time_min`).
- **Calculations / Formulas:** `gap_i = t_i - t_{i-1}`; `mean = fmean(gaps)`, `std = pstdev(gaps)`, `cv = std / mean` (reusing exact `analysis/metrics.py` formula).
- **Chart Type & Signature:** Departure-gap series + target/mean band; `plot_legacy_headway_analysis(events_or_traversals, metrics) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` if `< 2` departures exist.
- **Acceptance Criteria & Tests:** Computed `ST01` outbound CV matches `metrics["headway_cv"]` within `1e-4`.

### `UI-C-08` — Time-Series Charts (`P1`, Levels 1–3 Only)
- **Analytical Purpose:** Track system evolution over `0–180 min`: total waiting passenger queues and active bus load factor.
- **Data Source & Exact Fields:** `queues.csv` (`time_min`, `outbound_queue_count`, `inbound_queue_count`, `total_queue_count`) and `positions.csv` (`time_min`, `bus_id`, `passenger_count`, `capacity`).
- **Calculations / Formulas:** Per `time_min`: `sum(total_queue_count)` across stops; `avg_load_factor = mean(passenger_count / capacity)` across buses.
- **Chart Type & Signature:** Dual-panel line chart over `time_min`; `plot_corridor_timeseries(queues, positions) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` if both tables empty or Level 4.
- **Acceptance Criteria & Tests:** X-axis spans `[0, 180]`; no NaN values; queue counts non-negative.

### `UI-C-09` — Route Comparison Charts (`P1`, Level 4 & Cross-Direction L1–L3)
- **Analytical Purpose:** Compare directional performance (`outbound` vs. `inbound`) in L1–L3, and compare routes `R1`, `R2`, `R3` in Level 4.
- **Data Source & Exact Fields:**
  - L1–L3: `segment_traversals.csv` grouped by `direction`.
  - L4: `level4_trips.csv` (`route_id`, `direction`, `signal_wait_min`, `term_arr_min`, `dep_time_min`, `actual_layover_min`).
- **Calculations / Formulas:** Mean trip duration `term_arr_min - dep_time_min`, mean `signal_wait_min * 60`, mean `actual_layover_min` per route/direction.
- **Chart Type & Signature:** Grouped bar chart; `plot_route_comparison(records, *, level_mode) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` if records empty.
- **Acceptance Criteria & Tests:** Verify `R1`, `R2`, `R3` all plotted in Level 4 with zero fabricated passenger metrics.

### `UI-C-10` — Level 4 Signal Waiting Analysis (`P0`, Level 4 Only)
- **Analytical Purpose:** Visualize actual junction signal waits per trip/route and the 120 s 4-phase signal timing breakdown.
- **Data Source & Exact Fields:** `level4_trips.csv` (`bus_id`, `route_id`, `direction`, `jct_enter_min`, `signal_wait_min`) + `level4_signal_phases.csv` (`phase_index`, `phase_name`, `start_sec`, `end_sec`, `green_sec`, `amber_sec`, `all_red_sec`).
- **Calculations / Formulas:** `wait_s = signal_wait_min * 60.0`; filter `jct_enter_min <= max_time_min` when rendered in causal playback mode.
- **Chart Type & Signature:** Top Gantt bar of the 120 s 4-phase cycle + bottom per-route signal wait bar/scatter; `plot_level4_signal_analysis(trips, signal_phases, *, max_time_min=None) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` if no trips have entered the junction by `max_time_min`.
- **Acceptance Criteria & Tests:** Verify `B06` OB1 wait (`0.0 s`) vs `B05` IB1 wait (`~85 s`) and strict causal filtering.

### `UI-C-11` — Level 4 Trip Analysis (`P0`, Level 4 Only)
- **Analytical Purpose:** Show all 6 buses (`B01–B06`) trip timelines, junction crossings, and terminal layovers over `0–180 min`.
- **Data Source & Exact Fields:** `level4_trips.csv` (`bus_id`, `route_id`, `direction`, `dep_time_min`, `jct_enter_min`, `jct_exit_min`, `term_arr_min`, `actual_layover_min`).
- **Calculations / Formulas:** Active run span `[dep_time_min, term_arr_min]`, layover span `[term_arr_min, term_arr_min + actual_layover_min]` when `actual_layover_min is not None`.
- **Chart Type & Signature:** 6-row bus timeline Gantt chart (`B01–B06`) with junction crossing markers; `plot_level4_trip_timeline(trips, *, max_time_min=None) -> FigureResult`.
- **Missing-Data Behavior:** Handles `actual_layover_min is None` on final horizon-boundary trips cleanly without error.
- **Acceptance Criteria & Tests:** All 6 buses rendered; zero overlapping bars per bus; `min_layover ≥ 10.0 min` visually verifiable.

### `UI-C-12` — Level 4 Headway Analysis (`P0`, Level 4 Only)
- **Analytical Purpose:** Display actual junction-entry and terminal-arrival headways (`min`, `avg`, `max`) for `R1`, `R2`, and `R3` in both directions.
- **Data Source & Exact Fields:** `level4_headways.csv` (`route_id`, `direction`, `jct_min`, `jct_max`, `jct_avg`, `arr_min`, `arr_max`, `arr_avg`) or `Level4NetworkSimulation.headway_report(rid, dir, max_time_min=...)`.
- **Calculations / Formulas:** Reuse `headway_report` outputs directly; plot min–max range bars with mean markers and `25.0 min` scheduled reference line.
- **Chart Type & Signature:** Range / error-bar plot per `(route_id, direction)`; `plot_level4_headways(headways_data) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` (`"Requires at least 2 junction crossings"`) when `jct_avg is None` (e.g., early playback `t < 32 min`).
- **Acceptance Criteria & Tests:** Verify `R3` OB (`24.09–25.91 min`) and `R3` IB (`24.00–26.00 min`) match `level4_headways.csv` exactly.

### `UI-C-13` — Level 4 Route Performance (`P0`, Level 4 Only)
- **Analytical Purpose:** Summarize `R1`, `R2`, and `R3` operational efficiency: completed trips, mean trip duration, mean signal wait, and minimum layover.
- **Data Source & Exact Fields:** `level4_trips.csv` (`route_id`, `dep_time_min`, `term_arr_min`, `signal_wait_min`, `actual_layover_min`) + `level4_metrics_summary.json`.
- **Calculations / Formulas:** Group by `route_id`: `completed = count(term_arr_min <= cutoff)`, `avg_trip_min = mean(term_arr_min - dep_time_min)`, `avg_sig_s = mean(signal_wait_min * 60)`, `min_lay_min = min(actual_layover_min)`.
- **Chart Type & Signature:** Multi-metric small-multiples bar chart; `plot_level4_route_performance(trips, *, max_time_min=180.0) -> FigureResult`.
- **Missing-Data Behavior:** Displays `N/A` annotation if a route has 0 completed trips by `max_time_min`; never plots passenger KPIs.
- **Acceptance Criteria & Tests:** Verify counts sum to `summary_metrics(max_time_min)["completed_trips"]`.

### `UI-C-14` — Operational Summary Charts (`P1`, Levels 1–4)
- **Analytical Purpose:** Provide a concise single-view operational summary appropriate to the active engine (L1–L3: travel vs. signal vs. dwell time share; L4: transit vs. dwell vs. signal wait vs. layover share).
- **Data Source & Exact Fields:**
  - L1–L3: `segment_traversals.csv` + `compute_operational_breakdown`.
  - L4: `level4_trips.csv` (`dep_time_min`, `term_arr_min`, `signal_wait_min`, `actual_layover_min`, `DWELL_TIME_MIN = 0.75`).
- **Calculations / Formulas:** Exact percentage breakdown of cycle time components (documented in chart subtitle).
- **Chart Type & Signature:** 100% horizontal stacked bar chart; `plot_operational_summary(data, *, level_mode) -> FigureResult`.
- **Missing-Data Behavior:** Returns `available=False` on empty data.
- **Acceptance Criteria & Tests:** Component shares sum to `100.0% ± 0.1%`; distinct L1–L3 vs. L4 labels.

---

## 3. Team C Final Deliverables
- Pure-Python `analytics_viz/` package (`loaders.py`, `kpis.py`, `charts.py`, `level4_charts.py`).
- `tests/test_analytics_viz.py` verifying every chart (`UI-C-01..14`), formula accuracy, `None`/`N/A` handling, and causal Level 4 filtering.
- Minimal Streamlit integration usage snippet in `analytics_viz/README.md`.
