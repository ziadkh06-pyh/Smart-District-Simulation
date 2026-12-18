# Stage P2.5.4 — Terminology Resolution

**Date:** 14 December 2026  
**Scope:** Read-only investigation in `D:\unified_urban_simulation_ui_b`. No SUMO, TraCI, experiment, or application launch was performed.

## A. Executive Summary

The source resolves all nine questions with varying confidence. Level 1–3 queue components are outbound- and inbound-direction stop queues. Displayed capacity is a segment traffic capacity in vehicles/hour/direction under the project’s illustrative assumptions. Corridor boarding/alighting inputs are explicitly seconds per passenger; “E-Pay” abbreviates Electronic Payment, but the simulation does not model payment transactions. Level 5 speed setting changes the delay between SUMO simulation steps, changing wall-clock pacing while leaving the simulation step itself unchanged. The “at stop” bus-line text is only a fallback phrase and does not prove that a bus is physically at a stop.

Level 5 filenames identify S1–S4 as low, normal, peak, and oversaturated traffic inputs, respectively; richer scenario narratives are not established by the dashboard implementation. The tracker exposes no dedicated flag distinguishing explicit walking observations from residual-derived walking, so the UI cannot accurately annotate each value’s provenance using current snapshot fields alone. Level 4 `Min Layover` is the minimum completed actual terminal layover, not a separately calculated recovery-time metric.

## B. Nine Questions

### 1. What are the exact meanings of the two Level 1–3 queue values?

- **Question:** What does the dashboard sum into its waiting-passenger count?
- **Confirmed implementation behavior:** `QueueTrackInterpolator` reads `outbound_queue_count` and `inbound_queue_count` from each time/stop queue record. Each is the number of waiting passengers in that stop’s FIFO queue for the named travel direction. `BusStop.snapshot()` derives these as the lengths of its outbound and inbound queues and also emits their sum as `total_queue_count`. The dashboard sums the two direction counts across all stops in the most recent queue frame at or before the displayed simulation time. They are not different passenger states or classes.
- **Source files and functions:** `visualization/urban_model.py`, `QueueTrackInterpolator.__init__()` and `.queues_at()`; `platform_shell/live_dashboard.py`, `UnifiedLiveDashboard.update_from_urban_app()`; `simulation/bus_stop.py`, `BusStop.snapshot()`.
- **Recommended user-facing wording, if supported:** `Passengers waiting at stops` is supported. If direction is useful and space permits: `Waiting passengers — outbound / inbound` per stop. Do not imply a more detailed queue type.
- **Confidence:** Confirmed.

### 2. What unit and scope define the lane-mode capacity value?

- **Question:** What does `cap N` measure?
- **Confirmed implementation behavior:** The UI metadata takes the first route segment’s `outbound_capacity`, rounded to an integer. The value is passed to the BPR travel-time calculation as segment capacity, with direction-specific `outbound_capacity` or `inbound_capacity`. The illustrative assumption documentation specifies capacity in `vehicles/hour/direction`; baseline values are 800 and S2 raises segment capacities to 1,000 per direction. The UI displays one outbound segment’s capacity beside lane mode; it does not display a network-wide capacity or a separate bus-lane capacity. The assumptions say no unit conversion is applied in the BPR formula and characterize inputs as illustrative.
- **Source files and functions:** `visualization/urban_app.py`, `_update_metrics_summary()`; `visualization/urban_model.py`, `load_scenario_defaults()` and `build_urban_simulation_inputs()`; `simulation/engine.py`, `_bus_departure()`; `data/assumption_profile/ASSUMPTIONS.md`; `data/assumption_profile/route_data.json` and `scenario_parameters.json`.
- **Recommended user-facing wording, if supported:** `Segment capacity: N vehicles/hour/direction (illustrative)`; lane mode can be a separate field. Avoid implying that N is dedicated bus-lane capacity.
- **Confidence:** Confirmed for the active illustrative assumption profile. It is not evidence of field-measured real-world capacity.

