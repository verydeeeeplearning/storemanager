"""outbox 동시성 characterization — UNIQUE dedup + SKIP LOCKED 정확히-1회 dispatch (PLAN_38 9C).

timing-독립 불변식: (1) 동일 idempotency_key를 동시 enqueue해도 1행만(UNIQUE), (2) 동시 dispatch도
각 job은 정확히 1회만 발송(FOR UPDATE SKIP LOCKED → disjoint). PG 미가용 시 graceful skip.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock

import pytest
from src.infrastructure.outbox.worker import OutboxService

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


def test_concurrent_enqueue_same_key_dedups(_seed, pg_admin, app_conn_factory, scope_a):
    outbox = OutboxService(app_conn_factory)
    workers = 8
    barrier = Barrier(workers)

    def _enq(_i):
        barrier.wait()
        return outbox.enqueue(
            idempotency_key="dup-key", job_type="notify", payload_ref="ref", scope=scope_a
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        refs = list(pool.map(_enq, range(workers)))

    assert sum(r is not None for r in refs) == 1  # 정확히 1개만 INSERT, 나머지 None(중복)
    cnt = pg_admin.execute(
        "SELECT count(*) AS c FROM outbox WHERE idempotency_key = 'dup-key'"
    ).fetchone()["c"]
    assert cnt == 1


def test_concurrent_dispatch_each_job_exactly_once(_seed, pg_admin, app_conn_factory, scope_a):
    outbox = OutboxService(app_conn_factory)
    n_jobs = 20
    for i in range(n_jobs):
        outbox.enqueue(
            idempotency_key=f"job-{i}", job_type="notify", payload_ref=f"ref-{i}", scope=scope_a
        )

    seen: list[str] = []
    lock = Lock()
    workers = 6
    barrier = Barrier(workers)

    def _dispatch(_i) -> int:
        def dispatcher(ref: str) -> str:
            with lock:
                seen.append(ref)
            return f"resp:{ref}"

        barrier.wait()
        return outbox.dispatch(scope_a, dispatcher)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        totals = list(pool.map(_dispatch, range(workers)))

    assert sum(totals) == n_jobs  # 총 dispatch == job 수(누락 0)
    assert len(seen) == n_jobs  # dispatcher 호출 == job 수(중복 0)
    assert len(set(seen)) == n_jobs  # 각 payload_ref 정확히 1회
