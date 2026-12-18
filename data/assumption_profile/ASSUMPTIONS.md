# Illustrative Runtime Assumptions

This profile is a runnable, synthetic example for validating TASK-1 and TASK-2. It is not an approved real-world operating plan. The canonical `data/baseline_config.json`, `data/route_data.json`, and `data/scenario_parameters.json` remain unchanged so their pending approval markers continue to reflect the project specification.

## Baseline assumptions

- Corridor: 20 stops (`ST01`–`ST20`) and 19 equal-length segments across the required 10 km route. Intermediate stop `name` fields are optional presentation metadata, while operational `stop_id`, `stop_index`, route order, and segment distances are mandatory.
- Traffic: each segment uses an illustrative volume of 320 `vehicles/hour/direction` and capacity of 800 `vehicles/hour/direction` in each direction (no unit conversion in the BPR formula).
- Signals: four signals are placed at segment indices 3, 7, 11, and 15. Each uses a 1.5 minute cycle, 0.50 green ratio, and 0.45 saturation ratio.
- Demand: Poisson arrivals at 0.12 passengers per minute at each terminal, traveling to the opposite terminal, with `demand.terminal_boarding_policy` set to `"at_departure"`. Passenger abandonment is unsupported/disabled.
- Fleet and operations: retained the existing six-bus, 80-seat, 30 km/h, 10-minute layover baseline and the synthetic test schedule `[0, 10, 20, 0, 10, 20]` with buses starting at the two terminals.
- Dwell: canonical JSON uses the intentional `_s` suffix (`base_dwell_s`, `boarding_time_per_passenger_s`, `alighting_time_per_passenger_s`); `validate_runtime_config` converts `_s` to `_min` at the model API boundary. Retained 25 s base dwell, 3 s per boarding passenger, 2 s per alighting passenger, and 2 doors.
- Reproducibility and horizon: retained seed 142, 180-minute duration, 0.5-minute sampling, and 10-repeat metadata.

## Scenario assumptions

- Wrapper contract: canonical wrapped format (`{"apply_order_for_s5": ["S1", "S2", "S3", "S4"], "scenarios": {...}}`) or legacy direct format (`{"S1": {...}, ...}`); mixed or ambiguous wrappers are rejected.
- S1 Signal Priority: increase each signal green ratio to 0.65.
- S2 Dedicated Bus Lane: increase segment capacity in both directions from 800 to 1,000 `vehicles/hour/direction`; volumes and geometry remain unchanged.
- S3 Increased Bus Fleet: use eight buses, four initially at each terminal, with departures at 0, 5, 10, and 15 minutes from each end.
- S4 Electronic Payment: use `boarding_time_per_passenger_s: 2` and `alighting_time_per_passenger_s: 1.5` as an illustrative dwell-time proxy. The model does not simulate payment transactions.
- S5: compose `S1 -> S2 -> S3 -> S4` in fixed order with `conflict_resolution_rule` set to `"deduplicate_identical_reject_conflicting"` (identical overrides are deduplicated; conflicting overrides raise `ValueError`).

All assumed values should be replaced with approved survey, dispatch, operator, and policy data before interpreting results as forecasts or operational recommendations.
