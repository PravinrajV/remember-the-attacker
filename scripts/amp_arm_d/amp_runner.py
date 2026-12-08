"""Self-contained Arm D Postgres runner for Meko Cloud AMP Postgres (Windows 11 / pure Python).

Design constraints:
- Pure-Python driver (`pg8000`) so no C compiler is required on Windows 11.
- TLS defaults to `sslmode=require` (TLS encrypted, no CA verification) because
  measured Windows 11 tests showed `verify-full` fails without a Meko CA bundle
  while `sslmode=require` succeeds (PostgreSQL 18.2 on x86_64-pc-linux-gnu).
- Reads DSN from local git-ignored `dsn.json` or `RTA_AMP_DSN` / `RTA_PG_DSN`.
- NEVER logs or writes host, port, database, user, password, or raw DSN.
- Deletes `dsn.json` in a `finally:` block whenever a `dsn.json` file was read.
- Drops every table it creates in a `finally:` block.
- Batches per-event signal writes and combines the 3 per-event entity lookups
  into a single UNION ALL SELECT round trip to keep total WAN round trips modest
  at ~120 to 143 ms per query.
- Supports `--dry-run` mode that counts exact planned queries without connecting.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import statistics
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

# Ensure repo `src/` is importable when invoked directly from repo root or scripts/amp_arm_d/
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import numpy as np  # noqa: E402

from rta.agents import (  # noqa: E402
    DEFAULT_THRESHOLDS,
    DETECTOR_EVENT_MAP,
    IDENTITY_OR_MONEY_EVENTS,
    SCORERS,
    extract_entities,
    format_signal_sentence,
)
from rta.entity_store import SQLiteEntityStore  # noqa: E402
from rta.generator import HELDOUT_FAMILY, generate_world, world_events_sha256  # noqa: E402
from rta.scrub import redact_secrets, scrub_data  # noqa: E402

SAFE_TABLE_RE = re.compile(r"^[a-z0-9_]{1,48}$")
# Single source of truth from rta.agents (re-exported by rta.arms.DEFAULT_THRESHOLDS["D"])
ARM_D_STEP_UP_THRESHOLD, ARM_D_BLOCK_THRESHOLD = DEFAULT_THRESHOLDS["D"]
CONFIRMATION_DELAY_EVENTS = 25


def _scrub_error_text(text: str, sensitive_values: list[str]) -> str:
    """Redact secrets plus runtime DB user/host/database strings from any error text."""
    cleaned = redact_secrets(text)
    for val in sensitive_values:
        if val:
            cleaned = cleaned.replace(val, "[REDACTED]")
    return cleaned


def _bootstrap_ci(
    values: list[float],
    n_resamples: int = 2000,
    seed: int = 20261208,
) -> dict[str, float]:
    """Whole-seed bootstrap 95% confidence interval (matches src/rta/eval.py)."""
    if not values:
        return {"mean": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": 0}
    arr = np.asarray(values, dtype=np.float64)
    if len(arr) == 1:
        v = float(arr[0])
        return {"mean": round(v, 4), "ci_low": round(v, 4), "ci_high": round(v, 4), "n": 1}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(arr), size=(n_resamples, len(arr)))
    means = arr[idx].mean(axis=1)
    return {
        "mean": round(float(arr.mean()), 4),
        "ci_low": round(float(np.percentile(means, 2.5)), 4),
        "ci_high": round(float(np.percentile(means, 97.5)), 4),
        "n": len(values),
    }


@dataclass
class PgConnParams:
    """Parsed Postgres connection parameters (never serialized or logged)."""

    host: str
    port: int
    database: str
    user: str
    secret: str
    sslmode: str = "require"


def parse_dsn_string(dsn: str, default_sslmode: str = "require") -> PgConnParams:
    """Parse a postgresql:// URI into PgConnParams without logging any component."""
    parsed = urlparse(dsn.strip())
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ValueError("Unsupported DSN scheme; expected postgresql:// or postgres://")
    qs = parse_qs(parsed.query)
    sslmode = (qs.get("sslmode", [default_sslmode])[0] or default_sslmode).strip().lower()
    host = parsed.hostname or ""
    if not host:
        raise ValueError("DSN is missing hostname")
    port = int(parsed.port or 5432)
    database = unquote(parsed.path.lstrip("/")) or "postgres"
    user = unquote(parsed.username or "")
    secret_val = unquote(parsed.password or "")
    if not user:
        raise ValueError("DSN is missing username")
    return PgConnParams(
        host=host,
        port=port,
        database=database,
        user=user,
        secret=secret_val,
        sslmode=sslmode,
    )


