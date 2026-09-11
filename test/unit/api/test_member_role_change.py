"""PLAN_66 IAM-01: same-scope role changes and their HTTP failure contract."""

from __future__ import annotations

import json
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.control_plane import (
    PostgresControlPlaneService,
    create_control_plane_router,
)

TENANT = "11111111-1111-4111-8111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
OTHER_STORE = "33333333-3333-4333-8333-333333333333"
MEMBER = "44444444-4444-4444-8444-444444444444"
ACTOR = "55555555-5555-4555-8555-555555555555"
PERSON = "66666666-6666-4666-8666-666666666666"
DUPLICATE = "77777777-7777-4777-8777-777777777777"


def _client(
    *,
    caller_role: str = "owner",
    target_role: str = "store_manager",
    target_store: str | None = STORE,
    target_status: str = "active",
    active_caller: bool = True,
    target_exists: bool = True,
    desired_grant_exists: bool = False,
    remaining_owners: int = 1,
    duplicate_status: str | None = None,
) -> tuple[TestClient, list[tuple[str, Any]]]:
    calls: list[tuple[str, Any]] = []
    target = {
        "id": MEMBER,
        "user_id": PERSON,
        "role": target_role,
        "store_id": target_store,
        "status": target_status,
    }
    duplicates = [target]
    if duplicate_status:
        duplicates.append({**target, "id": DUPLICATE, "status": duplicate_status})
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
            cursor.fetchall.return_value = duplicates
        elif sql.startswith("SELECT 1 FROM stores"):
            cursor.fetchone.return_value = {"exists": 1}
        elif sql.startswith("SELECT 1 FROM tenant_memberships"):
            cursor.fetchone.return_value = {"exists": 1} if desired_grant_exists else None
        elif "AS owners" in sql:
            cursor.fetchone.return_value = {"owners": remaining_owners, "admins": 1}
        elif sql.startswith("UPDATE tenant_memberships"):
            for row in duplicates:
                if row["id"] in params[-1]:
                    row["role"] = params[0]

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


def _change(client: TestClient, *, expected: str = "store_manager", role: str = "staff", body=None):
    return client.post(
        f"/v1/control/members/{MEMBER}/role",
        headers={"Authorization": "Bearer local"},
        json={"expectedRole": expected, "role": role, "reason": " 담당 업무 변경 "}
        if body is None
        else body,
    )


@pytest.mark.parametrize("caller_role", ["owner", "hq_admin"])
def test_admin_changes_only_the_selected_grant_and_audits_reason(caller_role):
    client, calls = _client(caller_role=caller_role)
    response = _change(client)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "status": "ok",
        "item": {"id": MEMBER, "role": "staff", "store_id": STORE, "status": "active"},
        "changed": True,
        "affected_memberships": 1,
    }
    audits = [params for sql, params in calls if sql.startswith("INSERT INTO audit_log")]
    assert len(audits) == 1
    event = json.loads(audits[0][-1])
    assert event["event"] == "membership.role_changed"
    assert event["previous_role"] == "store_manager" and event["role"] == "staff"
    assert event["reason"] == "담당 업무 변경"
    assert event["subject_id"] == PERSON and event["actor_id"] == ACTOR
    assert event["affected_membership_ids"] == [MEMBER]
    assert event["store_id"] == STORE and event["scope"] == "store"
    assert ACTOR not in response.text and PERSON not in response.text
    statements = [sql for sql, _ in calls]
    assert next(i for i, sql in enumerate(statements) if "pg_advisory_xact_lock" in sql) < next(
        i for i, sql in enumerate(statements) if "FOR SHARE" in sql
    )


