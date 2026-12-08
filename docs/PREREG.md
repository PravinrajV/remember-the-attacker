# Pre-Registered Evaluation Protocol (Remember the Attacker)

Date: December 8, 2026
Entrant: Pravinraj Vincent
Challenge: YugabyteDB ContextCon, Challenge 03

## 1. Primary Metric (Exactly One)
- **Held-out family (`mfa_fatigue`) recall at the frozen false-alarm rate**, measured on the **replay lane** across **sealed seeds 101 to 130**.
- False-alarm rate guardrail: calibrated per arm on development seeds so benign accounts incur **no more than 1 benign step-up per 100 benign accounts per world**, then frozen together with detector thresholds and attacker state before any sealed run.

## 2. Pre-Registered Hypotheses
- **H1 (Exact-key reuse favors SQL tables):** On `identifier_reuse` attacks, Arm C (SQLite table only) matches or beats Arm A (shared Meko).
- **H2 (Behavioral memory generalizes across rotation and unseen families):** On `identifier_rotation` / `behavior_change` attacks and on the held-out `mfa_fatigue` family, Arm A (shared Meko) and Arm D (hybrid Postgres + Meko) beat Arm C (table only), with the paired whole-seed bootstrap 95% confidence interval for `(A - C)` and `(D - C)` strictly above 0.
- If H2 fails on sealed seeds 101 to 130, report the failure plainly. Never tune thresholds, detector rules, or generator code after sealing.

