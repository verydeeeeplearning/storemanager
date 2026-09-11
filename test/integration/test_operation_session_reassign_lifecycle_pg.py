"""Pre-start reassignment stays scheduled through the real HTTP/PG boundary."""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import CheckViolation, ForeignKeyViolation, InsufficientPrivilege
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.operation_sessions import (
    OperationSessionConflict,
    PostgresOperationSessionService,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_operation_session_pg import NOW, STAFF, STAFF_2, _auth, _template_payload
from test.integration.test_operation_session_pg import f02_stack as f02_stack

pytestmark = pytest.mark.integration


@pytest.fixture
def lifecycle_stack(f02_stack, pg_admin):
    client, _, identities = f02_stack
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,'f02-manager-a',%s,'store_manager','active')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A),
    )
    identities["manager"] = ProductIdentity(
        DB_TENANT_A, "f02-manager-a", "store_manager", DB_STORE_A
    )
    return TestClient(client.app, raise_server_exceptions=False)


def capture(name, response):
    if output := os.environ.get("STOREOS_LIFECYCLE_SAMPLE_DIR"):
        directory = Path(output)
        directory.mkdir(parents=True, exist_ok=True)
        try:
            body = response.json()
        except ValueError:
            body = response.text
        (directory / f"{name}.json").write_text(
            json.dumps({"status": response.status_code, "body": body}, indent=2), encoding="utf-8"
        )


def scheduled(client):
    template = _template_payload()
    template["items"][0]["evidenceRule"] = {
        "allowedKinds": ["acknowledgment"],
        "minimumCount": 1,
        "acknowledgmentRequired": True,
    }
    created = client.post("/v1/operations/templates", headers=_auth("manager"), json=template)
    assert created.status_code == 201, created.text
    effective = client.get(
        "/v1/operations/declarations/effective",
        headers=_auth("manager"),
        params={"storeId": DB_STORE_A, "operationKind": "open"},
    )
    assert effective.status_code == 200, effective.text
    declaration = effective.json()["data"]["declaration"]
    response = client.post(
        "/v1/operations/sessions",
        headers=_auth("manager"),
        json={
            "storeId": DB_STORE_A,
            "operationKind": "open",
            "businessDate": NOW.date().isoformat(),
            "templateVersion": created.json()["data"]["version"],
            "dueAt": (NOW + timedelta(hours=1)).isoformat(),
            "declarationRef": declaration["declarationRef"],
            "expectedContentSha256": declaration["contentSha256"],
            "assignments": [{"itemId": "fridge-temperature", "assigneeId": STAFF}],
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["data"]["lifecycle"] == "scheduled"
    return response.json()["data"]


def change(client, data, *, target=STAFF_2, actor="manager"):
    return client.post(
        f"/v1/operations/sessions/{data['sessionId']}/reassign",
        headers=_auth(actor),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": data["version"],
            "itemId": "fridge-temperature",
            "assigneeId": target,
            "reasonRef": "audit:before-start",
        },
    )


def ack(client, data, *, actor="staff-2"):
    return client.post(
        f"/v1/operations/sessions/{data['sessionId']}/items/fridge-temperature/evidence",
        headers=_auth(actor),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": data["version"],
            "evidenceRef": "test:assignment-ack",
            "kind": "acknowledgment",
            "observedAt": NOW.isoformat(),
            "contentSha256": "a" * 64,
            "targetStatus": "done",
        },
    )


def open_session(client, data):
    return client.post(
        f"/v1/operations/sessions/{data['sessionId']}/open",
        headers=_auth("manager"),
        params={"storeId": DB_STORE_A},
    )


