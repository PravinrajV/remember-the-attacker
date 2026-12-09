"""Meko API call budget guard enforcing lifetime Free tier stop lines."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Documented Free tier lifetime quotas:
# https://docs.mekodata.ai/reference/mcp-server/#usage-quotas
FREE_QUOTAS: dict[str, int] = {
    "memory_search": 1000,
    "kb_search": 1000,
    "context_search": 1000,
    "memory_add": 10000,
    "conversation_turn": 1000,
    "datapack_create": 10,
}

# Map MCP tool names to quota meters (unmetered tools map to None)
TOOL_TO_METER: dict[str, str | None] = {
    "memory_search": "memory_search",
    "knowledgebase_search": "kb_search",
    "context_search": "context_search",
    "memory_add": "memory_add",
    "conversation_add_message": "conversation_turn",
    "datapack_create": "datapack_create",
    "conversation_create": None,
    "memory_get_by_id": None,
    "memory_promote": None,
    "datapack_list": None,
    "knowledgebase_upload_document": None,
    "knowledgebase_document_status": None,
    "artifact_put": None,
    "artifact_get": None,
    "selflearning_status": None,
}


class BudgetExceededError(RuntimeError):
    """Raised before sending a Meko call that would exceed the configured stop line."""


class QuotaLimitError(RuntimeError):
    """Raised when Meko reports free_tier_limit_reached. Never retried."""


@dataclass
class BudgetGuard:
    """Tracks metered Meko calls and stops before crossing stop_ratio of any quota."""

    quotas: dict[str, int] = field(default_factory=lambda: dict(FREE_QUOTAS))
    baseline: dict[str, int] = field(default_factory=dict)
    stop_ratio: float = 0.70
    dry_run: bool = False
    counter_path: Path | None = None
    enforced: bool = True
    session_counts: dict[str, int] = field(default_factory=dict)
    tool_counts: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for meter in self.quotas:
            self.baseline.setdefault(meter, 0)
            self.session_counts.setdefault(meter, 0)
        if self.counter_path and self.counter_path.is_file():
            self._load_counter_file(self.counter_path)

    def _load_counter_file(self, path: Path) -> None:
        raw = json.loads(path.read_text(encoding="utf-8"))
        saved_totals = raw.get("totals", {})
        for meter in self.quotas:
            if meter in saved_totals:
                self.baseline[meter] = max(int(self.baseline.get(meter, 0)), int(saved_totals[meter]))

    def stop_line(self, meter: str) -> int:
        quota = self.quotas[meter]
        return int(quota * self.stop_ratio)

    def current_total(self, meter: str) -> int:
        return int(self.baseline.get(meter, 0)) + int(self.session_counts.get(meter, 0))

    def remaining_before_stop(self, meter: str) -> int:
        return max(0, self.stop_line(meter) - self.current_total(meter))

    def check_and_record(self, tool_name: str, amount: int = 1) -> None:
        """Check stop line BEFORE sending a call and record it."""
        self.tool_counts[tool_name] = self.tool_counts.get(tool_name, 0) + amount
        meter = TOOL_TO_METER.get(tool_name)
        if meter is None or meter not in self.quotas:
            return
        projected = self.current_total(meter) + amount
        limit = self.stop_line(meter)
        if self.enforced and projected > limit:
            raise BudgetExceededError(
                f"Blocked Meko call {tool_name!r}: meter {meter!r} would reach "
                f"{projected}/{self.quotas[meter]}, exceeding stop line {limit} "
                f"({int(self.stop_ratio * 100)}% of quota)."
            )
        self.session_counts[meter] = self.session_counts.get(meter, 0) + amount
        if self.counter_path and not self.dry_run:
            self.save()

    def snapshot(self) -> dict[str, Any]:
        totals = {m: self.current_total(m) for m in self.quotas}
        stop_lines = {m: self.stop_line(m) for m in self.quotas}
        pct_of_quota = {
            m: round((totals[m] / self.quotas[m]) * 100.0, 2) if self.quotas[m] else 0.0
            for m in self.quotas
        }
        return {
            "dry_run": self.dry_run,
            "stop_ratio": self.stop_ratio,
            "baseline": dict(self.baseline),
            "session": dict(self.session_counts),
            "totals": totals,
            "quotas": dict(self.quotas),
            "stop_lines": stop_lines,
            "pct_of_quota": pct_of_quota,
            "tool_counts": dict(self.tool_counts),
        }

    def save(self) -> None:
        if not self.counter_path:
            return
        self.counter_path.parent.mkdir(parents=True, exist_ok=True)
        self.counter_path.write_text(
            json.dumps(self.snapshot(), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    def render_markdown(self, title: str = "Meko Usage Guard Summary") -> str:
        snap = self.snapshot()
        lines = [
            f"# {title}",
            "",
            f"- Dry run: `{snap['dry_run']}`",
            f"- Stop line ratio: `{int(snap['stop_ratio'] * 100)}%`",
            "",
            "| Meter | Baseline | This Run | Total | Stop Line (70%) | Free Quota | % Used |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for meter in self.quotas:
            lines.append(
                f"| `{meter}` | {snap['baseline'][meter]} | {snap['session'][meter]} "
                f"| {snap['totals'][meter]} | {snap['stop_lines'][meter]} "
                f"| {snap['quotas'][meter]} | {snap['pct_of_quota'][meter]:.1f}% |"
            )
        lines.append("")
        conv_creates = int(self.tool_counts.get("conversation_create", 0))
        kb_uploads = int(self.tool_counts.get("knowledgebase_upload_document", 0))
        lines.append(
            f"- Unmetered session calls projected/recorded: "
            f"`conversation_create`={conv_creates}, `knowledgebase_upload_document`={kb_uploads}"
        )
        lines.append("")
        return "\n".join(lines)
