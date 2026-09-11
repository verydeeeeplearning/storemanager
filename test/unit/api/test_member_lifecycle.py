"""PLAN_66 IAM-01: membership-id termination over HTTP and a mocked DB boundary."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.infrastructure.api.control_plane import (
    PostgresControlPlaneService,
    create_control_plane_router,
)
from src.infrastructure.api.invitations import PostgresInvitationAcceptanceService

TENANT = "11111111-1111-4111-8111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
OTHER_STORE = "33333333-3333-4333-8333-333333333333"
MEMBER = "44444444-4444-4444-8444-444444444444"
ACTOR = "55555555-5555-4555-8555-555555555555"
PERSON = "66666666-6666-4666-8666-666666666666"


def _client(
    *,
    caller_role: str = "owner",
    target_role: str = "staff",
    target_store: str | None = STORE,
    target_status: str = "active",
    active_caller: bool = True,
    target_exists: bool = True,
    remaining_owners: int = 1,
    remaining_admins: int = 1,
) -> tuple[TestClient, list[tuple[str, Any]]]:
    calls: list[tuple[str, Any]] = []
    target = {
        "id": MEMBER,
        "user_id": PERSON,
        "role": target_role,
        "store_id": target_store,
        "status": target_status,
    }
    cursor = MagicMock()

    def execute(sql: str, params: Any = None) -> None:
        calls.append((sql, params))
        if "AND user_id=%s" in sql and "FOR SHARE" in sql:
            cursor.fetchall.return_value = (
                [{"id": ACTOR, "store_id": STORE, "role": caller_role}] if active_caller else []
            )
        elif sql.startswith("SELECT id, user_id, role, status, store_id"):
            cursor.fetchone.return_value = target if target_exists else None
        elif sql.startswith("SELECT id, status, store_id FROM tenant_memberships"):
            cursor.fetchall.return_value = [target]
        elif sql.startswith("SELECT 1 FROM stores"):
            cursor.fetchone.return_value = {"exists": 1}
        elif "AS owners" in sql:
            cursor.fetchone.return_value = {"owners": remaining_owners, "admins": remaining_admins}
        elif sql.startswith("UPDATE tenant_memberships"):
            cursor.fetchone.return_value = {**target, "status": "inactive"}

    cursor.execute.side_effect = execute
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.cursor.return_value.__enter__.return_value = cursor
    app = FastAPI()
    app.include_router(
        create_control_plane_router(
            identity_resolver=lambda _: ProductIdentity(
                TENANT, ACTOR, cast(Any, caller_role), STORE
            ),
            service=PostgresControlPlaneService(lambda: connection),
        )
    )
    return TestClient(app), calls


def _end(client: TestClient, body: Any = None):
    return client.post(
        f"/v1/control/members/{MEMBER}/end",
        headers={"Authorization": "Bearer local"},
        json={"reason": "매장 소속 종료"} if body is None else body,
    )


@pytest.mark.parametrize("caller_role", ["owner", "hq_admin", "store_manager"])
def test_authorized_termination_is_membership_scoped_and_audited(caller_role):
    client, calls = _client(caller_role=caller_role)
    response = _end(client)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "status": "ok",
        "item": {"id": MEMBER, "role": "staff", "store_id": STORE, "status": "inactive"},
        "changed": True,
        "affected_memberships": 1,
    }
    updates = [params for sql, params in calls if sql.startswith("UPDATE tenant_memberships")]
    assert len(updates) == 1 and MEMBER in updates[0][1] and TENANT == updates[0][0]
    audits = [params for sql, params in calls if sql.startswith("INSERT INTO audit_log")]
    assert len(audits) == 1
    event = json.loads(audits[0][-1])
    assert event["membership_id"] == MEMBER and event["reason"] == "매장 소속 종료"
    assert event["previous_status"] == "active" and event["status"] == "inactive"
    assert PERSON not in response.text and ACTOR not in response.text


@pytest.mark.parametrize(
    "options,expected",
    [
        ({"caller_role": "staff"}, 403),
        ({"caller_role": "auditor"}, 403),
        ({"caller_role": "store_manager", "target_role": "store_manager"}, 403),
        ({"caller_role": "store_manager", "target_role": "owner", "target_store": None}, 403),
        ({"caller_role": "store_manager", "target_store": OTHER_STORE}, 403),
        ({"caller_role": "hq_admin", "target_role": "owner", "target_store": None}, 403),
        ({"active_caller": False}, 403),
        ({"target_exists": False}, 404),
        ({"target_role": "owner", "target_store": None, "remaining_owners": 0}, 409),
        ({"target_role": "hq_admin", "target_store": None, "remaining_admins": 0}, 409),
    ],
)
def test_scope_role_and_last_admin_fail_before_mutation(options, expected):
    client, calls = _client(**options)
    response = _end(client)
    assert response.status_code == expected, response.text
    assert not any(sql.startswith(("UPDATE", "INSERT")) for sql, _ in calls)


def test_repeated_termination_returns_current_state_without_duplicate_audit():
    client, calls = _client(target_status="inactive")
    response = _end(client)
    assert response.status_code == 200, response.text
    assert response.json()["changed"] is False
    assert not any(sql.startswith(("UPDATE", "INSERT")) for sql, _ in calls)


@pytest.mark.parametrize("body", [{"reason": " "}, {"reason": "x" * 501}, {"reason": 12}, {}])
def test_termination_requires_a_bounded_explicit_reason(body):
    client, calls = _client()
    assert _end(client, body).status_code == 422
    assert not any(sql.startswith(("UPDATE", "INSERT")) for sql, _ in calls)


def test_old_unused_invitation_is_refused_before_directory_or_membership_writes():
    moment = datetime.now(UTC)
    calls: list[str] = []
    cursor = MagicMock()

    def execute(sql: str, _params: Any = None) -> None:
        calls.append(sql)
        if sql.startswith("SELECT * FROM staff_invitations"):
            cursor.fetchone.return_value = {
                "id": MEMBER,
                "tenant_id": TENANT,
                "store_id": STORE,
                "role": "staff",
                "invited_by": ACTOR,
                "status": "pending",
                "created_at": moment - timedelta(days=1),
                "expires_at": moment + timedelta(days=1),
            }
        elif "AS reactivation_blocked" in sql:
            cursor.fetchone.return_value = {"reactivation_blocked": True}
        elif sql.startswith("SELECT tenant_id"):
            cursor.fetchone.return_value = {"tenant_id": TENANT}

    cursor.execute.side_effect = execute
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor
    directory = MagicMock()
    service = PostgresInvitationAcceptanceService(lambda: conn, auth_directory=directory)
    with pytest.raises(Exception, match="fresh invitation"):
        service.accept(
            UserScopeIdentity(actor_id=PERSON, subject=PERSON),
            "old-unused-token",
            name="Test employee",
            self_consent_ref="consent:test",
            birth_date=date(1990, 1, 1),
            hire_date=date(2020, 1, 1),
        )
    assert not any(sql.startswith(("UPDATE", "INSERT")) for sql in calls)
    directory.assign_tenant.assert_not_called()
