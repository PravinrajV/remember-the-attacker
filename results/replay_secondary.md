# Replay Lane Secondary Metrics (dev seeds: 1 to 10)

| Arm | Mean Lead Time min (95% CI) | Cross-Agent-Only Catches / World (95% CI) | Traced Decisions (Total) |
|---|---|---|---:|
| A (shared Meko) | 33.925 [30.352, 37.307] | 9.100 [9.000, 9.300] | 335 |
| B (isolated Meko) | 34.466 [25.500, 42.967] | 2.200 [1.600, 2.900] | 27 |
| C (table only SQLite) | 48.726 [43.537, 54.517] | 1.300 [0.700, 1.900] | 0 |
| D (local Postgres stand-in) | 34.868 [30.861, 38.741] | 9.100 [9.000, 9.300] | 338 |
| A (shared Meko, 0.40 sim miss gate) | 33.603 [29.720, 37.521] | 9.100 [9.000, 9.300] | 335 |
