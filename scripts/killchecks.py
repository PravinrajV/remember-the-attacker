"""Pre-set kill-check script for Remember the Attacker.

Checks:
1. Dev transfer check: paired 95% CI of (A - C) and (D - C) on rotated-ID attacks must exclude 0.
2. Attacker-reads-change-nothing check: adaptive attacker with memory reads enabled vs disabled
   must produce different tactic choices.
3. Local vs Cloud parity check: decision disagreement rate must be <= 10% (or explicitly marked
   PENDING_CLOUD_RUN until the owner runs Cloud parity on their machine).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from rta.budget import BudgetGuard
from rta.eval import (
    make_entity_store_factory,
    run_adaptive_world,
    write_scrubbed_text,
)
from rta.meko_client import RecordingFakeMekoClient


def run_killchecks(
    primary_json_path: Path,
    cloud_parity_path: Path | None = None,
    local_parity_path: Path | None = None,
    output_md: Path = Path("results/kill_checks.md"),
) -> dict[str, Any]:
    data = json.loads(primary_json_path.read_text(encoding="utf-8"))
    paired = data.get("summary", {}).get("paired_differences", {})

    # 1. Dev transfer check on rotated IDs
    ac_rot = paired.get("A_minus_C", {}).get("rotation_recall_diff")
    dc_rot = paired.get("D_minus_C", {}).get("rotation_recall_diff")
    ac_ok = bool(ac_rot and ac_rot["ci_low"] > 0.0)
    dc_ok = bool(dc_rot and dc_rot["ci_low"] > 0.0)
    transfer_pass = ac_ok and dc_ok

    # 2. Attacker-reads-change-nothing check
    def fake_factory(_arm: str) -> RecordingFakeMekoClient:
        return RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))

    store_factory = make_entity_store_factory("")
    run_with_reads = run_adaptive_world(
        seed=11,
        arm="A",
        run_id="kc-reads-on",
        meko_factory=fake_factory,
        entity_store_factory=store_factory,
        attacker_reads_enabled=True,
        upload_playbooks=False,
    )
    run_no_reads = run_adaptive_world(
        seed=11,
        arm="A",
        run_id="kc-reads-off",
        meko_factory=fake_factory,
        entity_store_factory=store_factory,
        attacker_reads_enabled=False,
        upload_playbooks=False,
    )
    reads_changed = run_with_reads["tactic_sequence"] != run_no_reads["tactic_sequence"]

    # 3. Local vs Cloud parity check (<= 10% proposed tolerance)
    parity_status = "PENDING_CLOUD_RUN"
    parity_rate: float | None = None
    if (
        cloud_parity_path
        and local_parity_path
        and cloud_parity_path.is_file()
        and local_parity_path.is_file()
    ):
        c_raw = json.loads(cloud_parity_path.read_text(encoding="utf-8"))
        l_raw = json.loads(local_parity_path.read_text(encoding="utf-8"))
        c_map = {(d["event_id"], d["detector"]): d["action"] for d in c_raw.get("decisions", [])}
        l_map = {(d["event_id"], d["detector"]): d["action"] for d in l_raw.get("decisions", [])}
        common = sorted(set(c_map.keys()) & set(l_map.keys()))
        if common:
            disagree = sum(1 for k in common if c_map[k] != l_map[k])
            parity_rate = round(disagree / len(common), 4)
            parity_status = "PASS" if parity_rate <= 0.10 else "FAIL"

    overall_pass = transfer_pass and reads_changed and (parity_status != "FAIL")
    report = {
        "overall_pass": overall_pass,
        "transfer_check": {
            "pass": transfer_pass,
            "A_minus_C_rotation": ac_rot,
            "D_minus_C_rotation": dc_rot,
        },
        "attacker_reads_check": {
            "pass": reads_changed,
            "tactics_reads_on": run_with_reads["tactic_sequence"],
            "tactics_reads_off": run_no_reads["tactic_sequence"],
        },
        "parity_check": {
            "status": parity_status,
            "disagreement_rate": parity_rate,
            "tolerance": 0.10,
        },
    }

    lines = [
        "# Kill-Check Results",
        "",
        "| Check | Status | Detail |",
        "|---|---|---|",
        f"| 1. Dev transfer (A - C and D - C on rotated IDs, CI > 0) | "
        f"{'PASS' if transfer_pass else 'FAIL'} | "
        f"A-C={ac_rot}, D-C={dc_rot} |",
        f"| 2. Attacker Meko reads change tactic choices | "
        f"{'PASS' if reads_changed else 'FAIL'} | "
        f"on={run_with_reads['tactic_sequence'][:6]} vs off={run_no_reads['tactic_sequence'][:6]} |",
        f"| 3. Local vs Cloud decision parity (<= 10% tolerance) | "
        f"{parity_status} | "
        + (
            f"disagreement_rate={parity_rate:.4f}"
            if parity_rate is not None
            else "unverified until owner executes Cloud parity slice"
        )
        + " |",
        "",
    ]
    write_scrubbed_text(output_md, "\n".join(lines))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Remember the Attacker kill checks")
    parser.add_argument("--primary-json", type=Path, default=Path("results/replay_primary.json"))
    parser.add_argument(
        "--cloud-parity",
        type=Path,
        default=Path("results/cloud/cloud_parity_decisions.json"),
    )
    parser.add_argument("--local-parity", type=Path, default=Path("results/local_parity_seed12.json"))
    parser.add_argument("--output", type=Path, default=Path("results/kill_checks.md"))
    args = parser.parse_args()

    res = run_killchecks(
        primary_json_path=args.primary_json,
        cloud_parity_path=args.cloud_parity,
        local_parity_path=args.local_parity,
        output_md=args.output,
    )
    print(json.dumps(res, indent=2))
    if not res["overall_pass"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
