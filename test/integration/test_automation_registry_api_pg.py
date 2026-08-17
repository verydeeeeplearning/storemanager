"""PLAN_07 WS-7 local automation registry and event-to-review-inbox path."""

from __future__ import annotations

from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.automation import PostgresAutomationService
from src.infrastructure.api.main import create_app
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import (
    DB_STORE_A,
    DB_STORE_B,
    DB_TENANT_A,
    DB_TENANT_B,
)

pytestmark = pytest.mark.integration

_OWNER_A = "owner-a"
_HQ_A = "hq-a"
_MANAGER_A = "manager-a"
_STAFF_A = "staff-a"
_STALE_A = "stale-a"
_OWNER_B = "owner-b"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1'), (%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, actor_id, store_id, role, status in (
        (DB_TENANT_A, _OWNER_A, DB_STORE_A, "owner", "active"),
        (DB_TENANT_A, _HQ_A, None, "hq_admin", "active"),
        (DB_TENANT_A, _MANAGER_A, DB_STORE_A, "store_manager", "active"),
        (DB_TENANT_A, _STAFF_A, DB_STORE_A, "staff", "active"),
        (DB_TENANT_A, _STALE_A, DB_STORE_A, "owner", "inactive"),
        (DB_TENANT_B, _OWNER_B, DB_STORE_B, "owner", "active"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (str(uuid4()), tenant_id, actor_id, store_id, role, status),
        )


@pytest.fixture
def client(_seed, app_conn_factory):
    identities = {
        "owner-a": ProductIdentity(DB_TENANT_A, _OWNER_A, "owner", DB_STORE_A),
        "hq-a": ProductIdentity(DB_TENANT_A, _HQ_A, "hq_admin"),
        "manager-a": ProductIdentity(DB_TENANT_A, _MANAGER_A, "store_manager", DB_STORE_A),
        "staff-a": ProductIdentity(DB_TENANT_A, _STAFF_A, "staff", DB_STORE_A),
        "stale-a": ProductIdentity(DB_TENANT_A, _STALE_A, "owner", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }

    def resolve(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown test token") from exc

    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=resolve,
        automation_service=PostgresAutomationService(app_conn_factory),
    )
    return TestClient(app)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _event_payload(*, tier: str = "R3", store_id: str | None = DB_STORE_A) -> dict[str, object]:
    payload: dict[str, object] = {
        "capability": "mon03",
        "triggerKind": "event",
        "eventName": "grant.deadline_near",
        "maxActionRiskTier": tier,
    }
    if store_id is not None:
        payload["storeId"] = store_id
    return payload


def _create_event(client: TestClient, *, tier: str = "R3") -> str:
    response = client.post(
        "/v1/automations", headers=_auth("owner-a"), json=_event_payload(tier=tier)
    )
    assert response.status_code == 201
    assert response.json()["item"]["trigger_kind"] == "event"
    return response.json()["item"]["id"]


def test_event_trigger_queues_a_review_item_idempotently(client, pg_admin):
    automation_id = _create_event(client)
    body = {"eventId": "grant:deadline:2026-07-13", "summaryRef": "payload://grant/42"}
    first = client.post(
        f"/v1/automations/{automation_id}/events", headers=_auth("owner-a"), json=body
    )
    assert first.status_code == 202
    assert first.json() == {
        "status": "queued",
        "route": "await_approval",
        "duplicate": False,
        "external_effect": False,
        "execution_performed": False,
    }
    repeated = client.post(
        f"/v1/automations/{automation_id}/events", headers=_auth("owner-a"), json=body
    )
    assert repeated.status_code == 200
    assert repeated.json()["status"] == "duplicate"
    row = pg_admin.execute(
        "SELECT store_id, trigger_kind, trigger_event_id, triage_route, summary_ref "
        "FROM automation_inbox WHERE tenant_id=%s",
        (DB_TENANT_A,),
    ).fetchone()
    assert str(row["store_id"]) == DB_STORE_A
    assert row["trigger_kind"] == "event"
    assert row["trigger_event_id"] == "grant:deadline:2026-07-13"
    assert row["triage_route"] == "await_approval"
    assert row["summary_ref"] == "payload://grant/42"
    changed = client.post(
        f"/v1/automations/{automation_id}/events",
        headers=_auth("owner-a"),
        json={**body, "summaryRef": "payload://grant/different"},
    )
    assert changed.status_code == 409


def test_disabled_event_automation_fails_closed_without_an_inbox_item(client, pg_admin):
    automation_id = _create_event(client)
    disabled = client.post(f"/v1/automations/{automation_id}/disable", headers=_auth("owner-a"))
    assert disabled.status_code == 200
    assert disabled.json()["item"]["enabled"] is False

    response = client.post(
        f"/v1/automations/{automation_id}/events",
        headers=_auth("owner-a"),
        json={"eventId": "disabled:event", "summaryRef": "payload://disabled/1"},
    )
    assert response.status_code == 403
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM automation_inbox WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 0
    )


