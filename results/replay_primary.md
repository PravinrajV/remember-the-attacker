# Replay Lane Primary Results (dev seeds: 1 to 10, n=10)

- Backend mode: `local` (local open-source Meko 1.20261207.0; Cloud runs are executed separately by the owner)
- Arm D status: `D (local Postgres stand-in)` (local Postgres stand-in; Meko Cloud AMP Postgres verified PostgreSQL 18.2 on Windows 11, SQL-half runner in scripts/amp_arm_d/)
- Headline `simulated_retrieval_miss_rate`: `0.0` (`A_gated` row shows 0.40 sensitivity)
- Note: Attacks are author-written on synthetic data; numbers demonstrate the mechanism and are not a benchmark.

| Arm | Overall Recall (95% CI) | Reuse Recall H1 (95% CI) | Rotation Recall H2 (95% CI) | Held-Out `mfa_fatigue` Recall (95% CI) | Benign Step-Ups / 100 |
|---|---|---|---|---|---:|
| A (shared Meko) | 0.925 [0.917, 0.942] | 0.700 [0.667, 0.767] | 1.000 [1.000, 1.000] | pending sealed run | 0.00 |
| B (isolated Meko) | 0.225 [0.158, 0.300] | 0.167 [0.033, 0.333] | 0.244 [0.178, 0.322] | pending sealed run | 0.00 |
| C (table only SQLite) | 0.275 [0.225, 0.325] | 0.700 [0.667, 0.767] | 0.133 [0.078, 0.200] | pending sealed run | 0.00 |
| D (local Postgres stand-in) | 0.925 [0.917, 0.942] | 0.700 [0.667, 0.767] | 1.000 [1.000, 1.000] | pending sealed run | 0.00 |
| A (shared Meko, 0.40 sim miss gate) | 0.925 [0.917, 0.942] | 0.700 [0.667, 0.767] | 1.000 [1.000, 1.000] | pending sealed run | 0.00 |

## Paired Differences (Whole-Seed Bootstrap, 2,000 resamples)

| Comparison | Reuse Diff H1 (95% CI) | Rotation Diff H2 (95% CI) | Overall Diff (95% CI) | Held-Out Diff (95% CI) |
|---|---|---|---|---|
| `A_minus_C` | 0.000 [0.000, 0.000] | 0.867 [0.800, 0.922] | 0.650 [0.600, 0.692] | pending sealed run |
| `D_minus_C` | 0.000 [0.000, 0.000] | 0.867 [0.800, 0.922] | 0.650 [0.600, 0.692] | pending sealed run |
| `A_minus_B` | 0.533 [0.367, 0.633] | 0.756 [0.678, 0.822] | 0.700 [0.617, 0.775] | pending sealed run |
| `D_minus_A` | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | 0.000 [0.000, 0.000] | pending sealed run |
| `A_gated_minus_C` | 0.000 [0.000, 0.000] | 0.867 [0.800, 0.922] | 0.650 [0.600, 0.692] | pending sealed run |

## Optional Self-Learning Status (Scrubbed)

```json
{
  "A": {
    "available": false,
    "note": "Meko JSON-RPC error on selflearning_status: {\"code\": -32602, \"message\": \"unknown tool \\\"selflearning_status\\\"\"}"
  },
  "D": {
    "available": false,
    "note": "Meko JSON-RPC error on selflearning_status: {\"code\": -32602, \"message\": \"unknown tool \\\"selflearning_status\\\"\"}"
  }
}
```
