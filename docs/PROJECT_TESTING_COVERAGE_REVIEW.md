# Project Testing & Coverage Review — Unified Urban Simulation

Audit date 2026-12-15. All results below were **executed during this audit** unless labelled static/code-inspected. No dependencies were installed; no coverage percentage is claimed (pytest-cov unavailable and installation was prohibited).

## 1. Execution record

| Command | Result |
|---|---|
| `python -m pytest tests/ -q` (Python 3.14.7, pytest 8.4.2) | **229 passed, 9 failed, 0 skipped** in 16.26 s, exit code 1 |
| Targeted re-run of the 5 non-V2 failures (`--tb=short`) | 5 failed (details §2) |
| `test_home_master_detail_selection_and_workspaces_are_honest` alone, fresh process | **1 passed** — proves the in-suite failure is test-isolation, not app behaviour |
| Post-run DB check (read-only) | Production run store unchanged: 31 rows before and after (conftest isolation effective) |
| SUMO/TraCI | **Not launched** (prohibited). Nested `smart_district_sumo/**/test_*.py` suites not run for the same reason where they start real SUMO |

Inventory: 18 test files in `tests/`, ≈224 `def test_` functions. Tk GUI construction tests genuinely ran (Tk available; roots created/destroyed in-process).

## 2. The 9 failures — classification

| # | Test | Failure | Class |
|---|---|---|---|
| 1–4 | `test_visualization_v2.TestVisualizationV2` ×4 (traversal/signal, interpolation, dwelling, decorative spacing) | `FileNotFoundError: outputs/interactive_runs/run_033/simulation_output.json` — fixture is a generated artefact absent from the tree (traceback paths reference an external OneDrive project folder) | **Non-hermetic fixture** (TD-08 row in debt register). Fix: generate the sample output in-test via `run_simulation` + `build_urban_simulation_inputs`, or commit a small canonical fixture. |
| 5 | `test_platform_shell.test_home_master_detail_...` (line 138) | `'simulation.engine' unexpectedly found in sys.modules` | **Test isolation**: passes alone; fails after other tests import the engine in-process. Fix: subprocess isolation or drop the sys.modules assertion for an import-graph check. |
| 6 | `test_platform_shell.test_navigation_and_level_detail_do_not_import_or_start_engines` | Same sys.modules mechanism | Test isolation (same fix). |
| 7 | `test_platform_shell.test_z_levels_one_to_four_mount_...` (line 286) | Expects label `"Total Waiting Passengers"`; L1–3 dashboard tile now reads `"Passengers Waiting at Stops"` | **Stale assertion** after P2.5 terminology/totals redesign. |
| 8 | `test_platform_shell.test_zz_level5_embeds_...` (line 384) | `KeyError: 'signal_status'` — dashboard var removed in totals-only redesign | **Stale assertion**. Note: the SUMO-not-launched part of this test's intent was separately verified by inspection (mount code path). |
| 9 | `test_urban_visualization.test_level4_metrics_and_scenario_selector_isolation` (line 1234) | Expects old metrics format `"[S2] Dedicated Bus Lane"`; current format `"Scenario S2 | Dedicated Bus Lane | …"` | **Stale assertion** on presentation string; scenario-isolation behaviour itself is exercised and metrics values were independently verified headless this audit. |

**No failure implicates the SimPy engine, Level 4 model, tracker arithmetic, or run-store logic.** Determinism tests (seed reproducibility, snapshot counts, boundary/cutoff behaviour in `test_simulation_engine.py`, `test_full_project.py`) pass.

## 3. Coverage by subsystem (static mapping from test files + execution)

