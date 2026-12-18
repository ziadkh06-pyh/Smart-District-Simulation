# Smart District — V5-B0 / V5-B0.2: Isolated `J14` Supervisor Code Hardening Report

**Mode:** Isolated Code Hardening & Deterministic Unit/Regression Verification ONLY (`zero` SUMO/`netconvert`/live TraCI runs; `zero` edits to `v4_3_16_j14_hybrid_e4j/`, `v4_3_8_accepted_baseline/`, `v5_adaptive_signals/V5A_*`, or any of the `30` protected files).  
**Hardening Directory:** `v5_adaptive_signals/v5_b0_hardening/`  
**V5-B0.2 Verdict:** **`V5-B0.2 PASS`**

---

## 1. Exact Files Modified / Verified & Immutable Originals

- **Isolated Files Inside `v5_adaptive_signals/v5_b0_hardening/`:**
  1. `j14_clearance_supervisor_hardened.py` — Hardened isolated `J14` 7-state clearance supervisor (including V5-B0.2 M1 & M2 remediations).
  2. `test_j14_supervisor_hardening.py` — `14`-test focused fault-injection, boundary, cycle-reset, and E4-J regression suite (`MockTraCI`, zero SUMO execution).
  3. `V5B0_CODE_HARDENING_REPORT.md` — Updated hardening record.
- **Unmodified E4-J Original:** `v4_3_16_j14_hybrid_e4j/j14_clearance_supervisor.py` verified unchanged (`SHA256 = 2817dd3f8137448cd14ce2e1db499241f1dd759f277a6e335510eadc75d981f9`).

---

## 2. Exact Code Changes & Source Line References (`j14_clearance_supervisor_hardened.py`)

| Remediation / Hardening Item | Original / Audit Gap | Exact Change & Line Reference (`j14_clearance_supervisor_hardened.py`) |
|---|---|---|
| **M1 — Enforced Connection-Loss Abort** | V5-B0 swallowed `FatalTraCIError` after logging | `_is_connection_error` (`L106–112`) classifies `FatalTraCIError`, `ConnectionError`, `BrokenPipeError`, `EOFError`, `OSError`. `_handle_connection_loss` (`L321–336`) logs `TRACI_CONNECTION_LOST` (`CLIENT_DISCONNECTED_ABORT_REQUIRED`), records the fail-closed trace row (`phase_after=-1`, `ryg_after="UNKNOWN"`, `release_cmd=0`), sends **zero** commands over the dead socket, and **re-raises the original exception** from top-of-step reads (`L354–365`), `_read_sensors` (`L399–409`), and `P1_ALLRED_PHASE` commands/verification (`L551–557`). Top-of-step guard (`L340–341`) also refuses any call after `connection_lost == True`. |
| **M2 — Preserve `last_known_phase` Across Transient Faults** | Failed `Phase 8` read wrote `prev_phase_seen = -1`, skipping `Phase 8 → Phase 0` cycle reset | Added `last_known_phase: int = -1` (`L86`), updated in `_append_trace_and_snapshot` (`L282–285`) **only** when `phase_after >= 0` or `phase_before >= 0` (never overwritten with `-1`). Cycle rollover (`L371–375`) uses `phase_before == P1_GREEN_PHASE and self.last_known_phase != P1_GREEN_PHASE` so `Phase 8 → Phase 0` reliably resets `sensor_stuck_fault_cycle` and `committed_buses_in_cycle` even after a transient `Phase 8` fault. |
| **Guarded TLS Reads, Commands & Verification** | E4-J `L158–159`, `L191–195`, `L292`, `L319` unguarded | Top-of-step `getPhase`/`getRYG` (`L346–369`), `_safe_verify_tls_state` (`L210–221`), `_safe_hold_allred` (`L223–237`), and `_try_release_p2` (`L239–263`). Recoverable `TraCIException` fails closed to `S6_STALL_SAFE_HOLD`, never reuses stale reads, marks `release_cmd=False`, and checks `ph_after == P2_GREEN_PHASE`. |
| **Multi-Bus Per-Cycle Commitment Logging** | E4-J `L214–219` suppressed 2nd bus in same `P1` cycle | Per-cycle set `committed_buses_in_cycle` (`L87`, cleared in `_reset_cycle_flags` `L129`); `L418–429` logs each distinct `smart_bus` entering `:J14_3_0` once per cycle with `bus_id`, `cycle`, `junction`. |

---

## 3. Focused Fault, Remediation & Regression Test Results (`14 / 14 PASS`)

