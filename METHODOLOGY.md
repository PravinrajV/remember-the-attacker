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
4. **Arm D (hybrid):** `PostgresEntityStore` (`RTA_PG_DSN`) for exact ID joins + Meko for confirmed behavioral patterns, playbooks, promotion, decision traces, and artifact storage. Locally and in CI this runs against a local PostgreSQL 16 container and is labeled **D (local Postgres stand-in)**. Meko Cloud AMP Postgres was verified reachable from the owner's Windows 11 machine (`PostgreSQL 18.2 on x86_64-pc-linux-gnu`, TLS `sslmode=require`, connect 376 ms); the full Arm D AMP run is packaged in `scripts/amp_arm_d/`.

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
- **Freeze gate:** `scripts/run_sealed.py` refuses to execute sealed seeds `101..130` unless git tag `freeze-v1` exists, the working tree is clean, and both `docs/PREREG.md` and `docs/heldout-family-spec.md` match their recorded hashes.

---

## 5. Meko Platform Findings Built Into the Design
- **ID-retrieval finding (measured in owner pre-build spike):** Exact account-id recall@5 was 0.596 locally (overall 0.806, CI 0.781 to 0.832) and 0.45 on Cloud Free (20 events, CI 0.26 to 0.66). Exact identifier joins therefore live in SQL (`EntityStore`), while behavioral sequences live in Meko memory.
- **Write visibility (measured in owner pre-build spike):** Search-based write polling misses 7% to 15% of local writes within 2s and 2/10 Cloud writes within 7.8s while consuming metered searches. Writes are confirmed via `memory_get_by_id` (19/19 first-call Cloud success, median 661 ms) or REST `GET /memories` (median 140 ms), and detection logic tolerates occasional missed searches.
- **Search score floor (documented / measured):** Meko drops results below `memory_search_min_score` (0.2), and near-identical sentences cluster tightly. Detectors combine similarity score with structural behavioral cues rather than thresholding on cosine score alone.
- **Quota safety:** `src/rta/budget.py` enforces a 70% lifetime stop line across all documented Free meters (https://docs.mekodata.ai/reference/mcp-server/#usage-quotas), never retries `free_tier_limit_reached`, and provides `make cloud-dry-run`.

---

## 6. Measured vs Unverified Summary
- **Measured (local Meko `1.20261207.0` + local PostgreSQL 16):** Replay lane dev seeds `1..10`, sealed held-out seeds `101..130` on tag `freeze-v1` (`results/sealed_summary.md`), adaptive lane seeds `11` and `101`, cross-play matrices, kill-checks 1 and 2, SQLite/Postgres `EntityStore` parity (both `psycopg` and `pg8000`), and automated pytest checks.
- **Measured on owner Windows 11 host (AMP connectivity probe):** Meko Cloud AMP Postgres (`PostgreSQL 18.2 on x86_64-pc-linux-gnu`, `sslmode=require` 376 ms connect, `verify-full` fails without Meko CA bundle, insert median 143 ms / p90 174 ms, indexed lookup median 120 ms / p90 161 ms over 200 lookups).
- **Pending owner execution:** Meko Cloud live demo and 1,000-event parity slice (`make cloud-demo`, kill-check 3) and Arm D AMP sealed run (`scripts/amp_arm_d/run.ps1`).
