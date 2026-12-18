# P2.5.21 — Information Gap Analysis (Keep / Add / Remove / Rename / Investigate)

Scope: what each level's surfaces display today, classified per mission §5. “Data exists” = already computed/stored; “calc” = derivable from existing outputs without engine changes; “engine” = would require simulation changes (none recommended). Dashboard home: **Live** = Type 1 monitor, **Results** = Type 2, **Compare** = Type 3.

## Level 1 — Straight Corridor

| Information | Class | Data? | Home | Rationale / user question |
|---|---|---|---|---|
| Clock `30.0/180m`, Buses in Service x/6, Waiting/Onboard counts, bus-status split | **KEEP** (fix clipped tile title → Naming #7) | Exists (interpolators) | Live | Core “what's happening now” — complete and sufficient |
| Header config pill duplicating dashboard subtitle | **REMOVE** (one of the two) | — | Live | Same configuration stated twice; keep the dashboard subtitle (closer to values) |
| Full-run 17 KPIs (wait/journey/delay/headway CV/load/queue…) | **ADD surface** (data exists; standalone strip hidden in unified shell) | Exists (`compute_full_metrics`) | Results | Answers “was this scenario good?” — the main product gap; no new calc |
| Per-stop boarding/alighting/waiting table | **ADD** (optional, Results) | Exists (passenger + queue records) | Results | Answers “which stops suffer?” — aggregation only, no engine change |
| Percentile waits (p50/p95) | **INVESTIGATE** | Calc from per-passenger times in output | Results | Useful but definitions/population must be designed; not Live material |
| Next-bus arrival countdown (live) | **INVESTIGATE** | Calc from interpolator positions (state exists; ETA derivation untested) | Live (candidate) | Genuinely useful live question; do not add until derivation is verified against interpolator behaviour at segment boundaries |

## Level 2 — Curved Corridor

Identical classifications to Level 1 (same engine/outputs/dashboard), plus:

| Information | Class | Data? | Home | Rationale |
|---|---|---|---|---|
| Bend-specific anything (time-in-arc, bend queueing) | **INVESTIGATE / likely skip** | Calc from positions/traversals possible | Results (if ever) | No demonstrated user need; geometry already communicates the bend. Adding bend KPIs for symmetry's sake would crowd the dashboard |
| `90° bend` spec tag | **KEEP** | — | Home/Live header | Identity correctly carried by existing spec line |

## Level 3 — T-Junction

Same as Level 1, plus:

| Information | Class | Data? | Home | Rationale |
|---|---|---|---|---|
| Side-road presence explanation (“Side road traffic is illustrative”) | **ADD** (label only) | — (decorative controller exists) | Live subtitle/legend | Prevents users expecting junction metrics from a decorative stream; honesty parity with “cars excluded” footer |
| Side-road counts/queues as metrics | **REMOVE temptation — do not add** | Decorative only; no engine data | — | Any number would be fabricated relevance; currently correctly absent |
| Main-corridor queue at junction stop (max queue location) | **INVESTIGATE** | Exists (`queues_at` per stop) | Live (candidate, secondary) | “Where is it backing up?” is a real live question; needs a verified “busiest stop now” derivation + naming (“Longest queue: ST09 (4)”) |

## Level 4 — Four-Way Junction (deterministic; no passengers — endorsed)

| Information | Class | Data? | Home | Rationale |
|---|---|---|---|---|
| Clock, Buses in Service, Waiting at Signals, Current Signal Phase, status split | **KEEP** | Exists (`summary_metrics` + signal evaluator) | Live | Correct timetable-native live set |
| `Buses in Service by Route` row | **KEEP content, RENAME/shrink** (Naming #8) | Exists | Live | Route balance is the level's story; fix clipping, don't drop |
| “Passenger Demand Not Simulated” caveat | **KEEP + PROMOTE** (from faint footer to subtitle-adjacent line) | — | Live + Results banner | Most important semantic fact about L4; currently least visible text on screen (screenshot) |
| Legend item `Waiting Passengers (Sim Queue)` | **REMOVE** (L4 only) | — | Canvas legend | No queues exist in L4; generic legend contradicts the model |
| Next departure per route (live) | **ADD** (small) | Exists (`trip_records` dep times) | Live (secondary) | Timetable-faithful, answers “when's the next bus on R2?”; pure lookup, no engine change |
| Signal countdown (s to phase change) | **ADD** (small) | Calc from 120 s cycle (trivial) | Live (secondary, next to phase name) | Makes `EW Green` actionable; deterministic arithmetic only |
| Trips/headways/signal-wait/layover results set | **ADD surface** | Exists (`summary_metrics`) | Results | Already computed; hidden with the strip in unified shell |
| Any passenger occupancy/demand KPI | **REMOVE / never add** | None (by design) | — | Mission restriction; SSE badges already corrected (P2.5.18) |

## Level 5 — Smart District (SUMO)

| Information | Class | Data? | Home | Rationale |
|---|---|---|---|---|
| Two aggregate passenger cards + reconciliation badge (with residual tooltip) | **KEEP verbatim** | Exists (tracker, validated sums) | Live | The P2.5.16/17 end-state; exact requirement |
| `1 active · X m/s` / `Next departure … s` / `—` bus rows | **KEEP verbatim** | Exists (worker line status + route schedule) | Live | Clean, source-backed (screenshot-verified idle) |
| Duplicate `Ready` pill (control row) vs dashboard `READY` | **REMOVE one** (keep dashboard's) | — | Live | Duplicated status (Naming #13) |
| Footer cursor readout `SUMO: (x, y)` | **REMOVE** | — | — | Developer readout, no user question (Naming #17) |
| Header pill with internal profile ID + counts | **RENAME** (display label; counts may stay as network facts) | Exists (`header_summary_var` from parsed network) | Live header | Naming #1; counts (`14 junctions…`) are legitimate orientation facts once the ID is humanised |
| Layer toggles `Internal` / `Urban Env` | **RENAME** | — | Live chrome | Naming #2/#3 |
| Completed / failed / still-waiting-onboard accounting; completed avg journey/wait (when verified) | **ADD surface** | Exists (`FinalizedPassengerSummary` persisted; personinfo parser exists but uncalled — tracker lifetimes suffice for v1) | Results | “What happened to the 100 passengers?” — the key post-run question; no engine change |
| Per-line completed/waiting splits | **INVESTIGATE** | Partially (tracker knows bus→line only via ID prefix; demand generator knows intended line) | Results | Only if line attribution is made route-based rather than prefix-based first (known fragility) |
| Live walking-passengers count | **REMOVE temptation — keep absent** | Residual only (not observed) | — (explanation only in Results reconciliation note) | Presenting an estimate as a live count caused the historic confusion this phase-series removed |
| Collision/teleport counts (live) | **INVESTIGATE (Results yes, Live no)** | Exists in snapshot/run metrics | Results | Safety-style indicators belong post-run with exposure context; live counters invite misreading |

## Cross-level / shell

| Item | Class | Notes |
|---|---|---|
| Analytics / Comparison / Reports placeholder pages | **ADD surfaces** (Types 2/3) or demote in nav until built | Data + APIs exist (`RunStore.list_runs`, `analytics_viz`, `compare_to_baseline`, `export_results`); this is surface work, not data work |
| Sidebar `Run Store Offline` + static status pills | **REMOVE or make truthful** (probe actual store/SUMO presence) | Screenshot-verified false/static claims |
| Home `Integrated in Phase B2` / `PROFILE / ID` | **REMOVE from Home** (keep in Details) | Internal vocabulary (Naming #16) |
| L1–4 metrics strip hidden by unified theme | **ADD surface** (restore as Results entry point) | Computation exists; visibility is the only gap (audit F-05) |
| Dashboard footer notes (L1–4) | **KEEP content, RAISE prominence slightly** | Honesty lines work but sit at 7 pt in the faintest tone |

**Complexity key for ADDs:** all recommended ADDs are surface/aggregation work over existing outputs — none requires engine, demand, route, or geometry changes. The only items needing care are the two INVESTIGATEs flagged (next-bus ETA derivation; L5 per-line attribution), which need a verified derivation before any display.
