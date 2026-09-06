"""제어 평면 원장의 격리를 **데이터베이스에서** 잰다 (PLAN_65 Phase 3).

## 🔴 질의문의 조건과 RLS 는 서로를 대신하지 못한다

`PostgresSandboxControlLedger` 는 질의문에 `tenant_id = %(tenant)s` 를 적고, 마이그레이션
0107 은 같은 사실을 RLS 정책으로도 건다. 계약 스위트는 그 둘이 **함께** 걸린 상태만
지나가므로, 한쪽이 사라져도 통과한다. 이 파일은 질의문 조건을 **일부러 빼고** 물어서
남은 한쪽이 실제로 막는지 잰다.

## 🔒 `app` 역할은 이 표에 닿을 수 없어야 한다

제어 서비스는 신뢰할 수 없는 코드를 실행하는 쪽이다. 제품 역할과 제어 역할이 같은 표를
공유하면 한쪽이 뚫렸을 때 다른 쪽이 함께 열린다. `0002_rls.sql` 의
`GRANT ... ON ALL TABLES` 는 그 시점의 표에만 걸리므로 새 표는 기본적으로 닫혀 있는데,
*"기본적으로 닫혀 있다"* 와 *"닫혀 있는 것을 확인했다"* 는 다르다.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import pytest

pytestmark = pytest.mark.security

_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos")

_MINE = "tenant-mine"
_THEIRS = "tenant-theirs"
_DIGEST = "sha256:" + "a" * 64

_LIMITS_JSON = (
    '{"cpu_millis":1000,"memory_mb":512,"max_processes":16,'
    '"timeout_ms":10000,"max_output_bytes":32768,"max_artifact_bytes":1048576}'
)

_SEED = (
    "INSERT INTO sandbox_control_requests "
    "(tenant_id, run_id, request_id, request_digest, workspace_id, phase, limits) "
    "VALUES (%s, %s, %s, %s, %s, 'created', %s::jsonb)"
)


@pytest.fixture
def seeded(pg_admin: Any) -> Any:
    """두 테넌트의 행을 superuser 로 심는다(RLS 우회)."""
    for tenant in (_MINE, _THEIRS):
        pg_admin.execute(
            _SEED,
            (tenant, "run-1", f"request-{tenant}", _DIGEST, f"ws-{tenant}", _LIMITS_JSON),
        )
    return pg_admin


def _scoped_rows(factory: Callable[[], Any], tenant: str | None) -> list[Any]:
    """🔒 질의문에 테넌트 조건을 **적지 않는다.** 여기서 걸러 주는 것은 RLS 뿐이다."""
    with factory() as conn, conn.transaction():
        if tenant is not None:
            conn.execute("SELECT set_config('sandbox.tenant_id', %s, true)", (tenant,))
        return conn.execute("SELECT tenant_id, request_id FROM sandbox_control_requests").fetchall()


def test_the_scoped_read_actually_sees_its_own_row(
    seeded: Any, sandbox_control_conn_factory: Callable[[], Any]
) -> None:
    """🔒 양성 대조. 아무것도 못 보는 연결이면 아래 격리 규칙이 공허하게 통과한다."""
    rows = _scoped_rows(sandbox_control_conn_factory, _MINE)
    assert [(tenant, request) for tenant, request in rows] == [(_MINE, f"request-{_MINE}")]


def test_a_tenant_cannot_see_another_tenants_request(
    seeded: Any, sandbox_control_conn_factory: Callable[[], Any]
) -> None:
    """🚨 **정본 규칙**: 질의문이 테넌트를 걸지 않아도 남의 행은 보이지 않는다.

    🔴 이것이 깨지면 복구 조회가 남의 실행 결과를 돌려줄 수 있고, 되울림 검사는 그 값이
       **자기 요청의 값과 같은지**만 보므로 같은 request_id 를 쓴 다른 테넌트의 행은
       그 검사를 통과한다.
    """
    rows = _scoped_rows(sandbox_control_conn_factory, _MINE)
    assert all(tenant == _MINE for tenant, _request in rows), f"다른 테넌트의 행이 보인다: {rows}"


def test_without_the_tenant_guc_the_ledger_is_empty(
    seeded: Any, sandbox_control_conn_factory: Callable[[], Any]
) -> None:
    """🔒 미설정은 전체 공개가 아니라 0행이다 — fail-closed 다."""
    assert _scoped_rows(sandbox_control_conn_factory, None) == []


def test_the_product_role_cannot_touch_the_control_ledger(seeded: Any) -> None:
    """🚨 **정본 규칙**: 제품 역할 `app` 은 이 표에 아무 권한이 없다."""
    import psycopg
    from psycopg.errors import InsufficientPrivilege

    with psycopg.connect(_APP_DSN) as conn, pytest.raises(InsufficientPrivilege):
        conn.execute("SELECT 1 FROM sandbox_control_requests")


def test_the_control_role_cannot_delete_the_ledger(
    seeded: Any, sandbox_control_conn_factory: Callable[[], Any]
) -> None:
    """🔒 지울 수 있으면 멱등성이 지워진다 — 지워진 요청은 처음부터 다시 실행된다."""
    from psycopg.errors import InsufficientPrivilege

    with (
        sandbox_control_conn_factory() as conn,
        conn.transaction(),
        pytest.raises(InsufficientPrivilege),
    ):
        conn.execute("SELECT set_config('sandbox.tenant_id', %s, true)", (_MINE,))
        conn.execute("DELETE FROM sandbox_control_requests")


def test_the_phase_cannot_move_backwards_in_the_database(
    seeded: Any, sandbox_control_conn_factory: Callable[[], Any]
) -> None:
    """🔒 애플리케이션이 그러지 않도록 쓰여 있어도, 그 보장은 애플리케이션이 하나일 때만 참이다."""
    from psycopg.errors import InsufficientPrivilege

    factory = sandbox_control_conn_factory
    with factory() as conn, conn.transaction():
        conn.execute("SELECT set_config('sandbox.tenant_id', %s, true)", (_MINE,))
        conn.execute(
            "UPDATE sandbox_control_requests SET phase = 'executed' WHERE tenant_id = %s", (_MINE,)
        )
    with factory() as conn, conn.transaction(), pytest.raises(InsufficientPrivilege):
        conn.execute("SELECT set_config('sandbox.tenant_id', %s, true)", (_MINE,))
        conn.execute(
            "UPDATE sandbox_control_requests SET phase = 'created' WHERE tenant_id = %s", (_MINE,)
        )


def test_the_request_digest_is_immutable(
    seeded: Any, sandbox_control_conn_factory: Callable[[], Any]
) -> None:
    """🚨 되울림 값이 나중에 바뀌면, 재사용된 요청 식별자가 조용히 통과한다."""
    from psycopg.errors import InsufficientPrivilege

    with (
        sandbox_control_conn_factory() as conn,
        conn.transaction(),
        pytest.raises(InsufficientPrivilege),
    ):
        conn.execute("SELECT set_config('sandbox.tenant_id', %s, true)", (_MINE,))
        conn.execute(
            "UPDATE sandbox_control_requests SET request_digest = %s WHERE tenant_id = %s",
            ("sha256:" + "b" * 64, _MINE),
        )


def test_a_torn_down_row_must_carry_its_evidence(
    seeded: Any, sandbox_control_conn_factory: Callable[[], Any]
) -> None:
    """🔒 철거를 선언하면서 증거를 대지 않는 행은 저장될 수 없다."""
    from psycopg.errors import CheckViolation

    with (
        sandbox_control_conn_factory() as conn,
        conn.transaction(),
        pytest.raises(CheckViolation),
    ):
        conn.execute("SELECT set_config('sandbox.tenant_id', %s, true)", (_MINE,))
        conn.execute(
            "UPDATE sandbox_control_requests SET phase = 'torn_down' WHERE tenant_id = %s", (_MINE,)
        )


def test_a_tenant_cannot_write_a_row_for_another_tenant(
    seeded: Any, sandbox_control_conn_factory: Callable[[], Any]
) -> None:
    """🚨 `WITH CHECK` 이 없으면 남의 테넌트 이름으로 행을 심을 수 있다."""
    import psycopg

    with (
        sandbox_control_conn_factory() as conn,
        conn.transaction(),
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute("SELECT set_config('sandbox.tenant_id', %s, true)", (_MINE,))
        conn.execute(
            _SEED,
            (_THEIRS, "run-2", "planted", _DIGEST, "ws-planted", _LIMITS_JSON),
        )
