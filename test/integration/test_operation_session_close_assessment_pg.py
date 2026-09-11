"""F02 staff collection -> authorized full assessment -> atomic close over real HTTP/PG."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    create_operation_session_router,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_operation_session_declaration_pg import NOW, auth, payload
from test.integration.test_operation_session_dependencies_pg import (
    clone_with_snapshot,
    submit,
    waive,
)
from test.integration.test_operation_session_dependencies_pg import (
    dependency_sessions as dependency_sessions,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def closing_sessions(dependency_sessions, pg_admin, app_conn_factory):
    _, create = dependency_sessions
    for actor, role in [("owner", "owner"), ("auditor", "auditor")]:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), DB_TENANT_A, actor, DB_STORE_A, role),
        )
    identities = {
        name: ProductIdentity(DB_TENANT_A, name, role, DB_STORE_A)
        for name, role in [
            ("owner", "owner"),
            ("manager", "store_manager"),
            ("staff-a", "staff"),
            ("staff-two", "staff"),
            ("unassigned", "staff"),
            ("auditor", "auditor"),
        ]
    }
    identities["hq"] = ProductIdentity(DB_TENANT_A, "hq", "hq_admin", None)
    identities["foreign"] = ProductIdentity(DB_TENANT_B, "foreign", "owner", DB_STORE_B)
    app = FastAPI()
    app.include_router(
        create_operation_session_router(
            identity_resolver=lambda token: identities[token],
            service=PostgresOperationSessionService(app_conn_factory, clock=lambda: NOW),
        )
    )
    return TestClient(app, raise_server_exceptions=False), create


def close(client, sid, actor="manager", store=DB_STORE_A):
    return client.post(
        f"/v1/operations/sessions/{sid}/close",
        headers=auth(actor),
        params={"storeId": store},
        json={},
    )


def completed(client, create, *, waived=False):
    sid, plan = create(split=True)
    if waived:
        first = waive(client, sid, "prepare", version=2)
        assert first.status_code == 200, first.text
        reassigned = client.post(
            f"/v1/operations/sessions/{sid}/reassign",
            headers=auth("manager"),
            params={"storeId": DB_STORE_A},
            json={
                "expectedVersion": 3,
                "itemId": "finish",
                "assigneeId": "unassigned",
                "reasonRef": "audit:shift-changed",
            },
        )
        assert reassigned.status_code == 200, reassigned.text
        final = submit(client, sid, "finish", actor="unassigned")
    else:
        first = submit(client, sid, "prepare", actor="staff-two")
        assert first.status_code == 200, first.text
        final = submit(client, sid, "finish")
    assert final.status_code == 200, final.text
    assert final.json()["data"]["lifecycle"] == "collecting"
    return sid, plan, final.json()["data"]["version"]


def state(pg, sid):
    return pg.execute("SELECT * FROM operation_sessions WHERE session_id=%s", (sid,)).fetchone()


def history(pg, sid):
    return (
        pg.execute(
            "SELECT * FROM operation_session_items WHERE session_id=%s ORDER BY item_id", (sid,)
        ).fetchall(),
        pg.execute(
            "SELECT * FROM operation_item_evidence WHERE session_id=%s ORDER BY evidence_id", (sid,)
        ).fetchall(),
        pg.execute(
            "SELECT * FROM operation_session_audit_events WHERE session_id=%s ORDER BY event_id",
            (sid,),
        ).fetchall(),
    )


@pytest.mark.parametrize("actor", ["owner", "manager"])
@pytest.mark.parametrize("waived", [False, True])
def test_manager_closes_complete_staff_collection_and_preserves_pin_and_evidence(
    closing_sessions, pg_admin, actor, waived
):
    client, create = closing_sessions
    sid, plan, version = completed(client, create, waived=waived)
    before = state(pg_admin, sid)
    histories = history(pg_admin, sid)
    response = close(client, sid, actor)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["lifecycle"] == "closed"
    assert data["version"] == version + 2
    assert data["templateSha256"] == plan.content_sha256
    assert data["declaration"]["contentSha256"] == plan.content_sha256
    after = state(pg_admin, sid)
    for key in [
        "template_id",
        "template_version",
        "template_sha256",
        "template_snapshot",
        "opened_at",
        "due_at",
        "created_at",
    ]:
        assert after[key] == before[key]
    assert history(pg_admin, sid) == histories
    assert close(client, sid, actor).status_code == 409
    assert (
        submit(client, sid, "finish", actor="unassigned" if waived else "staff-a").status_code
        == 409
    )
    assert state(pg_admin, sid) == after
    assert history(pg_admin, sid) == histories


@pytest.mark.parametrize("status", ["missing", "uncertain", "rejected"])
def test_manager_cannot_close_incomplete_items(closing_sessions, pg_admin, status):
    client, create = closing_sessions
    sid, _ = create(split=True)
    assert submit(client, sid, "prepare", actor="staff-two").status_code == 200
    if status != "missing":
        assert submit(client, sid, "finish", status=status).status_code == 200
    before = state(pg_admin, sid)
    assert close(client, sid).status_code == 409
    assert state(pg_admin, sid) == before


@pytest.mark.parametrize("actor", ["staff-a", "staff-two", "auditor", "foreign"])
def test_only_authorized_manager_can_assess_all_assignees(closing_sessions, pg_admin, actor):
    client, create = closing_sessions
    sid, _, _ = completed(client, create)
    before = state(pg_admin, sid)
    assert close(client, sid, actor).status_code == 403
    assert state(pg_admin, sid) == before


def test_revoked_manager_cannot_use_prior_close_authority(closing_sessions, pg_admin):
    client, create = closing_sessions
    sid, _, _ = completed(client, create)
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='manager'")
    before = state(pg_admin, sid)
    assert close(client, sid).status_code == 403
    assert state(pg_admin, sid) == before


def test_unstarted_session_cannot_be_closed(closing_sessions, pg_admin):
    client, create = closing_sessions
    _, plan = create()
    body = payload(plan)
    body["businessDate"] = "2026-09-11"
    created = client.post("/v1/operations/sessions", headers=auth(), json=body)
    assert created.status_code == 201, created.text
    sid = created.json()["data"]["sessionId"]
    before = state(pg_admin, sid)
    assert close(client, sid).status_code == 409
    assert state(pg_admin, sid) == before


@pytest.mark.parametrize("snapshot_kind", ["rich", "legacy"])
@pytest.mark.parametrize("submitter", ["staff-two", "manager"])
def test_missing_declared_result_cannot_be_mistaken_for_a_complete_collection(
    closing_sessions, app_conn_factory, pg_admin, snapshot_kind, submitter
):
    client, create = closing_sessions
    original, plan = create(split=True)
    snapshot = state(pg_admin, original)["template_snapshot"]
    if snapshot_kind == "legacy":
        snapshot = PostgresOperationSessionService._template_snapshot(plan)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
        sid = clone_with_snapshot(conn, original, snapshot)
        conn.execute(
            "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,label,"
            "required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
            "minimum_evidence_count,acknowledgment_required,privacy_class,assignee_id,status) "
            "SELECT tenant_id,store_id,%s,item_id,label,required_role,due_offset_minutes,"
            "severity_on_miss,allowed_evidence_kinds,minimum_evidence_count,"
            "acknowledgment_required,privacy_class,assignee_id,'missing' "
            "FROM operation_session_items WHERE session_id=%s AND item_id='prepare'",
            (sid, original),
        )
    opened = client.post(
        f"/v1/operations/sessions/{sid}/open", headers=auth(), params={"storeId": DB_STORE_A}
    )
    assert opened.status_code == 200, opened.text
    assert submit(client, sid, "prepare", actor=submitter).status_code == 200
    before = state(pg_admin, sid)
    assert close(client, sid).status_code == 409
    assert state(pg_admin, sid) == before


def test_store_manager_cannot_close_the_same_id_in_another_store(closing_sessions, pg_admin):
    client, create = closing_sessions
    sid, _, _ = completed(client, create)
    before = state(pg_admin, sid)
    assert close(client, sid, store=DB_STORE_B).status_code == 403
    assert state(pg_admin, sid) == before


def test_unaudited_raw_waiver_cannot_satisfy_manager_close(
    closing_sessions, app_conn_factory, pg_admin
):
    client, create = closing_sessions
    original, _ = create(split=True, dependencies=False)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
        sid = clone_with_snapshot(conn, original, state(pg_admin, original)["template_snapshot"])
        conn.execute(
            "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,label,"
            "required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
            "minimum_evidence_count,acknowledgment_required,privacy_class,assignee_id,status,"
            "override_ref) SELECT tenant_id,store_id,%s,item_id,label,required_role,"
            "due_offset_minutes,severity_on_miss,allowed_evidence_kinds,minimum_evidence_count,"
            "acknowledgment_required,privacy_class,assignee_id,"
            "CASE item_id WHEN 'prepare' THEN 'waived' ELSE 'missing' END,"
            "CASE item_id WHEN 'prepare' THEN 'audit:unproved' ELSE NULL END "
            "FROM operation_session_items WHERE session_id=%s",
            (sid, original),
        )
    opened = client.post(
        f"/v1/operations/sessions/{sid}/open", headers=auth(), params={"storeId": DB_STORE_A}
    )
    assert opened.status_code == 200, opened.text
    assert submit(client, sid, "finish", actor="manager").status_code == 200
    before = state(pg_admin, sid)
    assert before["lifecycle"] == "assessing"
    assert close(client, sid).status_code == 409
    assert state(pg_admin, sid) == before
    confirmed = waive(client, sid, "prepare", version=before["version"])
    assert confirmed.status_code == 200, confirmed.text
    assert close(client, sid).status_code == 200


@pytest.mark.parametrize("fail_after", ["assessing", "closed"])
def test_two_transition_close_rolls_back_atomically_on_request_failure(
    closing_sessions, pg_admin, monkeypatch, fail_after
):
    client, create = closing_sessions
    sid, _, _ = completed(client, create)
    before = state(pg_admin, sid)
    histories = history(pg_admin, sid)
    original = PostgresOperationSessionService._update_session
    observed = []

    def fail(cur, desired, expected_version):
        original(cur, desired, expected_version)
        cur.execute("SELECT lifecycle,version FROM operation_sessions WHERE session_id=%s", (sid,))
        observed.append(dict(cur.fetchone()))
        if desired.lifecycle.value == fail_after:
            raise RuntimeError("synthetic failure after successful SQL statement")

    monkeypatch.setattr(PostgresOperationSessionService, "_update_session", staticmethod(fail))
    response = close(client, sid)
    assert response.status_code == 500, response.text
    assert observed and observed[-1]["lifecycle"] == fail_after
    assert observed[0]["version"] == before["version"] + 1
    assert state(pg_admin, sid) == before
    assert history(pg_admin, sid) == histories
    monkeypatch.setattr(PostgresOperationSessionService, "_update_session", staticmethod(original))
    assert close(client, sid).status_code == 200