def load_conn_params(
    dsn_file: Path | None,
    default_sslmode: str = "require",
) -> tuple[PgConnParams, Path | None]:
    """Load connection params from dsn.json (if found) or RTA_AMP_DSN / RTA_PG_DSN.

    Returns (params, dsn_file_to_delete_in_finally).
    """
    candidates: list[Path] = []
    if dsn_file is not None:
        candidates.append(dsn_file)
    else:
        candidates.append(Path(__file__).resolve().parent / "dsn.json")
        candidates.append(REPO_ROOT / "dsn.json")

    for candidate in candidates:
        if candidate.is_file():
            raw = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("dsn"):
                params = parse_dsn_string(str(raw["dsn"]), default_sslmode=default_sslmode)
                return params, candidate
            if isinstance(raw, dict) and raw.get("host"):
                params = PgConnParams(
                    host=str(raw["host"]),
                    port=int(raw.get("port", 5432)),
                    database=str(raw.get("database", "postgres")),
                    user=str(raw["user"]),
                    secret=str(raw.get("password", "")),
                    sslmode=str(raw.get("sslmode", default_sslmode)).lower(),
                )
                return params, candidate
            raise ValueError("dsn.json must contain either {'dsn': '...'} or {'host', 'user', ...}")

    env_dsn = os.environ.get("RTA_AMP_DSN", "").strip() or os.environ.get("RTA_PG_DSN", "").strip()
    if env_dsn:
        return parse_dsn_string(env_dsn, default_sslmode=default_sslmode), None

    raise RuntimeError(
        "No AMP Postgres DSN provided. Supply a local git-ignored dsn.json "
        "or set RTA_AMP_DSN in the environment."
    )


def build_ssl_context(sslmode: str) -> ssl.SSLContext | None:
    """Build SSLContext matching libpq sslmode semantics for pg8000."""
    mode = sslmode.strip().lower()
    if mode == "disable":
        return None
    if mode in {"require", "prefer", "allow"}:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    if mode == "verify-ca":
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        return ctx
    if mode == "verify-full":
        return ssl.create_default_context()
    raise ValueError(f"Unsupported sslmode: {sslmode!r}")


def parse_seeds_arg(seeds_spec: str) -> list[int]:
    """Parse seed specification like '101..130', '101..105', or '101,102,103'."""
    spec = seeds_spec.strip()
    if ".." in spec:
        left, right = spec.split("..", 1)
        start, end = int(left), int(right)
        if end < start:
            raise ValueError(f"Invalid seed range: {spec}")
        return list(range(start, end + 1))
    return [int(part.strip()) for part in spec.split(",") if part.strip()]


@dataclass
class QueryTelemetry:
    """Counts and per-category latencies (ms) for AMP Postgres round trips."""

    connect_ms: float | None = None
    ddl_queries: int = 0
    insert_queries: int = 0
    select_queries: int = 0
    drop_queries: int = 0
    version_queries: int = 0
    insert_latencies_ms: list[float] = field(default_factory=list)
    select_latencies_ms: list[float] = field(default_factory=list)
    ddl_latencies_ms: list[float] = field(default_factory=list)

    @property
    def total_queries(self) -> int:
        return (
            self.version_queries
            + self.ddl_queries
            + self.insert_queries
            + self.select_queries
            + self.drop_queries
        )

    def summarize(self) -> dict[str, Any]:
        def _stats(vals: list[float]) -> dict[str, float | int | None]:
            if not vals:
                return {"count": 0, "median_ms": None, "p90_ms": None, "mean_ms": None}
            ordered = sorted(vals)
            p90_idx = min(len(ordered) - 1, int(0.90 * (len(ordered) - 1)))
            return {
                "count": len(ordered),
                "median_ms": round(statistics.median(ordered), 2),
                "p90_ms": round(ordered[p90_idx], 2),
                "mean_ms": round(statistics.mean(ordered), 2),
            }

        return {
            "connect_ms": round(self.connect_ms, 2) if self.connect_ms is not None else None,
            "total_queries": self.total_queries,
            "by_type": {
                "version": self.version_queries,
                "ddl": self.ddl_queries,
                "insert": self.insert_queries,
                "select": self.select_queries,
                "drop": self.drop_queries,
            },
            "insert_latency": _stats(self.insert_latencies_ms),
            "select_latency": _stats(self.select_latencies_ms),
            "ddl_latency": _stats(self.ddl_latencies_ms),
        }


