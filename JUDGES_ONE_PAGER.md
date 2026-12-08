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
- **Conversations & Decision Traces (`conversation_create`, `conversation_add_message`):** Every STEP_UP and BLOCK records reasoning and plan (326 traced decisions on Arm A and 366 on Arm D across 10 dev worlds; 37 and 36 in the adaptive demo world). ALLOWs aren't traced.
- **Artifacts (`artifact_put`) & Optional Self-Learning:** Scrubbed Markdown evaluation reports stored as Meko artifacts; `selflearning_status` called opportunistically and logged when available.
- **Postgres Entity Store (Arm D):** Implemented via a single `EntityStore` interface with identical SQLite (Arm C) and Postgres (Arm D) backends (`src/rta/entity_store.py`). Locally and in CI, Arm D runs as **D (local Postgres stand-in)**. Connectivity to Meko Cloud's AMP Postgres database is **unverified**: `[PENDING: verify Meko Cloud AMP Postgres connectivity from a host with raw TCP egress]`.

## 2. Impact and Usefulness (25 pts)
- **Real problem:** Account takeover rings rapidly burn IPs, devices, phone numbers, and mule payees after a single block, blinding exact-key blocklists.
- **Measured dev impact (local Meko `1.20261207.0` + local Postgres 16, seeds 1 to 10, 0.00 benign step-ups / 100 benign accounts):**
  - On rotated-identifier / behavior-shifted attacks, **Arm A (shared Meko)** and **Arm D (local Postgres stand-in)** reach **1.000** recall vs **0.133** for **Arm C (SQLite table only)** and **0.233** for **Arm B (isolated Meko)** (paired diff `A - C = +0.867 [0.800, 0.922]`, `D - C = +0.867 [0.800, 0.922]`).
  - **9.1 to 10.0** of 12 attacks per world are caught *only* through cross-agent memory (missed by every single detector replayed alone).
  - Every BLOCK/STEP_UP generates a plain-English explanation citing observables, entity matches, promoted patterns, and playbook actions (`results/decision_walkthroughs.md`), with zero paid LLM calls (`ANALYST_LLM=off`).
- **Sealed held-out result (`mfa_fatigue`, seeds 101 to 130):** `[PENDING: run scripts/run_sealed.py after tagging freeze-v1 and replacing docs/heldout-family-spec.md with the exact local spike spec]`
- **Cloud parity & live Cloud usage:** `[PENDING: run make cloud-demo on owner machine with RTA_ALLOW_CLOUD=1 and verify <= 10% local vs Cloud disagreement]`

## 3. Technical Execution (20 pts)
- **Determinism & leakage guards:** Byte-identical seeded worlds across Python processes; automated leakage tests confirm zero ground-truth fields, attack IDs, or family names ever enter detector inputs or Meko write payloads.
- **Pre-registered sealed discipline:** `docs/PREREG.md` + SHA-256 log (`docs/prereg-log.txt`); `scripts/run_sealed.py` refuses sealed runs without tag `freeze-v1` and a clean working tree.
- **Budget guard & hygiene:** `src/rta/budget.py` enforces a 70% Free-tier stop line before every call, never retries `free_tier_limit_reached`, and provides `make cloud-dry-run` (projected 216/1,000 searches = 21.6%). `src/rta/scrub.py` strips owner names/emails and secrets from all outputs.
- **Tests & secret-free CI:** 28 passing pytest checks (~91% coverage), `ruff` clean, and GitHub Actions running pinned local Meko `1.20261207.0` (SHA-256 verified) + Postgres 16 with zero `secrets.*`.

## 4. Innovation (15 pts)
- **Reactive bandit attacker:** Pivots between identifier reuse, identifier rotation, and behavior change using outcomes stored in its own Meko datapack. In the adaptive lane (`seed=11`), the attacker defeats the SQLite table in **1 round** (driving Arm C to **0.333** catch rate, **0.250** in frozen cross-play) but **never recovers** against Arm A or Arm D (**6 rounds, censored**, **1.000** catch rate, **0.917** cross-play catch rate).
- **Four-way ablation & architectural finding:** Quantifying exact-ID retrieval limits (local account-id recall@5 0.596; Cloud 0.45) proves why **exact identifiers belong in SQL** (H1: Arm C matches Arm A at 0.700 reuse recall and catches 16.6 min earlier) while **behavioral patterns belong in Meko Collective Memory** (H2: +0.867 recall gain on rotated attacks).

## 5. Presentation (10 pts)
- One-command local reproduction (`make demo`), clean `README.md`, `METHODOLOGY.md`, `docs/ARCHITECTURE.md`, 3 non-technical decision walkthroughs (`results/decision_walkthroughs.md`), and a timed 4:55 video script (`DEMO_SCRIPT.md`).
- **Demo video link:** `[PENDING: owner records and uploads under-5-minute demo video]`
