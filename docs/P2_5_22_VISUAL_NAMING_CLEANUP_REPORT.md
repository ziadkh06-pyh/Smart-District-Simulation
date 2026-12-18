# P2.5.22 — Visual & Naming Cleanup Report

**Final status: PASS WITH FINDINGS** — every approved correction (A–E) is implemented, screenshot-verified before/after at identical 1326×663 window size, and covered by tests (full suite **246 passed, 0 failed**, twice). Findings that remain are the documented fit-framing trade-off and untouched legacy standalone surfaces (§6) — neither blocks this phase's objective. No simulation behaviour, engine, demand, route, signal, geometry, or passenger-tracking code was changed; SUMO/TraCI was never launched (Level 5 screenshots are idle mounts only).

Evidence method: before-screenshots from P2.5.21 (`ux_audit/`, 1326×663, t=30 painted frames for L1–4, L5 idle) vs after-screenshots captured the same way (`ux_audit_after/`, same script, same dimensions, isolated temp run-store). Screenshots live outside the project tree (system temp); the production DB was verified unchanged (§5).

## 1. Every changed file and reason

### Application / UI source
| File | Change | Approved item |
|---|---|---|
| `platform_shell/live_dashboard.py` | Corridor tile `Passengers on Buses` → `Onboard Passengers` (fixes proven clipping); `Buses at Terminal Layover` → `Buses Idle at Terminals` (both corridor + L4 builders); L4 `Buses in Service by Route` → `Buses by Route` with compact value format `R1:2 R2:0 R3:0` and a per-row `label_wraplength` (88) so label+value fit the 240 px panel; L4 footer caveat rendered in pending/amber tone instead of faint grey (visibility) | A, C, E |
| `visualization/urban_app.py` | Removed duplicate header source pill widget (config summary now shown once, in the Live Monitor subtitle; `source_var` retained for persistence reporting); `Stop / Reset` → `Reset to start`; legend waiting-passengers item omitted for `x_junction` and renamed `Waiting Passengers` (dropped “(Sim Queue)”); delay labels → `Average Added Travel Time per Segment` / `Average Signal Waiting Time`; L4 metrics line `Buses Idle at Terminals`; **fit framing**: `_apply_wide_corridor_fit()` (wide worlds only: zoom to ~69% width visible, capped so full world height always fits; applied at init, on Fit View, and on resize while still at fit zoom) | A, B, C, D |
| `visualization/urban_renderer.py` | Canvas reason badges `Dwell {stop}` → `At stop {stop}`, `Layover {stop}` → `Idle {stop}` (straight + oriented paths; UI text only — justified protected-renderer touch per scope C) | C |
| `platform_shell/level5_adapter.py` | Profile combo now displays human names via a display var (stable profile ID kept in `app.profile_var`, untouched worker contract), widened to fit; header summary synced to display name at mount and on profile change; layer toggles `Internal` → `Connector roads`, `Urban Env` → `Buildings & parks`; passenger checkbox text `Passengers: Off` / `Passengers: On (N passengers)`; removed duplicate control-row status pill (dashboard pill remains) and footer cursor-coordinate readout | C, D |
| `platform_shell/level5_terminology.py` | Added `LEVEL5_PROFILE_LABELS` + `profile_display_label()` / `profile_id_from_display()` (same pattern as existing scenario mapping) | C |
| `platform_shell/pages.py` | Home spec strip 4th item `PROFILE / ID: straight` → `PASSENGERS: Simulated / Not simulated / Optional (passenger mode)`; engine short labels `SimPy discrete-event` → `SimPy simulation` | C |
| `platform_shell/registry.py` | `integration_status` → `Ready to run` (L1–4), `Ready to run — SUMO starts when you press Start` (L5) | C |
| `platform_shell/shell.py` | Removed hardcoded `Run Store · Offline` sidebar row (false state; the store is in active use) | D |
| `platform_shell/workspace_theme.py` | `Advanced Overrides` → `Scenario Settings` (toggle text both states) | C |
| `smart_district_sumo/v5_adaptive_signals/v5_2d_viewer/sumo_network_renderer.py` | Map legend `Decorative buildings, entrances, people` → `Decorative buildings & entrances` (one UI string; no decorative people exist any longer) | D |

### Tests
| File | Change |
|---|---|
| `tests/test_visual_naming_cleanup.py` (new, 5 tests) | Profile-label mapping; corridor tile/row labels; L4 route label + caveat preservation; wide-vs-compact fit zoom (incl. no-vertical-crop assertion); L4 legend/reset-button labels |
| `tests/test_platform_shell.py` | Corridor tile expectation → `Onboard Passengers`; passenger-mode label expectations → new formats |

## 2. Before/after evidence (screenshots, identical 1326×663)

