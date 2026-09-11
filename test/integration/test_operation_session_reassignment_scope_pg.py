"""F02 reassignment uses the exact sealed item role and current membership."""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.infrastructure.api.operation_sessions import PostgresOperationSessionService
from src.infrastructure.persistence.operation_session_snapshot import frozen_plan
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_B, DB_TENANT_A
from test.integration.test_operation_session_assignees_pg import NOW, STORE_TWO, auth, schedule_body
from test.integration.test_operation_session_assignees_pg import stack as stack
from test.integration.test_operation_session_declaration_pg import payload, plan
from test.integration.test_operation_session_dependencies_pg import clone_with_snapshot

pytestmark = pytest.mark.integration


@pytest.fixture
def reassign_stack(stack, pg_admin):
    # The NULL-owner positive must not accidentally rely on its extra staff or A grant.
    pg_admin.execute(
        "DELETE FROM tenant_memberships WHERE user_id='owner-null' AND store_id IS NOT NULL"
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,'manager-b-other',%s,'store_manager','active')",
        (str(uuid4()), DB_TENANT_A, STORE_TWO),
    )
    return stack


def create_open(client, role="owner", assignee="owner-null"):
    body = schedule_body(client, role, assignee)
    created = client.post("/v1/operations/sessions", headers=auth(), json=body)
    assert created.status_code == 201, created.text
    session = created.json()["data"]["sessionId"]
    opened = client.post(
        f"/v1/operations/sessions/{session}/open", headers=auth(), params={"storeId": STORE_TWO}
    )
    assert opened.status_code == 200, opened.text
    return opened.json()["data"]


def reassign(client, data, target, *, actor="owner-null", version=None, store=STORE_TWO):
    return client.post(
        f"/v1/operations/sessions/{data['sessionId']}/reassign",
        headers=auth(actor),
        params={"storeId": store},
        json={
            "expectedVersion": data["version"] if version is None else version,
            "itemId": "role-check",
            "assigneeId": target,
            "reasonRef": "audit:shift-change",
        },
    )


def capture(name, response):
    if output := os.environ.get("STOREOS_REASSIGN_SAMPLE_DIR"):
        path = Path(output)
        path.mkdir(parents=True, exist_ok=True)
        (path / f"{name}.json").write_text(json.dumps(response.json(), indent=2), encoding="utf-8")


@pytest.mark.parametrize(
    "role,original",
    [("owner", "owner-null"), ("hq_admin", "hq-null"), ("store_manager", "manager-b")],
)
def test_store_staff_cannot_replace_a_different_pinned_required_role(
    reassign_stack, pg_admin, role, original
):
    data = create_open(reassign_stack, role, original)
    response = reassign(reassign_stack, data, "staff-b")
    assert response.status_code == 422, response.text
    row = pg_admin.execute(
        "SELECT assignee_id,assignment_generation FROM operation_session_items WHERE session_id=%s",
        (data["sessionId"],),
    ).fetchone()
    assert row == {"assignee_id": original, "assignment_generation": 1}
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize(
    "role,original,target",
    [
        ("owner", "owner-a", "owner-null"),
        ("owner", "owner-null", "owner-a"),
        ("hq_admin", "hq-a", "hq-null"),
        ("hq_admin", "hq-null", "hq-a"),
        ("store_manager", "manager-b-other", "manager-b"),
    ],
)
def test_current_matching_role_can_replace_assignee_and_complete(
    reassign_stack, role, original, target
):
    data = create_open(reassign_stack, role, original)
    response = reassign(reassign_stack, data, target)
    assert response.status_code == 200, response.text
    changed = response.json()["data"]
    item = changed["items"][0]
    assert item["assigneeId"] == target
    assert item["requiredRole"] == role
    assert item["assignmentGeneration"] == 2
    assert item["status"] == "missing"
    assert changed["version"] == data["version"] + 1
    assert changed["auditTimeline"][0]["eventType"] == "manager_reassigned"
    done = reassign_stack.post(
        f"/v1/operations/sessions/{data['sessionId']}/items/role-check/evidence",
        headers=auth(target),
        params={"storeId": STORE_TWO},
        json={
            "expectedVersion": changed["version"],
            "evidenceRef": f"test:{target}:reassigned",
            "kind": "check",
            "observedAt": NOW.isoformat(),
            "contentSha256": "a" * 64,
            "targetStatus": "done",
        },
    )
    assert done.status_code == 200, done.text
    assert done.json()["data"]["items"][0]["status"] == "done"
    capture(f"{target}-reassigned", response)


