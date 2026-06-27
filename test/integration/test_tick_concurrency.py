"""tick/checkpointer 동시성 characterization (PLAN_38 9C dyn-concurrency).

PostgresSaver는 단일 psycopg conn을 소유한다 — 동시 사용은 thread-safe하지 않다. 운영은
worker별 conn 분리(pool/직결)로 격리한다(PLAN_34 §3.6 잔여). 여기서는 그 위험을 documenting하고
(#2, xfail strict=False), conn-per-worker 격리 패턴이 안전함(#3)을 단언한다. PG 미가용 시 skip.
"""

import os
import uuid
from threading import Barrier, Thread

import pytest
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_ooda_graph

pytestmark = pytest.mark.integration

_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@localhost:5433/storeos"
)


def _require_durable_saver():
    """durable PostgresSaver 1개 조립(테이블 setup 포함). 미가용 시 skip."""
    saver = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    if saver.__class__.__name__ != "PostgresSaver":
        try:
            saver.conn.close()  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass
        pytest.skip("durable PostgresSaver 미가용 — tick 동시성 테스트 skip")
    return saver


def test_per_connection_isolated_ticks_are_safe():
    # #3: 각 tick이 자기 saver/conn(운영 권장) → disjoint run 동시 구동 안전(완료).
    _require_durable_saver().conn.close()  # 테이블 setup 1회 + 가용성 게이트
    barrier = Barrier(2)
    results: list[bool] = []

    def _tick(run_id: str) -> None:
        saver = build_graph_checkpointer(_ADMIN_DSN, run_setup=False)
        try:
            barrier.wait()
            out = GraphRunDriver(build_ooda_graph(checkpointer=saver)).drive(run_id, tenant_id="t")
            results.append(out.done)
        finally:
            saver.conn.close()

    threads = [Thread(target=_tick, args=(str(uuid.uuid4()),)) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == [True, True]  # 격리된 conn → 둘 다 완료


@pytest.mark.xfail(
    strict=False,
    reason="shared single PostgresSaver conn은 thread-safe 아님(psycopg 단일 conn 동시 op 미지원) "
    "— 운영 conn-per-worker 분리는 PLAN_34 §3.6 잔여",
)
def test_shared_postgressaver_conn_concurrent_is_unsafe():
    # #2 documenting: 단일 saver(conn 1개)를 2 스레드가 동시 사용 → psycopg "another operation in
    # progress" 등. 위험이 발현되면 errors!=[] → xfail(예상). 타이밍상 비발현 시 xpass(허용).
    saver = _require_durable_saver()
    errors: list[Exception] = []
    barrier = Barrier(2)

    def _drive(run_id: str) -> None:
        try:
            barrier.wait()
            GraphRunDriver(build_ooda_graph(checkpointer=saver)).drive(run_id, tenant_id="t")
        except Exception as exc:  # noqa: BLE001 — documenting 위험 포착
            errors.append(exc)

    threads = [Thread(target=_drive, args=(str(uuid.uuid4()),)) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    saver.conn.close()
    assert not errors  # shared conn이 안전하면 통과 — 아니면 xfail(위험 documenting)
