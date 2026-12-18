# Project Technical Debt — Unified Urban Simulation

Audit date 2026-12-15. Ordered by (severity × blast radius). "Cost" = relative effort to retire (S ≤½ day, M ≤1 week, L = project). None of this debt was incurred by this audit; no code was changed.

## Debt register

| ID | Debt | Evidence | Impact | Cost |
|---|---|---|---|---|
| TD-01 | **Duplicate simulation-visualisation stacks (V1/V2) and duplicate interpolators** | `visualization/urban_model.py` vs `v2_model.py` both define `BusTrackInterpolator` etc.; `top_down_v2.py` parallel app | Every bugfix must be made twice or diverges; V2 tests depend on a generated fixture from a foreign path | L |
| TD-02 | **8 root entry points, no canonical documented launch** | `run_*.py` ×6, `road_simulator_app.py`, `run_project.ps1`→legacy; no root README | Graders/users pick wrong app; support confusion | S |
| TD-03 | **`sys.path` mutation as module system** | `sumo_live_worker.py:29-37`, viewer/renderer inserts; bare imports (`import network_profiles`) | Import collisions, order dependence, breaks packaging/IDE resolution; viewer↔platform circular-ish dependency (`smart_district_2d_viewer.py:32-36`) | M |
| TD-04 | **Hardcoded SUMO install paths** | `C:\Program Files\SUMO` in worker + runner (`SUMO_BIN`, tools, PATH) | Level 5 dead on any other machine layout; UI still claims "INTEGRATED" | S |
| TD-05 | **UI restyling by widget introspection** | `workspace_theme.py` colour-matching + `pack_slaves()` indices; `level5_adapter.py` assumes viewer child order | Silent breakage when legacy `_build_ui` changes; hides metrics strip (active bug F-05) | M |
| TD-06 | **Dead production code preserved by tests** | `level5_adapter._format_top_stops/_format_bus_occupancy/_aggregate_onboard_by_line/_load_bus_line_mapping` — zero production callers, multiple test assertions | False confidence; resurrection risk (stop/bus lists returning to UI against requirement) | S |
| TD-07 | **Placeholder pages in primary navigation** | Analytics/Comparison/Reports (`pages.py:742-953`) vs real but unconnected libraries | Perceived incompleteness; nav promises unmet | M |
| TD-08 | **Non-hermetic + isolation-fragile tests** | V2 fixture `outputs/interactive_runs/run_033/...` absent; `sys.modules` assertions fail in-process; 3 stale string assertions | Suite red ⇒ launcher abort (F-01); developers learn to ignore failures | S |
| TD-09 | **Per-mount `RunStore()` construction + orphan-recovery side effects** | `pages.py:647`, `level5_adapter.py:191`, `workspace_theme.py:204`; recovery keyed only on own-PID skip (`run_store.py:280`) | Repeated scans; multi-instance interference; mount-time records for discarded runs (F-11) | S |
| TD-10 | **Level 4 mount executes discarded SimPy run** | `pages.py:648-652` runs engine for every level incl. `x_junction` | Wasted work, misleading persisted record, slower mount | S |
| TD-11 | **Playback has no finished state (loops)** | `urban_app.py:959-965` wraps to 0 at horizon for L1–4 | Dashboard FINISHED unreachable; Level 4 completion semantics accidental | S |
| TD-12 | **Fabricated Level 4 occupancy in model layer** | `level4_network.py:473` `28 if in_transit else 16` | Model returns fake data to any consumer; UI badges it | S |
| TD-13 | **Suspect TraCI stage-index API use, encoded in mocks** | `sumo_live_worker.py:455` `getStage(pid, 0)`; mock asserts index 0 | Pedestrian layer may misclassify after boarding (unverified live) | S (+1 live run) |
| TD-14 | **Bus line identity by ID prefix in display path** | `sumo_live_worker.py:416` `vid[:2]`; route-based mapper exists but unused | Renamed vehicles silently mis-group | S |
| TD-15 | **Unverified-status label emitted as fact** | `level5_adapter.py:914` `"0 (at stop)"` with admitting comment | Dashboard can state a vehicle state nobody measured | S |
| TD-16 | **Run-directory naming collision window** | Second-resolution timestamp in `sumo_live_worker.py:681-682` (+ viewer twin) | Same-second identical launches overwrite/mix outputs | S |
| TD-17 | **Schema v1 with reject-newer, no migration path; blob JSON records** | `run_store.py:101-125` | Future schema change bricks existing DBs; querying forced through Python JSON | M |
| TD-18 | **Dependency/version coupling undocumented** | `requirements.txt` omits SUMO/TraCI entirely; personinfo parser written for SUMO 1.29.0 semantics | Fresh-machine setup fails at Level 5 with no guidance | S |
| TD-19 | **Stale documentation layer** | `TASK_1_STATUS.md` self-contradictory; P2.5.x reports dated (decorative pedestrians since removed); V1/V2 guides describe legacy apps; registry module string wrong | Readers (incl. graders) misled about current behaviour | S |
| TD-20 | **Prototype sprawl under `smart_district_sumo/`** | `v5_b0_hardening`, `v5_b1_2_j2_prototype`, `v5_full_validation`, `v5_r14_scurve_j2_variant` scripts/tests beside production viewer; `run_outputs/` artefacts committed in tree | Navigation burden; accidental execution of validation scripts that launch SUMO | M |
| TD-21 | **Temp/scratch files in tree** | `visualization/tempCodeRunnerFile.py`, multiple `*.csv` manifests at root | Noise; unclear authority | S |
| TD-22 | **No coverage measurement in routine runs** | No pytest-cov config; 224 test funcs but 9 red | Blind spots unknown (mitigated by this audit's manual mapping) | S |

## What is *not* debt (keep)

- SimPy engine boundary discipline (validation, determinism, snapshot contracts) — `simulation/engine.py`, `models/`.
- `PassengerTracker` None-vs-zero and no-double-count design.
- `RunStore` transaction/immutability pattern (extend, don't replace).
- Supervised SUMO runner cleanup escalation.
- Unified-shell lifecycle seams (`on_show/on_hide`, async Level 5 shutdown registry).
- Honest placeholder labelling and unavailable-as-`—` rendering conventions.

## Suggested retirement order

1. TD-12 + TD-15 + TD-10 + TD-11 (small, credibility-critical display truthfulness).
2. TD-08 + TD-02 + TD-04 (first-run experience: green hermetic suite, one launcher, SUMO discovery).
3. TD-13 live verification, then TD-14.
4. TD-05/TD-07: either wire results/analytics pages properly or demote placeholders from primary nav.
5. TD-01/TD-03/TD-20: consolidate stacks and imports behind the unified entry point; archive prototypes.
6. TD-06/TD-16/TD-19/TD-21/TD-22 hygiene; TD-17 before schema v2 is ever needed.
