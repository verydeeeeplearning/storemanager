"""HQ03 first execution admission: real HTTP, app-role RLS, immutable declaration pin."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemDefinition,
)
from src.domain.entities.work_plan import Anchor, Recurrence, WorkGate, WorkPlan
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    create_operation_session_router,
)
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration
NOW = datetime(2026, 9, 10, 9, tzinfo=UTC)
STORE_2 = "aaaaaaaa-3333-4333-8333-333333333333"


def auth(actor="hq"):
    return {"Authorization": f"Bearer {actor}"}


def plan(**changes):
    first = OperationItemDefinition(
        item_id="prepare",
        label="준비",
        required_role="staff",
        due_offset_minutes=10,
        severity_on_miss="warning",
        evidence_rule=OperationEvidenceRule((EvidenceKind.CHECK,), 1),
        privacy_class="internal",
        standard_text="담당자가 기기의 실제 상태를 확인한다.",
        provisional=True,
        default_source="manual:initial-standard",
    )
    return replace(
        WorkPlan(
            template_id=str(uuid4()),
            tenant_id=DB_TENANT_A,
            store_id=None,
            operation_kind="open",
            version=1,
            effective_from=NOW - timedelta(days=1),
            timezone="Asia/Seoul",
            calendar_rule="business-day",
            created_by="hq",
            items=(
                first,
                replace(
                    first,
                    item_id="finish",
                    label="마무리",
                    depends_on=("prepare",),
                    provisional=False,
                    default_source=None,
                ),
            ),
            recurrence=Recurrence.DAILY,
            anchor=Anchor.BACKWARD,
            lead_days=(2, 1),
        ),
        **changes,
    )


def payload(declaration, store=DB_STORE_A, assignee="staff-a", **changes):
    return {
        "storeId": store,
        "operationKind": declaration.operation_kind,
        "businessDate": NOW.date().isoformat(),
        "templateVersion": declaration.version,
        "dueAt": (NOW + timedelta(hours=1)).isoformat(),
        "assignments": [
            {"itemId": item.item_id, "assigneeId": assignee} for item in declaration.items
        ],
        "declarationRef": f"template:{declaration.template_id}@{declaration.version}",
        "expectedContentSha256": declaration.content_sha256,
        **changes,
    }


@pytest.fixture
def hq_sessions(seed_tenants, pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,%s)", (STORE_2, DB_TENANT_A, "Second")
    )
    identities = {}
    for actor, tenant, store, role in (
        ("hq", DB_TENANT_A, None, "hq_admin"),
        ("manager", DB_TENANT_A, DB_STORE_A, "store_manager"),
        ("staff-a", DB_TENANT_A, DB_STORE_A, "staff"),
        ("staff-b", DB_TENANT_A, STORE_2, "staff"),
        ("auditor", DB_TENANT_A, DB_STORE_A, "auditor"),
        ("foreign", DB_TENANT_B, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant, actor, store, role),
        )
        identities[actor] = ProductIdentity(tenant, actor, role, store)
    app = FastAPI()
    app.include_router(
        create_operation_session_router(
            identity_resolver=lambda token: identities[token],
            service=PostgresOperationSessionService(app_conn_factory, clock=lambda: NOW),
        )
    )

    def plant(declaration):
        with (
            app_conn_factory() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
            PostgresStandardsWriter.plant_in_transaction(cur, declaration)
        return declaration

    return TestClient(app), plant


@pytest.mark.parametrize("kind", ["open", "close"])
def test_brand_pin_is_identical_across_two_real_execution_stores(hq_sessions, pg_admin, kind):
    client, plant = hq_sessions
    declaration = plant(plan(operation_kind=kind))
    sessions = []
    for store, actor in ((DB_STORE_A, "staff-a"), (STORE_2, "staff-b")):
        response = client.post(
            "/v1/operations/sessions", headers=auth(), json=payload(declaration, store, actor)
        )
        assert response.status_code == 201, response.text
        data = response.json()["data"]
        sessions.append(data["sessionId"])
        assert data["storeId"] == store
        assert data["templateId"] == declaration.template_id
        assert data["templateSha256"] == declaration.content_sha256
        assert {item["assigneeId"] for item in data["items"]} == {actor}
        assert {item["itemId"]: item["dependsOn"] for item in data["items"]}["finish"] == [
            "prepare"
        ]
        assert data["items"][0]["standardText"] == declaration.items[0].standard_text
        detail = client.get(
            f"/v1/operations/sessions/{data['sessionId']}",
            headers=auth(actor),
            params={"storeId": store},
        )
        assert detail.status_code == 200, detail.text
        assert detail.json()["data"]["declaration"]["recurrence"] == "daily"
        assert detail.json()["data"]["declaration"]["leadDays"] == [2, 1]
        snapshot = pg_admin.execute(
            "SELECT template_snapshot FROM operation_sessions WHERE session_id=%s",
            (data["sessionId"],),
        ).fetchone()["template_snapshot"]
        assert snapshot["schema_version"] == 1
        assert snapshot["canonical_body"] == declaration.canonical_payload()
    assert sessions[0] != sessions[1]


@pytest.mark.parametrize(
    "field,value",
    [
        ("expectedContentSha256", "0" * 64),
        ("declarationRef", "template:99999999-9999-4999-8999-999999999999@1"),
        ("templateVersion", 2),
    ],
)
def test_stale_or_different_pin_is_conflict(hq_sessions, pg_admin, field, value):
    client, plant = hq_sessions
    declaration = plant(plan())
    response = client.post(
        "/v1/operations/sessions", headers=auth(), json=payload(declaration, **{field: value})
    )
    assert response.status_code == 409, response.text
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 0


def test_exact_replay_and_different_binding(hq_sessions):
    client, plant = hq_sessions
    declaration = plant(plan())
    body = payload(declaration)
    first = client.post("/v1/operations/sessions", headers=auth(), json=body)
    assert first.status_code == 201, first.text
    again = client.post("/v1/operations/sessions", headers=auth(), json=body)
    assert (
        again.status_code == 201
        and again.json()["data"]["sessionId"] == first.json()["data"]["sessionId"]
    )
    changed = client.post(
        "/v1/operations/sessions",
        headers=auth(),
        json={**body, "dueAt": (NOW + timedelta(hours=2)).isoformat()},
    )
    assert changed.status_code == 409


def test_new_override_with_same_version_does_not_replay_old_brand_session(hq_sessions):
    client, plant = hq_sessions
    brand = plant(plan())
    response = client.post("/v1/operations/sessions", headers=auth(), json=payload(brand))
    assert response.status_code == 201, response.text
    local = plant(plan(store_id=DB_STORE_A))
    replacement_pin = client.post("/v1/operations/sessions", headers=auth(), json=payload(local))
    assert replacement_pin.status_code == 201, replacement_pin.text
    assert replacement_pin.json()["data"]["sessionId"] != response.json()["data"]["sessionId"]
    replay = client.post("/v1/operations/sessions", headers=auth(), json=payload(local))
    assert replay.json() == replacement_pin.json()


@pytest.mark.parametrize(
    "actor,store,assignee",
    [
        ("manager", STORE_2, "staff-b"),
        ("hq", DB_STORE_B, "foreign"),
        ("staff-a", DB_STORE_A, "staff-a"),
        ("auditor", DB_STORE_A, "staff-a"),
        ("foreign", DB_STORE_A, "staff-a"),
    ],
)
def test_execution_scope_and_authority(hq_sessions, actor, store, assignee):
    client, plant = hq_sessions
    declaration = plant(plan())
    response = client.post(
        "/v1/operations/sessions", headers=auth(actor), json=payload(declaration, store, assignee)
    )
    assert response.status_code == 403, response.text


def test_assignee_membership_is_live_in_same_store_even_on_replay(hq_sessions, pg_admin):
    client, plant = hq_sessions
    declaration = plant(plan())
    wrong = client.post(
        "/v1/operations/sessions", headers=auth(), json=payload(declaration, assignee="staff-b")
    )
    assert wrong.status_code == 422, wrong.text
    first = client.post("/v1/operations/sessions", headers=auth(), json=payload(declaration))
    assert first.status_code == 201
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='staff-a'")
    replay = client.post("/v1/operations/sessions", headers=auth(), json=payload(declaration))
    assert replay.status_code == 422, replay.text


def test_current_resolution_rejects_future_brand_and_store_override_mismatch(hq_sessions):
    client, plant = hq_sessions
    brand = plant(plan())
    future = plant(replace(brand, version=2, effective_from=NOW + timedelta(days=1)))
    assert (
        client.post("/v1/operations/sessions", headers=auth(), json=payload(future)).status_code
        == 409
    )
    plant(plan(store_id=DB_STORE_A))
    assert (
        client.post("/v1/operations/sessions", headers=auth(), json=payload(brand)).status_code
        == 409
    )


@pytest.mark.parametrize("explicit_ref", [True, False])
def test_unevaluated_gates_cannot_be_bypassed_by_legacy_input(hq_sessions, pg_admin, explicit_ref):
    client, plant = hq_sessions
    declaration = plant(
        plan(store_id=DB_STORE_A, gates=(WorkGate("law", "needs-reviewed-evaluation", "block"),))
    )
    body = payload(declaration)
    if not explicit_ref:
        del body["declarationRef"]
        del body["expectedContentSha256"]
    response = client.post("/v1/operations/sessions", headers=auth(), json=body)
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "gate_evaluation_unavailable"
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 0


def test_unsupported_kind_and_unpaired_reference_are_rejected(hq_sessions):
    client, plant = hq_sessions
    declaration = plant(plan())
    for changes in (
        {"operationKind": "rollout"},
        {"declarationRef": None},
        {"expectedContentSha256": None},
    ):
        response = client.post(
            "/v1/operations/sessions", headers=auth(), json=payload(declaration, **changes)
        )
        assert response.status_code == 422, response.text


def test_legacy_array_and_rich_snapshot_both_read(hq_sessions, pg_admin):
    client, plant = hq_sessions
    declaration = plant(plan(store_id=DB_STORE_A))
    body = payload(declaration)
    del body["declarationRef"]
    del body["expectedContentSha256"]
    created = client.post("/v1/operations/sessions", headers=auth(), json=body)
    assert created.status_code == 201, created.text
    session = created.json()["data"]["sessionId"]
    from psycopg.types.json import Jsonb

    # Reproduce the pre-0130 persisted format, preserving the actual item rows.
    pg_admin.execute("ALTER TABLE operation_sessions DISABLE TRIGGER operation_sessions_cas")
    try:
        pg_admin.execute(
            "UPDATE operation_sessions SET template_snapshot=%s WHERE session_id=%s",
            (
                Jsonb(PostgresOperationSessionService._template_snapshot(declaration)),
                session,
            ),
        )
    finally:
        pg_admin.execute("ALTER TABLE operation_sessions ENABLE TRIGGER operation_sessions_cas")
    detail = client.get(
        f"/v1/operations/sessions/{session}",
        headers=auth("staff-a"),
        params={"storeId": DB_STORE_A},
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["declaration"] is None
    assert {i["label"] for i in detail.json()["data"]["items"]} == {
        i.label for i in declaration.items
    }


def test_manager_can_schedule_inherited_brand_without_hq_role(hq_sessions):
    client, plant = hq_sessions
    declaration = plant(plan())
    response = client.post(
        "/v1/operations/sessions", headers=auth("manager"), json=payload(declaration)
    )
    assert response.status_code == 201, response.text


def test_manager_revocation_denies_exact_replay(hq_sessions, pg_admin):
    client, plant = hq_sessions
    declaration = plant(plan())
    assert (
        client.post(
            "/v1/operations/sessions", headers=auth("manager"), json=payload(declaration)
        ).status_code
        == 201
    )
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='manager'")
    assert (
        client.post(
            "/v1/operations/sessions", headers=auth("manager"), json=payload(declaration)
        ).status_code
        == 403
    )


def append_child(cur, declaration, kind):
    if kind == "item":
        cur.execute(
            "INSERT INTO "
            "operation_template_items(tenant_id,store_id,template_id,template_version,item_id,label,"
            "required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,minimum_evidence_count,"
            "acknowledgment_required,privacy_class) VALUES "
            "(%s,%s,%s,%s,'late','Late','staff',0,'warning',"
            "ARRAY['check'],1,false,'internal')",
            (
                declaration.tenant_id,
                declaration.store_id,
                declaration.template_id,
                declaration.version,
            ),
        )
    else:
        cur.execute(
            "INSERT INTO "
            "work_plan_gates(tenant_id,template_id,template_version,gate_id,condition,"
            "on_violation) "
            "VALUES (%s,%s,%s,'late','unknown','block')",
            (declaration.tenant_id, declaration.template_id, declaration.version),
        )


@pytest.mark.parametrize("kind", ["item", "gate"])
def test_execution_without_distribution_seals_late_children(hq_sessions, app_conn_factory, kind):
    from psycopg.errors import InsufficientPrivilege

    client, plant = hq_sessions
    declaration = plant(plan())
    created = client.post("/v1/operations/sessions", headers=auth(), json=payload(declaration))
    assert created.status_code == 201, created.text
    with pytest.raises(InsufficientPrivilege, match="executed declaration"):
        with (
            app_conn_factory() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
            append_child(cur, declaration, kind)


def test_append_committing_before_pin_must_fail_digest_revalidation(
    hq_sessions, app_conn_factory, pg_admin
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep

    client, plant = hq_sessions
    declaration = plant(plan())
    inserted, release = Event(), Event()

    def append():
        with (
            app_conn_factory() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
            append_child(cur, declaration, "item")
            inserted.set()
            assert release.wait(5)

    with ThreadPoolExecutor(max_workers=2) as pool:
        writing = pool.submit(append)
        assert inserted.wait(5)
        scheduling = pool.submit(
            client.post, "/v1/operations/sessions", headers=auth(), json=payload(declaration)
        )
        try:
            deadline = monotonic() + 5
            while monotonic() < deadline:
                waiting = pg_admin.execute(
                    "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE "
                    "datname=current_database() AND wait_event='advisory') AS waiting"
                ).fetchone()["waiting"]
                if waiting:
                    break
                sleep(0.02)
            assert waiting, "schedule must wait on the declaration content lock"
        finally:
            release.set()
        writing.result(timeout=5)
        response = scheduling.result(timeout=5)
    assert response.status_code == 409, response.text
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 0


def test_pin_winning_lock_rejects_waiting_late_child(
    hq_sessions, app_conn_factory, pg_admin, monkeypatch
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep

    from psycopg.errors import InsufficientPrivilege

    client, plant = hq_sessions
    declaration = plant(plan())
    locked, release = Event(), Event()
    original = PostgresOperationSessionService._require_assignees

    def pause(*args, **kwargs):
        original(*args, **kwargs)
        locked.set()
        assert release.wait(5)

    monkeypatch.setattr(PostgresOperationSessionService, "_require_assignees", staticmethod(pause))

    def append():
        with (
            app_conn_factory() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
            append_child(cur, declaration, "item")

    with ThreadPoolExecutor(max_workers=2) as pool:
        scheduling = pool.submit(
            client.post, "/v1/operations/sessions", headers=auth(), json=payload(declaration)
        )
        assert locked.wait(5)
        writing = pool.submit(append)
        try:
            deadline = monotonic() + 5
            while monotonic() < deadline:
                waiting = pg_admin.execute(
                    "SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE "
                    "datname=current_database() AND wait_event='advisory') AS waiting"
                ).fetchone()["waiting"]
                if waiting:
                    break
                sleep(0.02)
            assert waiting, "late child must wait on the session's content lock"
        finally:
            release.set()
        response = scheduling.result(timeout=5)
        with pytest.raises(InsufficientPrivilege, match="executed declaration"):
            writing.result(timeout=5)
    assert response.status_code == 201, response.text


@pytest.mark.parametrize(
    "snapshot",
    [
        {},
        {"schema_version": 1},
        {
            "schema_version": 1,
            "canonical_body": None,
            "tenant_id": DB_TENANT_A,
            "effective_from": NOW.isoformat(),
            "created_by": "hq",
        },
    ],
)
def test_incomplete_rich_snapshot_is_not_accepted_by_sql(hq_sessions, pg_admin, snapshot):
    from psycopg.errors import CheckViolation
    from psycopg.types.json import Jsonb

    client, plant = hq_sessions
    declaration = plant(plan())
    body = payload(declaration)
    created = client.post("/v1/operations/sessions", headers=auth(), json=body)
    assert created.status_code == 201, created.text
    with pytest.raises(CheckViolation):
        pg_admin.execute(
            "INSERT INTO operation_sessions SELECT tenant_id,store_id,%s,operation_kind,"
            "business_date+1,template_id,template_version,template_sha256,%s,lifecycle,opened_at,"
            "due_at,closed_at,version,created_at,updated_at FROM operation_sessions "
            "WHERE session_id=%s",
            (str(uuid4()), Jsonb(snapshot), created.json()["data"]["sessionId"]),
        )


@pytest.mark.parametrize("other_store,other_kind", [(STORE_2, "open"), (DB_STORE_A, "close")])
def test_raw_execution_pin_cannot_change_declaration_scope_or_kind(
    hq_sessions, pg_admin, other_store, other_kind
):
    from psycopg.errors import InsufficientPrivilege

    client, plant = hq_sessions
    declaration = plant(plan(store_id=DB_STORE_A))
    created = client.post("/v1/operations/sessions", headers=auth(), json=payload(declaration))
    assert created.status_code == 201, created.text
    with pytest.raises(InsufficientPrivilege, match="scope or kind"):
        pg_admin.execute(
            "INSERT INTO operation_sessions SELECT tenant_id,%s,%s,%s,business_date+1,template_id,"
            "template_version,template_sha256,template_snapshot,lifecycle,opened_at,"
            "due_at,closed_at,version,created_at,updated_at FROM operation_sessions "
            "WHERE session_id=%s",
            (other_store, str(uuid4()), other_kind, created.json()["data"]["sessionId"]),
        )
