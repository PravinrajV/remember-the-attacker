"""EntityStore tests verifying SQLite and Postgres backends produce identical results."""

from __future__ import annotations

import os

import pytest

from rta.entity_store import EntityStore, PostgresEntityStore, SQLiteEntityStore


def _exercise_store(store: EntityStore) -> tuple[dict, dict]:
    store.reset()
    store.add_signal("acct_a", "ip", "ip_10_1_2_3", "login", 2, "login risk", "ev_01", 100)
    store.add_signal("acct_a", "device", "dev_1111", "device", 3, "device risk", "ev_02", 120)
    store.add_signal("acct_b", "ip", "ip_10_1_2_3", "login", 2, "shared ip risk", "ev_03", 150)
    store.mark_confirmed_entities(
        [("ip", "ip_10_1_2_3"), ("payee", "payee_bad")],
        incident_ref="conf_0001",
        timestamp_min=160,
    )
    res_all = store.lookup_entity_signals(
        "acct_a", [("ip", "ip_10_1_2_3"), ("payee", "payee_bad")]
    )
    res_window = store.lookup_entity_signals(
        "acct_a", [("ip", "ip_10_1_2_3")], since_min=110
    )
    return res_all, res_window


def test_sqlite_entity_store_exact_joins() -> None:
    sq = SQLiteEntityStore(":memory:")
    res_all, res_window = _exercise_store(sq)
    sq.close()

    assert len(res_all["account_signals"]) == 2
    assert len(res_all["linked_entity_signals"]) == 1
    assert res_all["linked_entity_signals"][0]["account_id"] == "acct_b"
    assert len(res_all["confirmed_bad_entities"]) == 2
    assert len(res_window["account_signals"]) == 1
    assert res_window["account_signals"][0]["event_id"] == "ev_02"


def test_sqlite_and_postgres_entity_store_parity() -> None:
    pg_dsn = os.environ.get("RTA_PG_DSN", "").strip()
    if not pg_dsn:
        pytest.skip("RTA_PG_DSN not configured; set it to verify Postgres parity")

    sq = SQLiteEntityStore(":memory:")
    pg = PostgresEntityStore(pg_dsn, table_prefix="rta_unit_parity")
    try:
        sq_res = _exercise_store(sq)
        pg_res = _exercise_store(pg)
        assert sq_res == pg_res
    finally:
        sq.close()
        pg.close()
