# Judges One-Pager: Remember the Attacker

**Challenge:** YugabyteDB ContextCon, Challenge 03 | **Entrant:** Pravinraj Vincent | **License:** MIT

> **Honest framing:** All customer streams and attacks are synthetic and author-written. Results demonstrate the memory mechanism across four controlled architectures and aren't a production fraud benchmark.

---

## 1. Use of Meko (30 pts)
Remember the Attacker exercises the full Meko context stack with strict quota discipline and arm-isolated datapacks (`src/rta/meko_client.py`, `src/rta/arms.py`):
- **Arm-isolated datapacks (fail-fast empty check at run start):** `rta-<run>-a-signals`, `rta-<run>-a-patterns`, `rta-<run>-d-patterns`, `rta-<run>-b-iso-<det>`, and `rta-<run>-attacker`.
- **Memory (`memory_add`, `memory_search`, `memory_get_by_id`):** Score-gated writes (>= 2) and reads (>= 1 on identity/money events); writes confirmed by ID rather than metered search polling.
- **Collective Memory (`memory_promote`) & `context_search`:** Delayed Analyst synthesizes confirmed cross-detector patterns via `context_search` and promotes them to Collective Memory.
- **Knowledge Base (`knowledgebase_upload_document`, `knowledgebase_search`):** Five original fraud playbooks in `playbooks/` (< 100 KB total) searched on every BLOCK decision.
- **Conversations & Decision Traces (`conversation_create`, `conversation_add_message`):** Every STEP_UP and BLOCK records reasoning and plan (1,233 traced decisions on Arm A and 1,236 on Arm D across 30 sealed worlds; 43 each in the sealed adaptive world). ALLOWs aren't traced.
- **Artifacts (`artifact_put`) & Optional Self-Learning:** Scrubbed Markdown evaluation reports stored as Meko artifacts; `selflearning_status` called opportunistically and cleanly logged as unavailable on local OSS Meko `1.20261207.0`.
- **Postgres Entity Store (Arm D):** Implemented via a single `EntityStore` interface with identical SQLite (Arm C) and Postgres (Arm D) backends (`src/rta/entity_store.py`). Locally and in CI, Arm D runs as **D (local Postgres stand-in)**. On the owner's Windows 11 host, Meko Cloud AMP Postgres was measured as `PostgreSQL 18.2 on x86_64-pc-linux-gnu` with TLS `sslmode=require` (connect 376 ms; `verify-full` fails without a Meko CA bundle; insert median 143 ms / p90 174 ms; indexed lookup median 120 ms / p90 161 ms over 200 lookups). The Windows runner in `scripts/amp_arm_d/run.ps1` exercises **the SQL entity-store half of Arm D only** (measuring AMP `PostgreSQL 18.2` connectivity, latency, query counts, and SQLite parity; per-Python 3.10 to 3.13 SHA-256 hashed pure-Python `pg8000 1.31.2` requirements). Live AMP runner metrics: `[PENDING: run scripts/amp_arm_d/run.ps1 on Windows 11 against Meko Cloud AMP Postgres (PostgreSQL 18.2) and paste measured SQL-half latency and parity numbers]`.

## 2. Impact and Usefulness (25 pts)
- **Real problem:** Account takeover rings rapidly burn IPs, devices, phone numbers, and mule payees after a single block, blinding exact-key blocklists.
- **Sealed held-out result (`mfa_fatigue`, seeds 101 to 130, n=30, tag `freeze-v2`, local Meko `1.20261207.0` + local Postgres 16; evaluation code unchanged since `freeze-v2`; full table in `results/sealed_summary.md`):**
  - **Primary metric (`mfa_fatigue` recall at 0.00 benign step-ups / 100 benign accounts):** **Arm A (shared Meko)** `1.000 [1.000, 1.000]` and **Arm D (local Postgres stand-in)** `1.000 [1.000, 1.000]` vs **Arm B (isolated Meko)** `0.833 [0.780, 0.887]` and **Arm C (table only SQLite)** `0.000 [0.000, 0.000]`.
  - **Paired whole-seed bootstrap 95% CIs (2,000 resamples):** `A - C = +1.000 [1.000, 1.000]`, `D - C = +1.000 [1.000, 1.000]` (**H2 PASS**), and shared vs isolated `A - B = +0.167 [0.113, 0.220]`.
  - **Rotated-identifier / behavior-shifted attacks (sealed seeds 101 to 130):** Arm A `1.000 [1.000, 1.000]`, Arm D `1.000 [1.000, 1.000]`, Arm B `0.622 [0.574, 0.670]`, Arm C `0.089 [0.059, 0.118]` (`A - C = +0.911 [0.881, 0.941]`, `D - C = +0.911 [0.881, 0.941]`).
  - **Overall recall & clean D vs A:** Both Arm A and Arm D reach `0.933 [0.922, 0.944]` overall and `0.733 [0.689, 0.778]` on reuse (`D - A = 0.000 [0.000, 0.000]`; Arm D edges Arm A slightly on lead time, `60.16` vs `60.01` min). Sensitivity row `A_gated` (`simulated_retrieval_miss_rate=0.40`) also scores `0.933` overall with `57.81` min lead time.
  - **Cross-agent-only catches:** **9.20 [9.07, 9.33]** of 12 attacks per sealed world on Arms A and D are missed by every single detector replayed alone.
  - Every BLOCK/STEP_UP generates a plain-English explanation citing observables, entity matches, promoted patterns, and playbook actions (`results/decision_walkthroughs.md`), with zero paid LLM calls (`ANALYST_LLM=off`).
