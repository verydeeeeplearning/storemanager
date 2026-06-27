"""크로스-tick durable HITL — /tick 경로 end-to-end (PLAN_27 A.11 · PLAN_34 §3.6 · D34-8).

실 run_tick + 실 PostgresRunQueue/RunStateStore + 실 LangGraph(PostgresSaver durable)로:
  tick N    : gate interrupt → graph_runs WAITING_APPROVAL 주차(claim 제외) + graph 상태 영속
  (승인)    : WAITING_APPROVAL → RESUMING (사람 게이트의 큐측 전이)
  tick N+1  : 새 runtime 인스턴스(새 saver/conn = 프로세스 재시작 모사)가 durable resume → 완료
DB 미가용 시 fixture가 graceful skip.
"""

import os
import uuid

import pytest
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_hitl_graph
from src.infrastructure.runtime.tick import run_tick

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration

_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@localhost:5433/storeos"
)


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


def test_durable_hitl_resume_across_fresh_tick_instances(
    _seed, pg_admin, app_conn_factory, scope_a
):
    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) "
        "VALUES (%s, %s, 0, 'running')",
        (run_id, DB_TENANT_A),
    )
    run_store = PostgresRunStateStore(app_conn_factory)
    approvals: dict[str, str] = {}

    def _tick(saver):
        # 매 tick 새 queue/store/driver 인스턴스 = 프로세스 재시작 모사. durability는 Postgres에만.
        return run_tick(
            queue=PostgresRunQueue(app_conn_factory),
            run_store=run_store,
            outbox=OutboxService(app_conn_factory),
            driver=GraphRunDriver(
                build_hitl_graph(checkpointer=saver),
                resume_resolver=lambda rid, scope: approvals.get(str(rid)),
            ),
            dispatcher=lambda ref: ref,
            scope=scope_a,
            worker_id="tick-hitl",
        )

    def _status() -> str:
        return pg_admin.execute(
            "SELECT status FROM graph_runs WHERE run_id = %s", (run_id,)
        ).fetchone()["status"]

    # ── tick N (인스턴스 #1): gate interrupt → WAITING_APPROVAL 주차 ──
    saver1 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    assert saver1.__class__.__name__ == "PostgresSaver"  # 실제 영속 경로(degrade 아님)
    try:
        r1 = _tick(saver1)
    finally:
        saver1.conn.close()
    assert r1.completed == ()  # 미완료(gate)
    assert _status() == "waiting_approval"  # 주차됨 → claim 제외
    assert "graph.interrupted" in run_store.checkpoints(run_id, scope_a)  # durable 경계

    # ── 미승인 동안 다음 tick은 재구동 0 (WAITING_APPROVAL claim 제외) ──
    saver_mid = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        r_mid = _tick(saver_mid)
    finally:
        saver_mid.conn.close()
    assert r_mid.advanced == ()  # claim 0 (busy re-invoke 없음)
    assert _status() == "waiting_approval"

    # ── 승인(사람 게이트): WAITING_APPROVAL → RESUMING + 결정 기록 ──
    approvals[run_id] = "yes"
    PostgresRunQueue(app_conn_factory).mark_resuming(run_id, scope_a)
    assert _status() == "resuming"

    # ── tick N+1 (인스턴스 #2, 새 saver/conn): Postgres durable checkpoint에서 resume → 완료 ──
    saver2 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        r2 = _tick(saver2)
    finally:
        saver2.conn.close()
    assert r2.completed == (run_id,)  # durable resume → 완료
    assert _status() == "completed"


def test_rejected_run_is_not_resumed(_seed, pg_admin, app_conn_factory, scope_a):
    """승인되지 않은(주차) run은 완료되지 않는다 — 자동제출 금지(T3) 정합."""
    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) "
        "VALUES (%s, %s, 0, 'running')",
        (run_id, DB_TENANT_A),
    )
    run_store = PostgresRunStateStore(app_conn_factory)

    saver = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        report = run_tick(
            queue=PostgresRunQueue(app_conn_factory),
            run_store=run_store,
            outbox=OutboxService(app_conn_factory),
            driver=GraphRunDriver(
                build_hitl_graph(checkpointer=saver),
                resume_resolver=lambda rid, scope: None,  # 승인 없음
            ),
            dispatcher=lambda ref: ref,
            scope=scope_a,
            worker_id="tick-rej",
        )
    finally:
        saver.conn.close()
    assert report.completed == ()
    status = pg_admin.execute(
        "SELECT status FROM graph_runs WHERE run_id = %s", (run_id,)
    ).fetchone()["status"]
    assert status == "waiting_approval"  # 주차 유지 — 사람 승인 없이는 진행 0
