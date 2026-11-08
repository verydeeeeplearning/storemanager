"""Opt-in real PG16 bootstrap under a CREATEROLE administrator without RLS bypass."""

import json
import os
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo
from scripts.db.migrate_storeos import (
    apply_migrations,
    migration_files,
    production_workspace_password,
    provision_production_workspace_role,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.workspace_provisioning import UserScopeIdentity
from src.domain.services.grace_period import GracePolicy
from src.infrastructure.api.onboarding import (
    PostgresOnboardingService,
    PostgresWorkspaceProvisioningService,
    create_onboarding_router,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.support.removed_writer_objects import WRITER_ROLE

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.environ.get("STOREOS_MANAGED_PG_DSN"), reason="isolated managed-role PG required"
    ),
]


@pytest.fixture(scope="module")
def managed_dsn():
    dsn = os.environ["STOREOS_MANAGED_PG_DSN"]
    target = urlsplit(dsn)
    assert target.hostname in {"localhost", "127.0.0.1"}
    assert target.path.startswith("/storeos_managed_")
    with psycopg.connect(dsn) as conn:
        role = conn.execute(
            "SELECT rolsuper,rolbypassrls,rolcreaterole FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
        assert role == (False, False, True)
    return dsn


def test_full_history_and_resume_without_superuser(managed_dsn):
    applied, skipped = apply_migrations(managed_dsn)
    assert len(applied) + len(skipped) == len(migration_files())
    repeated, verified = apply_migrations(managed_dsn)
    assert repeated == [] and len(verified) == len(migration_files())
    with psycopg.connect(managed_dsn) as conn:
        for role in (WRITER_ROLE, "document_source_witness"):
            assert conn.execute(
                "SELECT rolcanlogin,rolsuper,rolbypassrls,has_schema_privilege(oid,'app','CREATE') "
                "FROM pg_roles WHERE rolname=%s",
                (role,),
            ).fetchone() == (False, False, False, False)
    print(json.dumps({"managed_history": {"applied": len(applied), "skipped": len(skipped)}}))


@pytest.fixture(scope="module")
def managed_schema(managed_dsn):
    apply_migrations(managed_dsn)
    dedicated = os.environ.get("STOREOS_MANAGED_PG_WORKSPACE_DSN")
    if dedicated:
        provision_production_workspace_role(
            managed_dsn,
            production_workspace_password(
                {
                    "STOREOS_WORKSPACE_PROVISIONING_DSN": dedicated,
                }
            ),
        )
    return managed_dsn


def test_tenant_initializer_and_retention_worker_keep_rls(managed_schema):
    tenant = str(uuid4())
    with psycopg.connect(managed_schema) as conn:
        GucTenantScope(tenant).apply(conn)
        conn.execute("INSERT INTO tenants(id,name) VALUES (%s,'synthetic-managed')", (tenant,))
    app_dsn = os.environ["STOREOS_MANAGED_PG_APP_DSN"]
    with psycopg.connect(app_dsn) as conn:
        GucTenantScope(tenant).apply(conn)
        assert conn.execute(
            "SELECT status FROM soft_memory_retention_health WHERE tenant_id=%s", (tenant,)
        ).fetchone() == ("pending",)
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("DELETE FROM soft_memory_retention_health WHERE tenant_id=%s", (tenant,))
        for function in (
            "success(%s,clock_timestamp(),0)",
            "failure(%s,clock_timestamp(),'unauthorized')",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                conn.execute("SELECT app.record_soft_memory_retention_" + function, (tenant,))
    with psycopg.connect(app_dsn) as conn:
        assert conn.execute("SELECT app.soft_memory_retention_ready(NULL)").fetchone() == (False,)
        GucTenantScope(tenant, "soft-memory-retention-worker", "platform_service_account").apply(
            conn
        )
        conn.execute(
            "SELECT app.record_soft_memory_retention_success(%s,clock_timestamp(),0)", (tenant,)
        )
        assert conn.execute("SELECT status FROM soft_memory_retention_health").fetchone() == (
            "healthy",
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute(
                "SELECT app.record_soft_memory_retention_success(%s,clock_timestamp(),0)",
                (str(uuid4()),),
            )
        conn.execute(
            "SELECT app.record_soft_memory_retention_failure("
            "%s,clock_timestamp(),'synthetic_failure')",
            (tenant,),
        )
    # No tenant context: the boolean readiness check still observes failures globally.
    with psycopg.connect(app_dsn) as conn:
        assert conn.execute("SELECT app.soft_memory_retention_ready(300)").fetchone() == (False,)
        assert conn.execute(
            "SELECT relrowsecurity,relforcerowsecurity FROM pg_class "
            "WHERE oid='public.soft_memory_retention_health'::regclass"
        ).fetchone() == (True, True)
        assert conn.execute(
            "SELECT pg_has_role(current_user,to_regrole('soft_memory_retention_owner'),'MEMBER')"
        ).fetchone() == (False,)
    print(
        json.dumps(
            {"tenant_retention": "initialized, scoped worker writes, global failure visible"}
        )
    )


class _Directory:
    def __init__(self, *, fail=False):
        self.calls = []
        self.fail = fail

    def assign_tenant(self, **kwargs):
        if self.fail:
            raise RuntimeError("synthetic directory outage")
        self.calls.append(kwargs)


class _NoExternalCalls:
    def search(self, *, query):
        return []


@pytest.mark.parametrize("connection", ["migration", "signup-only"])
def test_http_signup_to_store_registration_and_tenant_isolation(managed_schema, connection):
    directory = _Directory()

    def service_factory():
        dsn = managed_schema
        if connection == "signup-only":
            dsn = os.environ.get("STOREOS_MANAGED_PG_WORKSPACE_DSN")
            if not dsn:
                pytest.skip("dedicated signup credential required")
        return psycopg.connect(dsn)

    def app_factory():
        return psycopg.connect(os.environ["STOREOS_MANAGED_PG_APP_DSN"])

    provisioner = PostgresWorkspaceProvisioningService(service_factory, auth_directory=directory)
    actor = str(uuid4())
    current = {}
    app = FastAPI()
    app.include_router(
        create_onboarding_router(
            identity_resolver=lambda token: current["identity"],
            user_scope_resolver=lambda token: UserScopeIdentity(actor_id=actor, subject=actor),
            provisioning=provisioner,
            service=PostgresOnboardingService(
                app_factory,
                billing_conn_factory=app_factory,
                payment_gateway=_NoExternalCalls(),
                map_search=_NoExternalCalls(),
                grace_policy=GracePolicy(),
                phone_pepper="synthetic-only",
            ),
        )
    )
    headers = {"Authorization": "Bearer synthetic"}
    with TestClient(app) as client:
        first = client.post("/v1/onboarding/workspaces/provisional", headers=headers)
        assert first.status_code == 200, first.text
        tenant = first.json()["tenantId"]
        assert first.json()["requiresTokenRefresh"] is True
        assert directory.calls[-1]["tenant_id"] == tenant
        assert (
            client.post("/v1/onboarding/workspaces/provisional", headers=headers).json()["tenantId"]
            == tenant
        )
        current["identity"] = ProductIdentity(tenant_id=tenant, actor_id=actor, role="owner")
        created = client.post(
            "/v1/onboarding/stores",
            headers=headers,
            json={
                "name": "Synthetic local store",
                "address": "Synthetic Seoul 1",
            },
        )
        assert created.status_code == 200, created.text
        store_id = created.json()["store"]["id"]
        visible = client.get("/v1/onboarding/stores", headers=headers)
        assert visible.status_code == 200, visible.text
        assert store_id in visible.text
        assert (
            client.post(
                f"/v1/onboarding/stores/{store_id}/map-search",
                headers=headers,
                json={"query": "synthetic"},
            ).status_code
            == 200
        )
        other_actor = str(uuid4())
        other = provisioner.provision(UserScopeIdentity(actor_id=other_actor, subject=other_actor))
        current["identity"] = ProductIdentity(
            tenant_id=other.tenant_id, actor_id=other_actor, role="owner"
        )
        assert store_id not in client.get("/v1/onboarding/stores", headers=headers).text
        assert (
            client.post(
                f"/v1/onboarding/stores/{store_id}/map-search",
                headers=headers,
                json={"query": "synthetic"},
            ).status_code
            == 403
        )
    with service_factory() as conn:
        GucTenantScope(tenant, actor, "owner").apply(conn)
        assert conn.execute(
            "SELECT count(*) FROM tenant_memberships WHERE user_id=%s", (actor,)
        ).fetchone() == (1,)
    with app_factory() as conn:
        GucTenantScope(tenant, actor, "owner").apply(conn)
        assert conn.execute("SELECT count(*) FROM stores WHERE id=%s", (store_id,)).fetchone() == (
            1,
        )
    forbidden = PostgresWorkspaceProvisioningService(app_factory, auth_directory=directory)
    with pytest.raises(PermissionError, match="service connection"):
        forbidden.provision(UserScopeIdentity(actor_id=actor, subject=actor))
    failed_actor = str(uuid4())
    broken = PostgresWorkspaceProvisioningService(
        service_factory, auth_directory=_Directory(fail=True)
    )
    with pytest.raises(RuntimeError, match="directory outage"):
        broken.provision(UserScopeIdentity(actor_id=failed_actor, subject=failed_actor))
    assert provisioner._existing_tenant(failed_actor) is None
    print(
        json.dumps(
            {
                "onboarding_http": {
                    "workspace": tenant,
                    "store": store_id,
                    "cross_tenant": "denied",
                    "directory": "synthetic",
                    "model_calls": 0,
                }
            }
        )
    )


def test_signup_credential_cannot_enumerate_or_assume_an_admin_role(managed_schema):
    dsn = os.environ.get("STOREOS_MANAGED_PG_WORKSPACE_DSN")
    if not dsn:
        pytest.skip("dedicated signup credential required")
    with psycopg.connect(dsn) as conn:
        assert conn.execute("SELECT count(*) FROM users").fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM tenants").fetchone() == (0,)
        assert conn.execute(
            "SELECT rolcanlogin,rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication "
            "FROM pg_roles WHERE rolname=current_user"
        ).fetchone() == (True, False, False, False, False, False)
        assert conn.execute(
            "SELECT pg_has_role(current_user,'workspace_provisioner','MEMBER')"
        ).fetchone() == (False,)
        for column in ("role", "status", "store_id", "user_id"):
            assert conn.execute(
                "SELECT has_column_privilege(current_user,'tenant_memberships',%s,'UPDATE')",
                (column,),
            ).fetchone() == (False,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("SET LOCAL ROLE workspace_provisioner")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("SELECT * FROM storeos_meta.schema_migrations")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("SELECT * FROM pg_authid")


@pytest.fixture
def isolated_database(managed_dsn):
    name = "storeos_managed_" + uuid4().hex
    admin_dsn = os.environ["STOREOS_MANAGED_PG_ADMIN_DSN"]
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {} OWNER migrator").format(sql.Identifier(name)))
    try:
        yield make_conninfo(managed_dsn, dbname=name), make_conninfo(admin_dsn, dbname=name)
    finally:
        with psycopg.connect(admin_dsn, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def test_retirement_refuses_hidden_data_and_rolls_back_policy(isolated_database):
    dsn, admin_dsn = isolated_database
    tables = (
        "messages",
        "sessions",
        "break_glass_grants",
        "tax_review_packages",
        "sales_snapshots",
        "payment_obligations",
    )
    with psycopg.connect(dsn) as conn:
        for table in tables:
            conn.execute(sql.SQL("CREATE TABLE {}(id integer)").format(sql.Identifier(table)))
            conn.execute(
                sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(sql.Identifier(table))
            )
            conn.execute(
                sql.SQL("ALTER TABLE {} FORCE ROW LEVEL SECURITY").format(sql.Identifier(table))
            )
    with psycopg.connect(admin_dsn) as conn:
        conn.execute("INSERT INTO messages VALUES (1)")
    with psycopg.connect(dsn) as conn:
        assert conn.execute("SELECT count(*) FROM messages").fetchone() == (0,)
    path = next(p for p in migration_files() if p.name.startswith("0177_"))
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState, match="1 row"):
        apply_migrations(dsn, [path])
    with psycopg.connect(admin_dsn) as conn:
        assert conn.execute("SELECT count(*) FROM messages").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM storeos_meta.schema_migrations").fetchone() == (
            0,
        )
        assert conn.execute(
            "SELECT count(*) FROM pg_policy WHERE polname='storeos_migration_retirement_read'"
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT to_regrole('storeos_migration_retirement_reader')"
        ).fetchone() == (None,)


def test_failed_migration_leaks_no_create_grants(isolated_database, tmp_path):
    dsn, _ = isolated_database
    with psycopg.connect(dsn) as conn:
        conn.execute("CREATE SCHEMA app")
    path = tmp_path / "9999_failure.sql"
    path.write_text("CREATE TABLE doomed(id integer); SELECT 1/0;", encoding="utf-8")
    with pytest.raises(psycopg.errors.DivisionByZero):
        apply_migrations(dsn, [path])
    with psycopg.connect(dsn) as conn:
        assert conn.execute("SELECT to_regclass('doomed')").fetchone() == (None,)
        assert conn.execute("SELECT count(*) FROM storeos_meta.schema_migrations").fetchone() == (
            0,
        )
        for role in (WRITER_ROLE, "document_source_witness"):
            assert conn.execute(
                "SELECT has_schema_privilege(%s,'app','CREATE')", (role,)
            ).fetchone() == (False,)


def test_upgrade_backfills_missing_health_and_preserves_failure(isolated_database):
    dsn, admin_dsn = isolated_database
    files = migration_files()
    health = next(i for i, p in enumerate(files) if p.name.startswith("0046_"))
    fix = next(i for i, p in enumerate(files) if p.name.startswith("0385_"))
    apply_migrations(dsn, files[:health])
    tenants = [str(uuid4()), str(uuid4())]
    with psycopg.connect(dsn) as conn:
        for tenant in tenants:
            GucTenantScope(tenant).apply(conn)
            conn.execute("INSERT INTO tenants(id) VALUES (%s)", (tenant,))
    apply_migrations(dsn, files[health:fix])
    with psycopg.connect(admin_dsn) as conn:
        conn.execute(
            "INSERT INTO soft_memory_retention_health(tenant_id,status,last_attempt_at,"
            "last_failure_at,consecutive_failures,failure_code) "
            "VALUES (%s,'failed',now(),now(),2,'preserve_failure')",
            (tenants[0],),
        )
    apply_migrations(dsn, files[fix:])
    with psycopg.connect(admin_dsn) as conn:
        assert conn.execute(
            "SELECT status,consecutive_failures,failure_code FROM soft_memory_retention_health "
            "WHERE tenant_id=%s",
            (tenants[0],),
        ).fetchone() == ("failed", 2, "preserve_failure")
        assert conn.execute(
            "SELECT status FROM soft_memory_retention_health WHERE tenant_id=%s", (tenants[1],)
        ).fetchone() == ("pending",)


def test_execution_checksums_and_original_legacy_records(isolated_database, tmp_path):
    dsn, _ = isolated_database
    path = tmp_path / "9999_probe.sql"
    path.write_text("SELECT 1;", encoding="utf-8")
    assert apply_migrations(dsn, [path]) == ([path.name], [])
    with psycopg.connect(dsn) as conn:
        conn.execute("UPDATE storeos_meta.schema_migrations SET execution_checksum=NULL")
    assert apply_migrations(dsn, [path]) == ([], [path.name])
    with psycopg.connect(dsn) as conn:
        conn.execute("UPDATE storeos_meta.schema_migrations SET execution_checksum='tampered'")
    with pytest.raises(RuntimeError, match="execution checksum changed"):
        apply_migrations(dsn, [path])
    path.write_text("SELECT 2;", encoding="utf-8")
    with pytest.raises(RuntimeError, match="migration checksum changed"):
        apply_migrations(dsn, [path])
