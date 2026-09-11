"""The fixed HQ04 account can be reset repeatedly without touching another principal."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from psycopg.rows import dict_row, tuple_row
from scripts.dev.run_local_dev_api import (
    DEV_STAFF_B_ACTOR_ID,
    DEV_STAFF_B_STORE_ID,
    DEV_STORE_ID,
    DEV_TENANT_ID,
)
from scripts.e2e import hq02_distribution_probe as hq02
from scripts.e2e import hq04_staff_b_probe as hq04
from scripts.e2e import reset_live_e2e as resetter

from test.conftest import DB_STORE_B, DB_TENANT_B

pytestmark = pytest.mark.integration
PREFIX = "E2E-LIVE-"
DENIED_DSN = "postgresql://fixture-denied@fixture-forbidden.invalid/storeos_live"


@pytest.fixture
def bound_helpers(pg_admin, admin_conn_factory, monkeypatch):
    monkeypatch.setenv("STOREOS_HQ02_ADMIN_DSN", DENIED_DSN)
    monkeypatch.setenv("STOREOS_ADMIN_DATABASE_URL", DENIED_DSN)
    monkeypatch.delenv(resetter.FOREIGN_DATA_OVERRIDE_ENV, raising=False)
    monkeypatch.setattr(hq02, "ADMIN_DSN", DENIED_DSN)
    monkeypatch.setattr(resetter, "ADMIN_DSN", DENIED_DSN)
    expected = (pg_admin.info.host, pg_admin.info.port, pg_admin.info.dbname)
    connections = []

    def connect(*, autocommit=False, row_factory=dict_row):
        conn = admin_conn_factory()
        actual = (conn.info.host, conn.info.port, conn.info.dbname)
        if actual != expected:
            conn.close()
            raise AssertionError("HQ04 reset helper escaped the pytest database")
        conn.autocommit = autocommit
        conn.row_factory = row_factory
        connections.append((actual, autocommit))
        return conn

    def reset_connect(dsn, *, autocommit):
        assert dsn == DENIED_DSN and autocommit is True
        return connect(autocommit=True, row_factory=tuple_row)

    monkeypatch.setattr(hq02, "_connect", connect)
    monkeypatch.setattr(hq04, "_connect", connect)
    # Replace only this module's driver reference: patching the shared psycopg
    # module would recurse through admin_conn_factory or capture unrelated callers.
    monkeypatch.setattr(resetter, "psycopg", SimpleNamespace(connect=reset_connect))
    hq02.prepare()
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'Other tenant')", (DB_TENANT_B,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'Other store')",
        (DB_STORE_B, DB_TENANT_B),
    )
    return connect, connections, expected


def identity_rows(conn):
    return {
        table: conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
        for table in ("users", "staff", "tenant_memberships", "stores")
    }


def assert_no_business_rows(conn):
    for table in (
        "operation_templates",
        "operation_sessions",
        "declaration_distributions",
        "operation_item_evidence",
    ):
        assert conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0


def test_prepare_reset_prepare_repeats_with_real_autocommit_and_preserves_other_accounts(
    bound_helpers, pg_admin
):
    _, connections, expected = bound_helpers
    first = hq04.prepare()
    other_ids = []
    for tenant, store in ((DEV_TENANT_ID, DEV_STORE_ID), (DB_TENANT_B, DB_STORE_B)):
        actor = str(uuid4())
        other_ids.append(actor)
        pg_admin.execute(
            "INSERT INTO users(id,tenant_id,store_id,role) VALUES (%s,%s,%s,'staff')",
            (actor, tenant, store),
        )
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,role) "
            "VALUES (%s,%s,%s,'Other staff','staff')",
            (str(uuid4()), tenant, actor),
        )
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), tenant, actor, store),
        )
    saved_users = pg_admin.execute(
        "SELECT * FROM users WHERE id=ANY(%s::uuid[]) ORDER BY id", (other_ids,)
    ).fetchall()
    for _ in range(2):
        result = resetter.reset(DENIED_DSN, PREFIX)
        assert result[0] == 1
        assert (
            pg_admin.execute("SELECT 1 FROM stores WHERE id=%s", (DEV_STAFF_B_STORE_ID,)).fetchone()
            is None
        )
        assert (
            pg_admin.execute("SELECT 1 FROM users WHERE id=%s", (DEV_STAFF_B_ACTOR_ID,)).fetchone()
            is None
        )
        assert (
            pg_admin.execute(
                "SELECT * FROM users WHERE id=ANY(%s::uuid[]) ORDER BY id", (other_ids,)
            ).fetchall()
            == saved_users
        )
        assert (
            pg_admin.execute(
                "SELECT count(*) AS n FROM staff WHERE staff_id=ANY(%s)", (other_ids,)
            ).fetchone()["n"]
            == 2
        )
        assert (
            pg_admin.execute(
                "SELECT count(*) AS n FROM tenant_memberships WHERE user_id=ANY(%s)", (other_ids,)
            ).fetchone()["n"]
            == 2
        )
        assert pg_admin.execute("SELECT 1 FROM stores WHERE id=%s", (DEV_STORE_ID,)).fetchone()
        assert pg_admin.execute("SELECT 1 FROM stores WHERE id=%s", (DB_STORE_B,)).fetchone()
        hq02.prepare()
        assert hq04.prepare() == first
        assert_no_business_rows(pg_admin)
    assert any(autocommit for _, autocommit in connections)
    assert all(actual == expected for actual, _ in connections)


def test_revoked_fixed_membership_is_still_safe_to_reset(bound_helpers, pg_admin):
    hq04.prepare()
    pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE id=%s", (hq04.MEMBERSHIP_ID,)
    )
    assert resetter.reset(DENIED_DSN, PREFIX)[0] == 1
    hq02.prepare()
    assert hq04.prepare()["status"] == "active"


@pytest.mark.parametrize(
    "collision",
    [
        "user-role",
        "user-store",
        "membership-role",
        "membership-id",
        "staff-role",
        "staff-name",
        "staff-id",
        "foreign-membership",
    ],
)
def test_identity_collisions_are_refused_before_any_reset_writes(
    bound_helpers, pg_admin, collision
):
    hq04.prepare()
    if collision == "user-role":
        pg_admin.execute("UPDATE users SET role='owner' WHERE id=%s", (DEV_STAFF_B_ACTOR_ID,))
    elif collision == "user-store":
        pg_admin.execute(
            "UPDATE users SET store_id=%s WHERE id=%s", (DEV_STORE_ID, DEV_STAFF_B_ACTOR_ID)
        )
    elif collision == "membership-role":
        pg_admin.execute(
            "UPDATE tenant_memberships SET role='owner' WHERE id=%s", (hq04.MEMBERSHIP_ID,)
        )
    elif collision == "membership-id":
        pg_admin.execute(
            "UPDATE tenant_memberships SET id=%s WHERE id=%s", (str(uuid4()), hq04.MEMBERSHIP_ID)
        )
    elif collision == "staff-role":
        pg_admin.execute("UPDATE staff SET role='owner' WHERE id=%s", (hq04.STAFF_ROW_ID,))
    elif collision == "staff-name":
        pg_admin.execute(
            "UPDATE staff SET name='Another real profile' WHERE id=%s", (hq04.STAFF_ROW_ID,)
        )
    elif collision == "staff-id":
        pg_admin.execute("UPDATE staff SET id=%s WHERE id=%s", (str(uuid4()), hq04.STAFF_ROW_ID))
    else:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,'staff','active')",
            (str(uuid4()), DB_TENANT_B, DEV_STAFF_B_ACTOR_ID, DB_STORE_B),
        )
    before = identity_rows(pg_admin)
    with pytest.raises(resetter.UnsafeReset):
        resetter.reset(DENIED_DSN, PREFIX)
    assert identity_rows(pg_admin) == before


@pytest.mark.parametrize("prefix", ["", "E2E", "E2E%LIVE", "E2E_LIVE"])
def test_invalid_prefix_is_refused_before_connection_or_account_cleanup(
    bound_helpers, pg_admin, prefix
):
    hq04.prepare()
    _, connections, _ = bound_helpers
    count = len(connections)
    before = identity_rows(pg_admin)
    with pytest.raises(resetter.UnsafeReset):
        resetter.reset(DENIED_DSN, prefix)
    assert len(connections) == count
    assert identity_rows(pg_admin) == before


def test_nontarget_prefix_and_seed_store_cannot_delete_fixed_identity(
    bound_helpers, pg_admin, monkeypatch
):
    hq04.prepare()
    before = identity_rows(pg_admin)
    connect, _, _ = bound_helpers
    with connect(autocommit=True, row_factory=tuple_row) as conn, conn.cursor() as cur:
        assert resetter._reset_hq04_staff_b(cur, "OTHER-") == 0
    assert identity_rows(pg_admin) == before
    monkeypatch.setattr(resetter, "DEV_STAFF_B_STORE_ID", DEV_STORE_ID)
    with connect(autocommit=True, row_factory=tuple_row) as conn, conn.cursor() as cur:
        with pytest.raises(resetter.UnsafeReset):
            resetter._reset_hq04_staff_b(cur, PREFIX)
    assert identity_rows(pg_admin) == before


def test_account_cleanup_rolls_back_children_when_last_delete_fails(bound_helpers, pg_admin):
    hq04.prepare()
    before = identity_rows(pg_admin)
    connect, _, _ = bound_helpers
    deleted = []

    class FailingCursor:
        def __init__(self, cursor):
            self.cursor = cursor

        def __getattr__(self, name):
            return getattr(self.cursor, name)

        def execute(self, query, params=None):
            if query.startswith("DELETE FROM users"):
                self.cursor.execute(
                    "SELECT count(*) FROM tenant_memberships WHERE user_id=%s",
                    (DEV_STAFF_B_ACTOR_ID,),
                )
                assert self.cursor.fetchone()[0] == 0
                self.cursor.execute(
                    "SELECT count(*) FROM staff WHERE staff_id=%s", (DEV_STAFF_B_ACTOR_ID,)
                )
                assert self.cursor.fetchone()[0] == 0
                deleted.append(True)
                raise RuntimeError("injected failure before fixed user deletion")
            return self.cursor.execute(query, params)

    with connect(autocommit=True, row_factory=tuple_row) as conn, conn.cursor() as cur:
        with pytest.raises(RuntimeError, match="injected failure"):
            resetter._reset_hq04_staff_b(FailingCursor(cur), PREFIX)
    assert deleted == [True]
    assert identity_rows(pg_admin) == before


@pytest.mark.parametrize(
    "collision",
    [
        "store-name",
        "user-tenant",
        "membership-store",
        "membership-actor",
        "staff-actor",
        "foreign-staff",
    ],
)
def test_preflight_preserves_existing_work_when_more_identity_fields_collide(
    bound_helpers, pg_admin, collision
):
    hq04.prepare()
    pg_admin.execute(
        "INSERT INTO staff_tasks(id,tenant_id,store_id,assignee_id,title,status,due_at) "
        "VALUES (%s,%s,%s,%s,'Existing work before refused reset','todo',now())",
        (str(uuid4()), DEV_TENANT_ID, DEV_STORE_ID, DEV_STAFF_B_ACTOR_ID),
    )
    if collision == "store-name":
        pg_admin.execute(
            "UPDATE stores SET name='E2E-LIVE-collision' WHERE id=%s", (DEV_STAFF_B_STORE_ID,)
        )
    elif collision == "user-tenant":
        pg_admin.execute(
            "UPDATE users SET tenant_id=%s,store_id=%s WHERE id=%s",
            (DB_TENANT_B, DB_STORE_B, DEV_STAFF_B_ACTOR_ID),
        )
    elif collision == "membership-store":
        pg_admin.execute(
            "UPDATE tenant_memberships SET store_id=%s WHERE id=%s",
            (DEV_STORE_ID, hq04.MEMBERSHIP_ID),
        )
    elif collision == "membership-actor":
        pg_admin.execute(
            "UPDATE tenant_memberships SET user_id=%s WHERE id=%s",
            (str(uuid4()), hq04.MEMBERSHIP_ID),
        )
    elif collision == "staff-actor":
        pg_admin.execute(
            "UPDATE staff SET staff_id=%s WHERE id=%s", (str(uuid4()), hq04.STAFF_ROW_ID)
        )
    else:
        pg_admin.execute(
            "INSERT INTO staff(id,tenant_id,staff_id,name,role) "
            "VALUES (%s,%s,%s,'Foreign profile','staff')",
            (str(uuid4()), DB_TENANT_B, DEV_STAFF_B_ACTOR_ID),
        )
    before = identity_rows(pg_admin)
    with pytest.raises(resetter.UnsafeReset):
        resetter.reset(DENIED_DSN, PREFIX)
    assert identity_rows(pg_admin) == before
    assert pg_admin.execute("SELECT count(*) AS n FROM staff_tasks").fetchone()["n"] == 1


def test_reset_is_idempotent_when_staff_b_was_never_prepared(bound_helpers, pg_admin):
    assert resetter.reset(DENIED_DSN, PREFIX)[0] == 1
    assert resetter.reset(DENIED_DSN, PREFIX)[0] == 0
    hq02.prepare()
    assert hq04.prepare()["actorId"] == DEV_STAFF_B_ACTOR_ID


def test_non_e2e_store_is_refused_even_if_requested_prefix_matches(bound_helpers, pg_admin):
    hq04.prepare()
    pg_admin.execute("UPDATE stores SET name='CUSTOMER STORE' WHERE id=%s", (DEV_STAFF_B_STORE_ID,))
    before = identity_rows(pg_admin)
    with pytest.raises(resetter.UnsafeReset):
        resetter.reset(DENIED_DSN, "CUSTOMER")
    assert identity_rows(pg_admin) == before
