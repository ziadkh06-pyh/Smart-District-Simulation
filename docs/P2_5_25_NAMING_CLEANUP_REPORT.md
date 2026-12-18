# P2.5.25 — Naming Cleanup Implementation Report

**Status: PASS.** All approved decisions D1–D7 and items N1–N20 from `docs/P2_5_24_NAMING_APPROVAL_AND_PASSENGER_DEMAND_DESIGN.md` are implemented as presentation-only changes, verified by focused tests, two full-suite runs (**246 passed, 0 failed** each), and same-size (1326×663) before/after screenshots. No passenger-demand work was begun.

## 1. Exact files changed

**Application/UI source (presentation strings, widgets, camera framing only):**
- `platform_shell/level5_terminology.py` — profile display labels (N1–N3).
- `platform_shell/level5_adapter.py` — `Profile:`→`Network:` (N4), `Simulation Pacing:`→`Step speed:` (N5, tooltip kept), `VIEWPORT`→`Map view` (N6), badges `Passengers off` / `Passenger counts reconciled` (N8/N9, incl. footer-branch condition in dashboard), footer now `Time {stat_time}` with duplicated counts removed (N19/D4).
- `platform_shell/live_dashboard.py` — `Buses in Network`→`Active Buses` (N7), `Current State`→`Right Now` + `Live Monitor` title on L5 (N17), L4 subtitle → `Four-Way Junction · 6 Buses, R1–R3` (N10).
- `platform_shell/registry.py` — canonical display names (N10): L2 `Curved Corridor (90° turn)`, L5 `Smart District Traffic Network`; plain engine names (N11): `Bus & passenger simulation` / `Live traffic simulation`; corrected L5 technical entry point string (N13).
- `platform_shell/pages.py` — engine short labels (N11), Home legend texts (N11), SimCenter subtitle (N11), catalog meta → `Choose a simulation level` (N12), removed Home inspector pill + Simulation Center row pills + Details head pill (N12/D3), `Launch level`→`Open level` (N20), Details labels → `Technical ID (for developers)` / `Technical entry point` (N13).
- `platform_shell/shell.py` — removed both hardcoded topbar status pills (N12/D3; no probing added).
- `platform_shell/workspace_theme.py` — `Traffic (vehicles/hour):` (N15), L4 pill `Fixed Timetable` + `120-second signal cycle` (N16).
- `visualization/urban_model.py` — `LEVEL_LABELS` canonicalised to §2 names (N10); `S4 — Faster boarding & alighting` (N14). Keys unchanged.
- `visualization/urban_app.py` — S4 metrics definition wording keeps the electronic-payment definition in plain form (N14).
- `visualization/urban_renderer.py` — queue pills `P:{n}` → `{n} waiting` with widened pill backgrounds (N18; UI text only).
- `smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_network_renderer.py` — map legend gains `RB = roundabout (J4, J11)` gloss row, box extended (N18; UI text only).

**Tests (expectations updated to approved strings; no assertion weakened):**
- `tests/test_platform_shell.py` — canonical names, legend/engine texts, pill absence, `Right Now`, `Fixed Timetable`, badge strings, `Live Monitor` moved from L5 removed-list to intentional presence.
- `tests/test_visual_naming_cleanup.py` — profile-label expectations updated to D2 wording.
- `tests/test_level5_stable_passenger_rows.py` — badge string updated.

## 2. N1–N20 implementation status

