"""capability 테이블도 동일 테넌시 불변식(복합FK + RLS 격리)을 갖는다.

PLAN: PLAN_01 Phase 2 잔여 정합 · SPEC §7.1 "동일 패턴"
GREEN: 로컬 Postgres(Docker). DB 미가용 시 conftest pg_migrated가 skip.
"""

import uuid

import pytest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]

# store 종속(복합 FK) capability 테이블 표본.
_STORE_TABLES = ["orders", "reviews", "grant_applications", "campaigns", "labor_calcs"]


@pytest.mark.parametrize("table", _STORE_TABLES)
def test_capability_table_composite_fk_rejects_foreign_store(table, seed_tenants, pg_admin):
    with pytest.raises(Exception) as exc:
        pg_admin.execute(
            f"INSERT INTO {table}(id, tenant_id, store_id) VALUES (%s, %s, %s)",
            (str(uuid.uuid4()), seed_tenants["tenant_a"], seed_tenants["store_b"]),
        )
    assert "foreign key" in str(exc.value).lower()


@pytest.mark.parametrize("table", _STORE_TABLES)
def test_capability_table_rls_isolates(table, seed_tenants, pg_admin, pg_repo):
    # A·B 각각 1행 시딩(superuser, RLS 우회)
    pg_admin.execute(
        f"INSERT INTO {table}(id, tenant_id, store_id) VALUES (%s,%s,%s),(%s,%s,%s)",
        (
            str(uuid.uuid4()),
            seed_tenants["tenant_a"],
            seed_tenants["store_a"],
            str(uuid.uuid4()),
            seed_tenants["tenant_b"],
            seed_tenants["store_b"],
        ),
    )
    rows = pg_repo.query(table, {}, GucTenantScope(seed_tenants["tenant_a"]))
    assert len(rows) == 1
    assert str(rows[0]["tenant_id"]) == seed_tenants["tenant_a"]


def test_audit_log_tenant_isolated(seed_tenants, pg_admin, pg_repo):
    pg_admin.execute(
        "INSERT INTO audit_log(id, tenant_id, action) VALUES (%s,%s,'commit'),(%s,%s,'commit')",
        (str(uuid.uuid4()), seed_tenants["tenant_a"], str(uuid.uuid4()), seed_tenants["tenant_b"]),
    )
    rows = pg_repo.query("audit_log", {}, GucTenantScope(seed_tenants["tenant_a"]))
    assert len(rows) == 1 and str(rows[0]["tenant_id"]) == seed_tenants["tenant_a"]