@pytest.mark.parametrize(
    "actor,store",
    [
        ("manager-a", STORE_TWO),
        ("owner-bound-a", STORE_TWO),
        ("foreign-owner", STORE_TWO),
        ("staff-b", STORE_TWO),
        ("auditor-b", STORE_TWO),
        ("revoked-owner", STORE_TWO),
        ("owner-null", DB_STORE_B),
    ],
)
def test_reassignment_preserves_current_caller_scope(reassign_stack, actor, store):
    data = create_open(reassign_stack)
    response = reassign(reassign_stack, data, "owner-a", actor=actor, store=store)
    assert response.status_code == 403, response.text


@pytest.mark.parametrize("target", ["foreign-owner", "revoked-owner", "hq-null", "auditor-b"])
def test_reassignment_rejects_ineligible_targets(reassign_stack, pg_admin, target):
    data = create_open(reassign_stack)
    response = reassign(reassign_stack, data, target)
    assert response.status_code == 422, response.text
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 0
    )


def test_reassignment_preserves_expected_version_and_does_not_duplicate_audit(
    reassign_stack, pg_admin
):
    data = create_open(reassign_stack)
    changed = reassign(reassign_stack, data, "owner-a")
    assert changed.status_code == 200, changed.text
    stale = reassign(reassign_stack, data, "owner-null")
    assert stale.status_code == 409, stale.text
    row = pg_admin.execute(
        "SELECT assignee_id,assignment_generation FROM operation_session_items WHERE session_id=%s",
        (data["sessionId"],),
    ).fetchone()
    assert row == {"assignee_id": "owner-a", "assignment_generation": 2}
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 1
    )
    capture("stale-version", stale)


def test_new_current_declaration_does_not_change_existing_sessions_required_role(reassign_stack):
    data = create_open(reassign_stack, "owner", "owner-null")
    newer = schedule_body(reassign_stack, "staff", "staff-b")
    assert newer["declarationRef"] != data["declaration"]["declarationRef"]
    wrong = reassign(reassign_stack, data, "staff-b")
    assert wrong.status_code == 422, wrong.text
    correct = reassign(reassign_stack, data, "owner-a")
    assert correct.status_code == 200, correct.text
    assert correct.json()["data"]["declaration"] == data["declaration"]


@pytest.mark.parametrize("tamper", [False, True])
def test_legacy_json_and_result_row_cannot_replace_sealed_role_authority(
    reassign_stack, pg_admin, app_conn_factory, tamper
):
    data = create_open(reassign_stack)
    parent = pg_admin.execute(
        "SELECT * FROM operation_sessions WHERE session_id=%s", (data["sessionId"],)
    ).fetchone()
    declaration = frozen_plan(parent)
    assert declaration is not None
    snapshot = deepcopy(PostgresOperationSessionService._template_snapshot(declaration))
    if tamper:
        snapshot[0]["required_role"] = "staff"
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="owner-null", actor_role="owner").apply(conn)
        cloned = clone_with_snapshot(conn, data["sessionId"], snapshot)
        conn.execute(
            "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,label,"
            "required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
            "minimum_evidence_count,acknowledgment_required,privacy_class,assignee_id,status) "
            "SELECT tenant_id,store_id,%s,item_id,label,%s,due_offset_minutes,severity_on_miss,"
            "allowed_evidence_kinds,minimum_evidence_count,acknowledgment_required,privacy_class,"
            "assignee_id,'missing' FROM operation_session_items WHERE session_id=%s",
            (cloned, "staff" if tamper else "owner", data["sessionId"]),
        )
    opened = reassign_stack.post(
        f"/v1/operations/sessions/{cloned}/open", headers=auth(), params={"storeId": STORE_TWO}
    )
    assert opened.status_code == 200, opened.text
    response = reassign(reassign_stack, opened.json()["data"], "staff-b" if tamper else "owner-a")
    assert response.status_code == (422 if tamper else 200), response.text
    if tamper:
        assert (
            pg_admin.execute(
                "SELECT count(*) AS n FROM operation_session_audit_events WHERE session_id=%s",
                (cloned,),
            ).fetchone()["n"]
            == 0
        )
        capture("legacy-role-tamper-denied", response)


@pytest.mark.parametrize("actor", ["owner-null", "manager-b"])
def test_brand_declaration_reassignment_uses_original_role_for_execution_store(
    reassign_stack, app_conn_factory, actor
):
    authored = plan()
    declaration = replace(
        authored,
        created_by="owner-null",
        items=(replace(authored.items[0], item_id="role-check", required_role="owner"),),
    )
    with app_conn_factory() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(DB_TENANT_A, actor_id="owner-null", actor_role="owner").apply(conn)
        PostgresStandardsWriter.plant_in_transaction(cur, declaration)
    response = reassign_stack.post(
        "/v1/operations/sessions",
        headers=auth(),
        json=payload(declaration, store=STORE_TWO, assignee="owner-null"),
    )
    assert response.status_code == 201, response.text
    session = response.json()["data"]["sessionId"]
    opened = reassign_stack.post(
        f"/v1/operations/sessions/{session}/open", headers=auth(), params={"storeId": STORE_TWO}
    )
    assert opened.status_code == 200, opened.text
    changed = reassign(reassign_stack, opened.json()["data"], "owner-a", actor=actor)
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["templateSha256"] == declaration.content_sha256
    assert changed.json()["data"]["items"][0]["requiredRole"] == "owner"


