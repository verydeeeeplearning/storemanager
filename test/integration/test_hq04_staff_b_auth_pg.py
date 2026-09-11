"""Local B staff is a real distinct principal/member; no business state is seeded."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from scripts.dev.run_local_dev_api import (
    DEV_ACTOR_ID,
    DEV_BEARER_TOKEN,
    DEV_STAFF_B_ACTOR_ID,
    DEV_STAFF_B_STORE_ID,
    DEV_STAFF_B_TOKEN,
    DEV_STORE_ID,
    DEV_TENANT_ID,
    build_local_dev_identity_resolver,
)
from scripts.e2e import hq02_distribution_probe, hq04_staff_b_probe
from src.infrastructure.api.control_plane import (
    PostgresControlPlaneService,
    create_control_plane_router,
)
from src.infrastructure.api.operation_sessions import (
    PostgresOperationSessionService,
    create_operation_session_router,
)

from test.conftest import DB_STORE_B, DB_TENANT_B

pytestmark = pytest.mark.integration


@pytest.fixture
def staff_b_stack(seed_tenants, pg_admin, app_conn_factory, admin_conn_factory, monkeypatch):
    # These are in-process PG tests, not the dedicated storeos_live browser CLI.
    # Poison ambient helper configuration so a lost binding fails without writing
    # another database. Do not change either production helper's DSN guards.
    denied_dsn = "postgresql://fixture-denied@fixture-forbidden.invalid/storeos_live"
    monkeypatch.setenv("STOREOS_HQ02_ADMIN_DSN", denied_dsn)
    monkeypatch.setenv("STOREOS_ADMIN_DATABASE_URL", denied_dsn)
    monkeypatch.setattr(hq02_distribution_probe, "ADMIN_DSN", denied_dsn)
    expected_database = (pg_admin.info.host, pg_admin.info.port, pg_admin.info.dbname)

    def fixture_connect():
        conn = admin_conn_factory()
        actual_database = (conn.info.host, conn.info.port, conn.info.dbname)
        if actual_database != expected_database:
            conn.close()
            raise AssertionError("HQ04 helper connection escaped the current pytest database")
        conn.row_factory = dict_row
        return conn

    # hq04 imported the function itself, so patch both bindings explicitly.
    monkeypatch.setattr(hq02_distribution_probe, "_connect", fixture_connect)
    monkeypatch.setattr(hq04_staff_b_probe, "_connect", fixture_connect)
    hq02_distribution_probe.prepare()
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,role,status) "
        "VALUES (%s,%s,%s,'owner','active')",
        (str(uuid4()), DEV_TENANT_ID, DEV_ACTOR_ID),
    )
    app = FastAPI()
    resolve = build_local_dev_identity_resolver({"APP_ENV": "dev"})
    app.include_router(
        create_operation_session_router(
            identity_resolver=resolve, service=PostgresOperationSessionService(app_conn_factory)
        )
    )
    app.include_router(
        create_control_plane_router(
            identity_resolver=resolve, service=PostgresControlPlaneService(app_conn_factory)
        )
    )
    return TestClient(app)


def test_staff_b_prepare_is_idempotent_real_authority_and_not_a_business_seed(
    staff_b_stack, pg_admin
):
    first = hq04_staff_b_probe.prepare()
    assert hq04_staff_b_probe.prepare() == first
    # Exact CLI proof belongs to the dedicated storeos_live browser run.
    # A subprocess cannot inherit these connection bindings and could escape the
    # fixture database; ordinary pytest exercises the in-process probe instead.
    assert hq04_staff_b_probe.probe() == first
    assert first["actorId"] == DEV_STAFF_B_ACTOR_ID
    assert first["storeId"] == DEV_STAFF_B_STORE_ID
    assert first["role"] == "staff" and first["status"] == "active"
    user = pg_admin.execute("SELECT * FROM users WHERE id=%s", (DEV_STAFF_B_ACTOR_ID,)).fetchone()
    assert str(user["tenant_id"]) == DEV_TENANT_ID
    assert str(user["store_id"]) == DEV_STAFF_B_STORE_ID and user["role"] == "staff"
    auth = {"Authorization": f"Bearer {DEV_STAFF_B_TOKEN}"}
    mine = staff_b_stack.get(
        "/v1/operations/sessions", headers=auth, params={"storeId": DEV_STAFF_B_STORE_ID}
    )
    assert mine.status_code == 200, mine.text
    assert mine.json()["data"]["sessions"] == []
    other = staff_b_stack.get(
        "/v1/operations/sessions", headers=auth, params={"storeId": DEV_STORE_ID}
    )
    assert other.status_code == 403, other.text
    roster = staff_b_stack.get(
        "/v1/control/assignable-members",
        headers={"Authorization": f"Bearer {DEV_BEARER_TOKEN}"},
        params={"storeId": DEV_STAFF_B_STORE_ID},
    )
    assert roster.status_code == 200, roster.text
    assert roster.json()["items"] == [
        {
            "assignee_id": DEV_STAFF_B_ACTOR_ID,
            "name": "HQ04 매장 B 직원",
            "role": "staff",
            "is_self": False,
        }
    ]
    for table in (
        "operation_templates",
        "operation_sessions",
        "declaration_distributions",
        "operation_item_evidence",
    ):
        assert pg_admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0


def test_staff_b_fixed_token_does_not_bypass_membership_revocation(staff_b_stack, pg_admin):
    prepared = hq04_staff_b_probe.prepare()
    assert prepared["actorId"] == DEV_STAFF_B_ACTOR_ID
    before = staff_b_stack.get(
        "/v1/operations/sessions",
        headers={"Authorization": f"Bearer {DEV_STAFF_B_TOKEN}"},
        params={"storeId": DEV_STAFF_B_STORE_ID},
    )
    assert before.status_code == 200, before.text
    changed = pg_admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (DEV_STAFF_B_ACTOR_ID,)
    )
    assert changed.rowcount == 1
    response = staff_b_stack.get(
        "/v1/operations/sessions",
        headers={"Authorization": f"Bearer {DEV_STAFF_B_TOKEN}"},
        params={"storeId": DEV_STAFF_B_STORE_ID},
    )
    assert response.status_code == 403, response.text


def test_prepare_refuses_existing_user_from_another_tenant_without_rebinding(
    staff_b_stack, pg_admin
):
    pg_admin.execute(
        "INSERT INTO users(id,tenant_id,store_id,role) VALUES (%s,%s,%s,'owner')",
        (DEV_STAFF_B_ACTOR_ID, DB_TENANT_B, DB_STORE_B),
    )
    with pytest.raises(RuntimeError, match="identity collision"):
        hq04_staff_b_probe.prepare()
    user = pg_admin.execute(
        "SELECT tenant_id,role FROM users WHERE id=%s", (DEV_STAFF_B_ACTOR_ID,)
    ).fetchone()
    assert str(user["tenant_id"]) == DB_TENANT_B and user["role"] == "owner"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM tenant_memberships WHERE user_id=%s", (DEV_STAFF_B_ACTOR_ID,)
        ).fetchone()["n"]
        == 0
    )


def test_prepare_refuses_non_e2e_store_without_account_writes(staff_b_stack, pg_admin):
    pg_admin.execute(
        "UPDATE stores SET name='Real customer store' WHERE id=%s", (DEV_STAFF_B_STORE_ID,)
    )
    with pytest.raises(RuntimeError, match="E2E store B"):
        hq04_staff_b_probe.prepare()
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM users WHERE id=%s", (DEV_STAFF_B_ACTOR_ID,)
        ).fetchone()["n"]
        == 0
    )
