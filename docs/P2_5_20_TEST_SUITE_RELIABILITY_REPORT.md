# P2.5.20 — Test Suite Reliability Remediation Report

**Status: PASS** — all three evidence-backed corrections from `docs/P2_5_19_TEST_FAILURE_DIAGNOSIS_REPORT.md` implemented in test files only; full suite **241 passed, 0 failed** on two consecutive complete runs (baseline was 233 passed / 8 failed).

## 1. Exact test files changed (application source untouched)

| File | Correction |
|---|---|
| `tests/test_visualization_v2.py` | F1–F4 hermetic fixture (below) |
| `tests/test_platform_shell.py` | F5/F6 subprocess import-graph checks; F7 stale corridor-label assertion; plus one same-class masked assertion found in the same test (below) |
| `tests/test_urban_visualization.py` | F8 stale metrics-string assertion (one line) |

No application source files were modified in this task (no edits to `platform_shell/`, `visualization/`, `simulation/`, `models/`, `analysis/`, or the Level 5 viewer/worker). No application labels were altered to satisfy tests.

## 2. Exact corrections

**F1–F4 — hermetic V2 fixture.** Removed `SAMPLE_OUTPUT_PATH` (the missing manual-run artefact `outputs/interactive_runs/run_033/simulation_output.json`; verified the path still does not exist and was not created). Added a function-scoped pytest fixture `v2_sample_output_path(tmp_path)` that generates a real `SimulationOutput` in-test via `build_urban_simulation_inputs("S0", use_phase_signals=True)` + `simulation.engine.run_simulation` and writes it only under `tmp_path`. Verified before wiring it in that the generated output genuinely contains both-direction signal-delay traversals (25 outbound / 43 inbound with delay > 0.05 min) and 442 non-terminal dwelling snapshots, so the existing assertions (exact signal midpoint hold/resume, dwelling stop preservation, no-teleport interpolation over 721 steps, decorative-car spacing) test the same behaviours as before — against real generated data, not a canned manual run. The four affected tests became plain pytest functions taking the fixture (names preserved); the other three tests in the file are unchanged unittest methods.

**F5–F6 — subprocess import-graph checks.** Replaced the in-process `assertNotIn("simulation.engine", sys.modules)` / `sumo_live_worker` assertions in both shell tests with `_assert_shell_import_graph_clean_in_subprocess(self)`: a fresh `sys.executable -c` child (cwd = project root) constructs `SmartDistrictPlatform`, selects every level on Home, navigates all five pages, opens the Level 5 details page, navigates home, and asserts neither `simulation.engine` nor `sumo_live_worker` was imported, printing `IMPORT-GRAPH-OK`. Assertion intent is preserved (superset of the original steps), now immune to full-suite collection pollution from `test_simulation_engine.py:14` / `test_urban_visualization.py:11`. (One iteration note: the first child script double-destroyed the Tk root — `platform.close()` already destroys it — producing a TclError; fixed by removing the redundant destroy, after which the pair passes.)

**Masked same-class assertion found during validation (F7 follow-on).** Fixing F7 allowed `test_z_levels_one_to_four…` to progress past its old line-286 failure to a second in-process `assertNotIn("sumo_live_worker", sys.modules)` at (now) line 381, previously unreachable in suite runs. This is the identical collection-pollution defect, so it received the identical treatment: `_assert_level14_mounts_do_not_import_sumo_worker_in_subprocess(self)` mounts Levels 1–4 in a fresh child whose script sets `SMART_DISTRICT_RUN_STORE_PATH` to a temp-dir SQLite **before** any mount (run persistence stays isolated from the production store), then asserts neither `sumo_live_worker` nor `smart_district_2d_viewer` was imported. No assertion was weakened — the property is now checked in a clean import graph.

**F7 — stale corridor label.** `test_platform_shell.py`: `"Total Waiting Passengers"`/`"Total Onboard Passengers"` (Level 5 card titles) → `"Passengers Waiting at Stops"`/`"Passengers on Buses"` (the actual corridor dashboard tiles). The passenger-value assertions (`sim_time`, `active_buses`, `session.metrics` contents) are unchanged.

**F8 — stale metrics string.** `test_urban_visualization.py:1234`: `"[S2] Dedicated Bus Lane"` → `"Scenario S2 | Dedicated Bus Lane"`, matching `UrbanVisualizationApp._update_metrics_summary`'s format. All Level 4 isolation assertions in that test are unchanged and now actually reach/pass their final step.

## 3. Focused test results (executed)

| Group | Command scope | Result |
|---|---|---|
| F1–F4 (+3 sibling tests) | `pytest tests/test_visualization_v2.py -q` | **7 passed** |
| F5 + F6 | the two shell import tests, fresh process | **2 passed** |
| F7 + F8 | `test_z_levels_one_to_four…` + `test_level4_metrics_and_scenario_selector_isolation` | **2 passed** (F7 re-verified alone after the masked-assertion fix: **1 passed**) |

## 4. Full-suite results (both complete runs, exact)

| Run | Command | Result |
|---|---|---|
| 1 | `python -m pytest tests/ -q` | **241 passed in 15.18s** (exit 0) |
| 2 | `python -m pytest tests/ -q` | **241 passed in 15.24s** (exit 0) |

Target met: 241 passed / 0 failed, twice — no order-dependent failures observed. (An intermediate full run, before the masked line-381 fix, was 240 passed / 1 failed with exactly that masked assertion; investigated and fixed as described in §2 rather than weakened.)

## 5. Confirmations

- **No application source files changed** in this task: edits limited to the three test files in §1 plus this report.
- **Production database untouched by this task:** read-only count before/after test runs = **40 rows** both times; integrity `ok`. All tests ran with `tests/conftest.py`'s isolated tmp store, and the new subprocess children either perform no persistence (navigation checks) or set `SMART_DISTRICT_RUN_STORE_PATH` to a temp file before mounting (Level 1–4 mount check). No historical records were deleted or altered by this task.
- **SUMO/TraCI not launched:** no `sumo` process present after runs; no test launches SUMO (worker tests mock TraCI; the L5 embed test patches `Popen` to raise).
- **No persistent fixture/output files created:** generation happens solely under pytest `tmp_path`; `outputs/interactive_runs/` still does not exist (verified `Test-Path` False).
- Canonical repository untouched; work confined to `D:\unified_urban_simulation_ui_b`. No packages installed.

## 6. Final status

**PASS** — 241 passed / 0 failed on two consecutive full-suite runs (target achieved), corrections confined to test files/fixtures, production database untouched by this task, SUMO/TraCI never launched. No further remediation phase begun.
