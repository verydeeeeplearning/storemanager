"""GUC(app.tenant_id) 미설정 시 0행 + service-role 경로는 명시 scope 강제.

PLAN: PLAN_01 Phase 2 · 진단 D-4
GREEN: 로컬 Postgres(Docker) + RLS fail-closed. DB 미가용 시 conftest가 skip.
"""

import uuid

import pytest
from src.infrastructure.persistence.tenant_scope import (
    NoTenantScope,
    ServiceRoleScope,
)

pytestmark = [pytest.mark.security]


def test_no_guc_returns_zero_rows(seed_tenants, pg_repo):
    # GUC 미설정 → current_setting('app.tenant_id', true)=NULL → RLS fail-closed(0행).
    rows = pg_repo.query("sales", {}, NoTenantScope())
    assert rows == []


def test_service_role_requires_explicit_scope():
    # worker(RLS 우회) 경로는 명시 tenant_id가 필수 — 누락 시 fail-closed.
    with pytest.raises(ValueError):
        ServiceRoleScope("")


def test_service_role_injects_scope_and_audits(seed_tenants, pg_repo):
    scope = ServiceRoleScope(seed_tenants["tenant_a"])
    rows = pg_repo.query("sales", {}, scope)
    # 명시 scope 술어로 자기 테넌트만 (RLS 우회 가정 하에서도 격리).
    assert all(str(r["tenant_id"]) == seed_tenants["tenant_a"] for r in rows)
    # audit 기록됨.
    assert scope.audit and scope.audit[-1]["tenant_id"] == seed_tenants["tenant_a"]


def test_service_role_insert_rejects_mismatched_tenant(seed_tenants, pg_repo):
    scope = ServiceRoleScope(seed_tenants["tenant_a"])

    with pytest.raises(PermissionError, match="tenant_id"):
        pg_repo.insert(
            "sales",
            {
                "id": str(uuid.uuid4()),
                "tenant_id": seed_tenants["tenant_b"],
                "store_id": seed_tenants["store_b"],
                "amount": 9,
            },
            scope,
        )
