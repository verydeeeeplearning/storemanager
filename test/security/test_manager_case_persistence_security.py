from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from psycopg.errors import ForeignKeyViolation, InsufficientPrivilege
from src.domain.errors import CrossTenantAccess
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.manager_case_support import make_case_change

pytestmark = pytest.mark.security

_MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0051_manager_cases.sql"
)


def test_manager_case_schema_forces_rls_and_append_only_events():
    sql = _MIGRATION.read_text(encoding="utf-8")

    for table in ("manager_cases", "manager_case_events", "manager_case_links"):
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in sql
        assert table in sql
    assert "manager_case_event_append_only" in sql
    assert "BEFORE UPDATE OR DELETE ON manager_case_events" in sql
    assert "manager_cases_open_source_unique" in sql
    assert "FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)" in sql
    assert sql.count("SECURITY INVOKER") == 3
    assert sql.count("SET search_path = pg_catalog, public, app") == 3
    assert sql.count("REVOKE ALL ON FUNCTION app.") == 3


def test_manager_case_rls_and_explicit_store_scope_fail_closed(
    seed_tenants, app_conn_factory, pg_admin
):
    tenant_a, tenant_b = seed_tenants["tenant_a"], seed_tenants["tenant_b"]
    store_a, store_b = seed_tenants["store_a"], seed_tenants["store_b"]
    store_a2 = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
        (store_a2, tenant_a),
    )
    repo = PostgresManagerCaseRepository(app_conn_factory)
    case_a = repo.create(
        make_case_change(tenant_a, store_a, source_fingerprint="a" * 64),
        GucTenantScope(tenant_a),
        store_id=store_a,
    )
    case_b = repo.create(
        make_case_change(tenant_b, store_b, source_fingerprint="b" * 64),
        GucTenantScope(tenant_b),
        store_id=store_b,
    )

    with app_conn_factory() as conn, conn.transaction():
        assert conn.execute("SELECT count(*) FROM manager_cases").fetchone()[0] == 0
    with pytest.raises(KeyError):
        repo.load(case_b.case_id, GucTenantScope(tenant_a), store_id=store_b)
    with pytest.raises(KeyError):
        repo.load(case_a.case_id, GucTenantScope(tenant_a), store_id=store_a2)
    with pytest.raises(CrossTenantAccess):
        repo.create(
            make_case_change(tenant_a, store_a, source_fingerprint="c" * 64),
            GucTenantScope(tenant_a),
            store_id=store_a2,
        )


def test_manager_case_composite_fk_and_child_store_trigger_reject_mismatch(
    seed_tenants, app_conn_factory, pg_admin
):
    tenant_a = seed_tenants["tenant_a"]
    store_a, store_b = seed_tenants["store_a"], seed_tenants["store_b"]
    scope = GucTenantScope(tenant_a)
    repo = PostgresManagerCaseRepository(app_conn_factory)

    with pytest.raises(ForeignKeyViolation):
        repo.create(
            make_case_change(tenant_a, store_b, source_fingerprint="c" * 64),
            scope,
            store_id=store_b,
        )

    case = repo.create(
        make_case_change(tenant_a, store_a, source_fingerprint="d" * 64),
        scope,
        store_id=store_a,
    )
    store_a2 = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
        (store_a2, tenant_a),
    )
    with pytest.raises(ForeignKeyViolation, match="store scope mismatch"):
        with app_conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "INSERT INTO manager_case_events("
                "event_id,tenant_id,store_id,case_id,event_type,actor_type,actor_ref,"
                "source_type,source_ref,occurred_at,ingested_at,idempotency_key,payload_ref,"
                "payload_hash,evidence_refs,runtime_identity_ref,policy_snapshot_ref,"
                "redaction_profile) "
                "SELECT %s,tenant_id,%s,case_id,event_type,actor_type,actor_ref,source_type,"
                "source_ref,occurred_at,ingested_at,%s,payload_ref,payload_hash,evidence_refs,"
                "runtime_identity_ref,policy_snapshot_ref,redaction_profile "
                "FROM manager_case_events WHERE tenant_id=%s AND case_id=%s LIMIT 1",
                (str(uuid4()), store_a2, "bad-store-event", tenant_a, case.case_id),
            )


def test_manager_case_event_rows_cannot_be_updated_or_deleted(seed_tenants, app_conn_factory):
    tenant_id, store_id = seed_tenants["tenant_a"], seed_tenants["store_a"]
    scope = GucTenantScope(tenant_id)
    repo = PostgresManagerCaseRepository(app_conn_factory)
    case = repo.create(
        make_case_change(tenant_id, store_id),
        scope,
        store_id=store_id,
    )

    for sql in (
        "UPDATE manager_case_events SET event_type='tampered' WHERE case_id=%s",
        "DELETE FROM manager_case_events WHERE case_id=%s",
    ):
        with pytest.raises(InsufficientPrivilege):
            with app_conn_factory() as conn, conn.transaction():
                scope.apply(conn)
                conn.execute(sql, (case.case_id,))
