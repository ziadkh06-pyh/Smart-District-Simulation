# Smart District — V5-B1.0: Isolated Runner & `J5/J10` Pilot Preparation Report

**Mode:** Runner Lifecycle Hardening (`R1`), Controlled Live TCP Cleanup Verification, & Minimal `J5/J10` Adaptive Pilot Preparation (`zero` full-matrix runs; `zero` edits to E3, E4-J, V5-A, V5-B0, or protected files).  
**Pilot Directory:** `v5_adaptive_signals/v5_b1_pilot/`  
**Verdict:** **`V5-B1 PREPARATION PASS`**

---

## 1. Exact Deliverables Created (Strictly Inside `v5_b1_pilot/`)

| Artifact | Purpose |
|---|---|
| `sumo_traci_runner.py` | Explicit `subprocess.Popen` SUMO/TraCI runner implementing bounded `traci.close()` → `terminate()` → `kill()` escalation, `proc.poll() is not None` verification, pipe cleanup, and original exception preservation. |
| `j5_j10_adaptive_pilot.py` | Minimal deterministic 1 Hz adaptive controller governing `J5` & `J10` only (fixed `Y`/`AR`, `G_min`, `G_max`, `3 s` gap-out, `MaxWait=75 s` FIFO `Q_overdue`, `>80%` exit spillback cutoff, recoverable-fault `programID="0"` fallback, zero bus priority). |
| `j5_j10_detectors_template.add.xml` | `24` bus-stop-isolated E2 detectors (`[len-80 m, len]` approaches + `[0, 40 m]` exits) for `J5` & `J10`. |
| `test_j5_j10_pilot.py` | `6`-test static network conflict/bus-stop isolation + controller FSM unit test suite (`MockPilotTraCI`, no SUMO run). |
| `test_live_tcp_cleanup.py` | Controlled live SUMO/TraCI disconnection & `Popen` cleanup verification using disposable `disposable_tcp_test/` minimal network (zero E3/E4-J networks touched). |
| `outputs/live_tcp_cleanup_results.json` | Machine-readable PID, returncode, cleanup latency, and exception records from the live TCP suite. |
| `V5B1_PILOT_PREPARATION_REPORT.md` | This preparation report. |

---

## 2. R1 — Explicit SUMO Subprocess Cleanup Verification (`sumo_traci_runner.py`)

- Launches `sumo.exe` via `subprocess.Popen` (`sumo_traci_runner.py`), retains exact `proc` handle, and connects via `traci.init(port=use_port, numRetries=num_retries, label=conn_label)`.
- On any normal exit or supervisor/TraCI exception:
  1. Preserves `orig_exc` unchanged;
  2. Attempts `conn.close(wait=False)` inside `try/except`, capturing `close_error` rather than masking `orig_exc`;
  3. Escalates `proc.terminate()` (`timeout=3.0 s`) → `proc.kill()` (`timeout=3.0 s`) if `proc.poll() is None`;
  4. Closes `proc.stdout`/`proc.stderr` pipes cleanly and checks `terminated_verified = (proc.poll() is not None)` before returning `CleanupResult` (attached to `orig_exc.cleanup_result` before re-raising).

---

## 3. Live SUMO TCP Disconnection Test Results (`test_live_tcp_cleanup.py`)

- **Command:** `& "C:\Users\EL11_gazy\AppData\Local\Python\pythoncore-3.14-64\python.exe" "...\v5_b1_pilot\test_live_tcp_cleanup.py"`
- **Result:** **`Ran 3 tests in 64.918s — OK`** (`3/3` passed, zero warnings, disposable `disposable_tcp_test/disp.net.xml` only):

| Case | PID | Exception Preserved & Raised | `sup.connection_lost` (`losses`) | `terminated_verified` / `rc` | Escalation Path & `cleanup_elapsed_s` |
|---|---:|---|---:|---|---|
| `normal_clean_run` (`25.0 s`) | `8824` | None (clean finish) | `False (0)` | **`True`** / **`0`** | Clean `close()`, `terminate=False`, `kill=False` (`0.0685 s`) |
| `forced_live_socket_disconnect` (`_socket.close()` @ `t=10`) | `5416` | **`OSError`** (`WinError 10038`) | **`True (1)`** | **`True`** / **`1`** | Caught `close_error`, **`proc.terminate()`**, `kill=False` (**`0.0253 s`**) |
| `killed_sumo_process_disconnect` (`proc.kill()` @ `t=10`) | `11964` | **`ConnectionResetError`** (`WinError 10054`) | **`True (1)`** | **`True`** / **`1`** | Caught `close_error`, verified dead (`0.0001 s`) |

---

## 4. `J5/J10` Pilot Static & Unit Validation (`test_j5_j10_pilot.py`)

- **Command:** `& "C:\Users\EL11_gazy\AppData\Local\Python\pythoncore-3.14-64\python.exe" "...\v5_b1_pilot\test_j5_j10_pilot.py"`
- **Result:** **`Ran 6 tests in 0.008s — OK`** (`6/6` passed):
  - **Conflict Matrices & Protected Junctions (`test_01`):** `0` simultaneous conflicting greens/yellows in `J5` (`12` links, `4` green phases `{0,3,6,9}`) and `J10` (`12` links, `4` green phases `{0,3,6,9}`); `J3` (`95 s / offset=50`) and `J14` (`50 s / 6 links`) verified unchanged; all `12` approach detectors in `j5_j10_detectors_template.add.xml` verified strictly downstream (`pos > busStop.endPos`) of `BS02, BS08, BS12, BS15, BS20`.
  - **Controller Logic (`test_02`–`test_06`):** Verified `G_min=10/8 s`, `G_max=40/28 s`, `3 s` gap-out, `MaxWait=75 s` `Q_overdue` starvation preemption (`<= 95 s`), `> 80%` spillback cutoff, immutable `4/3 s` yellow + `2 s` all-red intervals, zero calls to `J3`/`J14`, recoverable `TraCIException` fallback to `programID="0"`, and immediate re-raise of `FatalTraCIError`.
  - *(Note: No full 40-run traffic simulation matrix executed; zero adaptive performance claims are made in V5-B1.0.)*

---

## 5. Integrity Verification

- **`30 / 30` protected files:** `0` SHA256 mismatches pre- and post-V5-B1.0.
- **Accepted E4-J supervisor (`v4_3_16_j14_hybrid_e4j/j14_clearance_supervisor.py`):** unchanged (`SHA256 = 2817dd3f8137448cd14ce2e1db499241f1dd759f277a6e335510eadc75d981f9`).
- **Hardened V5-B0 supervisor (`v5_b0_hardening/j14_clearance_supervisor_hardened.py`):** unchanged (`SHA256 = 1054248af08c23d02db66ed4670cb9ca0a8b10dce0ea41fda52f122a3c7f5446`).

---

**Final Verdict:** **`V5-B1 PREPARATION PASS`** *(stopping before the full adaptive matrix pending owner review).*
