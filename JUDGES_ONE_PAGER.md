# Judges One-Pager: Remember the Attacker

**Challenge:** YugabyteDB ContextCon, Challenge 03 | **Entrant:** Pravinraj Vincent | **License:** MIT

> **Honest framing:** All customer streams and attacks are synthetic and author-written. Results demonstrate the memory mechanism across four controlled architectures and aren't a production fraud benchmark.

---

## 1. Use of Meko (30 pts)
Remember the Attacker exercises the full Meko context stack with strict quota discipline (`src/rta/meko_client.py`, `src/rta/arms.py`):
- **Separated datapacks (reused by name):** `rta-<run>-signals` (raw detector risk sentences), `rta-<run>-patterns` (confirmed patterns, Collective Memory, KB playbooks, reports), `rta-<run>-attacker` (bandit outcome log), plus 4 isolated datapacks on Arm B.
- **Memory (`memory_add`, `memory_search`, `memory_get_by_id`):** Score-gated writes (>= 2) and reads (>= 1 on identity/money events); writes confirmed by ID rather than metered search polling.
- **Collective Memory (`memory_promote`) & `context_search`:** Delayed Analyst synthesizes confirmed cross-detector patterns via `context_search` and promotes them to Collective Memory.
- **Knowledge Base (`knowledgebase_upload_document`, `knowledgebase_search`):** Five original fraud playbooks in `playbooks/` (< 100 KB total) searched on every BLOCK decision.
- **Conversations & Decision Traces (`conversation_create`, `conversation_add_message`):** Every STEP_UP and BLOCK records reasoning and plan (1,215 traced decisions on Arm A and 1,332 on Arm D across 30 sealed worlds; 43 each in the sealed adaptive world). ALLOWs aren't traced.
- **Artifacts (`artifact_put`) & Optional Self-Learning:** Scrubbed Markdown evaluation reports stored as Meko artifacts; `selflearning_status` called opportunistically and cleanly logged as unavailable on local OSS Meko `1.20261207.0`.
- **Postgres Entity Store (Arm D):** Implemented via a single `EntityStore` interface with identical SQLite (Arm C) and Postgres (Arm D) backends (`src/rta/entity_store.py`). Locally and in CI, Arm D runs as **D (local Postgres stand-in)**. On the owner's Windows 11 host, Meko Cloud AMP Postgres was measured as `PostgreSQL 18.2 on x86_64-pc-linux-gnu` with TLS `sslmode=require` (connect 376 ms; `verify-full` fails without a Meko CA bundle; insert median 143 ms / p90 174 ms; indexed lookup median 120 ms / p90 161 ms over 200 lookups). Self-contained Windows runner is ready in `scripts/amp_arm_d/run.ps1`; full Arm D AMP run metrics: `[PENDING: run scripts/amp_arm_d/run.ps1 on Windows 11 against Meko Cloud AMP Postgres and paste measured Arm D AMP latency and parity numbers]`.

## 2. Impact and Usefulness (25 pts)
- **Real problem:** Account takeover rings rapidly burn IPs, devices, phone numbers, and mule payees after a single block, blinding exact-key blocklists.
- **Sealed held-out result (`mfa_fatigue`, seeds 101 to 130, n=30, tag `freeze-v1`, local Meko `1.20261207.0` + local Postgres 16, run once with zero post-freeze tuning; full table in `results/sealed_summary.md`):**
  - **Primary metric (`mfa_fatigue` recall at 0.00 benign step-ups / 100 benign accounts):** **Arm A (shared Meko)** `1.000 [1.000, 1.000]` and **Arm D (local Postgres stand-in)** `1.000 [1.000, 1.000]` vs **Arm B (isolated Meko)** `0.807 [0.733, 0.873]` and **Arm C (table only SQLite)** `0.000 [0.000, 0.000]`.
  - **Paired whole-seed bootstrap 95% CIs (2,000 resamples):** `A - C = +1.000 [1.000, 1.000]`, `D - C = +1.000 [1.000, 1.000]` (**H2 PASS**), and shared vs isolated `A - B = +0.193 [0.127, 0.267]`.
  - **Rotated-identifier / behavior-shifted attacks (sealed seeds 101 to 130):** Arm A `0.996 [0.989, 1.000]`, Arm D `1.000 [1.000, 1.000]`, Arm B `0.600 [0.552, 0.644]`, Arm C `0.089 [0.059, 0.118]` (`A - C = +0.907 [0.874, 0.937]`, `D - C = +0.911 [0.881, 0.941]`).
  - **Cross-agent-only catches:** **9.13 [9.00, 9.30]** (Arm A) and **10.00 [10.00, 10.00]** (Arm D) of 12 attacks per sealed world are missed by every single detector replayed alone.
  - Every BLOCK/STEP_UP generates a plain-English explanation citing observables, entity matches, promoted patterns, and playbook actions (`results/decision_walkthroughs.md`), with zero paid LLM calls (`ANALYST_LLM=off`).