## 3. Secondary Metrics
- Detection lead time (minutes before the incident's final transfer event).
- Attacks caught only through cross-agent memory (caught by Arm A or Arm D when each of the 4 detectors replayed individually missed it).
- Rounds until attacker recovery in the adaptive lane (censored at 6 when the attacker never recovers; censored runs are never dropped).
- Adaptive lane per-round trajectories, tactic divergence between arms, and frozen cross-play matrix.

## 4. Seed Splits and Freeze Discipline
- **Development seeds 1 to 30**: rule development, threshold calibration, kill-checks. `mfa_fatigue` is never generated on seeds 1 to 30.
- **Dress rehearsal seeds 21 to 30**: end-to-end pipeline verification prior to sealing.
- **Sealed seeds 101 to 130**: executed once after creating git tag `freeze-v1` on a clean working tree. `scripts/run_sealed.py` refuses to execute unless `freeze-v1` exists, the working tree is clean, `docs/PREREG.md` matches `docs/prereg-log.txt`, and `docs/heldout-family-spec.md` matches `docs/heldout-family-spec.sha256`.

## 5. Statistical Method
- Paired by seed on identical frozen replay event streams (verified by canonical SHA-256 hash).
- Bootstrap confidence intervals resample **whole seeds only** (2,000 resamples, 95% percentile CI).

## 6. Kill-Checks
1. Dev transfer check: paired 95% CI of `(A - C)` and `(D - C)` on rotated-ID attacks must lie strictly above 0.
2. Attacker-reads check: disabling the attacker's Meko memory reads must change its tactic sequence.
3. Local vs Cloud decision parity: event-by-event disagreement rate on the 1,000-event parity slice must be <= 10% (proposed tolerance; verified during owner's Cloud run).

## 7. Honest Limits
- All events and attacks are synthetic and author-written; results demonstrate the memory mechanism and are not an industry benchmark.
- Arm D runs locally and in CI as **D (local Postgres stand-in)**. Connectivity to the Meko Cloud AMP Postgres database (`PostgreSQL 18.2`) is tested separately by `scripts/amp_arm_d/`, which exercises the SQL entity-store half of Arm D only.

## 8. Amendment 1 (December 8, 2026) - Post-Review Contamination Fix (`freeze-v2`)

Independent review of the `freeze-v1` sealed run identified four integrity defects that required a pre-registered code fix and clean sealed rerun on `freeze-v2`:

1. **Cross-arm datapack contamination (R1/R2):** In `freeze-v1`, Arm A and Arm D both wrote to and read from the same Meko datapack (`rta-{run_id}-patterns`). Because `run_replay_world` shared one `run_id` across arms and executed Arm A before Arm D, Arm D inherited Arm A's confirmed attack patterns (including future patterns from later rounds) before scoring event 0, producing contaminated `1.000` Arm D recall. The `freeze-v1` output is retained for audit transparency at `results/sealed_run1_contaminated_D.md`. Fix: every arm now uses arm-specific datapack names (`rta-{run_id}-a-signals`, `rta-{run_id}-a-patterns`, `rta-{run_id}-d-patterns`, `rta-{run_id}-b-iso-{det}`), `MekoClient.assert_datapack_empty` fails fast at run start if any datapack is non-empty, and a regression test asserts that running Arm A then Arm D on a shared client produces bit-for-bit identical decisions to running Arm D alone.
2. **Named `simulated_retrieval_miss_rate` sensitivity flag (R3):** `freeze-v1` contained an undisclosed 40% deterministic hash drop on Arm A exact-ID hits (originally added to approximate noisy narrative retrieval on raw IDs). Fix: promoted to an explicit config flag `simulated_retrieval_miss_rate`. Headline results for Arms A, B, C, and D use `simulated_retrieval_miss_rate=0.0` (pure Meko behavior, zero artificial drop). Arm A with `simulated_retrieval_miss_rate=0.40` is reported separately as a labeled sensitivity row (`A_gated`).
3. **Opaque event IDs (R5):** Generator event IDs previously used `ev_atk_`, `ev_la_`, and `ev_bg_` prefixes that encoded event classes in the ID string. Fix: all event IDs are now opaque sequential IDs (`ev_{seed}_{seq:05d}`) assigned after chronological sorting, and `tests/test_leakage.py` checks both event records and all Meko write/trace payloads for label-bearing tokens.
4. **Unchanged frozen artifacts:** `docs/heldout-family-spec.md` (`sha256: d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`), detector scoring rules (`src/rta/agents.py`), arm thresholds (`DEFAULT_THRESHOLDS = 3.8 / 4.6`), and the sealed seed split (`101..130`) are unchanged. Sealed seeds `101..130` are run once on `freeze-v2` after this amendment and reported plainly regardless of whether H1 or H2 pass or fail.

## 9. Amendment 2 (December 8, 2026) - Secondary Quiet-Reuse Experiment & All-Search Miss Stress (`freeze-v3`)

### Motivation (Full Disclosure)
After `freeze-v2` eliminated cross-arm datapack contamination, Arm D and Arm A tied exactly on all recall slices (`0.933` overall, `0.733` reuse, `1.000` rotation and `mfa_fatigue`). Channel decomposition showed that Meko behavioral pattern memory carried every caught attack in both arms, so Arm D's SQL entity store added zero recall on the main `freeze-v2` arena. The `freeze-v2` sealed results (`seeds 101..130`) remain unchanged as the headline result.

This amendment pre-registers a **separate secondary experiment** designed *after* observing `D == A` on `freeze-v2`, to test whether exact-key SQL joins provide a measurable recall advantage when an attacker reuses a confirmed-bad identifier **without** emitting a multi-stage behavioral pattern ("quiet reuse").

### 1. Quiet-Reuse Slice Specification (`src/rta/generator.py:generate_quiet_reuse_world`)
- **Fresh sealed seed split:** `seeds 201..230` (`n=30`), disjoint from dev (`1..30`) and `freeze-v2` sealed (`101..130`), untouched before tagging `freeze-v3`.
- **World schedule (6 rounds x 2 attacks = 12 attacks per world):**
  - **Round 0:** Two standard dev-family attacks (slot 0: `identifier_reuse`, slot 1: `identifier_rotation`) establishing confirmed-bad infrastructure (`ip`, `device`, `phone`, `payee`) and confirmed multi-stage behavioral patterns after the unchanged 25-event confirmation lag.
  - **Rounds 1..5, slot 0 (5 attacks/world, `quiet_reuse`):** Single low-noise `transfer` event (`amount_usd` in `[$850, $1550]`, `is_new_payee=True`, `home_ip_match=False`, `is_new_ip=False`, `is_new_device=False`) reusing confirmed-bad infrastructure from Round 0 (`ip_address` and `payee_id`) on a victim account with no multi-stage support/SIM/password/MFA chain (local score `1`; multi-stage pattern gate does not fire).
  - **Rounds 1..5, slot 1 (5 attacks/world, rotated):** Standard `DEV_ATTACK_FAMILIES` attacks under `identifier_rotation` / `behavior_change` with fresh random identifiers.
- **Unchanged frozen components:** Detector scoring rules (`src/rta/agents.py`), arm thresholds (`DEFAULT_THRESHOLDS = 3.8 / 4.6`), benign look-alikes, and delayed confirmation lag (`25` events) are unchanged.

### 2. Pre-Registered Secondary Hypotheses (`seeds 201..230`, whole-seed bootstrap 95% CI, 2,000 resamples)
- **H3a (Quiet-Reuse Exact-Key Advantage):** On `quiet_reuse` attacks, SQL-backed Arms **C** and **D** beat Meko-only Arm **A** (`C - A > 0` and `D - A > 0`, 95% CI strictly above 0), while maintaining `<= 1.0` benign step-up / 100 benign accounts.
- **H3b (Hybrid Advantage on Mixed Stream):** Across all 12 attacks (`quiet_reuse` + rotated), hybrid Arm **D** beats **both** Arm **A** (`D - A > 0`, via SQL exact-key catches on quiet reuse) and Arm **C** (`D - C > 0`, via Meko behavioral memory on rotated attacks), with both 95% CIs strictly above 0.
- Whatever the `freeze-v3` run on `seeds 201..230` shows will be reported plainly as a secondary experiment.

### 3. Stronger All-Search Retrieval-Miss Sensitivity Stress (N5)
Because the `freeze-v2` 0.40 exact-ID-only gate fired on only ~0.2% of decisions, `simulated_retrieval_miss_rate` now drops **all** Arm A Meko search results (both `signals` and `patterns` channels) at the configured rate. Headline Arm A remains `0.0`; labeled sensitivity rows are reported at `0.20` (`A_miss_020`) and `0.40` (`A_miss_040`).


