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

