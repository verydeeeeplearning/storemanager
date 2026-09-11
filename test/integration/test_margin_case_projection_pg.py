"""F05 explicit observation write boundary and high-impact ManagerCase projection."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_DAY = date(2026, 7, 14)
_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_OWNER = "f05-owner"


@pytest.fixture
def observation_client(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES (%s,%s,'A','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A),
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
    for index, (menu_id, cost, price, units) in enumerate(
        (("healthy", 2_000, 8_000, 2), ("loss", 9_000, 8_000, 3)),
        start=1,
    ):
        pg_admin.execute(
            "INSERT INTO menu_costs("
            "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
            "basis_kind,source,effective_from,created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,true,'recipe','user_input',%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                menu_id,
                menu_id,
                cost,
                price,
                _DAY,
                _NOW - timedelta(hours=1),
            ),
        )
        pg_admin.execute(
            "INSERT INTO sales("
            "id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
            "source_row_id,business_date,ingested_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'csv',%s,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                _NOW - timedelta(hours=2),
                menu_id,
                units,
                price * units,
                units,
                f"row-{index}",
                _DAY,
                _NOW - timedelta(hours=1),
            ),
        )

    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    service = PostgresFinanceService(
        app_conn_factory,
        clock=lambda: _NOW,
        stale_after=timedelta(hours=24),
    )
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: identity,
            finance_service=service,
        )
    )
    return client, pg_admin


def _get(client: TestClient):
    return client.get(
        "/v1/finance/margins",
        headers={"Authorization": "Bearer owner"},
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )


def _observe(client: TestClient, key: str):
    return client.post(
        "/v1/finance/margin-observations",
        headers={"Authorization": "Bearer owner"},
        json={
            "store_id": DB_STORE_A,
            "business_date": _DAY.isoformat(),
            "idempotency_key": key,
        },
    )


def test_margin_get_is_pure_read_and_never_creates_snapshot_or_case(observation_client):
    client, admin = observation_client

    assert _get(client).status_code == 200
    assert _get(client).status_code == 200

    assert admin.execute("SELECT count(*) AS count FROM margin_snapshots").fetchone()["count"] == 0
    assert admin.execute("SELECT count(*) AS count FROM margin_exceptions").fetchone()["count"] == 0
    assert admin.execute("SELECT count(*) AS count FROM manager_cases").fetchone()["count"] == 0


def test_observation_is_append_only_idempotent_and_projects_only_high_impact(
    observation_client,
):
    client, admin = observation_client

    created = _observe(client, "f05:observation:2026-07-14")

    assert created.status_code == 200, created.text
    body = created.json()
    assert body["ruleset_version"] == "f05.margin-observation.v1"
    assert body["effect_capability"] == "INTERNAL_WRITE"
    assert body["approval_created"] is False
    assert body["outbox_created"] is False
    assert body["receipt_created"] is False
    assert body["external_effect_count"] == 0
    assert body["deduplicated"] is False
    assert [(item["type"], item["high_impact"]) for item in body["exceptions"]] == [
        ("negative_margin", True)
    ]
    assert len(body["projected_case_ids"]) == 1

    replay = _observe(client, "f05:observation:2026-07-14")
    assert replay.status_code == 200
    assert replay.json()["snapshot_id"] == body["snapshot_id"]
    assert replay.json()["projected_case_ids"] == body["projected_case_ids"]
    assert replay.json()["deduplicated"] is True
    rebound = client.post(
        "/v1/finance/margin-observations",
        headers={"Authorization": "Bearer owner"},
        json={
            "store_id": DB_STORE_A,
            "business_date": "2026-07-15",
            "idempotency_key": "f05:observation:2026-07-14",
        },
    )
    assert rebound.status_code == 409

    assert admin.execute("SELECT count(*) AS count FROM margin_snapshots").fetchone()["count"] == 1
    assert admin.execute("SELECT count(*) AS count FROM margin_exceptions").fetchone()["count"] == 1
    case = admin.execute(
        "SELECT feature_id,primary_capability_id,contributing_capability_refs,"
        "approval_refs,outbox_refs,receipt_refs FROM manager_cases"
    ).fetchone()
    assert case["feature_id"] == "F05"
    assert case["primary_capability_id"] == "mon02"
    assert all(ref.startswith("mon02:") for ref in case["contributing_capability_refs"])
    assert case["approval_refs"] == []
    assert case["outbox_refs"] == []
    assert case["receipt_refs"] == []
    assert admin.execute("SELECT count(*) AS count FROM approval_requests").fetchone()["count"] == 0
    assert admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0


def test_low_margin_is_durable_but_does_not_create_manager_case(observation_client):
    client, admin = observation_client
    admin.execute(
        "UPDATE menu_costs SET unit_cost_krw=7000 WHERE tenant_id=%s AND menu_id='loss'",
        (DB_TENANT_A,),
    )

    response = _observe(client, "f05:observation:low-margin")

    assert response.status_code == 200, response.text
    assert [(item["type"], item["high_impact"]) for item in response.json()["exceptions"]] == [
        ("low_margin", False)
    ]
    assert response.json()["projected_case_ids"] == []
    assert admin.execute("SELECT count(*) AS count FROM manager_cases").fetchone()["count"] == 0


@pytest.fixture
def tenant_wide_owner_client(observation_client):
    """가입이 실제로 만드는 멤버십 모양 — **매장 범위가 아니라 `store_id IS NULL`**.

    🔴 `onboarding._grant_membership` 이 production 에서 만드는 유일한 점주 행이 이것이다
       (`store_id NULL`, role `owner`). 매장 범위 행은 **초대받은 직원에게만** 생긴다.
    """

    client, admin = observation_client
    admin.execute(
        "UPDATE tenant_memberships SET store_id=NULL WHERE tenant_id=%s AND user_id=%s",
        (DB_TENANT_A, _OWNER),
    )
    return client, admin


def test_a_tenant_wide_owner_can_record_the_observation(tenant_wide_owner_client):
    """🔴 **가입한 점주가 실제로 누를 수 있는가.**

    읽기 층은 2026-08-17 에 `owner` 를 tenant-wide 로 인정하도록 넓혔는데
    (`authz.TENANT_WIDE_ROLES_DEFAULT`), 이 표의 트리거는 그 이전에 쓰였고
    `store_id IS NULL` 예외를 **`hq_admin` 에게만** 줬다. 그래서 조회는 200 인데
    기록은 트리거가 `42501` 로 막았다 — 화면에는 원인 없는 500 이 뜬다.

    ⚠️ 그 결함은 **부르는 production 코드가 0곳**이라 오래 드러나지 않았다. C2 Phase 6 이
       그 호출자를 만들면서 비로소 도달 가능해졌다.
    """

    client, admin = tenant_wide_owner_client

    response = _observe(client, "f05:observation:tenant-wide-owner")

    assert response.status_code == 200, response.text
    assert admin.execute("SELECT count(*) AS count FROM margin_snapshots").fetchone()["count"] == 1
