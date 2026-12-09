"""Command-line entrypoints for replay, adaptive, Cloud dry-run, and Cloud demo runs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from rta.budget import BudgetExceededError, BudgetGuard
from rta.config import load_runtime_config, require_cloud_ready
from rta.eval import (
    bootstrap_ci,
    compute_seed_metrics,
    compute_single_detector_union,
    compute_tactic_divergence,
    make_entity_store_factory,
    paired_bootstrap_diff,
    render_walkthroughs_markdown,
    run_adaptive_world,
    run_replay_world,
    write_scrubbed_json,
    write_scrubbed_text,
)
from rta.generator import generate_world
from rta.meko_client import HttpMekoClient, MekoClient, RecordingFakeMekoClient


def _build_meko_factory(
    mode: str,
    budget: BudgetGuard,
    dry_run: bool = False,
) -> Any:
    if mode == "fake":
        def fake_factory(_arm: str) -> MekoClient:
            return RecordingFakeMekoClient(budget=budget)

        return fake_factory

    cfg = load_runtime_config(mode=mode)
    if dry_run:
        budget.dry_run = True

    shared_client = HttpMekoClient(
        mcp_url=cfg.meko_mcp_url,
        rest_url=cfg.meko_rest_url,
        token=cfg.meko_token,
        budget=budget,
    )

    def http_factory(_arm: str) -> MekoClient:
        return shared_client

    return http_factory


def run_cloud_workflow(
    config_path: Path,
    dry_run: bool,
    cloud_lanes_override: list[str] | None = None,
    run_id_override: str | None = None,
    max_total_datapacks_override: int | None = None,
) -> dict[str, Any]:
    """Run Cloud dry-run (no network calls) or live Cloud demo (requires RTA_ALLOW_CLOUD=1).

    Default Cloud mode is parity-only (`cloud_lanes: ["parity"]`) with `run_id` and
    `max_total_datapacks` configurable per run. Before a live run:
    1. Prints dry-run projection and enforces memory_search <= 250 and total datapacks <= cap.
    2. Verifies live GET /api/v1/datapacks count matches baseline datapack_create (aborts on mismatch).
    3. Sends one throwaway conversation_add_message preflight turn (aborts replay on any error).
    """
    cfg_json = json.loads(config_path.read_text(encoding="utf-8"))
    budget_file = Path(cfg_json.get("budget_file", "results/meko_usage.json"))
    baseline = dict(cfg_json.get("baseline_usage", {}))
    stop_ratio = float(cfg_json.get("stop_ratio", 0.70))
    results_dir = Path(cfg_json.get("results_dir", "results"))
    playbooks_dir = Path(cfg_json.get("playbooks_dir", "playbooks"))
    cloud_lanes = (
        list(cloud_lanes_override)
        if cloud_lanes_override is not None
        else [str(x) for x in cfg_json.get("cloud_lanes", ["parity"])]
    )
    run_id = run_id_override if run_id_override is not None else str(cfg_json.get("run_id", "cloud-v2"))
    max_total_datapacks = (
        int(max_total_datapacks_override)
        if max_total_datapacks_override is not None
        else int(cfg_json.get("max_total_datapacks", 6))
    )
    valid_lanes = {"adaptive", "parity"}
    if not cloud_lanes or any(lane not in valid_lanes for lane in cloud_lanes):
        raise ValueError(f"Invalid cloud_lanes {cloud_lanes!r}; expected subset of ['adaptive', 'parity'].")

    baseline_dp = int(cfg_json.get("baseline_usage", {}).get("datapack_create", 0))
    if baseline_dp >= max_total_datapacks:
        raise BudgetExceededError(
            f"Refusing Cloud run: account baseline already has {baseline_dp} datapacks, "
            f"reaching max_total_datapacks ({max_total_datapacks}). No further Cloud datapacks may be created."
        )

    runtime = load_runtime_config(mode="cloud")
    if not dry_run:
        # Always run and print the dry-run budget projection BEFORE sending any live Cloud call.
        projection = run_cloud_workflow(
            config_path,
            dry_run=True,
            cloud_lanes_override=cloud_lanes,
            run_id_override=run_id,
            max_total_datapacks_override=max_total_datapacks,
        )
        proj_totals = projection["usage"]["totals"]
        print(projection["usage_markdown"])
        if proj_totals.get("memory_search", 0) > 250:
            raise RuntimeError(
                f"Projected memory_search total ({proj_totals['memory_search']}) exceeds 250."
            )
        if proj_totals.get("datapack_create", 0) > max_total_datapacks:
            raise BudgetExceededError(
                f"Refusing Cloud run: projected total datapacks "
                f"({proj_totals['datapack_create']}) exceeds max_total_datapacks "
                f"({max_total_datapacks}). Meko Free counts every datapack ever created; "
                "use parity-only mode (cloud_lanes=['parity'])."
            )
        require_cloud_ready(runtime, budget_file)

    guard = BudgetGuard(
        baseline=baseline,
        stop_ratio=stop_ratio,
        dry_run=dry_run,
        counter_path=None if dry_run else budget_file,
        enforced=True,
    )
    # Use RecordingFakeMekoClient for dry_run so schema validation, preflight, kb_search,
    # conversation_turn, and conversation_create are exercised with zero network calls.
    if dry_run:
        fake_dry_client = RecordingFakeMekoClient(budget=guard)

        def meko_factory(_arm: str) -> MekoClient:
            return fake_dry_client
    else:
        meko_factory = _build_meko_factory("cloud", guard, dry_run=False)
    store_factory = make_entity_store_factory(runtime.pg_dsn)

    preflight_client = meko_factory("A")
    assert preflight_client is not None
    if not dry_run:
        # F3: Verify live datapack count matches baseline before creating any new datapacks.
        live_dps = preflight_client.list_datapacks_rest()
        live_dp_count = len(live_dps)
        expected_dp_baseline = int(guard.baseline.get("datapack_create", 0))
        print(
            f"Live Cloud datapack count: {live_dp_count} "
            f"(baseline expects {expected_dp_baseline}, cap {max_total_datapacks})"
        )
        if live_dp_count != expected_dp_baseline:
            raise RuntimeError(
                f"Refusing Cloud run: live datapack count ({live_dp_count}) disagrees with "
                f"baseline datapack_create ({expected_dp_baseline}). Update baseline_usage "
                "or investigate before spending lifetime datapack quota."
            )
    # F2: One-event Cloud preflight runs BEFORE creating replay datapacks or starting replay.
    preflight_client.run_preflight_turn()

    adaptive_seed = int(cfg_json.get("adaptive_seed", 11))
    parity_seed = int(cfg_json.get("parity_seed", 12))
    parity_events = int(cfg_json.get("parity_events", 1000))

    adaptive_res = None
    if "adaptive" in cloud_lanes:
        # Separate run IDs prevent adaptive seed 11 memories from contaminating seed 12 parity replay.
        adaptive_res = run_adaptive_world(
            seed=adaptive_seed,
            arm="A",
            run_id=f"{run_id}-adp",
            meko_factory=meko_factory,
            entity_store_factory=store_factory,
            playbooks_dir=playbooks_dir,
            n_customers=int(cfg_json.get("n_customers", 300)),
            target_events=int(cfg_json.get("target_events", 2000)),
        )

    parity_res = None
    if "parity" in cloud_lanes:
        parity_world = generate_world(
            seed=parity_seed,
            n_customers=int(cfg_json.get("n_customers", 300)),
            target_events=int(cfg_json.get("target_events", 2000)),
        )
        parity_res = run_replay_world(
            world=parity_world,
            arm="A",
            run_id=f"{run_id}-par",
            meko_factory=meko_factory,
            entity_store_factory=store_factory,
            playbooks_dir=playbooks_dir,
            max_events=parity_events,
            upload_playbooks=True,
        )

    title = (
        f"Meko Cloud Budget Guard (Dry Run Plan, lanes={','.join(cloud_lanes)})"
        if dry_run
        else f"Meko Cloud Budget Guard (Live Run, lanes={','.join(cloud_lanes)})"
    )
    usage_md = guard.render_markdown(title=title)
    write_scrubbed_text(results_dir / "cloud_usage.md", usage_md)

    parity_report: dict[str, Any] | None = None
    if not dry_run and parity_res is not None:
        parity_payload = {
            "seed": parity_seed,
            "max_events": parity_events,
            "decisions": [
                {
                    "event_id": d.event_id,
                    "detector": d.detector,
                    "action": d.action,
                    "score": round(d.composite_score, 4),
                    "local_score": round(float(d.local_score), 4),
                    "composite_score": round(float(d.composite_score), 4),
                    "entity_boost": round(float(d.entity_boost), 4),
                    "signal_boost": round(float(d.signal_boost), 4),
                    "pattern_boost": round(float(d.pattern_boost), 4),
                    "has_playbook_hit": bool(d.playbook_hit),
                }
                for d in parity_res.decisions
            ],
        }
        write_scrubbed_json(results_dir / "cloud_parity_decisions.json", parity_payload)

        local_ref_path = results_dir / f"local_parity_seed{parity_seed}.json"
        if local_ref_path.is_file():
            local_ref = json.loads(local_ref_path.read_text(encoding="utf-8"))
            local_map = {
                (d["event_id"], d["detector"]): d["action"]
                for d in local_ref.get("decisions", [])
            }
            cloud_map = {
                (d.event_id, d.detector): d.action
                for d in parity_res.decisions
            }
            shared_keys = sorted(set(local_map.keys()) & set(cloud_map.keys()))
            disagreements = sum(1 for k in shared_keys if local_map[k] != cloud_map[k])
            rate = disagreements / max(1, len(shared_keys))
            parity_report = {
                "seed": parity_seed,
                "max_events": parity_events,
                "compared_decisions": len(shared_keys),
                "disagreements": disagreements,
                "disagreement_rate": round(rate, 4),
                "killcheck_3_tolerance": 0.10,
                "killcheck_3_passed": rate <= 0.10,
            }
            write_scrubbed_json(results_dir / "cloud_parity_report.json", parity_report)

    return {
        "dry_run": dry_run,
        "cloud_lanes": cloud_lanes,
        "max_total_datapacks": max_total_datapacks,
        "usage": guard.snapshot(),
        "usage_markdown": usage_md,
        "adaptive_catch_rate": adaptive_res["defense_catch_rate"] if adaptive_res else None,
        "parity_decisions": len(parity_res.decisions) if parity_res else 0,
        "parity_report": parity_report,
    }


def run_evaluation_suite(
    config_path: Path,
    mode: str = "local",
    seeds_override: list[int] | None = None,
    lane_label: str = "dev",
    results_dir_override: Path | None = None,
) -> dict[str, Any]:
    """Run full replay + adaptive + cross-play suite and write all scrubbed results tables."""
    cfg_json = json.loads(config_path.read_text(encoding="utf-8"))
    runtime = load_runtime_config(mode="local" if mode != "cloud" else "cloud")
    results_dir = results_dir_override or Path(cfg_json.get("results_dir", "results"))
    playbooks_dir = Path(cfg_json.get("playbooks_dir", "playbooks"))
    arms: list[str] = list(cfg_json.get("arms", ["A", "B", "C", "D"]))
    seeds = seeds_override if seeds_override is not None else [int(s) for s in cfg_json["dev_seeds"]]
    n_customers = int(cfg_json.get("n_customers", 300))
    target_events = int(cfg_json.get("target_events", 2000))
    delay = int(cfg_json.get("confirmation_delay_events", 25))
    n_boot = int(cfg_json.get("bootstrap_resamples", 2000))
    run_id = str(cfg_json.get("run_id", "dev-local"))

    guard = BudgetGuard(enforced=False)
    meko_factory = _build_meko_factory(mode, guard, dry_run=False)
    store_factory = make_entity_store_factory(runtime.pg_dsn)

    worlds = [generate_world(s, n_customers=n_customers, target_events=target_events) for s in seeds]
    solo_caught_by_seed = {
        w.seed: compute_single_detector_union(w, step_up_threshold=3.8, block_threshold=4.6)
        for w in worlds
    }

    per_arm_metrics: dict[str, list[dict[str, Any]]] = {a: [] for a in arms}
    all_traced: list[Any] = []
    selflearning_notes: dict[str, Any] = {}
    artifact_records: dict[str, Any] = {}
    sim_miss_rate = float(cfg_json.get("simulated_retrieval_miss_rate", 0.0))

    for arm in arms:
        for idx, w in enumerate(worlds):
            res = run_replay_world(
                world=w,
                arm=arm,
                run_id=f"{run_id}-s{w.seed}",
                meko_factory=meko_factory,
                entity_store_factory=store_factory,
                playbooks_dir=playbooks_dir,
                confirmation_delay_events=delay,
                upload_playbooks=(idx == 0),
                simulated_retrieval_miss_rate=sim_miss_rate if arm == "A" else 0.0,
            )
            sm = compute_seed_metrics(w, res, single_detector_caught_ids=solo_caught_by_seed[w.seed])
            per_arm_metrics[arm].append(sm.__dict__)
            if arm in {"A", "D"} and idx == 0:
                all_traced.extend(res.traced_decisions)
                if res.selflearning_status:
                    selflearning_notes[arm] = res.selflearning_status

    # Labeled sensitivity rows: Arm A with 0.20 and 0.40 all-search retrieval miss stress
    include_gated_sensitivity = bool(cfg_json.get("include_gated_sensitivity", True)) and "A" in arms
    report_arms = list(arms)
    if include_gated_sensitivity:
        for key, rate, label in (
            ("A_miss_020", 0.20, "A (shared Meko, 0.20 all-search miss)"),
            ("A_miss_040", 0.40, "A (shared Meko, 0.40 all-search miss)"),
        ):
            per_arm_metrics[key] = []
            report_arms.append(key)
            for idx, w in enumerate(worlds):
                res = run_replay_world(
                    world=w,
                    arm="A",
                    run_id=f"{run_id}-{key.lower()}-s{w.seed}",
                    meko_factory=meko_factory,
                    entity_store_factory=store_factory,
                    playbooks_dir=playbooks_dir,
                    confirmation_delay_events=delay,
                    upload_playbooks=(idx == 0),
                    simulated_retrieval_miss_rate=rate,
                )
                sm = compute_seed_metrics(w, res, single_detector_caught_ids=solo_caught_by_seed[w.seed])
                sm.arm = key
                sm.arm_label = label
                per_arm_metrics[key].append(sm.__dict__)

    # Summary statistics with whole-seed bootstrap 95% CIs
    primary_summary: dict[str, Any] = {
        "lane": lane_label,
        "mode": mode,
        "pg_dsn_configured": bool(runtime.pg_dsn),
        "arm_d_label": "D (local Postgres stand-in)" if runtime.pg_dsn else "D (SQLite fallback stand-in; set RTA_PG_DSN for Postgres)",
        "simulated_retrieval_miss_rate": sim_miss_rate,
        "seeds": seeds,
        "bootstrap_resamples": n_boot,
        "arms": {},
        "paired_differences": {},
    }

    for arm in report_arms:
        rows = per_arm_metrics[arm]
        heldout_vals = [r["heldout_recall"] for r in rows if r["heldout_recall"] is not None]
        primary_summary["arms"][arm] = {
            "arm_label": rows[0]["arm_label"] if rows else arm,
            "overall_recall": bootstrap_ci([r["overall_recall"] for r in rows], n_resamples=n_boot),
            "reuse_recall": bootstrap_ci([r["reuse_recall"] for r in rows], n_resamples=n_boot),
            "rotation_recall": bootstrap_ci([r["rotation_recall"] for r in rows], n_resamples=n_boot),
            "heldout_recall": (
                bootstrap_ci(heldout_vals, n_resamples=n_boot) if heldout_vals else None
            ),
            "benign_stepups_per_100": bootstrap_ci(
                [r["benign_stepups_per_100"] for r in rows], n_resamples=n_boot
            ),
            "mean_lead_time_min": bootstrap_ci(
                [r["mean_lead_time_min"] for r in rows], n_resamples=n_boot
            ),
            "cross_agent_only_catches": bootstrap_ci(
                [float(r["cross_agent_only_catches"]) for r in rows], n_resamples=n_boot
            ),
            "traced_decisions_total": int(sum(r["traced_decisions"] for r in rows)),
        }

    for left, right in (
        ("A", "C"),
        ("D", "C"),
        ("A", "B"),
        ("D", "A"),
        ("A_miss_020", "C"),
        ("A_miss_040", "C"),
    ):
        if left in per_arm_metrics and right in per_arm_metrics:
            r_left = per_arm_metrics[left]
            r_right = per_arm_metrics[right]
            pair_entry: dict[str, Any] = {
                "reuse_recall_diff": paired_bootstrap_diff(
                    [r["reuse_recall"] for r in r_left],
                    [r["reuse_recall"] for r in r_right],
                    n_resamples=n_boot,
                ),
                "rotation_recall_diff": paired_bootstrap_diff(
                    [r["rotation_recall"] for r in r_left],
                    [r["rotation_recall"] for r in r_right],
                    n_resamples=n_boot,
                ),
                "overall_recall_diff": paired_bootstrap_diff(
                    [r["overall_recall"] for r in r_left],
                    [r["overall_recall"] for r in r_right],
                    n_resamples=n_boot,
                ),
            }
            if all(r["heldout_recall"] is not None for r in r_left):
                pair_entry["heldout_recall_diff"] = paired_bootstrap_diff(
                    [float(r["heldout_recall"]) for r in r_left],
                    [float(r["heldout_recall"]) for r in r_right],
                    n_resamples=n_boot,
                )
            primary_summary["paired_differences"][f"{left}_minus_{right}"] = pair_entry

    # Adaptive lane + frozen cross-play matrix
    adaptive_seed = seeds[0] if lane_label == "sealed" else int(cfg_json.get("adaptive_seed", seeds[0]))
    adaptive_runs: dict[str, Any] = {}
    for arm in arms:
        adaptive_runs[arm] = run_adaptive_world(
            seed=adaptive_seed,
            arm=arm,
            run_id=f"{run_id}-adp-{arm.lower()}",
            meko_factory=meko_factory,
            entity_store_factory=store_factory,
            playbooks_dir=playbooks_dir,
            n_customers=n_customers,
            target_events=target_events,
            upload_playbooks=(arm in {"A", "D"}),
        )
        if arm == "A":
            all_traced.extend(adaptive_runs[arm]["traced_decisions"])

    # Cross-play matrix: frozen policy learned against source_arm replayed against target_arm
    crossplay: dict[str, dict[str, float]] = {}
    for src in arms:
        crossplay[src] = {}
        policy = adaptive_runs[src]["frozen_policy"]
        for dst in arms:
            cp = run_adaptive_world(
                seed=adaptive_seed,
                arm=dst,
                run_id=f"{run_id}-cp-{src.lower()}-vs-{dst.lower()}",
                meko_factory=meko_factory,
                entity_store_factory=store_factory,
                playbooks_dir=playbooks_dir,
                n_customers=n_customers,
                target_events=target_events,
                frozen_policy=policy,
                upload_playbooks=False,
            )
            crossplay[src][dst] = cp["defense_catch_rate"]

    # Render Markdown & JSON result files
    _write_result_tables(
        results_dir=results_dir,
        primary_summary=primary_summary,
        per_arm_metrics=per_arm_metrics,
        adaptive_runs=adaptive_runs,
        crossplay=crossplay,
        traced_decisions=all_traced,
        selflearning_notes=selflearning_notes,
        meko_factory=meko_factory,
        run_id=run_id,
        artifact_records=artifact_records,
    )

    return {
        "primary_summary": primary_summary,
        "adaptive_runs": {
            k: {rk: rv for rk, rv in v.items() if rk not in {"frozen_policy", "traced_decisions"}}
            for k, v in adaptive_runs.items()
        },
        "crossplay": crossplay,
        "usage": guard.snapshot(),
    }


def _fmt_ci(ci: dict[str, float] | None) -> str:
    if ci is None:
        return "pending sealed run"
    return f"{ci['mean']:.3f} [{ci['ci_low']:.3f}, {ci['ci_high']:.3f}]"


def _write_result_tables(
    results_dir: Path,
    primary_summary: dict[str, Any],
    per_arm_metrics: dict[str, list[dict[str, Any]]],
    adaptive_runs: dict[str, Any],
    crossplay: dict[str, dict[str, float]],
    traced_decisions: list[Any],
    selflearning_notes: dict[str, Any],
    meko_factory: Any,
    run_id: str,
    artifact_records: dict[str, Any],
) -> None:
    results_dir.mkdir(parents=True, exist_ok=True)
    arms = list(primary_summary["arms"].keys())
    lane = primary_summary["lane"]
    seeds = primary_summary["seeds"]

    # 1. replay_primary.md + replay_primary.json
    p_lines = [
        f"# Replay Lane Primary Results ({lane} seeds: {seeds[0]} to {seeds[-1]}, n={len(seeds)})",
        "",
        f"- Backend mode: `{primary_summary['mode']}` (local open-source Meko 1.20261207.0; Cloud runs are executed separately by the owner)",
        f"- Arm D status: `{primary_summary['arm_d_label']}` (local Postgres stand-in; Meko Cloud AMP Postgres verified PostgreSQL 18.2 on Windows 11, SQL-half runner in scripts/amp_arm_d/)",
        f"- Headline `simulated_retrieval_miss_rate`: `{primary_summary.get('simulated_retrieval_miss_rate', 0.0)}` (`A_miss_020` / `A_miss_040` rows apply 0.20 / 0.40 all-search miss stress to Arm A)",
        "- Note: Attacks are author-written on synthetic data; numbers demonstrate the mechanism and are not a benchmark.",
        "",
        "| Arm | Overall Recall (95% CI) | Reuse Recall H1 (95% CI) | Rotation Recall H2 (95% CI) | Held-Out `mfa_fatigue` Recall (95% CI) | Benign Step-Ups / 100 |",
        "|---|---|---|---|---|---:|",
    ]
    for arm in arms:
        a = primary_summary["arms"][arm]
        p_lines.append(
            f"| {a['arm_label']} | {_fmt_ci(a['overall_recall'])} | {_fmt_ci(a['reuse_recall'])} "
            f"| {_fmt_ci(a['rotation_recall'])} | {_fmt_ci(a['heldout_recall'])} "
            f"| {a['benign_stepups_per_100']['mean']:.2f} |"
        )
    p_lines.extend(
        [
            "",
            "## Paired Differences (Whole-Seed Bootstrap, 2,000 resamples)",
            "",
            "| Comparison | Reuse Diff H1 (95% CI) | Rotation Diff H2 (95% CI) | Overall Diff (95% CI) | Held-Out Diff (95% CI) |",
            "|---|---|---|---|---|",
        ]
    )
    for pair_key, vals in primary_summary["paired_differences"].items():
        p_lines.append(
            f"| `{pair_key}` | {_fmt_ci(vals['reuse_recall_diff'])} | {_fmt_ci(vals['rotation_recall_diff'])} "
            f"| {_fmt_ci(vals['overall_recall_diff'])} | {_fmt_ci(vals.get('heldout_recall_diff'))} |"
        )
    p_lines.append("")
    if selflearning_notes:
        p_lines.append("## Optional Self-Learning Status (Scrubbed)")
        p_lines.append("")
        p_lines.append("```json")
        p_lines.append(json.dumps(selflearning_notes, indent=2, sort_keys=True))
        p_lines.append("```")
        p_lines.append("")

    primary_md = "\n".join(p_lines)
    write_scrubbed_text(results_dir / "replay_primary.md", primary_md)
    write_scrubbed_json(
        results_dir / "replay_primary.json",
        {"summary": primary_summary, "per_seed": per_arm_metrics},
    )

    # Store scrubbed report artifact via artifact_put on Arm A patterns datapack
    meko_a = meko_factory("A")
    if meko_a is not None:
        pat_dp = meko_a.ensure_datapack(f"rta-{run_id}-s{seeds[0]}-a-patterns")
        cid = meko_a.ensure_conversation(pat_dp, "rta_analyst", f"rta-{run_id}-artifact")
        art = meko_a.put_artifact(
            datapack_id=pat_dp,
            conversation_id=cid,
            agent_id="rta_analyst",
            filename=f"replay_primary_{lane}.md",
            content_bytes=primary_md.encode("utf-8"),
            content_type="text/markdown",
        )
        artifact_records["replay_primary"] = art

    # 2. replay_secondary.md
    s_lines = [
        f"# Replay Lane Secondary Metrics ({lane} seeds: {seeds[0]} to {seeds[-1]})",
        "",
        "| Arm | Mean Lead Time min (95% CI) | Cross-Agent-Only Catches / World (95% CI) | Traced Decisions (Total) |",
        "|---|---|---|---:|",
    ]
    for arm in arms:
        a = primary_summary["arms"][arm]
        s_lines.append(
            f"| {a['arm_label']} | {_fmt_ci(a['mean_lead_time_min'])} "
            f"| {_fmt_ci(a['cross_agent_only_catches'])} | {a['traced_decisions_total']} |"
        )
    s_lines.append("")
    write_scrubbed_text(results_dir / "replay_secondary.md", "\n".join(s_lines))

    # 3. adaptive_trajectories.md
    adp_arms = list(adaptive_runs.keys())
    ad_lines = [
        f"# Adaptive Lane Per-Round Trajectories (Seed {adaptive_runs[adp_arms[0]]['seed']})",
        "",
        "Each arm faces a live seeded bandit attacker (6 rounds x 2 attacks = 12 attacks). "
        "Rounds until attacker recovery are censored at 6 if the attacker never recovers.",
        "",
        "## Arm Summary",
        "",
        "| Arm | Defense Catch Rate | Attacker Success Rate | Rounds to Recovery | Censored | Traced Decisions |",
        "|---|---:|---:|---:|---|---:|",
    ]
    for arm in adp_arms:
        ar = adaptive_runs[arm]
        rec = ar["recovery"]
        rec_str = f"{rec['rounds']} (no recovery)" if rec["censored"] else str(rec["rounds"])
        ad_lines.append(
            f"| {ar['arm_label']} | {ar['defense_catch_rate']:.3f} | {ar['attacker_success_rate']:.3f} "
            f"| {rec_str} | {rec['censored']} | {len(ar['traced_decisions'])} |"
        )

    ad_lines.extend(["", "## Tactic Divergence Between Arms", ""])
    if "A" in adaptive_runs and "C" in adaptive_runs:
        div_ac = compute_tactic_divergence(
            adaptive_runs["A"]["tactic_sequence"], adaptive_runs["C"]["tactic_sequence"]
        )
        ad_lines.append(f"- Divergence between A and C tactic choices: `{div_ac:.3f}`")
    if "D" in adaptive_runs and "C" in adaptive_runs:
        div_dc = compute_tactic_divergence(
            adaptive_runs["D"]["tactic_sequence"], adaptive_runs["C"]["tactic_sequence"]
        )
        ad_lines.append(f"- Divergence between D and C tactic choices: `{div_dc:.3f}`")

    ad_lines.extend(["", "## Round-by-Round Detail", ""])
    ad_lines.append("| Arm | Round | Caught / Attacks | Attacker Success | Mean Lead Time (min) | Tactics |")
    ad_lines.append("|---|---:|---:|---:|---:|---|")
    for arm in adp_arms:
        for rt in adaptive_runs[arm]["round_trajectories"]:
            ad_lines.append(
                f"| {arm} | {rt['round_idx']} | {rt['caught']}/{rt['attacks']} "
                f"| {rt['attacker_success_rate']:.2f} | {rt['mean_lead_time_min']:.1f} "
                f"| {', '.join(rt['tactics'])} |"
            )
    ad_lines.append("")
    write_scrubbed_text(results_dir / "adaptive_trajectories.md", "\n".join(ad_lines))

    # 4. crossplay_matrix.md
    cp_lines = [
        "# Frozen Cross-Play Matrix (Defense Catch Rate)",
        "",
        "Rows are the arm the attacker policy trained against; columns are the arm that frozen policy is replayed against.",
        "",
        "| Learned Against \\ Replayed Against | " + " | ".join(adp_arms) + " |",
        "|---|" + "|".join(["---:"] * len(adp_arms)) + "|",
    ]
    for src in adp_arms:
        row_cells = [f"{crossplay[src][dst]:.3f}" for dst in adp_arms]
        cp_lines.append(f"| **{src}** | " + " | ".join(row_cells) + " |")
    cp_lines.append("")
    write_scrubbed_text(results_dir / "crossplay_matrix.md", "\n".join(cp_lines))

    # 5. decision_walkthroughs.md
    if traced_decisions:
        walk_md = render_walkthroughs_markdown(traced_decisions, min_count=3)
        write_scrubbed_text(results_dir / "decision_walkthroughs.md", walk_md)


def main() -> None:
    parser = argparse.ArgumentParser(description="Remember the Attacker CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_eval = sub.add_parser("eval", help="Run replay, adaptive, and cross-play evaluation")
    p_eval.add_argument("--config", type=Path, default=Path("configs/dev.json"))
    p_eval.add_argument("--mode", choices=["local", "fake"], default="local")
    p_eval.add_argument("--lane", default="dev")

    p_dry = sub.add_parser("cloud-dry-run", help="Count planned Cloud Meko calls without sending")
    p_dry.add_argument("--config", type=Path, default=Path("configs/cloud_demo.json"))
    p_dry.add_argument("--run-id", default=None)
    p_dry.add_argument("--max-total-datapacks", type=int, default=None)

    p_cloud = sub.add_parser("cloud-demo", help="Run live Meko Cloud demo (requires RTA_ALLOW_CLOUD=1)")
    p_cloud.add_argument("--config", type=Path, default=Path("configs/cloud_demo.json"))
    p_cloud.add_argument("--run-id", default=None)
    p_cloud.add_argument("--max-total-datapacks", type=int, default=None)

    args = parser.parse_args()
    if args.command == "eval":
        out = run_evaluation_suite(args.config, mode=args.mode, lane_label=args.lane)
        print(json.dumps(out["primary_summary"]["arms"], indent=2))
    elif args.command == "cloud-dry-run":
        out = run_cloud_workflow(
            args.config,
            dry_run=True,
            run_id_override=args.run_id,
            max_total_datapacks_override=args.max_total_datapacks,
        )
        print(out["usage_markdown"])
        print(json.dumps(out["usage"]["totals"], indent=2))
    elif args.command == "cloud-demo":
        out = run_cloud_workflow(
            args.config,
            dry_run=False,
            run_id_override=args.run_id,
            max_total_datapacks_override=args.max_total_datapacks,
        )
        print(out["usage_markdown"])
        print(json.dumps({"totals": out["usage"]["totals"], "parity_report": out["parity_report"]}, indent=2))


if __name__ == "__main__":
    main()