- **Cloud parity & live Cloud usage (`make cloud-demo`):** `[PENDING: run make cloud-demo on owner machine with RTA_ALLOW_CLOUD=1 and RTA_MEKO_API_KEY and paste live Cloud usage totals and Kill-Check 3 local vs Cloud disagreement rate]`

## 3. Technical Execution (20 pts)
- **Determinism & leakage guards:** Byte-identical seeded worlds across Python processes with opaque event IDs (`ev_{seed}_{seq:05d}`); automated leakage tests confirm zero ground-truth fields, attack IDs, or family names ever enter detector inputs or Meko write/trace payloads.
- **Pre-registered audit trail:** `docs/PREREG.md` + Amendment 1 (SHA-256 history in `docs/prereg-log.txt`), exact 938-byte `docs/heldout-family-spec.md` (`sha256: d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`), contaminated `freeze-v1` output preserved at `results/sealed_run1_contaminated_D.md`, and clean sealed run on tag `freeze-v2` (`71eb1816`).
- **Budget guard & hygiene:** `src/rta/budget.py` enforces a 70% Free-tier stop line before every call, never retries `free_tier_limit_reached`, runs `make cloud-dry-run` with full projected counts (`216` total `memory_search`, `7/10` total `datapack_create` across isolated adaptive and parity runs), and strips owner identity and secrets from all outputs (`src/rta/scrub.py`).
- **Tests & secret-free CI:** Passing `pytest` suite (37 checks including arm-isolation regression test, fail-fast non-empty datapack check, and `pg8000` AMP runner tests), `ruff` clean, and GitHub Actions running pinned local Meko `1.20261207.0` (SHA-256 verified) + Postgres 16 with zero `secrets.*`.

## 4. Innovation (15 pts)
- **Reactive bandit attacker:** Pivots between identifier reuse, identifier rotation, and behavior change using outcomes stored in its own Meko datapack. In the sealed adaptive lane (`seed=101`), the attacker defeats the SQLite table in **1 round** (driving Arm C to **0.250** catch rate, **0.167** in frozen cross-play) and defeats isolated Meko in **1 round** (**0.417** catch rate), but **never recovers** against Arm A or Arm D (**6 rounds, censored**, **1.000** catch rate, **0.917** cross-play catch rate against Arm C's learned policy).
- **Four-way ablation & architectural finding:** Quantifying exact-ID retrieval limits (local account-id recall@5 0.596; Cloud 0.45) proves why **exact identifiers belong in SQL** (H1 sealed: Arm C `0.733` ties Arm A `0.733` on reuse with zero Meko quota cost) while **behavioral patterns belong in Meko Collective Memory** (H2 sealed: `+0.911` on rotation and `+1.000` on unseen `mfa_fatigue`). Combining both in Arm D matches Arm A's `0.933` overall and `1.000` rotation/`mfa_fatigue` recall at `0.00` benign step-ups per 100 benign accounts while offloading exact-key joins to Postgres.

## 5. Presentation (10 pts)
- One-command local reproduction (`make demo`), clean `README.md`, `METHODOLOGY.md`, `docs/ARCHITECTURE.md`, 3 non-technical decision walkthroughs (`results/decision_walkthroughs.md`), clean `freeze-v2` sealed summary (`results/sealed_summary.md`) plus preserved `freeze-v1` audit artifact (`results/sealed_run1_contaminated_D.md`), Windows 11 SQL-half AMP runner (`scripts/amp_arm_d/`), and a timed 4:55 demo script (`DEMO_SCRIPT.md`).
