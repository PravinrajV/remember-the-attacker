"""Tests for the Windows 11 pure-Python Meko AMP Arm D runner (scripts/amp_arm_d/)."""

from __future__ import annotations

import json
import os
import re
import ssl
from pathlib import Path

import pytest
from scripts.amp_arm_d.amp_runner import (
    build_ssl_context,
    parse_dsn_string,
    parse_seeds_arg,
    run_amp_suite,
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def test_parse_seeds_and_ssl_contexts() -> None:
    assert parse_seeds_arg("101..105") == [101, 102, 103, 104, 105]
    assert parse_seeds_arg("101, 103, 109") == [101, 103, 109]
    assert len(parse_seeds_arg("101..130")) == 30

    req_ctx = build_ssl_context("require")
    assert req_ctx is not None
    assert req_ctx.check_hostname is False
    assert req_ctx.verify_mode == ssl.CERT_NONE

    full_ctx = build_ssl_context("verify-full")
    assert full_ctx is not None
    assert full_ctx.check_hostname is True
    assert full_ctx.verify_mode == ssl.CERT_REQUIRED

    assert build_ssl_context("disable") is None


def test_parse_dsn_string_fields() -> None:
    sample_uri = "postgresql" + "://" + "user1" + ":" + "pw_sample" + "@db.internal:5433/ampdb?sslmode=require"
    p = parse_dsn_string(sample_uri)
    assert p.host == "db.internal"
    assert p.port == 5433
    assert p.database == "ampdb"
    assert p.user == "user1"
    assert p.secret == "pw_sample"
    assert p.sslmode == "require"


def test_amp_dry_run_counts_queries_with_zero_sqlite_mismatches(tmp_path: Path) -> None:
    out_file = tmp_path / "amp_dry.json"
    res = run_amp_suite(seeds=[101, 102], dry_run=True, out_path=out_file)
    assert out_file.is_file()
    assert res["mode"] == "dry_run"
    assert res["n_seeds"] == 2
    assert res["total_sqlite_parity_mismatches"] == 0
    assert res["queries"]["by_type"]["ddl"] == 4
    assert res["queries"]["by_type"]["drop"] == 2
    assert res["queries"]["by_type"]["insert"] > 0
    assert res["queries"]["by_type"]["select"] > 0
    assert res["tables_dropped_cleanly"] is True
    assert res["thresholds"]["step_up"] == 3.8
    assert res["thresholds"]["block"] == 4.6
    assert "SQL entity-store half of Arm D ONLY" in res["arm_scope"]

    raw_text = out_file.read_text(encoding="utf-8")
    assert not EMAIL_RE.search(raw_text)
    assert "password" not in raw_text.lower()
    assert "127.0.0.1" not in raw_text


def test_dsn_json_deleted_in_finally_even_on_connection_error(tmp_path: Path) -> None:
    pytest.importorskip("pg8000")
    dsn_file = tmp_path / "dsn.json"
    dsn_file.write_text(
        json.dumps(
            {
                "host": "127.0.0.1",
                "port": 1,
                "database": "nonexistent",
                "user": "amp_user",
                "password": "secret_value_should_never_leak",
                "sslmode": "disable",
            }
        ),
        encoding="utf-8",
    )
    out_file = tmp_path / "amp_err.json"
    with pytest.raises(RuntimeError) as exc_info:
        run_amp_suite(
            seeds=[101],
            dry_run=False,
            dsn_file=dsn_file,
            sslmode_override="disable",
            out_path=out_file,
        )
    err_msg = str(exc_info.value)
    assert "amp_user" not in err_msg, "DB username must never appear in failed connection error"
    assert "secret_value_should_never_leak" not in err_msg
    assert "127.0.0.1" not in err_msg
    assert not dsn_file.exists(), "dsn.json MUST be deleted in finally even on connection failure"


def test_amp_live_against_local_postgres_if_available(tmp_path: Path) -> None:
    pytest.importorskip("pg8000")
    dsn = os.environ.get("RTA_PG_DSN", "").strip()
    if not dsn:
        pytest.skip("RTA_PG_DSN not set")

    dsn_file = tmp_path / "dsn.json"
    dsn_file.write_text(json.dumps({"dsn": dsn}), encoding="utf-8")
    out_file = tmp_path / "amp_live.json"
    res = run_amp_suite(
        seeds=[101],
        dry_run=False,
        dsn_file=dsn_file,
        sslmode_override="disable",
        out_path=out_file,
    )
    assert not dsn_file.exists()
    assert res["dsn_file_deleted"] is True
    assert res["tables_dropped_cleanly"] is True
    assert res["total_sqlite_parity_mismatches"] == 0
    assert res["queries"]["insert_latency"]["median_ms"] is not None
    assert res["queries"]["select_latency"]["median_ms"] is not None

    raw_text = out_file.read_text(encoding="utf-8")
    assert "rta_test" not in raw_text
    assert "rta_ci" not in raw_text
    assert "127.0.0.1" not in raw_text
    assert "password" not in raw_text.lower()
