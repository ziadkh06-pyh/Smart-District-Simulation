# Team Project Contribution Matrix (Retrospective)

> Maps each member's work package to subsystems, implemented features, key files, and
> integration points. `●` = owns · `◐` = contributes/collaborates · `○` = consumes.
> This is a responsibility allocation for the completed implementation, not an authorship log.

## Matrix: Members × Subsystems

| Member | S01 SimPy Engine | S02 L4 Deterministic | S03 Networks/Profiles | S04 Signals | S05 Vehicles/Demand | S06 Passengers | S07 Rendering | S08 UI/Shell | S09 Dashboard/Analytics | S10 Data/Store | S11 QA |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 Engines & Modeling | ● | ● | ◐ | ◐ | ○ | ◐ | ○ | | ○ | ○ | ◐ |
| 2 Network & Infrastructure | ○ | ◐ | ● | ○ | | | ◐ | | | ○ | ◐ |
| 3 Traffic Control | ◐ | ◐ | ○ | ● | ○ | | ○ | ○ | ○ | | ◐ |
| 4 Vehicles & Traffic Demand | ○ | | ○ | ◐ | ● | ◐ | ○ | ○ | ○ | ◐ | ◐ |
| 5 Bus & Passenger Mgmt | ◐ | ○ | | | ◐ | ● | ○ | ○ | ◐ | ○ | ◐ |
| 6 Visualization & Rendering | ○ | ○ | ◐ | ○ | ○ | ○ | ● | ◐ | ○ | | ◐ |
| 7 UI & Application Layer | | | | ○ | ○ | ○ | ◐ | ● | ◐ | ○ | ◐ |
| 8 Dashboard & Analytics | ○ | ○ | | ○ | ○ | ◐ | ○ | ◐ | ● | ◐ | ◐ |
| 9 Data & Integration | ○ | ○ | ○ | ○ | ○ | ○ | ○ | ◐ | ◐ | ● | ◐ |
| 10 Testing & QA | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ◐ | ● |

## Implemented features per member (verified) and key files

| Member | Implemented features (verified in current tree) | Key files | Integration points |
|---|---|---|---|
| 1 | Heap+SimPy DES (priorities 0–8); FIFO queues; BPR+signal travel; phase mode; 180-min TASK-1 validation; L4 analytic schedule/poses; 17 KPIs | `simulation/*`, `models/*`, `analysis/*`, `visualization/level4_network.py` | `SimulationOutput` → 6/8/9; L4 `summary_metrics` → 6/8 |
| 2 | Assumption-profile datasets; L4 12-stop/3-route geometry; SUMO parser; 3 SHA-256-pinned profiles; clearance-checked decorative env | `data/assumption_profile/`, `sumo_network_parser.py`, `network_profiles.py`, `sumo_urban_env.py` | Geometry → 1/3/6; hashes → 10 gate |
| 3 | Webster + phase delays; L4 120 s plan with next-green waits; J14/J2/J5-J10 TraCI supervisors; per-run detector generation | `models/signals.py`, `urban_model.py` evaluators, `v5_b0_hardening/`, `v5_b1_2_j2_prototype/`, `v5_full_validation/` | Step order in worker loop (4); states → 6/7 |
| 4 | Batch S0–S5 runner; TraCI loop (step/speed/pause/stop); cumulative counters; instantaneous speed/wait; fail-closed snapshots; verified cleanup | `scenarios/runner.py`, `sumo_live_worker.py`, `v5_b1_pilot/sumo_traci_runner.py` | `LiveSimulationSnapshot` → 5/6/7/8/9 |
| 5 | Seeded Poisson generation; capacity boarding; continuous demand + `t_safe` cutoffs (library; live UI disables — open item); tracker reconciliation; personinfo parser; per-stop wait joins | `passenger_generator.py`, `sumo_passenger_demand.py`, `sumo_passenger_tracker.py` | Observation channels ← 4; summaries → 8/9 |
| 6 | V1 interpolation playback; visual-only car controllers; L5 static cache + dynamic group reuse; camera preview transforms; state-based LOD; interaction-deferred dynamic redraws | `urban_renderer.py`, `urban_model.py`, `sumo_network_renderer.py` | Snapshot/pose contracts ← 1/4; chrome ← 7 |
| 7 | Single-root shell/navigation; Home + Simulation Center; embedded viewer chrome; demand controls; Live Monitor; post-stop preservation & close-suppression | `shell.py`, `pages.py` (shell part), `live_dashboard.py`, `design_system.py`, `level5_adapter.py` (chrome) | Finish callbacks → 8; store reads ← 9 |
| 8 | Classification (genuine-L4 rule); KPI catalogues; artefact-derived L5 analytics; journey breakdown/charts/findings; JSON/CSV exports; Technical Details segregation | `run_results.py`, Results section of `pages.py`, `analytics_viz/` (library), `integration/` (legacy) | View dict → 7; exports ← 9 records |
| 9 | SQLite JSON-blob store (v1, immutable terminals, orphan recovery); L1–L4 & L5 finish observers/merges; canonical launcher; env-var test isolation | `run_store.py`, `contracts.py`, `urban_run_persistence.py`, `level5_adapter.py` finish path, root launchers | Records → 8; artefacts via `run_directory` → 8 |
| 10 | 23-file hermetic main suite; 28-test viewer suite; supervisor hardening suites; P2.4.1 harness; hash governance; ~50-report evidence chain in `docs/` | `tests/`, `test_v5_2d_viewer.py`, `validate_p2_4_1.py`, `*_SHA256_MANIFEST.csv` | Acceptance gate for all members |

## Integration contracts (who consumes what)

| Contract | Producer → Consumers | Stability rule |
|---|---|---|
| `SimulationOutput` (7 keys) | 1 → 6, 8, 9 | Additive only |
| `available_metrics["passenger_service"]` (L1–L3, forward-only) | 1 via 9 → 8 | Old records render Unavailable sections |
| `LiveSimulationSnapshot` (+ passenger snapshot) | 4 → 6, 7, 5, 9 | Additive dataclass fields only |
| `PassengerStepObservation` (`None` = unavailable) | 4 → 5 | Never fabricate a 0 channel |
| `metadata.passenger_summary` | 4/5 via 9 → 8 | Frozen dataclass is the shape |
| `RunRecord` / SQLite `record_json` | 9 → 7, 8, exports | Schema-versioned; terminal immutable |
| `build_run_view` dict + group card keys/order | 8 → 7, CSV export | Key/order changes are breaking |
| Finish callback `(run_id, status)` | 1/4/9 producers → 7 shell | Never fired on workspace close |
| Network profile SHA-256 pins | 2 → 3, 6, 10 | Change ⇒ baseline re-verification |
| Renderer item-id stability | 6 → 10 tests | LOD by state, not recreation |

## Known incompleteness inside otherwise-delivered packages (stated honestly)

- **Member 5/7:** passenger-default contract inconsistency (viewer always-on vs adapter parameter/test) — currently 1 failing main-suite expectation.
- **Member 5:** live demand cutoffs disabled (`respect_service_cutoffs=False` at both entry points) though the library implements them.
- **Member 8/7:** Comparison & Reports pages are placeholders; export lives inside Results.
- **Member 2:** pending canonical `data/*.json` placeholders coexist with the live illustrative profile.
- **Member 6/10:** one stale dynamic visual-signature hash in the viewer suite (27/28 passing); two viewer tests launch real SUMO and are not hermetic.
- **Member 3:** J5/J10 "Adaptive" label can mask internal fixed fallback; J2 missing from fallback TLS list.
