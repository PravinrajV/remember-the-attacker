# Remember the Attacker

**An attacker that reacts to its own blocks.** Built for YugabyteDB ContextCon, Challenge 03.

Remember the Attacker is a deterministic account takeover evaluation arena with four rule-based fraud detectors (Login, Device, Support, Transaction), a delayed Analyst agent, and a seeded bandit Attacker running on a synthetic customer stream. Confirmed behavioral attack patterns carry over to brand-new identifiers and to an attack family the system has never seen before (`mfa_fatigue`), and every step-up or block decision carries a plain-English explanation backed by the exact memory and playbook behind it.

> **Mechanism note:** All customer streams and attacks in this repository are synthetic and author-written. These results demonstrate the memory mechanism and compare architectures under controlled conditions; they aren't an industry benchmark.

---

## Quick Start

```bash
make install
make lint
make test
make demo
```

`make demo` runs the replay lane, adaptive lane, cross-play matrix, Cloud dry-run budget projection, and kill-checks on development seeds (`configs/dev.json`), then prints the primary, secondary, and kill-check tables. If local open-source Meko (`1.20261207.0`) is running at `http://127.0.0.1:7777/mcp`, `make demo` uses it automatically; otherwise it falls back to the deterministic recording fake client.

To run against local Meko and local PostgreSQL (matching CI):

```bash
./scripts/install_local_meko.sh
/tmp/meko-install/meko-1.20261207.0/bin/meko start --data-dir /tmp/meko-data
export MEKO_LOCAL_TOKEN="$(/tmp/meko-install/meko-1.20261207.0/bin/meko token --data-dir /tmp/meko-data)"
export RTA_PG_DSN="postgresql://127.0.0.1:5432/rta_local"
make demo
```

---

## Architecture

```
  Seeded Stream Generator (300 customers, ~2,000 events/world, zero labels in events)
           |
           +--> Four Rule Detectors: Login, Device, Support, Transaction
           |      - Write short entity risk sentences ONLY at local score >= 2
           |      - Query memory ONLY on identity/money events at local score >= 1
           |
           +--> SQL EntityStore (Arms C & D)        +--> Meko Context (Arms A, B, D)
           |      - Exact ID joins: IP, device,     |      - rta-<run>-signals (raw risk)
           |        phone, payee, account signals   |      - rta-<run>-patterns (confirmed
           |      - SQLite (Arm C)                  |        patterns + Collective Memory
           |      - Postgres (Arm D local stand-in) |        via memory_promote + KB)
           |                                        |      - rta-<run>-attacker (bandit log)
           |                                        |      - Decision trace conversations
           |                                        |      - Artifact store (scrubbed report)
           v                                        v
     Delayed Analyst (context_search -> memory_add -> memory_promote)
           |
           v
     Seeded Bandit Attacker (6 rounds x 2 attacks = 12/world; rotates IDs & shifts behavior)
```

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for full details.

---

## How Meko Is Used

| Meko Feature | Purpose in Remember the Attacker | Code Path |
|---|---|---|
| **Datapacks (reused by name)** | Separate `rta-<run>-signals`, `rta-<run>-patterns`, `rta-<run>-attacker`, and Arm B's 4 isolated detector datapacks | `MekoClient.ensure_datapack` in `src/rta/meko_client.py`, `DefenseArm._setup_datapacks` in `src/rta/arms.py` |
| **Memory (`memory_add`, `memory_search`, `memory_get_by_id`)** | Short plain-English risk sentences (score >= 2), gated behavioral reads (score >= 1), write confirmation without search-polling | `src/rta/meko_client.py`, `src/rta/arms.py` |
| **Collective Memory (`memory_promote`)** | Analyst promotes delayed confirmed behavioral patterns into shared Collective Memory | `DefenseArm.confirm_incident_delayed` in `src/rta/arms.py` |
| **Context Search (`context_search`)** | Analyst gathers cross-detector evidence across memory, KB, and traces before synthesizing patterns | `DefenseArm.confirm_incident_delayed` in `src/rta/arms.py` |
| **Knowledge Base (`knowledgebase_upload_document`, `knowledgebase_search`)** | Five original fraud playbooks in `playbooks/` (< 100 KB total) searched on every BLOCK decision | `HttpMekoClient.upload_kb_file`, `DefenseArm.process_event` in `src/rta/arms.py` |
| **Conversations & Decision Traces (`conversation_create`, `conversation_add_message`)** | Every STEP_UP and BLOCK records reasoning and plan; ALLOWs aren't traced to conserve quota | `DefenseArm.process_event` in `src/rta/arms.py`, `results/decision_walkthroughs.md` |
| **Artifacts (`artifact_put`)** | Stores scrubbed Markdown evaluation reports inside Meko | `_write_result_tables` in `src/rta/cli.py` |
| **Self-Learning (`selflearning_status`)** | Optional call at end of world; cleanly skipped if unavailable on local Meko | `MekoClient.optional_selflearning_status` in `src/rta/meko_client.py` |
| **Postgres Entity Store** | Exact-key entity joins on `RTA_PG_DSN` for Arm D (**local Postgres stand-in** locally and in CI; Meko Cloud AMP database connectivity is **unverified**) | `PostgresEntityStore` in `src/rta/entity_store.py` |

