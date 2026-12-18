# Project Task Master List — Backlog

Status legend: **Already Implemented** · **Partially Implemented** · **Not Implemented** ·
**Requires Verification** · **Recommended Improvement**.
Priority: P0 (blocks trust) > P1 (blocks completeness) > P2 (polish/debt).

| Task ID | Task Name | Description | Member | Subsystem | Status | Pri | Dependencies | Expected Deliverable | Acceptance Criteria |
|---|---|---|---|---|---|---|---|---|---|
| T-001 | Passenger-default contract decision | Resolve always-on viewer default vs `enable_passengers` param/test expectation (F-01) | 5 (7,10) | S06/S08 | Partially Implemented | P0 | — | Decision note + aligned code/test | Test `test_zzzzz...` green; default behaviour documented |
| T-002 | Live demand cutoffs | Decide/re-enable `respect_service_cutoffs` for live runs or document experiment (F-02) | 5 | S06 | Partially Implemented | P0 | T-001 | Config default + docs | No passenger spawns after last feasible bus, or explicit opt-in documented |
| T-003 | Startup profile hash check | Verify net/stops SHA-256 at mount/start, soft-fail banner (F-03) | 2 (10) | S04 | Not Implemented | P1 | — | Startup check + test | Corrupted profile detected in test without SUMO |
| T-004 | Collision counter semantics | Fix or relabel per-step halved collision counting (F-04) | 4 (8) | S03/S08 | Partially Implemented | P1 | — | Corrected counter or label | Unit test with sustained-collision fake series |
| T-005 | Car waiting-time fallback | Replace 0.0 fallback with unavailable propagation (F-04) | 4 | S03 | Partially Implemented | P1 | T-004 | `None` propagation + dashboard label | Missing channel renders "—", not 0 |
| T-006 | L1–L3 honesty labelling | UI/docs state L1–L3 share one linear engine; geometry is layout-only (F-05) | 1 (7) | S01/S08 | Partially Implemented | P1 | — | Label/doc change | Level descriptions match engine reality |
| T-007 | Intermediate-stop demand profile | Add validation profile exercising intermediate stops (F-06) | 5 (10) | S06 | Not Implemented | P2 | T-002 | New profile JSON + test | Queues/boardings occur at intermediate stops |
| T-008 | `unboarded` status semantics | Align statistics count with engine assignments or remove (F-07) | 1 | S01/S09 | Partially Implemented | P2 | — | Semantics fix + test | Counts match engine-produced statuses |
| T-009 | Scenario Comparison page | Implement comparison over persisted records or remove placeholder (F-08) | 8 (7) | S09 | Not Implemented | P1 | T-021 | Working page or removal | Two real records comparable; no disabled dead page |
| T-010 | Reports & Export page | Implement or remove placeholder inconsistent with working Results export (F-08) | 7 (8) | S08/S09 | Not Implemented | P1 | T-009 | Working page or removal | No dead "EXPORT DISABLED" surface |
| T-011 | J5/J10 mode label honesty | Show fixed-fallback state instead of always "Adaptive…" (F-09) | 3 | S05 | Partially Implemented | P2 | — | Label fix | Dashboard mode matches controller state |
| T-012 | Fallback TLS list completeness | Add J2 to fallback TLS_IDS path (F-09) | 3 (4) | S05 | Partially Implemented | P2 | — | Code fix + test | No-profile path displays J2 state |
| T-013 | Wire or archive analytics_viz | Library is tested but unwired; decide shell integration or archive (F-10) | 9 (8) | S09/S12 | Partially Implemented | P2 | T-009 | Decision + wiring/removal | No tested-but-dead library without note |
| T-014 | Wire or archive integration/scenarios | Legacy exporter + batch runner only used by demos/tests (F-10) | 9 | S12 | Partially Implemented | P2 | T-013 | Decision executed | Single export path documented |
| T-015 | Launcher consolidation + README | One canonical path documented; fix `run_project.ps1`; add root README (F-11) | 9 | S11 | Not Implemented | P1 | — | README + fixed/retired ps1 | Fresh-clone runbook verified by M10 |
| T-016 | SUMO prerequisite documentation | Document SUMO install/path wiring beyond requirements.txt (F-11) | 9 (10) | S11 | Not Implemented | P1 | T-015 | Setup section | New machine reaches L5 mount (no live run needed) |
| T-017 | Artefact-derived payload persistence | Persist L5 passenger-service derivation or surface reason codes (F-12) | 8 (9) | S09/S10 | Partially Implemented | P1 | — | Reason codes or stored payload | Missing artefacts explain themselves in UI |
| T-018 | Viewer suite quarantine/integration | Bring `test_v5_2d_viewer.py` under main isolation; split live-SUMO tests (F-13) | 10 | S11 | Partially Implemented | P1 | — | Suite layout + markers | Hermetic subset green without display/SUMO |
| T-019 | Dynamic signature re-capture | Review visual diff, then re-capture canonical hash or fix regression (F-13) | 10 (6) | S11/S07 | Requires Verification | P1 | T-018 | Diff report + hash/test fix | Signature test green with documented diff |
| T-020 | Dead-code cleanup pass | Remove/quarantine dead items inventoried in audit F-14 | 9 (all) | S12 | Partially Implemented | P2 | T-013, T-014 | Cleanup PR(s) | No behaviour change; suites green |
| T-021 | Store list limits | Paginate/limit `list_runs` in browse picker (unbounded today) | 9 | S10 | Not Implemented | P2 | — | Limited query + UI note | Picker stays responsive with large stores |
| T-022 | Worker metrics bounds | Cap step-duration series; aggregate incrementally (F-16) | 4 | S03 | Partially Implemented | P2 | — | Bounded storage | Long-run memory flat in test |
| T-023 | StatusPill error tone | Add "error" tone mapping (failed runs currently neutral) (F-15) | 7 | S08 | Not Implemented | P2 | — | Tone added + test | Failed pill renders error colours |
| T-024 | Post-stop double render | Avoid rendering newest record then overwriting on exact-run arrival | 7 | S08 | Partially Implemented | P2 | — | Single render | No flash of wrong run (test/logic) |
| T-025 | Registry metadata cleanup | Fix L5 module_name/internal_id prose; drop stale default status | 7 (9) | S08 | Partially Implemented | P2 | — | Registry tidy | Fields are identifiers or removed |
| T-026 | L4 layover enforcement decision | Enforce MIN_LAYOVER in schedule or remove claim (audit §6/F-08-L4) | 1 | S02 | Partially Implemented | P2 | — | Decision + code/test | Layover ≥10 min or constant documented as report-only |
| T-027 | Live SUMO smoke evidence | One short supervised run per supervisor profile with cleanup proof | 10 (3,4) | S11/S03 | Requires Verification | P1 | T-018 | Run report (manual) | XML artefacts + cleanup verified, recorded |
| T-028 | Mock-fidelity review | Audit fake-TraCI assumptions vs real SUMO semantics (stage indices etc.) | 10 (4,5) | S11 | Requires Verification | P1 | T-027 | Findings note | Known mismatches listed with owners |
| T-029 | Coverage configuration | Add pytest coverage config/reporting (none exists) | 10 | S11 | Not Implemented | P2 | — | Config + baseline report | Coverage % per subsystem published |
| T-030 | Render perf budget | Measure transform flush + static rebuild timings; set budget | 6 (10) | S07 | Requires Verification | P2 | — | Timing note + budget test idea | Numbers recorded; regressions detectable |
| T-031 | Legacy V2 disposition | Archive or remove V2 stack + matplotlib stills (F-14) | 6 (9) | S12 | Partially Implemented | P2 | T-020 | Decision executed | One V1 path remains canonical for L1–L4 |
| T-032 | Export completeness decision | Include or explicitly exclude passenger-service/bus tables in CSV/JSON | 8 (9) | S09/S10 | Partially Implemented | P2 | T-017 | Documented contract | UI export text matches file contents |
| T-033 | Demand continuity validation | Departed = end-state sum check on recorded L5 runs (reconciliation) | 5 (10) | S06 | Already Implemented | P1 | — | Existing tracker gates | `reconciliation_complete` true on sampled runs |
| T-034 | SimPy engine determinism | Same-seed identical output regression | 1 (10) | S01/S11 | Already Implemented | P1 | — | Existing tests | Determinism tests green |
| T-035 | L4 fulfilment honesty | Passenger metrics remain None/Not simulated everywhere | 1 (8) | S02/S09 | Already Implemented | P1 | — | Existing tests | No fabricated occupancy (test_level4_occupancy) |
| T-036 | Classification artefact rule | Genuine L4 iff model marker; artefacts excluded not deleted | 8 (10) | S09 | Already Implemented | P1 | — | Existing tests | Polluted records excluded with notice |
| T-037 | Post-stop navigation contract | Exact-run open, close-suppression, Back preservation | 7 (9) | S08/S10 | Already Implemented | P1 | — | Existing tests | test_post_stop_results green |
| T-038 | Continuous demand generator | Poisson per-line/origin with t_safe cutoffs (library) | 5 | S06 | Already Implemented | P1 | T-002 | Existing tests | Determinism + cutoff tests green |
| T-039 | Tracker reconciliation | Conservation gating, residual walking, unknown≠zero | 5 | S06 | Already Implemented | P1 | — | Existing tests | Tracker suite green incl. scale tests |
| T-040 | RunStore immutability/recovery | Terminal immutable, orphan recovery, schema guard | 9 | S10 | Already Implemented | P1 | — | Existing tests | test_run_persistence green |
| T-041 | SUMO artefact analytics | Personinfo-derived waiting/journey/bus metrics with cross-checks | 8 (5) | S09 | Already Implemented | P1 | T-017 | Existing tests | Attr-vs-stage diff 0.0 on sampled runs |
| T-042 | Renderer item-reuse invariant | IDs stable across LOD/zoom state flips | 6 (10) | S07 | Already Implemented | P1 | T-019 | Existing tests | Zoom-LOD id test green |
| T-043 | Canonical profile hashes | E3/E4-J + all profiles match pinned SHA-256 | 2 (10) | S04 | Already Implemented | P1 | T-003 | Existing tests | verify_profile_hashes true |
| T-044 | Supervisor unit hardening | Fake-TraCI supervisor suites (J14/J2/J5-J10) | 3 (10) | S05/S11 | Already Implemented | P1 | T-027 | Existing tests | Hardening suites green |
| T-045 | Interaction deferral (perf) | Dynamic redraws paused during pan/zoom, render on settle | 6 (7) | S07/S08 | Already Implemented | P2 | — | Landed perf pass | Toggle/settle verified headlessly |
| T-046 | Camera tag deferral (perf) | tag_raise only on structural change; 33ms transform debounce | 6 | S07 | Already Implemented | P2 | — | Landed perf pass | Viewer suite green |
| T-047 | Tree LOD state pattern | Shadow/highlight hidden <0.6 scale, canopy always | 6 | S07 | Already Implemented | P2 | — | Landed perf pass | Item-id stability test green |
| T-048 | Fresh-clone verification | Clean-machine setup from README (post T-015/T-016) | 10 (9) | S11 | Requires Verification | P1 | T-015, T-016 | Checklist run | Documented steps succeed |
| T-049 | Root README | Canonical entry, levels, SUMO prerequisite, test commands | 9 | S11 | Not Implemented | P1 | T-015 | README.md | Newcomer reaches Home screen unaided |
| T-050 | Data canonicalisation note | Document assumption_profile (live) vs root data/*.json (pending placeholders) | 9 (2) | S04/S10 | Partially Implemented | P2 | T-049 | README section | No contributor edits wrong JSON set |
| T-051 | KPI provenance table | Every displayed metric → source field/file → level | 8 | S09 | Partially Implemented | P2 | T-017, T-032 | Table in docs | Auditable metric map published |
| T-052 | Comparison data contract | Define comparison inputs from RunRecords before building page | 8 (9) | S09 | Not Implemented | P1 | T-009, T-021 | Contract note | Page spec approved before UI work |
| T-053 | Artefact retention policy | How long run_outputs kept; effect on historical analytics | 9 | S10 | Not Implemented | P2 | T-017 | Policy note | Users know when metrics become Unavailable |
| T-054 | Performance regression guardrails | Item-count/timing smoke checks for renderer | 6 (10) | S07/S11 | Recommended Improvement | P2 | T-030 | Smoke checks | Perf regressions caught in review |
| T-055 | Accessibility/keyboard pass | Keyboard navigation & focus visibility audit (never assessed) | 7 | S08 | Not Implemented | P2 | — | Audit note | Findings recorded (scope may be P2) |