| Item | Status | Evidence |
|---|---|---|
| N1 Smart signals (respond to traffic) | ✅ | Terminology map; L5 screenshot combo + header pill fully visible at width 38 |
| N2 Standard signals (fixed timing) | ✅ | Terminology map |
| N3 Experimental S-curve route | ✅ | Terminology map |
| N4 Network: | ✅ | Adapter control row (screenshot) |
| N5 Step speed: | ✅ | Adapter (screenshot); tooltip text unchanged |
| N6 Map view | ✅ | Adapter (screenshot) |
| N7 Active buses | ✅ | Dashboard tile (screenshot) |
| N8 Passengers off badge | ✅ | Adapter + dashboard footer branch updated together; tests pass |
| N9 Passenger counts reconciled | ✅ | Adapter badge; tests updated |
| N10 Canonical level names | ✅ | Registry + `LEVEL_LABELS` aligned to §2 of P2.5.24; Home/SimCenter/in-sim headers verified in screenshots (L4 header `…— Four-Way Junction`) |
| N11 Plain engine names | ✅ | Primary surfaces plain; technical names retained in Details technical rows + run-record provenance (unchanged) |
| N12 Pills removed | ✅ | Topbar, Home inspector, SimCenter rows, Details head — no static readiness claims; no probing added (D3) |
| N13 Technical labels + corrected L5 entry string | ✅ | Details rows renamed; L5 string now the true file path + class |
| N14 S4 Faster boarding & alighting | ✅ | Scenario combo label; metrics definition retained in plain form |
| N15 Traffic (vehicles/hour) | ✅ | Drawer label |
| N16 Fixed Timetable + 120-second signal cycle | ✅ | L4 screenshot |
| N17 Right Now + L5 Live Monitor title | ✅ | Dashboards (screenshots); L5 removed-list test updated accordingly |
| N18 `{n} waiting` pills + RB legend gloss | ✅ | Renderer texts; L5 legend screenshot shows gloss row |
| N19 Footer `Time 0.0 s`, counts removed | ✅ | Footer screenshot; telemetry vars untouched (`counts_var` still updated by viewer, just not displayed in footer) |
| N20 Open level | ✅ | SimCenter buttons |

No item required deviating from the approved wording. D5 (scenario IDs unchanged), D6 (legacy standalone surfaces excluded — V2 app/standalone viewer untouched), D7 (library names only in Details/records) honoured.

## 3. Tests and results (executed)

Focused: `test_visual_naming_cleanup` + terminology + dashboard presentation + stable rows + platform shell + urban visualization + viewport responsive — **52 passed** (after updating expectations above). Intermediate failures during implementation were exactly the expected string mismatches (7 + 1 masked `DETERMINISTIC BASELINE` assertion), each investigated and updated to the approved new string — none weakened (absence assertions added for removed pills/old labels).

Full suite: **246 passed in 17.06s**, then **246 passed in 16.63s** (exit 0 both). Baseline for this task was 241 (P2.5.20) + 5 tests added in P2.5.22.

Visual verification: same-size screenshots (1326×663) for Home, Simulation Center, Levels 1–5 captured before (P2.5.21/22 lineage) and after (temp-isolated DB, L5 idle only, SUMO never started): canonical names present on applicable surfaces, no clipped labels at normal size, profile combo text fully visible, L5 exactly two passenger cards with preserved values semantics.

## 4. Protected hash verification

E3/E4-J baseline via `verify_profile_hashes(get_network_profile('e3_e4j_baseline'))`:
- Before: `net_match=True, stops_match=True` (net `ac50bfdc…`, stops `21536777…` = expected constants).
- After: `net_match=True, stops_match=True` — **unchanged**. No baseline/protected files were edited (the only SUMO-tree edit is one legend text line in the viewer's renderer, outside the baseline inputs).

## 5. Confirmations

- **Internal IDs/config unchanged (verified by execution):** level_ids `straight/l_shaped/t_junction/x_junction/level5`; scenario keys `S0–S5`; profile IDs `j2_accepted_v5/e3_e4j_baseline/j2_r14_scurve_isolated`; `LEVEL_LABELS` keys unchanged.
- **No passenger logic or demand files modified:** generator, tracker, worker observation, aggregation/reconciliation untouched (diff scope is strings/widgets/framing listed in §1); L5 still exactly two passenger total cards sourced from the tracker with validated-sum gating.
- **No simulation/database changes:** engines/routes/signals/geometry untouched; production DB row count **44 before and after** this task's runs (read-only check, integrity `ok`); tests used isolated tmp stores; screenshot/subprocess children used temp stores. No records modified or deleted.
- **SUMO/TraCI not launched:** no `sumo` process after any run; Level 5 was only mounted idle for screenshots.
- Canonical repository untouched; work confined to `D:\unified_urban_simulation_ui_b`.

## 6. Remaining findings (non-blocking, informational)

1. Sidebar footer still shows static `Levels 1–4 Runnable / Level 5 SUMO Integrated` rows (not probed) — outside N12's pill scope as approved; candidate for a future truthfulness pass.
2. Legacy standalone surfaces (V2 app badges, standalone L5 viewer profile IDs) retain older wording per D6.
3. Home static-preview notice still mentions “SUMO/TraCI process” as an explanatory honesty line (accurate; retained deliberately).
4. Wide-corridor fit framing (P2.5.22) unchanged by this phase; its trade-off note stands.

**No further phase begun.** Passenger-demand continuity work remains a separate, unapproved design (P2.5.24 §4).
