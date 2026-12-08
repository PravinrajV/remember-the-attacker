"""Environment-driven runtime configuration with redaction and Cloud safety gates."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from rta.scrub import redact_secrets


class CloudGateError(RuntimeError):
    """Raised when a Cloud run is attempted without explicit safety opt-in."""


@dataclass(frozen=True)
class RuntimeConfig:
    mode: str  # "local" or "cloud" or "fake"
    meko_mcp_url: str
    meko_rest_url: str
    meko_token: str
    pg_dsn: str
    allow_cloud: bool
    analyst_llm: str

    def __repr__(self) -> str:
        return (
            f"RuntimeConfig(mode={self.mode!r}, "
            f"meko_mcp_url={self.meko_mcp_url!r}, "
            f"meko_rest_url={self.meko_rest_url!r}, "
            f"meko_token={'[SET]' if self.meko_token else '[EMPTY]'}, "
            f"pg_dsn={redact_secrets(self.pg_dsn) if self.pg_dsn else '[EMPTY]'}, "
            f"allow_cloud={self.allow_cloud!r}, "
            f"analyst_llm={self.analyst_llm!r})"
        )


def _read_token_file(path_str: str) -> str:
    if not path_str:
        return ""
    p = Path(path_str).expanduser()
    if p.is_file():
        return p.read_text(encoding="utf-8").strip()
    return ""


def load_runtime_config(mode: str = "local") -> RuntimeConfig:
    """Load configuration strictly from environment variables."""
    analyst_llm = os.environ.get("ANALYST_LLM", "off").strip().lower()
    if analyst_llm != "off":
        raise ValueError(
            "ANALYST_LLM must remain 'off' in this build; no paid vendor LLM path exists."
        )

    pg_dsn = os.environ.get("RTA_PG_DSN", "").strip()
    allow_cloud = os.environ.get("RTA_ALLOW_CLOUD", "0").strip() == "1"

    if mode == "cloud":
        mcp_url = os.environ.get("MEKO_MCP_URL", "https://mcp.mekodata.ai/mcp").strip()
        rest_url = os.environ.get("MEKO_REST_URL", "https://api.mekodata.ai/api/v1").strip()
        token = (
            os.environ.get("RTA_MEKO_API_KEY", "").strip()
            or os.environ.get("MEKO_API_KEY", "").strip()
        )
    else:
        mcp_url = os.environ.get("MEKO_LOCAL_URL", "http://127.0.0.1:7777/mcp").strip()
        rest_url = os.environ.get("MEKO_LOCAL_REST_URL", "http://127.0.0.1:7777/api/v1").strip()
        token = os.environ.get("MEKO_LOCAL_TOKEN", "").strip()
        if not token:
            token = _read_token_file(os.environ.get("MEKO_LOCAL_TOKEN_PATH", "").strip())

    return RuntimeConfig(
        mode=mode,
        meko_mcp_url=mcp_url,
        meko_rest_url=rest_url,
        meko_token=token,
        pg_dsn=pg_dsn,
        allow_cloud=allow_cloud,
        analyst_llm=analyst_llm,
    )


def require_cloud_ready(cfg: RuntimeConfig, budget_file: Path) -> None:
    """Refuse to start a Cloud run unless RTA_ALLOW_CLOUD=1, key is set, and budget file exists."""
    if not cfg.allow_cloud:
        raise CloudGateError(
            "Cloud runs are blocked unless RTA_ALLOW_CLOUD=1 is explicitly set in the environment."
        )
    if not cfg.meko_token:
        raise CloudGateError(
            "RTA_MEKO_API_KEY (or MEKO_API_KEY) is missing in the environment."
        )
    if not budget_file.is_file():
        raise CloudGateError(
            f"Budget counter file {budget_file} must exist before starting a Cloud run."
        )
