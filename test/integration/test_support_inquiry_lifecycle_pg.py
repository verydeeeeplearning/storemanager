"""PLAN_66 SUP-01~03 durable support lifecycle and tenant isolation."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STAFF = "support-staff"
_MANAGER = "support-manager"
_MANAGER_B = "support-manager-b"
_HQ = "support-hq"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1'),(%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    memberships = (
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _HQ, None, "hq_admin"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    )
    for tenant_id, actor_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )


@pytest.fixture
def client(_seed, app_conn_factory):
    identities = {
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "hq": ProductIdentity(DB_TENANT_A, _HQ, "hq_admin"),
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


def test_support_case_is_received_assigned_answered_confirmed_and_closed_once(client):
    payload = {
        "storeId": DB_STORE_A,
        "subject": "근태 정정",
        "message": "어제 퇴근 기록을 확인해 주세요.",
        "idempotencyKey": "support-intake-1",
    }
    created = client.post("/v1/inquiries", headers=_auth("staff"), json=payload)
    assert created.status_code == 201, created.text
    item = created.json()["item"]
    assert item["status"] == "received"
    assert item["case_number"].startswith("SUP-")
    case_number = item["case_number"]

    replay = client.post("/v1/inquiries", headers=_auth("staff"), json=payload)
    assert replay.status_code == 201
    assert replay.json()["item"]["id"] == item["id"]
    changed = client.post(
        "/v1/inquiries",
        headers=_auth("staff"),
        json={**payload, "message": "다른 내용"},
    )
    assert changed.status_code == 409

    assigned = client.post(
        f"/v1/inquiries/{case_number}/assign?storeId={DB_STORE_A}",
        headers=_auth("manager"),
        json={"expectedVersion": 1, "idempotencyKey": "support-assign-1"},
    )
    assert assigned.status_code == 200, assigned.text
    assigned_item = assigned.json()["item"]
    assert assigned_item["status"] == "assigned"
    assert assigned_item["assigned_actor_id"] == _MANAGER

    # Replaying the same command after the version moved is safe and returns
    # the original projection rather than appending another assignment.
    assign_replay = client.post(
        f"/v1/inquiries/{item['id']}/assign?storeId={DB_STORE_A}",
        headers=_auth("manager"),
        json={"expectedVersion": 1, "idempotencyKey": "support-assign-1"},
    )
    assert assign_replay.status_code == 200
    assert assign_replay.json()["item"]["version"] == 2

    replied = client.post(
        f"/v1/inquiries/{case_number}/reply?storeId={DB_STORE_A}",
        headers=_auth("manager"),
        json={
            "expectedVersion": 2,
            "message": "확인했습니다. 기록을 정정했습니다.",
            "idempotencyKey": "support-reply-1",
        },
    )
    assert replied.status_code == 200, replied.text
    assert replied.json()["item"]["status"] == "answered"
    reply_replay = client.post(
        f"/v1/inquiries/{case_number}/reply?storeId={DB_STORE_A}",
        headers=_auth("manager"),
        json={
            "expectedVersion": 2,
            "message": "확인했습니다. 기록을 정정했습니다.",
            "idempotencyKey": "support-reply-1",
        },
    )
    assert reply_replay.status_code == 200
    assert len(reply_replay.json()["item"]["messages"]) == 2

    confirmed = client.post(
        f"/v1/inquiries/{case_number}/confirm?storeId={DB_STORE_A}",
        headers=_auth("staff"),
        json={"expectedVersion": 3, "idempotencyKey": "support-confirm-1"},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["item"]["status"] == "customer_confirmed"

    closed = client.post(
        f"/v1/inquiries/{case_number}/close?storeId={DB_STORE_A}",
        headers=_auth("manager"),
        json={"expectedVersion": 4, "idempotencyKey": "support-close-1"},
    )
    assert closed.status_code == 200, closed.text
    detail = closed.json()["item"]
    assert detail["status"] == "closed"
    assert [event["kind"] for event in detail["events"]] == [
        "received",
        "assigned",
        "replied",
        "customer_confirmed",
        "closed",
    ]
    assert len(detail["messages"]) == 2


def test_support_rejects_wrong_recipient_to_role_and_cross_tenant_reads(client):
    created = client.post(
        "/v1/inquiries",
        headers=_auth("staff"),
        json={
            "storeId": DB_STORE_A,
            "subject": "scope",
            "message": "scope check",
            "idempotencyKey": "support-scope-1",
            "toRole": "platform",
        },
    )
    assert created.status_code == 422

    actual = client.post(
        "/v1/inquiries",
        headers=_auth("staff"),
        json={
            "storeId": DB_STORE_A,
            "subject": "scope",
            "message": "scope check",
            "idempotencyKey": "support-scope-2",
        },
    )
    assert actual.status_code == 201
    case_number = actual.json()["item"]["case_number"]
    assert (
        client.get(
            f"/v1/inquiries/{case_number}",
            headers=_auth("tenant-b"),
            params={"storeId": DB_STORE_B},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/v1/inquiries/{case_number}/reply",
            headers=_auth("staff"),
            params={"storeId": DB_STORE_A},
            json={
                "expectedVersion": 1,
                "message": "직원은 답변자가 아닙니다.",
                "idempotencyKey": "support-wrong-reply",
            },
        ).status_code
        == 403
    )
