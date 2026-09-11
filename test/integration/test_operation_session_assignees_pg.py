"""F02 assignment scope follows the existing role partition, not the staff-task roster."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.control_plane import (
    PostgresControlPlaneService,
    create_control_plane_router,
)
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    create_operation_session_router,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration
STORE_TWO = "cccccccc-3333-4333-8333-333333333333"
NOW = datetime(2026, 9, 10, 9, tzinfo=UTC)
PATH = "/v1/operations/assignable-members"


def auth(actor="owner-null"):
    return {"Authorization": f"Bearer {actor}"}


def capture(name, response):
    if output := os.environ.get("STOREOS_ASSIGNEE_SAMPLE_DIR"):
        directory = Path(output)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{name}.json").write_text(
            json.dumps(response.json(), indent=2), encoding="utf-8"
        )


@pytest.fixture
def stack(seed_tenants, pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,%s)",
        (STORE_TWO, DB_TENANT_A, "Second store"),
    )
    grants = (
        ("owner-null", None, "owner", "active"),
        ("owner-a", DB_STORE_A, "owner", "active"),
        ("hq-null", None, "hq_admin", "active"),
        ("hq-a", DB_STORE_A, "hq_admin", "active"),
        ("manager-a", DB_STORE_A, "store_manager", "active"),
        ("manager-b", STORE_TWO, "store_manager", "active"),
        ("staff-a", DB_STORE_A, "staff", "active"),
        ("staff-b", STORE_TWO, "staff", "active"),
        ("auditor-b", STORE_TWO, "auditor", "active"),
        ("revoked-owner", None, "owner", "revoked"),
        # Duplicate same-role grants must collapse, while this other role survives.
        ("owner-null", DB_STORE_A, "owner", "active"),
        ("owner-null", STORE_TWO, "staff", "active"),
    )
    for actor, store, role, status in grants:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (str(uuid4()), DB_TENANT_A, actor, store, role, status),
        )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,'foreign-owner',%s,'owner','active')",
        (str(uuid4()), DB_TENANT_B, DB_STORE_B),
    )
    pg_admin.execute(
        "INSERT INTO staff(id,tenant_id,staff_id,name,role) "
        "VALUES (%s,%s,'staff-b','매장 B 직원','staff')",
        (str(uuid4()), DB_TENANT_A),
    )
    identities = {
        actor: ProductIdentity(
            DB_TENANT_A, actor, role, None if role in {"owner", "hq_admin"} else store
        )
        for actor, store, role, status in grants
        if actor != "owner-null"
    }
    identities["owner-null"] = ProductIdentity(DB_TENANT_A, "owner-null", "owner", None)
    identities["owner-bound-a"] = ProductIdentity(DB_TENANT_A, "owner-a", "owner", DB_STORE_A)
    identities["foreign-owner"] = ProductIdentity(DB_TENANT_B, "foreign-owner", "owner", None)

    def resolve(token):
        if token not in identities:
            raise jwt.InvalidTokenError("unknown local test token")
        return identities[token]

    app = FastAPI()
    app.include_router(
        create_operation_session_router(
            identity_resolver=resolve,
            service=PostgresOperationSessionService(app_conn_factory, clock=lambda: NOW),
        )
    )
    app.include_router(
        create_control_plane_router(
            identity_resolver=resolve, service=PostgresControlPlaneService(app_conn_factory)
        )
    )
    return TestClient(app)


def schedule_body(client, role="owner", assignee="owner-null"):
    created = client.post(
        "/v1/operations/templates",
        headers=auth(),
        json={
            "storeId": STORE_TWO,
            "operationKind": "open",
            "effectiveFrom": NOW.isoformat(),
            "timezone": "Asia/Seoul",
            "calendarRule": "business-day",
            "items": [
                {
                    "itemId": "role-check",
                    "label": "역할 확인",
                    "requiredRole": role,
                    "dueOffsetMinutes": 0,
                    "severityOnMiss": "warning",
                    "evidenceRule": {"allowedKinds": ["check"], "minimumCount": 1},
                    "privacyClass": "internal",
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    current = client.get(
        "/v1/operations/declarations/effective",
        headers=auth(),
        params={"storeId": STORE_TWO, "operationKind": "open"},
    )
    assert current.status_code == 200, current.text
    declaration = current.json()["data"]["declaration"]
    return {
        "storeId": STORE_TWO,
        "operationKind": "open",
        "businessDate": NOW.date().isoformat(),
        "templateVersion": 1,
        "dueAt": (NOW + timedelta(hours=1)).isoformat(),
        "declarationRef": declaration["declarationRef"],
        "expectedContentSha256": declaration["contentSha256"],
        "assignments": [{"itemId": "role-check", "assigneeId": assignee}],
    }


def test_f02_list_has_scoped_roles_and_preserves_distinct_roles_without_duplicate_grants(stack):
    response = stack.get(PATH, headers=auth(), params={"storeId": STORE_TWO})
    assert response.status_code == 200, response.text
    rows = response.json()["items"]
    assert {(r["assignee_id"], r["role"]) for r in rows} == {
        ("owner-null", "owner"),
        ("owner-null", "staff"),
        ("owner-a", "owner"),
        ("hq-null", "hq_admin"),
        ("hq-a", "hq_admin"),
        ("manager-b", "store_manager"),
        ("staff-b", "staff"),
    }
    assert len(rows) == 7
    assert next(r for r in rows if r["assignee_id"] == "staff-b")["name"] == "매장 B 직원"
    assert all(r["is_self"] is (r["assignee_id"] == "owner-null") for r in rows)
    assert next(r for r in rows if r["assignee_id"] == "owner-a")["name"] is None
    capture("f02-assignees", response)


@pytest.mark.parametrize(
    "actor,role",
    [("owner-null", "owner"), ("owner-a", "owner"), ("hq-null", "hq_admin"), ("hq-a", "hq_admin")],
)
def test_tenantwide_role_can_be_selected_scheduled_and_complete_its_exact_role(stack, actor, role):
    body = schedule_body(stack, role, actor)
    listed = stack.get(PATH, headers=auth(actor), params={"storeId": STORE_TWO})
    assert listed.status_code == 200, listed.text
    assert any(r["assignee_id"] == actor and r["role"] == role for r in listed.json()["items"])
    created = stack.post("/v1/operations/sessions", headers=auth(actor), json=body)
    assert created.status_code == 201, created.text
    session = created.json()["data"]["sessionId"]
    repeated = stack.post("/v1/operations/sessions", headers=auth(actor), json=body)
    assert repeated.status_code == 201 and repeated.json()["data"]["sessionId"] == session
    opened = stack.post(
        f"/v1/operations/sessions/{session}/open",
        headers=auth(actor),
        params={"storeId": STORE_TWO},
    )
    assert opened.status_code == 200, opened.text
    done = stack.post(
        f"/v1/operations/sessions/{session}/items/role-check/evidence",
        headers=auth(actor),
        params={"storeId": STORE_TWO},
        json={
            "expectedVersion": opened.json()["data"]["version"],
            "evidenceRef": f"test:{actor}:check",
            "kind": "check",
            "observedAt": NOW.isoformat(),
            "contentSha256": "a" * 64,
            "targetStatus": "done",
        },
    )
    assert done.status_code == 200, done.text
    assert done.json()["data"]["items"][0]["status"] == "done"
    assert done.json()["data"]["items"][0]["evidence"][0]["submittedBy"] == actor
    capture(f"{actor}-created", created)


def test_shared_staff_task_roster_remains_store_bound(stack):
    shared = stack.get(
        "/v1/control/assignable-members", headers=auth(), params={"storeId": STORE_TWO}
    )
    assert shared.status_code == 200, shared.text
    assert {(r["assignee_id"], r["role"]) for r in shared.json()["items"]} == {
        ("owner-null", "staff"),
        ("manager-b", "store_manager"),
        ("staff-b", "staff"),
    }


@pytest.mark.parametrize(
    "actor,store",
    [
        ("manager-a", STORE_TWO),
        ("owner-bound-a", STORE_TWO),
        ("owner-null", DB_STORE_B),
        ("foreign-owner", STORE_TWO),
        ("staff-b", STORE_TWO),
        ("auditor-b", STORE_TWO),
        ("revoked-owner", STORE_TWO),
    ],
)
def test_list_never_expands_callers_authority(stack, actor, store):
    response = stack.get(PATH, headers=auth(actor), params={"storeId": store})
    assert response.status_code == 403, response.text
    if actor == "auditor-b":
        capture("denied-auditor", response)


@pytest.mark.parametrize(
    "role,assignee",
    [
        ("owner", "hq-null"),
        ("staff", "owner-a"),
        ("owner", "foreign-owner"),
        ("owner", "revoked-owner"),
        ("staff", "staff-a"),
    ],
)
def test_exact_role_and_current_tenant_membership_remain_required(stack, role, assignee):
    body = schedule_body(stack, role, assignee)
    response = stack.post("/v1/operations/sessions", headers=auth(), json=body)
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("phase", ["after-list", "after-create"])
def test_revocation_after_listing_or_creation_blocks_new_and_replayed_requests(
    stack, pg_admin, phase
):
    body = schedule_body(stack, "owner", "owner-a")
    listing = stack.get(PATH, headers=auth(), params={"storeId": STORE_TWO})
    assert listing.status_code == 200
    assert any(
        r["assignee_id"] == "owner-a" and r["role"] == "owner" for r in listing.json()["items"]
    )
    if phase == "after-create":
        created = stack.post("/v1/operations/sessions", headers=auth(), json=body)
        assert created.status_code == 201, created.text
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='owner-a'")
    response = stack.post("/v1/operations/sessions", headers=auth(), json=body)
    assert response.status_code == 422, response.text
    assert not any(
        r["assignee_id"] == "owner-a"
        for r in stack.get(PATH, headers=auth(), params={"storeId": STORE_TWO}).json()["items"]
    )


def test_role_change_after_listing_cannot_reuse_old_eligibility(stack, pg_admin):
    body = schedule_body(stack, "owner", "owner-a")
    assert stack.get(PATH, headers=auth(), params={"storeId": STORE_TWO}).status_code == 200
    pg_admin.execute("UPDATE tenant_memberships SET role='staff' WHERE user_id='owner-a'")
    response = stack.post("/v1/operations/sessions", headers=auth(), json=body)
    assert response.status_code == 422, response.text


def test_store_manager_can_read_the_f02_candidates_for_its_own_store(stack):
    response = stack.get(PATH, headers=auth("manager-b"), params={"storeId": STORE_TWO})
    assert response.status_code == 200, response.text
    assert any(
        r["assignee_id"] == "owner-a" and r["role"] == "owner" for r in response.json()["items"]
    )


def test_invalid_store_and_unauthenticated_list_fail_closed(stack):
    assert stack.get(PATH, params={"storeId": STORE_TWO}).status_code == 401
    assert stack.get(PATH, headers=auth(), params={"storeId": "invalid"}).status_code == 422


@pytest.mark.parametrize(
    "actor,role",
    [("owner-null", "owner"), ("owner-a", "owner"), ("hq-null", "hq_admin"), ("hq-a", "hq_admin")],
)
def test_tenantwide_assignee_admission_without_using_the_new_list(stack, actor, role):
    body = schedule_body(stack, role, actor)
    response = stack.post("/v1/operations/sessions", headers=auth(actor), json=body)
    assert response.status_code == 201, response.text


@pytest.mark.parametrize("change", ["revoke", "role-change"])
def test_tenantwide_assignee_grant_is_locked_until_creation_commits(
    stack, pg_admin, admin_conn_factory, monkeypatch, change
):
    body = schedule_body(stack, "owner", "owner-a")
    checked, release = Event(), Event()
    original = PostgresOperationSessionService._require_assignees

    def pause(*args, **kwargs):
        original(*args, **kwargs)
        checked.set()
        assert release.wait(5)

    monkeypatch.setattr(PostgresOperationSessionService, "_require_assignees", staticmethod(pause))

    def mutate():
        with admin_conn_factory() as conn:
            if change == "revoke":
                conn.execute(
                    "UPDATE tenant_memberships SET status='revoked' WHERE user_id='owner-a'"
                )
            else:
                conn.execute("UPDATE tenant_memberships SET role='staff' WHERE user_id='owner-a'")

    with ThreadPoolExecutor(max_workers=2) as pool:
        scheduling = pool.submit(stack.post, "/v1/operations/sessions", headers=auth(), json=body)
        assert checked.wait(5)
        mutation = pool.submit(mutate)
        try:
            deadline = monotonic() + 5
            waiting = False
            while monotonic() < deadline:
                waiting = pg_admin.execute(
                    "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE datname=current_database() "
                    "AND wait_event_type='Lock' "
                    "AND query LIKE 'UPDATE tenant_memberships%') AS waiting"
                ).fetchone()["waiting"]
                if waiting:
                    break
                sleep(0.02)
            assert waiting, "revocation/role mutation must wait on the tenant-wide assignee grant"
        finally:
            release.set()
        created = scheduling.result(timeout=5)
        assert created.status_code == 201, created.text
        mutation.result(timeout=5)
    retry = stack.post("/v1/operations/sessions", headers=auth(), json=body)
    assert retry.status_code == 422, retry.text
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 1


def test_explicit_caller_store_claim_cannot_be_expanded_by_tenantwide_target_role(stack):
    body = schedule_body(stack, "owner", "owner-a")
    response = stack.post("/v1/operations/sessions", headers=auth("owner-bound-a"), json=body)
    assert response.status_code == 403, response.text
