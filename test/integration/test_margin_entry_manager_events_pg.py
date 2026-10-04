"""PLAN68 K07: an owner's margin entry leaves a source receipt in the same commit.

The receipt is the outbox row the manager inbox reads. These tests drive the real HTTP writers
and check that the receipt and the finance row commit or roll back together, that a sales
retry with the same key adds nothing, and that the receipt table keeps tenant isolation.
"""

from __future__ import annotations

import time
from datetime import date

import psycopg
import pytest
from src.domain.entities.source_event_receipt import source_payload_hash
from src.infrastructure.api import finance as finance_module
from src.infrastructure.persistence.source_event_receipts import (
    menu_cost_receipt_payload,
    sales_receipt_payload,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_TENANT_A, DB_TENANT_B
from test.integration.test_margin_manual_entry_pg import _DAY, _OWNER, _post_cost, _post_sale
from test.integration.test_margin_manual_entry_pg import entry_client as entry_client

pytestmark = pytest.mark.integration


def _receipts(pg_admin, where: str = "true", *params):
    return pg_admin.execute(
        f"SELECT * FROM agent_source_event_receipts WHERE {where} ORDER BY created_at",
        params,
    ).fetchall()


def test_a_menu_cost_save_leaves_one_pending_receipt(entry_client):
    client, pg_admin = entry_client
    response = _post_cost(client, "owner")
    assert response.status_code == 201, response.text
    row_id = response.json()["id"]

    [receipt] = _receipts(pg_admin)
    assert str(receipt["tenant_id"]) == DB_TENANT_A and str(receipt["store_id"]) == DB_STORE_A
    assert receipt["source"] == "finance.menu_costs"
    assert str(receipt["source_row_id"]) == row_id
    assert receipt["business_date"] == _DAY
    assert receipt["actor_ref"] == _OWNER
    assert receipt["status"] == "pending"
    assert (receipt["claim_generation"], receipt["attempts"]) == (0, 0)
    assert receipt["payload_hash"] == source_payload_hash(
        menu_cost_receipt_payload(
            menu_id="m1",
            name="아메리카노",
            unit_cost_krw=1200,
            sell_price_krw=4500,
            effective_from=_DAY,
        )
    )
    [cost] = pg_admin.execute("SELECT source FROM menu_costs WHERE id=%s", (row_id,)).fetchall()
    assert cost["source"] == "user_input", "the receipt does not change the source label"


def test_each_cost_history_row_gets_its_own_receipt(entry_client):
    client, pg_admin = entry_client
    first = _post_cost(client, "owner").json()["id"]
    second = _post_cost(client, "owner", unit_cost_krw=1300).json()["id"]
    rows = {str(r["source_row_id"]) for r in _receipts(pg_admin)}
    assert rows == {first, second}


def test_a_cost_effective_on_another_day_is_bound_to_that_day(entry_client):
    client, pg_admin = entry_client
    later = date(2026, 7, 20)
    assert _post_cost(client, "owner", effective_from=later.isoformat()).status_code == 201
    [receipt] = _receipts(pg_admin)
    assert receipt["business_date"] == later


def test_a_sales_save_leaves_one_receipt_and_a_retry_adds_nothing(entry_client):
    client, pg_admin = entry_client
    created = _post_sale(client, "owner")
    assert created.status_code == 201, created.text
    retried = _post_sale(client, "owner")
    assert retried.status_code == 200 and retried.json()["deduplicated"] is True

    [receipt] = _receipts(pg_admin)
    assert receipt["source"] == "finance.sales"
    assert str(receipt["source_row_id"]) == created.json()["id"]
    assert receipt["business_date"] == _DAY
    assert receipt["payload_hash"] == source_payload_hash(
        sales_receipt_payload(menu_id="m1", units_sold=10, business_date=_DAY)
    )
    [sale] = pg_admin.execute(
        "SELECT source FROM sales WHERE id=%s", (created.json()["id"],)
    ).fetchall()
    assert sale["source"] == "user_input", "the receipt does not change the source label"


def test_a_rejected_sales_save_leaves_no_receipt(entry_client):
    client, pg_admin = entry_client
    assert _post_sale(client, "owner").status_code == 201
    conflict = _post_sale(client, "owner", units_sold=11)
    assert conflict.status_code == 409
    invalid = _post_sale(client, "owner", idempotency_key="manual-sale-0002", units_sold=0)
    assert invalid.status_code == 422
    assert len(_receipts(pg_admin)) == 1


def test_a_denied_writer_leaves_no_receipt(entry_client):
    client, pg_admin = entry_client
    assert _post_cost(client, "staff").status_code == 403
    assert _post_sale(client, "staff").status_code == 403
    assert _post_cost(client, "other").status_code == 403
    assert _receipts(pg_admin) == []


def test_the_finance_row_and_the_receipt_roll_back_together(entry_client, monkeypatch):
    client, pg_admin = entry_client

    def broken(*_args, **_kwargs):
        raise RuntimeError("receipt write failed")

    monkeypatch.setattr(finance_module, "insert_source_receipt", broken)
    with pytest.raises(RuntimeError):
        _post_cost(client, "owner")
    with pytest.raises(RuntimeError):
        _post_sale(client, "owner")
    assert _receipts(pg_admin) == []
    assert pg_admin.execute("SELECT count(*) AS n FROM menu_costs").fetchone()["n"] == 0
    assert pg_admin.execute("SELECT count(*) AS n FROM sales").fetchone()["n"] == 0


@pytest.mark.security
def test_receipts_are_tenant_isolated_append_only_and_start_pending(entry_client, app_conn_factory):
    client, pg_admin = entry_client
    assert _post_cost(client, "owner").status_code == 201
    [receipt] = _receipts(pg_admin)

    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        assert conn.execute("SELECT count(*) FROM agent_source_event_receipts").fetchone()[0] == 0

    for statement, params, error in (
        (
            "DELETE FROM agent_source_event_receipts WHERE receipt_id=%s",
            (receipt["receipt_id"],),
            psycopg.errors.InsufficientPrivilege,
        ),
        (
            "UPDATE agent_source_event_receipts SET payload_hash=repeat('0',64) "
            "WHERE receipt_id=%s",
            (receipt["receipt_id"],),
            psycopg.errors.InsufficientPrivilege,
        ),
        (
            "UPDATE agent_source_event_receipts SET status='done',outcome='advanced' "
            "WHERE receipt_id=%s",
            (receipt["receipt_id"],),
            psycopg.errors.CheckViolation,
        ),
        (
            "INSERT INTO agent_source_event_receipts(tenant_id,receipt_id,store_id,source,"
            "source_row_id,business_date,actor_ref,payload_hash,status,claim_generation,"
            "attempts,available_at,created_at,updated_at) VALUES (%s,gen_random_uuid(),%s,"
            "'finance.sales',gen_random_uuid(),current_date,'x',repeat('0',64),'done',0,0,"
            "now(),now(),now())",
            (DB_TENANT_A, DB_STORE_A),
            psycopg.errors.InsufficientPrivilege,
        ),
    ):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            with pytest.raises(error):
                conn.execute(statement, params)


@pytest.mark.security
def test_the_receipt_trigger_holds_the_lease_rules_even_without_the_domain(
    entry_client, app_conn_factory
):
    client, pg_admin = entry_client
    assert _post_cost(client, "owner").status_code == 201
    [receipt] = _receipts(pg_admin)
    key = (receipt["receipt_id"],)

    def update(set_sql: str) -> None:
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A).apply(conn)
            conn.execute(
                f"UPDATE agent_source_event_receipts SET {set_sql} WHERE receipt_id=%s", key
            )

    claim = "status='processing',claim_generation=1,attempts=1,lease_owner='w',lease_until={until}"
    with pytest.raises(psycopg.errors.CheckViolation):
        update(claim.format(until="clock_timestamp()+interval '10 days'"))
    with pytest.raises(psycopg.errors.CheckViolation):
        update(claim.format(until="clock_timestamp()-interval '1 second'"))
    update(claim.format(until="clock_timestamp()+interval '1 second'"))
    with pytest.raises(psycopg.errors.CheckViolation):
        update(
            "status='pending',attempts=0,lease_owner=NULL,lease_until=NULL,"
            "available_at=clock_timestamp()-interval '1 second'"
        )
    time.sleep(1.2)
    with pytest.raises(psycopg.errors.CheckViolation):
        update("status='done',outcome='applied',lease_owner=NULL,lease_until=NULL")
    update("status='quarantined',error_code='attempt_limit',lease_owner=NULL,lease_until=NULL")
    [closed] = _receipts(pg_admin)
    assert (closed["status"], closed["error_code"]) == ("quarantined", "attempt_limit")