@pytest.mark.parametrize(
    "options,expected,role,status,detail",
    [
        ({"caller_role": "staff"}, "store_manager", "staff", 403, "forbidden"),
        ({"caller_role": "auditor"}, "store_manager", "staff", 403, "forbidden"),
        (
            {"caller_role": "store_manager", "target_role": "staff"},
            "staff",
            "store_manager",
            403,
            "forbidden",
        ),
        ({"caller_role": "store_manager"}, "store_manager", "staff", 403, "forbidden"),
        (
            {"caller_role": "store_manager", "target_role": "staff", "target_store": OTHER_STORE},
            "staff",
            "staff",
            403,
            "forbidden",
        ),
        (
            {"caller_role": "hq_admin", "target_role": "owner", "target_store": None},
            "owner",
            "hq_admin",
            403,
            "forbidden",
        ),
        (
            {"caller_role": "hq_admin", "target_role": "hq_admin", "target_store": None},
            "hq_admin",
            "owner",
            403,
            "forbidden",
        ),
        ({"active_caller": False}, "store_manager", "staff", 403, "forbidden"),
        ({"target_exists": False}, "store_manager", "staff", 404, "control_record_not_found"),
        ({"target_status": "inactive"}, "store_manager", "staff", 409, "membership_not_active"),
        ({"target_status": "suspended"}, "store_manager", "staff", 409, "membership_not_active"),
        ({"target_role": "auditor"}, "store_manager", "staff", 409, "membership_role_conflict"),
        (
            {"target_store": None},
            "store_manager",
            "staff",
            409,
            "membership_scope_change_requires_explicit_grant",
        ),
        (
            {"target_role": "owner", "target_store": STORE},
            "owner",
            "staff",
            409,
            "membership_scope_change_requires_explicit_grant",
        ),
        ({}, "store_manager", "hq_admin", 409, "membership_scope_change_requires_explicit_grant"),
        (
            {"desired_grant_exists": True},
            "store_manager",
            "staff",
            409,
            "membership_role_already_granted",
        ),
        (
            {"target_role": "owner", "target_store": None, "remaining_owners": 0},
            "owner",
            "hq_admin",
            409,
            "last_tenant_owner",
        ),
    ],
)
def test_refusals_have_no_membership_or_audit_effect(options, expected, role, status, detail):
    client, calls = _client(**options)
    response = _change(client, expected=expected, role=role)
    assert response.status_code == status, response.text
    assert response.json()["detail"] == detail
    assert not any(sql.startswith(("UPDATE", "INSERT")) for sql, _ in calls)


@pytest.mark.parametrize("duplicate_status", ["active", "suspended"])
def test_duplicate_source_roles_are_changed_without_reactivating_status(duplicate_status):
    client, calls = _client(duplicate_status=duplicate_status)
    response = _change(client)
    assert response.status_code == 200, response.text
    assert response.json()["affected_memberships"] == 2
    updates = [
        (sql, params) for sql, params in calls if sql.startswith("UPDATE tenant_memberships")
    ]
    assert len(updates) == 1 and "status=" not in updates[0][0]
    assert updates[0][1][-1] == [MEMBER, DUPLICATE]
    events = [
        json.loads(params[-1]) for sql, params in calls if sql.startswith("INSERT INTO audit_log")
    ]
    assert [event["membership_id"] for event in events] == [MEMBER, DUPLICATE]
    assert events[1]["previous_status"] == events[1]["status"] == duplicate_status


def test_repeated_role_change_has_no_second_audit_or_write():
    client, calls = _client()
    assert _change(client).status_code == 200
    first_writes = sum(sql.startswith(("UPDATE", "INSERT")) for sql, _ in calls)
    second = _change(client)
    assert second.status_code == 200, second.text
    assert second.json()["changed"] is False and second.json()["affected_memberships"] == 0
    assert sum(sql.startswith(("UPDATE", "INSERT")) for sql, _ in calls) == first_writes


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"role": "staff", "reason": "change"},
        {"expectedRole": "store_manager", "role": "super_admin", "reason": "change"},
        {"expectedRole": "store_manager", "role": "staff", "reason": " "},
        {"expectedRole": "store_manager", "role": "staff", "reason": 12},
        {"expectedRole": "store_manager", "role": "staff", "reason": "x" * 501},
        {
            "expectedRole": "store_manager",
            "role": "staff",
            "reason": "change",
            "storeId": OTHER_STORE,
        },
    ],
)
def test_explicit_expected_role_and_bounded_reason_are_required(body):
    client, calls = _client()
    assert _change(client, body=body).status_code == 422
    assert not calls
