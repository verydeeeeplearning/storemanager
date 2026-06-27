"""durable resume exactly-once — stage 멱등 + graph_resumes 단일소비 (PLAN_38 F-D-3, INV-2).

PostgresApprovalStager(승인행 멱등 생성)와 PostgresResumeNonceConsumer(graph_resumes UNIQUE)가
재구동·크래시를 가로질러 act가 정확히 1회만 일어나게 하는 백킹을 실 PG로 검증한다.
"""

import uuid

import pytest
from src.infrastructure.kernel.approval_reader import PostgresApprovalStager
from src.infrastructure.kernel.run_state_store import (
    PostgresResumeNonceConsumer,
    PostgresRunStateStore,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]


def _count_resumes(conn_factory, scope, run_id) -> int:
    with conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM graph_resumes WHERE run_id = %s", (run_id,))
            return int(cur.fetchone()[0])


def test_stage_idempotent_and_nonce_consumes_exactly_once(seed_tenants, app_conn_factory):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    stager = PostgresApprovalStager(app_conn_factory)
    store = PostgresRunStateStore(app_conn_factory)
    consumer = PostgresResumeNonceConsumer(store)
    run_id = str(uuid.uuid4())
    intent = {"tool_name": "propose_x", "category": "propose", "tier": "R2"}
    store.create(run_id, scope)

    aid1 = stager(run_id, scope, intent)
    aid2 = stager(run_id, scope, intent)
    assert aid1 == aid2  # 멱등 — 재구동/재시드에도 승인행 1개

    assert consumer(run_id, aid1, scope) is True  # 1차 소비 → act 진행
    assert consumer(run_id, aid1, scope) is False  # 2차 = 이미 소비 → act 우회(INV-2)
    assert _count_resumes(app_conn_factory, scope, run_id) == 1  # graph_resumes 정확히 1행


def test_unstaged_tier_is_clamped_to_valid_approval_tier(seed_tenants, app_conn_factory):
    # interrupt-kind인데 tier가 R1(승인테이블 CHECK 위반)이면 R2로 클램프돼 INSERT 성공.
    scope = GucTenantScope(seed_tenants["tenant_a"])
    stager = PostgresApprovalStager(app_conn_factory)
    store = PostgresRunStateStore(app_conn_factory)
    run_id = str(uuid.uuid4())
    store.create(run_id, scope)
    aid = stager(run_id, scope, {"tool_name": "propose_x", "tier": "R1"})
    assert aid  # CHECK 위반 없이 생성됨
