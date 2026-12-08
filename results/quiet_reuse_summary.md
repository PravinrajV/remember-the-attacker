# Secondary Experiment: Quiet Reuse Slice (Seeds 201 to 230, n=30)

- **Pre-registration:** `docs/PREREG.md` Amendment 2 (designed after `freeze-v2` showed `D == A` on the main arena)
- **Backend mode:** `local` (local open-source Meko 1.20261207.0 + local PostgreSQL 16)
- **Note:** Reported as a secondary experiment alongside the unchanged `freeze-v2` headline sealed results (`results/sealed_summary.md`).

## 1. Quiet Reuse Slice Metrics

| Arm | Quiet Reuse Recall (95% CI) | Rotation Recall (95% CI) | Overall Recall (95% CI) | Benign Step-Ups / 100 |
|---|---|---|---|---:|
| A (shared Meko) | 0.000 [0.000, 0.000] | 0.989 [0.972, 1.000] | 0.511 [0.497, 0.525] | 0.00 |
| B (isolated Meko) | 0.000 [0.000, 0.000] | 0.300 [0.239, 0.372] | 0.150 [0.119, 0.186] | 0.00 |
| C (table only SQLite) | 1.000 [1.000, 1.000] | 0.239 [0.183, 0.300] | 0.553 [0.525, 0.583] | 0.00 |
| D (local Postgres stand-in) | 1.000 [1.000, 1.000] | 0.989 [0.972, 1.000] | 0.928 [0.914, 0.942] | 0.00 |
| A (shared Meko, 0.20 all-search miss) | 0.000 [0.000, 0.000] | 0.983 [0.967, 1.000] | 0.500 [0.486, 0.514] | 0.00 |
| A (shared Meko, 0.40 all-search miss) | 0.000 [0.000, 0.000] | 0.933 [0.889, 0.972] | 0.475 [0.453, 0.497] | 0.00 |

## 2. Paired Differences (Whole-Seed Bootstrap, 2,000 Resamples)

| Comparison | Quiet Reuse Diff (95% CI) | Rotation Diff (95% CI) | Overall Diff (95% CI) |
|---|---|---|---|
| `D_minus_A` | 1.000 [1.000, 1.000] | 0.000 [-0.022, 0.022] | 0.417 [0.406, 0.428] |
| `C_minus_A` | 1.000 [1.000, 1.000] | -0.750 [-0.806, -0.689] | 0.042 [0.014, 0.072] |
| `D_minus_C` | 0.000 [0.000, 0.000] | 0.750 [0.694, 0.800] | 0.375 [0.347, 0.400] |
| `A_minus_C` | -1.000 [-1.000, -1.000] | 0.750 [0.689, 0.806] | -0.042 [-0.072, -0.014] |
| `A_miss_020_minus_A` | 0.000 [0.000, 0.000] | -0.006 [-0.028, 0.017] | -0.011 [-0.025, 0.003] |
| `A_miss_040_minus_A` | 0.000 [0.000, 0.000] | -0.056 [-0.094, -0.017] | -0.036 [-0.064, -0.011] |
