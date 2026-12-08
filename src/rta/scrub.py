"""Identity and secret scrubbing helpers.

Strips Meko Cloud owner metadata, email patterns, API keys, and DSN credentials
before any payload is logged, exported, or written to results files.
"""

from __future__ import annotations

import re
from typing import Any

SCRUB_KEYS = frozenset(
    {
        "datapack_owner_name",
        "datapack_owner_email_id",
        "owner_name",
        "owner_email",
        "owner_email_id",
        "user_email",
        "email",
        "api_key",
        "authorization",
        "token",
        "dsn",
    }
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MEKO_TOKEN_RE = re.compile(r"mko_tkn_[A-Za-z0-9_\-]+")
PG_DSN_CREDS_RE = re.compile(r"(postgres(?:ql)?://)([^:\s/@]+):([^@\s/]+)@")
PASSWORD_KV_RE = re.compile(r"(password\s*=\s*)([^\s;&'\"]+)", re.IGNORECASE)
BEARER_RE = re.compile(r"(Bearer\s+)([A-Za-z0-9._\-]+)", re.IGNORECASE)


def redact_secrets(text: str) -> str:
    """Redact API keys, bearer tokens, DSN passwords, and email addresses from text."""
    out = MEKO_TOKEN_RE.sub("[REDACTED_MEKO_KEY]", text)
    out = PG_DSN_CREDS_RE.sub(r"\1[REDACTED_USER]:[REDACTED_PASS]@", out)
    out = PASSWORD_KV_RE.sub(r"\1[REDACTED]", out)
    out = BEARER_RE.sub(r"\1[REDACTED_TOKEN]", out)
    out = EMAIL_RE.sub("[REDACTED_EMAIL]", out)
    return out


def scrub_data(value: Any) -> Any:
    """Recursively strip owner identity fields and redact secrets/emails."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower() in SCRUB_KEYS:
                continue
            cleaned[k] = scrub_data(v)
        return cleaned
    if isinstance(value, list):
        return [scrub_data(item) for item in value]
    if isinstance(value, tuple):
        return tuple(scrub_data(item) for item in value)
    if isinstance(value, str):
        return redact_secrets(value)
    return value
