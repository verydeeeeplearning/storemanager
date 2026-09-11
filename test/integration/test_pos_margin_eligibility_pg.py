"""POS quarantine markers must not contaminate store or HQ margin aggregates."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_DAY = date(2026, 9, 10)
_NOW = datetime(2026, 9, 10, 12, tzinfo=UTC)
_OWNER = "pos-quality-owner"
_STORE_PEER = "a9000000-0000-4000-8000-000000000001"


def _insert_cost(admin, *, store_id: str, menu_id: str, price: int, cost: int) -> None:
    admin.execute(
        "INSERT INTO menu_costs("
        "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
        "basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,true,'menu_cost','user_input','test',%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            store_id,
            menu_id,
            menu_id,
            cost,
            price,
            _DAY,
            _NOW,
        ),
    )


def _insert_sale(
    admin,
    *,
    store_id: str,
    sale_id: str,
    menu_id: str,
    units: int,
    source: str,
    raw_payload_ref: str | None,
) -> None:
    admin.execute(
        "INSERT INTO sales("
        "id,tenant_id,store_id,sold_at,menu_id,qty,units_sold,amount,source,"
        "source_row_id,business_date,raw_payload_ref,ingested_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            sale_id,
            DB_TENANT_A,
            store_id,
            _NOW,
            menu_id,
            units,
            units,
            0,
            source,
            f"source:{sale_id}",
            _DAY,
            raw_payload_ref,
            _NOW,
        ),
    )


def _insert_marker(
    admin,
    *,
    store_id: str,
    event_id: str,
    payload_ref: str,
    status: str,
) -> None:
    admin.execute(
        "INSERT INTO pos_webhook_events("
        "id,tenant_id,store_id,provider,provider_event_id,signature_verified,"
        "payload_ref,quality_score,row_count,downstream_status,received_at) "
        "VALUES (%s,%s,%s,'tossplace',%s,true,%s,%s,1,%s,%s)",
        (str(uuid4()), DB_TENANT_A, store_id, event_id, payload_ref, 1.0, status, _NOW),
    )


@pytest.fixture
def quality_client(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'quality')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES "
        "(%s,%s,'primary','STORE_ACTIVE'),(%s,%s,'peer','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A, _STORE_PEER, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )

    _insert_cost(pg_admin, store_id=DB_STORE_A, menu_id="verified", price=1000, cost=400)
    _insert_cost(pg_admin, store_id=DB_STORE_A, menu_id="manual", price=2000, cost=800)
    _insert_cost(pg_admin, store_id=DB_STORE_A, menu_id="quarantined", price=9000, cost=100)
    _insert_sale(
        pg_admin,
        store_id=DB_STORE_A,
        sale_id="99000000-0000-4000-8000-000000000001",
        menu_id="verified",
        units=2,
        source="tossplace",
        raw_payload_ref="payload://quality/verified",
    )
    _insert_sale(
        pg_admin,
        store_id=DB_STORE_A,
        sale_id="99000000-0000-4000-8000-000000000002",
        menu_id="manual",
        units=3,
        source="user_input",
        raw_payload_ref=None,
    )
    _insert_sale(
        pg_admin,
        store_id=DB_STORE_A,
        sale_id="99000000-0000-4000-8000-000000000003",
        menu_id="quarantined",
        units=50,
        source="tossplace",
        raw_payload_ref="payload://quality/quarantined",
    )
    _insert_marker(
        pg_admin,
        store_id=DB_STORE_A,
        event_id="quality-verified",
        payload_ref="payload://quality/verified",
        status="ready",
    )
    _insert_marker(
        pg_admin,
        store_id=DB_STORE_A,
        event_id="quality-quarantined",
        payload_ref="payload://quality/quarantined",
        status="user_input_required",
    )

    _insert_cost(pg_admin, store_id=_STORE_PEER, menu_id="peer-low", price=1000, cost=100)
    _insert_sale(
        pg_admin,
        store_id=_STORE_PEER,
        sale_id="99000000-0000-4000-8000-000000000004",
        menu_id="peer-low",
        units=100,
        source="tossplace",
        raw_payload_ref="payload://quality/peer-low",
    )
    _insert_marker(
        pg_admin,
        store_id=_STORE_PEER,
        event_id="quality-peer-low",
        payload_ref="payload://quality/peer-low",
        status="user_input_required",
    )

    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: identity,
            finance_service=PostgresFinanceService(app_conn_factory, clock=lambda: _NOW),
        )
    )


def _get(client: TestClient):
    return client.get(
        "/v1/finance/margins",
        headers={"Authorization": "Bearer owner"},
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )


def test_quarantined_pos_rows_are_excluded_but_verified_and_manual_rows_remain(quality_client):
    response = _get(quality_client)

    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["calculation_status"] == "partial"
    assert data["total_sales_krw"] == 8_000
    assert data["total_direct_ingredient_cost_krw"] == 3_200
    assert data["total_direct_cost_margin_krw"] == 4_800
    assert {line["menu_id"] for line in data["lines"]} == {"verified", "manual"}
    assert "quarantined" not in response.text
    assert "sales.row:99000000-0000-4000-8000-000000000003.pos_quality" in data["missing_fields"]
    assert data["input_completeness_ratio"] == pytest.approx(2 / 3, abs=1e-6)


def test_quarantined_peer_does_not_enter_hq_peer_baseline(quality_client):
    response = _get(quality_client)

    assert response.status_code == 200, response.text
    assert response.json()["data"]["peer_baseline"] is None
