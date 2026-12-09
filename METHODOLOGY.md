# Methodology: Remember the Attacker

## 1. Experimental Question
Does shared behavioral memory (Meko signals, promoted Collective Memory patterns, and playbooks) improve account takeover detection when attackers rotate identifiers or launch an unseen attack family, compared against isolated per-detector memory and an exact-key SQL table?

Because all data and attacks are synthetic and author-written, this experiment tests the **memory mechanism** under controlled conditions rather than claiming a production fraud benchmark.

---

## 2. Synthetic World Design (`src/rta/generator.py`)
- **Determinism:** A single integer seed initializes `numpy.random.default_rng(seed)`. Canonical JSONL serialization produces byte-identical event files across runs and across separate Python processes (verified by SHA-256 in `tests/test_generator.py`).
- **Scale:** 300 customers and ~2,000 events per world across 8 event types (`login`, `device_enroll`, `password_reset`, `payee_add`, `transfer`, `support_contact`, `mfa_prompt`, `mfa_approve`) over 6 simulated days (6 rounds x 2 attacks = 12 attacks per world).
- **Dev attack families (seeds 1 to 30):** `credential_stuffing`, `sim_swap`, `session_hijack`, `slow_burn`, `support_social_engineering`.
- **Benign look-alikes:** Generated from the same code paths (`traveler_new_phone`, `real_sim_upgrade`, `forgotten_password_night`, `shared_family_device`, `payday_spike`, plus `phone_replacement` on sealed seeds).
- **Held-out family (`mfa_fatigue`):** Generated **only** on sealed seeds `101..130` (never on dev seeds `1..30`, enforced by automated test). Specification pinned in `docs/heldout-family-spec.md` and `docs/heldout-family-spec.sha256`: 3 to 9 denied push prompts in 15 to 45 minutes from one new IP, 1 approval, optional 30% second approval attempt from a different IP, 1 new authenticator on a new device, 1 new payee in 10 to 120 minutes, and 1 large transfer.
- **Zero label leakage:** Ground truth (`is_attack`, `attack_id`, `family`, `tactic`) lives in a separate structure never read by detectors or the Analyst. Automated leakage tests inspect every event input and every Meko write call (`memory_add`, `conversation_add_message`).
- **Delayed confirmation:** Analyst confirmations fire after a fixed lag (`25` events), receiving only observable `account_id` and observed entities (never labels or family names).

---