### 3. Are boarding/alighting parameters per passenger, and what does `E-Pay` mean?

- **Question:** Do the dwell inputs measure per-passenger time, and does the model simulate electronic payment?
- **Confirmed implementation behavior:** Configuration keys are `boarding_time_per_passenger_s` and `alighting_time_per_passenger_s`. Validation converts their seconds values to minutes at the runtime model boundary. `dwell_time()` multiplies boarding count by boarding time and alighting count by alighting time, applies its door-count treatment, and includes base dwell. The illustrative assumptions give baseline values of 3 s/boarding passenger and 2 s/alighting passenger; scenario S4 uses 2 s and 1.5 s as an illustrative dwell-time proxy. Assumptions explicitly state that payment transactions are not simulated. `E-Pay` is the abbreviation of the scenario name “Electronic Payment,” not a modeled transaction or payment-method KPI.
- **Source files and functions:** `visualization/urban_app.py`, `_update_metrics_summary()`; `visualization/urban_model.py`, `build_urban_simulation_inputs()`; `models/__init__.py`, `validate_runtime_config()`; `models/dwell_time.py`, `dwell_time()`; `simulation/engine.py`, `_dwell_duration()`; `data/assumption_profile/ASSUMPTIONS.md`, scenario assumptions.
- **Recommended user-facing wording, if supported:** For parameters: `Boarding time per passenger (s)` and `Alighting time per passenger (s)`. For S4: `Electronic-payment dwell-time proxy` with a note that payment transactions are not modeled. Avoid `E-Pay` as a metric name.
- **Confidence:** Confirmed.

### 4. What verified plain-language names describe Level 5 scenarios S1–S4?

- **Question:** What can be safely called the Level 5 scenarios?
- **Confirmed implementation behavior:** The worker maps IDs directly to route input filenames: `S1` → `routes_S1_low.rou.xml`, `S2` → `routes_S2_normal.rou.xml`, `S3` → `routes_S3_peak.rou.xml`, and `S4` → `routes_S4_oversat.rou.xml`. The Level 5 combo presents the IDs only. These file names support low, normal, peak, and oversaturated traffic-input descriptors. No inspected Level 5 dashboard definition supplies longer official names, numeric demand bands, or explanatory narratives. Do not import the different Levels 1–3 scenario names that reuse S1–S4 IDs.
- **Source files and functions:** `sumo_live_worker.py`, `SCENARIO_FILES` and `build_sumo_command()`; `platform_shell/level5_adapter.py`, `_build_dashboard()` passes `scenario_keys`; `smart_district_2d_viewer.py` stores and forwards the selected scenario. Referenced route files are under `smart_district_sumo/v5_adaptive_signals/v5_visual_preview/inputs/`.
- **Recommended user-facing wording, if supported:** `S1 — Low traffic input`, `S2 — Normal traffic input`, `S3 — Peak traffic input`, `S4 — Oversaturated traffic input`. These are conservative labels supported by input filenames, not verified demand definitions or official scenario narratives. Keep the S-ID. A stronger description needs source scenario documentation and validation of the trip inputs.
- **Confidence:** Partially Confirmed.

### 5. Does Level 5 `Speed` affect wall-clock pacing or simulation stepping?

- **Question:** Does changing the speed control alter SUMO’s simulation step size?
- **Confirmed implementation behavior:** The combo supplies a label mapped by `SPEED_STEP_DELAYS_S` to a real-time delay (for example 1x → 0.25 s, 2x → 0.12 s, Max → 0). The UI calls `controller.set_speed_label()`, which updates `_step_delay_s`. The worker performs its simulation-step operation, publishes the snapshot, then waits for that delay before continuing. No speed-label-dependent SUMO step-length or simulation-time increment is set in this path. Thus the control changes the wall-clock interval between simulation steps, not the simulation step size.
- **Source files and functions:** `smart_district_2d_viewer.py`, `_on_speed_changed()`; `sumo_live_worker.py`, `SPEED_STEP_DELAYS_S`, `SumoLiveController.set_speed_label()`, `SumoLiveController._worker_main()` and its `on_step()` callback; `on_step` is passed to `run_supervised_sumo()`.
- **Recommended user-facing wording, if supported:** `Simulation pacing` or `Run speed` with a short help note: `Controls the delay between simulation steps; does not change simulated step size.` “Playback speed” would be inaccurate because the simulation itself is advancing, not merely replaying a recorded animation.
- **Confidence:** Confirmed.

