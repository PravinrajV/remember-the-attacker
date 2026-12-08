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
- Arm D runs locally and in CI as **D (local Postgres stand-in)**. Connectivity to the Meko Cloud AMP Postgres database remains unverified until tested from a host with raw TCP egress.