def test_prestart_change_requires_explicit_open_before_new_assignee_ack(lifecycle_stack, pg_admin):
    client = lifecycle_stack
    original = scheduled(client)
    response = change(client, original)
    capture("prestart-reassigned", response)
    assert response.status_code == 200, response.text
    changed = response.json()["data"]
    assert changed["lifecycle"] == "scheduled" and changed["openedAt"] is None
    assert changed["version"] == 2
    assert changed["items"][0]["assigneeId"] == STAFF_2
    assert changed["items"][0]["assignmentGeneration"] == 2
    assert changed["templateSha256"] == original["templateSha256"]
    assert changed["auditTimeline"][0]["eventType"] == "manager_reassigned"
    premature = ack(client, changed)
    assert premature.status_code == 409, premature.text
    capture("prestart-ack-denied", premature)
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_item_evidence").fetchone()["n"] == 0
    )
    opened = open_session(client, changed)
    assert opened.status_code == 200, opened.text
    assert opened.json()["data"]["lifecycle"] == "open"
    assert opened.json()["data"]["openedAt"] is not None
    old = ack(client, opened.json()["data"], actor="staff")
    assert old.status_code == 404, old.text
    completed = ack(client, opened.json()["data"])
    assert completed.status_code == 200, completed.text
    assert completed.json()["data"]["items"][0]["status"] == "done"
    capture("new-assignee-completed", completed)


def test_stale_prestart_change_does_not_add_generation_or_audit(lifecycle_stack, pg_admin):
    data = scheduled(lifecycle_stack)
    first = change(lifecycle_stack, data)
    assert first.status_code == 200, first.text
    stale = change(lifecycle_stack, data, target=STAFF)
    assert stale.status_code == 409, stale.text
    row = pg_admin.execute("SELECT lifecycle,opened_at,version FROM operation_sessions").fetchone()
    assert row == {"lifecycle": "scheduled", "opened_at": None, "version": 2}
    assert (
        pg_admin.execute("SELECT assignment_generation FROM operation_session_items").fetchone()[
            "assignment_generation"
        ]
        == 2
    )
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 1
    )


def test_failed_prestart_change_rolls_back_audit_assignment_and_version(
    lifecycle_stack, pg_admin, monkeypatch
):
    data = scheduled(lifecycle_stack)

    def fail(*args, **kwargs):
        raise OperationSessionConflict("injected failure after reassignment audit and item update")

    monkeypatch.setattr(PostgresOperationSessionService, "_update_session", staticmethod(fail))
    response = change(lifecycle_stack, data)
    assert response.status_code == 409, response.text
    assert pg_admin.execute(
        "SELECT lifecycle,opened_at,version FROM operation_sessions"
    ).fetchone() == {
        "lifecycle": "scheduled",
        "opened_at": None,
        "version": 1,
    }
    assert pg_admin.execute(
        "SELECT assignee_id,assignment_generation FROM operation_session_items"
    ).fetchone() == {
        "assignee_id": STAFF,
        "assignment_generation": 1,
    }
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 0
    )


def test_closed_session_cannot_be_reassigned(lifecycle_stack, pg_admin):
    client = lifecycle_stack
    data = scheduled(client)
    opened = open_session(client, data)
    assert opened.status_code == 200, opened.text
    done = ack(client, opened.json()["data"], actor="staff")
    assert done.status_code == 200, done.text
    closed = client.post(
        f"/v1/operations/sessions/{data['sessionId']}/close",
        headers=_auth("manager"),
        params={"storeId": DB_STORE_A},
    )
    assert closed.status_code == 200, closed.text
    rejected = change(client, closed.json()["data"])
    assert rejected.status_code == 409, rejected.text
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 0
    )


def raw_audit(
    conn,
    data,
    *,
    target=STAFF_2,
    previous=STAFF,
    version=None,
    actor="f02-manager-a",
    item="fridge-temperature",
    store=DB_STORE_A,
    tenant=DB_TENANT_A,
):
    version = data["version"] if version is None else version
    conn.execute(
        "INSERT INTO operation_session_audit_events(event_id,tenant_id,store_id,session_id,"
        "item_id,event_type,actor_ref,reason_ref,previous_assignee_id,new_assignee_id,"
        "from_session_version,to_session_version,occurred_at) "
        "VALUES (%s,%s,%s,%s,%s,'manager_reassigned',%s,'audit:raw-prestart',%s,%s,%s,%s,%s)",
        (
            str(uuid4()),
            tenant,
            store,
            data["sessionId"],
            item,
            actor,
            previous,
            target,
            version,
            version + 1,
            NOW,
        ),
    )


