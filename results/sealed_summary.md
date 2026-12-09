# Sealed Held-Out Evaluation Summary (Seeds 101 to 130, n=30)

- **Git tag:** `freeze-v2` (tag object `71eb1816c37284a44e47af10d64ed134eb2707a6`, commit `f8c73f66bab3bd28b2a3b2ede7985e9ca42418f8`)
- **Held-out spec:** `docs/heldout-family-spec.md` (938 bytes, sha256 `d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`)
- **Pre-registration:** `docs/PREREG.md` including Amendment 1 (sha256 `1fac94cdf4b9074f1f024c36fb0aa1962d04d35b4f32a50e22864981646aa8a4`, logged in `docs/prereg-log.txt`)
- **Evaluation history:** An initial sealed run on `freeze-v1` had contaminated Arm D numbers because Arm A and Arm D shared the `rta-{run_id}-patterns` Meko datapack (`results/sealed_run1_contaminated_D.md` preserves that output for audit transparency). After fixing cross-arm datapack isolation (R1), making the 40% exact-ID drop an explicit `simulated_retrieval_miss_rate` flag set to `0.0` for headline runs (R3), and switching to opaque event IDs (R5), the amended protocol was tagged `freeze-v2` and evaluated on sealed seeds `101..130` against a fresh local open-source Meko `1.20261207.0` instance and local PostgreSQL 16 (wall time `8m 14s`). Evaluation code is unchanged since `freeze-v2`.
- **Reproducibility notes (N7 & F5):**
  - The `freeze-v2` sealed numbers below reproduce **only from the `freeze-v2` git tag** (`f8c73f66bab3bd28b2a3b2ede7985e9ca42418f8`, tag `71eb1816`). Later commit `0cc961f` (N6) added an RNG tie-break for same-minute event timestamps in `src/rta/generator.py`, which changed event ordering (for example, seed 101 canonical world SHA-256 prefix is `d12cc1764deae21c` at `freeze-v2` vs `7196fe972e73ece8` at HEAD).
  - Local Meko semantic search is also slightly non-deterministic (~4 action differences out of 3,125 decisions between identical runs on the same seed). Whole-seed bootstrap CIs reflect variance across the 30 seeds of one sealed run; a rerun can move individual seeds by a few decisions.
- **Note:** Attacks are synthetic and author-written; these numbers demonstrate the memory mechanism under controlled conditions and are not an industry benchmark. No sealed ground-truth event files are committed.

## 1. Replay Lane Primary Metrics (Seeds 101 to 130, n=30; 360 attacks, 150 of them unseen `mfa_fatigue`)

| Arm | Overall Recall (95% CI) | Reuse Recall H1 (95% CI) | Rotation Recall H2 (95% CI) | Held-Out `mfa_fatigue` Recall (95% CI) | Benign Step-Ups / 100 (95% CI) |
|---|---|---|---|---|---|
| **A (shared Meko)** | 0.933 [0.922, 0.944] | 0.733 [0.689, 0.778] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.000 [0.000, 0.000] |
| **B (isolated Meko)** | 0.531 [0.492, 0.569] | 0.256 [0.189, 0.333] | 0.622 [0.574, 0.670] | 0.833 [0.780, 0.887] | 0.000 [0.000, 0.000] |
| **C (table only SQLite)** | 0.250 [0.225, 0.275] | 0.733 [0.689, 0.778] | 0.089 [0.059, 0.118] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] |
| **D (local Postgres stand-in)** | 0.933 [0.922, 0.944] | 0.733 [0.689, 0.778] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.000 [0.000, 0.000] |
| **A (shared Meko, 0.40 sim miss gate)** *(sensitivity)* | 0.933 [0.922, 0.944] | 0.733 [0.689, 0.778] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.000 [0.000, 0.000] |

## 2. Paired Differences (Whole-Seed Bootstrap, 2,000 Resamples)

| Comparison | Reuse Diff H1 (95% CI) | Rotation Diff H2 (95% CI) | Overall Diff (95% CI) | Held-Out `mfa_fatigue` Diff (95% CI) |
|---|---|---|---|---|
| `A_minus_C` | 0.000 [0.000, 0.000] | +0.911 [0.881, 0.941] | +0.683 [0.661, 0.706] | +1.000 [1.000, 1.000] |
| `D_minus_C` | 0.000 [0.000, 0.000] | +0.911 [0.881, 0.941] | +0.683 [0.661, 0.706] | +1.000 [1.000, 1.000] |
| `A_minus_B` | +0.478 [0.400, 0.567] | +0.378 [0.330, 0.426] | +0.403 [0.367, 0.444] | +0.167 [0.113, 0.220] |
| `D_minus_A` | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] |
| `A_gated_minus_C` *(sensitivity)* | 0.000 [0.000, 0.000] | +0.911 [0.881, 0.941] | +0.683 [0.661, 0.706] | +1.000 [1.000, 1.000] |

## 3. Pre-Registered Bar Verdicts

