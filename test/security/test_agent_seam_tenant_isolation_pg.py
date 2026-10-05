"""도너 접합부 4종이 테넌트를 넘지 못한다 — Phase 2.5 (중첩 방어 실증).

PLAN: PLAN_45 Phase 2.5 · PLAN_27 RLS/TenantScope

Phase 1 판정: 도너 `TenantScopeMiddleware`는 **대체가 아니라 중첩**이다. 앱 레벨에서
`store_id`를 주입하지만 **최종 방어선은 DB RLS + `GucTenantScope`**다.

여기서 실증하는 것: **도너 미들웨어가 아예 없어도** 접합부가 테넌트를 넘지 못한다.
접합부는 도너 인자를 버리고 frozen identity를 쓰며, 그 identity와 다른 tenant scope로는
저장소에 닿을 수 없다.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from psycopg.rows import dict_row
from src.application.run_context import RunContextResolver
from src.infrastructure.agents.executor_seam import (
    APPROVAL_RECEIPT_PREFIX,
    ApprovalBoundExecutor,
)
from src.infrastructure.kernel.approval_reader import (
    ApprovalNotFound,
    PostgresApprovalStager,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider

from test.builders import make_identity
from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.security, pytest.mark.integration]


def _seed_run(conn_factory, scope, run_id: str, store_id: str) -> None:
    actor_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"test:seam-caller:{run_id}"))
    identity = make_identity(
        tenant_id=scope.tenant_id,
        run_id=run_id,
        store_id=store_id,
        actor_id=actor_id,
        actor_role="owner",
        auth_type="on_behalf_of",
        caller_actor_id=actor_id,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    PostgresRunStateStore(conn_factory).create(
        identity, StaticPolicyProvider().snapshot_for(identity), scope, capability="mon03"
    )


def _executor(conn_factory, scope, *, tenant_id: str, store_id: str, run_id: str) -> Any:
    ctx = RunContextResolver(run_store=PostgresRunStateStore(conn_factory)).resolve(
        run_id, GucTenantScope(tenant_id)
    )
    assert ctx.identity.store_id == store_id
    return ApprovalBoundExecutor(
        ctx=ctx, scope=scope, stage_approval=PostgresApprovalStager(conn_factory)
    )


def test_seam_cannot_stage_an_approval_into_another_tenant(seed_tenants, app_conn_factory):
    """🔒 A 테넌트 run을 B 스코프로 stage 하려 하면 저장소가 막는다.

    도너 미들웨어를 통과했든 안 했든, identity와 scope가 어긋나면 승인 행이 생기지 않는다.
    """
    del seed_tenants
    scope_a = GucTenantScope(DB_TENANT_A)
    scope_b = GucTenantScope(DB_TENANT_B)
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope_a, run_id, DB_STORE_A)

    # identity는 A인데 scope만 B로 바꿔치기한 접합부.
    crossed = _executor(
        app_conn_factory, scope_b, tenant_id=DB_TENANT_A, store_id=DB_STORE_A, run_id=run_id
    )

    # B 스코프에서는 A의 run 자체가 **RLS로 보이지 않는다** → 승인 대상이 없다.
    with pytest.raises(ApprovalNotFound, match="run not found"):
        crossed.execute(None, "공고 게시", "내용")

    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT count(*) AS n FROM approval_requests WHERE run_id=%s", (run_id,))
            assert cur.fetchone()["n"] == 0  # 다른 테넌트로 승인이 새지 않았다


def test_approval_created_in_a_is_invisible_to_b(seed_tenants, app_conn_factory):
    """🔒 A에서 만든 승인은 B 스코프에서 보이지 않는다 — 읽기 격리."""
    del seed_tenants
    scope_a = GucTenantScope(DB_TENANT_A)
    scope_b = GucTenantScope(DB_TENANT_B)
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope_a, run_id, DB_STORE_A)

    receipt = _executor(
        app_conn_factory, scope_a, tenant_id=DB_TENANT_A, store_id=DB_STORE_A, run_id=run_id
    ).execute(None, "공고 게시", "내용")
    approval_id = receipt.removeprefix(APPROVAL_RECEIPT_PREFIX)

    with app_conn_factory() as conn, conn.transaction():
        scope_b.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT count(*) AS n FROM approval_requests WHERE id=%s", (approval_id,))
            assert cur.fetchone()["n"] == 0  # B에서는 존재하지 않는다

    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT count(*) AS n FROM approval_requests WHERE id=%s", (approval_id,))
            assert cur.fetchone()["n"] == 1  # A에서는 보인다


def test_seam_ignores_a_donor_supplied_store_from_another_tenant(seed_tenants, app_conn_factory):
    """🔒 도너가 **다른 테넌트의 store_id**를 넘겨도 승인은 자기 store에 결속된다."""
    del seed_tenants
    scope_a = GucTenantScope(DB_TENANT_A)
    run_id = str(uuid.uuid4())
    _seed_run(app_conn_factory, scope_a, run_id, DB_STORE_A)

    receipt = _executor(
        app_conn_factory, scope_a, tenant_id=DB_TENANT_A, store_id=DB_STORE_A, run_id=run_id
    ).execute(DB_STORE_B, "공고 게시", "내용")  # ← B 매장을 밀어넣는다

    approval_id = receipt.removeprefix(APPROVAL_RECEIPT_PREFIX)
    with app_conn_factory() as conn, conn.transaction():
        scope_a.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT store_id FROM approval_requests WHERE id=%s", (approval_id,))
            assert str(cur.fetchone()["store_id"]) == DB_STORE_A  # 자기 store 그대로
