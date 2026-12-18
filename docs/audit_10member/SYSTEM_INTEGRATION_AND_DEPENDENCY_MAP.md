# System Integration & Dependency Map

## 1. Component relationship diagram

```mermaid
flowchart TB
    USER["Operator (desktop Tk)"] --> SHELL
    subgraph SHELL["platform_shell (Member 7/9)"]
        SH["shell.py — SmartDistrictPlatform, navigation"]
        PG["pages.py — Home / Simulation Center / Results / placeholders"]
        LD["live_dashboard.py — Live Monitor"]
        ADS["level5_adapter.py — embed viewer, finish path"]
        OBS["urban_run_persistence.py — L1-L4 observers"]
        RR["run_results.py — classify + build_run_view + exports"]
        DS["design_system.py — PALETTE/FONTS/widgets"]
    end
    subgraph ENG["Engines"]
        SP["simulation/engine.py — SimPy DES (L1-L3)"]
        L4["level4_network.py — deterministic timetable (L4)"]
        WK["sumo_live_worker.py — TraCI loop + supervisors (L5)"]
        SUMO[("SUMO process (external)")]
    end
    subgraph VIS["Visualization"]
        V1["urban_app/model/renderer — playback interpolation"]
        V5["smart_district_2d_viewer + renderer — live canvas"]
        PREV["network_preview.py — static home previews"]
    end
    subgraph DATA["Data"]
        STORE[("SQLite runs(record_json)")]
        ART["run_outputs/ XML artefacts"]
        CFG["data/assumption_profile/*.json"]
    end
    SH --> PG
    PG --> V1
    PG --> ADS
    ADS --> V5
    V5 --> WK
    WK --> SUMO
    WK -.->|"supervisors J14/J2/J5J10"| SUMO
    PG --> OBS
    OBS --> SP
    OBS --> L4
    SP --> STORE
    L4 --> STORE
    ADS --> STORE
    WK --> ART
    STORE --> RR
    ART -.->|"L5 recompute"| RR
    CFG --> SP
    RR --> PG
    ADS --> LD
    V1 --> LD
    DS --> SH & PG
```

## 2. Data-flow summary (per workflow)

| Flow | Path | Format / contract | Owner pair |
|---|---|---|---|
| Startup | `run_platform.py` → `shell.launch_platform` → pages constructed, no engine import | Tk root + nav state | M7 |
| L1–L3 init | `assumption_profile/*.json` → `models.apply_scenario_deltas` → `build_urban_simulation_inputs` → `run_simulation` | config/route dicts (validated, pending-sentinel rejection) | M1↔M2 |
| L1–L3 execution | engine completes synchronously (worker thread on rerun) → `SimulationOutput` (7 keys) → `compute_full_metrics` (17) + additive `passenger_service` | dict; minutes→seconds ×60 in capture | M1→M9 |
| L1–L3 playback | interpolators over positions/queues/traversals; visual cars from bus states only | `BusFrameState` poses | M6 |
| L4 execution | `Level4NetworkSimulation` schedule (constructor) → poses/metrics on demand | `Level4TripRecord`, `summary_metrics` | M1 |
| L5 init | adapter demand config → `passengers_demand.rou.xml` in fresh run dir → worker command (routes+stops+demand+detectors) | XML + config JSON in record | M4↔M5 |
| L5 execution | TraCI step → supervisors → snapshot (vehicles/persons/TLS/counters) → publish → viewer poll 40ms → stats + dynamic canvas (deferred during interaction) | frozen `LiveSimulationSnapshot` dataclasses | M4→M6/M7 |
| L5 persistence | finish merge: worker metrics + snapshot fields + `FinalizedPassengerSummary` + `run_directory` → SQLite record | `metadata.passenger_summary`, `available_metrics` | M4→M9 |
| Dashboard pipeline | record → `build_run_view` (classify → groups → artefact recompute for L5) → page cards/charts governed by `metric_status` | view dict (22 keys) | M8 |
| Completion/exports | Stop/horizon → finalize → callback → exact-run Results; JSON = verbatim record, CSV = view cards | JSON/CSV files | M9→M8 |

## 3. Integration boundaries & contracts (breaking-change surfaces)

