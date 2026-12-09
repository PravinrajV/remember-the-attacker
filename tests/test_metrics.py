"""Unit tests for metrics, bootstrap CIs, censored recovery, and parity math on hand-built cases."""

from __future__ import annotations

from rta.agents import DecisionRecord
from rta.arms import ArmRunResult
from rta.attacker import AdaptiveAttacker
from rta.eval import (
    bootstrap_ci,
    compare_parity_decisions,
    compute_seed_metrics,
    paired_bootstrap_diff,
)
from rta.generator import GeneratedWorld


def test_metrics_on_hand_built_world() -> None:
    events = [
        {"event_id": "e1", "timestamp_min": 100, "account_id": "acct_atk1"},
        {"event_id": "e2", "timestamp_min": 130, "account_id": "acct_atk1"},
        {"event_id": "e3", "timestamp_min": 200, "account_id": "acct_atk2"},
        {"event_id": "e4", "timestamp_min": 240, "account_id": "acct_atk2"},
        {"event_id": "e5", "timestamp_min": 300, "account_id": "acct_ben1"},
    ]
    gt = {
        "incidents": [
            {
                "attack_id": "atk_1",
                "account_id": "acct_atk1",
                "family": "sim_swap",
                "tactic": "identifier_reuse",
                "event_ids": ["e1", "e2"],
                "transfer_event_id": "e2",
                "entities_used": [],
            },
            {
                "attack_id": "atk_2",
                "account_id": "acct_atk2",
                "family": "mfa_fatigue",
                "tactic": "identifier_rotation",
                "event_ids": ["e3", "e4"],
                "transfer_event_id": "e4",
                "entities_used": [],
            },
        ],
        "benign_accounts": [f"acct_ben{i}" for i in range(1, 101)],
    }
    world = GeneratedWorld(seed=999, n_customers=102, events=events, ground_truth=gt)
    decisions = [
        DecisionRecord("e1", "acct_atk1", "device_enroll", 100, 0, "device", 2, 0.0, 0.0, 2.2, 4.2, "STEP_UP", [], traced=True),
        DecisionRecord("e4", "acct_atk2", "transfer", 240, 1, "transaction", 2, 0.0, 0.0, 0.0, 2.0, "ALLOW", []),
        DecisionRecord("e5", "acct_ben1", "transfer", 300, 1, "transaction", 2, 0.0, 0.0, 2.0, 4.0, "STEP_UP", [], traced=True),
    ]
    run_res = ArmRunResult("A", "A (shared Meko)", 999, decisions, [decisions[0], decisions[2]], 1, 0)

    # Suppose solo detector caught nothing -> atk_1 is a cross-agent-only catch
    m = compute_seed_metrics(world, run_res, single_detector_caught_ids=set())
    assert m.overall_recall == 0.5
    assert m.reuse_recall == 1.0
    assert m.rotation_recall == 0.0
    assert m.heldout_recall == 0.0
    assert m.benign_stepups_per_100 == 1.0
    assert m.mean_lead_time_min == 30.0
    assert m.cross_agent_only_catches == 1
    assert m.traced_decisions == 2


def test_bootstrap_ci_and_paired_diff() -> None:
    const = bootstrap_ci([0.8, 0.8, 0.8, 0.8], n_resamples=2000)
    assert const["mean"] == 0.8
    assert const["ci_low"] == 0.8
    assert const["ci_high"] == 0.8

    diff = paired_bootstrap_diff([0.9, 0.8, 1.0, 0.9], [0.2, 0.2, 0.3, 0.1], n_resamples=2000)
    assert diff["mean"] > 0.65
    assert diff["ci_low"] > 0.5


def test_attacker_recovery_censored_and_uncensored() -> None:
    atk_censored = AdaptiveAttacker(seed=1)
    for r in range(6):
        atk_censored.record_outcome(r, 0, "identifier_reuse", caught=True)
        atk_censored.record_outcome(r, 1, "identifier_rotation", caught=True)
    rec = atk_censored.rounds_to_recovery(max_rounds=6)
    assert rec["censored"] is True
    assert rec["recovered"] is False
    assert rec["rounds"] == 6

    atk_rec = AdaptiveAttacker(seed=2)
    atk_rec.record_outcome(0, 0, "identifier_reuse", caught=True)
    atk_rec.record_outcome(2, 0, "identifier_rotation", caught=False)
    rec2 = atk_rec.rounds_to_recovery(max_rounds=6)
    assert rec2["censored"] is False
    assert rec2["recovered"] is True
    assert rec2["rounds"] == 2


def test_parity_disagreement_calculation() -> None:
    d_a = [
        DecisionRecord("e1", "a1", "transfer", 1, 0, "transaction", 2, 0, 0, 0, 2.0, "ALLOW", []),
        DecisionRecord("e2", "a2", "transfer", 2, 0, "transaction", 2, 0, 0, 2.2, 4.2, "STEP_UP", []),
    ]
    d_b = [
        DecisionRecord("e1", "a1", "transfer", 1, 0, "transaction", 2, 0, 0, 0, 2.0, "ALLOW", []),
        DecisionRecord("e2", "a2", "transfer", 2, 0, "transaction", 2, 0, 0, 0, 2.0, "ALLOW", []),
    ]
    res = compare_parity_decisions(d_a, d_b)
    assert res["compared"] == 2
    assert res["disagreements"] == 1
    assert res["disagreement_rate"] == 0.5
