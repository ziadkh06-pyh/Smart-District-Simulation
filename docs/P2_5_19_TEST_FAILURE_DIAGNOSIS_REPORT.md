# P2.5.19 — Full Test Suite Failure Diagnosis (Read-Only)

**Status: DIAGNOSIS COMPLETE WITH FINDINGS.** No source files, tests, fixtures, or databases were modified; SUMO/TraCI was not launched (no `sumo` process); no packages installed. The production DB row count was 40 before and after this session's test runs (read-only check; tests use the tmp-isolated store from `tests/conftest.py`).

**Baseline reproduced exactly:** `python -m pytest tests/ -q --tb=line` → **233 passed, 8 failed** (11.45 s this run). The previously reported classification (4 fixture / 2 isolation / 2 stale) was **verified independently for every failure** — but with refinements noted per failure below. **No failure is a genuine product defect.** Each “harmless” judgement below is backed by the cited evidence, with residual risks stated explicitly rather than waived.

## The eight failures at a glance

| # | Test (exact name) | Location | Classification | Alone (fresh process) | In full suite | Affects app behaviour? |
|---|---|---|---|---|---|---|
| F1 | `test_visualization_v2.TestVisualizationV2::test_traversal_exact_signal_wait_and_resume_for_both_directions` | `tests/test_visualization_v2.py:52` (fixture `:22`) | Missing generated fixture | FAIL (same) | FAIL | No — V2 legacy stack only |
| F2 | `…::test_station_dwelling_preserves_stop_id_and_position` | `:90` | Missing generated fixture | FAIL (same) | FAIL | No |
| F3 | `…::test_interpolation_no_teleportation_or_false_reversal` | `:104` | Missing generated fixture | FAIL (same) | FAIL | No |
| F4 | `…::test_signal_phase_formula_and_decorative_car_spacing` | `:136` | Missing generated fixture | FAIL (same) | FAIL | No |
| F5 | `test_platform_shell.PlatformShellTests::test_navigation_and_level_detail_do_not_import_or_start_engines` | `tests/test_platform_shell.py:75`, assert `:89` | Test-isolation / import-order | **PASS** | FAIL | No |
| F6 | `…::test_home_master_detail_selection_and_workspaces_are_honest` | `:100`, assert `:138` | Test-isolation / import-order | **PASS** | FAIL | No |
| F7 | `…::test_z_levels_one_to_four_mount_real_visualizations_and_cleanup_on_navigation` | `:172`, assert `:286` | Outdated assertion | FAIL (same) | FAIL | No |
| F8 | `test_urban_visualization.TestUrbanVisualization::test_level4_metrics_and_scenario_selector_isolation` | assert `tests/test_urban_visualization.py:1234` | Outdated assertion | FAIL (same) | FAIL | No |

Determinism: every failure reproduced identically on re-run (full suite twice this audit chain — P2.5.18 baseline and here — plus targeted re-runs below). No flakiness observed.

---

## F1–F4 — V2 tests: missing generated fixture (single shared root cause)

**Evidence.**
- All four fail at `pathlib.read_text` with `FileNotFoundError: …\outputs\interactive_runs\run_033\simulation_output.json` (`tests/test_visualization_v2.py:22`, `SAMPLE_OUTPUT_PATH`). Verified `Test-Path` = False; `outputs/interactive_runs/` does not exist in the working copy.
- Provenance: `run_033` is a numbered output directory written by the legacy interactive app (`road_simulator_app.py:28`, `OUTPUTS = ROOT / "outputs" / "interactive_runs"`) during a past manual session — a generated artefact, never committed as a fixture. The external absolute path in earlier tracebacks (`C:\Users\EL11_gazy\OneDrive\Desktop\modeling_project_viz_v2_fixed\…`) corroborates that the fixture was produced in a different tree/session.
- Running the whole file alone: **4 failed, 3 passed** — the 3 passing tests use the committed `data/assumption_profile/route_data.json`, proving the V2 test *code* and `v2_model` imports work; only the sample-output-dependent tests lack their input.
- The four tests exercise `visualization/v2_model.BusTrackInterpolator` (signal-wait traversal/resume, dwelling stop preservation, no-teleport interpolation, decorative-car spacing) — a duplicate of the V1 interpolator logic. Equivalent behaviours are covered passing in `test_urban_visualization.py` using engine-generated outputs, but that covers the V1 implementation, **not** the V2 duplicate.

**Classification:** missing generated test fixture (non-hermetic test). Not an environment issue (all deps present), not a product defect in the canonical path.

**Affects application behaviour?** No canonical-app impact: the unified platform and V1 app never read `run_033`. Residual risk is real but bounded: the legacy V2 stack (`top_down_v2.py`/`v2_model.py`) currently has **zero passing coverage** for its signal-216 wait/interpolation behaviours, so a V2 regression would be invisible. That is a coverage risk, not evidence of a current defect (the code paths may well work — they simply cannot be exercised without the fixture).

