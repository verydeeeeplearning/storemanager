"""PLAN_08~23 Phase 2 State Plane/JWT direct isolation contract."""

from __future__ import annotations

import json
from uuid import uuid4

import psycopg
import pytest

from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_PHASE2_TABLES = {
    "tenant_memberships",
    "tenant_policies",
    "break_glass_grants",
    "consent_records",
    "notification_deliveries",
    "pos_connections",
    "pos_webhook_events",
    "sales_snapshots",
    "eval_datasets",
    "eval_runs",
    "model_versions",
    "promotion_proposals",
    "promotion_decisions",
    "automation_registry",
    "automation_inbox",
    "social_posts",
    "customer_segments",
    "store_metrics",
    "inventory_items",
    "franchise_roadmaps",
    "tax_review_packages",
    "staff_tasks",
    "inquiry_threads",
}


def _set_authenticated_actor(conn, *, actor_id: str, role: str) -> None:
    conn.execute("SET LOCAL ROLE authenticated")
    conn.execute(
        "SELECT set_config('request.jwt.claims', %s, true)",
        (
            json.dumps(
                {
                    "sub": actor_id,
                    "app_metadata": {"tenant_id": DB_TENANT_A, "role": role},
                }
            ),
        ),
    )


def test_phase2_tables_exist_with_forced_rls(pg_admin):
    rows = pg_admin.execute(
        "SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = ANY(%s)",
        (list(_PHASE2_TABLES),),
    ).fetchall()
    assert {row["relname"] for row in rows} == _PHASE2_TABLES
    assert all(row["relrowsecurity"] and row["relforcerowsecurity"] for row in rows)


def test_jwt_claim_scopes_direct_table_access(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO inquiry_threads(id, tenant_id, actor_id, subject) "
        "VALUES (%s, %s, 'owner-a', 'A'), (%s, %s, 'owner-b', 'B')",
        (str(uuid4()), DB_TENANT_A, str(uuid4()), DB_TENANT_B),
    )

    with app_conn_factory() as conn, conn.transaction():
        conn.execute(
            "SELECT set_config('request.jwt.claims', %s, true)",
            (json.dumps({"app_metadata": {"tenant_id": DB_TENANT_A}}),),
        )
        subjects = {row[0] for row in conn.execute("SELECT subject FROM inquiry_threads")}
        assert subjects == {"A"}


def test_malformed_or_missing_jwt_fails_closed(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO inquiry_threads(id, tenant_id, actor_id, subject) VALUES (%s,%s,'a','A')",
        (str(uuid4()), DB_TENANT_A),
    )
    with app_conn_factory() as conn, conn.transaction():
        conn.execute(
            "SELECT set_config('request.jwt.claims', "
            '\'{"app_metadata":{"tenant_id":"bad"}}\', true)'
        )
        assert conn.execute("SELECT count(*) FROM inquiry_threads").fetchone()[0] == 0


def test_pos_webhook_schema_keeps_reference_not_raw_secret(pg_admin):
    rows = pg_admin.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'pos_webhook_events'"
    ).fetchall()
    columns = {row["column_name"] for row in rows}
    assert "payload_ref" in columns
    assert "payload" not in columns
    assert "secret" not in columns


@pytest.mark.security
def test_store_manager_direct_tasks_are_limited_to_active_member_store(pg_admin):
    store_a = str(uuid4())
    store_other = str(uuid4())
    task_a = str(uuid4())
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1'), (%s,%s,'A2')",
        (store_a, DB_TENANT_A, store_other, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
        "VALUES (%s,%s,'manager-a',%s,'store_manager','active'), "
        "(%s,%s,'manager-a',%s,'store_manager','inactive')",
        (
            str(uuid4()),
            DB_TENANT_A,
            store_a,
            str(uuid4()),
            DB_TENANT_A,
            store_other,
        ),
    )
    pg_admin.execute(
        "INSERT INTO staff_tasks(id, tenant_id, store_id, assignee_id, title) "
        "VALUES (%s,%s,%s,'staff-a','own store'), (%s,%s,%s,'staff-b','other store')",
        (task_a, DB_TENANT_A, store_a, str(uuid4()), DB_TENANT_A, store_other),
    )

    with pg_admin.transaction():
        _set_authenticated_actor(pg_admin, actor_id="manager-a", role="store_manager")
        assert {row["title"] for row in pg_admin.execute("SELECT title FROM staff_tasks")} == {
            "own store"
        }
        pg_admin.execute(
            "UPDATE staff_tasks SET title = 'updated' WHERE id = %s",
            (task_a,),
        )
    assert (
        pg_admin.execute("SELECT title FROM staff_tasks WHERE id = %s", (task_a,)).fetchone()[
            "title"
        ]
        == "updated"
    )

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with pg_admin.transaction():
            _set_authenticated_actor(pg_admin, actor_id="manager-a", role="store_manager")
            pg_admin.execute(
                "INSERT INTO staff_tasks(id, tenant_id, store_id, assignee_id, title) "
                "VALUES (%s,%s,%s,'staff-b','forbidden')",
                (str(uuid4()), DB_TENANT_A, store_other),
            )