### 6. What exact condition produces `0 (at stop) · —`?

- **Question:** What underlying state does this bus-line fallback describe?
- **Confirmed implementation behavior:** For each B1/B2/B3 line, the adapter first uses a positive count parsed from the viewer line variable; if there is no count and the viewer is idle with no snapshot, it displays `Idle · N sched`; otherwise, if the simulation time is before the first parsed schedule departure, it displays `0 · next Ns`. All remaining cases take the fallback `0 (at stop) · —`. Therefore the fallback occurs when the live count is zero, the view is not idle, and it is not before the first scheduled departure (including time/schedule values that prevent the preceding condition from matching). This branch does not query bus stop location and does not prove a vehicle is at a stop. The `—` is the absent line speed.
- **Source files and functions:** `platform_shell/level5_adapter.py`, `_load_bus_schedule()` and `_bind_level5_dashboard_traces()` inner `_sync()`; `smart_district_2d_viewer.py`, `stat_b1_var`/`stat_b2_var`/`stat_b3_var` updates.
- **Recommended user-facing wording, if supported:** No replacement claiming a stop location is supported. Use a neutral fallback such as `No active buses · speed unavailable` only if product owners accept that it omits the code’s intended “at stop” interpretation; otherwise mark the line status unresolved until the underlying viewer string’s semantics are traced.
- **Confidence:** Partially Confirmed.

### 7. How should residual-derived walking passenger counts be disclosed?

- **Question:** Can a displayed walking count be identified as explicit versus residual-derived?
- **Confirmed implementation behavior:** Tracker uses `len(explicit_walking_ids)` when that observation is present. Otherwise, when active, waiting, and onboard totals are all available, it sets walking to `active - waiting - onboard` if the residual is nonnegative. A negative residual flags inconsistency and leaves walking unavailable. If required inputs are missing and no explicit walking IDs are present, walking is unavailable and a data-quality note is added. The immutable snapshot exposes `walking_pax` and `data_quality_notes`, but not a dedicated provenance enum/boolean indicating which derivation produced the number. For an explicit walking observation, the tracker does not add a provenance note that identifies this source; for unavailable or inconsistent residuals it does add a data-quality note. The adapter currently displays only the integer or em dash.
- **Source files and functions:** `sumo_passenger_tracker.py`, `LivePassengerSnapshot`, `PassengerTracker.update()` walking-count and notes logic; `platform_shell/level5_adapter.py`, `_sync_passenger_panel()`.
- **Recommended user-facing wording, if supported:** Generic definition `Walking passengers (observed or estimated)` is accurate for the metric overall. The current data model does not support a per-snapshot label such as `estimated` versus `observed`; that distinction must not be asserted for an individual value without exposing provenance.
- **Confidence:** Confirmed for calculation and lack of provenance field; per-value disclosure is unresolved without implementation changes.

### 8. What allows the passenger reconciliation flag to become true?

- **Question:** Which categories/channels must be available and consistent?
- **Confirmed implementation behavior:** A current snapshot can reconcile only if current-step departure and arrival observations are non-null, cumulative departure and arrival totals have both been observed, walking/waiting/onboard totals are non-null, and no inconsistency that sets the tracker inconsistency flag was recorded. It then checks:

  `walking + waiting + onboard + completed + failed/removed == departed`

  The tracker sets the flag true only when this equality holds. Missing departure or arrival channels, absent cumulative observations, unavailable walking/waiting/onboard, out-of-order timestamps, conflicting terminal events, negative residual walking, and other detected inconsistencies keep it false or produce an incomplete note. A zero count is valid if the corresponding required channel is present; missing required data is not treated as zero. Important limit: `failed_removed_events` is not required to be non-null by `current_channels_complete`; `failed_total` is the tracker accumulated failed/removed ID set and participates in the equality even if a particular step has no failure-event channel. Duplicate departure/arrival notes do not themselves set the inconsistency flag in their current branches. This is a passenger-accounting conservation check, not validation of SUMO realism or the correctness of the observation source.
