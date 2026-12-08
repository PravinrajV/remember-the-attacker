"""Sealed seeds (101 to 130) evaluation runner with freeze-tag and clean-tree enforcement.

Refuses to run unless:
1. Git tag `freeze-v1` exists.
2. Working tree is clean.
3. `docs/PREREG.md` sha256 matches `docs/prereg-log.txt`.
4. `docs/heldout-family-spec.md` sha256 matches `docs/heldout-family-spec.sha256`.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

from rta.cli import run_evaluation_suite


class SealedGateError(RuntimeError):
    """Raised when sealed evaluation preconditions are not met."""


def verify_sealed_preconditions(repo_root: Path, required_tag: str = "freeze-v1") -> None:
    tag_proc = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", f"refs/tags/{required_tag}"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if tag_proc.returncode != 0:
        raise SealedGateError(
            f"Refusing to run sealed seeds: required git tag {required_tag!r} does not exist."
        )

    status_proc = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    if status_proc.returncode != 0 or status_proc.stdout.strip():
        raise SealedGateError(
            "Refusing to run sealed seeds: working tree is not clean."
        )

    prereg_path = repo_root / "docs" / "PREREG.md"
    prereg_log = repo_root / "docs" / "prereg-log.txt"
    if not prereg_path.is_file() or not prereg_log.is_file():
        raise SealedGateError(
            "Refusing to run sealed seeds: docs/PREREG.md and docs/prereg-log.txt must exist."
        )
    prereg_hash = hashlib.sha256(prereg_path.read_bytes()).hexdigest()
    if prereg_hash not in prereg_log.read_text(encoding="utf-8"):
        raise SealedGateError(
            f"Refusing to run sealed seeds: docs/PREREG.md sha256 ({prereg_hash}) "
            "is not recorded in docs/prereg-log.txt."
        )

    spec_path = repo_root / "docs" / "heldout-family-spec.md"
    spec_hash_file = repo_root / "docs" / "heldout-family-spec.sha256"
    if not spec_path.is_file() or not spec_hash_file.is_file():
        raise SealedGateError("Refusing to run sealed seeds: held-out spec files missing.")
    actual_spec = hashlib.sha256(spec_path.read_bytes()).hexdigest()
    expected_spec = spec_hash_file.read_text(encoding="utf-8").strip().split()[0]
    if actual_spec != expected_spec:
        raise SealedGateError(
            f"Refusing to run sealed seeds: held-out spec sha256 mismatch "
            f"({actual_spec} != {expected_spec})."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run sealed seeds 101 to 130 after freeze-v1")
    parser.add_argument("--config", type=Path, default=Path("configs/dev.json"))
    parser.add_argument("--mode", choices=["local", "fake"], default="local")
    parser.add_argument("--tag", default="freeze-v1")
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    args = parser.parse_args()

    try:
        verify_sealed_preconditions(args.repo_root.resolve(), required_tag=args.tag)
    except SealedGateError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(2)

    sealed_seeds = list(range(101, 131))
    run_evaluation_suite(
        config_path=args.config,
        mode=args.mode,
        seeds_override=sealed_seeds,
        lane_label="sealed",
        results_dir_override=Path("results/sealed"),
    )


if __name__ == "__main__":
    main()
