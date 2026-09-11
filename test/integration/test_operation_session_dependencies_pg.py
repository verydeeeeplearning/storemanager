"""Real F02 HTTP/PG dependency admission, with two assignees and unchanged RLS."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege, LockNotAvailable
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    create_operation_session_router,
)
from src.infrastructure.persistence.standards_writer import PostgresStandardsWriter
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_operation_session_declaration_pg import NOW, auth, payload, plan

pytestmark = pytest.mark.integration


@pytest.fixture
def dependency_sessions(seed_tenants, pg_admin, app_conn_factory):
    identities = {}
    for actor, tenant, store, role in (
        ("hq", DB_TENANT_A, None, "hq_admin"),
        ("manager", DB_TENANT_A, DB_STORE_A, "store_manager"),
        ("staff-a", DB_TENANT_A, DB_STORE_A, "staff"),
        ("staff-two", DB_TENANT_A, DB_STORE_A, "staff"),
        ("unassigned", DB_TENANT_A, DB_STORE_A, "staff"),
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
    client = TestClient(app)

    def create(*, split=False, dependencies=True):
        declaration = plan()
        if not dependencies:
            declaration = replace(
                declaration, items=tuple(replace(i, depends_on=()) for i in declaration.items)
            )
        with (
            app_conn_factory() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
            PostgresStandardsWriter.plant_in_transaction(cur, declaration)
        body = payload(declaration)
        if split:
            body["assignments"][0]["assigneeId"] = "staff-two"
        response = client.post("/v1/operations/sessions", headers=auth(), json=body)
        assert response.status_code == 201, response.text
        sid = response.json()["data"]["sessionId"]
        opened = client.post(
            f"/v1/operations/sessions/{sid}/open", headers=auth(), params={"storeId": DB_STORE_A}
        )
        assert opened.status_code == 200, opened.text
        return sid, declaration

    return client, create


def submit(client, sid, item, *, actor="staff-a", status="done", version=None, evidence_ref=None):
    if version is None:
        version = client.get(
            f"/v1/operations/sessions/{sid}", headers=auth(actor), params={"storeId": DB_STORE_A}
        ).json()["data"]["version"]
    return client.post(
        f"/v1/operations/sessions/{sid}/items/{item}/evidence",
        headers=auth(actor),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": version,
            "evidenceRef": evidence_ref or f"evidence:{uuid4()}",
            "kind": "check",
            "observedAt": NOW.isoformat(),
            "contentSha256": "a" * 64,
            "targetStatus": status,
        },
    )


def waive(client, sid, item, *, version):
    return client.post(
        f"/v1/operations/sessions/{sid}/items/{item}/waive",
        headers=auth("manager"),
        params={"storeId": DB_STORE_A},
        json={"expectedVersion": version, "reasonRef": "audit:manager-exception"},
    )


@pytest.mark.parametrize("split", [False, True])
def test_http_cannot_finish_dependent_before_predecessor(dependency_sessions, pg_admin, split):
    client, create = dependency_sessions
    sid, declaration = create(split=split)
    response = submit(client, sid, "finish")
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == {"code": "operation_dependencies_unresolved"}
    row = pg_admin.execute(
        "SELECT version,template_sha256,template_snapshot FROM operation_sessions "
        "WHERE session_id=%s",
        (sid,),
    ).fetchone()
    assert row["version"] == 2
    assert row["template_sha256"] == declaration.content_sha256
    assert row["template_snapshot"]["canonical_body"] == declaration.canonical_payload()
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM operation_item_evidence WHERE session_id=%s", (sid,)
        ).fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("predecessor", ["done", "waived"])
@pytest.mark.parametrize("split", [False, True])
def test_settled_predecessor_allows_actual_submit_without_foreign_result_disclosure(
    dependency_sessions, predecessor, split
):
    client, create = dependency_sessions
    sid, _ = create(split=split)
    if predecessor == "waived":
        first = waive(client, sid, "prepare", version=2)
    else:
        first = submit(
            client,
            sid,
            "prepare",
            actor="staff-two" if split else "staff-a",
            evidence_ref="evidence:private-predecessor",
        )
    assert first.status_code == 200, first.text
    detail = client.get(
        f"/v1/operations/sessions/{sid}", headers=auth("staff-a"), params={"storeId": DB_STORE_A}
    )
    assert detail.status_code == 200, detail.text
    items = detail.json()["data"]["items"]
    assert next(i for i in items if i["itemId"] == "finish")["dependenciesSatisfied"] is True
    if split:
        assert [i["itemId"] for i in items] == ["finish"]
        assert "private-predecessor" not in detail.text
        assert "staff-two" not in detail.text
    last = submit(client, sid, "finish")
    assert last.status_code == 200, last.text
    assert (
        next(i for i in last.json()["data"]["items"] if i["itemId"] == "finish")["status"] == "done"
    )


def test_missing_predecessor_readiness_is_false_not_a_foreign_result(dependency_sessions):
    client, create = dependency_sessions
    sid, _ = create(split=True)
    response = client.get(
        f"/v1/operations/sessions/{sid}", headers=auth("staff-a"), params={"storeId": DB_STORE_A}
    )
    assert response.status_code == 200, response.text
    (item,) = response.json()["data"]["items"]
    assert item["dependenciesSatisfied"] is False
    assert item["dependsOn"] == ["prepare"]
    assert "staff-two" not in response.text


def test_existing_observation_and_manager_exception_paths_survive(dependency_sessions):
    client, create = dependency_sessions
    sid, _ = create(split=True)
    observed = submit(client, sid, "finish", status="uncertain")
    assert observed.status_code == 200, observed.text
    waived = waive(client, sid, "finish", version=3)
    assert waived.status_code == 200, waived.text
    assert (
        next(i for i in waived.json()["data"]["items"] if i["itemId"] == "finish")["status"]
        == "waived"
    )


def test_legacy_items_without_dependencies_remain_independent(dependency_sessions):
    client, create = dependency_sessions
    sid, _ = create(split=True, dependencies=False)
    response = submit(client, sid, "finish")
    assert response.status_code == 200, response.text


def test_same_actor_repeated_evidence_cannot_add_duplicate_or_mutate_history(
    dependency_sessions, pg_admin
):
    client, create = dependency_sessions
    sid, _ = create()
    assert submit(client, sid, "prepare").status_code == 200
    first = submit(client, sid, "finish", version=3, evidence_ref="evidence:exact-repeat")
    assert first.status_code == 200, first.text
    again = submit(client, sid, "finish", version=3, evidence_ref="evidence:exact-repeat")
    assert again.status_code == 409, again.text
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM operation_item_evidence "
            "WHERE evidence_ref='evidence:exact-repeat'"
        ).fetchone()["n"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT version FROM operation_sessions WHERE session_id=%s", (sid,)
        ).fetchone()["version"]
        == 4
    )


def test_client_cannot_inject_dependency_readiness(dependency_sessions):
    client, create = dependency_sessions
    sid, _ = create(split=True)
    response = client.post(
        f"/v1/operations/sessions/{sid}/items/finish/evidence",
        headers=auth("staff-a"),
        params={"storeId": DB_STORE_A},
        json={
            "expectedVersion": 2,
            "evidenceRef": "evidence:injected-ready",
            "kind": "check",
            "observedAt": NOW.isoformat(),
            "contentSha256": "a" * 64,
            "targetStatus": "done",
            "dependenciesSatisfied": True,
        },
    )
    assert response.status_code == 422, response.text


def readiness(conn, sid, item="finish", *, tenant=DB_TENANT_A, store=DB_STORE_A):
    conn.row_factory = dict_row
    return conn.execute(
        "SELECT app.f02_operation_dependencies_satisfied(%s,%s,%s,%s) AS ready",
        (tenant, store, sid, item),
    ).fetchone()["ready"]


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
@pytest.mark.parametrize(
    "actor,role,tenant,store,item",
    [
        ("unassigned", "staff", DB_TENANT_A, DB_STORE_A, "finish"),
        ("staff-two", "staff", DB_TENANT_A, DB_STORE_A, "finish"),
        ("staff-a", "staff", DB_TENANT_A, DB_STORE_B, "finish"),
        ("foreign", "owner", DB_TENANT_B, DB_STORE_A, "finish"),
        ("manager", "hq_admin", DB_TENANT_A, DB_STORE_A, "finish"),
        ("staff-a", "staff", DB_TENANT_A, DB_STORE_A, "nonexistent"),
    ],
)
def test_scalar_never_answers_about_unauthorized_target(
    dependency_sessions, admin_conn_factory, db_role, actor, role, tenant, store, item
):
    client, create = dependency_sessions
    sid, _ = create(split=True)
    assert submit(client, sid, "prepare", actor="staff-two").status_code == 200
    with admin_conn_factory() as conn, conn.transaction():
        conn.execute(f"SET LOCAL ROLE {db_role}")
        GucTenantScope(tenant, actor_id=actor, actor_role=role).apply(conn)
        assert readiness(conn, sid, item, tenant=tenant, store=store) is False
        assert readiness(conn, str(uuid4()), item, tenant=tenant, store=store) is False


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
def test_scalar_allows_only_current_assignment_and_keeps_select_rls(
    dependency_sessions, admin_conn_factory, pg_admin, db_role
):
    client, create = dependency_sessions
    sid, _ = create(split=True)
    assert submit(client, sid, "prepare", actor="staff-two").status_code == 200
    with admin_conn_factory() as conn, conn.transaction():
        conn.execute(f"SET LOCAL ROLE {db_role}")
        GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role="staff").apply(conn)
        assert readiness(conn, sid) is True
        assert [
            r["item_id"]
            for r in conn.execute(
                "SELECT item_id FROM operation_session_items WHERE session_id=%s", (sid,)
            ).fetchall()
        ] == ["finish"]
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM operation_item_evidence WHERE session_id=%s", (sid,)
            ).fetchone()["n"]
            == 0
        )
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id='staff-a'")
    with admin_conn_factory() as conn, conn.transaction():
        conn.execute(f"SET LOCAL ROLE {db_role}")
        GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role="staff").apply(conn)
        assert readiness(conn, sid) is False


def test_readiness_function_is_not_public_or_an_evidence_reader(dependency_sessions, pg_admin):
    _, create = dependency_sessions
    create()
    row = pg_admin.execute(
        "SELECT prosecdef,proconfig,proacl FROM pg_proc "
        "WHERE oid='app.f02_operation_dependencies_satisfied(uuid,uuid,uuid,text)'::regprocedure"
    ).fetchone()
    assert row["prosecdef"]
    assert "search_path=pg_catalog, public, app" in row["proconfig"]
    assert not any(acl.startswith("=") for acl in row["proacl"])


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
def test_raw_sql_done_is_blocked_even_with_valid_existing_evidence(
    dependency_sessions, admin_conn_factory, pg_admin, db_role
):
    client, create = dependency_sessions
    sid, _ = create(split=True)
    assert submit(client, sid, "finish", status="uncertain").status_code == 200
    with admin_conn_factory() as conn, conn.transaction():
        conn.execute(f"SET LOCAL ROLE {db_role}")
        GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role="staff").apply(conn)
        with pytest.raises(InsufficientPrivilege, match="dependencies"):
            with conn.transaction():
                conn.execute(
                    "UPDATE operation_session_items SET status='done' "
                    "WHERE session_id=%s AND item_id='finish'",
                    (sid,),
                )
    assert (
        pg_admin.execute(
            "SELECT status FROM operation_session_items WHERE session_id=%s AND item_id='finish'",
            (sid,),
        ).fetchone()["status"]
        == "uncertain"
    )


def test_raw_sql_insert_cannot_seed_a_completed_dependent(dependency_sessions, app_conn_factory):
    _, create = dependency_sessions
    original, _ = create()
    sid = str(uuid4())
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
        conn.execute(
            "INSERT INTO operation_sessions(session_id,tenant_id,store_id,operation_kind,"
            "business_date,template_id,template_version,template_sha256,template_snapshot,"
            "due_at,created_at,updated_at,lifecycle) "
            "SELECT %s,tenant_id,store_id,operation_kind,business_date+1,template_id,"
            "template_version,template_sha256,template_snapshot,due_at,created_at,updated_at,"
            "'scheduled' FROM operation_sessions WHERE session_id=%s",
            (sid, original),
        )
        with pytest.raises(InsufficientPrivilege, match="dependencies"):
            with conn.transaction():
                conn.execute(
                    "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,"
                    "label,required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
                    "minimum_evidence_count,acknowledgment_required,privacy_class,"
                    "assignee_id,status) "
                    "SELECT tenant_id,store_id,%s,item_id,label,required_role,due_offset_minutes,"
                    "severity_on_miss,allowed_evidence_kinds,minimum_evidence_count,"
                    "acknowledgment_required,privacy_class,assignee_id,'done' "
                    "FROM operation_session_items WHERE session_id=%s AND item_id='finish'",
                    (sid, original),
                )


def wait_for_database_lock(pg_admin):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        if pg_admin.execute(
            "SELECT count(*) AS n FROM pg_stat_activity WHERE datname=current_database() "
            "AND usename='app' AND wait_event_type='Lock'"
        ).fetchone()["n"]:
            return
        sleep(0.01)
    pytest.fail("second mutation never reached the real PostgreSQL lock")


def test_concurrent_waiver_commits_before_dependent_admission_rechecks_version(
    dependency_sessions, pg_admin, monkeypatch
):
    client, create = dependency_sessions
    sid, _ = create(split=True)
    entered, release = Event(), Event()
    original = PostgresOperationSessionService._update_item

    def pause(cur, **kwargs):
        if kwargs["desired"].item_id == "prepare":
            entered.set()
            assert release.wait(5)
        return original(cur, **kwargs)

    monkeypatch.setattr(PostgresOperationSessionService, "_update_item", staticmethod(pause))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(waive, client, sid, "prepare", version=2)
        try:
            assert entered.wait(5)
            second = pool.submit(submit, client, sid, "finish", version=2)
            wait_for_database_lock(pg_admin)
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 200
        assert second.result(timeout=5).status_code == 409
    assert submit(client, sid, "finish", version=3).status_code == 200


def test_concurrent_reassign_cannot_erase_predecessor_while_done_is_admitted(
    dependency_sessions, pg_admin, monkeypatch
):
    client, create = dependency_sessions
    sid, _ = create(split=True)
    assert submit(client, sid, "prepare", actor="staff-two").status_code == 200
    entered, release = Event(), Event()
    original = PostgresOperationSessionService._update_item

    def pause(cur, **kwargs):
        if kwargs["desired"].item_id == "finish":
            entered.set()
            assert release.wait(5)
        return original(cur, **kwargs)

    monkeypatch.setattr(PostgresOperationSessionService, "_update_item", staticmethod(pause))

    def reassign(version):
        return client.post(
            f"/v1/operations/sessions/{sid}/reassign",
            headers=auth("manager"),
            params={"storeId": DB_STORE_A},
            json={
                "expectedVersion": version,
                "itemId": "prepare",
                "assigneeId": "unassigned",
                "reasonRef": "audit:shift-change",
            },
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(submit, client, sid, "finish", version=3)
        try:
            assert entered.wait(5)
            second = pool.submit(reassign, 3)
            wait_for_database_lock(pg_admin)
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 200
        assert second.result(timeout=5).status_code == 409
    assert reassign(4).status_code == 200
    assert submit(client, sid, "finish", version=5).status_code == 409
    # History is not silently erased by a later reassignment. The new work
    # generation must settle before a new dependent completion is admitted.
    assert (
        pg_admin.execute(
            "SELECT status FROM operation_session_items WHERE session_id=%s AND item_id='finish'",
            (sid,),
        ).fetchone()["status"]
        == "done"
    )


def test_raw_child_first_write_fails_fast_instead_of_deadlocking_api(
    dependency_sessions, app_conn_factory, pg_admin, monkeypatch
):
    client, create = dependency_sessions
    sid, _ = create(split=True)
    assert submit(client, sid, "prepare", actor="staff-two").status_code == 200
    entered, release = Event(), Event()
    original = PostgresOperationSessionService._update_item

    def pause(cur, **kwargs):
        if kwargs["desired"].item_id == "finish":
            entered.set()
            assert release.wait(5)
        return original(cur, **kwargs)

    monkeypatch.setattr(PostgresOperationSessionService, "_update_item", staticmethod(pause))
    with ThreadPoolExecutor(max_workers=1) as pool:
        completing = pool.submit(submit, client, sid, "finish", version=3)
        try:
            assert entered.wait(5)
            with app_conn_factory() as conn, conn.transaction():
                GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role="staff").apply(conn)
                conn.execute("SET LOCAL statement_timeout='2s'")
                with pytest.raises(LockNotAvailable) as conflict:
                    with conn.transaction():
                        conn.execute(
                            "UPDATE operation_session_items SET status='uncertain' "
                            "WHERE session_id=%s AND item_id='finish'",
                            (sid,),
                        )
                assert conflict.value.sqlstate == "55P03"
            assert (
                pg_admin.execute(
                    "SELECT status FROM operation_session_items "
                    "WHERE session_id=%s AND item_id='finish'",
                    (sid,),
                ).fetchone()["status"]
                == "missing"
            )
            assert (
                pg_admin.execute(
                    "SELECT version FROM operation_sessions WHERE session_id=%s", (sid,)
                ).fetchone()["version"]
                == 3
            )
            assert (
                pg_admin.execute(
                    "SELECT count(*) AS n FROM operation_item_evidence WHERE session_id=%s", (sid,)
                ).fetchone()["n"]
                == 1
            )
        finally:
            release.set()
        response = completing.result(timeout=5)
        assert response.status_code == 200, response.text
    assert response.json()["data"]["version"] == 4
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role="staff").apply(conn)
        retried = conn.execute(
            "UPDATE operation_session_items SET status='done' "
            "WHERE session_id=%s AND item_id='finish'",
            (sid,),
        )
        assert retried.rowcount == 1
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM operation_item_evidence WHERE session_id=%s", (sid,)
        ).fetchone()["n"]
        == 2
    )
    assert (
        pg_admin.execute(
            "SELECT version FROM operation_sessions WHERE session_id=%s", (sid,)
        ).fetchone()["version"]
        == 4
    )


def test_unaudited_waived_predecessor_never_unlocks_until_real_manager_waive(
    dependency_sessions, app_conn_factory
):
    client, create = dependency_sessions
    original, _ = create(split=True)
    sid = str(uuid4())
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
        conn.execute(
            "INSERT INTO operation_sessions(session_id,tenant_id,store_id,operation_kind,"
            "business_date,template_id,template_version,template_sha256,template_snapshot,"
            "due_at,created_at,updated_at,lifecycle) "
            "SELECT %s,tenant_id,store_id,operation_kind,business_date+1,template_id,"
            "template_version,template_sha256,template_snapshot,due_at,created_at,updated_at,"
            "'scheduled' FROM operation_sessions WHERE session_id=%s",
            (sid, original),
        )
        conn.execute(
            "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,label,"
            "required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
            "minimum_evidence_count,acknowledgment_required,privacy_class,assignee_id,status,"
            "override_ref) SELECT tenant_id,store_id,%s,item_id,label,required_role,"
            "due_offset_minutes,severity_on_miss,allowed_evidence_kinds,minimum_evidence_count,"
            "acknowledgment_required,privacy_class,assignee_id,"
            "CASE item_id WHEN 'prepare' THEN 'waived' ELSE 'missing' END,"
            "CASE item_id WHEN 'prepare' THEN 'audit:unproven' ELSE NULL END "
            "FROM operation_session_items WHERE session_id=%s",
            (sid, original),
        )
    opened = client.post(
        f"/v1/operations/sessions/{sid}/open", headers=auth(), params={"storeId": DB_STORE_A}
    )
    assert opened.status_code == 200, opened.text
    items = {i["itemId"]: i for i in opened.json()["data"]["items"]}
    assert items["prepare"]["status"] == "waived"
    assert items["finish"]["dependenciesSatisfied"] is False
    blocked = submit(client, sid, "finish")
    assert blocked.status_code == 409, blocked.text
    confirmed = waive(client, sid, "prepare", version=2)
    assert confirmed.status_code == 200, confirmed.text
    assert submit(client, sid, "finish", version=3).status_code == 200


@pytest.mark.parametrize("db_role", ["app", "authenticated"])
@pytest.mark.parametrize("claimed_role", ["staff", "hq_admin"])
def test_staff_cannot_forge_manager_waiver_audit(
    dependency_sessions, admin_conn_factory, pg_admin, db_role, claimed_role
):
    _, create = dependency_sessions
    sid, _ = create(split=True)
    with admin_conn_factory() as conn, conn.transaction():
        conn.execute(f"SET LOCAL ROLE {db_role}")
        GucTenantScope(DB_TENANT_A, actor_id="staff-a", actor_role=claimed_role).apply(conn)
        with pytest.raises(InsufficientPrivilege):
            with conn.transaction():
                conn.execute(
                    "INSERT INTO operation_session_audit_events(event_id,tenant_id,store_id,"
                    "session_id,item_id,event_type,actor_ref,reason_ref,previous_assignee_id,"
                    "new_assignee_id,from_session_version,to_session_version,occurred_at) "
                    "VALUES (%s,%s,%s,%s,'finish','manager_waived','staff-a','audit:forged',"
                    "'staff-a',NULL,2,3,%s)",
                    (str(uuid4()), DB_TENANT_A, DB_STORE_A, sid, NOW),
                )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM operation_session_audit_events WHERE session_id=%s", (sid,)
        ).fetchone()["n"]
        == 0
    )


def clone_with_snapshot(conn, original, snapshot):
    sid = str(uuid4())
    conn.execute(
        "INSERT INTO operation_sessions(session_id,tenant_id,store_id,operation_kind,"
        "business_date,template_id,template_version,template_sha256,template_snapshot,"
        "due_at,created_at,updated_at,lifecycle) "
        "SELECT %s,tenant_id,store_id,operation_kind,business_date+1,template_id,"
        "template_version,template_sha256,%s,due_at,created_at,updated_at,"
        "'scheduled' FROM operation_sessions WHERE session_id=%s",
        (sid, Jsonb(snapshot), original),
    )
    return sid


@pytest.mark.parametrize("snapshot_shape", ["legacy_array", "rich_without_dependencies"])
def test_raw_snapshot_cannot_erase_the_exact_sealed_declaration_dependency(
    dependency_sessions, pg_admin, app_conn_factory, snapshot_shape
):
    _, create = dependency_sessions
    original, declaration = create()
    snapshot = deepcopy(
        pg_admin.execute(
            "SELECT template_snapshot FROM operation_sessions WHERE session_id=%s", (original,)
        ).fetchone()["template_snapshot"]
    )
    if snapshot_shape == "legacy_array":
        snapshot = PostgresOperationSessionService._template_snapshot(declaration)
    else:
        for item in snapshot["canonical_body"]["items"]:
            item.pop("depends_on", None)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
        sid = clone_with_snapshot(conn, original, snapshot)
        with pytest.raises(InsufficientPrivilege, match="dependencies"):
            with conn.transaction():
                conn.execute(
                    "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,"
                    "label,required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
                    "minimum_evidence_count,acknowledgment_required,privacy_class,"
                    "assignee_id,status) "
                    "SELECT tenant_id,store_id,%s,item_id,label,required_role,due_offset_minutes,"
                    "severity_on_miss,allowed_evidence_kinds,minimum_evidence_count,"
                    "acknowledgment_required,privacy_class,assignee_id,'done' "
                    "FROM operation_session_items WHERE session_id=%s AND item_id='finish'",
                    (sid, original),
                )


@pytest.mark.parametrize("dependencies", [False, True])
def test_legacy_array_execution_uses_sealed_dependencies_not_missing_json_fields(
    dependency_sessions, app_conn_factory, dependencies
):
    client, create = dependency_sessions
    original, declaration = create(split=True, dependencies=dependencies)
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(DB_TENANT_A, actor_id="hq", actor_role="hq_admin").apply(conn)
        sid = clone_with_snapshot(
            conn, original, PostgresOperationSessionService._template_snapshot(declaration)
        )
        conn.execute(
            "INSERT INTO operation_session_items(tenant_id,store_id,session_id,item_id,label,"
            "required_role,due_offset_minutes,severity_on_miss,allowed_evidence_kinds,"
            "minimum_evidence_count,acknowledgment_required,privacy_class,assignee_id,status) "
            "SELECT tenant_id,store_id,%s,item_id,label,required_role,due_offset_minutes,"
            "severity_on_miss,allowed_evidence_kinds,minimum_evidence_count,"
            "acknowledgment_required,privacy_class,assignee_id,'missing' "
            "FROM operation_session_items WHERE session_id=%s",
            (sid, original),
        )
    opened = client.post(
        f"/v1/operations/sessions/{sid}/open", headers=auth(), params={"storeId": DB_STORE_A}
    )
    assert opened.status_code == 200, opened.text
    response = submit(client, sid, "finish")
    assert response.status_code == (409 if dependencies else 200), response.text
    if dependencies:
        assert response.json()["detail"] == {"code": "operation_dependencies_unresolved"}
        assert submit(client, sid, "prepare", actor="staff-two").status_code == 200
        assert submit(client, sid, "finish").status_code == 200
