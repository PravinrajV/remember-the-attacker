"""Reproducible runner for post-hoc sensitivity analyses (F4/G4 and F6).

Suites:
  - quiet-reuse-weights: Arm A on quiet-reuse seeds 201..230 with configurable
    --meko-exact-id-boost (default 3.5 to match SQL's confirmed-bad weight).
  - sealed-miss: Arm A on sealed seeds 101..130 at 0.00, 0.20, and 0.40
    all-search simulated retrieval miss rates.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from rta.budget import BudgetGuard
from rta.cli import _build_meko_factory
from rta.eval import (
    bootstrap_ci,
    compute_seed_metrics,
    paired_bootstrap_diff,
    run_replay_world,
    write_scrubbed_json,
)
from rta.generator import QUIET_REUSE_FAMILY, generate_quiet_reuse_world, generate_world


def _compute_quiet_reuse_metrics(world: Any, res: Any) -> dict[str, Any]:
    sm = compute_seed_metrics(world, res)
    caught_events = {d.event_id for d in res.decisions if d.action in {"STEP_UP", "BLOCK"}}
    qr_incidents = [
        inc for inc in world.ground_truth["incidents"] if inc["family"] == QUIET_REUSE_FAMILY
    ]
    qr_caught = sum(1 for inc in qr_incidents if any(e in caught_events for e in inc["event_ids"]))
    return {
        "seed": world.seed,
        "quiet_reuse_recall": qr_caught / max(1, len(qr_incidents)),
        "rotation_recall": sm.rotation_recall,
        "overall_recall": sm.overall_recall,
        "benign_stepups_per_100": sm.benign_stepups_per_100,
        "mean_lead_time_min": sm.mean_lead_time_min,
        "traced_decisions": sm.traced_decisions,
    }


def run_quiet_reuse_weights(
    seeds: list[int],
    mode: str,
    meko_exact_id_boost: float,
    output_path: Path,
    run_prefix: str = "posthoc-g4",
) -> dict[str, Any]:
    guard = BudgetGuard(enforced=False)
    meko_factory = _build_meko_factory(mode, guard, dry_run=False)
    playbooks_dir = Path("playbooks")

    per_seed: list[dict[str, Any]] = []
    for idx, s in enumerate(seeds):
        world = generate_quiet_reuse_world(seed=s, n_customers=300, target_events=2000)
        res = run_replay_world(
            world=world,
            arm="A",
            run_id=f"{run_prefix}-b{int(round(meko_exact_id_boost * 10))}-s{s}",
            meko_factory=meko_factory,
            entity_store_factory=lambda _a: None,
            playbooks_dir=playbooks_dir,
            upload_playbooks=(idx == 0),
            simulated_retrieval_miss_rate=0.0,
            meko_exact_id_boost=meko_exact_id_boost,
        )
        per_seed.append(_compute_quiet_reuse_metrics(world, res))

    summary = {
        "suite": "quiet-reuse-weights",
        "mode": mode,
        "arm": "A",
        "meko_exact_id_boost": meko_exact_id_boost,
        "seeds": seeds,
        "n_seeds": len(seeds),
        "metrics": {
            "quiet_reuse_recall": bootstrap_ci([r["quiet_reuse_recall"] for r in per_seed]),
            "rotation_recall": bootstrap_ci([r["rotation_recall"] for r in per_seed]),
            "overall_recall": bootstrap_ci([r["overall_recall"] for r in per_seed]),
            "benign_stepups_per_100": bootstrap_ci([r["benign_stepups_per_100"] for r in per_seed]),
            "mean_lead_time_min": bootstrap_ci([r["mean_lead_time_min"] for r in per_seed]),
        },
        "per_seed": per_seed,
    }
    write_scrubbed_json(output_path, summary)
    return summary


def run_sealed_miss(
    seeds: list[int],
    mode: str,
    rates: list[float],
    output_path: Path,
    run_prefix: str = "posthoc-f6",
) -> dict[str, Any]:
    guard = BudgetGuard(enforced=False)
    meko_factory = _build_meko_factory(mode, guard, dry_run=False)
    playbooks_dir = Path("playbooks")
    worlds = [generate_world(seed=s, n_customers=300, target_events=2000) for s in seeds]

    per_rate: dict[str, list[dict[str, Any]]] = {}
    for rate in rates:
        key = f"A_{int(round(rate * 100)):03d}"
        rows: list[dict[str, Any]] = []
        for idx, w in enumerate(worlds):
            res = run_replay_world(
                world=w,
                arm="A",
                run_id=f"{run_prefix}-{key.lower()}-s{w.seed}",
                meko_factory=meko_factory,
                entity_store_factory=lambda _a: None,
                playbooks_dir=playbooks_dir,
                upload_playbooks=(idx == 0),
                simulated_retrieval_miss_rate=rate,
            )
            rows.append(compute_seed_metrics(w, res).__dict__)
        per_rate[key] = rows

    arms_summary: dict[str, Any] = {}
    for key, rows in per_rate.items():
        arms_summary[key] = {
            "overall": bootstrap_ci([r["overall_recall"] for r in rows]),
            "reuse": bootstrap_ci([r["reuse_recall"] for r in rows]),
            "rotation": bootstrap_ci([r["rotation_recall"] for r in rows]),
            "heldout": bootstrap_ci([float(r["heldout_recall"] or 0.0) for r in rows]),
            "far": bootstrap_ci([r["benign_stepups_per_100"] for r in rows]),
            "lead": bootstrap_ci([r["mean_lead_time_min"] for r in rows]),
        }

    diffs: dict[str, Any] = {}
    base_key = f"A_{int(round(rates[0] * 100)):03d}"
    for key in per_rate:
        if key == base_key:
            continue
        diffs[f"{key}_minus_{base_key}"] = {
            "overall": paired_bootstrap_diff(
                [r["overall_recall"] for r in per_rate[key]],
                [r["overall_recall"] for r in per_rate[base_key]],
            ),
            "rotation": paired_bootstrap_diff(
                [r["rotation_recall"] for r in per_rate[key]],
                [r["rotation_recall"] for r in per_rate[base_key]],
            ),
            "heldout": paired_bootstrap_diff(
                [float(r["heldout_recall"] or 0.0) for r in per_rate[key]],
                [float(r["heldout_recall"] or 0.0) for r in per_rate[base_key]],
            ),
        }

    summary = {
        "suite": "sealed-miss",
        "mode": mode,
        "seeds": seeds,
        "n_seeds": len(seeds),
        "rates": rates,
        "arms": arms_summary,
        "diffs": diffs,
        "per_rate_per_seed": per_rate,
    }
    write_scrubbed_json(output_path, summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run post-hoc sensitivity suites (F4/G4 and F6)")
    parser.add_argument(
        "--suite",
        choices=["quiet-reuse-weights", "sealed-miss"],
        required=True,
    )
    parser.add_argument("--mode", choices=["local", "fake"], default="local")
    parser.add_argument("--meko-exact-id-boost", type=float, default=3.5)
    parser.add_argument("--rates", type=str, default="0.0,0.20,0.40")
    parser.add_argument("--run-prefix", type=str, default="posthoc")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    if args.suite == "quiet-reuse-weights":
        out = args.output or Path("results/quiet_reuse_weight_sensitivity.json")
        res = run_quiet_reuse_weights(
            seeds=list(range(201, 231)),
            mode=args.mode,
            meko_exact_id_boost=args.meko_exact_id_boost,
            output_path=out,
            run_prefix=f"{args.run_prefix}-g4",
        )
    else:
        out = args.output or Path("results/sealed_miss_sensitivity.json")
        rates = [float(x.strip()) for x in args.rates.split(",") if x.strip()]
        res = run_sealed_miss(
            seeds=list(range(101, 131)),
            mode=args.mode,
            rates=rates,
            output_path=out,
            run_prefix=f"{args.run_prefix}-f6",
        )
    print(json.dumps({k: v for k, v in res.items() if k not in {"per_seed", "per_rate_per_seed"}}, indent=2))


if __name__ == "__main__":
    main()