**Priority:** P1 for suite greenness (blocks `run_project.ps1`'s test gate; 4 of 8 failures), P3 for product risk (legacy stack).

**Minimal proposed fix (not implemented):** make the fixture hermetic in `tests/test_visualization_v2.py` — generate the sample `SimulationOutput` in a module/session fixture by running the real engine (`build_urban_simulation_inputs` + `run_simulation`, phase-signals on, into `tmp_path`), and point these tests at it; or commit a small canonical fixture under `tests/fixtures/`. Acceptance: the 4 tests pass in a fresh clone **and** contain a traversal with `signal_delay_min > 0.05` in both directions (asserted by the existing test body). Do not regenerate into `outputs/interactive_runs/run_033` — that perpetuates the non-hermetic pattern.

**Dependency:** F1–F4 are one root cause; one fixture fix resolves all four. Independent of F5–F8.

## F5–F6 — Shell import assertions: collection-time pollution (test isolation)

**Evidence.**
- Both assert `self.assertNotIn("simulation.engine", sys.modules)` (F6 `:138`, F5 `:89`) after constructing/navigating the platform shell, intending to prove the shell/home/detail views don't import simulation engines.
- Fresh-process re-run (this session): `pytest F6 F5` together → **2 passed**. In the full suite both fail with the entire `sys.modules` dict printed, containing `simulation.engine`.
- Root cause pinpointed: pytest **collects (imports) every test module before running any test**. Two modules import the engine at top level — `tests/test_simulation_engine.py:14` (`from simulation.engine import …`) and `tests/test_urban_visualization.py:11` (`from simulation.engine import run_simulation`). By the time F5/F6 execute in a full-suite process, `simulation.engine` is already loaded regardless of run order (verified: pair passes when those modules are not collected). The shell itself is innocent: `pages.py`/`shell.py` import engines lazily inside launch methods, and F5/F6 passing in a clean process proves the fresh-process import graph is clean.
- This is therefore deterministic in full-suite runs (not flaky, not order-of-execution dependent) and deterministic-pass in isolation.

**Classification:** test-isolation / import-order issue in the *assertions*, not the app. The *intent* (shell must not eagerly import engines — important for startup latency and the “opening Level 5 starts nothing” property) is valid and worth preserving.

**Affects application behaviour?** No. Evidence: fresh-process pass; code inspection shows lazy imports on the mount paths. Residual risk: as written, these tests can never guard the property in CI/full runs, so a future eager-import regression in shell construction would go unnoticed by them (other tests would likely catch gross breakage, but not the import-graph property specifically).

**Priority:** P1 for suite greenness (2 deterministic full-suite failures; also the reason `run_project.ps1` aborts), P3 for product risk.

**Minimal proposed fix (not implemented):** run the import-graph assertion in a **subprocess** (`sys.executable -c …` constructing the shell on a withdrawn root and printing whether `simulation.engine` was loaded), or snapshot `sys.modules` diff attributable to shell construction in a module-clean child. Do **not** “fix” by deleting the assertions — that would silently drop the guarded property. Acceptance: both tests pass in full-suite and isolated runs, and demonstrably fail if `platform_shell/shell.py` gains a top-level engine import (mutation-check recommended).

**Dependency:** F5 and F6 share the mechanism and should be fixed together. Polluters are collection-time imports in F8's file and `test_simulation_engine.py` — fixing F5/F6 by subprocess also removes any future coupling to them.

## F7 — Stale corridor-dashboard label expectation

**Evidence.**
- `tests/test_platform_shell.py:286` asserts `"Total Waiting Passengers"` appears in the live-dashboard text collected while mounting **Levels 1–4**.
- Actual dashboard text at failure: corridor tiles read `Passengers Waiting at Stops` / `Passengers on Buses` (plus `Buses in Service 4/6`, correct live values). `"Total Waiting Passengers"` is the **Level 5** passenger-card title (`live_dashboard.py` level5 tiles / `test_level5_dashboard_presentation.py:27`), introduced by the P2.5.16 totals-only redesign; corridor terminology was deliberately separated in the P2.5 terminology phases.
- Re-run alone: fails identically (deterministic). The rest of the test's intent (mount L1–4, cleanup on navigation) is exercised by other passing assertions before/around line 286 — the dashboard *does* show waiting-passenger information, under the corridor name.

**Classification:** outdated assertion (test conflates L5 card terminology onto the corridor dashboard). Not a product defect: label source is `live_dashboard.py` corridor tiles, values are real (`2` waiting in the captured text).

**Affects application behaviour?** No. Residual risk: brittle prose assertions rot on every terminology change (this is the second instance — cf. F8 — and P2.5.17 fixed two more of the same kind in the L5 test). The underlying property worth keeping is “corridor dashboard displays waiting/onboard counts”, best asserted on the dashboard **keys** (`waiting_queue`, `onboard_pax`) rather than display prose.

**Priority:** P2 (suite greenness; trivial fix). Product risk: none.

**Minimal proposed fix (not implemented):** change line 286 to assert `"Passengers Waiting at Stops"` present (and optionally `"Total Waiting Passengers"` absent in corridor mode). Acceptance: test passes alone and in full suite; assertion monitors the corridor tile, not L5.

## F8 — Stale metrics-string expectation (`[S2] Dedicated Bus Lane`)

**Evidence.**
- `tests/test_urban_visualization.py:1234` (inside `test_level4_metrics_and_scenario_selector_isolation`, after switching back from L4 to straight and selecting S2) asserts `"[S2] Dedicated Bus Lane"` in `metrics_var`.
- Actual string (deterministic, reproduced alone and in suite): `"Scenario S2 | Dedicated Bus Lane | Segment Capacity: 1000 vehicles/hour/direction (illustrative) | Signal Green Time 50% … Average Passenger Wait: 7.76 min | Average Passenger Journey: 38.03 min | … Passengers Completed: 36 …"` — produced by `UrbanVisualizationApp._update_metrics_summary` (`visualization/urban_app.py` ~`:597-602`, format `f"Scenario {sid} | {lane_mode} | …"`).
- The scenario **was** correctly applied (dedicated lane, capacity 1000, S0-delta line present); only the bracketed prefix format changed at some point. All Level 4 isolation assertions earlier in the same test pass (failure occurs at the final L1–3 S2 step).

**Classification:** outdated assertion (presentation-format drift). Not a product defect.

**Affects application behaviour?** No. Residual risk: same brittleness class as F7; also note this test is the main guard that L4 scenario selection is a no-op and L1–3 selection still works — that coverage is currently masked by the last-line failure.

**Priority:** P2. Product risk: none.

**Minimal proposed fix (not implemented):** assert `"Scenario S2 | Dedicated Bus Lane"` (or split into `"S2"` + `"Dedicated Bus Lane"` asserts for format tolerance). Acceptance: test passes alone and in full suite, still proving S2 application after L4 isolation.

---

## Cross-failure dependencies & environment checks

- **Shared causes:** F1–F4 ← one missing fixture; F5–F6 ← collection-time `sys.modules` pollution (polluters: `test_simulation_engine.py:14`, `test_urban_visualization.py:11` top-level engine imports). F7, F8 independent of each other and of the other groups.
- **No product-code defect** was found in any of the eight. Environment is not a factor: Python 3.14.7, pytest 8.4.2, simpy/matplotlib/pillow installed; Tk available (GUI tests construct roots); SUMO present but irrelevant (no test in `tests/` launches it; `test_zz…` patches `Popen` to raise).
- **Determinism:** full suite reproduced 233/8 twice; each group reproduced alone with the outcomes in the table. The only order/process-sensitive pair is F5/F6, whose mechanism (collection imports) makes full-suite failure deterministic regardless of execution order.

## Recommended implementation order (for a future fix phase; nothing implemented here)

1. **F7 + F8 stale assertions** (minutes, test-only) — immediately removes 2 failures and unmasks F8's L4-isolation coverage.
2. **F5 + F6 subprocess import-graph tests** (test-only) — preserves a valuable startup-property guard in a form that works under full collection.
3. **F1–F4 hermetic fixture generation** (test-only) — largest of the three (must guarantee both-directions signal-delay traversals in generated output), resolves the remaining 4 and restores V2 interpolator coverage.
4. Re-run full suite; expected result **241 passed, 0 failed** (233 + 8). Then `run_project.ps1`'s test gate becomes meaningful again (note: it still launches the legacy app — separate audit finding, out of scope here).

## Reproduction commands

```powershell
python -m pytest tests/ -q --tb=line                                  # 233 passed, 8 failed (baseline)
python -m pytest tests/test_visualization_v2.py -q                     # F1–F4: 4 failed, 3 passed (FileNotFoundError run_033)
python -m pytest "tests/test_platform_shell.py::PlatformShellTests::test_home_master_detail_selection_and_workspaces_are_honest" `
                 "tests/test_platform_shell.py::PlatformShellTests::test_navigation_and_level_detail_do_not_import_or_start_engines" -q
                                                                             # F5/F6: 2 passed (isolation proof)
python -m pytest "tests/test_platform_shell.py::PlatformShellTests::test_z_levels_one_to_four_mount_real_visualizations_and_cleanup_on_navigation" `
                 "tests/test_urban_visualization.py::TestUrbanVisualization::test_level4_metrics_and_scenario_selector_isolation" -q
                                                                             # F7/F8: 2 failed (deterministic stale assertions)
```

**Final status: DIAGNOSIS COMPLETE WITH FINDINGS** — prior classification confirmed with refined mechanisms (collection-time pollution for F5/F6; single generated-artefact fixture for F1–F4); zero product defects among the eight; fixes proposed but **not implemented** per read-only scope.
