# Smart District — V5-R14-SCURVE Formal Acceptance Record

**Acceptance Status:** **ACCEPTED WITH DOCUMENTED FINDINGS (ISOLATED VARIANT ONLY)**  
**Scope:** `v5_r14_scurve_j2_variant/` (`j2_r14_scurve` vs `j2_accepted`)  
**Basis:** Completed 80-run comparative validation matrix (`S1–S4`, seeds `142–151`) and independent raw-XML audit.

---

## 1. Accepted Isolated Artifacts & Integrity

| Artifact | Path | SHA256 |
| :--- | :--- | :--- |
| Compiled S-Curve Network | `smart_district_j2_r14_scurve.net.xml` | `9ac10f14c4a34f5aac2053caf1365b36432f8a2feed30464d9520ed237bd2d66` |
| Isolated Bus Stops (`BS22` `212.03–227.03`) | `busStops_j2_r14.add.xml` | `294f6c2a06641ba6f795882807ffef008d5b934c8de8c305d5e4ef2df1facfa7` |
| Matrix Runner | `run_r14_80_matrix.py` | — |
| Detector Alignment Unit Tests | `test_r14_detector_alignment.py` | — |
| Master Results JSON | `full_matrix_outputs/r14_80_matrix_results.json` | — |

- **Detector Alignment (`det_J2_app_R14`):**
  - `j2_accepted`: `pos="387.40"`, `endPos="432.40"` (`45.00m` stop-line-flush coverage)
  - `j2_r14_scurve`: `pos="391.51"`, `endPos="436.51"` (`45.00m` stop-line-flush coverage)
- **Protected Baseline Hashes:** `30/30` unchanged (`verify_e4j_artifacts.verify_protected_hashes()`).
- **Non-Promotion:** Baseline files, accepted `v5_b1_2_j2_prototype` files, and `v4_3_8_accepted_baseline` remain unmodified and unmerged.

---

## 2. Verified 80-Run Evidence Summary

- **Matrix Coverage:** `40` paired comparisons / `80` completed runs (`S1–S4`, seeds `142–151`, `aborted = false`).
- **Independent Raw-XML Audit:** `0` discrepancies across `summary.xml`, `collisions.xml`, `tripinfo.xml`, `stopinfo.xml`, `fcd.xml.gz`, `sumo.log`, `j2_detectors.add.xml`, `metrics.json`, and `r14_80_matrix_results.json`.
- **Safety & Completion (40 runs per arm):**
  - Collisions: `0` (`j2_accepted`: `0`; `j2_r14_scurve`: `0`)
  - Teleports: `0` (`j2_accepted`: `0`; `j2_r14_scurve`: `0`)
  - Bus reroutes: `0` (`j2_accepted`: `0`; `j2_r14_scurve`: `0`)
  - Unfinished vehicles: `0` (`100%` completion across all 80 runs)
  - SUMO log errors / warnings: `0` / `0`
- **`BS22` Docking:** `10` dockings per run (`10–10`) and `25.0s` mean dwell in every run (`80/80`).
- **Supervisors (`J2` & `J14`, 40 runs per arm):**
  - `J2ClearanceSupervisor`: `0` holds, `0` unsafe releases, `0` TraCI faults/connection losses, `min_rear_at_release_m = 7.88m` (both arms).
  - `J14ClearanceSupervisor`: `0` holds, `0` unsafe release attempts blocked.
- **Process Cleanup:** `terminated_verified = true` for `80/80` runs; `0` active SUMO processes after completion.
- **`S4` Bus-Duration Assessment (10 seeds, `142–151`):** No systematic regression:
  - `B1`: mean `+0.20%`, median `+0.01%`, SD `1.43%`, range `[-1.83%, +2.75%]`
  - `B2`: mean `-0.59%`, median `-0.40%`, SD `1.84%`, range `[-3.91%, +2.55%]`
  - `B3`: mean `-0.33%`, median `-0.20%`, SD `1.71%`, range `[-2.49%, +2.56%]`

---

## 3. Mandatory Documented Findings & Scope Limitations

1. **R14 Hard-Braking Events (`2` in `j2_r14_scurve` vs `4` in `j2_accepted`):**
   - `S2 seed=149`: `R14_J2_J3_0` at `pos=436.21m`, `4.51 m/s²`
   - `S3 seed=143`: `R14_J3_J2_0` at `pos=435.93m`, `4.55 m/s²`
   - Both events occurred within `0.6m` of the downstream junction stop line (`436.51m`), with zero mid-curve hard-braking events. Zero hard braking on `R14` is **not** claimed.
2. **No Material General Traffic-Performance Improvement:**
   - Paired private-car mean travel-time deltas were neutral (`S1: -0.02%`, `S2: +0.18%`, `S3: -0.14%`, `S4: +0.24%`). The S-curve geometry preserves rather than improves general traffic performance.
3. **Envelope Limitation:**
   - Acceptance applies strictly to the tested scenarios (`S1–S4`), seeds (`142–151`), and configurations (`smart_district_j2_r14_scurve.net.xml`, `busStops_j2_r14.add.xml`, `det_J2_app_R14` at `391.51–436.51`, and the `J2`/`J14`/`V5AJ5J10` supervisors). No universal safety claim is made beyond the tested envelope.
