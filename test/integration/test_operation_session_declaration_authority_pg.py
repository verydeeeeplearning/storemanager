"""HQ03 actor-scoped reads and assignment authority ordering on real PostgreSQL."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from src.infrastructure.api.operation_sessions import PostgresOperationSessionService

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_operation_session_declaration_pg import (
    STORE_2,
    auth,
    payload,
    plan,
)
from test.integration.test_operation_session_declaration_pg import (
    hq_sessions as hq_sessions,
)

pytestmark = pytest.mark.integration


def test_each_assignee_can_read_their_own_items_from_a_full_frozen_declaration(
    hq_sessions, pg_admin
):
    client, plant = hq_sessions
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,'second-assignee',%s,'staff','active')",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A),
    )
    declaration = plant(plan())
    body = payload(declaration)
    body["assignments"][1]["assigneeId"] = "second-assignee"
    created = client.post("/v1/operations/sessions", headers=auth(), json=body)
    assert created.status_code == 201, created.text
    session = created.json()["data"]["sessionId"]
    detail = client.get(
        f"/v1/operations/sessions/{session}",
        headers=auth("staff-a"),
        params={"storeId": DB_STORE_A},
    )
    assert detail.status_code == 200, detail.text
    data = detail.json()["data"]
    assert [item["itemId"] for item in data["items"]] == ["prepare"]
    assert "second-assignee" not in detail.text
    assert [item["itemId"] for item in data["declaration"]["items"]] == ["prepare", "finish"]


@pytest.mark.parametrize("change", ["revoke", "move"])
def test_assignment_authority_is_locked_until_session_pin_commits(
    hq_sessions, pg_admin, admin_conn_factory, monkeypatch, change
):
    client, plant = hq_sessions
    declaration = plant(plan())
    checked, release = Event(), Event()
    original = PostgresOperationSessionService._require_assignees

    def pause(*args, **kwargs):
        original(*args, **kwargs)
        checked.set()
        assert release.wait(5)

    monkeypatch.setattr(PostgresOperationSessionService, "_require_assignees", staticmethod(pause))

    def revoke():
        with admin_conn_factory() as conn:
            if change == "revoke":
                conn.execute(
                    "UPDATE tenant_memberships SET status='revoked' WHERE user_id='staff-a'"
                )
            else:
                conn.execute(
                    "UPDATE tenant_memberships SET store_id=%s WHERE user_id='staff-a'", (STORE_2,)
                )

    with ThreadPoolExecutor(max_workers=2) as pool:
        scheduling = pool.submit(
            client.post, "/v1/operations/sessions", headers=auth(), json=payload(declaration)
        )
        assert checked.wait(5)
        revoking = pool.submit(revoke)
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
            assert waiting, "status/store mutation must wait on the checked membership row"
        finally:
            release.set()
        created = scheduling.result(timeout=5)
        assert created.status_code == 201, created.text
        revoking.result(timeout=5)
    # Revocation wins before the next admission: even exact replay cannot bypass it.
    retry = client.post("/v1/operations/sessions", headers=auth(), json=payload(declaration))
    assert retry.status_code == 422, retry.text
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 1


def test_invoker_visibility_and_lock_trigger_precedes_narrow_definer(pg_admin):
    for table, first, second in (
        ("operation_template_items", "distributed_items_sealed", "executed_items_sealed"),
        ("work_plan_gates", "distributed_gates_sealed", "executed_gates_sealed"),
    ):
        triggers = pg_admin.execute(
            "SELECT t.tgname,p.prosecdef FROM pg_trigger t JOIN pg_proc p ON p.oid=t.tgfoid "
            "WHERE t.tgrelid=%s::regclass AND NOT t.tgisinternal ORDER BY t.tgname",
            (table,),
        ).fetchall()
        names = [row["tgname"] for row in triggers]
        assert names.index(first) < names.index(second)
        assert next(row["prosecdef"] for row in triggers if row["tgname"] == first) is False
        assert next(row["prosecdef"] for row in triggers if row["tgname"] == second) is True
    row = pg_admin.execute(
        "SELECT proconfig,has_function_privilege('app',oid,'EXECUTE') AS app_execute,"
        "has_function_privilege('authenticated',oid,'EXECUTE') AS authenticated_execute "
        "FROM pg_proc WHERE oid='app.guard_executed_declaration_append()'::regprocedure"
    ).fetchone()
    assert row["proconfig"] == ["search_path=pg_catalog, public, app"]
    assert not row["app_execute"] and not row["authenticated_execute"]


def test_foreign_parent_fails_visibility_before_execution_presence_is_observable(
    hq_sessions, app_conn_factory
):
    from dataclasses import replace
    from datetime import timedelta

    from psycopg.errors import InsufficientPrivilege
    from psycopg.rows import dict_row
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    from test.conftest import DB_TENANT_B
    from test.integration.test_operation_session_declaration_pg import NOW, append_child

    client, plant = hq_sessions
    executed = plant(plan())
    unexecuted = plant(replace(executed, version=2, effective_from=NOW + timedelta(days=1)))
    response = client.post("/v1/operations/sessions", headers=auth(), json=payload(executed))
    assert response.status_code == 201, response.text
    messages = []
    for declaration in (executed, unexecuted):
        with pytest.raises(InsufficientPrivilege) as error:
            with (
                app_conn_factory() as conn,
                conn.transaction(),
                conn.cursor(row_factory=dict_row) as cur,
            ):
                GucTenantScope(DB_TENANT_B, actor_id="foreign", actor_role="owner").apply(conn)
                append_child(cur, declaration, "item")
        messages.append(error.value.diag.message_primary)
    assert messages == ["declaration parent is outside row-level security visibility"] * 2


def test_failure_after_session_insert_rolls_back_pin_and_items(hq_sessions, pg_admin, monkeypatch):
    from src.domain.errors import InvalidValue

    client, plant = hq_sessions
    declaration = plant(plan())

    def fail(*args, **kwargs):
        raise InvalidValue("injected failure after session and item insertion")

    monkeypatch.setattr(PostgresOperationSessionService, "_load_session_entity", fail)
    response = client.post("/v1/operations/sessions", headers=auth(), json=payload(declaration))
    assert response.status_code == 422, response.text
    assert pg_admin.execute("SELECT count(*) AS n FROM operation_sessions").fetchone()["n"] == 0
    assert (
        pg_admin.execute("SELECT count(*) AS n FROM operation_session_items").fetchone()["n"] == 0
    )
