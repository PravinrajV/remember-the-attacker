"""Secondary pre-registered experiment runner: Quiet Reuse slice (PREREG Amendment 2, freeze-v3).

Refuses to run unless:
1. Git tag `freeze-v3` exists.
2. Working tree is clean.
3. `docs/PREREG.md` sha256 matches `docs/prereg-log.txt`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from scripts.run_sealed import SealedGateError, verify_sealed_preconditions

from rta.budget import BudgetGuard
from rta.cli import _build_meko_factory
from rta.config import load_runtime_config
from rta.entity_store import make_entity_store_factory
from rta.eval import (
    bootstrap_ci,
    compute_seed_metrics,
    paired_bootstrap_diff,
    run_replay_world,
)
from rta.generator import QUIET_REUSE_FAMILY, generate_quiet_reuse_world, world_events_sha256
from rta.scrub import write_scrubbed_json, write_scrubbed_text


def _quiet_reuse_recall(world_gt: dict[str, Any], decisions: list[Any]) -> float:
    caught_eids = {d.event_id for d in decisions if d.action in {"STEP_UP", "BLOCK"}}
    qr_incs = [inc for inc in world_gt["incidents"] if inc["family"] == QUIET_REUSE_FAMILY]
    if not qr_incs:
        return 0.0
    caught = sum(1 for inc in qr_incs if any(eid in caught_eids for eid in inc["event_ids"]))
    return round(caught / len(qr_incs), 4)


def run_quiet_reuse_suite(
    seeds: list[int],
    mode: str = "local",
    n_customers: int = 300,
    target_events: int = 2000,
    n_boot: int = 2000,
    results_dir: Path = Path("results/sealed"),
    summary_md_path: Path | None = None,
) -> dict[str, Any]:
    """Run all 4 arms + Arm A all-search miss sensitivity (0.20, 0.40) on quiet-reuse worlds."""
    runtime = load_runtime_config(mode=mode)
    guard = BudgetGuard(enforced=False)
    meko_factory = _build_meko_factory(mode, guard, dry_run=False)
    store_factory = make_entity_store_factory(runtime.pg_dsn)
    playbooks_dir = Path("playbooks")

    worlds = [
        generate_quiet_reuse_world(seed=s, n_customers=n_customers, target_events=target_events)
        for s in seeds
    ]
    hashes = {w.seed: world_events_sha256(w.events) for w in worlds}
    run_id = f"quiet-reuse-{mode}"

    arm_specs: list[tuple[str, str, float, str]] = [
        ("A", "A", 0.0, "A (shared Meko)"),
        ("B", "B", 0.0, "B (isolated Meko)"),
        ("C", "C", 0.0, "C (table only SQLite)"),
        (
            "D",
            "D",
            0.0,
            "D (local Postgres stand-in)" if runtime.pg_dsn else "D (SQLite fallback stand-in)",
        ),
        ("A_miss_020", "A", 0.20, "A (shared Meko, 0.20 all-search miss)"),
        ("A_miss_040", "A", 0.40, "A (shared Meko, 0.40 all-search miss)"),
    ]

    per_arm: dict[str, list[dict[str, Any]]] = {key: [] for key, _, _, _ in arm_specs}
    for key, base_arm, miss_rate, label in arm_specs:
        for idx, w in enumerate(worlds):
            res = run_replay_world(
                world=w,
                arm=base_arm,
                run_id=f"{run_id}-{key.lower()}-s{w.seed}",
                meko_factory=meko_factory,
                entity_store_factory=store_factory,
                playbooks_dir=playbooks_dir,
                upload_playbooks=(idx == 0),
                simulated_retrieval_miss_rate=miss_rate,
            )
            sm = compute_seed_metrics(w, res)
            row = sm.__dict__
            row["arm"] = key
            row["arm_label"] = label
            row["quiet_reuse_recall"] = _quiet_reuse_recall(w.ground_truth, res.decisions)
            per_arm[key].append(row)

    summary: dict[str, Any] = {
        "experiment": "quiet_reuse_secondary",
        "mode": mode,
        "seeds": seeds,
        "n_seeds": len(seeds),
        "world_hashes": hashes,
        "arms": {},
        "paired_differences": {},
    }

    for key, _, _, label in arm_specs:
        rows = per_arm[key]
        summary["arms"][key] = {
            "arm_label": label,
            "quiet_reuse_recall": bootstrap_ci([r["quiet_reuse_recall"] for r in rows], n_resamples=n_boot),
            "rotation_recall": bootstrap_ci([r["rotation_recall"] for r in rows], n_resamples=n_boot),
            "overall_recall": bootstrap_ci([r["overall_recall"] for r in rows], n_resamples=n_boot),
            "benign_stepups_per_100": bootstrap_ci([r["benign_stepups_per_100"] for r in rows], n_resamples=n_boot),
        }

    for left, right in (
        ("D", "A"),
        ("C", "A"),
        ("D", "C"),
        ("A", "C"),
        ("A_miss_020", "A"),
        ("A_miss_040", "A"),
    ):
        r_left = per_arm[left]
        r_right = per_arm[right]
        summary["paired_differences"][f"{left}_minus_{right}"] = {
            "quiet_reuse_diff": paired_bootstrap_diff(
                [r["quiet_reuse_recall"] for r in r_left],
                [r["quiet_reuse_recall"] for r in r_right],
                n_resamples=n_boot,
            ),
            "rotation_diff": paired_bootstrap_diff(
                [r["rotation_recall"] for r in r_left],
                [r["rotation_recall"] for r in r_right],
                n_resamples=n_boot,
            ),
            "overall_diff": paired_bootstrap_diff(
                [r["overall_recall"] for r in r_left],
                [r["overall_recall"] for r in r_right],
                n_resamples=n_boot,
            ),
        }

    def fmt(ci: dict[str, Any]) -> str:
        return f"{ci['mean']:.3f} [{ci['ci_low']:.3f}, {ci['ci_high']:.3f}]"

    lines = [
        f"# Secondary Experiment: Quiet Reuse Slice (Seeds {seeds[0]} to {seeds[-1]}, n={len(seeds)})",
        "",
        "- **Pre-registration:** `docs/PREREG.md` Amendment 2 (designed after `freeze-v2` showed `D == A` on the main arena)",
        f"- **Backend mode:** `{mode}` (local open-source Meko 1.20261207.0 + local PostgreSQL 16)",
        "- **Note:** Reported as a secondary experiment alongside the unchanged `freeze-v2` headline sealed results (`results/sealed_summary.md`).",
        "",
        "## 1. Quiet Reuse Slice Metrics",
        "",
        "| Arm | Quiet Reuse Recall (95% CI) | Rotation Recall (95% CI) | Overall Recall (95% CI) | Benign Step-Ups / 100 |",
        "|---|---|---|---|---:|",
    ]
    for key, _, _, _ in arm_specs:
        a = summary["arms"][key]
        lines.append(
            f"| {a['arm_label']} | {fmt(a['quiet_reuse_recall'])} | {fmt(a['rotation_recall'])} | "
            f"{fmt(a['overall_recall'])} | {a['benign_stepups_per_100']['mean']:.2f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Paired Differences (Whole-Seed Bootstrap, 2,000 Resamples)",
            "",
            "| Comparison | Quiet Reuse Diff (95% CI) | Rotation Diff (95% CI) | Overall Diff (95% CI) |",
            "|---|---|---|---|",
        ]
    )
    for comp, d in summary["paired_differences"].items():
        lines.append(
            f"| `{comp}` | {fmt(d['quiet_reuse_diff'])} | {fmt(d['rotation_diff'])} | {fmt(d['overall_diff'])} |"
        )
    lines.append("")
    md_text = "\n".join(lines)

    write_scrubbed_json(results_dir / "quiet_reuse_primary.json", summary)
    write_scrubbed_text(results_dir / "quiet_reuse_summary.md", md_text)
    if summary_md_path is not None:
        write_scrubbed_text(summary_md_path, md_text)
    print(md_text)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run pre-registered quiet-reuse secondary slice (seeds 201..230)")
    parser.add_argument("--mode", choices=["local", "fake"], default="local")
    parser.add_argument("--tag", default="freeze-v3")
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--summary-out", type=Path, default=Path("results/quiet_reuse_summary.md"))
    args = parser.parse_args()

    try:
        verify_sealed_preconditions(args.repo_root.resolve(), required_tag=args.tag)
    except SealedGateError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)

    run_quiet_reuse_suite(
        seeds=list(range(201, 231)),
        mode=args.mode,
        summary_md_path=args.summary_out,
    )


if __name__ == "__main__":
    main()
