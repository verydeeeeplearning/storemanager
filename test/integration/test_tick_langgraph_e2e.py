"""실 LangGraph + /tick + 실 PG end-to-end (PLAN_27 T6 · TRAJECTORY B2).

run_tick이 seam이 아닌 **실 LangGraph GraphRunDriver**로 run을 구동하고, 실 PostgresRunQueue·
RunStateStore에 완료/경계가 durable됨을 검증한다. DB 미가용 시 graceful skip.
"""

import uuid

import pytest
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_ooda_graph
from src.infrastructure.runtime.tick import run_tick

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


def test_tick_drives_real_langgraph_to_completion(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) "
        "VALUES (%s, %s, 0, 'created')",
        (run_id, DB_TENANT_A),
    )
    queue = PostgresRunQueue(app_conn_factory)
    run_store = PostgresRunStateStore(app_conn_factory)
    outbox = OutboxService(app_conn_factory)
    driver = GraphRunDriver(build_ooda_graph())  # 실 LangGraph 그래프

    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=driver,
        dispatcher=lambda ref: ref,
        scope=scope_a,
        worker_id="tick-lg",
    )
    assert report.completed == (run_id,)  # 실 그래프가 run을 완료
    assert "graph.completed" in run_store.checkpoints(run_id, scope_a)  # 경계 durable
    # 완료된 run은 재claim 0(만료시켜도).
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at = now() - interval '1 min' WHERE run_id = %s",
        (run_id,),
    )
    assert queue.claim_due("tick-b", scope_a) == ()