@pytest.mark.security
def test_automation_registry_enforces_active_role_store_and_tenant_scope(client, app_conn_factory):
    automation_id = _create_event(client, tier="R1")
    low_risk = client.post(
        f"/v1/automations/{automation_id}/events",
        headers=_auth("owner-a"),
        json={"eventId": "grant:low-risk", "summaryRef": "payload://grant/low"},
    )
    assert low_risk.status_code == 202
    assert low_risk.json()["route"] == "human_review"
    assert low_risk.json()["execution_performed"] is False

    assert (
        client.post(
            "/v1/automations", headers=_auth("manager-a"), json=_event_payload()
        ).status_code
        == 403
    )
    assert (
        client.post("/v1/automations", headers=_auth("staff-a"), json=_event_payload()).status_code
        == 403
    )
    assert client.get("/v1/automations", headers=_auth("manager-a")).status_code == 403
    assert client.get("/v1/automations", headers=_auth("stale-a")).status_code == 403
    assert (
        client.post(
            "/v1/automations",
            headers=_auth("owner-a"),
            json=_event_payload(store_id=DB_STORE_B),
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/v1/automations/{automation_id}/events",
            headers=_auth("owner-b"),
            json={"eventId": "tenant-b", "summaryRef": "payload://other/1"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/v1/automations/{automation_id}/disable", headers=_auth("manager-a")
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/v1/automations/{automation_id}/disable", headers=_auth("owner-b")
        ).status_code
        == 404
    )

    assert client.get("/v1/automations", headers=_auth("owner-b")).json()["items"] == []
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_B).apply(conn)
        assert conn.execute("SELECT id FROM automation_registry").fetchall() == []
        assert conn.execute("SELECT id FROM automation_inbox").fetchall() == []


def test_schedule_registry_can_toggle_but_never_executes_and_goal_is_rejected(client, pg_admin):
    owner_tenant_scope = {
        "capability": "peo01",
        "triggerKind": "schedule",
        "cronExpr": "0 9 * * *",
        "maxActionRiskTier": "R2",
    }
    # 🔒 **2026-08-17 결정으로 뒤집힌 기대치다**(태환, `AUDIT_remaining_plan_20260817` §0.5 D-I):
    #    *"Account Owner 는 컨트롤 가능, 매장단위 매니저는 불가."* 그 전에는 `hq_admin` 만
    #    테넌트 전역 자동화를 만들 수 있었고 점주도 403 이었다.
    assert (
        client.post(
            "/v1/automations", headers=_auth("owner-a"), json=owner_tenant_scope
        ).status_code
        == 201
    )
    # 🔒 **결정의 나머지 절반.** 위 한 줄만 고치면 "누구나 된다" 로 넓어져도 초록이다 —
    #    매장단위 매니저가 테넌트 전체에 걸리는 자동화를 켜면 자기 매장 밖까지 영향이 간다.
    assert (
        client.post(
            "/v1/automations", headers=_auth("manager-a"), json=owner_tenant_scope
        ).status_code
        == 403
    )
    schedule = client.post("/v1/automations", headers=_auth("hq-a"), json=owner_tenant_scope)
    assert schedule.status_code == 201
    schedule_id = schedule.json()["item"]["id"]
    assert (
        pg_admin.execute(
            "SELECT identity_snapshot->>'auth_type' AS auth_type "
            "FROM automation_registry WHERE id=%s",
            (schedule_id,),
        ).fetchone()["auth_type"]
        == "platform_service_account"
    )
    assert (
        client.post(f"/v1/automations/{schedule_id}/disable", headers=_auth("hq-a")).json()["item"][
            "enabled"
        ]
        is False
    )
    assert (
        client.post(f"/v1/automations/{schedule_id}/enable", headers=_auth("hq-a")).json()["item"][
            "enabled"
        ]
        is True
    )
    assert (
        client.post(
            f"/v1/automations/{schedule_id}/events",
            headers=_auth("hq-a"),
            json={"eventId": "not-a-schedule", "summaryRef": "payload://schedule/never"},
        ).status_code
        == 422
    )
    assert (
        pg_admin.execute("SELECT count(*) AS count FROM automation_inbox").fetchone()["count"] == 0
    )
    assert (
        client.post(
            "/v1/automations",
            headers=_auth("hq-a"),
            json={**_event_payload(), "triggerKind": "goal", "goalRef": "goal:revenue"},
        ).status_code
        == 422
    )
