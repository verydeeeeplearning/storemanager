"""Real-PG vertical slice for PLAN_15/16/18/19 internal operations and inquiries."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-4444-4444-4444-444444444444"
_OWNER = "ops-owner"
_HQ = "ops-hq"
_MANAGER = "ops-manager"
_STAFF = "ops-staff"
_AUDITOR = "ops-auditor"
_MANAGER_B = "ops-manager-b"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1'), (%s,%s,'A2'), (%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, _STORE_A2, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    # P71-F056: F07 서버 가드가 요구하는 정당한 유료 자격(구독 PAYMENT_ACTIVE).
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), DB_TENANT_A),
    )
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_A, _HQ, None, "hq_admin"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    )
    for tenant_id, user_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )


@pytest.fixture
def client(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "hq": ProductIdentity(DB_TENANT_A, _HQ, "hq_admin"),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
    }
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            internal_operations_service=PostgresInternalOperationsService(app_conn_factory),
        )
    )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _metric_payload(store_id: str, *, sales: int, source: str):
    return {
        "storeId": store_id,
        "fulfillmentRate": 0.9,
        "salesKrw": sales,
        "claims": 1,
        "measuredAt": "2026-07-13T09:00:00+09:00",
        "sourceRef": source,
    }


def test_internal_operations_persist_deterministic_read_models_and_proposals(client, pg_admin):
    metric_a = client.post(
        "/v1/ops/store-metrics",
        headers=_auth("owner"),
        json=_metric_payload(DB_STORE_A, sales=300_000, source="internal://a/1"),
    )
    metric_a2 = client.post(
        "/v1/ops/store-metrics",
        headers=_auth("hq"),
        json=_metric_payload(_STORE_A2, sales=200_000, source="internal://a2/1"),
    )
    assert metric_a.status_code == metric_a2.status_code == 201
    assert (
        client.post(
            "/v1/ops/store-metrics",
            headers=_auth("owner"),
            json=_metric_payload(DB_STORE_A, sales=300_000, source="internal://a/1"),
        ).status_code
        == 409
    )

    monitor = client.get("/v1/ops/monitor", headers=_auth("hq"))
    assert monitor.status_code == 200
    snapshot = monitor.json()["snapshot"]
    assert snapshot["total_sales_krw"] == 500_000
    assert {cell["store_id"] for cell in snapshot["cells"]} == {
        DB_STORE_A,
        _STORE_A2,
    }
    assert snapshot["autonomy_level"] == "L0"

    forecast = client.post(
        "/v1/ops/demand-forecasts",
        headers=_auth("manager"),
        json={
            "storeId": DB_STORE_A,
            "posSamples": [
                {"slot": "12:00", "units": 30, "qualityScore": 0.9},
                {"slot": "13:00", "units": 10, "qualityScore": 0.9},
            ],
            "userInputSamples": [],
            "qualityThreshold": 0.8,
            "unitsPerStaff": 10,
            "orderDays": 2,
            "seasonMultiplier": 1.2,
            "horizon": "2d",
        },
    )
    assert forecast.status_code == 201
    assert forecast.json()["item"]["staffing_headcount"] == 3
    assert forecast.json()["item"]["order_units"] == 40
    assert forecast.json()["item"]["external_effect"] is False

    forecast_rows = client.get(
        "/v1/ops/demand-forecasts",
        headers=_auth("auditor"),
        params={"storeId": DB_STORE_A},
    )
    assert forecast_rows.status_code == 200
    assert forecast_rows.json()["items"][0]["payload"]["source"] == "pos"

    order_payload = {
        "storeId": DB_STORE_A,
        "sku": "beans",
        "name": "원두",
        "onHandUnits": 4,
        "dailyUsageUnits": 2,
        "unitCostKrw": 1000,
        "leadTimeDays": 2,
        "targetCoverDays": 3,
        "asOf": "2026-07-13",
        "idempotencyKey": "order-rec:a:beans:2026-07-13",
    }
    order = client.post(
        "/v1/ops/order-recommendations",
        headers=_auth("manager"),
        json=order_payload,
    )
    assert order.status_code == 201
    assert order.json()["item"]["quantity"] == 6
    assert order.json()["item"]["proposal_only"] is True
    assert order.json()["item"]["execution_performed"] is False
    assert (
        client.post(
            "/v1/ops/order-recommendations",
            headers=_auth("manager"),
            json=order_payload,
        ).status_code
        == 409
    )

    orders = client.get(
        "/v1/ops/order-recommendations",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
    )
    assert orders.status_code == 200
    assert len(orders.json()["items"]) == 1
    assert orders.json()["items"][0]["status"] == "recommended"
    assert orders.json()["items"][0]["proposal"]["external_effect"] is False

    roadmap = client.post(
        "/v1/ops/franchise-roadmaps",
        headers=_auth("owner"),
        json={
            "storeId": DB_STORE_A,
            "sourceBriefRef": "brief://seongsu/1",
            "metrics": {"foot_traffic": 120, "competitor_count": 7},
            "stages": [{"name": "준비", "exitCriteria": ["입지 검토 완료"]}],
            "checklistRules": [
                {"metric": "foot_traffic", "label": "유동인구", "minimum": 100},
                {"metric": "competitor_count", "label": "경쟁점", "minimum": 10},
            ],
        },
    )
    assert roadmap.status_code == 201
    assert [item["passed"] for item in roadmap.json()["item"]["checklist"]] == [
        True,
        False,
    ]
    assert roadmap.json()["item"]["status"] == "draft"

    roadmaps = client.get(
        "/v1/ops/franchise-roadmaps",
        headers=_auth("auditor"),
        params={"storeId": DB_STORE_A},
    )
    assert roadmaps.status_code == 200
    assert roadmaps.json()["items"][0]["source_location_ref"] == "brief://seongsu/1"

    staff_inquiry = client.post(
        "/v1/inquiries",
        headers=_auth("staff"),
        json={"storeId": DB_STORE_A, "subject": "근무 문의", "message": "확인 부탁해요"},
    )
    assert staff_inquiry.status_code == 201
    assert staff_inquiry.json()["item"]["to_role"] == "store_manager"
    manager_inbox = client.get(
        "/v1/inquiries", headers=_auth("manager"), params={"storeId": DB_STORE_A}
    )
    assert len(manager_inbox.json()["items"]) == 1

    owner_inquiry = client.post(
        "/v1/inquiries",
        headers=_auth("owner"),
        json={"storeId": DB_STORE_A, "subject": "본사 문의", "message": "검토 요청"},
    )
    assert owner_inquiry.status_code == 201
    assert owner_inquiry.json()["item"]["to_role"] == "hq_admin"
    hq_inbox = client.get("/v1/inquiries", headers=_auth("hq"), params={"storeId": DB_STORE_A})
    assert [item["subject"] for item in hq_inbox.json()["items"]] == ["본사 문의"]
    staff_threads = client.get(
        "/v1/inquiries", headers=_auth("staff"), params={"storeId": DB_STORE_A}
    )
    assert [item["subject"] for item in staff_threads.json()["items"]] == ["근무 문의"]

    assert pg_admin.execute("SELECT count(*) FROM store_metrics").fetchone()["count"] == 6
    assert pg_admin.execute("SELECT count(*) FROM forecasts").fetchone()["count"] == 1
    assert pg_admin.execute("SELECT count(*) FROM inventory_items").fetchone()["count"] == 1
    assert pg_admin.execute("SELECT count(*) FROM orders").fetchone()["count"] == 1
    assert pg_admin.execute("SELECT count(*) FROM franchise_roadmaps").fetchone()["count"] == 1
    assert pg_admin.execute("SELECT count(*) FROM inquiry_threads").fetchone()["count"] == 2


def test_internal_operations_enforce_role_store_and_tenant_scope(client):
    staff_metric = client.post(
        "/v1/ops/store-metrics",
        headers=_auth("staff"),
        json=_metric_payload(DB_STORE_A, sales=1, source="internal://denied"),
    )
    assert staff_metric.status_code == 403

    auditor_forecast = client.post(
        "/v1/ops/demand-forecasts",
        headers=_auth("auditor"),
        json={"storeId": DB_STORE_A, "posSamples": [], "userInputSamples": []},
    )
    assert auditor_forecast.status_code == 403

    manager_roadmap = client.post(
        "/v1/ops/franchise-roadmaps",
        headers=_auth("manager"),
        json={
            "storeId": DB_STORE_A,
            "sourceBriefRef": "brief://denied",
            "metrics": {},
            "stages": [{"name": "준비", "exitCriteria": ["검토"]}],
        },
    )
    assert manager_roadmap.status_code == 403

    cross_store = client.get(
        "/v1/ops/monitor",
        headers=_auth("manager"),
        params={"storeId": _STORE_A2},
    )
    assert cross_store.status_code == 403

    cross_tenant = client.get(
        "/v1/ops/order-recommendations",
        headers=_auth("tenant-b"),
        params={"storeId": DB_STORE_A},
    )
    assert cross_tenant.status_code == 403

    assert (
        client.get(
            "/v1/ops/monitor",
            headers=_auth("staff"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/inquiries",
            headers=_auth("auditor"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