@pytest.mark.security
@pytest.mark.parametrize("role", ["owner", "hq_admin"])
def test_stale_elevated_jwt_loses_task_access_when_membership_is_revoked(pg_admin, role):
    store_id = str(uuid4())
    task_id = str(uuid4())
    membership_id = str(uuid4())
    actor_id = f"{role}-a"
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1')",
        (store_id, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id, tenant_id, user_id, role, status) "
        "VALUES (%s,%s,%s,%s,'active')",
        (membership_id, DB_TENANT_A, actor_id, role),
    )
    pg_admin.execute(
        "INSERT INTO staff_tasks(id, tenant_id, store_id, assignee_id, title) "
        "VALUES (%s,%s,%s,'staff-a','owner task')",
        (task_id, DB_TENANT_A, store_id),
    )

    with pg_admin.transaction():
        _set_authenticated_actor(pg_admin, actor_id=actor_id, role=role)
        assert (
            pg_admin.execute("SELECT count(*) AS count FROM staff_tasks").fetchone()["count"] == 1
        )

    pg_admin.execute(
        "UPDATE tenant_memberships SET status = 'inactive' WHERE id = %s",
        (membership_id,),
    )
    with pg_admin.transaction():
        _set_authenticated_actor(pg_admin, actor_id=actor_id, role=role)
        assert (
            pg_admin.execute("SELECT count(*) AS count FROM staff_tasks").fetchone()["count"] == 0
        )
        assert (
            pg_admin.execute(
                "UPDATE staff_tasks SET title = 'stale update' WHERE id = %s", (task_id,)
            ).rowcount
            == 0
        )

    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with pg_admin.transaction():
            _set_authenticated_actor(pg_admin, actor_id=actor_id, role=role)
            pg_admin.execute(
                "INSERT INTO staff_tasks(id, tenant_id, store_id, assignee_id, title) "
                "VALUES (%s,%s,%s,'staff-a','stale insert')",
                (str(uuid4()), DB_TENANT_A, store_id),
            )


@pytest.mark.security
def test_stale_manager_jwt_loses_elevated_inquiry_access_when_membership_is_revoked(
    pg_admin,
):
    store_id = str(uuid4())
    membership_id = str(uuid4())
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1')",
        (store_id, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
        "VALUES (%s,%s,'manager-a',%s,'store_manager','active')",
        (membership_id, DB_TENANT_A, store_id),
    )
    pg_admin.execute(
        "INSERT INTO inquiry_threads("
        "id, tenant_id, store_id, actor_id, from_role, to_role, subject) "
        "VALUES (%s,%s,%s,'staff-a','staff','store_manager','staff question')",
        (str(uuid4()), DB_TENANT_A, store_id),
    )

    with pg_admin.transaction():
        _set_authenticated_actor(pg_admin, actor_id="manager-a", role="store_manager")
        assert (
            pg_admin.execute("SELECT count(*) AS count FROM inquiry_threads").fetchone()["count"]
            == 1
        )

    pg_admin.execute(
        "UPDATE tenant_memberships SET status = 'inactive' WHERE id = %s",
        (membership_id,),
    )
    with pg_admin.transaction():
        _set_authenticated_actor(pg_admin, actor_id="manager-a", role="store_manager")
        assert (
            pg_admin.execute("SELECT count(*) AS count FROM inquiry_threads").fetchone()["count"]
            == 0
        )


@pytest.mark.security
def test_staff_direct_task_updates_keep_assignment_and_restricted_columns(pg_admin):
    store_a = str(uuid4())
    store_second = str(uuid4())
    store_unassigned = str(uuid4())
    task_a = str(uuid4())
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1'), (%s,%s,'A2'), (%s,%s,'A3')",
        (
            store_a,
            DB_TENANT_A,
            store_second,
            DB_TENANT_A,
            store_unassigned,
            DB_TENANT_A,
        ),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
        "VALUES (%s,%s,'staff-a',%s,'staff','active'), "
        "(%s,%s,'staff-a',%s,'staff','active'), "
        "(%s,%s,'staff-a',%s,'staff','inactive')",
        (
            str(uuid4()),
            DB_TENANT_A,
            store_a,
            str(uuid4()),
            DB_TENANT_A,
            store_second,
            str(uuid4()),
            DB_TENANT_A,
            store_unassigned,
        ),
    )
    pg_admin.execute(
        "INSERT INTO staff_tasks(id, tenant_id, store_id, assignee_id, title) VALUES "
        "(%s,%s,%s,'staff-a','first'), (%s,%s,%s,'staff-a','second'), "
        "(%s,%s,%s,'staff-a','unassigned store')",
        (
            task_a,
            DB_TENANT_A,
            store_a,
            str(uuid4()),
            DB_TENANT_A,
            store_second,
            str(uuid4()),
            DB_TENANT_A,
            store_unassigned,
        ),
    )

    with pg_admin.transaction():
        _set_authenticated_actor(pg_admin, actor_id="staff-a", role="staff")
        assert {row["title"] for row in pg_admin.execute("SELECT title FROM staff_tasks")} == {
            "first",
            "second",
        }
        pg_admin.execute(
            "UPDATE staff_tasks SET status = 'done', evidence_ref = 'object://proof' WHERE id = %s",
            (task_a,),
        )
    updated = pg_admin.execute(
        "SELECT status, evidence_ref FROM staff_tasks WHERE id = %s", (task_a,)
    ).fetchone()
    assert (updated["status"], updated["evidence_ref"]) == ("done", "object://proof")

    for mutation, value in (("store_id", store_second), ("title", "rewritten")):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with pg_admin.transaction():
                _set_authenticated_actor(pg_admin, actor_id="staff-a", role="staff")
                pg_admin.execute(
                    f"UPDATE staff_tasks SET {mutation} = %s WHERE id = %s",
                    (value, task_a),
                )
