"""`_conn_factory` 가 실제로 풀을 타는가 (PLAN_51 Phase 2 · X-8).

## 이 파일이 있는 이유

테스트 픽스처(`app_conn_factory`)는 자기 팩토리를 만들므로 **production 의 `_conn_factory`
를 한 번도 실행하지 않는다.** 그대로 두면 풀 배선이 "있지만 도는지는 모르는" 상태가 된다
(`[[wiring-exists-vs-wiring-runs]]`). 그래서 여기서는 그 함수를 직접 부른다.
"""

from __future__ import annotations

import os

import pytest
from src.infrastructure.composition import _conn_factory, close_connection_pools

pytestmark = [pytest.mark.integration]

DSN = os.environ.get("STOREOS_TEST_APP_DSN") or os.environ.get(
    "DATABASE_URL", "postgresql://app:app@127.0.0.1:5433/storeos"
)


@pytest.fixture(autouse=True)
def _clean_pools():
    close_connection_pools()
    yield
    close_connection_pools()


def test_factory_yields_a_working_connection(pg_migrated: bool) -> None:
    factory = _conn_factory(DSN)

    with factory() as conn:
        assert conn.execute("SELECT 1").fetchone()[0] == 1


def test_connections_are_returned_and_reused(pg_migrated: bool) -> None:
    """풀의 요점 — 두 번째 `with` 가 **같은 백엔드**를 다시 쓴다(새로 열지 않는다)."""
    factory = _conn_factory(DSN)

    with factory() as conn:
        first = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
    with factory() as conn:
        second = conn.execute("SELECT pg_backend_pid()").fetchone()[0]

    assert first == second, "커넥션이 반납되지 않았거나 매번 새로 열고 있다"


def test_one_pool_per_dsn(pg_migrated: bool) -> None:
    """팩토리를 여러 번 만들어도 풀은 하나다 — 아니면 총 커넥션 상한이 무의미해진다."""
    first = _conn_factory(DSN)
    second = _conn_factory(DSN)

    with first() as conn_a:
        pid_a = conn_a.execute("SELECT pg_backend_pid()").fetchone()[0]
    with second() as conn_b:
        pid_b = conn_b.execute("SELECT pg_backend_pid()").fetchone()[0]

    assert pid_a == pid_b


def test_tenant_guc_does_not_leak_to_the_next_borrower(pg_migrated: bool) -> None:
    """🔒 풀링에서 가장 무서운 것 — 재사용된 커넥션이 앞 차용자의 테넌트를 물고 있는가.

    `GucTenantScope.apply` 가 `set_config(…, true)`(트랜잭션 로컬)이라 구조적으로 불가하지만,
    **그 가정이 깨지면 cross-tenant** 다. 가정을 테스트로 고정한다.
    """
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    factory = _conn_factory(DSN)
    tenant = "11111111-1111-1111-1111-111111111111"

    with factory() as conn, conn.transaction():
        GucTenantScope(tenant).apply(conn)
        assert conn.execute("SELECT current_setting('app.tenant_id', true)").fetchone()[0] == tenant

    with factory() as conn:
        leaked = conn.execute("SELECT current_setting('app.tenant_id', true)").fetchone()[0]

    assert not leaked, f"앞 차용자의 테넌트가 남았다: {leaked!r}"
