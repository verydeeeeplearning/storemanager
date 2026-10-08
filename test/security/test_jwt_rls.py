"""C5 tenant access: backend GUC fail-closed.

The JWT direct path is a PLAN_08 future feature that the product does not have. The test that
compared JWT and GUC tenants through a test-only copy function was removed in PLAN_70 Phase 3
(D-14, git history has it).
"""

import pytest

pytestmark = [pytest.mark.security]


def test_phase1_direct_path_without_backend_guc_is_fail_closed(seed_tenants, app_conn_factory):
    with app_conn_factory() as conn:
        rows = conn.execute("SELECT * FROM sales").fetchall()
    assert rows == []


def test_missing_tenant_context_fails_closed(seed_tenants, app_conn_factory):
    with app_conn_factory() as conn, conn.transaction():
        rows = conn.execute("SELECT * FROM stores").fetchall()
    assert rows == []
