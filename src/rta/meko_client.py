"""Meko MCP and REST client plus recording fake client for deterministic testing."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import time
import uuid
import warnings
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests

from rta.budget import BudgetGuard, QuotaLimitError
from rta.scrub import redact_secrets, scrub_data

USER_AGENT = "remember-the-attacker/0.1"
TOKEN_RE = re.compile(r"[a-z0-9_]+")
EXACT_ID_RE = re.compile(r"\b(?:acct|dev|ip|phone|payee)_[a-z0-9_]+\b", re.IGNORECASE)


class MekoClientError(RuntimeError):
    """Raised on non-quota Meko transport or tool errors (always redacted)."""


class MekoClient(ABC):
    """Abstract Meko context engine client wrapped by BudgetGuard."""

    def __init__(self, budget: BudgetGuard | None = None) -> None:
        self.budget = budget or BudgetGuard(enforced=False)
        self._datapack_cache: dict[str, str] = {}
        self._conversation_cache: dict[tuple[str, str], str] = {}
        self._service_conversation_id: str | None = None

    def ensure_service_conversation(self) -> str:
        """Create a single service conversation id (unmetered) for datapack management tools."""
        if self._service_conversation_id:
            return self._service_conversation_id
        res = self.call_tool(
            "conversation_create",
            {"agent_id": "rta_service", "title": "rta-service-session"},
        )
        cid = str(res.get("id") or res.get("conversation_id"))
        self._service_conversation_id = cid
        return cid

    @abstractmethod
    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Invoke an MCP tool by name and return scrubbed parsed payload."""

    @abstractmethod
    def upload_kb_file(
        self,
        datapack_id: str,
        conversation_id: str,
        file_path: Path,
        agent_id: str = "rta_analyst",
    ) -> dict[str, Any]:
        """Upload a playbook markdown file to a datapack knowledge base."""

    @abstractmethod
    def list_memories_rest(self, datapack_id: str, page_size: int = 100) -> dict[str, Any]:
        """Confirm stored memories via REST without consuming search quota."""

    def list_datapacks_rest(self) -> list[dict[str, Any]]:
        """List live datapacks via REST (unmetered) to verify baseline datapack count."""
        return []

    def run_preflight_turn(self) -> dict[str, Any]:
        """Send one throwaway conversation_add_message turn to verify Cloud schema before replay."""
        cid = self.call_tool(
            "conversation_create",
            {"agent_id": "rta_preflight", "title": "rta-cloud-preflight"},
        )
        conv_id = str(cid.get("id") or cid.get("conversation_id"))
        return self.call_tool(
            "conversation_add_message",
            {
                "conversation_id": conv_id,
                "agent_id": "rta_preflight",
                "input": "Preflight connectivity and schema check.",
                "output": "PREFLIGHT_OK",
                "reasoning": "Verify conversation_add_message schema before creating replay datapacks.",
                "plan": [
                    "Validate conversation_add_message payload types.",
                    "Proceed to replay only if this preflight succeeds.",
                ],
            },
        )

    def assert_datapack_empty(self, datapack_id: str, name: str = "") -> None:
        """Fail fast if a datapack already holds memories at run start (prevents cross-arm leakage)."""
        if self.budget.dry_run:
            return
        res = self.list_memories_rest(datapack_id, page_size=1)
        data = res.get("data", res) if isinstance(res, dict) else {}
        memories = data.get("memories", []) if isinstance(data, dict) else []
        if memories:
            raise MekoClientError(
                f"Datapack {name or datapack_id!r} is not empty at run start "
                f"(found {len(memories)} existing memory item(s)). "
                "Use an arm-specific unique run_id or a clean Meko data directory."
            )

    def ensure_datapack(self, name: str) -> str:
        """Reuse an existing datapack by name, creating only if missing."""
        if name in self._datapack_cache:
            return self._datapack_cache[name]
        service_cid = self.ensure_service_conversation()
        existing = self.call_tool(
            "datapack_list",
            {"query": name, "limit": 100, "conversation_id": service_cid},
        )
        rows = existing if isinstance(existing, list) else existing.get("datapacks", [])
        for row in rows:
            dp_name = row.get("datapack_name") or row.get("name")
            dp_id = row.get("datapack_id") or row.get("id")
            if dp_name == name and dp_id:
                self._datapack_cache[name] = str(dp_id)
                return str(dp_id)
        created = self.call_tool(
            "datapack_create", {"name": name, "conversation_id": service_cid}
        )
        dp_id = str(created.get("datapack_id") or created.get("id"))
        self._datapack_cache[name] = dp_id
        return dp_id

    def ensure_conversation(
        self,
        datapack_id: str,
        agent_id: str,
        title: str,
        session_id: str | None = None,
    ) -> str:
        """Create or reuse a conversation id for a datapack/agent pair."""
        key = (datapack_id, f"{agent_id}:{session_id or title}")
        if key in self._conversation_cache:
            return self._conversation_cache[key]
        args: dict[str, Any] = {
            "datapack_id": datapack_id,
            "agent_id": agent_id,
            "title": title,
        }
        if session_id:
            args["session_id"] = session_id
        res = self.call_tool("conversation_create", args)
        cid = str(res.get("id") or res.get("conversation_id"))
        self._conversation_cache[key] = cid
        return cid

    def add_memory(
        self,
        datapack_id: str,
        conversation_id: str,
        agent_id: str,
        text: str,
        metadata: dict[str, Any] | None = None,
        confirm_write: bool = True,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {
            "datapack_id": datapack_id,
            "conversation_id": conversation_id,
            "agent_id": agent_id,
            "text": text,
        }
        if metadata:
            # Always encode metadata as JSON string for Cloud compatibility.
            args["metadata"] = json.dumps(metadata, sort_keys=True)
        res = self.call_tool("memory_add", args)
        mem_id = None
        if isinstance(res, dict):
            results = res.get("results") or []
            if results and isinstance(results[0], dict):
                mem_id = results[0].get("id")
        # Confirm via memory_get_by_id, never by polling memory_search.
        if confirm_write and mem_id and not self.budget.dry_run:
            self.call_tool(
                "memory_get_by_id",
                {
                    "datapack_id": datapack_id,
                    "conversation_id": conversation_id,
                    "agent_id": agent_id,
                    "memory_id": mem_id,
                },
            )
        return res if isinstance(res, dict) else {"results": [{"id": mem_id, "memory": text}]}

    def search_memory(
        self,
        datapack_id: str,
        conversation_id: str,
        agent_id: str,
        query: str,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        res = self.call_tool(
            "memory_search",
            {
                "datapack_id": datapack_id,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "query": query,
                "limit": limit,
            },
        )
        if isinstance(res, dict):
            return list(res.get("results") or [])
        return []

    def promote_memory(
        self,
        datapack_id: str,
        conversation_id: str,
        agent_id: str,
        memory_ids: list[str],
    ) -> dict[str, Any]:
        return self.call_tool(
            "memory_promote",
            {
                "datapack_id": datapack_id,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "memory_ids": memory_ids,
            },
        )

    def context_search(
        self,
        datapack_id: str,
        conversation_id: str,
        agent_id: str,
        query: str,
        limit: int = 8,
    ) -> dict[str, Any]:
        res = self.call_tool(
            "context_search",
            {
                "datapack_id": datapack_id,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "query": query,
                "limit": limit,
            },
        )
        return res if isinstance(res, dict) else {"results": {}}

    def add_decision_turn(
        self,
        datapack_id: str,
        conversation_id: str,
        agent_id: str,
        input_text: str,
        output_text: str,
        reasoning: str,
        plan: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {
            "datapack_id": datapack_id,
            "conversation_id": conversation_id,
            "agent_id": agent_id,
            "input": input_text,
            "output": output_text,
            "reasoning": reasoning,
        }
        if plan is not None:
            args["plan"] = plan
        if metadata:
            args["metadata"] = json.dumps(metadata, sort_keys=True)
        return self.call_tool("conversation_add_message", args)

    def search_kb(
        self,
        datapack_id: str,
        conversation_id: str,
        agent_id: str,
        query: str,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        res = self.call_tool(
            "knowledgebase_search",
            {
                "datapack_id": datapack_id,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "query": query,
                "limit": limit,
            },
        )
        if isinstance(res, dict):
            return list(res.get("results") or [])
        return []

    def put_artifact(
        self,
        datapack_id: str,
        conversation_id: str,
        agent_id: str,
        filename: str,
        content_bytes: bytes,
        content_type: str = "text/markdown",
    ) -> dict[str, Any]:
        encoded = base64.b64encode(content_bytes).decode("ascii")
        return self.call_tool(
            "artifact_put",
            {
                "datapack_id": datapack_id,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "filename": filename,
                "content_base64": encoded,
                "content_type": content_type,
            },
        )

    def optional_selflearning_status(
        self,
        datapack_id: str,
        conversation_id: str,
        agent_id: str = "rta_analyst",
    ) -> dict[str, Any]:
        try:
            res = self.call_tool(
                "selflearning_status",
                {
                    "datapack_id": datapack_id,
                    "conversation_id": conversation_id,
                    "agent_id": agent_id,
                },
            )
            return {"available": True, "data": scrub_data(res)}
        except MekoClientError as exc:
            return {"available": False, "note": redact_secrets(str(exc))}


class HttpMekoClient(MekoClient):
    """Real HTTP client for local open-source Meko and Meko Cloud."""

    def __init__(
        self,
        mcp_url: str,
        rest_url: str,
        token: str,
        budget: BudgetGuard | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        super().__init__(budget=budget)
        self.mcp_url = mcp_url
        self.rest_url = rest_url.rstrip("/")
        self._token = token
        self.timeout_s = timeout_s
        self._rpc_id = 0
        self._session = requests.Session()

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": USER_AGENT,
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _parse_mcp_response(self, resp: requests.Response) -> dict[str, Any]:
        content_type = resp.headers.get("Content-Type", "")
        text = resp.text.strip()
        if "text/event-stream" in content_type or text.startswith("data:"):
            last_obj: dict[str, Any] = {}
            for line in text.splitlines():
                if line.startswith("data:"):
                    chunk = line[len("data:") :].strip()
                    if chunk:
                        last_obj = json.loads(chunk)
            return last_obj
        return resp.json()

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        try:
            validate_tool_arguments(name, arguments)
        except MekoClientError as exc:
            warnings.warn(f"Schema validation warning on live call {name}: {exc}", stacklevel=2)
        self.budget.check_and_record(name, amount=1)
        if self.budget.dry_run:
            return self._dry_run_stub(name, arguments)

        self._rpc_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._rpc_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
        try:
            resp = self._session.post(
                self.mcp_url,
                headers=self._headers(),
                json=payload,
                timeout=self.timeout_s,
            )
        except requests.RequestException as exc:
            raise MekoClientError(f"Meko MCP transport error on {name}: {redact_secrets(str(exc))}") from None

        if resp.status_code >= 400:
            body_preview = redact_secrets(resp.text[:300])
            if "free_tier_limit_reached" in body_preview:
                raise QuotaLimitError(f"Meko quota reached on {name}: {body_preview}")
            raise MekoClientError(f"Meko MCP HTTP {resp.status_code} on {name}: {body_preview}")

        envelope = self._parse_mcp_response(resp)
        if "error" in envelope and envelope["error"]:
            err_msg = redact_secrets(json.dumps(envelope["error"]))
            if "free_tier_limit_reached" in err_msg:
                raise QuotaLimitError(f"Meko quota reached on {name}: {err_msg}")
            raise MekoClientError(f"Meko JSON-RPC error on {name}: {err_msg}")

        result = envelope.get("result", {})
        parsed = self._extract_tool_payload(result)
        if isinstance(parsed, dict) and parsed.get("error"):
            code = str(parsed.get("error"))
            detail = redact_secrets(str(parsed.get("detail", "")))
            if code == "free_tier_limit_reached":
                raise QuotaLimitError(f"Meko quota reached on {name}: {detail}")
            raise MekoClientError(f"Meko tool error on {name}: {code} ({detail})")
        return scrub_data(parsed)

    def _extract_tool_payload(self, result: dict[str, Any]) -> Any:
        if not isinstance(result, dict):
            return result
        if result.get("isError"):
            content = result.get("content") or []
            msg = content[0].get("text", "unknown error") if content else "unknown error"
            if "free_tier_limit_reached" in msg:
                raise QuotaLimitError(redact_secrets(msg))
            raise MekoClientError(redact_secrets(msg))
        content = result.get("content") or []
        if content and isinstance(content[0], dict) and "text" in content[0]:
            raw_text = content[0]["text"]
            try:
                return json.loads(raw_text)
            except json.JSONDecodeError:
                return {"text": raw_text}
        sc = result.get("structuredContent")
        if isinstance(sc, dict) and "result" in sc:
            inner = sc["result"]
            if isinstance(inner, str):
                try:
                    return json.loads(inner)
                except json.JSONDecodeError:
                    return {"text": inner}
            return inner
        return result

    def _dry_run_stub(self, name: str, arguments: dict[str, Any]) -> Any:
        if name == "datapack_list":
            return []
        if name == "datapack_create":
            return {"datapack_id": f"dryrun-dp-{arguments.get('name', 'x')}", "name": arguments.get("name", "x")}
        if name == "conversation_create":
            return {"id": f"dryrun-conv-{uuid.uuid4().hex[:8]}"}
        if name == "memory_add":
            return {"results": [{"id": str(uuid.uuid4()), "memory": arguments.get("text", "")}]}
        if name in {"memory_search", "knowledgebase_search"}:
            return {"results": []}
        if name == "context_search":
            return {"results": {"memory": [], "knowledge_base": [], "conversation": {"hits": []}}}
        if name == "memory_promote":
            return {"inserted_ids": list(arguments.get("memory_ids", [])), "updated_ids": [], "not_found_ids": []}
        return {"ok": True, "dry_run": True}

    def upload_kb_file(
        self,
        datapack_id: str,
        conversation_id: str,
        file_path: Path,
        agent_id: str = "rta_analyst",
    ) -> dict[str, Any]:
        raw = file_path.read_bytes()
        sha256_hex = hashlib.sha256(raw).hexdigest()
        head_b64 = base64.b64encode(raw[:3072]).decode("ascii")
        meta = self.call_tool(
            "knowledgebase_upload_document",
            {
                "datapack_id": datapack_id,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "filename": file_path.name,
                "size": len(raw),
                "content_hash": sha256_hex,
                "content_head_base64": head_b64,
            },
        )
        if self.budget.dry_run or meta.get("already_uploaded"):
            return scrub_data(meta)

        upload_url = str(meta.get("url", ""))
        if upload_url.startswith("/"):
            # Local Meko returns a relative /api/v1/... ticket URL.
            base_origin = self.rest_url.split("/api/v1")[0]
            upload_url = f"{base_origin}{upload_url}"
        fields = meta.get("fields") or {}
        headers = {"User-Agent": USER_AGENT}
        if self._token and upload_url.startswith(self.rest_url.split("/api/v1")[0]):
            headers["Authorization"] = f"Bearer {self._token}"
        files_payload = {"file": (file_path.name, raw, "text/markdown")}
        try:
            up_resp = self._session.post(
                upload_url,
                headers=headers,
                data=fields,
                files=files_payload,
                timeout=self.timeout_s,
            )
            if up_resp.status_code >= 400:
                raise MekoClientError(
                    f"KB multipart upload failed HTTP {up_resp.status_code}: {redact_secrets(up_resp.text[:200])}"
                )
        except requests.RequestException as exc:
            raise MekoClientError(f"KB upload error: {redact_secrets(str(exc))}") from None

        doc_key = meta.get("key")
        if doc_key:
            for _ in range(15):
                status = self.call_tool(
                    "knowledgebase_document_status",
                    {
                        "datapack_id": datapack_id,
                        "conversation_id": conversation_id,
                        "agent_id": agent_id,
                        "document_key": doc_key,
                    },
                )
                state = str(status.get("state") or status.get("document_status") or "").lower()
                if state in {"completed", "indexed", "ready"}:
                    return scrub_data(status)
                if state == "failed":
                    raise MekoClientError(f"KB indexing failed for {file_path.name}")
                time.sleep(0.25)
        return scrub_data(meta)

    def list_memories_rest(self, datapack_id: str, page_size: int = 100) -> dict[str, Any]:
        if self.budget.dry_run:
            return {"data": {"memories": []}}
        headers = {"User-Agent": USER_AGENT}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            resp = self._session.get(
                f"{self.rest_url}/memories",
                headers=headers,
                params={"datapack_id": datapack_id, "page_size": page_size},
                timeout=self.timeout_s,
            )
            resp.raise_for_status()
            return scrub_data(resp.json())
        except requests.RequestException as exc:
            raise MekoClientError(f"REST GET /memories failed: {redact_secrets(str(exc))}") from None

    def list_datapacks_rest(self) -> list[dict[str, Any]]:
        if self.budget.dry_run:
            return []
        headers = {"User-Agent": USER_AGENT}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            resp = self._session.get(
                f"{self.rest_url}/datapacks",
                headers=headers,
                timeout=self.timeout_s,
            )
            resp.raise_for_status()
            payload = scrub_data(resp.json())
            if isinstance(payload, list):
                return payload
            if isinstance(payload, dict):
                data = payload.get("data", payload)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    for key in ("items", "datapacks"):
                        if isinstance(data.get(key), list):
                            return list(data[key])
            return []
        except requests.RequestException as exc:
            raise MekoClientError(f"REST GET /datapacks failed: {redact_secrets(str(exc))}") from None


_SCHEMA_CACHE: dict[str, Any] | None = None


def _load_tool_schemas() -> dict[str, Any]:
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is None:
        schema_path = Path(__file__).resolve().parents[2] / "configs" / "meko_tool_schemas.json"
        if schema_path.is_file():
            _SCHEMA_CACHE = json.loads(schema_path.read_text(encoding="utf-8")).get("tools", {})
        else:
            _SCHEMA_CACHE = {}
    return _SCHEMA_CACHE


def _value_matches_json_type(value: Any, schema: dict[str, Any]) -> bool:
    if "anyOf" in schema:
        return any(_value_matches_json_type(value, sub) for sub in schema["anyOf"])
    t = schema.get("type")
    if t == "null":
        return value is None
    if t == "string":
        return isinstance(value, str)
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "boolean":
        return isinstance(value, bool)
    if t == "array":
        if not isinstance(value, list):
            return False
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            return all(_value_matches_json_type(item, item_schema) for item in value)
        return True
    if t == "object":
        return isinstance(value, dict)
    return True


def validate_tool_arguments(tool_name: str, arguments: dict[str, Any]) -> None:
    """Validate MCP tool arguments against configs/meko_tool_schemas.json."""
    schemas = _load_tool_schemas()
    schema = schemas.get(tool_name)
    if not schema:
        return
    required = schema.get("required", [])
    for req_key in required:
        if req_key not in arguments or arguments[req_key] is None:
            raise MekoClientError(
                f"Schema validation error on {tool_name}: missing required field {req_key!r}"
            )
    props = schema.get("properties", {})
    for key, val in arguments.items():
        if key not in props:
            raise MekoClientError(
                f"Schema validation error on {tool_name}: unexpected argument {key!r}"
            )
        if not _value_matches_json_type(val, props[key]):
            raise MekoClientError(
                f"Schema validation error on {tool_name}.{key}: invalid type {type(val).__name__} "
                f"for schema {props[key]}"
            )


@dataclass
class _FakeMemoryRecord:
    memory_id: str
    datapack_id: str
    conversation_id: str
    agent_id: str
    text: str
    metadata: dict[str, Any]
    promoted: bool = False


@dataclass
class RecordingFakeMekoClient(MekoClient):
    """In-memory Meko client that records every call for unit, leakage, and budget tests.

    Simulates semantic behavioral retrieval with cosine similarity on token/bigram features
    and models Meko's measured imperfect exact-ID retrieval (optional deterministic drop).
    """

    budget: BudgetGuard = field(default_factory=lambda: BudgetGuard(enforced=False))
    id_miss_rate: float = 0.20
    fail_on_quota_at: int | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)
    _datapacks: dict[str, dict[str, Any]] = field(default_factory=dict)
    _conversations: dict[str, dict[str, Any]] = field(default_factory=dict)
    _memories: dict[str, _FakeMemoryRecord] = field(default_factory=dict)
    _kb_chunks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    _artifacts: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__init__(budget=self.budget)

    @staticmethod
    def _features(text: str) -> dict[str, float]:
        tokens = TOKEN_RE.findall(text.lower())
        counts: dict[str, float] = {}
        for tok in tokens:
            if len(tok) <= 2:
                continue
            counts[tok] = counts.get(tok, 0.0) + 1.0
        for i in range(len(tokens) - 1):
            bg = f"{tokens[i]}|{tokens[i + 1]}"
            counts[bg] = counts.get(bg, 0.0) + 0.7
        return counts

    @staticmethod
    def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
        if not a or not b:
            return 0.0
        dot = sum(val * b.get(k, 0.0) for k, val in a.items())
        if dot <= 0.0:
            return 0.0
        na = math.sqrt(sum(v * v for v in a.values()))
        nb = math.sqrt(sum(v * v for v in b.values()))
        return dot / (na * nb) if na > 0 and nb > 0 else 0.0

    def _sim_score(self, query: str, text: str) -> float:
        # Strip exact random entity IDs partially to reflect measured semantic vs ID retrieval gap.
        q_clean = EXACT_ID_RE.sub("", query)
        t_clean = EXACT_ID_RE.sub("", text)
        base = self._cosine(self._features(q_clean), self._features(t_clean))
        q_ids = set(EXACT_ID_RE.findall(query.lower()))
        t_ids = set(EXACT_ID_RE.findall(text.lower()))
        if q_ids and (q_ids & t_ids):
            # Deterministic hash decides whether exact-ID lookup misses (models ~0.60 local ID recall).
            h = int(hashlib.sha256(f"{sorted(q_ids)}:{text[:32]}".encode()).hexdigest()[:8], 16)
            if (h % 100) >= int(self.id_miss_rate * 100):
                base = min(1.0, base + 0.35)
        return round(base, 4)

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        validate_tool_arguments(name, arguments)
        self.budget.check_and_record(name, amount=1)
        self.calls.append({"tool": name, "arguments": json.loads(json.dumps(arguments))})
        if self.fail_on_quota_at is not None and len(self.calls) >= self.fail_on_quota_at:
            raise QuotaLimitError("free_tier_limit_reached")

        if name == "datapack_list":
            return scrub_data(list(self._datapacks.values()))

        if name == "datapack_create":
            dp_name = str(arguments["name"])
            for dp in self._datapacks.values():
                if dp["datapack_name"] == dp_name:
                    return scrub_data(dp)
            dp_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"rta-fake-{dp_name}"))
            dp = {
                "datapack_id": dp_id,
                "datapack_name": dp_name,
                "datapack_owner_name": "Redacted Owner",
                "datapack_owner_email_id": "owner@example.test",
            }
            self._datapacks[dp_id] = dp
            return scrub_data(dp)

        if name == "conversation_create":
            cid = str(uuid.uuid4()).replace("-", "")
            self._conversations[cid] = {
                "id": cid,
                "datapack_id": arguments.get("datapack_id", ""),
                "agent_id": arguments.get("agent_id", ""),
                "title": arguments.get("title", ""),
                "messages": [],
            }
            return {"id": cid}

        if name == "conversation_add_message":
            cid = str(arguments["conversation_id"])
            conv = self._conversations.setdefault(cid, {"id": cid, "messages": []})
            msg_id = str(uuid.uuid4())
            conv["messages"].append(
                {
                    "message_id": msg_id,
                    "input": arguments.get("input", ""),
                    "output": arguments.get("output", ""),
                    "reasoning": arguments.get("reasoning", ""),
                    "plan": arguments.get("plan", ""),
                    "metadata": arguments.get("metadata", ""),
                }
            )
            return {"status": "accepted", "message_id": msg_id, "conversation_id": cid}

        if name == "memory_add":
            mem_id = str(uuid.uuid4())
            meta = arguments.get("metadata")
            parsed_meta = json.loads(meta) if isinstance(meta, str) else (meta or {})
            rec = _FakeMemoryRecord(
                memory_id=mem_id,
                datapack_id=str(arguments.get("datapack_id", "")),
                conversation_id=str(arguments.get("conversation_id", "")),
                agent_id=str(arguments.get("agent_id", "")),
                text=str(arguments.get("text", "")),
                metadata=parsed_meta,
            )
            self._memories[mem_id] = rec
            return {"results": [{"id": mem_id, "memory": rec.text, "event": "ADD"}]}

        if name == "memory_get_by_id":
            rec = self._memories.get(str(arguments["memory_id"]))
            if not rec:
                raise MekoClientError("not_found")
            return {"id": rec.memory_id, "memory": rec.text, "agent_id": rec.agent_id}

        if name == "memory_promote":
            inserted = []
            not_found = []
            dp_id = str(arguments.get("datapack_id", ""))
            for mid in arguments.get("memory_ids", []):
                rec = self._memories.get(str(mid))
                if rec and rec.datapack_id == dp_id:
                    rec.promoted = True
                    inserted.append(rec.memory_id)
                    self._kb_chunks.setdefault(dp_id, []).append(
                        {
                            "id": rec.memory_id,
                            "chunk_text": rec.text,
                            "document_id": rec.conversation_id,
                            "metadata_filters": {"source": "memory", "agent_id": rec.agent_id, "memory_id": rec.memory_id},
                        }
                    )
                else:
                    not_found.append(str(mid))
            return {"inserted_ids": inserted, "updated_ids": [], "not_found_ids": not_found}

        if name == "memory_search":
            dp_id = str(arguments.get("datapack_id", ""))
            query = str(arguments.get("query", ""))
            limit = int(arguments.get("limit", 5))
            scored = []
            for rec in self._memories.values():
                if rec.datapack_id != dp_id:
                    continue
                score = self._sim_score(query, rec.text)
                if score >= 0.2:
                    scored.append(
                        {
                            "id": rec.memory_id,
                            "memory": rec.text,
                            "score": score,
                            "raw_similarity_score": score,
                            "agent_id": rec.agent_id,
                            "promoted": rec.promoted,
                            "metadata": rec.metadata,
                        }
                    )
            scored.sort(key=lambda r: r["score"], reverse=True)
            return {"results": scored[:limit]}

        if name == "knowledgebase_search":
            dp_id = str(arguments.get("datapack_id", ""))
            query = str(arguments.get("query", ""))
            limit = int(arguments.get("limit", 3))
            scored = []
            for chunk in self._kb_chunks.get(dp_id, []):
                score = self._sim_score(query, chunk["chunk_text"])
                if score >= 0.12:
                    scored.append({**chunk, "rerank_score": score, "distance": round(1.0 - score, 4)})
            scored.sort(key=lambda r: r["rerank_score"], reverse=True)
            return {"results": scored[:limit], "count": len(scored[:limit])}

        if name == "context_search":
            dp_id = str(arguments.get("datapack_id", ""))
            query = str(arguments.get("query", ""))
            limit = int(arguments.get("limit", 8))
            mem_res = []
            for rec in self._memories.values():
                if rec.datapack_id != dp_id:
                    continue
                score = self._sim_score(query, rec.text)
                if score >= 0.15:
                    mem_res.append({"id": rec.memory_id, "memory": rec.text, "score": score, "agent_id": rec.agent_id})
            mem_res.sort(key=lambda r: r["score"], reverse=True)
            kb_res = []
            for chunk in self._kb_chunks.get(dp_id, []):
                score = self._sim_score(query, chunk["chunk_text"])
                if score >= 0.12:
                    kb_res.append({**chunk, "rerank_score": score})
            kb_res.sort(key=lambda r: r["rerank_score"], reverse=True)
            return {
                "results": {
                    "memory": mem_res[:limit],
                    "knowledge_base": kb_res[:limit],
                    "conversation": {"hits": []},
                }
            }

        if name == "artifact_put":
            raw = base64.b64decode(arguments["content_base64"])
            content_hash = hashlib.sha256(raw).hexdigest()
            rec = {
                "artifact_id": str(uuid.uuid4()),
                "content_hash": content_hash,
                "filename": arguments["filename"],
                "content_type": arguments["content_type"],
                "size_bytes": len(raw),
                "content_base64": arguments["content_base64"],
            }
            self._artifacts[content_hash] = rec
            return {k: v for k, v in rec.items() if k != "content_base64"}

        if name == "artifact_get":
            rec = self._artifacts.get(str(arguments["content_hash"]))
            if not rec:
                raise MekoClientError("ARTIFACT_NOT_FOUND")
            return dict(rec)

        if name == "selflearning_status":
            raise MekoClientError("tool not available in fake client")

        raise MekoClientError(f"Unknown tool: {name}")

    def upload_kb_file(
        self,
        datapack_id: str,
        conversation_id: str,
        file_path: Path,
        agent_id: str = "rta_analyst",
    ) -> dict[str, Any]:
        text = file_path.read_text(encoding="utf-8")
        self.calls.append(
            {
                "tool": "knowledgebase_upload_document",
                "arguments": {"datapack_id": datapack_id, "filename": file_path.name},
            }
        )
        chunks = [p.strip() for p in text.split("\n\n") if p.strip()]
        for idx, chunk in enumerate(chunks):
            self._kb_chunks.setdefault(datapack_id, []).append(
                {
                    "id": f"{file_path.stem}-{idx}",
                    "chunk_text": chunk,
                    "document_id": file_path.name,
                    "metadata_filters": {"source": "kb", "filename": file_path.name},
                }
            )
        return {"datapack_id": datapack_id, "filename": file_path.name, "state": "completed"}

    def list_memories_rest(self, datapack_id: str, page_size: int = 100) -> dict[str, Any]:
        mems = [
            {"id": r.memory_id, "data": r.text, "agent_id": r.agent_id}
            for r in self._memories.values()
            if r.datapack_id == datapack_id
        ]
        return {"data": {"memories": mems[:page_size]}}

    def get_conversation_turns(self) -> list[dict[str, Any]]:
        turns: list[dict[str, Any]] = []
        for conv in self._conversations.values():
            turns.extend(conv.get("messages", []))
        return turns