- **FAR guardrail (<= 1.0 benign step-up / 100 benign accounts):** **PASS** on all arms (`0.000 [0.000, 0.000]`, including the `phone_replacement` look-alike).
- **H1 (C matches or beats A on `identifier_reuse`):** **PASS (exact tie)** (`C = 0.733 [0.689, 0.778]` vs `A = 0.733 [0.689, 0.778]`; `A - C = 0.000 [0.000, 0.000]`).
- **H2 (A and D beat C on rotation/behavior change and held-out `mfa_fatigue`, 95% CI > 0):** **PASS** on both slices (`A - C = +0.911 [0.881, 0.941]` on rotation, `+1.000 [1.000, 1.000]` on `mfa_fatigue`; `D - C = +0.911 [0.881, 0.941]` on rotation, `+1.000 [1.000, 1.000]` on `mfa_fatigue`).
- **Shared vs isolated (`A - B`):** **PASS** (`+0.167 [0.113, 0.220]` on `mfa_fatigue`, `+0.403 [0.367, 0.444]` overall).
- **Clean Arm D vs Arm A (`D - A`):** **Exact tie on recall (`0.000 [0.000, 0.000]`)** across all slices once cross-arm datapack contamination is eliminated. On this `freeze-v2` arena, Arm D's SQL half adds **no recall** over Arm A; Meko behavioral pattern memory is the deciding signal in both arms (and the `60.16` vs `60.01` min lead-time CIs overlap almost completely). See `results/quiet_reuse_summary.md` (`freeze-v3`, PREREG Amendment 2) for the secondary quiet-reuse experiment where SQL exact-key joins are the sole signal.
- **Optional `selflearning_status`:** Not exposed on local OSS Meko `1.20261207.0` (`unknown tool "selflearning_status"`).

## 4. Replay Lane Secondary Metrics (Seeds 101 to 130, n=30)

| Arm | Mean Lead Time min (95% CI) | Cross-Agent-Only Catches / World (95% CI) | Traced Decisions (Total) |
|---|---|---|---:|
| **A (shared Meko)** | 60.011 [57.134, 63.064] | 9.200 [9.067, 9.333] | 1,233 |
| **B (isolated Meko)** | 64.298 [59.968, 68.501] | 5.600 [5.167, 6.033] | 220 |
| **C (table only SQLite)** | 54.891 [48.379, 61.751] | 1.000 [0.700, 1.300] | 0 |
| **D (local Postgres stand-in)** | 60.162 [57.362, 63.134] | 9.200 [9.067, 9.333] | 1,236 |
| **A (shared Meko, 0.40 sim miss gate)** *(sensitivity)* | 57.805 [54.981, 60.735] | 9.200 [9.067, 9.333] | 1,225 |

## 5. Adaptive Lane and Frozen Cross-Play (Sealed Seed 101)

| Arm | Defense Catch Rate | Attacker Success Rate | Rounds to Recovery | Censored | Traced Decisions |
|---|---:|---:|---:|---|---:|
| **A (shared Meko)** | 1.000 | 0.000 | 6 (no recovery) | True | 43 |
| **B (isolated Meko)** | 0.417 | 0.583 | 1 | False | 5 |
| **C (table only SQLite)** | 0.250 | 0.750 | 1 | False | 0 |
| **D (local Postgres stand-in)** | 1.000 | 0.000 | 6 (no recovery) | True | 43 |

- Tactic divergence: `A vs C = 0.417`, `D vs C = 0.167`.

### Frozen Cross-Play Matrix (Seed 101, Defense Catch Rate)

| Learned Against \ Replayed Against | A | B | C | D |
|---|---:|---:|---:|---:|
| **A** | 0.917 | 0.500 | 0.333 | 0.917 |
| **B** | 0.917 | 0.583 | 0.167 | 0.917 |
| **C** | 0.917 | 0.417 | 0.167 | 0.917 |
| **D** | 0.917 | 0.417 | 0.333 | 0.917 |

## 6. Post-Hoc Sensitivity: All-Search Miss Stress on Seeds 101 to 130 (F6)

Executed post-hoc at HEAD (after N5 changed `simulated_retrieval_miss_rate` to drop all Arm A Meko searches, not just exact-ID hits, and after N6 changed same-minute tie-breaking) against local open-source Meko `1.20261207.0` on seeds `101..130` (`n=30`). Reported separately from the unchanged `freeze-v2` headline rows above.

| Arm (Post-Hoc Sensitivity, Seeds 101..130) | Overall Recall (95% CI) | Reuse Recall (95% CI) | Rotation Recall (95% CI) | Held-Out `mfa_fatigue` Recall (95% CI) | Benign Step-Ups / 100 | Mean Lead Time min (95% CI) |
|---|---|---|---|---|---:|---|
| **A (0.00 miss, HEAD baseline)** | 0.933 [0.922, 0.944] | 0.733 [0.689, 0.778] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.00 | 59.97 [57.09, 63.01] |
| **A (0.20 all-search miss)** *(post-hoc sensitivity)* | 0.925 [0.908, 0.942] | 0.733 [0.689, 0.778] | 0.989 [0.978, 1.000] | 1.000 [1.000, 1.000] | 0.00 | 57.63 [54.83, 60.59] |
| **A (0.40 all-search miss)** *(post-hoc sensitivity)* | 0.897 [0.875, 0.917] | 0.700 [0.667, 0.744] | 0.963 [0.941, 0.985] | 0.993 [0.980, 1.000] | 0.00 | 53.74 [50.31, 57.38] |

Paired whole-seed bootstrap differences vs HEAD `A (0.00 miss)` (2,000 resamples):
- `A_020 - A_000`: Overall `-0.008 [-0.017, 0.000]`, Rotation `-0.011 [-0.022, 0.000]`, Held-out `mfa_fatigue` `0.000 [0.000, 0.000]`.
- `A_040 - A_000`: Overall `-0.036 [-0.056, -0.019]`, Rotation `-0.037 [-0.059, -0.015]`, Held-out `mfa_fatigue` `-0.007 [-0.020, 0.000]`.
- Raw summary JSON: `results/sealed_miss_sensitivity.json`.
- **Reproduce command:**
  ```bash
  PYTHONPATH=src:. python scripts/run_posthoc_sensitivity.py --suite sealed-miss --mode local --rates 0.0,0.20,0.40 --output results/sealed_miss_sensitivity.json
  ```