---

## Key Architectural Finding: Exact IDs in SQL, Behavior in Meko Memory

Prior spike measurements showed that exact identifier lookup through semantic memory search isn't reliable enough on its own:
- **Local Meko** (`1.20261207.0`): account-id recall@5 **0.596**, overall **0.806** (95% CI 0.781 to 0.832) *(measured in owner pre-build spike)*.
- **Meko Cloud Free** (20 events): **0.45** (95% CI 0.26 to 0.66) *(measured in owner pre-build spike)*.
- **Write visibility**: 7% to 15% of local writes didn't rank in top-3 search within 2s, and 2 of 10 Cloud writes didn't rank in 4 polls up to 7.8s *(measured in owner pre-build spike)*. Confirming via `memory_get_by_id` succeeded 19/19 on the first call (Cloud median 661 ms; REST `GET /memories` median 140 ms).

Therefore, this system never polls by search, puts exact identifier joins in SQL (`EntityStore`), and uses Meko memory and Collective Memory for what semantic retrieval excels at: generalizing behavioral attack patterns across rotated identifiers and unseen attack families.

---

## Results

Every number below is labeled as **measured** (with exact command), **documented** (with URL), or **unverified**.

### 1. Replay Lane on Dev Seeds 1 to 10 (`n=10`, **measured**)

Command:
```bash
PYTHONPATH=src:scripts python scripts/run_demo.py --config configs/dev.json --mode local
```
(Executed against local open-source Meko `1.20261207.0` and local PostgreSQL 16; full output in [`results/replay_primary.md`](results/replay_primary.md) and [`results/replay_secondary.md`](results/replay_secondary.md).)

| Arm | Overall Recall (95% CI) | Reuse Recall H1 (95% CI) | Rotation Recall H2 (95% CI) | Held-Out `mfa_fatigue` Recall | Benign Step-Ups / 100 | Mean Lead Time (min) | Cross-Agent-Only Catches / World | Status |
|---|---|---|---|---|---:|---:|---:|---|
| **A (shared Meko)** | 0.925 [0.917, 0.942] | 0.700 [0.667, 0.767] | 1.000 [1.000, 1.000] | pending sealed run | 0.00 | 32.10 | 9.10 | measured (local) |
| **B (isolated Meko)** | 0.208 [0.150, 0.275] | 0.133 [0.033, 0.233] | 0.233 [0.156, 0.311] | pending sealed run | 0.00 | 35.81 | 2.10 | measured (local) |
| **C (table only SQLite)** | 0.275 [0.225, 0.325] | 0.700 [0.667, 0.767] | 0.133 [0.078, 0.200] | pending sealed run | 0.00 | 48.73 | 1.30 | measured (local) |
| **D (local Postgres stand-in)** | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | pending sealed run | 0.00 | 34.81 | 10.00 | measured (local Postgres stand-in) |

**Paired whole-seed differences (2,000 bootstrap resamples, measured on dev seeds 1 to 10):**
- **H1 (`A - C` on identifier reuse):** `0.000 [0.000, 0.000]` on recall, and Arm C achieves **48.73 min** lead time vs Arm A's **32.10 min** (exact SQL keys match A on reuse recall and catch earlier).
- **H2 (`A - C` and `D - C` on identifier rotation / behavior change):** **`+0.867 [0.800, 0.922]`** (95% CI strictly above 0).
- **Shared vs isolated (`A - B` on rotation):** **`+0.767 [0.689, 0.844]`**.
- **Primary sealed metric (`mfa_fatigue` recall on sealed seeds 101 to 130):** **unverified** (waiting for owner to tag `freeze-v1` and run `scripts/run_sealed.py`).

### 2. Adaptive Lane and Frozen Cross-Play (`seed=11`, **measured**)