| Contract | Producer | Consumers | Rule |
|---|---|---|---|
| `SimulationOutput` 7 keys + passenger/bus dict fields | M1 | M6 playback, M8 metrics, M9 capture | Additive only; key removal = breaking |
| `available_metrics["passenger_service"]` payload (L1–L3) | M1 via M9 observer | M8 view-model | Forward-only; old records → Unavailable |
| `LiveSimulationSnapshot` dataclass fields | M4 | M6/M7 viewer+adapter, M8 finish merge | Additive only |
| `PassengerStepObservation` channels (`None`=unavailable) | M4 worker | M5 tracker | Never fabricate 0 for missing channel |
| `metadata.passenger_summary` shape | M4 (`FinalizedPassengerSummary`) via M9 | M8 accounting/flow/findings | Frozen dataclass is the contract |
| `RunRecord` + SQLite `record_json` blob | M9 | M7/M8, exports | Schema versioned (`user_version`) |
| `build_run_view` dict (22 keys) + group card keys/order | M8 | M7 page, CSV export | Card key/order changes break CSV |
| Camera/renderer item-id stability | M6 | M10 tests | LOD must use state, not recreation |
| Finish callback `(run_id, status)` signature | M1/M4/M9 producers | M7 shell/pages | Never fire on workspace close |
| Profile hashes (net/stops SHA-256) | M2 | M3/M6/M10 | Change ⇒ baseline re-verification |

## 4. Member dependency matrix

| Member | Depends On | Provides To | Integration Points |
|---|---|---|---|
| 1 Engine/Modeling | 2 (route data), 4 (demand configs), 8 (metric defs) | 6, 8, 9 | `SimulationOutput`, L4 trip records |
| 2 Network/Infrastructure | 1 (route contract), 3 (TLS/detectors), 10 (hash gates) | 1, 3, 6 | Geometry files, profile hashes |
| 3 Traffic Control | 2 (net/TLS), 4 (worker loop) | 4, 6, 7 | Supervisor step API, phase plans |
| 4 Vehicles/Demand (traffic) | 2 (routes), 3 (supervisors), 5 (pax channels) | 5, 6, 7, 8, 9 | Snapshot dataclasses, counters |
| 5 Bus/Passenger | 1 (SimPy pax flow), 4 (observations), 8 (pax metrics) | 4, 8, 9 | Tracker contract, demand XML |
| 6 Visualization | 2 (geometry), 4 (snapshots), 7 (chrome) | 7, 8 | `render_dynamic_frame`, camera API |
| 7 UI/Application | 6 (rendering), 8 (Results content), 9 (callbacks/store) | All users/* | Navigation, lifecycle, callbacks |
| 8 Dashboard/Analytics | 1 (KPIs), 4/5 (L5 summaries), 9 (store) | 7 (page), 9 (exports) | `build_run_view` contract |
| 9 Data/Integration | All members | All members | Store, records, launchers, merge order |
| 10 QA/Validation | All members | All members (evidence) | Suites, baselines, smoke checklist |

## 5. Execution order (recommended)

1. **Contracts first (no code):** ratify F-01 passenger-default decision (M5+M7+M10) and
   F-02 cutoff decision (M5) — both are one-line policy choices that unblock tests/UI.
2. **Foundation:** M2 startup hash check (T-003) + M9 launcher/README (T-015/T-016/T-049),
   in parallel (independent).
3. **Correctness fixes:** M4 counter semantics (T-004/T-005) + M1 status semantics (T-008),
   each with unit tests (M10).
4. **Completeness:** M8 Comparison page (T-009/T-052) and M7 placeholder disposition (T-010);
   M8 artefact reason codes (T-017) before any export expansion (T-032).
5. **Verification campaigns:** live-SUMO smoke per supervisor (T-027/T-028), viewer-suite
   quarantine + signature re-capture (T-018/T-019), coverage baseline (T-029).
6. **Cleanup last:** dead-code/legacy disposition (T-013/T-014/T-020/T-031) only after
   1–5 stabilize contracts, so deletions don't churn interfaces mid-flight.

Independent tracks: M2 hash check, M9 README/launcher, M10 coverage config — start day one.
Coordination-heavy: F-01 (5+7+10), L5 finish-path changes (4+5+9), page work in `pages.py` (7+8).

## 6. Critical integration risks

- **`pages.py` is shared** by Members 7 and 8 (shell pages vs Results content) — sequenced
  merges or split ownership by class region, never parallel edits in the same region.
- **Finish-callback signature** is the single most connected contract (all levels → shell →
  Results). Changing it touches M1/M4/M7/M9/M10 simultaneously.
- **Snapshot dataclasses** (`LiveSimulationSnapshot` et al.) are consumed by viewer, adapter,
  dashboard traces, and finish merge — additive changes only.
- **Profile/hash changes** (M2) invalidate renderer baselines and supervisor detector bounds
  (M3/M6) — always re-run hash + geometry tests in the same change.
- **Artefact retention** (M9 policy) silently gates M8's historical analytics (Unavailable
  when run dirs are cleaned) — retention decisions are dashboard-visible.
- **Concurrent operator use:** the production store and `run_outputs/` grow while the desktop
  app is in use; audits/tests must keep tmp-store isolation (`tests/conftest.py` pattern) and
  never treat row counts as stable fixtures.
- **Coordinator:** Member 9 (Data/Integration) owns merge order and contract arbitration;
  Member 10 owns the evidence gate for each integration checkpoint.