- **Source files and functions:** `sumo_passenger_tracker.py`, `PassengerTracker.update()` terminal-conflict detection, walking residual, `current_channels_complete`, and conservation check; `platform_shell/level5_adapter.py`, `_sync_passenger_panel()` maps boolean to `Reconciled`/`Incomplete`/`Data Error`.
- **Recommended user-facing wording, if supported:** `Passenger counts reconciled` with help text: `Departed passengers equal walking + waiting + onboard + completed + failed/removed for available tracked records.` Avoid implying scientific validation.
- **Confidence:** Confirmed.

### 9. Does Level 4 `Min Layover` mean completed terminal layover?

- **Question:** Is this a separate recovery-time measure?
- **Confirmed implementation behavior:** Each trip record’s `actual_layover_min` is computed as `next_dep - term_arr` when the next departure is within the horizon; otherwise it is `None`. `summary_metrics(time_min)` includes only non-null layovers whose terminal arrival plus layover is at or before the current time, then reports their minimum as `min_layover_min`. The UI formats that value as `Min Layover …m`. This is the minimum completed actual terminal layover in minutes. The code separately has a configured `MIN_LAYOVER_MIN`, but the displayed metric uses recorded actual layover values, not a separately named recovery-time calculation.
- **Source files and functions:** `visualization/level4_network.py`, trip-record generation in `Level4NetworkSimulation` and `summary_metrics()`; `visualization/urban_app.py`, `_update_metrics_summary()`; `visualization/level4_export.py` exposes the same field.
- **Recommended user-facing wording, if supported:** `Minimum completed terminal layover (min)`.
- **Confidence:** Confirmed.

## C. Approved Terminology Additions

These definitions are directly supported by the implementation and may safely inform a later naming decision:

- Outbound/inbound queue values are counts of waiting passengers at stops by travel direction; dashboard total sums both directions across stops.
- The displayed corridor capacity is the first segment’s configured directional capacity, in the illustrative profile documented as vehicles/hour/direction.
- Boarding/alighting values are seconds per passenger used as dwell-time proxies; S4 is named Electronic Payment, but payment transactions are not simulated.
- Level 5 file-based scenario descriptors: low, normal, peak, and oversaturated traffic inputs for S1–S4; no richer official narrative was established.
- Level 5 speed setting controls wall-clock delay between simulation steps, not SUMO step size.
- Tracker walking count is explicit when walking person IDs are observed, otherwise can be a residual estimate; current snapshot lacks a per-value provenance field.
- Reconciliation is the equality of walking + waiting + onboard + completed + failed/removed to departed, under complete required observations and no detected inconsistencies.
- Level 4 minimum layover is the minimum of completed actual terminal layover durations, in minutes.

## D. Remaining Unresolved Items

1. Level 5 bus-line fallback wording `0 (at stop) · —` does not correspond to a verified stop-location query; the intended physical state behind “at stop” remains unresolved. The exact adapter branch is documented above.
2. Level 5 walking-passenger value cannot currently be marked per snapshot as explicit or residual-derived because provenance is not exposed in `LivePassengerSnapshot`.
3. Level 5 S1–S4 file names provide only conservative traffic-input descriptors. Demand bands, counts/rates, and fuller user-facing scenario narratives remain unverified by dashboard source and should be checked against approved scenario documentation before adoption.

## E. Integrity Report

- Only the requested report file was created: `docs/P2_5_4_TERMINOLOGY_RESOLUTION.md`.
- No source or UI files were modified.
- No database, run record, or simulation output was modified.
- No SUMO/TraCI process was launched.
- The canonical repository was not accessed or modified.
