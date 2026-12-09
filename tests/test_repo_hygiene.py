"""Repository hygiene tests: secret scan, scrub check, no em dashes, forbidden names, sealed gate."""

from __future__ import annotations

import base64
import os
import re
import subprocess
from pathlib import Path

import pytest
from scripts.run_sealed import SealedGateError, verify_sealed_preconditions

REPO_ROOT = Path(__file__).resolve().parent.parent
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MEKO_KEY_RE = re.compile(r"mko_tkn_[A-Za-z0-9_\-]+")
PG_CRED_RE = re.compile(r"postgres(?:ql)?://[^:\s/@]+:[^@\s/]+@")
PASSWORD_ASSIGN_RE = re.compile(r"password\s*=\s*[^\s;&'\"\]\)]+", re.IGNORECASE)

# Encoded forbidden strings from build brief section 0.3 so they never appear literally in code.
_FORBIDDEN_B64 = (
    "ZmFtdmlp",
    "dm5jbnQgbGFicw==",
    "dm5jbnRsYWJz",
    "bWFyeQ==",
    "bGliZXJ0eQ==",
)


def _iter_repo_files(exts: tuple[str, ...]) -> list[Path]:
    found: list[Path] = []
    skip_dirs = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}
    for p in REPO_ROOT.rglob("*"):
        if any(part in skip_dirs for part in p.parts):
            continue
        if p.is_file() and p.suffix in exts:
            found.append(p)
    return sorted(found)


def test_no_em_dash_in_md_py_txt_files() -> None:
    offenders: list[str] = []
    for path in _iter_repo_files((".md", ".py", ".txt")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        if "\u2014" in text:
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert not offenders, f"Em dash found in files: {offenders}"


def test_secret_scan_across_repo_and_results() -> None:
    offenders: list[str] = []
    skip_files = {
        "tests/test_budget_and_safety.py",
        "tests/test_repo_hygiene.py",
        "src/rta/scrub.py",
    }
    for path in _iter_repo_files((".md", ".py", ".txt", ".json", ".yml", ".yaml", ".sh")):
        rel = str(path.relative_to(REPO_ROOT))
        if rel in skip_files:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if MEKO_KEY_RE.search(text):
            offenders.append(f"{rel}: meko key pattern")
        if PG_CRED_RE.search(text) and "ci.yml" not in rel:
            offenders.append(f"{rel}: postgres credentials pattern")
        if PASSWORD_ASSIGN_RE.search(text) and "ci.yml" not in rel:
            offenders.append(f"{rel}: password= pattern")
    assert not offenders, f"Secret patterns detected: {offenders}"


def test_output_results_scrubbed_of_emails_and_owner_identity() -> None:
    results_dir = REPO_ROOT / "results"
    if not results_dir.is_dir():
        return
    owner_handle = "pravinraj" + "." + "vincent"
    for path in results_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() in {".png", ".mp4", ".jpg", ".jpeg", ".gif", ".webp"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        assert not EMAIL_RE.search(text), f"Email pattern found in output file {path}"
        assert owner_handle not in text.lower(), f"Owner handle found in output file {path}"
        assert "datapack_owner_email_id" not in text
        assert "datapack_owner_name" not in text


def test_no_forbidden_names_anywhere_in_repo() -> None:
    forbidden = [base64.b64decode(item).decode("utf-8") for item in _FORBIDDEN_B64]
    offenders: list[str] = []
    for path in _iter_repo_files((".md", ".py", ".txt", ".json", ".yml", ".yaml")):
        rel = str(path.relative_to(REPO_ROOT))
        if rel == "tests/test_repo_hygiene.py":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        for word in forbidden:
            if re.search(rf"\b{re.escape(word)}\b", text):
                offenders.append(f"{rel}: matched forbidden token")
    assert not offenders, f"Forbidden tokens found: {offenders}"


def test_sealed_runner_refuses_without_freeze_tag(tmp_path: Path) -> None:
    # Initialize an empty temp git repo without freeze-v1 tag
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    with pytest.raises(SealedGateError, match="freeze-v1"):
        verify_sealed_preconditions(tmp_path, required_tag="freeze-v1")


def test_judges_one_pager_placeholders_flagged_before_release() -> None:
    one_pager = REPO_ROOT / "JUDGES_ONE_PAGER.md"
    if not one_pager.is_file():
        return
    text = one_pager.read_text(encoding="utf-8")
    if os.environ.get("RTA_STRICT_RELEASE", "0") == "1":
        assert "[PENDING:" not in text, (
            "JUDGES_ONE_PAGER.md still contains [PENDING: ...] placeholders before release"
        )