Full tables in [`results/adaptive_trajectories.md`](results/adaptive_trajectories.md) and [`results/crossplay_matrix.md`](results/crossplay_matrix.md):
- **Arm A (shared Meko)** & **Arm D (local Postgres stand-in)**: **1.000** defense catch rate; attacker **never recovered** (**6 rounds, censored = True**); **37** and **36** traced decisions respectively.
- **Arm C (table only SQLite)**: **0.333** catch rate; attacker recovered in **1 round** by rotating identifiers after Round 0's block.
- **Arm B (isolated Meko)**: **0.333** catch rate; attacker recovered in **1 round**.
- **Frozen cross-play**: The attacker policy learned against Arm C drives Arm C down to **0.250**, yet Arms A and D still catch **0.917** of that exact same policy.

### 3. Kill-Checks ([`results/kill_checks.md`](results/kill_checks.md))
1. Dev transfer check (`A - C` and `D - C` rotated-ID 95% CI > 0): **PASS** *(measured)*.
2. Attacker Meko reads change tactic choices: **PASS** *(measured)*.
3. Local vs Cloud parity (<= 10% disagreement): **PENDING_CLOUD_RUN** *(unverified until owner runs Cloud parity)*.

### 4. Meko Free Quotas and Cloud Budget Guard
- Free lifetime quotas (**documented**, https://docs.mekodata.ai/reference/mcp-server/#usage-quotas): 1,000 `memory_search`, 1,000 `kb_search`, 1,000 `context_search`, 10,000 `memory_add`, 1,000 `conversation_turn`, 10 `datapack_create`, 100 MB KB, 5 MB per file.
- Cloud dry-run projection (`make cloud-dry-run`, **measured dry-run**, [`results/cloud_usage.md`](results/cloud_usage.md)): **216 / 1,000** `memory_search` (21.6%, including 36 prior baseline), **179 / 10,000** `memory_add` (1.8%, including 20 baseline), **5 / 10** `datapack_create` (50.0%, including 2 baseline). Live Cloud call counts for `kb_search` and `conversation_turn` are **unverified** until the owner runs `make cloud-demo` (local measurements show ~37 traced turns per adaptive world).

---

## Limits and Unverified Claims

- **Synthetic author-written attacks:** Built to test the memory hypothesis cleanly; doesn't replace production fraud telemetry.
- **Dev sample size (`n=10` local):** Sealed seeds `101..130` (`mfa_fatigue`) haven't been run yet; they require tagging `freeze-v1` first via `scripts/run_sealed.py`.
- **Arm D Meko Cloud AMP database:** **unverified**. Local and CI runs use a local PostgreSQL 16 service container labeled **D (local Postgres stand-in)**.
- **Meko Cloud live runs and parity:** **unverified** in this build (Cloud API key never enters CI or the cloud build agent).
- **Original local `spike/heldout-family-spec.md`:** Not present in the repository at launch; `docs/heldout-family-spec.md` was reconstructed from the build brief spec summary and hash-pinned in `docs/heldout-family-spec.sha256`. The owner should replace it with the original file (sha256 `d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`) before tagging `freeze-v1`.
- **No paid LLM calls:** All Analyst summaries and walkthroughs are deterministic templates (`ANALYST_LLM=off`).

---

## Owner Instructions: Running Meko Cloud Safely

Never commit `.env`, API keys, DSNs, or `results/meko_usage.json`.

1. Inspect the dry-run budget projection (zero network calls):
   ```bash
   make cloud-dry-run
   cat results/cloud_usage.md
   ```
2. Initialize the gitignored counter file `results/meko_usage.json` with your current portal usage (Settings > Usage), export credentials in your local shell only, and opt in explicitly:
   ```bash
   export MEKO_API_KEY="<your-meko-cloud-key>"
   export RTA_ALLOW_CLOUD=1
   printf '{"totals": {"memory_search": 36, "memory_add": 20, "datapack_create": 2}}\n' > results/meko_usage.json
   make cloud-demo
   ```
3. `src/rta/budget.py` enforces the 70% stop line before sending every call, never retries `free_tier_limit_reached`, and strips `datapack_owner_name` and `datapack_owner_email_id` from all outputs.

---

## Repository Docs
- [`METHODOLOGY.md`](METHODOLOGY.md): Pre-registration, seeds, thresholds, metrics, and ID-retrieval finding.
- [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md): Timed under-5-minute demo video script.
- [`JUDGES_ONE_PAGER.md`](JUDGES_ONE_PAGER.md): Rubric-mapped summary for judges.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): System diagram and design notes.
- [`docs/PREREG.md`](docs/PREREG.md) and [`docs/prereg-log.txt`](docs/prereg-log.txt): Pre-registered hypotheses and SHA-256 log.
- [`results/decision_walkthroughs.md`](results/decision_walkthroughs.md): Plain-English "explain this decision" traces.

## License
MIT License. Copyright (c) 2026 Pravinraj Vincent.