- **Command Executed:**  
  `& "C:\Users\EL11_gazy\AppData\Local\Python\pythoncore-3.14-64\python.exe" "c:\Users\EL11_gazy\OneDrive\Desktop\modeling_project_viz_v2_fixed\modeling project\smart_district_sumo\v5_adaptive_signals\v5_b0_hardening\test_j14_supervisor_hardening.py"`
- **Result:** **`Ran 14 tests in 0.003s — OK`** (`14/14` passed, `0` failures, `0` errors):

| Test | Condition Covered | Outcome & Verified Assertion |
|---|---|---|
| `test_01` | Transient `getPhase()` failure at `ar=3` | **PASS** — `S6_STALL_SAFE_HOLD`, `release_cmd=False`, `traci_read_faults=1`. |
| `test_02` | Transient `getRedYellowGreenState()` failure | **PASS** — `release_cmd=False`, `junction="J14"`, logged cleanly. |
| `test_03` | `setPhase(P2)` `TraCIException` | **PASS** — `release_cmd=False`, `in_p1_allred=True`, `traci_command_faults=1`, guarded hold attempted. |
| `test_04` | Post-`setPhase` verify failure + recovery (`t=22`) | **PASS** — `t=21` fail-closed (`UNKNOWN`), `t=22` verifies actual `P2` release (`phase=3`, `S4`) and normal `P2` continuation. |
| `test_05` | `MockFatalTraCIError` connection loss | **PASS (Mock)** — `TRACI_CONNECTION_LOST` & trace row recorded, zero `setPhase` sent over dead socket, **re-raises `MockFatalTraCIError`** (and blocks subsequent `step()`). |
| `test_06` | Recovery after transient `getPhase()` fault | **PASS** — `t=21` blocked, `t=22` safe release (`phase=3`). |
| `test_07` | Recovery after `setPhase()` fault | **PASS** — `t=21` blocked, `t=22` retries & releases (`phase=3`). |
| `test_08` | Multi-bus (`B3_1`, `B3_2`) in Cycle 1 | **PASS** — both logged `[('B3_1', 1), ('B3_2', 1)]`, holds `rrrrrr` until second bus rear `>= 3.00 m` (`3.20 m`). |
| `test_09` | Duplicate suppression & multi-cycle rollover | **PASS** — logs `[('B3_1', 1), ('B3_1', 2)]` cleanly. |
| `test_10` | Stale/unavailable or `det_exit=0` only | **PASS** — `release_cmd=False` for `:J14_3_0` occ, `rear=2.999 m`, and sensor read failure. |
| `test_11` | E4-J regressions (`50s` cycle, stall, `S5`, boundary) | **PASS** — full behavioral parity (`2.999 m` denied → `3.000 m` released; stall `S6`; stuck-occ `S5` at `15 s`). |
| `test_12` | **`Phase 8 → Phase 0` transient fault cycle reset (M2)** | **PASS** — `last_known_phase` preserved at `8`, Cycle 2 resets `sensor_stuck_fault_cycle` & `committed_buses_in_cycle`, re-logs `B3_1` on Cycle 2. |
| `test_13` | **`setPhaseDuration()` failure & recovery** | **PASS** — `traci_command_faults=1`, fail-closed at `t=20`, recovers & releases at `t=21`. |
| `test_14` | **Phase mismatch after `setPhase()`** | **PASS** — `getPhase() == 2` after `setPhase(3)` sets `traci_verify_faults=1`, keeps `in_p1_allred=True`, blocks release until `t=22` verified `phase=3`. |

---

## 4. Connection-Loss Operational Semantics & Limitations

- **Enforced Runner Abort:** Once `FatalTraCIError`, `ConnectionError`, `BrokenPipeError`, `EOFError`, or `OSError` occurs, the Python client cannot command SUMO to hold all-red or revert to fixed-time over the closed socket; the supervisor immediately re-raises the exception so the external runner terminates the simulation process.
- **Live SUMO TCP Socket Disconnection Test:** **`NOT TESTED`** (SUMO and live TraCI runs are prohibited in V5-B0.2). Recommended as a single smoke check in V5-B1.

---

## 5. Integrity Verification

- **`30 / 30` protected files:** `0` SHA256 mismatches pre- and post-V5-B0.2.
- **Original E4-J supervisor (`v4_3_16_j14_hybrid_e4j/j14_clearance_supervisor.py`):** unchanged (`SHA256 = 2817dd3f8137448cd14ce2e1db499241f1dd759f277a6e335510eadc75d981f9`).

---

**Final Verdict:** **`V5-B0.2 PASS`**
