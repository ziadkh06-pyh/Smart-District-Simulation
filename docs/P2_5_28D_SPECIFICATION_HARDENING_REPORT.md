# P2.5.28D — Specification Hardening Report (Documentation Only)

**Result: all five P2.5.28C findings (F-5a…F-5e) incorporated into `docs/P2_5_28B_CONSERVATIVE_PER_STOP_CUTOFF_SPECIFICATION.md`. No cutoff value, rate, formula, or expected-total figure changed. Documentation-only phase: no application code, tests, configuration, databases, routes, stops, network geometry, signals, or baselines modified; SUMO/TraCI not launched; no simulation or passenger generation run.**

## 1. Finding → exact documentation change map

| Finding | Spec location(s) amended | Exact change |
|---|---|---|
| **F-5a** Margin rationale | §1 definitions table (Last safe generation time row); §2 “Why this is conservative” paragraph; §5 accumulation bullet | Margin `M` now expressly stated to protect against **walking-time and passenger-insertion variability beyond `W`** — explicitly *not* free-flow pass-time estimation error (one-sided-safe: real passes are never earlier than `t_ff` under A1). §2 paragraph rewritten to remove any implication that `M` absorbs pass-time estimation error; §5 bullet now attributes residual accumulation risk only to walk/insertion variability beyond `W+M` |
| **F-5b** Stable origin indexing | §4 algorithm comment + new bullet | Pseudocode now annotates `origin_idx` as index from the **full unfiltered** `LINE_STOPS[L]` sequence; new bullet mandates: excluding an origin removes only its stream and must never renumber others (mid-sequence insertion is a config-version change, not an exclusion side-effect) |
| **F-5c** Duplicate-edge handling | §1 (new paragraph after the `dist(s,L)` definition) | Documents the current **first-occurrence rule**, records that it is unambiguous today (routes verified unique-edged in P2.5.28C: B1 20/20, B2 12/12, B3 8/8), and requires **route-order-aware occurrence selection** for any future repeated edge — ambiguous matches are excluded as unreliable (§7), never guessed |
| **F-5d** Degenerate distances & seed bounds | §6 validation sentence; §7 exclusion paragraph | Origins with **`dist(s,L) = 0`** (or a path with no positive-length edge) are now explicitly excluded with reason `degenerate_zero_distance` in `excluded_origins` metadata; seed configuration range defined and validated as **`seed ∈ [0, 2³¹−1]`** (out-of-range rejected, never clamped — injectivity of the mixing formula is retained, sanity bound added) |
| **F-5e** Reproducibility scope | §8 (new paragraph) | Byte-identical guarantee explicitly scoped to the **pinned Python/runtime environment**; `expovariate`/`randint` are not promised cross-version bit-for-bit equivalence; acceptance hash tests belong in the pinned environment with the runtime version recorded in generation metadata. Determinism within scope is unchanged and not weakened |

Header status line of the specification also updated to record the P2.5.28D hardening and that no values changed.

## 2. Values unchanged — confirmation

- **All 25 per-origin cutoff values unchanged:** the spec's worked examples (BS01 342 s, BS05 431 s, BS09 543 s, B2 BS03 420 s, BS17 589 s, B3 BS04 895 s at B=120 s) were not edited; an independent recomputation this phase (static route/net/stop XML only) reproduced **25 origins** with expected generation **45.55** (B1 14.65 + B2 15.88 + B3 15.03), identical to P2.5.28C's independent values and the spec's ≈45.
- **Rates unchanged:** provisional B1/B2 2.0, B3 1.0 passengers/minute retained verbatim (still labelled provisional/unvalidated).
- **Formulas unchanged:** `t_safe = t_ff^last − (W+M)`, κ_low/κ_hi separation, profile slicing, seed-mixing formula, exclusion/fail-fast semantics — only explanatory/hardening text around them was amended. No safety condition was weakened; F-5b/F-5d strictly tighten behaviour descriptions.

## 3. Confirmations

- **Documentation-only:** the sole files created/modified in this phase are `docs/P2_5_28B_…SPECIFICATION.md` (five text amendments above) and this report. No application code, tests, configuration, demand files, routes, stops, network geometry, signals, or baselines were modified.
- **Database:** no writes or schema changes; final read-only check: **47 rows, integrity `ok`** — unchanged during this task (count was already 47 at P2.6.0; no DB access was needed for the hardening beyond that check).
- **No SUMO/TraCI launch, no simulation, no passenger generation** (recomputation was static XML arithmetic in memory; nothing written to the project tree except the two documents).
- Canonical repository untouched.

**Stop condition honoured:** documentation hardening complete; awaiting explicit human approval before any P2.5.29 implementation. The specification as hardened remains **CONSERVATIVE CUTOFF DESIGN READY FOR HUMAN APPROVAL — NOT IMPLEMENTED**.
