> **CONTAMINATED AUDIT ARTIFACT (`freeze-v1`):** Independent review of the `freeze-v1` sealed run discovered that Arm A and Arm D both wrote to and read from the same Meko datapack (`rta-{run_id}-patterns`). Because `run_replay_world` shared one `run_id` across arms and ran Arm A before Arm D, Arm D inherited Arm A's confirmed attack patterns (including future patterns from later rounds) before scoring event 0. As a result, all **Arm D numbers in this file are contaminated and invalid** (including the artificial `1.000` recall). In addition, Arm A in `freeze-v1` included an undisclosed 40% hash-based drop on exact-ID matches. This file is preserved verbatim for audit transparency; clean post-fix sealed results from `freeze-v2` are in `results/sealed_summary.md`.

# Sealed Held-Out Evaluation Summary (Seeds 101 to 130, n=30) [freeze-v1, CONTAMINATED ARM D]

- **Git tag:** `freeze-v1` (tag object `ff9c52de04193357f4ce7cbfecbe1b687e47a673`, commit `1ad51322433691247c90e5372dbd4e307a070a35`)
- **Held-out spec:** `docs/heldout-family-spec.md` (938 bytes, sha256 `d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`)
- **Pre-registration:** `docs/PREREG.md` (original hash `b01957ed4c8a81e2fe2c4fd80c0cd8a90370b4b4431987c815cdd70427e99120` in `docs/prereg-log.txt`)
- **Status:** Superseded by `freeze-v2` after fixing cross-arm datapack contamination (R1/R2), replacing the undisclosed 40% exact-ID drop with named `simulated_retrieval_miss_rate` (R3), and switching to opaque event IDs (R5).

## 1. Replay Lane Primary Metrics (Seeds 101 to 130, n=30; 360 attacks, 150 unseen `mfa_fatigue`) [freeze-v1, CONTAMINATED]

| Arm | Overall Recall (95% CI) | Reuse Recall H1 (95% CI) | Rotation Recall H2 (95% CI) | Held-Out `mfa_fatigue` Recall (95% CI) | Benign Step-Ups / 100 (95% CI) |
|---|---|---|---|---|---|
| **A (shared Meko, 0.40 gate)** | 0.928 [0.917, 0.942] | 0.722 [0.678, 0.767] | 0.996 [0.989, 1.000] | 1.000 [1.000, 1.000] | 0.000 [0.000, 0.000] |
| **B (isolated Meko)** | 0.514 [0.475, 0.553] | 0.256 [0.178, 0.333] | 0.600 [0.552, 0.644] | 0.807 [0.733, 0.873] | 0.000 [0.000, 0.000] |
| **C (table only SQLite)** | 0.250 [0.225, 0.275] | 0.733 [0.689, 0.778] | 0.089 [0.059, 0.118] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] |
| **D (CONTAMINATED by Arm A)** | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.000 [0.000, 0.000] |

## 2. Paired Differences (Whole-Seed Bootstrap, 2,000 Resamples) [freeze-v1, CONTAMINATED]

| Comparison | Reuse Diff H1 (95% CI) | Rotation Diff H2 (95% CI) | Overall Diff (95% CI) | Held-Out `mfa_fatigue` Diff (95% CI) |
|---|---|---|---|---|
| `A_minus_C` | -0.011 [-0.033, 0.000] | +0.907 [0.874, 0.937] | +0.678 [0.653, 0.703] | +1.000 [1.000, 1.000] |
| `D_minus_C` (CONTAMINATED) | +0.267 [0.222, 0.311] | +0.911 [0.881, 0.941] | +0.750 [0.725, 0.775] | +1.000 [1.000, 1.000] |
| `A_minus_B` | +0.467 [0.378, 0.556] | +0.396 [0.352, 0.444] | +0.414 [0.378, 0.453] | +0.193 [0.127, 0.267] |