class BatchedPg8000EntityStore:
    """Low-round-trip Postgres EntityStore for Arm D using pure-Python pg8000.

    - Uses 1 multi-row INSERT per signal-producing event (instead of 3 to 4).
    - Uses 1 UNION ALL SELECT per identity/money lookup event (instead of 3).
    - Uses 1 multi-row INSERT ... ON CONFLICT DO NOTHING per confirmed incident.
    - Scopes rows by `seed` so only 4 DDL + 2 DROP statements run across all seeds.
    """

    def __init__(
        self,
        conn: Any | None,
        table_prefix: str,
        telemetry: QueryTelemetry,
        dry_run: bool = False,
    ) -> None:
        if not SAFE_TABLE_RE.match(table_prefix):
            raise ValueError(f"Unsafe table prefix: {table_prefix!r}")
        self._conn = conn
        self.signals_table = f"{table_prefix}_signals"
        self.confirmed_table = f"{table_prefix}_confirmed"
        self.telemetry = telemetry
        self.dry_run = dry_run
        self._tables_created = False
        self._pending_signals: list[tuple[int, str, str, str, str, int, str, str, int]] = []
        self._shadow = SQLiteEntityStore() if dry_run else None

    def _run(self, sql: str, category: str, **params: Any) -> list[list[Any]]:
        if category == "ddl":
            self.telemetry.ddl_queries += 1
        elif category == "insert":
            self.telemetry.insert_queries += 1
        elif category == "select":
            self.telemetry.select_queries += 1
        elif category == "drop":
            self.telemetry.drop_queries += 1
        elif category == "version":
            self.telemetry.version_queries += 1

        if self.dry_run or self._conn is None:
            return []

        t0 = time.perf_counter()
        rows = self._conn.run(sql, **params)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        if category == "insert":
            self.telemetry.insert_latencies_ms.append(elapsed_ms)
        elif category == "select":
            self.telemetry.select_latencies_ms.append(elapsed_ms)
        elif category == "ddl":
            self.telemetry.ddl_latencies_ms.append(elapsed_ms)
        return rows if rows is not None else []

    def fetch_server_version(self) -> str:
        if self.dry_run:
            self._run("SELECT version()", "version")
            return "dry-run (not connected)"
        rows = self._run("SELECT version()", "version")
        return str(rows[0][0]) if rows and rows[0] else "unknown"

    def init_schema(self) -> None:
        self._tables_created = True
        self._run(
            f"CREATE TABLE IF NOT EXISTS {self.signals_table} ("
            "id BIGSERIAL PRIMARY KEY, "
            "seed INTEGER NOT NULL, "
            "account_id TEXT NOT NULL, "
            "entity_type TEXT NOT NULL, "
            "entity_value TEXT NOT NULL, "
            "detector TEXT NOT NULL, "
            "risk_score INTEGER NOT NULL, "
            "summary TEXT NOT NULL, "
            "event_id TEXT NOT NULL, "
            "timestamp_min INTEGER NOT NULL)",
            "ddl",
        )
        self._run(
            f"CREATE INDEX IF NOT EXISTS {self.signals_table}_acct_idx "
            f"ON {self.signals_table} (seed, account_id, timestamp_min)",
            "ddl",
        )
        self._run(
            f"CREATE INDEX IF NOT EXISTS {self.signals_table}_ent_idx "
            f"ON {self.signals_table} (seed, entity_type, entity_value)",
            "ddl",
        )
        self._run(
            f"CREATE TABLE IF NOT EXISTS {self.confirmed_table} ("
            "seed INTEGER NOT NULL, "
            "entity_type TEXT NOT NULL, "
            "entity_value TEXT NOT NULL, "
            "incident_ref TEXT NOT NULL, "
            "confirmed_at_min INTEGER NOT NULL, "
            "PRIMARY KEY (seed, entity_type, entity_value, incident_ref))",
            "ddl",
        )

    def drop_tables(self) -> bool:
        """Drop temporary tables and return True only when both drops actually succeed."""
        if not self._tables_created:
            return True
        self._run(f"DROP TABLE IF EXISTS {self.signals_table}", "drop")
        self._run(f"DROP TABLE IF EXISTS {self.confirmed_table}", "drop")
        self._tables_created = False
        return True

    def add_signal_batch(
        self,
        seed: int,
        account_id: str,
        entities: list[tuple[str, str]],
        detector: str,
        risk_score: int,
        summary: str,
        event_id: str,
        timestamp_min: int,
    ) -> None:
        """Buffer signal rows and flush in one multi-row INSERT right before any SELECT."""
        clean_ents = [(et, ev) for et, ev in entities if ev]
        if not clean_ents:
            return
        if self._shadow is not None:
            for etype, evalue in clean_ents:
                self._shadow.add_signal(
                    account_id=account_id,
                    entity_type=etype,
                    entity_value=evalue,
                    detector=detector,
                    risk_score=risk_score,
                    summary=summary,
                    event_id=event_id,
                    timestamp_min=timestamp_min,
                )
        for etype, evalue in clean_ents:
            self._pending_signals.append(
                (
                    int(seed),
                    account_id,
                    etype,
                    evalue,
                    detector,
                    int(risk_score),
                    summary,
                    event_id,
                    int(timestamp_min),
                )
            )

    def flush_pending_signals(self) -> None:
        """Write all buffered signal rows in one multi-row INSERT (read-your-writes)."""
        if not self._pending_signals:
            return
        batch = self._pending_signals
        self._pending_signals = []
        placeholders: list[str] = []
        params: dict[str, Any] = {}
        for i, row in enumerate(batch):
            seed_v, acct, etype, evalue, det, score, summ, eid, ts = row
            placeholders.append(
                f"(:s_{i}, :a_{i}, :et_{i}, :ev_{i}, :d_{i}, :r_{i}, :sm_{i}, :e_{i}, :t_{i})"
            )
            params[f"s_{i}"] = seed_v
            params[f"a_{i}"] = acct
            params[f"et_{i}"] = etype
            params[f"ev_{i}"] = evalue
            params[f"d_{i}"] = det
            params[f"r_{i}"] = score
            params[f"sm_{i}"] = summ
            params[f"e_{i}"] = eid
            params[f"t_{i}"] = ts
        sql = (
            f"INSERT INTO {self.signals_table} "
            "(seed, account_id, entity_type, entity_value, detector, "
            "risk_score, summary, event_id, timestamp_min) VALUES "
            + ", ".join(placeholders)
        )
        self._run(sql, "insert", **params)

    def mark_confirmed_round_batch(
        self,
        seed: int,
        rows: list[tuple[str, str, str, int]],
    ) -> None:
        """Insert all confirmed bad entities for a completed round in 1 multi-row INSERT."""
        clean_rows = [(et, ev, ref, int(ts)) for et, ev, ref, ts in rows if ev]
        if not clean_rows:
            return
        if self._shadow is not None:
            for etype, evalue, ref, ts in clean_rows:
                self._shadow.mark_confirmed_entities([(etype, evalue)], ref, ts)
        placeholders: list[str] = []
        params: dict[str, Any] = {"seed": int(seed)}
        for i, (etype, evalue, ref, ts) in enumerate(clean_rows):
            placeholders.append(f"(:seed, :et_{i}, :ev_{i}, :ref_{i}, :ts_{i})")
            params[f"et_{i}"] = etype
            params[f"ev_{i}"] = evalue
            params[f"ref_{i}"] = ref
            params[f"ts_{i}"] = ts
        sql = (
            f"INSERT INTO {self.confirmed_table} "
            "(seed, entity_type, entity_value, incident_ref, confirmed_at_min) VALUES "
            + ", ".join(placeholders)
            + " ON CONFLICT DO NOTHING"
        )
        self._run(sql, "insert", **params)

    def combined_lookup(
        self,
        seed: int,
        account_id: str,
        entities: list[tuple[str, str]],
        since_min: int,
    ) -> tuple[set[str], bool, bool]:
        """Execute all 3 Arm D entity-store lookups in 1 single UNION ALL round trip.

        Flushes any buffered signal INSERTs first so read-your-writes semantics hold.
        Returns (prior_detectors_on_account, has_linked_entity_signal, has_confirmed_bad_entity).
        """
        self.flush_pending_signals()
        clean_ents = sorted({(et, ev) for et, ev in entities if ev})
        if self._shadow is not None:
            self._run("SELECT 1 /* dry-run combined lookup */", "select")
            res = self._shadow.lookup_entity_signals(account_id, clean_ents, since_min=since_min)
            return (
                {str(row["detector"]) for row in res["account_signals"]},
                bool(res["linked_entity_signals"]),
                bool(res["confirmed_bad_entities"]),
            )

        params: dict[str, Any] = {
            "seed": int(seed),
            "account_id": account_id,
            "since_min": int(since_min),
        }
        parts = [
            f"SELECT DISTINCT 'acct' AS kind, detector AS val "
            f"FROM {self.signals_table} "
            "WHERE seed = :seed AND account_id = :account_id AND timestamp_min >= :since_min"
        ]
        if clean_ents:
            conds = []
            for i, (etype, evalue) in enumerate(clean_ents):
                conds.append(f"(entity_type = :et_{i} AND entity_value = :ev_{i})")
                params[f"et_{i}"] = etype
                params[f"ev_{i}"] = evalue
            ent_where = " OR ".join(conds)
            parts.append(
                f"SELECT 'link' AS kind, '1' AS val FROM {self.signals_table} "
                f"WHERE seed = :seed AND account_id != :account_id AND ({ent_where}) "
                "LIMIT 1"
            )
            parts.append(
                f"SELECT 'conf' AS kind, '1' AS val FROM {self.confirmed_table} "
                f"WHERE seed = :seed AND ({ent_where}) "
                "LIMIT 1"
            )
        sql = " UNION ALL ".join(f"({p})" for p in parts)
        rows = self._run(sql, "select", **params)

        acct_detectors: set[str] = set()
        has_linked = False
        has_confirmed = False
        for kind, val in rows:
            if kind == "acct":
                acct_detectors.add(str(val))
            elif kind == "link":
                has_linked = True
            elif kind == "conf":
                has_confirmed = True
        return acct_detectors, has_linked, has_confirmed

    def reset_dry_shadow(self) -> None:
        if self._shadow is not None:
            self._shadow.reset()

    def close_shadow(self) -> None:
        if self._shadow is not None:
            self._shadow.close()
            self._shadow = None