## 3. Four Arms (`src/rta/arms.py`)
1. **Arm A (shared Meko):** Shared `signals` datapack + shared `patterns` datapack (promoted Collective Memory + uploaded fraud playbooks + decision traces).
2. **Arm B (isolated Meko):** Four separate detector datapacks. Analyst writes 4 detector-scoped patterns per confirmed incident, each limited strictly to what that detector saw. No cross-agent sharing.
3. **Arm C (table only SQLite):** Exact-key `SQLiteEntityStore` on account, IP, device, phone, and payee IDs. No Meko.
4. **Arm D (hybrid):** `PostgresEntityStore` (`RTA_PG_DSN`) for exact ID joins + Meko for confirmed behavioral patterns, playbooks, promotion, decision traces, and artifact storage (using Arm A's behavioral pattern design plus SQL joins, with arm-isolated datapack `rta-{run_id}-d-patterns`). Locally and in CI this runs against a local PostgreSQL 16 container and is labeled **D (local Postgres stand-in)**. Meko Cloud AMP Postgres was verified reachable from the owner's Windows 11 machine (`PostgreSQL 18.2 on x86_64-pc-linux-gnu`, TLS `sslmode=require`, connect 376 ms); the Windows runner in `scripts/amp_arm_d/` exercises **the SQL entity-store half of Arm D only** (measuring AMP `PostgreSQL 18.2` connectivity, latency, query counts, and SQLite parity).

**Disclosed design asymmetries and sensitivity settings:**
- **Analyst `entities_used` asymmetry:** Upon delayed confirmation (25 events after an incident's last event), the Analyst passes the incident's observed `entities_used` (IP, device, phone, payee) to `EntityStore.mark_confirmed_entities` for SQL-backed Arms C and D, whereas Meko-only Arm A writes a narrative behavioral pattern without an exact-key SQL table. This is intentional because SQL stores exact infrastructure keys while Meko stores behavioral patterns.
- **`simulated_retrieval_miss_rate` flag:** An earlier build included a 40% deterministic hash drop on Arm A exact-ID hits to approximate noisy narrative exact-ID retrieval. It is now a named config parameter (`simulated_retrieval_miss_rate`). All headline results use `0.0` (pure Meko behavior); `0.40` is reported separately as a labeled sensitivity row (`A_gated`).

All four arms run the exact same rule-based detectors (`src/rta/agents.py`):
- Write short plain-English risk sentences only at local score >= 2.
- Read memory only on identity or money events (`device_enroll`, `password_reset`, `payee_add`, `transfer`, `mfa_approve`) at local score >= 1.
- Trace every `STEP_UP` and `BLOCK` turn (`conversation_add_message`); `ALLOW` decisions aren't traced.
- Search KB playbooks (`knowledgebase_search`) on every `BLOCK` decision.

---

## 4. Pre-Registration, Seeds, Thresholds, and Statistics
Pre-registered in [`docs/PREREG.md`](docs/PREREG.md) with SHA-256 recorded in [`docs/prereg-log.txt`](docs/prereg-log.txt):
- **Primary metric (exactly one):** Held-out family (`mfa_fatigue`) recall at the frozen false-alarm rate, replay lane, sealed seeds `101..130`.
- **False-alarm rate guardrail:** Calibrated on dev seeds so benign accounts incur **<= 1 benign step-up per 100 benign accounts per world**, then frozen (`step_up=3.8`, `block=4.6`). Measured dev FAR across seeds `1..10`: **0.00** on all four arms.
- **Hypotheses:**
  - **H1:** On `identifier_reuse` attacks, C matches or beats A.
  - **H2:** On `identifier_rotation` / `behavior_change` and held-out `mfa_fatigue`, A and D beat C with paired 95% CI strictly above 0.
- **Replay lane:** Frozen attack schedules replayed identically across all four arms (sequence equality verified by canonical SHA-256). Whole-seed bootstrap (2,000 resamples) computes 95% CIs over seeds, never over individual events.
- **Adaptive lane:** Each arm faces a live seeded bandit Attacker (`src/rta/attacker.py`) with isolated per-decision RNG streams. Tracks per-round catch trajectories, tactic divergence, rounds until attacker recovery (censored at 6, never dropped), and a 4x4 frozen cross-play matrix.
- **Freeze gate & amendment history:** An initial sealed run on `freeze-v1` had contaminated Arm D numbers due to Arm A and Arm D sharing `rta-{run_id}-patterns` (preserved at `results/sealed_run1_contaminated_D.md`). Following Amendment 1 in `docs/PREREG.md` (R1 arm-specific datapacks + fail-fast empty check, R3 `simulated_retrieval_miss_rate=0.0` headline, R5 opaque event IDs), `freeze-v2` was tagged and evaluated on sealed seeds `101..130` (`results/sealed_summary.md`); evaluation code is unchanged since `freeze-v2`. `scripts/run_sealed.py` refuses to execute unless the required freeze tag exists, the working tree is clean, and both `docs/PREREG.md` and `docs/heldout-family-spec.md` match their recorded hashes.

---

## 5. Meko Platform Findings Built Into the Design
- **ID-retrieval spike vs arena result:** An earlier owner pre-build spike (`results/spike_summary.md`) measured lower standalone exact-ID recall@5 in semantic search (0.596 locally, 0.45 on Cloud Free), which motivated placing exact identifier joins in SQL (`EntityStore`) for Arm D. In this arena, however, that spike barely limited Arm A's recall: once exact-ID weights are equalized (`meko_exact_id_boost=3.5`), Arm A reaches `0.980 [0.947, 1.000]` quiet-reuse recall and `0.925` overall recall on seeds `201..230`, matching hybrid Arm D (`0.928`). Reruns of seeds 206 and 227 vary because Meko's top-5 sometimes misses the reused ID, so `0.980` is one sample. Possible SQL benefits (determinism, auditability, quota cost, latency) were not measured head to head.
- **Write visibility (measured in early owner pre-build spike, `results/spike_summary.md`):** Search-based write polling misses 7% to 15% of local writes within 2s and 2/10 Cloud writes within 7.8s while consuming metered searches. Writes are confirmed via `memory_get_by_id` (19/19 first-call Cloud success, median 661 ms) or REST `GET /memories` (median 140 ms), and detection logic tolerates occasional missed searches.
- **Search score floor (documented / measured):** Meko drops results below `memory_search_min_score` (0.2), and near-identical sentences cluster tightly. Detectors combine similarity score with structural behavioral cues rather than thresholding on cosine score alone.
- **Quota safety:** `src/rta/budget.py` enforces a 70% lifetime stop line across all documented Free meters (https://docs.mekodata.ai/reference/mcp-server/#usage-quotas) plus a configurable total lifetime datapack cap (`configs/cloud_demo.json` uses `run_id: "cloud-v2"`, `cloud_lanes: ["parity"]`, `max_total_datapacks: 6`, now locked at `6/6`), checks the live Cloud datapack count via `GET /api/v1/datapacks` against `baseline_usage` before running, validates every Meko tool call against `configs/meko_tool_schemas.json`, runs a 1-event Cloud preflight before starting the replay, never retries `free_tier_limit_reached`, and provides `make cloud-dry-run`.
- **Reproducibility notes:** The `freeze-v2` sealed numbers reproduce only from the `freeze-v2` tag (`f8c73f6`), because N6 (`0cc961f`) added an RNG tie-break for same-minute timestamps in `src/rta/generator.py` (seed 101 world hash `d12cc1764deae21c` at `freeze-v2` vs `7196fe972e73ece8` at HEAD). Local Meko semantic search is also slightly non-deterministic (~4 action differences out of 3,125 decisions between identical runs on the same seed). Whole-seed bootstrap CIs reflect variance across the 30 seeds of one run; a rerun can move individual seeds by a few decisions.
- **Secondary pre-registered experiment (`freeze-v3`, Amendment 2):** After `freeze-v2` showed `D == A`, Amendment 2 pre-registered a separate `quiet_reuse` slice on fresh sealed seeds `201..230` (`scripts/run_quiet_reuse.py`, results in `results/quiet_reuse_summary.md`) along with stronger all-search miss sensitivity rows (`0.20` and `0.40` across all Arm A Meko searches, also evaluated post-hoc on seeds `101..130` in `results/sealed_summary.md`). The `1.000` vs `0.000` quiet-reuse split holds **only under the frozen weights** (Arm A's Meko exact-ID boost `+2.0` + local score `1` = `3.0 < 3.8` threshold vs SQL `5.5`); a reproducible post-hoc weight-sensitivity run (`results/quiet_reuse_weight_sensitivity.json`) shows that raising Arm A's exact-ID boost to `+3.5` yields `0.980 [0.947, 1.000]` quiet-reuse recall on local Meko. Reruns of seeds 206 and 227 vary because Meko's top-5 sometimes misses the reused ID, so `0.980` is one sample.

---

## 6. Measured Results Summary
- **Measured (local Meko `1.20261207.0` + local PostgreSQL 16):** Replay lane dev seeds `1..10`, clean sealed held-out seeds `101..130` on tag `freeze-v2` (`results/sealed_summary.md`; contaminated `freeze-v1` output preserved at `results/sealed_run1_contaminated_D.md`), secondary quiet-reuse seeds `201..230` on tag `freeze-v3` (`results/quiet_reuse_summary.md`), post-hoc sensitivity suites (`results/quiet_reuse_weight_sensitivity.json`, `results/sealed_miss_sensitivity.json`), adaptive lane seeds `11` and `101`, cross-play matrices, kill-checks 1 and 2, SQLite/Postgres `EntityStore` parity (both `psycopg` and `pg8000`), and automated pytest checks.
- **Measured (live Meko Cloud `cloud-v2` parity run, `results/cloud/`):** Seed 12 first 1,000 events on Arm A; Kill-Check 3 **PASS** with `7 / 1,566 = 0.45%` disagreement (all 7 local `BLOCK` vs Cloud `STEP_UP` on attack events, zero `ALLOW` flips), 212 live calls in 119 s wall (`memory_search` median 785 ms / p95 1,037 ms; `memory_add` median 397 ms / p95 590 ms; US-East client including network), lifetime usage `103` searches and `6/6` datapacks.
- **Measured (real Meko Cloud AMP Postgres, `PostgreSQL 18.2`, Windows 11 client, SQL entity-store half of Arm D only, `results/amp/amp_arm_d_results.json`):** 30 sealed seeds (`101..130`), `4,249` queries, insert median `119.7 ms` / p90 `167.3 ms`, select median `112.4 ms` / p90 `160.1 ms`, `541 s` wall, `0` SQLite parity mismatches, tables dropped cleanly.