def raw_bump(conn, data):
    return conn.execute(
        "UPDATE operation_sessions SET version=version+1,updated_at=%s "
        "WHERE tenant_id=%s AND store_id=%s AND session_id=%s AND version=%s",
        (NOW, DB_TENANT_A, DB_STORE_A, data["sessionId"], data["version"]),
    ).rowcount


def test_raw_manager_can_commit_exact_audit_item_parent_reassignment(
    lifecycle_stack, pg_admin, app_conn_factory
):
    data = scheduled(lifecycle_stack)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="f02-manager-a", actor_role="store_manager").apply(
            conn
        )
        conn.execute(
            "SELECT 1 FROM operation_sessions WHERE session_id=%s FOR UPDATE", (data["sessionId"],)
        )
        raw_audit(conn, data)
        conn.execute(
            "UPDATE operation_session_items SET assignee_id=%s,assignment_generation=2,"
            "deterministic_check_refs=ARRAY['audit:raw-prestart'] WHERE session_id=%s",
            (STAFF_2, data["sessionId"]),
        )
        assert raw_bump(conn, data) == 1
    row = pg_admin.execute("SELECT lifecycle,opened_at,version FROM operation_sessions").fetchone()
    assert row == {"lifecycle": "scheduled", "opened_at": None, "version": 2}
    assert pg_admin.execute(
        "SELECT assignee_id,assignment_generation FROM operation_session_items"
    ).fetchone() == {
        "assignee_id": STAFF_2,
        "assignment_generation": 2,
    }


@pytest.mark.parametrize(
    "forgery", ["no-audit", "target-mismatch", "same-assignee", "future-version", "unrelated-item"]
)
def test_scheduled_cas_cannot_be_authorized_by_missing_or_unmatched_audit(
    lifecycle_stack, pg_admin, app_conn_factory, forgery
):
    data = scheduled(lifecycle_stack)
    with pytest.raises((InsufficientPrivilege, ForeignKeyViolation)):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, actor_id="f02-manager-a", actor_role="store_manager").apply(
                conn
            )
            if forgery == "target-mismatch":
                raw_audit(conn, data)
            elif forgery == "same-assignee":
                raw_audit(conn, data, target=STAFF)
            elif forgery == "future-version":
                raw_audit(conn, data, target=STAFF, previous=STAFF_2, version=99)
            elif forgery == "unrelated-item":
                raw_audit(conn, data, item="not-declared")
            raw_bump(conn, data)
    assert pg_admin.execute("SELECT version FROM operation_sessions").fetchone()["version"] == 1
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("version", [1, 2])
def test_old_or_forged_current_target_audit_cannot_fake_another_generation(
    lifecycle_stack, pg_admin, app_conn_factory, version
):
    data = scheduled(lifecycle_stack)
    changed = change(lifecycle_stack, data)
    assert changed.status_code == 200, changed.text
    data = changed.json()["data"]
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, actor_id="f02-manager-a", actor_role="store_manager").apply(
                conn
            )
            # New assignee already matches the current row; no item transition happened.
            raw_audit(conn, data, version=version)
            raw_bump(conn, data)
    assert pg_admin.execute("SELECT version FROM operation_sessions").fetchone()["version"] == 2
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 1
    )


def test_another_sessions_audit_cannot_authorize_scheduled_update(
    lifecycle_stack, pg_admin, app_conn_factory
):
    first, second = scheduled(lifecycle_stack), scheduled(lifecycle_stack)
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, actor_id="f02-manager-a", actor_role="store_manager").apply(
                conn
            )
            raw_audit(conn, second)
            raw_bump(conn, first)
    assert pg_admin.execute("SELECT max(version) AS v FROM operation_sessions").fetchone()["v"] == 1


