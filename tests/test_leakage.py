"""Leakage tests verifying ground-truth labels never reach agents or Meko write payloads."""

from __future__ import annotations

import json

from rta.budget import BudgetGuard
from rta.entity_store import SQLiteEntityStore
from rta.eval import run_adaptive_world, run_replay_world
from rta.generator import (
    DEV_ATTACK_FAMILIES,
    FORBIDDEN_EVENT_KEYS,
    HELDOUT_FAMILY,
    generate_world,
)
from rta.meko_client import RecordingFakeMekoClient

WRITE_TOOLS = {"memory_add", "conversation_add_message", "memory_update"}


def test_no_ground_truth_leakage_into_agents_or_meko_writes() -> None:
    world = generate_world(seed=101, n_customers=100, target_events=600)
    forbidden_strings = (
        list(DEV_ATTACK_FAMILIES)
        + [HELDOUT_FAMILY]
        + [inc["attack_id"] for inc in world.ground_truth["incidents"]]
        + ["ev_atk", "ev_la", "ev_bg", "atk_", "lookalike"]
    )

    for ev in world.events:
        assert not (FORBIDDEN_EVENT_KEYS & set(ev.keys()))
        raw_ev = json.dumps(ev).lower()
        for token in forbidden_strings:
            assert token.lower() not in raw_ev

    for arm in ("A", "B", "D"):
        fake_client = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
        run_replay_world(
            world=world,
            arm=arm,
            run_id=f"leak-{arm}",
            meko_factory=lambda _a, c=fake_client: c,
            entity_store_factory=lambda a: SQLiteEntityStore(":memory:") if a == "D" else None,
            upload_playbooks=False,
        )
        write_calls = [c for c in fake_client.calls if c["tool"] in WRITE_TOOLS]
        assert len(write_calls) > 0
        for call in write_calls:
            payload = json.dumps(call["arguments"]).lower()
            for key in FORBIDDEN_EVENT_KEYS:
                assert f'"{key}"' not in payload, f"Key {key} leaked in {call['tool']}"
            for token in forbidden_strings:
                assert token.lower() not in payload, (
                    f"Ground-truth token {token!r} leaked into {call['tool']} on arm {arm}"
                )


def test_no_ground_truth_leakage_in_adaptive_lane() -> None:
    forbidden_strings = (
        list(DEV_ATTACK_FAMILIES)
        + [HELDOUT_FAMILY]
        + ["ev_atk", "ev_la", "ev_bg", "atk_", "lookalike", "_900", "tmp_"]
    )
    fake_client = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
    run_adaptive_world(
        seed=11,
        arm="A",
        run_id="leak-adp",
        meko_factory=lambda _a: fake_client,
        entity_store_factory=lambda _a: None,
        n_customers=80,
        target_events=450,
    )
    # Exclude attacker's own tactic outcome datapack when checking defense writes
    defense_writes = [
        c
        for c in fake_client.calls
        if c["tool"] in WRITE_TOOLS and c["arguments"].get("agent_id") != "rta_attacker"
    ]
    assert len(defense_writes) > 0
    for call in defense_writes:
        payload = json.dumps(call["arguments"]).lower()
        for key in FORBIDDEN_EVENT_KEYS:
            assert f'"{key}"' not in payload, f"Key {key} leaked in adaptive {call['tool']}"
        for token in forbidden_strings:
            assert token.lower() not in payload, (
                f"Ground-truth/prefix token {token!r} leaked into adaptive {call['tool']}"
            )
