# Smart District — V5-B1.6 Formal J2 Validation Acceptance Record

**Status:** **`FORMALLY ACCEPTED (ISOLATED V5-B1.6 VALIDATION — NOT PROMOTED)`**  
**Scope:** Isolated `J2` 3-phase protected signalization ([smart_district_j2_proto.net.xml](smart_district_j2_proto.net.xml), `SHA256 = f67d2870988a9f985ac61af7857316df2ba514dc1b68bc17b2f35a850d323049`) + hardened 7-state `J2ClearanceSupervisor` ([j2_clearance_supervisor.py](j2_clearance_supervisor.py), `SHA256 = 80e5e6f7b3a99d378b206e91a9d8ab51f1d514cfbd2634e0178e28f434d496a7`) + `V5` adaptive `J5/J10` (`V5AJ5J10Supervisor`).

---

## 1. Independent Audit & Pre-Execution Gates
- **Independent V5-B1.6 Audit Verdict:** **`PASS`** (`10 / 10` audit checks passed, **`0` discrepancies**).
- **Pre-Execution Gates:**
  - `30 / 30` protected SHA256 hashes verified unchanged (`mismatches = []`).
  - `16 / 16` unit & fault-injection tests passed (`test_j2_supervisor_hardening.py`).
  - F1 live SUMO regression passed (`test_f1_live_sumo_regression.py` → `f1_live_regression/f1_live_result.json`, `pid = 10324`, `terminated_verified = True`).

---

## 2. Full 80-Run Matrix Evidence (`40` Pairs: `S1–S4` × `10` Seeds `42..909`)
- **Completion & Process Cleanup:** `80 / 80` runs completed to `t = 7200.00 s` (`aborted = False`, `terminated_verified = True` for `80 / 80`, `0` lingering `sumo.exe` processes).
- **Safety Gates (`80 / 80` Raw SUMO Outputs):**
  - `collisions = 0`, `teleports = 0`, `bus_reroutes = 0`, `incomplete = 0` (`100.0%` trip completion), `errors = 0`, `warnings = 0`.
  - `J2 / J5 / J10 / J14` supervisors: `0` unsafe releases, `0` skipped transitions, `0` sensor/stall/TraCI faults, `0` fallbacks; `J2` `min_rear_at_release_m = 7.88 m >= 3.00 m`.
- **Paired Performance Summary (`Baseline Fixed-Time` vs. `Adaptive J5/J10`):**
  - **S1:** Car duration `-14.24%`, Car P95 `-13.52%`, Car wait `-40.82%`; `B1/B2/B3` `-3.54% / -4.30% / -9.41%`.
  - **S2:** Car duration `-13.10%`, Car P95 `-13.03%`, Car wait `-36.60%`; `B1/B2/B3` `-4.62% / -4.66% / -6.87%`.
  - **S3:** Car duration `-12.21%`, Car P95 `-12.78%`, Car wait `-32.25%`; `B1/B2/B3` `-3.19% / -3.60% / -5.13%`.
  - **S4:** Car duration `-10.98%`, Car P95 `-11.40%`, Car wait `-28.70%`; `B1/B2/B3` `-5.86% / -3.56% / -2.53%`.

---

## 3. Preserved Artifacts & Non-Promotion Boundary
- **Preserved Raw Artifacts:** `full_matrix_outputs/` (`80` run directories + `v5_b1_6_full_matrix_results.json`), `reconcile_v5_b1_6.py`, `f1_live_regression/`, `targeted_outputs/`, `test_j2_supervisor_hardening.py`.
- **Protected Hashes:** `30 / 30` protected files verified unchanged (`mismatches = []`, `pass = True`).
- **Baseline Boundary:** Accepted E3/E4-J baseline, V5-B0, V5-B1, `v5_visual_preview`, `v5_2d_viewer`, and `R14` remain unmodified and unpromoted.
