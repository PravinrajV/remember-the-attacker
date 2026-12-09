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


def test_arm_a_then_d_on_shared_client_matches_d_alone() -> None:
    """R1 regression test: Arm D must not inherit Arm A's patterns datapack."""
    world = generate_world(seed=1, n_customers=100, target_events=600)

    # 1. D alone on a fresh client
    fresh_client = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
    res_d_alone = run_replay_world(
        world=world,
        arm="D",
        run_id="iso-check-s1",
        meko_factory=lambda _a: fresh_client,
        entity_store_factory=lambda _a: SQLiteEntityStore(":memory:"),
        upload_playbooks=False,
    )

    # 2. A then D on the SAME shared client and SAME run_id
    shared_client = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
    run_replay_world(
        world=world,
        arm="A",
        run_id="iso-check-s1",
        meko_factory=lambda _a: shared_client,
        entity_store_factory=lambda _a: None,
        upload_playbooks=False,
    )
    res_d_after_a = run_replay_world(
        world=world,
        arm="D",
        run_id="iso-check-s1",
        meko_factory=lambda _a: shared_client,
        entity_store_factory=lambda _a: SQLiteEntityStore(":memory:"),
        upload_playbooks=False,
    )

    # Every single decision, action, and pattern boost on D must be identical
    assert len(res_d_alone.decisions) == len(res_d_after_a.decisions)
    for d1, d2 in zip(res_d_alone.decisions, res_d_after_a.decisions, strict=True):
        assert d1.event_id == d2.event_id
        assert d1.action == d2.action
        assert d1.pattern_boost == d2.pattern_boost
        assert d1.composite_score == d2.composite_score

    # First incident in a fresh world must have 0.0 pattern_boost on D
    first_ids = set(world.ground_truth["incidents"][0]["event_ids"])
    first_pb = [d.pattern_boost for d in res_d_after_a.decisions if d.event_id in first_ids]
    assert max(first_pb) == 0.0


def test_non_empty_datapack_fails_fast_at_run_start() -> None:
    """R1 fail-fast check: reusing a populated datapack for the same arm+run_id must error."""
    from rta.meko_client import MekoClientError

    world = generate_world(seed=2, n_customers=80, target_events=400)
    shared = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
    run_replay_world(
        world=world,
        arm="A",
        run_id="dup-check",
        meko_factory=lambda _a: shared,
        entity_store_factory=lambda _a: None,
        upload_playbooks=False,
    )
    with pytest.raises(MekoClientError, match="not empty"):
        run_replay_world(
            world=world,
            arm="A",
            run_id="dup-check",
            meko_factory=lambda _a: shared,
            entity_store_factory=lambda _a: None,
            upload_playbooks=False,
        )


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
    import uuid  # noqa: PLC0415

    res = run_replay_world(
        world=world,
        arm="A",
        run_id=f"pytest-live-{uuid.uuid4().hex[:8]}",
        meko_factory=lambda _a: client,
        entity_store_factory=lambda _a: None,
        playbooks_dir=REPO_ROOT / "playbooks",
    )
    m = compute_seed_metrics(world, res)
    assert m.overall_recall > 0.5
    assert len(res.traced_decisions) >= 5


def test_all_search_miss_stress_and_quiet_reuse_generator() -> None:
    from rta.generator import QUIET_REUSE_FAMILY, generate_quiet_reuse_world

    # Use synthetic test seed 999 (never touching sealed quiet-reuse seeds 201..230)
    qr_world = generate_quiet_reuse_world(seed=999, n_customers=100, target_events=600)
    qr_incs = [inc for inc in qr_world.ground_truth["incidents"] if inc["family"] == QUIET_REUSE_FAMILY]
    assert len(qr_incs) == 5

    fake_a = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
    res_a = run_replay_world(
        world=qr_world,
        arm="A",
        run_id="qr-test-a",
        meko_factory=lambda _a: fake_a,
        entity_store_factory=lambda _a: None,
        upload_playbooks=False,
    )
    fake_d = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
    res_d = run_replay_world(
        world=qr_world,
        arm="D",
        run_id="qr-test-d",
        meko_factory=lambda _a: fake_d,
        entity_store_factory=lambda _a: SQLiteEntityStore(":memory:"),
        upload_playbooks=False,
    )
    a_caught = {d.event_id for d in res_a.decisions if d.action in {"STEP_UP", "BLOCK"}}
    d_caught = {d.event_id for d in res_d.decisions if d.action in {"STEP_UP", "BLOCK"}}
    qr_a = sum(1 for inc in qr_incs if any(eid in a_caught for eid in inc["event_ids"]))
    qr_d = sum(1 for inc in qr_incs if any(eid in d_caught for eid in inc["event_ids"]))
    assert qr_d > qr_a, f"Expected hybrid Arm D ({qr_d}) to beat Arm A ({qr_a}) on quiet_reuse"

    # Verify all-search miss stress actually reduces Arm A pattern/signal boost counts
    fake_a_40 = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
    res_a_40 = run_replay_world(
        world=qr_world,
        arm="A",
        run_id="qr-test-a40",
        meko_factory=lambda _a: fake_a_40,
        entity_store_factory=lambda _a: None,
        upload_playbooks=False,
        simulated_retrieval_miss_rate=0.40,
    )
    boosts_0 = sum(1 for d in res_a.decisions if d.pattern_boost > 0 or d.signal_boost > 0)
    boosts_40 = sum(1 for d in res_a_40.decisions if d.pattern_boost > 0 or d.signal_boost > 0)
    assert boosts_40 < boosts_0, f"0.40 all-search miss ({boosts_40}) must bite vs 0.0 ({boosts_0})"