@pytest.mark.parametrize("change", ["revoke", "role-change"])
def test_reassignment_locks_target_grant_until_audit_and_generation_commit(
    reassign_stack, pg_admin, admin_conn_factory, monkeypatch, change
):
    data = create_open(reassign_stack)
    checked, release = Event(), Event()
    original = PostgresOperationSessionService._assignment_memberships

    def pause(*args, **kwargs):
        rows = original(*args, **kwargs)
        assert kwargs["lock"] is True
        checked.set()
        assert release.wait(5)
        return rows

    monkeypatch.setattr(
        PostgresOperationSessionService, "_assignment_memberships", staticmethod(pause)
    )

    def mutate():
        with admin_conn_factory() as conn:
            if change == "revoke":
                conn.execute(
                    "UPDATE tenant_memberships SET status='revoked' WHERE user_id='owner-a'"
                )
            else:
                conn.execute("UPDATE tenant_memberships SET role='staff' WHERE user_id='owner-a'")

    with ThreadPoolExecutor(max_workers=2) as pool:
        replacing = pool.submit(reassign, reassign_stack, data, "owner-a")
        assert checked.wait(5)
        mutation = pool.submit(mutate)
        try:
            waiting = False
            deadline = monotonic() + 5
            while monotonic() < deadline:
                waiting = pg_admin.execute(
                    "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE datname=current_database() "
                    "AND wait_event_type='Lock' "
                    "AND query LIKE 'UPDATE tenant_memberships%') AS waiting"
                ).fetchone()["waiting"]
                if waiting:
                    break
                sleep(0.02)
            assert waiting, "target role/status update must wait for reassignment to commit"
        finally:
            release.set()
        changed = replacing.result(timeout=5)
        assert changed.status_code == 200, changed.text
        mutation.result(timeout=5)
    monkeypatch.setattr(
        PostgresOperationSessionService, "_assignment_memberships", staticmethod(original)
    )
    retry = reassign(reassign_stack, changed.json()["data"], "owner-a")
    assert retry.status_code == 422, retry.text
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_audit_events").fetchone()["n"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT assignment_generation FROM operation_session_items WHERE session_id=%s",
            (data["sessionId"],),
        ).fetchone()["assignment_generation"]
        == 2
    )


def test_evidence_history_is_retained_but_does_not_satisfy_new_assignment(reassign_stack, pg_admin):
    data = create_open(reassign_stack)
    first = reassign_stack.post(
        f"/v1/operations/sessions/{data['sessionId']}/items/role-check/evidence",
        headers=auth(),
        params={"storeId": STORE_TWO},
        json={
            "expectedVersion": data["version"],
            "evidenceRef": "test:original:history",
            "kind": "check",
            "observedAt": NOW.isoformat(),
            "contentSha256": "a" * 64,
            "targetStatus": "done",
        },
    )
    assert first.status_code == 200, first.text
    changed = reassign(reassign_stack, first.json()["data"], "owner-a")
    assert changed.status_code == 200, changed.text
    item = changed.json()["data"]["items"][0]
    assert item["status"] == "missing" and item["assignmentGeneration"] == 2
    assert len(item["evidence"]) == 1
    assert item["evidence"][0]["activeAssignment"] is False
    assert item["evidence"][0]["submittedBy"] == "owner-null"
    audit = changed.json()["data"]["auditTimeline"][0]
    assert audit["actorRef"] == "owner-null" and audit["reasonRef"] == "audit:shift-change"
    assert audit["previousAssigneeId"] == "owner-null" and audit["newAssigneeId"] == "owner-a"
    assert audit["fromSessionVersion"] == first.json()["data"]["version"]
    assert audit["toSessionVersion"] == changed.json()["data"]["version"]
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_item_evidence").fetchone()["n"] == 1
    )
    capture("reassigned-with-history", changed)


@pytest.mark.parametrize(
    "role,original,target",
    [("staff", "staff-b", "staff-a"), ("store_manager", "manager-b", "manager-a")],
)
def test_store_bound_roles_cannot_be_reassigned_across_stores(
    reassign_stack, role, original, target
):
    data = create_open(reassign_stack, role, original)
    response = reassign(reassign_stack, data, target)
    assert response.status_code == 422, response.text