| Subsystem | Coverage impression | Notes |
|---|---|---|
| `simulation/engine.py` + `models/` (BPR, dwell, signals, validation) | **Strong** | Determinism, priority ordering, capacity invariants, horizon/cutoff, pending-config rejection, input mutation — unit + output-contract tests. |
| `analysis/` metrics (17 KPIs) + statistics | **Strong** | `test_passenger_statistics`, `test_full_project`, `test_interactive_simulator`; baseline-compare incl. unavailable handling. |
| `visualization/urban_app.py` playback/session | **Good** | Mount, scenario switching, scrub, signal-wait resume behaviour — but V2-stack tests are the non-hermetic ones (4 fails). |
| `visualization/level4_network.py` | **Good** | Signal phases, headways, layover, metric availability (`None` passenger KPIs asserted — cf. F-02 badge defect is in `state_at` passenger_count, which tests apparently don't assert on). |
| `sumo_passenger_tracker.py` | **Very strong (unit)** | Duplicate/conflicting/unknown transitions, aggregate-vs-identified occupancy, reconciliation gates, out-of-order steps, personinfo parser edge cases — all mocked/direct, passing. |
| `sumo_live_worker` observation collection | **Good (mocked TraCI)** | Fake connection objects; per-channel failure → `None` channel behaviour tested. Stage-index semantics (>F-03) are mock-encoded, so this coverage cannot detect a real TraCI semantics mismatch. |
| `level5_adapter` + dashboard presentation | **Good but partly stale** | Totals gating, OFF/ready/error badges, two-card persistence tested; 2 assertions now stale (failures 7–8); dead helpers (`_format_*`) still tested → coverage of dead code inflates confidence. |
| `run_store.py` + persistence observers | **Strong** | Transactions, terminal immutability, orphan recovery, duration edge cases, engine-failure finalization; DB isolation via `tests/conftest.py` tmp env — verified effective this audit. Historical bypass incident documented in P2.5.16 (pre-conftest unittest invocation). |
| Platform shell / pages | **Moderate** | Navigation honestly-placeholder assertions, mount/cleanup without SUMO (Popen patched to raise). Two isolation-fragile + stale failures above. No screenshot/pixel assertions → visual polish/DPI untested. |
| `analytics_viz/` + `integration/export_results.py` | **Good (library level)** | KPI cards incl. Level-4 unavailable semantics, deterministic export ordering — passing, but nothing tests shell wiring because wiring doesn't exist. |
| Live SUMO/TraCI end-to-end | **Absent in `tests/`** | Nested smart-district suites exist outside `tests/` and were not run (SUMO prohibition). Prior `run_outputs/` artefacts in tree suggest live runs happened historically, unattributed. |
| Performance/regression timing | **Absent** | No timing assertions; no leak/long-run tests. (This audit's one-off benchmarks are in `PROJECT_PERFORMANCE_REVIEW.md`, not codified as tests.) |

## 4. Mocking quality assessment

Strengths: fake TraCI connections implement exactly the called surface and inject per-channel exceptions; Tk tests patch `subprocess.Popen` to *fail* on SUMO launch during mount tests (a genuinely protective pattern); run-store tests use real SQLite on tmp paths (not mocks) — appropriate fidelity.

Weaknesses: (a) mocks encode the author's assumption as spec (stage index 0 — F-03); (b) two shell tests assert on `sys.modules` global state (isolation-fragile); (c) presentation-string assertions rot on every copy change (3 current failures) — assert on var keys/behaviour instead; (d) dead-code tests for `_format_top_stops/_format_bus_occupancy` give false coverage of the adapter.

## 5. Recommendations (testing only)

1. Make V2 sample output hermetic (generate in fixture) — unblocks 4 tests and `run_project.ps1`.
2. Subprocess-isolate the two import-graph tests; replace sys.modules assertions with import-time tracing in a child process.
3. Update the 3 stale assertions to current terminology/format, asserting dashboard *keys* (`pax_waiting` etc.) rather than prose where possible.
4. Add one **opt-in** live-SUMO smoke test (skipped unless `RUN_LIVE_SUMO=1`), tiny end-time, asserting: no process remains after stop, passenger totals reconcile-or-unsavailable honestly, pedestrian stage classification vs current-stage query (closes F-03), and run-store row finalized. Keep it out of the default suite.
5. Add regression tests: Level 4 badge must not show occupancy (F-02); adapter sync coalescing/count of `_sync` calls per poll; resize-debounce for L1–4 renderer.
6. Wire `pytest --cov` in CI once available (not installed here per audit rules) with a ratchet on `simulation/`, `platform_shell/run_store.py`, and the tracker; exclude legacy stacks explicitly so their coverage stops masking the canonical path.
