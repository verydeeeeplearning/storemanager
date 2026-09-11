"""PLAN_08 internal control-plane API against the RLS-backed local PostgreSQL schema."""

from __future__ import annotations

from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.control_plane import PostgresControlPlaneService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_STORE_A2 = "aaaaaaaa-4444-4444-4444-444444444444"
_OWNER = "owner-a"
_HQ = "hq-a"
_MANAGER = "manager-a"
_STAFF = "staff-a"
_STALE_OWNER = "stale-owner"
_TENANT_B_OWNER = "owner-b"


@pytest.fixture
def client(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "hq": ProductIdentity(DB_TENANT_A, _HQ, "hq_admin"),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "stale-owner": ProductIdentity(DB_TENANT_A, _STALE_OWNER, "owner", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _TENANT_B_OWNER, "owner", DB_STORE_B),
    }
    service = PostgresControlPlaneService(app_conn_factory)

    def resolve(token: str) -> ProductIdentity:
        try:
            return identities[token]
        except KeyError as exc:
            raise jwt.InvalidTokenError("unknown test token") from exc

    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=resolve,
        control_plane_service=service,
    )
    return TestClient(app)


@pytest.fixture
def _seed(seed_tenants, pg_admin):
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A2')",
        (_STORE_A2, DB_TENANT_A),
    )
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _HQ, None, "hq_admin"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _STALE_OWNER, DB_STORE_A, "store_manager"),
        (DB_TENANT_B, _TENANT_B_OWNER, DB_STORE_B, "owner"),
    )
    for tenant_id, user_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s, %s, %s, %s, %s, 'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _policy_payload() -> dict[str, object]:
    return {
        "monthlyModelBudgetKrw": 120000,
        "maxRunsPerDay": 40,
        "hitlApprovalTimeoutMs": 86_400_000,
        "allowedModels": ["gpt-4o-mini"],
        "allowedTools": ["notify_send", "pos_fetch"],
        "connectorSecretRefs": {"tossplace": "cred://tossplace/access"},
    }


def test_tenant_policy_is_durable_and_owner_hq_only(client):
    updated = client.put(
        "/v1/control/tenant-policy", headers=_auth("owner"), json=_policy_payload()
    )
    assert updated.status_code == 200
    assert updated.json()["policy"]["monthly_model_budget_krw"] == 120000
    assert updated.json()["policy"]["hitl_approval_timeout_ms"] == 86_400_000
    assert updated.json()["policy"]["connector_secret_refs"] == {
        "tossplace": "cred://tossplace/access"
    }

    read = client.get("/v1/control/tenant-policy", headers=_auth("hq"))
    assert read.status_code == 200
    assert read.json()["policy"]["allowed_tools"] == ["notify_send", "pos_fetch"]
    assert read.json()["policy"]["hitl_approval_timeout_ms"] == 86_400_000

    assert client.get("/v1/control/tenant-policy", headers=_auth("manager")).status_code == 403
    assert (
        client.put(
            "/v1/control/tenant-policy", headers=_auth("manager"), json=_policy_payload()
        ).status_code
        == 403
    )
    bad_ref = _policy_payload() | {"connectorSecretRefs": {"tossplace": "raw-token"}}
    assert (
        client.put("/v1/control/tenant-policy", headers=_auth("owner"), json=bad_ref).status_code
        == 422
    )


def test_consent_is_self_managed_and_tenant_admins_can_only_read(client, pg_admin):
    pg_admin.execute(
        "INSERT INTO consent_term_revisions(id,tenant_id,purpose,channel,version,content_digest,"
        "source_ref,approval_ref,approval_state,approved_by,approved_at) "
        "VALUES (%s,%s,'attendance','mobile_web','2026-07',%s,"
        "'https://terms.test/attendance','test-only-approval','approved','test-operator',now())",
        (uuid4(), DB_TENANT_A, "a" * 64),
    )
    created = client.post(
        "/v1/control/consents",
        headers=_auth("staff"),
        json={
            "subjectId": _STAFF,
            "purpose": "attendance",
            "channel": "mobile_web",
            "version": "2026-07",
            "contentDigest": "a" * 64,
            "idempotencyKey": "test-consent",
            "expectedEventId": None,
            "status": "granted",
        },
    )
    assert created.status_code == 201
    consent_id = created.json()["item"]["id"]

    assert client.get("/v1/control/consents", headers=_auth("staff")).json()["items"] == [
        created.json()["item"]
    ]
    assert [
        item["subject_id"]
        for item in client.get("/v1/control/consents", headers=_auth("owner")).json()["items"]
    ] == [_STAFF]
    assert (
        client.get(
            "/v1/control/consents", headers=_auth("manager"), params={"subjectId": _STAFF}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/v1/control/consents",
            headers=_auth("owner"),
            json={
                "subjectId": _STAFF,
                "purpose": "attendance",
                "channel": "mobile_web",
                "version": "2026-07",
                "contentDigest": "a" * 64,
                "idempotencyKey": "test-consent",
                "expectedEventId": None,
                "status": "granted",
            },
        ).status_code
        == 403
    )

    revoked = client.post(
        f"/v1/control/consents/{consent_id}/revoke",
        headers=_auth("staff"),
        json={
            "idempotencyKey": "revoke-consent",
            "expectedEventId": created.json()["item"]["event_id"],
        },
    )
    assert revoked.status_code == 200
    assert revoked.json()["item"]["status"] == "revoked"
    assert client.get("/v1/control/consents", headers=_auth("tenant-b")).json()["items"] == []


def test_store_and_membership_scope_is_durable_role_and_tenant_scoped(client, pg_admin):
    assert client.get("/v1/control/stores").status_code == 401
    assert client.get("/v1/control/stores", headers=_auth("unknown")).status_code == 401

    manager_stores = client.get("/v1/control/stores", headers=_auth("manager"))
    assert manager_stores.status_code == 200
    assert [item["id"] for item in manager_stores.json()["items"]] == [DB_STORE_A]
    manager_memberships = client.get("/v1/control/memberships", headers=_auth("manager"))
    assert [item["store_id"] for item in manager_memberships.json()["items"]] == [DB_STORE_A]

    hq_stores = client.get("/v1/control/stores", headers=_auth("hq"))
    assert [item["id"] for item in hq_stores.json()["items"]] == [DB_STORE_A, _STORE_A2]
    assert client.get("/v1/control/stores", headers=_auth("stale-owner")).status_code == 403

    pg_admin.execute(
        "UPDATE tenant_memberships SET status='inactive' "
        "WHERE tenant_id=%s AND user_id=%s AND role='store_manager'",
        (DB_TENANT_A, _MANAGER),
    )
    assert client.get("/v1/control/stores", headers=_auth("manager")).status_code == 403
