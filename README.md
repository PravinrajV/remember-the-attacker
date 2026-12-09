# Remember the Attacker

**An attacker that reacts to its own blocks.** Built for YugabyteDB ContextCon, Challenge 03. **[Demo video (4:36)](https://youtu.be/jLLmTFZEkYY)**

Remember the Attacker is a deterministic account takeover evaluation arena with four rule-based fraud detectors (Login, Device, Support, Transaction), a delayed Analyst agent, and a seeded bandit Attacker running on a synthetic customer stream. Confirmed behavioral attack patterns carry over to brand-new identifiers and to an attack family the system has never seen before (`mfa_fatigue`), and every step-up or block decision carries a plain-English explanation backed by the exact memory and playbook behind it.

> **Mechanism note:** All customer streams and attacks in this repository are synthetic and author-written. These results demonstrate the memory mechanism and compare architectures under controlled conditions; they aren't an industry benchmark.

---

## Quick Start

```bash
git clone https://github.com/PravinrajV/remember-the-attacker.git
cd remember-the-attacker
python3 -m venv .venv
make install
make test
make demo
```

Creating `.venv` first is required on Debian/Ubuntu systems where system `pip` is blocked, and the `Makefile` automatically uses `.venv/bin/*` when present. `make demo` runs the replay lane, adaptive lane, cross-play matrix, Cloud dry-run budget projection, and kill-checks on development seeds (`configs/dev.json`), then prints the primary, secondary, and kill-check tables. `make demo` falls back to a deterministic fake client when local Meko isn't running, so its numbers differ from the committed local Meko results.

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
| **Postgres Entity Store** | Exact-key entity joins on `RTA_PG_DSN` for Arm D (**local Postgres stand-in** locally and in CI; Windows 11 AMP runner in `scripts/amp_arm_d/`) | `PostgresEntityStore` in `src/rta/entity_store.py`, `scripts/amp_arm_d/amp_runner.py` |

---

## Key Architectural Finding: Behavioral Memory Drives Recall; SQL Benefits Were Not Tested Head to Head

An earlier owner pre-build spike ([`results/spike_summary.md`](results/spike_summary.md)) measured lower standalone exact-ID recall@5 in semantic search (0.596 locally, 0.45 on Cloud Free) and found that search-based write polling misses 7% to 15% of recent local writes (2 of 10 on Cloud within 7.8s), whereas confirming writes via `memory_get_by_id` succeeded 19/19 on the first call (Cloud median 661 ms). We therefore never poll by search and split exact-key joins (`EntityStore`) from behavioral pattern memory (Meko) in Arm D.

However, across both evaluation arenas in this repository, that exact-ID spike did **not** limit Arm A's recall:
- On the headline `freeze-v2` arena (`seeds 101..130`), Meko-only Arm A and hybrid Arm D tie identically (`0.933` overall, `1.000` rotation, `1.000` held-out `mfa_fatigue`).
- On the secondary `freeze-v3` quiet-reuse arena (`seeds 201..230`), Arm D beats Arm A (`1.000` vs `0.000`) **only under the frozen score weights** (`1 + 2.0 = 3.0 < 3.8`). Once exact-ID weights are equalized (`meko_exact_id_boost=3.5`), Meko-only Arm A reaches `0.980 [0.947, 1.000]` quiet-reuse recall and `0.925 [0.911, 0.939]` overall recall (matching Arm D's `0.928`), at `0.00` benign step-ups/100. Reruns of seeds 206 and 227 vary because Meko's top-5 sometimes misses the reused ID, so `0.980` is one sample.
- Plain takeaway: **these experiments do not show a recall need for SQL/Postgres.** Possible SQL benefits (determinism, auditability, quota cost, latency) were not measured head to head.

---

## Results

Every number below is labeled as **measured** (with exact command or result file) or **documented** (with URL).

### 1. Replay Lane on Dev Seeds 1 to 10 (`n=10`, **measured**)

Command:
```bash
PYTHONPATH=src:scripts python scripts/run_demo.py --config configs/dev.json --mode local
```
(Executed against local open-source Meko `1.20261207.0` and local PostgreSQL 16; full output in [`results/replay_primary.md`](results/replay_primary.md) and [`results/replay_secondary.md`](results/replay_secondary.md).)

| Arm | Overall Recall (95% CI) | Reuse Recall H1 (95% CI) | Rotation Recall H2 (95% CI) | Held-Out `mfa_fatigue` Recall | Benign Step-Ups / 100 | Mean Lead Time (min) | Cross-Agent-Only Catches / World | Status |
|---|---|---|---|---|---:|---:|---:|---|
| **A (shared Meko)** | 0.925 [0.917, 0.942] | 0.700 [0.667, 0.767] | 1.000 [1.000, 1.000] | not on dev seeds (see sealed table) | 0.00 | 33.93 | 9.10 | measured (local) |
| **B (isolated Meko)** | 0.225 [0.158, 0.300] | 0.167 [0.033, 0.333] | 0.244 [0.178, 0.322] | not on dev seeds (see sealed table) | 0.00 | 34.47 | 2.20 | measured (local) |
| **C (table only SQLite)** | 0.275 [0.225, 0.325] | 0.700 [0.667, 0.767] | 0.133 [0.078, 0.200] | not on dev seeds (see sealed table) | 0.00 | 48.73 | 1.30 | measured (local) |
| **D (local Postgres stand-in)** | 0.925 [0.917, 0.942] | 0.700 [0.667, 0.767] | 1.000 [1.000, 1.000] | not on dev seeds (see sealed table) | 0.00 | 34.87 | 9.10 | measured (local Postgres stand-in) |
| **A (0.40 sim miss gate)** *(sensitivity)* | 0.925 [0.917, 0.942] | 0.700 [0.667, 0.767] | 1.000 [1.000, 1.000] | not on dev seeds (see sealed table) | 0.00 | 33.60 | 9.10 | measured (local) |

**Paired whole-seed differences (2,000 bootstrap resamples, measured on dev seeds 1 to 10):**
- **H1 (`A - C` on identifier reuse):** `0.000 [0.000, 0.000]` on recall (we do not compare mean lead times across arms with different caught sets, because C catches far fewer attacks than A and comparing means over different subsets is a selection effect).
- **H2 (`A - C` and `D - C` on identifier rotation / behavior change):** **`+0.867 [0.800, 0.922]`** (95% CI strictly above 0).
- **Shared vs isolated (`A - B` on rotation):** **`+0.756 [0.678, 0.822]`**.
- **Primary sealed metric (`mfa_fatigue` recall on sealed seeds 101 to 130, tag `freeze-v2`, measured):** see Section 1b below and [`results/sealed_summary.md`](results/sealed_summary.md).

### 1b. Sealed Held-Out Replay Lane (`seeds 101..130`, `n=30`, tag `freeze-v2`, **measured**)

An initial sealed run on `freeze-v1` had contaminated Arm D numbers due to Arm A and Arm D sharing `rta-{run_id}-patterns` (preserved for audit transparency in [`results/sealed_run1_contaminated_D.md`](results/sealed_run1_contaminated_D.md)). Following Amendment 1 in [`docs/PREREG.md`](docs/PREREG.md) (arm-specific datapacks with fail-fast emptiness checks, explicit `simulated_retrieval_miss_rate=0.0` headline config, and opaque event IDs), `freeze-v2` (commit `f8c73f6`, tag `71eb1816`) was evaluated on sealed seeds `101..130` with exact 938-byte `docs/heldout-family-spec.md` (`sha256: d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`) against fresh local open-source Meko `1.20261207.0` and local PostgreSQL 16 (evaluation code unchanged since `freeze-v2`; full tables in [`results/sealed_summary.md`](results/sealed_summary.md)):

| Arm | Overall Recall (95% CI) | Reuse Recall H1 (95% CI) | Rotation Recall H2 (95% CI) | Held-Out `mfa_fatigue` Recall (95% CI) | Benign Step-Ups / 100 | Mean Lead Time (min) | Cross-Agent-Only Catches / World |
|---|---|---|---|---|---:|---:|---:|
| **A (shared Meko)** | 0.933 [0.922, 0.944] | 0.733 [0.689, 0.778] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.00 | 60.01 | 9.20 |
| **B (isolated Meko)** | 0.531 [0.492, 0.569] | 0.256 [0.189, 0.333] | 0.622 [0.574, 0.670] | 0.833 [0.780, 0.887] | 0.00 | 64.30 | 5.60 |
| **C (table only SQLite)** | 0.250 [0.225, 0.275] | 0.733 [0.689, 0.778] | 0.089 [0.059, 0.118] | 0.000 [0.000, 0.000] | 0.00 | 54.89 | 1.00 |
| **D (local Postgres stand-in)** | 0.933 [0.922, 0.944] | 0.733 [0.689, 0.778] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.00 | 60.16 | 9.20 |
| **A (0.40 sim miss gate)** *(sensitivity)* | 0.933 [0.922, 0.944] | 0.733 [0.689, 0.778] | 1.000 [1.000, 1.000] | 1.000 [1.000, 1.000] | 0.00 | 57.81 | 9.20 |

**Sealed paired whole-seed differences (2,000 bootstrap resamples):**
- **H1 (`A - C` on `identifier_reuse`):** `0.000 [0.000, 0.000]` (**PASS (exact tie)**: SQLite table matches shared Meko on exact reuse).
- **H2 (`A - C` / `D - C` on rotation & behavior change):** `+0.911 [0.881, 0.941]` / `+0.911 [0.881, 0.941]` (**PASS**).
- **H2 primary (`A - C` / `D - C` on unseen `mfa_fatigue`):** `+1.000 [1.000, 1.000]` / `+1.000 [1.000, 1.000]` (**PASS**).
- **Shared vs isolated (`A - B` on `mfa_fatigue`):** `+0.167 [0.113, 0.220]`.
- **Clean Arm D vs Arm A (`D - A`):** `0.000 [0.000, 0.000]` across all recall slices. On the `freeze-v2` arena, Arm D's SQL half adds **no recall** over Arm A; Meko behavioral pattern memory is the deciding signal in both arms (and the `60.16` vs `60.01` min lead-time CIs overlap almost completely).
- **Sealed adaptive lane (`seed=101`):** Arms A and D achieve `1.000` catch rate (attacker never recovers, 6 rounds censored); Arm B `0.417` and Arm C `0.250` (attacker recovers in 1 round).
- **Reproducibility note (F5):** These `freeze-v2` numbers reproduce **only from the `freeze-v2` git tag** (`f8c73f6`, tag `71eb1816`), because commit `0cc961f` (N6) added an RNG tie-break for same-minute timestamps in `src/rta/generator.py` that altered event order (seed 101 world hash `d12cc1764deae21c` at `freeze-v2` vs `7196fe972e73ece8` at HEAD).
- **Post-hoc all-search miss sensitivity on seeds 101..130 (F6, measured at HEAD, `results/sealed_miss_sensitivity.json`):** Dropping 20% or 40% of all Arm A Meko searches yields Overall Recall `0.925 [0.908, 0.942]` (`-0.008`) at 0.20 and `0.897 [0.875, 0.917]` (`-0.036 [-0.056, -0.019]`) at 0.40, Rotation Recall `0.989` (`-0.011`) and `0.963 [0.941, 0.985]` (`-0.037 [-0.059, -0.015]`), and Held-Out `mfa_fatigue` Recall `1.000` and `0.993 [0.980, 1.000]` at `0.00` benign step-ups/100 (full table in [`results/sealed_summary.md`](results/sealed_summary.md); reproduce with `PYTHONPATH=src:. python scripts/run_posthoc_sensitivity.py --suite sealed-miss --mode local --rates 0.0,0.20,0.40`).

### 1c. Secondary Pre-Registered Experiment: Quiet Reuse Slice (`seeds 201..230`, `n=30`, tag `freeze-v3`, **measured**)

Designed and pre-registered in Amendment 2 of [`docs/PREREG.md`](docs/PREREG.md) *after* `freeze-v2` showed `D == A`, to test whether SQL exact-key joins add recall **under the frozen weights** when an attacker reuses confirmed-bad infrastructure **without** emitting a multi-stage behavioral pattern (`quiet_reuse`, 5/world) alongside rotated attacks (5/world). Full table in [`results/quiet_reuse_summary.md`](results/quiet_reuse_summary.md):

| Arm | Quiet Reuse Recall (95% CI) | Rotation Recall (95% CI) | Overall Recall (95% CI) | Benign Step-Ups / 100 |
|---|---|---|---|---:|
| **A (shared Meko)** | 0.000 [0.000, 0.000] | 0.989 [0.972, 1.000] | 0.511 [0.497, 0.525] | 0.00 |
| **B (isolated Meko)** | 0.000 [0.000, 0.000] | 0.300 [0.239, 0.372] | 0.150 [0.119, 0.186] | 0.00 |
| **C (table only SQLite)** | 1.000 [1.000, 1.000] | 0.239 [0.183, 0.300] | 0.553 [0.525, 0.583] | 0.00 |
| **D (local Postgres stand-in)** | 1.000 [1.000, 1.000] | 0.989 [0.972, 1.000] | 0.928 [0.914, 0.942] | 0.00 |
| **A (0.20 all-search miss)** *(sensitivity)* | 0.000 [0.000, 0.000] | 0.983 [0.967, 1.000] | 0.500 [0.486, 0.514] | 0.00 |
| **A (0.40 all-search miss)** *(sensitivity)* | 0.000 [0.000, 0.000] | 0.933 [0.889, 0.972] | 0.475 [0.453, 0.497] | 0.00 |
| **A (`meko_exact_id_boost=3.5`)** *(post-hoc weight sensitivity)* | 0.980 [0.947, 1.000] | 1.000 [1.000, 1.000] | 0.925 [0.911, 0.939] | 0.00 |

- **H3a (Quiet Reuse, under the frozen weights):** **PASS** *(by construction of the frozen weights; not evidence that SQL is required)* (`D - A = +1.000 [1.000, 1.000]`, `C - A = +1.000 [1.000, 1.000]`). Under the frozen weights, Arm A's exact-ID hit (`+2.0`) plus local score `1` reaches `3.0 < 3.8` (`ALLOW`), vs SQL `5.5` (`BLOCK`). Equalizing Arm A's exact-ID boost to `+3.5` (`results/quiet_reuse_weight_sensitivity.json`; reproduce with `PYTHONPATH=src:. python scripts/run_posthoc_sensitivity.py --suite quiet-reuse-weights --mode local --meko-exact-id-boost 3.5`) lifts Arm A to `0.980 [0.947, 1.000]` quiet-reuse recall and `0.925 [0.911, 0.939]` overall recall at `0.00` benign step-ups/100, matching Arm D (`0.928`). Reruns of seeds 206 and 227 vary because Meko's top-5 sometimes misses the reused ID, so `0.980` is one sample.
- **H3b (Hybrid Advantage on Mixed Stream, under the frozen weights):** **PASS** *(by construction of the frozen weights; not evidence that SQL is required)* (`D - A = +0.417 [0.406, 0.428]`, `D - C = +0.375 [0.347, 0.400]`).
- **All-search miss stress (N5):** Dropping 40% of all Arm A Meko searches measurably reduces Arm A rotation recall by `-0.056 [-0.094, -0.017]` (`0.989 -> 0.933`).

### 2. Adaptive Lane and Frozen Cross-Play (`dev seed 11`, **measured**)

These numbers are for **dev seed 11** (see [`results/sealed_summary.md`](results/sealed_summary.md) Section 5 and [`results/adaptive_seed101_trace.json`](results/adaptive_seed101_trace.json) for **sealed seed 101**). Full dev tables in [`results/adaptive_trajectories.md`](results/adaptive_trajectories.md) and [`results/crossplay_matrix.md`](results/crossplay_matrix.md):
- **Arm A (shared Meko)** & **Arm D (local Postgres stand-in)**: **1.000** defense catch rate; attacker **never recovered** (**6 rounds, censored = True**); **36** and **38** traced decisions respectively.
- **Arm C (table only SQLite)**: **0.333** catch rate; attacker recovered in **1 round** by rotating identifiers after Round 0's block.
- **Arm B (isolated Meko)**: **0.250** catch rate; attacker recovered in **1 round**.
- **Frozen cross-play**: The attacker policy learned against Arm C drives Arm C down to **0.250**, yet Arms A and D still catch **0.917** of that exact same policy.

### 3. Kill-Checks ([`results/kill_checks.md`](results/kill_checks.md))
1. Dev transfer check (`A - C` and `D - C` rotated-ID 95% CI > 0): **PASS** *(measured)*.
2. Attacker Meko reads change tactic choices: **PASS** *(measured)*.
3. Local vs Cloud parity (<= 10% disagreement): **PASS** *(measured live on `cloud-v2`: **7 / 1,566 = 0.45%** disagreement; all 7 are local `BLOCK` vs Cloud `STEP_UP` on attack events, zero `ALLOW` flips, zero catch/miss changes; [`results/cloud/cloud_parity_report.json`](results/cloud/cloud_parity_report.json))*.

### 4. Measured Meko Cloud Live Run (`cloud-v2`) and AMP Postgres Run
- **Free lifetime quotas** (**documented**, https://docs.mekodata.ai/reference/mcp-server/#usage-quotas): 1,000 `memory_search`, 1,000 `kb_search`, 1,000 `context_search`, 10,000 `memory_add`, 1,000 `conversation_turn`, 10 `datapack_create`, 100 MB KB, 5 MB per file.
- **Live Cloud `cloud-v2` parity usage** (**measured**, [`results/cloud/cloud_usage.md`](results/cloud/cloud_usage.md), [`results/cloud/meko_usage.json`](results/cloud/meko_usage.json)): **103 / 1,000** `memory_search` (`45` baseline + `58` session = 10.3%), **80 / 10,000** `memory_add` (0.8%), **13 / 1,000** `kb_search` (1.3%), **7 / 1,000** `context_search` (0.7%), **22 / 1,000** `conversation_turn` (2.2%, incl. +1 preflight), **6 / 10** `datapack_create` (`4` baseline + `2` new, reaching our hard cap of `6/6`; `configs/cloud_demo.json` now locks further datapack creation). Unmetered session calls: `conversation_create=12`, `knowledgebase_upload_document=5`, `knowledgebase_document_status=31`.
- **Live Cloud latency** (**measured** from one US-East client, network included; 212 live calls, 110.1 s in calls, 119 s wall; raw timings in [`results/cloud/live_call_timings.json`](results/cloud/live_call_timings.json)):

| Tool | n | Median | p95 | Max |
|---|---:|---:|---:|---:|
| `memory_search` | 58 | 785 ms | 1,037 ms | 1,138 ms |
| `memory_add` | 50 | 397 ms | 590 ms | 918 ms |
| `knowledgebase_document_status` | 31 | 140 ms | 202 ms | 273 ms |
| `conversation_add_message` | 21 | 334 ms | 734 ms | 1,171 ms |
| `conversation_create` | 12 | 296 ms | 700 ms | 700 ms |
| `knowledgebase_search` | 12 | 531 ms | 703 ms | 703 ms |
| `context_search` | 6 | 1,163 ms | 2,127 ms | 2,127 ms |
| `memory_get_by_id` | 6 | 670 ms | 1,163 ms | 1,163 ms |
| `memory_promote` | 6 | 194 ms | 306 ms | 306 ms |
| `knowledgebase_upload_document` | 5 | 216 ms | 673 ms | 673 ms |
| `datapack_create` | 2 | 620 ms | 632 ms | 632 ms |
| `datapack_list` | 2 | 141 ms | 143 ms | 143 ms |
| `selflearning_status` | 1 | 170 ms | *(failed, handled as optional)* | |

- **Meko Cloud AMP Postgres run** (**measured** on the real Meko AMP database from one Windows client via `scripts/amp_arm_d/`, SQL entity-store half of Arm D only; [`results/amp/amp_arm_d_results.json`](results/amp/amp_arm_d_results.json)): **30 sealed seeds (`101..130`)**, **4,249 queries**, insert median **119.7 ms** / p90 **167.3 ms**, select median **112.4 ms** / p90 **160.1 ms**, **541 s** wall time, **0** SQLite parity mismatches, tables dropped cleanly, server version string **`PostgreSQL 18.2`**.

---

## Limits and Honest Scope

- **Synthetic author-written attacks:** Built to test the memory mechanism cleanly; doesn't replace production fraud telemetry.
- **No recall need shown for SQL/Postgres:** Across both arenas, Meko-only Arm A matches hybrid Arm D on recall once exact-ID weights are equal (`0.933` vs `0.933` on `101..130` at the frozen weights; `0.925` vs `0.928` on `201..230` with `meko_exact_id_boost=3.5`). Arm D's quiet-reuse win holds only under the frozen weights. Possible SQL benefits (determinism, auditability, quota cost, latency) were not measured head to head.
- **Arm D local Postgres stand-in vs AMP Postgres:** Sealed replay tables run Arm D against a local PostgreSQL 16 container (**D (local Postgres stand-in)**). The separate Windows runner (`scripts/amp_arm_d/`) measured **the SQL entity-store half of Arm D only** on real Meko Cloud AMP (`PostgreSQL 18.2`, 30 sealed seeds, 4,249 queries, 0 SQLite parity mismatches, 541 s wall; [`results/amp/amp_arm_d_results.json`](results/amp/amp_arm_d_results.json)).
- **Analyst `entities_used` asymmetry:** On delayed confirmation, the Analyst passes observed `entities_used` (IP, device, phone, payee) into the SQL `EntityStore` (`mark_confirmed_entities`) for Arms C and D, whereas Meko-only Arm A writes narrative behavioral patterns without an exact-key SQL table (intentional architectural split, documented in `METHODOLOGY.md`).
- **Cloud datapack cap reached (`6/6`):** The live `cloud-v2` parity run used the final 2 datapacks under our cap of 6 (`configs/cloud_demo.json` refuses any further datapack creation).
- **No paid LLM calls:** All Analyst summaries and walkthroughs are deterministic templates (`ANALYST_LLM=off`).

---

## Owner Instructions: Running Meko Cloud and AMP Safely

Never commit `.env`, `dsn.json`, API keys, DSNs, or `results/meko_usage.json`.

### A. Meko Cloud Parity Run (`make cloud-demo`)
1. Inspect the dry-run budget projection (zero network calls; verifies `<= 250` `memory_search` and `<= 6` total datapacks for `run_id=cloud-v2`):
   ```bash
   make cloud-dry-run
   ```
2. Run the live Cloud demo + 1,000-event parity slice (prints the dry-run projection first before sending any live request, and computes Kill-Check 3 disagreement against `results/local_parity_seed12.json`):
   ```bash
   export RTA_ALLOW_CLOUD=1
   export RTA_MEKO_API_KEY="<your-meko-cloud-key>"
   make cloud-demo
   ```
3. `src/rta/budget.py` enforces the 70% stop line before sending every call, never retries `free_tier_limit_reached`, and strips `datapack_owner_name` and `datapack_owner_email_id` from all outputs.

### B. SQL Entity-Store Half of Arm D on Meko Cloud AMP (`PostgreSQL 18.2`, Windows 11 PowerShell)
Pure-Python `pg8000 1.31.2` runner with per-Python (3.10 to 3.13) SHA-256 hashed requirements (no C compiler required), TLS `sslmode=require`, batched multi-row inserts + single `UNION ALL` lookups, automatic table drop and `dsn.json` deletion in `finally:`. Exercises **the SQL entity-store half of Arm D only** (measuring AMP `PostgreSQL 18.2` connectivity, latency, query counts, and SQLite parity; no Meko behavioral memory):
```powershell
# 1. Dry-run query count (zero network calls):
.\scripts\amp_arm_d\run.ps1 -DryRun -Seeds 101..130

# 2. Live run via env var (full pre-registered sealed split 101..130):
$env:RTA_AMP_DSN = "postgresql://..."
.\scripts\amp_arm_d\run.ps1 -Seeds 101..130

# Or via local git-ignored scripts\amp_arm_d\dsn.json (auto-deleted in finally):
.\scripts\amp_arm_d\run.ps1 -Seeds 101..130 -DsnFile .\scripts\amp_arm_d\dsn.json

# Or offline with a pre-downloaded wheels folder (--no-index --find-links):
.\scripts\amp_arm_d\run.ps1 -Seeds 101..130 -WheelDir .\wheels -DsnFile .\scripts\amp_arm_d\dsn.json
```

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
