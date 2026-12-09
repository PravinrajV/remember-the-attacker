"""Budget guard, Cloud safety gate, secret redaction, and identity scrubbing tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from rta.budget import BudgetExceededError, BudgetGuard, QuotaLimitError
from rta.config import CloudGateError, RuntimeConfig, require_cloud_ready
from rta.meko_client import RecordingFakeMekoClient
from rta.scrub import redact_secrets, scrub_data


def test_budget_guard_stops_at_70_percent_and_never_exceeds() -> None:
    guard = BudgetGuard(
        quotas={"memory_search": 100},
        baseline={"memory_search": 68},
        stop_ratio=0.70,
        enforced=True,
    )
    fake = RecordingFakeMekoClient(budget=guard)
    dp = fake.ensure_datapack("rta-budget-test")
    cid = fake.ensure_conversation(dp, "rta_tx", "conv")

    # 69 and 70 are allowed
    fake.search_memory(dp, cid, "rta_tx", "query 1")
    fake.search_memory(dp, cid, "rta_tx", "query 2")
    assert guard.current_total("memory_search") == 70

    # 71st call MUST be blocked BEFORE sending to fake client
    calls_before = len(fake.calls)
    with pytest.raises(BudgetExceededError):
        fake.search_memory(dp, cid, "rta_tx", "query 3")
    assert len(fake.calls) == calls_before
    assert guard.current_total("memory_search") == 70


def test_budget_guard_dry_run_counts_without_real_writes(tmp_path: Path) -> None:
    counter = tmp_path / "usage.json"
    guard = BudgetGuard(dry_run=True, counter_path=counter, enforced=True)
    guard.check_and_record("memory_search", amount=5)
    assert guard.current_total("memory_search") == 5
    assert not counter.exists()


def test_quota_limit_error_is_never_retried() -> None:
    fake = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False), fail_on_quota_at=2)
    fake.ensure_service_conversation()
    with pytest.raises(QuotaLimitError):
        fake.call_tool("datapack_list", {"conversation_id": "x"})
    assert len(fake.calls) == 2


def test_cloud_gate_refuses_without_opt_in_and_budget_file(tmp_path: Path) -> None:
    budget_file = tmp_path / "meko_usage.json"
    cfg_blocked = RuntimeConfig(
        mode="cloud",
        meko_mcp_url="https://mcp.mekodata.ai/mcp",
        meko_rest_url="https://api.mekodata.ai/api/v1",
        meko_token="fake_key_val",
        pg_dsn="",
        allow_cloud=False,
        analyst_llm="off",
    )
    with pytest.raises(CloudGateError):
        require_cloud_ready(cfg_blocked, budget_file)

    cfg_allowed = RuntimeConfig(
        mode="cloud",
        meko_mcp_url="https://mcp.mekodata.ai/mcp",
        meko_rest_url="https://api.mekodata.ai/api/v1",
        meko_token="fake_key_val",
        pg_dsn="postgresql://user:secret_pass@db.example/mydb",
        allow_cloud=True,
        analyst_llm="off",
    )
    # Still refused when budget file is absent
    with pytest.raises(CloudGateError):
        require_cloud_ready(cfg_allowed, budget_file)

    # Repr must never leak token or DSN password
    rep = repr(cfg_allowed)
    assert "fake_key_val" not in rep
    assert "secret_pass" not in rep

    budget_file.write_text('{"totals": {}}\n', encoding="utf-8")
    require_cloud_ready(cfg_allowed, budget_file)


def test_rta_meko_api_key_env_var_takes_precedence(monkeypatch: pytest.MonkeyPatch) -> None:
    from rta.config import load_runtime_config

    monkeypatch.setenv("RTA_MEKO_API_KEY", "rta_key_value")
    monkeypatch.setenv("MEKO_API_KEY", "fallback_key_value")
    cfg = load_runtime_config(mode="cloud")
    assert cfg.meko_token == "rta_key_value"

    monkeypatch.delenv("RTA_MEKO_API_KEY")
    cfg2 = load_runtime_config(mode="cloud")
    assert cfg2.meko_token == "fallback_key_value"


def test_scrub_strips_owner_identity_emails_and_secrets() -> None:
    sample = {
        "datapack_id": "dp_1",
        "datapack_owner_name": "Someone Name",
        "datapack_owner_email_id": "person@example.org",
        "nested": {
            "note": "Contact person@example.org or use mko_tkn_abc123XYZ with postgresql://u:p@host/db"
        },
    }
    cleaned = scrub_data(sample)
    assert "datapack_owner_name" not in cleaned
    assert "datapack_owner_email_id" not in cleaned
    assert "person@example.org" not in cleaned["nested"]["note"]
    assert "mko_tkn_" not in cleaned["nested"]["note"]
    assert "u:p@" not in cleaned["nested"]["note"]
    assert "secret123" not in redact_secrets("password=secret123")


def test_cloud_parity_only_projection_and_total_datapack_cap(tmp_path: Path) -> None:
    import json  # noqa: PLC0415

    from rta.cli import run_cloud_workflow

    cfg_path = tmp_path / "cloud_parity.json"
    cfg_path.write_text(
        json.dumps(
            {
                "run_id": "test-cloud",
                "cloud_lanes": ["parity"],
                "max_total_datapacks": 5,
                "parity_seed": 12,
                "parity_events": 1000,
                "n_customers": 300,
                "target_events": 2000,
                "baseline_usage": {"memory_search": 36, "memory_add": 20, "datapack_create": 2},
                "stop_ratio": 0.70,
                "results_dir": str(tmp_path / "results"),
                "playbooks_dir": "playbooks",
            }
        ),
        encoding="utf-8",
    )
    res = run_cloud_workflow(cfg_path, dry_run=True)
    totals = res["usage"]["totals"]
    assert totals["datapack_create"] == 4
    assert totals["datapack_create"] <= 5
    assert totals["memory_search"] < 120
    assert totals["kb_search"] > 0
    assert totals["conversation_turn"] > 0

    # Full adaptive + parity mode (2 baseline + 5 new = 7 > 5) must refuse to run live
    with pytest.raises(BudgetExceededError, match="max_total_datapacks"):
        run_cloud_workflow(cfg_path, dry_run=False, cloud_lanes_override=["adaptive", "parity"])


def test_fake_client_rejects_string_plan_via_schema_snapshot() -> None:
    from rta.meko_client import MekoClientError, RecordingFakeMekoClient

    client = RecordingFakeMekoClient(budget=BudgetGuard(enforced=False))
    conv = client.call_tool("conversation_create", {"agent_id": "rta_test", "title": "schema-test"})
    cid = str(conv["id"])

    # A plain string plan (the bug that crashed live Cloud) must be rejected immediately.
    with pytest.raises(MekoClientError, match="conversation_add_message.plan"):
        client.call_tool(
            "conversation_add_message",
            {
                "conversation_id": cid,
                "input": "evt",
                "output": "BLOCK",
                "plan": "Apply BLOCK policy.",
            },
        )

    # A list[str] plan and preflight turn must succeed.
    res = client.run_preflight_turn()
    assert res["status"] == "accepted"


def test_live_cloud_refuses_when_live_datapack_count_disagrees_with_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json  # noqa: PLC0415

    from rta import cli
    from rta.meko_client import RecordingFakeMekoClient

    budget_file = tmp_path / "meko_usage.json"
    budget_file.write_text('{"totals": {}}\n', encoding="utf-8")
    cfg_path = tmp_path / "cloud_v2.json"
    cfg_path.write_text(
        json.dumps(
            {
                "run_id": "cloud-v2",
                "cloud_lanes": ["parity"],
                "max_total_datapacks": 6,
                "parity_seed": 12,
                "parity_events": 1000,
                "n_customers": 300,
                "target_events": 2000,
                "budget_file": str(budget_file),
                "baseline_usage": {"memory_search": 45, "memory_add": 30, "datapack_create": 4},
                "stop_ratio": 0.70,
                "results_dir": str(tmp_path / "results"),
                "playbooks_dir": "playbooks",
            }
        ),
        encoding="utf-8",
    )

    class _MismatchFake(RecordingFakeMekoClient):
        def list_datapacks_rest(self) -> list[dict[str, object]]:
            # Returns 5 live datapacks when baseline expects 4 -> must refuse!
            return [{"datapack_id": f"dp_{i}"} for i in range(5)]

    monkeypatch.setenv("RTA_ALLOW_CLOUD", "1")
    monkeypatch.setenv("RTA_MEKO_API_KEY", "test_key_for_unit")
    monkeypatch.setattr(
        cli,
        "_build_meko_factory",
        lambda _mode, guard, dry_run=False: (lambda _arm: _MismatchFake(budget=guard)),
    )

    with pytest.raises(RuntimeError, match="disagrees with baseline"):
        cli.run_cloud_workflow(cfg_path, dry_run=False)


def test_committed_cloud_demo_config_blocks_further_datapack_creation() -> None:
    from rta.cli import run_cloud_workflow

    # After cloud-v2 reached 6/6 datapacks, no code path may create more Cloud datapacks.
    with pytest.raises(BudgetExceededError, match="max_total_datapacks"):
        run_cloud_workflow(Path("configs/cloud_demo.json"), dry_run=False)
    with pytest.raises(BudgetExceededError, match="max_total_datapacks"):
        run_cloud_workflow(Path("configs/cloud_demo.json"), dry_run=True)