@pytest.mark.parametrize("forgery", ["actor", "store", "tenant"])
def test_existing_audit_rls_rejects_actor_store_and_tenant_forgery(
    lifecycle_stack, pg_admin, app_conn_factory, forgery
):
    data = scheduled(lifecycle_stack)
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, actor_id="f02-manager-a", actor_role="store_manager").apply(
                conn
            )
            if forgery == "actor":
                raw_audit(conn, data, actor="f02-owner")
            elif forgery == "store":
                raw_audit(conn, data, store=DB_STORE_B)
            else:
                raw_audit(conn, data, tenant=DB_TENANT_B, store=DB_STORE_B)
            raw_bump(conn, data)
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("insert_audit", [False, True])
def test_staff_raw_sql_cannot_turn_assignment_permission_into_a_prestart_cas(
    lifecycle_stack, pg_admin, app_conn_factory, insert_audit
):
    data = scheduled(lifecycle_stack)
    with pytest.raises(InsufficientPrivilege):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, actor_id=STAFF, actor_role="staff").apply(conn)
            if insert_audit:
                raw_audit(conn, data, actor=STAFF)
            raw_bump(conn, data)
    assert pg_admin.execute("SELECT version FROM operation_sessions").fetchone()["version"] == 1


def test_scheduled_update_guard_preserves_invoker_search_path_and_existing_grants(pg_admin):
    row = pg_admin.execute(
        "SELECT prosecdef,proconfig,has_function_privilege('app',oid,'EXECUTE') AS app_execute,"
        "has_function_privilege('authenticated',oid,'EXECUTE') AS authenticated_execute "
        "FROM pg_proc WHERE oid='app.validate_operation_session_update()'::regprocedure"
    ).fetchone()
    assert row["prosecdef"] is False
    assert row["proconfig"] == ["search_path=pg_catalog, public, app"]
    assert row["app_execute"] and row["authenticated_execute"]


def test_multiple_prestart_reassignments_keep_the_run_unstarted(lifecycle_stack, pg_admin):
    data = scheduled(lifecycle_stack)
    first = change(lifecycle_stack, data)
    assert first.status_code == 200, first.text
    second = change(lifecycle_stack, first.json()["data"], target=STAFF)
    assert second.status_code == 200, second.text
    final = second.json()["data"]
    assert final["lifecycle"] == "scheduled" and final["openedAt"] is None
    assert final["version"] == 3 and final["items"][0]["assignmentGeneration"] == 3
    assert final["items"][0]["assigneeId"] == STAFF
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 2
    )


@pytest.mark.parametrize("tamper", ["due-at", "cas", "time", "phase", "opened-at"])
def test_even_an_exact_assignment_audit_cannot_weaken_original_session_guards(
    lifecycle_stack, pg_admin, app_conn_factory, tamper
):
    data = scheduled(lifecycle_stack)
    modifications = {
        "due-at": "version=version+1,due_at=due_at+interval '1 minute'",
        "cas": "version=version+2",
        "time": "version=version+1,updated_at=created_at-interval '1 minute'",
        "phase": "version=version+1,lifecycle='collecting',opened_at=created_at",
        "opened-at": "version=version+1,opened_at=created_at",
    }
    with pytest.raises((InsufficientPrivilege, CheckViolation)):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(DB_TENANT_A, actor_id="f02-manager-a", actor_role="store_manager").apply(
                conn
            )
            conn.execute(
                "SELECT 1 FROM operation_sessions WHERE session_id=%s FOR UPDATE",
                (data["sessionId"],),
            )
            raw_audit(conn, data)
            conn.execute(
                "UPDATE operation_session_items SET assignee_id=%s,assignment_generation=2,"
                "deterministic_check_refs=ARRAY['audit:raw-prestart'] WHERE session_id=%s",
                (STAFF_2, data["sessionId"]),
            )
            conn.execute(
                "UPDATE operation_sessions SET " + modifications[tamper] + " WHERE session_id=%s",
                (data["sessionId"],),
            )
    assert pg_admin.execute(
        "SELECT lifecycle,opened_at,version FROM operation_sessions"
    ).fetchone() == {
        "lifecycle": "scheduled",
        "opened_at": None,
        "version": 1,
    }
    assert pg_admin.execute(
        "SELECT assignee_id,assignment_generation FROM operation_session_items"
    ).fetchone() == {
        "assignee_id": STAFF,
        "assignment_generation": 1,
    }
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 0
    )
