"""Generator determinism, counts, held-out isolation, and spec hash tests."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import numpy as np

from rta.generator import (
    FORBIDDEN_EVENT_KEYS,
    HELDOUT_FAMILY,
    _make_attacker_infra,
    _make_customers,
    build_attack_incident,
    generate_world,
    world_events_sha256,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_generator_byte_identical_across_runs_and_processes() -> None:
    w1 = generate_world(seed=7)
    w2 = generate_world(seed=7)
    h1 = world_events_sha256(w1.events)
    h2 = world_events_sha256(w2.events)
    assert h1 == h2

    # Verify byte-identical hash in an independent Python process
    code = (
        "from rta.generator import generate_world, world_events_sha256; "
        "print(world_events_sha256(generate_world(seed=7).events))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env={"PYTHONPATH": str(REPO_ROOT / "src")},
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == h1


def test_generator_world_counts_and_event_types() -> None:
    w = generate_world(seed=1, n_customers=300, target_events=2000)
    assert w.n_customers == 300
    assert 1850 <= len(w.events) <= 2150
    assert len(w.ground_truth["incidents"]) == 12
    assert len(w.ground_truth["benign_accounts"]) >= 280

    # Check agent-visible events contain zero ground-truth fields
    for ev in w.events:
        assert not (FORBIDDEN_EVENT_KEYS & set(ev.keys()))

    # Verify all 8 event types occur across a couple of seeds
    seen_types: set[str] = set()
    for s in (1, 2, 3):
        seen_types.update(e["event_type"] for e in generate_world(s).events)
    expected = {
        "login",
        "device_enroll",
        "password_reset",
        "payee_add",
        "transfer",
        "support_contact",
        "mfa_prompt",
        "mfa_approve",
    }
    assert expected.issubset(seen_types)


def test_zero_mfa_fatigue_on_dev_seeds_1_to_30() -> None:
    for seed in range(1, 31):
        w = generate_world(seed=seed, n_customers=300, target_events=2000)
        families = {inc["family"] for inc in w.ground_truth["incidents"]}
        assert HELDOUT_FAMILY not in families, f"mfa_fatigue leaked into dev seed {seed}"
        lookalikes = {
            meta.get("lookalike_type")
            for meta in w.ground_truth["events_by_id"].values()
            if meta.get("is_lookalike")
        }
        assert "phone_replacement" not in lookalikes


def test_mfa_fatigue_spec_on_sealed_seed() -> None:
    w = generate_world(seed=101, n_customers=300, target_events=2000)
    ev_by_id = {e["event_id"]: e for e in w.events}
    mfa_incs = [inc for inc in w.ground_truth["incidents"] if inc["family"] == HELDOUT_FAMILY]
    assert len(mfa_incs) == 5

    for inc in mfa_incs:
        evs = [ev_by_id[eid] for eid in inc["event_ids"]]
        prompts = [e for e in evs if e["event_type"] == "mfa_prompt" and e["mfa_denied"]]
        approves = [e for e in evs if e["event_type"] == "mfa_approve"]
        enrolls = [e for e in evs if e["event_type"] == "device_enroll"]
        payees = [e for e in evs if e["event_type"] == "payee_add"]
        transfers = [e for e in evs if e["event_type"] == "transfer"]

        assert 3 <= len(prompts) <= 9
        span = prompts[-1]["timestamp_min"] - prompts[0]["timestamp_min"]
        assert span <= 45
        assert len({p["ip_address"] for p in prompts}) == 1
        assert all(p["is_new_ip"] and not p["home_ip_match"] for p in prompts)
        assert len(approves) in (1, 2)
        assert len(enrolls) == 1 and enrolls[0]["new_authenticator"]
        assert len(payees) == 1 and 10 <= payees[0]["minutes_since_new_auth"] <= 120
        assert len(transfers) == 1 and transfers[0]["amount_usd"] >= 2600.0

    # Verify phone_replacement look-alike exists on sealed seed with home IP and no new payee
    pr_events = [
        ev_by_id[eid]
        for eid, meta in w.ground_truth["events_by_id"].items()
        if meta.get("lookalike_type") == "phone_replacement"
    ]
    assert len(pr_events) >= 3
    assert all(e["home_ip_match"] and not e["is_new_payee"] for e in pr_events)


def test_heldout_spec_sha256_matches_pinned_hash() -> None:
    spec_file = REPO_ROOT / "docs" / "heldout-family-spec.md"
    hash_file = REPO_ROOT / "docs" / "heldout-family-spec.sha256"
    assert spec_file.is_file()
    assert hash_file.is_file()
    raw = spec_file.read_bytes()
    assert len(raw) == 938
    actual = hashlib.sha256(raw).hexdigest()
    expected = hash_file.read_text(encoding="utf-8").strip().split()[0]
    assert actual == expected == "d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80"


def test_mfa_fatigue_always_uses_fresh_random_ip_and_device() -> None:
    rng = np.random.default_rng(101)
    customers = _make_customers(rng, 5)
    infra = _make_attacker_infra(rng)
    events, _gt = build_attack_incident(
        rng=rng,
        seed=101,
        customer=customers[0],
        infra=infra,
        round_idx=1,
        slot_idx=1,
        family=HELDOUT_FAMILY,
        tactic="identifier_reuse",
        start_min=1600,
        id_prefix="ev_test_mfa",
    )
    assert all(e["ip_address"] != infra.shared_ip for e in events)
    assert all(e["device_id"] != infra.shared_device for e in events)
