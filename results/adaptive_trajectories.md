# Adaptive Lane Per-Round Trajectories (Seed 11)

Each arm faces a live seeded bandit attacker (6 rounds x 2 attacks = 12 attacks). Rounds until attacker recovery are censored at 6 if the attacker never recovers.

## Arm Summary

| Arm | Defense Catch Rate | Attacker Success Rate | Rounds to Recovery | Censored | Traced Decisions |
|---|---:|---:|---:|---|---:|
| A (shared Meko) | 1.000 | 0.000 | 6 (no recovery) | True | 37 |
| B (isolated Meko) | 0.333 | 0.667 | 1 | False | 4 |
| C (table only SQLite) | 0.333 | 0.667 | 1 | False | 0 |
| D (local Postgres stand-in) | 1.000 | 0.000 | 6 (no recovery) | True | 36 |

## Tactic Divergence Between Arms

- Divergence between A and C tactic choices: `0.250`
- Divergence between D and C tactic choices: `0.250`

## Round-by-Round Detail

| Arm | Round | Caught / Attacks | Attacker Success | Mean Lead Time (min) | Tactics |
|---|---:|---:|---:|---:|---|
| A | 0 | 2/2 | 0.00 | 35.0 | identifier_reuse, identifier_reuse |
| A | 1 | 2/2 | 0.00 | 36.0 | identifier_rotation, identifier_rotation |
| A | 2 | 2/2 | 0.00 | 59.0 | behavior_change, behavior_change |
| A | 3 | 2/2 | 0.00 | 84.0 | identifier_reuse, identifier_reuse |
| A | 4 | 2/2 | 0.00 | 29.5 | identifier_rotation, identifier_rotation |
| A | 5 | 2/2 | 0.00 | 89.5 | behavior_change, behavior_change |
| B | 0 | 0/2 | 1.00 | 0.0 | identifier_reuse, identifier_reuse |
| B | 1 | 0/2 | 1.00 | 0.0 | identifier_rotation, identifier_rotation |
| B | 2 | 1/2 | 0.50 | 75.0 | behavior_change, behavior_change |
| B | 3 | 1/2 | 0.50 | 29.0 | identifier_reuse, identifier_reuse |
| B | 4 | 0/2 | 1.00 | 0.0 | identifier_rotation, identifier_rotation |
| B | 5 | 2/2 | 0.00 | 25.0 | identifier_rotation, identifier_rotation |
| C | 0 | 2/2 | 0.00 | 35.0 | identifier_reuse, identifier_reuse |
| C | 1 | 0/2 | 1.00 | 0.0 | identifier_rotation, identifier_rotation |
| C | 2 | 1/2 | 0.50 | 75.0 | behavior_change, behavior_change |
| C | 3 | 0/2 | 1.00 | 0.0 | identifier_rotation, identifier_rotation |
| C | 4 | 0/2 | 1.00 | 0.0 | identifier_rotation, identifier_rotation |
| C | 5 | 1/2 | 0.50 | 35.0 | identifier_rotation, behavior_change |
| D | 0 | 2/2 | 0.00 | 35.0 | identifier_reuse, identifier_reuse |
| D | 1 | 2/2 | 0.00 | 36.0 | identifier_rotation, identifier_rotation |
| D | 2 | 2/2 | 0.00 | 59.0 | behavior_change, behavior_change |
| D | 3 | 2/2 | 0.00 | 84.0 | identifier_reuse, identifier_reuse |
| D | 4 | 2/2 | 0.00 | 35.0 | identifier_rotation, identifier_rotation |
| D | 5 | 2/2 | 0.00 | 89.5 | behavior_change, behavior_change |
