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
| A (`meko_exact_id_boost=3.5`) *(post-hoc weight sensitivity)* | 0.980 [0.947, 1.000] | 1.000 [1.000, 1.000] | 0.925 [0.911, 0.939] | 0.00 |

**Interpretation under the frozen weights (F4 / G1 / G3 / G4):**
- The `1.000` vs `0.000` quiet-reuse split (`D - A = +1.000 [1.000, 1.000]`, `C - A = +1.000 [1.000, 1.000]`) holds **only under the frozen weights** and comes directly from the frozen score constants in `src/rta/arms.py`: on a single-event `quiet_reuse` transfer (local score `1`), Arm A's Meko exact-ID signal hit adds `+2.0`, reaching `3.0 < 3.8` (`ALLOW`), whereas SQL confirmed-bad (`+3.5`) plus linked entity (`+1.0`) reaches `5.5` (`BLOCK`). Thus H3a/H3b PASS by construction of the frozen weights, not as evidence that SQL is required for recall.
- In the reproducible post-hoc weight-sensitivity run (`results/quiet_reuse_weight_sensitivity.json`), raising Arm A's `meko_exact_id_boost` from `+2.0` to `+3.5` lifts Arm A's quiet-reuse recall to `0.980 [0.947, 1.000]` and overall recall to `0.925 [0.911, 0.939]` (at `0.00` benign step-ups/100), matching hybrid Arm D (`0.928 [0.914, 0.942]`). Reruns of seeds 206 and 227 vary because Meko's top-5 sometimes misses the reused ID, so `0.980` is one sample. Across both arenas, Meko-only Arm A matches hybrid Arm D on recall once exact-ID weights are equal; possible SQL benefits (determinism, auditability, quota cost, latency) were not measured head to head.
- **Reproduce command:**
  ```bash
  PYTHONPATH=src:. python scripts/run_posthoc_sensitivity.py --suite quiet-reuse-weights --mode local --meko-exact-id-boost 3.5 --output results/quiet_reuse_weight_sensitivity.json
  ```

## 2. Paired Differences (Whole-Seed Bootstrap, 2,000 Resamples)

| Comparison | Quiet Reuse Diff (95% CI) | Rotation Diff (95% CI) | Overall Diff (95% CI) |
|---|---|---|---|
| `D_minus_A` | 1.000 [1.000, 1.000] | 0.000 [-0.022, 0.022] | 0.417 [0.406, 0.428] |
| `C_minus_A` | 1.000 [1.000, 1.000] | -0.750 [-0.806, -0.689] | 0.042 [0.014, 0.072] |
| `D_minus_C` | 0.000 [0.000, 0.000] | 0.750 [0.694, 0.800] | 0.375 [0.347, 0.400] |
| `A_minus_C` | -1.000 [-1.000, -1.000] | 0.750 [0.689, 0.806] | -0.042 [-0.072, -0.014] |
| `A_miss_020_minus_A` | 0.000 [0.000, 0.000] | -0.006 [-0.028, 0.017] | -0.011 [-0.025, 0.003] |
| `A_miss_040_minus_A` | 0.000 [0.000, 0.000] | -0.056 [-0.094, -0.017] | -0.036 [-0.064, -0.011] |
