# P2.5.29 — Continuous Passenger Demand Implementation Report

> **Restoration notice (added during P2.6.1-W, 2026-12-15):** the original text of this
> report was accidentally overwritten when the P2.6.1-W report draft was first written
> to this path. The content below is a reconstruction from verified project records
> (implementation files, tests, and the P2.5.30 live-acceptance report
> `docs/P2_5_30_LIVE_PASSENGER_DEMAND_ACCEPTANCE_REPORT.md`, which independently
> re-verified this implementation on a real SUMO run). It is **not** a verbatim
> recovery of the original report. The authoritative P2.6.1-W report is
> `docs/P2_6_1_W_PASSENGER_SERVICE_ANALYTICS_IMPLEMENTATION_REPORT.md`.

## What was implemented (verified facts)

- Explicit `<person>` Poisson generation in `smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_passenger_demand.py` (`ContinuousDemandConfig`, `generate_continuous_passenger_route_xml`), implementing the hardened conservative per-stop cutoff specification (P2.5.28B/D, audited in P2.5.28C): per-line rates with per-line RNG streams, per-stop cutoffs `t_safe(s,L) = t_ff^last(s,L) − (W+M)`, W=M=60 s, κ_low=1.0 for cutoffs.
- Viewer wiring for the continuous-demand controls in `smart_district_2d_viewer.py` and adapter controls/persistence in `platform_shell/level5_adapter.py`.
- Tests: `tests/test_level5_continuous_demand.py` (8 tests). Full suite at implementation: **254 passed ×2**. No SUMO launch during implementation (unit-level verification only).
- Live behaviour was subsequently proven in P2.5.30 (PASS WITH FINDINGS): a real SUMO run generated 55 passengers, all completed (`failed=0`), with byte-identical regeneration for the same seed/config — see that report for the run-level evidence. No code, demand parameters, routes, stops, signals, geometry, tracker, or baselines were changed by P2.5.30.

**Status (historical): IMPLEMENTATION PASS** at P2.5.29; live acceptance followed in P2.5.30.
