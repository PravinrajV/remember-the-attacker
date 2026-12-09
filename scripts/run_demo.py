"""One-command local demo runner for `make demo`."""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path

from killchecks import run_killchecks
from rta.budget import BudgetExceededError
from rta.cli import run_cloud_workflow, run_evaluation_suite


def _local_meko_reachable(url: str) -> bool:
    status_url = url.replace("/mcp", "/api/v1/status")
    try:
        with urllib.request.urlopen(status_url, timeout=1.5) as resp:
            return resp.status < 500
    except Exception:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Remember the Attacker local demo")
    parser.add_argument("--config", type=Path, default=Path("configs/dev.json"))
    parser.add_argument("--mode", choices=["auto", "local", "fake"], default="auto")
    args = parser.parse_args()

    cfg_json = json.loads(args.config.read_text(encoding="utf-8"))
    results_dir = Path(cfg_json.get("results_dir", "results"))

    local_url = os.environ.get("MEKO_LOCAL_URL", "http://127.0.0.1:7777/mcp")
    mode = args.mode
    if mode == "auto":
        mode = "local" if _local_meko_reachable(local_url) else "fake"
        print(f"Auto-selected Meko mode: {mode} (checked {local_url})")

    run_evaluation_suite(config_path=args.config, mode=mode, lane_label="dev")
    # Check Cloud dry-run usage projection without sending any network traffic.
    # If the account is already at its hard datapack cap (6/6), preserve the live results.
    try:
        run_cloud_workflow(Path("configs/cloud_demo.json"), dry_run=True)
    except BudgetExceededError as exc:
        print(f"Cloud dry-run skipped (hard cap reached): {exc}")

    cloud_parity_path = results_dir / "cloud" / "cloud_parity_decisions.json"
    if not cloud_parity_path.is_file():
        cloud_parity_path = results_dir / "cloud_parity_decisions.json"
    kc = run_killchecks(
        primary_json_path=results_dir / "replay_primary.json",
        cloud_parity_path=cloud_parity_path,
        local_parity_path=results_dir / "local_parity_seed12.json",
        output_md=results_dir / "kill_checks.md",
    )
    print((results_dir / "replay_primary.md").read_text(encoding="utf-8"))
    print((results_dir / "replay_secondary.md").read_text(encoding="utf-8"))
    print((results_dir / "kill_checks.md").read_text(encoding="utf-8"))
    if not kc["overall_pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
