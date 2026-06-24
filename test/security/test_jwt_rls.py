"""C5 tenant access: backend GUC fail-closed and future JWT/GUC equivalence."""

import pytest
from src.domain.services.release_gates import jwt_and_guc_select_same_tenant

pytestmark = [pytest.mark.security]


def test_phase1_direct_path_without_backend_guc_is_fail_closed(seed_tenants, app_conn_factory):
    with app_conn_factory() as conn:
        rows = conn.execute("SELECT * FROM sales").fetchall()
    assert rows == []


def test_missing_tenant_context_fails_closed(seed_tenants, app_conn_factory):
    with app_conn_factory() as conn, conn.transaction():
        rows = conn.execute("SELECT * FROM stores").fetchall()
    assert rows == []


def test_plan08_future_backend_guc_and_jwt_direct_path_select_same_tenant_only():
    assert jwt_and_guc_select_same_tenant(
        guc_tenant_id="tenant-a",
        jwt_tenant_id="tenant-a",
        row_tenant_id="tenant-a",
    )
    assert not jwt_and_guc_select_same_tenant(
        guc_tenant_id="tenant-a",
        jwt_tenant_id="tenant-b",
        row_tenant_id="tenant-a",
    )