- **Cloud parity & live Cloud usage (`make cloud-demo`):** `[PENDING: run make cloud-demo on owner machine with RTA_ALLOW_CLOUD=1 and RTA_MEKO_API_KEY and paste live Cloud usage totals and Kill-Check 3 local vs Cloud disagreement rate]`

## 3. Technical Execution (20 pts)
- **Determinism & leakage guards:** Byte-identical seeded worlds across Python processes; automated leakage tests confirm zero ground-truth fields, attack IDs, or family names ever enter detector inputs or Meko write payloads.
- **Pre-registered sealed discipline:** `docs/PREREG.md` + SHA-256 log (`docs/prereg-log.txt`), exact 938-byte `docs/heldout-family-spec.md` (`sha256: d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`), git tag `freeze-v1` (`ff9c52de`), and `scripts/run_sealed.py` enforcing tag, clean tree, and both hashes before executing sealed seeds once.
- **Budget guard & hygiene:** `src/rta/budget.py` enforces a 70% Free-tier stop line before every call, never retries `free_tier_limit_reached`, prints the dry-run projection first in `make cloud-demo` (projected 180 session / 216 total `memory_search` < 250, 3 new / 5 total `datapack_create`), and strips owner identity and secrets from all outputs (`src/rta/scrub.py`).
- **Tests & secret-free CI:** Passing `pytest` suite (35 checks including `pg8000` AMP runner tests), `ruff` clean, and GitHub Actions running pinned local Meko `1.20261207.0` (SHA-256 verified) + Postgres 16 with zero `secrets.*`.

## 4. Innovation (15 pts)
- **Reactive bandit attacker:** Pivots between identifier reuse, identifier rotation, and behavior change using outcomes stored in its own Meko datapack. In the sealed adaptive lane (`seed=101`), the attacker defeats the SQLite table in **1 round** (driving Arm C to **0.250** catch rate, **0.167** in frozen cross-play) and defeats isolated Meko in **1 round** (**0.417** catch rate), but **never recovers** against Arm A or Arm D (**6 rounds, censored**, **1.000** catch rate, **0.917** cross-play catch rate against Arm C's learned policy).
- **Four-way ablation & architectural finding:** Quantifying exact-ID retrieval limits (local account-id recall@5 0.596; Cloud 0.45) proves why **exact identifiers belong in SQL** (H1 sealed: Arm C `0.733` beats Arm A `0.722` on reuse, `A - C = -0.011 [-0.033, 0.000]`) while **behavioral patterns belong in Meko Collective Memory** (H2 sealed: `+0.907` on rotation and `+1.000` on unseen `mfa_fatigue`). Combining both in Arm D reaches `1.000` across reuse, rotation, and held-out `mfa_fatigue` at `0.00` benign step-ups per 100 benign accounts.

## 5. Presentation (10 pts)
- One-command local reproduction (`make demo`), clean `README.md`, `METHODOLOGY.md`, `docs/ARCHITECTURE.md`, 3 non-technical decision walkthroughs (`results/decision_walkthroughs.md`), sealed summary (`results/sealed_summary.md`), Windows 11 AMP runner (`scripts/amp_arm_d/`), and a timed 4:55 demo script (`DEMO_SCRIPT.md`) ready for owner video recording after Cloud parity and AMP runs.