def run_amp_seed(
    seed: int,
    store: BatchedPg8000EntityStore,
    n_customers: int = 300,
    target_events: int = 2000,
    verify_sqlite_parity: bool = True,
    confirmation_delay_events: int = CONFIRMATION_DELAY_EVENTS,
) -> dict[str, Any]:
    """Run the SQL entity-store half of Arm D for one seed against AMP Postgres.

    Uses DEFAULT_THRESHOLDS["D"] (3.8 / 4.6) and replay-lane confirmation delay
    (25 events after each incident's last event), matching src/rta/eval.py.
    Does not run Meko behavioral pattern memory; verifies 100% SQL parity against SQLiteEntityStore.
    """
    world = generate_world(seed=seed, n_customers=n_customers, target_events=target_events)
    if store.dry_run:
        store.reset_dry_shadow()

    step_up_thr = ARM_D_STEP_UP_THRESHOLD
    block_thr = ARM_D_BLOCK_THRESHOLD
    event_index_by_id = {ev["event_id"]: idx for idx, ev in enumerate(world.events)}
    confirm_schedule: dict[int, list[dict[str, Any]]] = {}
    for inc in world.ground_truth["incidents"]:
        last_eid = inc["event_ids"][-1]
        if last_eid in event_index_by_id:
            fire_idx = min(
                len(world.events) - 1,
                event_index_by_id[last_eid] + confirmation_delay_events,
            )
            confirm_schedule.setdefault(fire_idx, []).append(inc)

    parity_store = SQLiteEntityStore() if verify_sqlite_parity else None
    parity_mismatches = 0
    caught_event_ts: dict[str, int] = {}
    flagged_benign_accounts: set[str] = set()
    benign_accounts = set(world.ground_truth["benign_accounts"])
    q_before = store.telemetry.total_queries

    try:
        for idx, ev in enumerate(world.events):
            etype = str(ev["event_type"])
            acct = str(ev["account_id"])
            ts = int(ev["timestamp_min"])
            eid = str(ev["event_id"])
            entities = extract_entities(ev)

            for detector, handled_types in DETECTOR_EVENT_MAP.items():
                if etype not in handled_types:
                    continue

                local_score, cues = SCORERS[detector](ev)
                if local_score >= 2:
                    sentence = format_signal_sentence(detector, ev, cues)
                    store.add_signal_batch(
                        seed=seed,
                        account_id=acct,
                        entities=entities,
                        detector=detector,
                        risk_score=local_score,
                        summary=sentence,
                        event_id=eid,
                        timestamp_min=ts,
                    )
                    if parity_store is not None:
                        for etype_name, eval_str in entities:
                            parity_store.add_signal(
                                account_id=acct,
                                entity_type=etype_name,
                                entity_value=eval_str,
                                detector=detector,
                                risk_score=local_score,
                                summary=sentence,
                                event_id=eid,
                                timestamp_min=ts,
                            )

                entity_boost = 0.0
                parity_boost = 0.0
                if etype in IDENTITY_OR_MONEY_EVENTS and local_score >= 1:
                    since_min = max(0, ts - 180)
                    acct_dets, has_linked, has_confirmed = store.combined_lookup(
                        seed=seed,
                        account_id=acct,
                        entities=entities,
                        since_min=since_min,
                    )
                    if has_confirmed:
                        entity_boost += 3.5
                    if has_linked:
                        entity_boost += 1.0
                    other_dets = {d for d in acct_dets if d != detector}
                    if other_dets:
                        entity_boost += min(1.4, 0.7 * len(other_dets))

                    if parity_store is not None:
                        p_res = parity_store.lookup_entity_signals(
                            acct, entities, since_min=since_min
                        )
                        if p_res["confirmed_bad_entities"]:
                            parity_boost += 3.5
                        if p_res["linked_entity_signals"]:
                            parity_boost += 1.0
                        p_other = {
                            str(row["detector"])
                            for row in p_res["account_signals"]
                            if str(row["detector"]) != detector
                        }
                        if p_other:
                            parity_boost += min(1.4, 0.7 * len(p_other))

                composite = round(float(local_score) + entity_boost, 3)
                if composite >= block_thr:
                    action = "BLOCK"
                elif composite >= step_up_thr:
                    action = "STEP_UP"
                else:
                    action = "ALLOW"

                if parity_store is not None:
                    p_comp = round(float(local_score) + parity_boost, 3)
                    p_act = (
                        "BLOCK"
                        if p_comp >= block_thr
                        else ("STEP_UP" if p_comp >= step_up_thr else "ALLOW")
                    )
                    if p_act != action or abs(p_comp - composite) > 1e-6:
                        parity_mismatches += 1

                if action in {"STEP_UP", "BLOCK"}:
                    prev = caught_event_ts.get(eid)
                    if prev is None or ts < prev:
                        caught_event_ts[eid] = ts
                    if acct in benign_accounts:
                        flagged_benign_accounts.add(acct)

            # Delayed confirmation at exact replay-lane event lag (25 events)
            if idx in confirm_schedule:
                store.flush_pending_signals()
                conf_rows: list[tuple[str, str, str, int]] = []
                for inc in confirm_schedule[idx]:
                    ents = [(str(et), str(ei)) for et, ei in inc["entities_used"]]
                    for et, ei in ents:
                        conf_rows.append((et, ei, str(inc["attack_id"]), ts))
                    if parity_store is not None:
                        parity_store.mark_confirmed_entities(
                            ents,
                            incident_ref=str(inc["attack_id"]),
                            timestamp_min=ts,
                        )
                store.mark_confirmed_round_batch(seed=seed, rows=conf_rows)

        store.flush_pending_signals()
    finally:
        if parity_store is not None:
            parity_store.close()

    incidents = world.ground_truth["incidents"]
    event_ts_map = {e["event_id"]: int(e["timestamp_min"]) for e in world.events}
    caught_all = 0
    reuse_total = 0
    reuse_caught = 0
    rot_total = 0
    rot_caught = 0
    heldout_total = 0
    heldout_caught = 0
    lead_times: list[float] = []

    for inc in incidents:
        hit_times = [caught_event_ts[eid] for eid in inc["event_ids"] if eid in caught_event_ts]
        caught = len(hit_times) > 0
        if caught:
            caught_all += 1
            tx_ts = event_ts_map.get(inc["transfer_event_id"], hit_times[0])
            lead_times.append(max(0.0, float(tx_ts - min(hit_times))))
        if inc["tactic"] == "identifier_reuse":
            reuse_total += 1
            if caught:
                reuse_caught += 1
        else:
            rot_total += 1
            if caught:
                rot_caught += 1
        if inc["family"] == HELDOUT_FAMILY:
            heldout_total += 1
            if caught:
                heldout_caught += 1

    return {
        "seed": world.seed,
        "events_sha256": world_events_sha256(world.events),
        "overall_recall": caught_all / max(1, len(incidents)),
        "reuse_recall": reuse_caught / max(1, reuse_total),
        "rotation_recall": rot_caught / max(1, rot_total),
        "heldout_recall": (heldout_caught / heldout_total) if heldout_total > 0 else None,
        "benign_stepups_per_100": round(
            (len(flagged_benign_accounts) / max(1, len(benign_accounts))) * 100.0, 4
        ),
        "mean_lead_time_min": round(float(np.mean(lead_times)), 2) if lead_times else 0.0,
        "queries_sent": store.telemetry.total_queries - q_before,
        "sqlite_parity_mismatches": parity_mismatches,
    }


