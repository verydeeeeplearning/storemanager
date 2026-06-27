"""Postgres 영속 LangGraph checkpointer — 크로스-tick durable HITL (PLAN_27 A.11 · PLAN_34 §3.6).

build_graph_checkpointer가 PostgresSaver로 graph-level interrupt를 Postgres에 영속시키는지,
새 인스턴스(+새 커넥션 = 프로세스 재시작 모사)가 thread_id로 적재해 resume하는지 검증한다.
DSN 미설정/미가용이면 InMemorySaver로 degrade(크래시 0). storeos-db 미가용 시 graceful skip.
"""

import os
import uuid

import pytest
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_hitl_graph

pytestmark = pytest.mark.integration

_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@localhost:5433/storeos"
)


def _pg_available() -> bool:
    try:
        import psycopg

        with psycopg.connect(_DSN, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


def test_degrades_to_in_memory_without_dsn():
    """dsn 미설정/빈값이면 InMemorySaver로 degrade(DB 불요)."""
    from langgraph.checkpoint.memory import InMemorySaver

    assert isinstance(build_graph_checkpointer(None), InMemorySaver)
    assert isinstance(build_graph_checkpointer(""), InMemorySaver)


def test_degrades_on_unreachable_dsn():
    """연결 불가 DSN이면 예외 대신 InMemorySaver로 degrade(크래시 0)."""
    from langgraph.checkpoint.memory import InMemorySaver

    saver = build_graph_checkpointer("postgresql://x:x@127.0.0.1:1/nope")
    assert isinstance(saver, InMemorySaver)


def test_cross_instance_durable_resume():
    """instance#1이 gate interrupt에서 멈춘 뒤, 새 instance#2가 Postgres에서 적재해 resume."""
    if not _pg_available():
        pytest.skip("storeos-db 미가용 (STOREOS_TEST_ADMIN_DSN) — durable checkpointer skip")
    from langgraph.checkpoint.postgres import PostgresSaver

    run_id = f"ckpt-{uuid.uuid4()}"

    # instance #1: HITL 그래프가 gate에서 interrupt → 상태는 Postgres에만 영속.
    saver1 = build_graph_checkpointer(_DSN, run_setup=True)
    assert isinstance(saver1, PostgresSaver)  # 실제 영속 경로(degrade 아님)
    try:
        driver1 = GraphRunDriver(build_hitl_graph(checkpointer=saver1))
        first = driver1.drive(run_id)
        assert first.done is False  # interrupt에서 대기
        assert first.termination_reason == "waiting_approval"
    finally:
        saver1.conn.close()

    # instance #2(프로세스 재시작 모사): fresh saver + fresh conn, 메모리 공유 0.
    saver2 = build_graph_checkpointer(_DSN, run_setup=True)
    assert isinstance(saver2, PostgresSaver)
    try:
        driver2 = GraphRunDriver(build_hitl_graph(checkpointer=saver2))
        resumed = driver2.drive(run_id, resume="yes")
        assert resumed.done is True  # Postgres에서 적재해 재개 완료(durable)
        assert resumed.termination_reason == "completed"
    finally:
        saver2.conn.close()


def test_distinct_runs_isolated_in_postgres():
    """서로 다른 run_id는 독립 checkpoint thread — 한 run의 interrupt가 다른 run에 누출 0."""
    if not _pg_available():
        pytest.skip("storeos-db 미가용 — durable checkpointer 테스트 skip")

    saver = build_graph_checkpointer(_DSN, run_setup=True)
    try:
        driver = GraphRunDriver(build_hitl_graph(checkpointer=saver))
        assert driver.drive(f"ckpt-A-{uuid.uuid4()}").done is False
        assert driver.drive(f"ckpt-B-{uuid.uuid4()}").done is False  # 독립 대기
    finally:
        saver.conn.close()
