"""Tests for adaptive bandit attacker, cross-play policy, cloud dry-run, and killchecks."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.killchecks import run_killchecks

from rta.budget import BudgetGuard
from rta.cli import run_cloud_workflow, run_evaluation_suite
from rta.eval import (
    compute_tactic_divergence,
    make_entity_store_factory,
    run_adaptive_world,
)
from rta.meko_client import RecordingFakeMekoClient

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_adaptive_attacker_reads_change_tactics_and_crossplay_runs() -> None:
    def fake_factory(_arm: str) -> RecordingFakeMekoClient:
        return RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))

    store_factory = make_entity_store_factory("")

    res_on = run_adaptive_world(
        seed=11,
        arm="A",
        run_id="t-on",
        meko_factory=fake_factory,
        entity_store_factory=store_factory,
        n_customers=80,
        target_events=450,
        attacker_reads_enabled=True,
        upload_playbooks=False,
    )
    res_off = run_adaptive_world(
        seed=11,
        arm="A",
        run_id="t-off",
        meko_factory=fake_factory,
        entity_store_factory=store_factory,
        n_customers=80,
        target_events=450,
        attacker_reads_enabled=False,
        upload_playbooks=False,
    )
    assert res_on["tactic_sequence"] != res_off["tactic_sequence"]
    assert compute_tactic_divergence(res_on["tactic_sequence"], res_off["tactic_sequence"]) > 0.0

    # Frozen cross-play: replay policy learned against A against Arm C
    cp = run_adaptive_world(
        seed=11,
        arm="C",
        run_id="t-cp",
        meko_factory=fake_factory,
        entity_store_factory=store_factory,
        n_customers=80,
        target_events=450,
        frozen_policy=res_on["frozen_policy"],
        upload_playbooks=False,
    )
    assert 0.0 <= cp["defense_catch_rate"] <= 1.0


def test_cloud_dry_run_and_eval_suite_with_killchecks(tmp_path: Path) -> None:
    cloud_cfg = json.loads((REPO_ROOT / "configs" / "cloud_demo.json").read_text(encoding="utf-8"))
    cloud_cfg["results_dir"] = str(tmp_path / "cloud")
    cloud_cfg["n_customers"] = 80
    cloud_cfg["target_events"] = 450
    cloud_cfg["baseline_usage"]["datapack_create"] = 4
    cloud_cfg_path = tmp_path / "cloud.json"
    cloud_cfg_path.write_text(json.dumps(cloud_cfg), encoding="utf-8")

    dry = run_cloud_workflow(cloud_cfg_path, dry_run=True)
    assert dry["dry_run"] is True
    assert (tmp_path / "cloud" / "cloud_usage.md").is_file()
    assert dry["usage"]["totals"]["memory_search"] < 700

    eval_cfg = {
        "run_id": "unit-suite",
        "dev_seeds": [1, 2],
        "adaptive_seed": 1,
        "n_customers": 80,
        "target_events": 450,
        "confirmation_delay_events": 15,
        "bootstrap_resamples": 200,
        "arms": ["A", "B", "C", "D"],
        "playbooks_dir": str(REPO_ROOT / "playbooks"),
        "results_dir": str(tmp_path / "eval_out"),
    }
    eval_cfg_path = tmp_path / "eval.json"
    eval_cfg_path.write_text(json.dumps(eval_cfg), encoding="utf-8")

    run_evaluation_suite(eval_cfg_path, mode="fake", lane_label="dev")
    for fname in (
        "replay_primary.md",
        "replay_primary.json",
        "replay_secondary.md",
        "adaptive_trajectories.md",
        "crossplay_matrix.md",
        "decision_walkthroughs.md",
    ):
        assert (tmp_path / "eval_out" / fname).is_file()

    kc = run_killchecks(
        primary_json_path=tmp_path / "eval_out" / "replay_primary.json",
        output_md=tmp_path / "eval_out" / "kill_checks.md",
    )
    assert kc["overall_pass"] is True
    assert kc["parity_check"]["status"] == "PENDING_CLOUD_RUN"
