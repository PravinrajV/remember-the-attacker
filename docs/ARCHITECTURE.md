# Remember the Attacker: Architecture

## System Overview

Remember the Attacker evaluates how four rule-based fraud detectors, an Analyst agent, and a reactive bandit Attacker behave across four memory architectures on a deterministic synthetic account takeover stream.

```
                         +-----------------------------+
                         |  Seeded Stream Generator    |
                         |  (300 customers, ~2k events)|
                         +--------------+--------------+
                                        |
                    +-------------------+-------------------+
                    | (agent-visible events only;           | (separate file;
                    |  no labels, attack_id, or family)     |  never read by agents)
                    v                                       v
     +------------------------------+              +------------------+
     |     Four Rule Detectors      |              |   Ground Truth   |
     | Login | Device | Support |Tx |              |  (eval only)     |
     +--------------+---------------+              +------------------+
                    |
      +-------------+-----------------------------+
      |                                           |
      v (exact entity joins: C, D)                v (behavioral memory & traces: A, B, D)
+---------------------------+       +------------------------------------------+
|     EntityStore (SQL)     |       |               Meko Context               |
|  - SQLite (Arm C)         |       |  - rta-<run>-signals (raw risk sentences)|
|  - Postgres (Arm D local  |       |  - rta-<run>-patterns (confirmed patterns |
|    stand-in via RTA_PG_DSN|       |    + promoted Collective Memory + KB)    |
+---------------------------+       |  - rta-<run>-attacker (attacker outcomes)|
                                    |  - Decision trace conversations          |
                                    |  - Artifact store (scrubbed reports)     |
                                    +--------------------+---------------------+
                                                         |
                                                         v
                                    +------------------------------------------+
                                    |             Analyst Agent                |
                                    |  - Delayed confirmation (fixed lag)      |
                                    |  - context_search across datapack        |
                                    |  - memory_add confirmed pattern          |
                                    |  - memory_promote to Collective Memory   |
                                    +--------------------+---------------------+
                                                         |
                                                         v
                                    +------------------------------------------+
                                    |         Seeded Bandit Attacker           |
                                    |  - 6 rounds x 2 attacks = 12 per world   |
                                    |  - Identifier rotation & behavior change |
                                    |  - Reads & writes own outcome datapack   |
                                    +------------------------------------------+
```

## Four Evaluation Arms

| Arm | Entity Joins | Signal Sharing | Confirmed Patterns & KB | Status |
|---|---|---|---|---|
| **A (shared Meko)** | None (text search only) | Shared `signals` datapack | Shared `patterns` datapack (`memory_promote`, KB, traces) | Measured on local Meko; Cloud ready via owner run |
| **B (isolated Meko)** | None | 4 detector-private datapacks | 4 detector-private copies limited to each detector's view | Local only |
| **C (table only)** | SQLite `EntityStore` | SQL rows keyed by ID | None (no Meko) | Local only |
| **D (hybrid)** | Postgres `EntityStore` (`RTA_PG_DSN`) | Postgres exact ID joins + shared signals | Arm-isolated Meko `rta-{run_id}-d-patterns` (KB, promotion, traces, artifact) | Labeled **D (local Postgres stand-in)** locally and in CI; Windows 11 pure-Python AMP runner in `scripts/amp_arm_d/` exercises the **SQL entity-store half of Arm D only** (`PostgreSQL 18.2`, `sslmode=require`) |

## Why Entity Joins Stay in SQL While Behavior Lives in Meko Memory

Measured spike experiments found that semantic memory search is unreliable for exact identifier lookup:
- Local Meko account-id recall@5: 0.596, overall 0.806 (95% CI 0.781 to 0.832).
- Meko Cloud Free (20 events): 0.45 (95% CI 0.26 to 0.66).

By contrast, a SQL `EntityStore` returns 100 percent exact matches on reused IPs, devices, phones, and payees, while Meko semantic memory and promoted Collective Memory generalize across rotated identifiers and unseen attack families (`mfa_fatigue`) where exact table keys miss completely.

## Quota and Safety Controls

- **Budget guard (`src/rta/budget.py`)**: Wraps every Meko call, tracks cumulative usage per meter against a 70 percent stop line (counting prior usage), raises before crossing the stop line, never retries `free_tier_limit_reached`, and supports dry-run counting.
- **Write confirmation**: Confirms writes with `memory_get_by_id` or REST `GET /memories`, never by polling `memory_search`.
- **Identity scrubbing (`src/rta/scrub.py`)**: Strips `datapack_owner_name`, `datapack_owner_email_id`, email patterns, and secrets from all responses, logs, exceptions, and result files.
- **No paid LLM calls**: Analyst summaries and decision explanations are deterministic templates (`ANALYST_LLM=off` by default; no vendor client).
