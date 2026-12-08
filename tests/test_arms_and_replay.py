"""End-to-end arm execution, paired replay hashing, datapack reuse, and tracing tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from rta.budget import BudgetGuard
from rta.entity_store import PostgresEntityStore, SQLiteEntityStore
from rta.eval import compute_seed_metrics, run_replay_world
from rta.generator import generate_world, world_events_sha256
from rta.meko_client import HttpMekoClient, RecordingFakeMekoClient

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_all_four_arms_end_to_end_and_paired_sequence_hash() -> None:
    world = generate_world(seed=3, n_customers=100, target_events=600)
    expected_hash = world_events_sha256(world.events)
    pg_dsn = os.environ.get("RTA_PG_DSN", "").strip()

    clients: dict[str, RecordingFakeMekoClient] = {}
    hashes: dict[str, str] = {}

    for arm in ("A", "B", "C", "D"):
        fake = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
        clients[arm] = fake
        res = run_replay_world(
            world=world,
            arm=arm,
            run_id=f"e2e-{arm}",
            meko_factory=lambda _a, c=fake: c,
            entity_store_factory=lambda a: (
                PostgresEntityStore(pg_dsn, table_prefix="rta_test_arm_d")
                if (a == "D" and pg_dsn)
                else (SQLiteEntityStore(":memory:") if a in {"C", "D"} else None)
            ),
            playbooks_dir=REPO_ROOT / "playbooks",
        )
        m = compute_seed_metrics(world, res)
        hashes[arm] = m.events_sha256
        assert m.events_sha256 == expected_hash
        assert m.benign_stepups_per_100 <= 1.0

        # ALLOW decisions must never be traced
        for rec in res.decisions:
            if rec.action == "ALLOW":
                assert not rec.traced

    assert len(set(hashes.values())) == 1
    assert len(clients["A"].get_conversation_turns()) >= 10

    # Arm B must create 4 isolated detector datapacks
    b_dp_creates = [c for c in clients["B"].calls if c["tool"] == "datapack_create"]
    assert len(b_dp_creates) == 4


def test_datapack_reuse_by_name_never_duplicates() -> None:
    fake = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
    dp1 = fake.ensure_datapack("rta-reuse-signals")
    dp2 = fake.ensure_datapack("rta-reuse-signals")
    assert dp1 == dp2
    creates = [c for c in fake.calls if c["tool"] == "datapack_create"]
    assert len(creates) == 1


def test_live_local_meko_arm_a_smoke() -> None:
    token = os.environ.get("MEKO_LOCAL_TOKEN", "").strip()
    url = os.environ.get("MEKO_LOCAL_URL", "http://127.0.0.1:7777/mcp").strip()
    if not token:
        pytest.skip("MEKO_LOCAL_TOKEN not set; skipping live local Meko integration test")

    world = generate_world(seed=4, n_customers=80, target_events=450)
    client = HttpMekoClient(
        mcp_url=url,
        rest_url=url.replace("/mcp", "/api/v1"),
        token=token,
        budget=BudgetGuard(enforced=False),
    )
    res = run_replay_world(
        world=world,
        arm="A",
        run_id="pytest-live",
        meko_factory=lambda _a: client,
        entity_store_factory=lambda _a: None,
        playbooks_dir=REPO_ROOT / "playbooks",
    )
    m = compute_seed_metrics(world, res)
    assert m.overall_recall > 0.5
    assert len(res.traced_decisions) >= 5
