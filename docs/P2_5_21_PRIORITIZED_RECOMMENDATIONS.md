# P2.5.21 — Prioritized Recommendations (Decision List)

Read-only recommendations for the upcoming dashboard phases. Ordered by user impact ÷ risk. Nothing here was implemented in this audit.

## The five most important improvements (ranked)

**1. Fix the two screenshot-proven dashboard clipping defects — before any redesign is built on top.**
Corridor tile title clips to “Passengers on Buser” (L1–3) and L4's `Buses in Service by Route` value loses its first entry (`R1:2/2 · …`) off-panel. Both are layout/wording fixes (shorter titles per Naming #7/#8; value-label wrapping already proven at L5's wider panel in P2.5.17). *Why first:* they are the only places where the product currently misinforms by omission, they affect every L1–4 session, and any new dashboard layout must re-verify against them. *Effort:* small; *risk:* minimal (text/layout only, values unchanged).

**2. Make fit-view legible by default (L1–3 especially).**
Default framing should emphasise the road band (crop vertical dead space / scale buses & badges for fit zoom) so first impressions show vehicles, signals and queues — not a thin strip in a beige field. *Why:* the simulation picture is the product's core evidence; today it undersells itself until the user zooms. *Effort:* medium (camera/renderer framing, no engine/geometry change); *risk:* low-medium (must preserve stop-line precision behaviour at zoom).

**3. Terminology pass (Naming doc, 22 items) — display names only.**
Humanise the L5 profile name, rename `Internal`/`Urban Env`, explain-or-rename `Layover`/`Dwell`, drop `Phase B2`/`PROFILE / ID` from Home, level-scope scenario IDs, de-duplicate status pills and the L1–4 header/subtitle repetition, remove the L5 cursor readout and L4's stray waiting-passengers legend item. *Why:* professors and first-time users currently meet internal vocabulary in primary controls. *Effort:* small-medium, mostly strings + display-name mapping (IDs remain in run records/details for reproducibility); *risk:* low if ID↔label mapping stays single-sourced (`level5_terminology.py` pattern extended).

**4. Surface Type 2 (Results) from data that already exists — the largest product gap.**
Restore L1–4's computed KPIs in the unified shell (currently hidden by the theme) and render L5's persisted final summaries (completion accounting, verified averages-or-unavailable, peak queue/occupancy) and L4's timetable results in a dedicated post-run view with a prominent definitions/conditions header. *Why:* without it, the app cannot answer “what happened / was it good?” inside the unified product — the centrepiece of an academic evaluation. *Effort:* medium (surface + wiring; calculations exist: 17 KPIs L1–3, `summary_metrics` L4, worker run-metrics L5); *risk:* low-medium (guard: never present live snapshots as results; honour `metric_status` semantics).

**5. Build Type 3 (Comparison) on fairness gates, not on raw record dumps.**
Wire `RunStore` saved runs into the existing Comparison page only with: same-level + config-diff verification, completed-status gating via `metric_status`, unavailable-never-zero deltas, and trade-off-first presentation (no composite winner score). *Why:* the records and math exist; the risk is misleading comparisons (cross-level, mismatched overrides, stopped runs, L4's non-scenario nature, L5 passenger-mode differences) — gates are the design. *Effort:* medium; *risk:* medium if rushed (wrong comparisons are worse than none).

## Fix first (next implementation slice)

Items 1 + 3 (clipping + terminology) as one small, test-backed presentation pass; then Item 4's L1–4 results restoration (data ready). L4's two small ADDs (next-departure per route, signal countdown — pure lookups on existing records) can ride along in the same slice if desired.

## Defer explicitly

- Percentile statistics and per-stop tables (Results enrichment; definitions work first).
- L5 per-line passenger attribution (needs route-based vehicle→line mapping verified live first).
- Live “next bus” ETA for L1–3 and “busiest stop now” (derivations need verification against interpolator edge cases).
- Charting anywhere; L5 live-monitor expansion of any kind (Type 1 stays light by design).
- Visual restyle of simulation canvases beyond fit-view framing (the pale-ground look is consistent and honest; revisit only with user feedback).

## Do not change

- L5 totals-only passenger cards and their validated-sum gating; the P2.5.17 bus-row formats.
- Type separation itself: do not grow live monitors into analytics surfaces.
- Level 4's no-passenger stance in data, metrics, badges, or legend (beyond removing the stray legend item).
- Engine semantics, demand, routes, geometry, scenario definitions — this audit found no data-integrity reason to touch them; presentation findings are all in chrome, labels, framing, and missing surfaces.
- Honesty conventions (`—` for unavailable, visual-only badging, reconciliation tooltip disclosure).

## Decision points for the owner (needed before implementation phases)

1. Approve the Naming table replacements (§1 of that doc), especially profile display names and `Internal → Connector roads`, `Urban Env → Buildings & parks`.
2. Confirm fit-view direction: tighter default framing (Item 2) vs always-full-world framing with larger minimum glyph sizes.
3. Confirm Type 2 entry model: automatic transition on finish vs explicit “View results” action (recommend explicit + saved-run access).
4. Confirm comparison primary-metric default per level, or leave ordering always user-chosen (recommend user-chosen; no default winner).
