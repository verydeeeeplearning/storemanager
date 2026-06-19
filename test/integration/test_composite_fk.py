"""타 테넌트 store_id로 row 삽입 시 (tenant_id, store_id) 복합 FK 거부.

PLAN: PLAN_01 Phase 2 · SPEC §7.1 · 진단 #10
GREEN: 로컬 Postgres(Docker). DB 미가용 시 conftest pg_migrated가 skip.
"""
import uuid

import pytest

pytestmark = [pytest.mark.integration]


def test_composite_fk_rejects_foreign_store(seed_tenants, pg_admin):
    # tenant=A 인데 store=B의 store_id를 참조 → (tenant_id, store_id) 복합 FK 위반.
    # superuser(RLS 우회)로 시도해도 FK는 DB 레벨에서 강제됨을 확인.
    with pytest.raises(Exception) as exc:
        pg_admin.execute(
            "INSERT INTO sales(id, tenant_id, store_id, amount) VALUES (%s, %s, %s, 9)",
            (str(uuid.uuid4()), seed_tenants["tenant_a"], seed_tenants["store_b"]),
        )
    assert "foreign key" in str(exc.value).lower()


def test_composite_fk_allows_matching_store(seed_tenants, pg_admin):
    # 같은 테넌트의 store_id는 허용.
    pg_admin.execute(
        "INSERT INTO sales(id, tenant_id, store_id, amount) VALUES (%s, %s, %s, 9)",
        (str(uuid.uuid4()), seed_tenants["tenant_a"], seed_tenants["store_a"]),
    )
