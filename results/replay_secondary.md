# Replay Lane Secondary Metrics (dev seeds: 1 to 10)

| Arm | Mean Lead Time min (95% CI) | Cross-Agent-Only Catches / World (95% CI) | Traced Decisions (Total) |
|---|---|---|---:|
| A (shared Meko) | 32.103 [28.885, 35.377] | 9.100 [9.000, 9.300] | 326 |
| B (isolated Meko) | 35.810 [27.810, 43.484] | 2.100 [1.400, 2.800] | 25 |
| C (table only SQLite) | 48.726 [43.537, 54.517] | 1.300 [0.700, 1.900] | 0 |
| D (local Postgres stand-in) | 34.808 [31.574, 37.818] | 10.000 [10.000, 10.000] | 366 |
