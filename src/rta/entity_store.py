"""SQL entity store interface with identical SQLite (Arm C) and Postgres (Arm D) backends."""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from typing import Any


class EntityStore(ABC):
    """Exact-key entity fact and signal store shared by Arm C (SQLite) and Arm D (Postgres)."""

    @abstractmethod
    def reset(self) -> None:
        """Clear all rows for a fresh world run."""

    @abstractmethod
    def add_signal(
        self,
        account_id: str,
        entity_type: str,
        entity_value: str,
        detector: str,
        risk_score: int,
        summary: str,
        event_id: str,
        timestamp_min: int,
    ) -> None:
        """Store a risk signal linked to an account and an entity identifier."""

    @abstractmethod
    def mark_confirmed_entities(
        self,
        entities: list[tuple[str, str]],
        incident_ref: str,
        timestamp_min: int,
    ) -> None:
        """Mark exact identifiers linked to a delayed confirmed incident."""

    @abstractmethod
    def lookup_entity_signals(
        self,
        account_id: str,
        entity_pairs: list[tuple[str, str]],
        since_min: int | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Return exact matches for account signals, cross-account entity signals, and confirmed bad IDs."""

    @abstractmethod
    def close(self) -> None:
        """Close underlying database connection."""


class SQLiteEntityStore(EntityStore):
    """SQLite backend used by Arm C (table only)."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._conn = sqlite3.connect(db_path)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS entity_signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_value TEXT NOT NULL,
                detector TEXT NOT NULL,
                risk_score INTEGER NOT NULL,
                summary TEXT NOT NULL,
                event_id TEXT NOT NULL,
                timestamp_min INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_sig_account ON entity_signals(account_id, timestamp_min);
            CREATE INDEX IF NOT EXISTS idx_sig_entity ON entity_signals(entity_type, entity_value);

            CREATE TABLE IF NOT EXISTS confirmed_entities (
                entity_type TEXT NOT NULL,
                entity_value TEXT NOT NULL,
                incident_ref TEXT NOT NULL,
                confirmed_at_min INTEGER NOT NULL,
                PRIMARY KEY (entity_type, entity_value, incident_ref)
            );
            CREATE INDEX IF NOT EXISTS idx_conf_entity ON confirmed_entities(entity_type, entity_value);
            """
        )
        self._conn.commit()

    def reset(self) -> None:
        cur = self._conn.cursor()
        cur.execute("DELETE FROM entity_signals")
        cur.execute("DELETE FROM confirmed_entities")
        self._conn.commit()

    def add_signal(
        self,
        account_id: str,
        entity_type: str,
        entity_value: str,
        detector: str,
        risk_score: int,
        summary: str,
        event_id: str,
        timestamp_min: int,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO entity_signals
                (account_id, entity_type, entity_value, detector, risk_score, summary, event_id, timestamp_min)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (account_id, entity_type, entity_value, detector, int(risk_score), summary, event_id, int(timestamp_min)),
        )
        self._conn.commit()

    def mark_confirmed_entities(
        self,
        entities: list[tuple[str, str]],
        incident_ref: str,
        timestamp_min: int,
    ) -> None:
        for etype, evalue in entities:
            if not evalue:
                continue
            self._conn.execute(
                """
                INSERT OR IGNORE INTO confirmed_entities
                    (entity_type, entity_value, incident_ref, confirmed_at_min)
                VALUES (?, ?, ?, ?)
                """,
                (etype, evalue, incident_ref, int(timestamp_min)),
            )
        self._conn.commit()

    def lookup_entity_signals(
        self,
        account_id: str,
        entity_pairs: list[tuple[str, str]],
        since_min: int | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        cur = self._conn.cursor()
        if since_min is not None:
            cur.execute(
                """
                SELECT account_id, entity_type, entity_value, detector, risk_score, summary, event_id, timestamp_min
                FROM entity_signals
                WHERE account_id = ? AND timestamp_min >= ?
                ORDER BY timestamp_min ASC, event_id ASC, entity_type ASC
                """,
                (account_id, int(since_min)),
            )
        else:
            cur.execute(
                """
                SELECT account_id, entity_type, entity_value, detector, risk_score, summary, event_id, timestamp_min
                FROM entity_signals
                WHERE account_id = ?
                ORDER BY timestamp_min ASC, event_id ASC, entity_type ASC
                """,
                (account_id,),
            )
        account_signals = [dict(row) for row in cur.fetchall()]

        linked_signals: list[dict[str, Any]] = []
        confirmed_bad: list[dict[str, Any]] = []
        seen_linked: set[tuple[str, str, str]] = set()
        seen_conf: set[tuple[str, str, str]] = set()

        for etype, evalue in sorted(set(entity_pairs)):
            if not evalue:
                continue
            cur.execute(
                """
                SELECT account_id, entity_type, entity_value, detector, risk_score, summary, event_id, timestamp_min
                FROM entity_signals
                WHERE entity_type = ? AND entity_value = ? AND account_id != ?
                ORDER BY timestamp_min ASC, event_id ASC
                """,
                (etype, evalue, account_id),
            )
            for row in cur.fetchall():
                d = dict(row)
                key = (d["event_id"], d["entity_type"], d["entity_value"])
                if key not in seen_linked:
                    seen_linked.add(key)
                    linked_signals.append(d)

            cur.execute(
                """
                SELECT entity_type, entity_value, incident_ref, confirmed_at_min
                FROM confirmed_entities
                WHERE entity_type = ? AND entity_value = ?
                ORDER BY confirmed_at_min ASC, incident_ref ASC
                """,
                (etype, evalue),
            )
            for row in cur.fetchall():
                d = dict(row)
                key = (d["entity_type"], d["entity_value"], d["incident_ref"])
                if key not in seen_conf:
                    seen_conf.add(key)
                    confirmed_bad.append(d)

        return {
            "account_signals": account_signals,
            "linked_entity_signals": linked_signals,
            "confirmed_bad_entities": confirmed_bad,
        }

    def close(self) -> None:
        self._conn.close()


class PostgresEntityStore(EntityStore):
    """PostgreSQL backend used by Arm D (local Postgres stand-in via RTA_PG_DSN)."""

    def __init__(self, dsn: str, table_prefix: str = "rta") -> None:
        import psycopg
        from psycopg.rows import dict_row

        if not table_prefix.replace("_", "").isalnum():
            raise ValueError("table_prefix must be alphanumeric/underscore")
        self._sig_table = f"{table_prefix}_entity_signals"
        self._conf_table = f"{table_prefix}_confirmed_entities"
        self._conn = psycopg.connect(dsn, row_factory=dict_row, autocommit=True)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self._sig_table} (
                    id SERIAL PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    entity_type TEXT NOT NULL,
                    entity_value TEXT NOT NULL,
                    detector TEXT NOT NULL,
                    risk_score INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    timestamp_min INTEGER NOT NULL
                )
                """
            )
            cur.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{self._sig_table}_acct "
                f"ON {self._sig_table}(account_id, timestamp_min)"
            )
            cur.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{self._sig_table}_ent "
                f"ON {self._sig_table}(entity_type, entity_value)"
            )
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self._conf_table} (
                    entity_type TEXT NOT NULL,
                    entity_value TEXT NOT NULL,
                    incident_ref TEXT NOT NULL,
                    confirmed_at_min INTEGER NOT NULL,
                    PRIMARY KEY (entity_type, entity_value, incident_ref)
                )
                """
            )
            cur.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{self._conf_table}_ent "
                f"ON {self._conf_table}(entity_type, entity_value)"
            )

    def reset(self) -> None:
        with self._conn.cursor() as cur:
            cur.execute(f"TRUNCATE TABLE {self._sig_table}, {self._conf_table} RESTART IDENTITY")

    def add_signal(
        self,
        account_id: str,
        entity_type: str,
        entity_value: str,
        detector: str,
        risk_score: int,
        summary: str,
        event_id: str,
        timestamp_min: int,
    ) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                INSERT INTO {self._sig_table}
                    (account_id, entity_type, entity_value, detector, risk_score, summary, event_id, timestamp_min)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (account_id, entity_type, entity_value, detector, int(risk_score), summary, event_id, int(timestamp_min)),
            )

    def mark_confirmed_entities(
        self,
        entities: list[tuple[str, str]],
        incident_ref: str,
        timestamp_min: int,
    ) -> None:
        with self._conn.cursor() as cur:
            for etype, evalue in entities:
                if not evalue:
                    continue
                cur.execute(
                    f"""
                    INSERT INTO {self._conf_table}
                        (entity_type, entity_value, incident_ref, confirmed_at_min)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (etype, evalue, incident_ref, int(timestamp_min)),
                )

    def lookup_entity_signals(
        self,
        account_id: str,
        entity_pairs: list[tuple[str, str]],
        since_min: int | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        with self._conn.cursor() as cur:
            if since_min is not None:
                cur.execute(
                    f"""
                    SELECT account_id, entity_type, entity_value, detector, risk_score, summary, event_id, timestamp_min
                    FROM {self._sig_table}
                    WHERE account_id = %s AND timestamp_min >= %s
                    ORDER BY timestamp_min ASC, event_id ASC, entity_type ASC
                    """,
                    (account_id, int(since_min)),
                )
            else:
                cur.execute(
                    f"""
                    SELECT account_id, entity_type, entity_value, detector, risk_score, summary, event_id, timestamp_min
                    FROM {self._sig_table}
                    WHERE account_id = %s
                    ORDER BY timestamp_min ASC, event_id ASC, entity_type ASC
                    """,
                    (account_id,),
                )
            account_signals = [dict(row) for row in cur.fetchall()]

            linked_signals: list[dict[str, Any]] = []
            confirmed_bad: list[dict[str, Any]] = []
            seen_linked: set[tuple[str, str, str]] = set()
            seen_conf: set[tuple[str, str, str]] = set()

            for etype, evalue in sorted(set(entity_pairs)):
                if not evalue:
                    continue
                cur.execute(
                    f"""
                    SELECT account_id, entity_type, entity_value, detector, risk_score, summary, event_id, timestamp_min
                    FROM {self._sig_table}
                    WHERE entity_type = %s AND entity_value = %s AND account_id != %s
                    ORDER BY timestamp_min ASC, event_id ASC
                    """,
                    (etype, evalue, account_id),
                )
                for row in cur.fetchall():
                    d = dict(row)
                    key = (d["event_id"], d["entity_type"], d["entity_value"])
                    if key not in seen_linked:
                        seen_linked.add(key)
                        linked_signals.append(d)

                cur.execute(
                    f"""
                    SELECT entity_type, entity_value, incident_ref, confirmed_at_min
                    FROM {self._conf_table}
                    WHERE entity_type = %s AND entity_value = %s
                    ORDER BY confirmed_at_min ASC, incident_ref ASC
                    """,
                    (etype, evalue),
                )
                for row in cur.fetchall():
                    d = dict(row)
                    key = (d["entity_type"], d["entity_value"], d["incident_ref"])
                    if key not in seen_conf:
                        seen_conf.add(key)
                        confirmed_bad.append(d)

        return {
            "account_signals": account_signals,
            "linked_entity_signals": linked_signals,
            "confirmed_bad_entities": confirmed_bad,
        }

    def close(self) -> None:
        self._conn.close()
