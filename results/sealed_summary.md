# Sealed Held-Out Evaluation Summary (Seeds 101 to 130, n=30)

- **Git tag:** `freeze-v1` (tag object `ff9c52de04193357f4ce7cbfecbe1b687e47a673`, commit `1ad51322433691247c90e5372dbd4e307a070a35`)
- **Held-out spec:** `docs/heldout-family-spec.md` (938 bytes, sha256 `d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`)
- **Pre-registration:** `docs/PREREG.md` (sha256 logged in `docs/prereg-log.txt`)
- **Execution:** Run once on clean working tree after `freeze-v1` against local open-source Meko `1.20261207.0` and local PostgreSQL 16 (wall time `7m 29.9s`). Zero reruns or threshold tweaks after tagging.
- **Note:** Attacks are synthetic and author-written; these numbers demonstrate the memory mechanism under controlled conditions and are not an industry benchmark. No sealed ground-truth event files are committed.

## 1. Replay Lane Primary Metrics (Seeds 101 to 130, n=30; 360 attacks, 150 unseen `mfa_fatigue`)

| Arm | Overall Recall (95% CI) | Reuse Recall H1 (95% CI) | Rotation Recall H2 (95% CI) | Held-Out `mfa_fatigue` Recall (95% CI) | Benign Step-Ups / 100 (95% CI) |
|---|---|---|---|---|---|
| **A (shared Meko)** | 0.928 [0.917, 0.942] | 0.722 [0.678, 0.767] | 0.996 [0.989, 1.000] | 1.000 [1.000, 1.000] | 0.000 [0.000, 0.000] |
| **B (isolated Meko)** | 0.514 [0.475, 0.553] | 0.256 [0.178, 0.333] | 0.600 [0.552, 0.644] | 0.807 [0.733, 0.873] | 0.000 [0.000, 0.000] |
| **C (table only SQLite)** | 0.250 [0.225, 0.275] | 0.733 [0.689, 0.778] | 0.089 [0.059, 0.118] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] |
| **D (local Postgres stand-in)** | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.000 [0.000, 0.000] |

## 2. Paired Differences (Whole-Seed Bootstrap, 2,000 Resamples)

| Comparison | Reuse Diff H1 (95% CI) | Rotation Diff H2 (95% CI) | Overall Diff (95% CI) | Held-Out `mfa_fatigue` Diff (95% CI) |
|---|---|---|---|---|
| `A_minus_C` | -0.011 [-0.033, 0.000] | +0.907 [0.874, 0.937] | +0.678 [0.653, 0.703] | +1.000 [1.000, 1.000] |
| `D_minus_C` | +0.267 [0.222, 0.311] | +0.911 [0.881, 0.941] | +0.750 [0.725, 0.775] | +1.000 [1.000, 1.000] |
| `A_minus_B` | +0.467 [0.378, 0.556] | +0.396 [0.352, 0.444] | +0.414 [0.378, 0.453] | +0.193 [0.127, 0.267] |

## 3. Pre-Registered Bar Verdicts

- **FAR guardrail (<= 1.0 benign step-up / 100 benign accounts):** PASS on all 4 arms (`0.000 [0.000, 0.000]`, including the new `phone_replacement` look-alike).
- **H1 (C matches or beats A on `identifier_reuse`):** PASS (`C = 0.733` vs `A = 0.722`; `A - C = -0.011 [-0.033, 0.000]`).
- **H2 (A and D beat C on rotation/behavior change and held-out `mfa_fatigue`, 95% CI > 0):** PASS on both slices (`A - C = +0.907 [0.874, 0.937]` on rotation, `+1.000 [1.000, 1.000]` on `mfa_fatigue`; `D - C = +0.911 [0.881, 0.941]` on rotation, `+1.000 [1.000, 1.000]` on `mfa_fatigue`).
- **Shared vs isolated (`A - B`):** Shared Meko beats isolated Meko by `+0.193 [0.127, 0.267]` on `mfa_fatigue` and `+0.414 [0.378, 0.453]` overall.
- **Optional `selflearning_status`:** Not exposed on local OSS Meko `1.20261207.0` (`unknown tool "selflearning_status"`).

## 4. Replay Lane Secondary Metrics (Seeds 101 to 130, n=30)

| Arm | Mean Lead Time min (95% CI) | Cross-Agent-Only Catches / World (95% CI) | Traced Decisions (Total) |
|---|---|---|---:|
| **A (shared Meko)** | 58.582 [55.627, 61.705] | 9.133 [8.999, 9.300] | 1,215 |
| **B (isolated Meko)** | 63.999 [59.149, 68.898] | 5.400 [4.967, 5.801] | 210 |
| **C (table only SQLite)** | 54.891 [48.379, 61.751] | 1.000 [0.700, 1.300] | 0 |
| **D (local Postgres stand-in)** | 57.725 [55.165, 60.497] | 10.000 [10.000, 10.000] | 1,332 |

## 5. Adaptive Lane and Frozen Cross-Play (Sealed Seed 101)

| Arm | Defense Catch Rate | Attacker Success Rate | Rounds to Recovery | Censored | Traced Decisions |
|---|---:|---:|---:|---|---:|
| **A (shared Meko)** | 1.000 | 0.000 | 6 (no recovery) | True | 43 |
| **B (isolated Meko)** | 0.417 | 0.583 | 1 | False | 5 |
| **C (table only SQLite)** | 0.250 | 0.750 | 1 | False | 0 |
| **D (local Postgres stand-in)** | 1.000 | 0.000 | 6 (no recovery) | True | 43 |

- Tactic divergence: `A vs C = 0.167`, `D vs C = 0.417`.

### Frozen Cross-Play Matrix (Seed 101, Defense Catch Rate)

| Learned Against \ Replayed Against | A | B | C | D |
|---|---:|---:|---:|---:|
| **A** | 0.833 | 0.500 | 0.333 | 0.917 |
| **B** | 1.000 | 0.500 | 0.583 | 1.000 |
| **C** | 0.917 | 0.500 | 0.167 | 0.917 |
| **D** | 0.917 | 0.333 | 0.333 | 0.917 |
