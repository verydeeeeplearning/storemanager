"""Tenant A 세션이 B의 row 조회·삽입·수정 불가 (USING + WITH CHECK 양쪽).

PLAN: PLAN_01 Phase 2 · SPEC §7.2
GREEN: 로컬 Postgres(Docker) + RLS. DB 미가용 시 conftest pg_migrated가 skip.
"""

import uuid

import pytest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]


def test_rls_blocks_cross_tenant_select(seed_tenants, pg_repo):
    scope_a = GucTenantScope(seed_tenants["tenant_a"])
    rows = pg_repo.query("sales", {}, scope_a)
    # A 스코프는 A의 1행만 본다 (B행 비가시 — USING)
    assert len(rows) == 1
    assert str(rows[0]["tenant_id"]) == seed_tenants["tenant_a"]


def test_rls_blocks_cross_tenant_insert(seed_tenants, pg_repo):
    scope_a = GucTenantScope(seed_tenants["tenant_a"])
    # A 스코프로 B 테넌트 row 삽입 시도 → WITH CHECK 위반
    with pytest.raises(Exception) as exc:
        pg_repo.insert(
            "sales",
            {
                "id": str(uuid.uuid4()),
                "tenant_id": seed_tenants["tenant_b"],
                "store_id": seed_tenants["store_b"],
                "amount": 9,
            },
            scope_a,
        )
    assert "row-level security" in str(exc.value).lower() or "policy" in str(exc.value).lower()


def test_rls_same_tenant_insert_succeeds(seed_tenants, pg_repo):
    scope_a = GucTenantScope(seed_tenants["tenant_a"])
    row = pg_repo.insert(
        "sales",
        {
            "id": str(uuid.uuid4()),
            "tenant_id": seed_tenants["tenant_a"],
            "store_id": seed_tenants["store_a"],
            "amount": 50,
        },
        scope_a,
    )
    assert str(row["tenant_id"]) == seed_tenants["tenant_a"]
    assert pg_repo.query("sales", {}, scope_a).__len__() == 2  # 시드 1 + 신규 1