def run_amp_suite(
    seeds: list[int],
    dry_run: bool = False,
    dsn_file: Path | None = None,
    sslmode_override: str | None = None,
    out_path: Path = Path("results/amp_arm_d_results.json"),
) -> dict[str, Any]:
    """Execute Arm D's Postgres workload across the requested seeds with strict cleanup."""
    telemetry = QueryTelemetry()
    run_id = uuid.uuid4().hex[:8]
    table_prefix = f"rta_amp_{run_id}"
    dsn_to_delete: Path | None = None
    conn: Any | None = None
    store: BatchedPg8000EntityStore | None = None
    server_version = "dry-run (not connected)"
    per_seed: list[dict[str, Any]] = []
    tables_dropped_cleanly = False
    sensitive_vals: list[str] = []
    t_wall_start = time.perf_counter()

    try:
        if dry_run:
            store = BatchedPg8000EntityStore(
                conn=None,
                table_prefix=table_prefix,
                telemetry=telemetry,
                dry_run=True,
            )
            server_version = store.fetch_server_version()
            store.init_schema()
            for seed in seeds:
                per_seed.append(run_amp_seed(seed=seed, store=store, verify_sqlite_parity=True))
        else:
            import pg8000.native  # noqa: PLC0415

            default_ssl = sslmode_override or "require"
            params, dsn_to_delete = load_conn_params(dsn_file=dsn_file, default_sslmode=default_ssl)
            sensitive_vals = [params.user, params.host, params.secret, params.database]
            effective_sslmode = sslmode_override or params.sslmode
            ssl_ctx = build_ssl_context(effective_sslmode)

            t0 = time.perf_counter()
            conn_kwargs: dict[str, Any] = {
                "user": params.user,
                "password": params.secret,
                "host": params.host,
                "port": params.port,
                "database": params.database,
                "ssl_context": ssl_ctx,
                "timeout": 30.0,
            }
            try:
                conn = pg8000.native.Connection(**conn_kwargs)
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(_scrub_error_text(f"AMP Postgres connection failed: {exc}", sensitive_vals)) from None
            finally:
                conn_kwargs.clear()
                params.secret = ""
                params.host = ""
                params.user = ""

            telemetry.connect_ms = (time.perf_counter() - t0) * 1000.0
            store = BatchedPg8000EntityStore(
                conn=conn,
                table_prefix=table_prefix,
                telemetry=telemetry,
                dry_run=False,
            )
            server_version = store.fetch_server_version()
            store.init_schema()
            for seed in seeds:
                per_seed.append(run_amp_seed(seed=seed, store=store, verify_sqlite_parity=True))
    finally:
        if store is not None:
            try:
                tables_dropped_cleanly = bool(store.drop_tables())
            except Exception as exc:  # noqa: BLE001
                tables_dropped_cleanly = False
                print(
                    f"Warning: cleanup drop_tables failed: {_scrub_error_text(str(exc), sensitive_vals)}",
                    file=sys.stderr,
                )
            store.close_shadow()
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
        if dsn_to_delete is not None and dsn_to_delete.exists():
            try:
                dsn_to_delete.unlink()
            except Exception as exc:  # noqa: BLE001
                print(
                    f"Warning: failed to delete dsn.json: {_scrub_error_text(str(exc), sensitive_vals)}",
                    file=sys.stderr,
                )

    wall_seconds = round(time.perf_counter() - t_wall_start, 2)
    q_summary = telemetry.summarize()
    est_seconds_at_measured_amp = round(
        (q_summary["by_type"]["insert"] + q_summary["by_type"]["ddl"] + q_summary["by_type"]["drop"])
        * 0.143
        + (q_summary["by_type"]["select"] + q_summary["by_type"]["version"]) * 0.120
        + 0.376,
        1,
    )

    summary = {
        "mode": "dry_run" if dry_run else "amp_live",
        "driver": "pg8000 (pure Python)",
        "arm_scope": (
            "SQL entity-store half of Arm D ONLY (no Meko behavioral memory; "
            "measures AMP Postgres connectivity, latency, query counts, and SQLite parity)"
        ),
        "thresholds": {
            "step_up": ARM_D_STEP_UP_THRESHOLD,
            "block": ARM_D_BLOCK_THRESHOLD,
            "confirmation_delay_events": CONFIRMATION_DELAY_EVENTS,
        },
        "seeds": seeds,
        "n_seeds": len(seeds),
        "matches_preregistration_sealed_split": seeds == list(range(101, 131)),
        "server_version": server_version,
        "wall_seconds": wall_seconds,
        "estimated_amp_wall_seconds": est_seconds_at_measured_amp,
        "tables_dropped_cleanly": tables_dropped_cleanly,
        "dsn_file_deleted": bool(dsn_to_delete is not None and not dsn_to_delete.exists()),
        "total_sqlite_parity_mismatches": sum(
            int(m["sqlite_parity_mismatches"]) for m in per_seed
        ),
        "queries": q_summary,
        "metrics_postgres_side": {
            "overall_recall": _bootstrap_ci([float(m["overall_recall"]) for m in per_seed]),
            "reuse_recall": _bootstrap_ci([float(m["reuse_recall"]) for m in per_seed]),
            "rotation_recall": _bootstrap_ci([float(m["rotation_recall"]) for m in per_seed]),
            "heldout_recall": (
                _bootstrap_ci(
                    [float(m["heldout_recall"]) for m in per_seed if m["heldout_recall"] is not None]
                )
                if any(m["heldout_recall"] is not None for m in per_seed)
                else None
            ),
            "benign_stepups_per_100": _bootstrap_ci(
                [float(m["benign_stepups_per_100"]) for m in per_seed]
            ),
            "mean_lead_time_min": _bootstrap_ci([float(m["mean_lead_time_min"]) for m in per_seed]),
        },
        "per_seed": per_seed,
    }

    scrubbed = scrub_data(summary)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        redact_secrets(json.dumps(scrubbed, indent=2, sort_keys=True)) + "\n",
        encoding="utf-8",
    )
    return scrubbed


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run Arm D Postgres side against Meko Cloud AMP Postgres (or dry-run query count)"
    )
    parser.add_argument(
        "--seeds",
        default="101..130",
        help="Seed range or comma list (default: 101..130, full pre-registered sealed split)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Count exact planned SQL queries without connecting to Postgres",
    )
    parser.add_argument(
        "--dsn-file",
        type=Path,
        default=None,
        help="Path to local git-ignored dsn.json (deleted in finally block after read)",
    )
    parser.add_argument(
        "--sslmode",
        choices=["require", "verify-ca", "verify-full", "disable"],
        default=None,
        help="Override TLS mode (default: require, matching AMP without CA bundle)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("results/amp_arm_d_results.json"),
        help="Path for scrubbed output JSON (contains no host, user, or password)",
    )
    args = parser.parse_args()

    seeds = parse_seeds_arg(args.seeds)
    try:
        result = run_amp_suite(
            seeds=seeds,
            dry_run=args.dry_run,
            dsn_file=args.dsn_file,
            sslmode_override=args.sslmode,
            out_path=args.out,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {redact_secrets(str(exc))}", file=sys.stderr)
        sys.exit(1)

    print(
        json.dumps(
            {
                "mode": result["mode"],
                "n_seeds": result["n_seeds"],
                "server_version": result["server_version"],
                "total_queries": result["queries"]["total_queries"],
                "by_type": result["queries"]["by_type"],
                "insert_latency": result["queries"]["insert_latency"],
                "select_latency": result["queries"]["select_latency"],
                "estimated_amp_wall_seconds": result["estimated_amp_wall_seconds"],
                "wall_seconds": result["wall_seconds"],
                "total_sqlite_parity_mismatches": result["total_sqlite_parity_mismatches"],
                "tables_dropped_cleanly": result["tables_dropped_cleanly"],
                "dsn_file_deleted": result["dsn_file_deleted"],
                "out_path": str(args.out),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