- **L1–3 tile:** before `Passengers on Buser` (clipped) → after `Onboard Passengers` fully readable, value `6` unchanged. **L4 route row:** before value clipped to `R2:0/2 · R3:0/2` → after full `R1:2 R2:0 R3:0` visible (two-step fix: shorter label; then compact value + narrower label wrap after the first after-shot still showed partial clipping — final shot verified clean). **L4 caveat:** faint grey footer → amber pending-tone block, readable.
- **Fit framing L1:** before thin strip (~25% canvas height) → after 145% zoom, road band roughly 1.45× taller, buses/badges clearly larger, no vertical cropping (height cap). **Trade-off (documented, §6):** outer ~15% of the corridor at each end starts outside the frame; pan works as before and zooming out to 100% restores exact fit-all. L3 gets the same boost; L2/L4 unchanged at 100% (compact worlds).
- **L1–4 chrome:** duplicate header pill gone (subtitle retains config); `Scenario Settings` button; `Reset to start`; legend without “(Sim Queue)”, and without the waiting item entirely on L4.
- **L5 idle:** profile combo `Accepted network (adaptive signals)` fully visible (no raw ID, no truncation after widening); header pill humanised with counts retained; `Connector roads` / `Buildings & parks`; `Passengers: Off`; single `READY` (dashboard) — control-row pill and `SUMO: (---, ---)` cursor readout gone; map legend corrected. Passenger cards still exactly two (`Total Waiting/Onboard Passengers`, `—` while OFF), bus rows still `Next departure 0 s / 456 s`.
- **Home:** `PASSENGERS Simulated`, `Status: Ready to run`, no `Run Store Offline` row, no `PROFILE / ID` spec.

## 3. Old label → new label mapping

| Old | New |
|---|---|
| Passengers on Buses (tile) | Onboard Passengers |
| Buses at Terminal Layover (rows/badges `Layover STxx`) | Buses Idle at Terminals / `Idle STxx` |
| `Dwell STxx` (canvas badge) | `At stop STxx` |
| Buses in Service by Route / `R1:2/2 · R2:0/2 · R3:0/2` | Buses by Route / `R1:2 R2:0 R3:0` |
| Stop / Reset | Reset to start |
| Advanced Overrides | Scenario Settings |
| Average Bus Delay per Segment / Average Signal Delay | Average Added Travel Time per Segment / Average Signal Waiting Time |
| Waiting Passengers (Sim Queue) | Waiting Passengers (Levels 1–3 only; removed on L4) |
| j2_accepted_v5 (combo/header) | Accepted network (adaptive signals) [ID retained internally] |
| Internal / Urban Env | Connector roads / Buildings & parks |
| Passenger mode: OFF · 100 | Passengers: Off (count shown only when On: `Passengers: On (N passengers)`) |
| Integrated in Phase B2 / PROFILE / ID spec | Ready to run / PASSENGERS spec item |
| SimPy discrete-event | SimPy simulation |
| Decorative buildings, entrances, people | Decorative buildings & entrances |
| *(removed)* header source pill (L1–4), control-row Ready pill + cursor readout (L5), Run Store Offline row | — |

Preserved verbatim per scope E: `Total Waiting Passengers`, `Total Onboard Passengers`, `Next departure … s`, all honesty caveats.

## 4. Tests executed and exact results

Focused (each changed area):
- `tests/test_visual_naming_cleanup.py` — **5 passed**
- `test_level5_terminology.py` + `test_level5_dashboard_presentation.py` + `test_level5_stable_passenger_rows.py` + `test_platform_shell.py` (incl. updated F7/passenger-mode expectations and subprocess import-graph checks) — passed within the combined run below
- Combined focused run (cleanup + terminology + presentation + stable rows + platform shell): **27 passed**
- `test_urban_visualization.py` + `test_level4_export.py` + `test_level4_occupancy.py` + `test_viewport_responsive.py`: **30 passed**

Full suite (complete, twice): **246 passed in 16.55s**, then **246 passed in 16.08s** (baseline 241 + 5 new tests; exit 0 both runs). No assertion was weakened: label expectations were updated to the new approved strings, and the new tests assert presence of new labels **and** absence of the old/clipped ones.

## 5. Confirmations

- **Passenger data sources preserved:** corridor waiting/onboard still from `BusTrackInterpolator`/`QueueTrackInterpolator` snapshots; L5 totals still from `PassengerTracker` via validated-sum gating in `_sync_passenger_panel`; L4 still passenger-free (`None` KPIs, no occupancy anywhere — screenshot badges `R1 B01` unchanged).
- **Level 5 Live Monitor structure preserved:** exactly two persistent passenger total cards (`_passenger_total_vars == (pax_waiting, pax_onboard)` asserted by existing tests), concise bus-line rows unchanged in format, no charts/cumulative stats/breakdowns added.
- **SUMO/TraCI not launched:** no `sumo` process after any run; L5 was only mounted idle for screenshots; no test launches SUMO.
- **Database:** read-only count **40 rows before and after** all test/screenshot activity; integrity `ok`. Screenshot sessions and subprocess children used isolated temp stores. No records modified or deleted by this task.
- **No simulation behaviour change:** engines, demand, routes, signals, geometry, timetable, tracker, and worker code untouched (fit framing only changes camera zoom/pan state; positions/scaling math unchanged).

## 6. Remaining issues / requiring human approval

1. **Fit-framing trade-off (needs operator acceptance):** wide corridors (L1/L3) now open at 145% showing the central ~69% of the corridor; termini-adjacent content is a pan/zoom-out away (100% = previous fit-all). If full-corridor overview is preferred as the default, revert `_apply_wide_corridor_fit` target to 1.0 — one-line change.
2. **Legacy standalone surfaces intentionally untouched:** V2 app (`top_down_v2.py`) still uses `Dwell/Layover` badge wording, and the standalone L5 viewer still shows raw profile IDs in its own chrome. The unified platform (product path) is fully cleaned; aligning legacy entry points is a separate decision.
3. **Out of scope and unchanged:** Type-2 Results / Type-3 Comparison surfaces (data exists; future phases), L1–4 dashboard vertical emptiness, metrics-strip delay-label definitions beyond the rename (full definitions belong with the future Results dashboard).
