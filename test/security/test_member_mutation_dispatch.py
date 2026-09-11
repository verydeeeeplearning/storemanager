"""PLAN66 IAM: membership HTTP mutations invalidate previously approved effects."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.control_plane import (
    PostgresControlPlaneService,
    create_control_plane_router,
)

from test.security.test_dispatch_revoked_membership import _authorized_saga, _dispatch

pytestmark = [pytest.mark.security, pytest.mark.integration]


@pytest.mark.parametrize(
    "principal,operation", [("requester", "end"), ("requester", "role"), ("approver", "end")]
)
def test_member_mutation_rejects_old_identity_and_preapproved_effect(
    principal: str,
    operation: str,
    pg_admin: Any,
    app_conn_factory: Any,
    seed_tenants: Any,
) -> None:
    setup = _authorized_saga(pg_admin, app_conn_factory, seed_tenants)
    tenant_id = setup["tenant_id"]
    actor_id = setup[f"{principal}_id"]
    grant = pg_admin.execute(
        "SELECT id::text,role,store_id::text FROM tenant_memberships "
        "WHERE tenant_id=%s AND user_id=%s AND status='active'",
        (tenant_id, actor_id),
    ).fetchone()
    operator = str(uuid4())
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (uuid4(), tenant_id, operator),
    )
    identities = {
        "operator": ProductIdentity(tenant_id, operator, "owner", None),
        "old": ProductIdentity(tenant_id, actor_id, grant["role"], grant["store_id"]),
        "new": ProductIdentity(tenant_id, actor_id, "staff", grant["store_id"]),
    }
    app = FastAPI()
    app.include_router(
        create_control_plane_router(
            identity_resolver=identities.__getitem__,
            service=PostgresControlPlaneService(app_conn_factory),
        )
    )
    with TestClient(app) as client:
        assert (
            client.get(
                "/v1/control/memberships", headers={"Authorization": "Bearer old"}
            ).status_code
            == 200
        )
        body = {"reason": "Remove previously approved authority"}
        if operation == "role":
            body.update(expectedRole=grant["role"], role="staff")
        response = client.post(
            f"/v1/control/members/{grant['id']}/{operation}",
            headers={"Authorization": "Bearer operator"},
            json=body,
        )
        assert response.status_code == 200, response.text
        assert response.json()["changed"] is True
        assert (
            client.get(
                "/v1/control/memberships", headers={"Authorization": "Bearer old"}
            ).status_code
            == 403
        )
        if operation == "role":
            current = client.get("/v1/control/memberships", headers={"Authorization": "Bearer new"})
            assert current.status_code == 200, current.text
            assert current.json()["items"][0]["role"] == "staff"
            assert current.json()["items"][0]["store_id"] == grant["store_id"]

    effects: list[str] = []
    assert _dispatch(app_conn_factory, setup, effects) == 0
    assert effects == []
    assert (
        pg_admin.execute(
            "SELECT status FROM outbox WHERE approval_request_id=%s", (setup["approval_id"],)
        ).fetchone()["status"]
        == "dead_letter"
    )
    action = "membership.role_changed" if operation == "role" else "membership.ended"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM audit_log WHERE tenant_id=%s AND target=%s AND action=%s",
            (tenant_id, grant["id"], action),
        ).fetchone()["n"]
        == 1
    )
