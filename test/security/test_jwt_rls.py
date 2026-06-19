"""C5 Phase 1: tenant-owned table은 backend GUC 경로로만 접근, direct path는 fail-closed.

PLAN: PLAN_01 Phase 2 (direct path disabled) · PLAN_08 (future JWT direct path)
GREEN: 로컬 Postgres(Docker). DB 미가용 시 conftest pg_migrated가 skip.
"""
import pytest

pytestmark = [pytest.mark.security]


def test_phase1_direct_path_without_backend_guc_is_fail_closed(seed_tenants, app_conn_factory):
    """backend GUC 경로를 거치지 않은 직접 app 커넥션은 tenant row 0행(fail-closed)."""
    with app_conn_factory() as conn:
        rows = conn.execute("SELECT * FROM sales").fetchall()
    assert rows == []  # GUC 미설정 → RLS 0행


def test_missing_tenant_context_fails_closed(seed_tenants, app_conn_factory):
    """GUC도 JWT tenant claim도 없으면 어떤 테넌트 행도 반환하지 않는다."""
    with app_conn_factory() as conn, conn.transaction():
        # 빈/무효 컨텍스트에서도 0행(에러 아님) — current_setting(..., true) NULL 처리
        rows = conn.execute("SELECT * FROM stores").fetchall()
    assert rows == []


@pytest.mark.awaiting_impl("PLAN_08 — JWT direct path canonical GUC/JWT helper")
def test_plan08_future_backend_guc_and_jwt_direct_path_select_same_tenant_only():
    """PLAN_08: direct path 오픈 시 GUC와 JWT가 동일 tenant 의미로 해석되어야 한다."""
    raise NotImplementedError("PLAN_08 canonical GUC/JWT tenant helper before direct path")
