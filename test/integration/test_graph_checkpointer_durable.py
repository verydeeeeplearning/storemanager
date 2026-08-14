"""Postgres 영속 LangGraph checkpointer — 크로스-tick durable HITL (PLAN_27 A.11 · PLAN_34 §3.6).

build_graph_checkpointer가 PostgresSaver로 graph-level interrupt를 Postgres에 영속시키는지,
새 인스턴스(+새 커넥션 = 프로세스 재시작 모사)가 thread_id로 적재해 resume하는지 검증한다.
DSN 미설정/미가용이면 InMemorySaver로 degrade(크래시 0). storeos-db 미가용 시 graceful skip.

PLAN_44 Phase 3: 종전에는 `build_hitl_graph`+`GraphRunDriver`(에이전트 층)로 interrupt를
만들었다. 여기서 지키는 불변식은 *체크포인터가 interrupt 상태를 Postgres에 영속시키고 새
인스턴스가 재개할 수 있다*는 것이므로, 그래프는 **최소 로컬 정의**로 대체한다. 어떤 에이전트가
오든 이 속성은 그대로 검증된다.
"""

import os
import uuid
from typing import Any, TypedDict

import pytest
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

pytestmark = pytest.mark.integration

_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
)


class _GateState(TypedDict, total=False):
    steps: list[str]
    approved: bool


def _build_gate_graph(checkpointer: object) -> Any:
    """승인 게이트 하나를 가진 최소 그래프 — 에이전트 층과 무관한 interrupt 발생원."""

    def gate(state: _GateState) -> dict[str, object]:
        decision = interrupt({"kind": "approval"})
        return {"approved": decision == "yes"}

    def done(state: _GateState) -> dict[str, object]:
        return {"steps": [*state.get("steps", []), "done"]}

    graph = StateGraph(_GateState)
    graph.add_node("gate", gate)
    graph.add_node("done", done)
    graph.add_edge(START, "gate")
    graph.add_edge("gate", "done")
    graph.add_edge("done", END)
    return graph.compile(checkpointer=checkpointer)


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
    config = {"configurable": {"thread_id": run_id}}
    try:
        first = _build_gate_graph(saver1).invoke({"steps": []}, config)
        assert "__interrupt__" in first  # gate에서 대기 — 상태는 Postgres에만 있다
        assert "approved" not in first
    finally:
        saver1.conn.close()

    # instance #2(프로세스 재시작 모사): fresh saver + fresh conn, 메모리 공유 0.
    saver2 = build_graph_checkpointer(_DSN, run_setup=True)
    assert isinstance(saver2, PostgresSaver)
    try:
        resumed = _build_gate_graph(saver2).invoke(Command(resume="yes"), config)
        assert resumed["approved"] is True  # Postgres에서 적재해 재개 완료(durable)
        assert resumed["steps"] == ["done"]
    finally:
        saver2.conn.close()


def test_distinct_runs_isolated_in_postgres():
    """서로 다른 run_id는 독립 checkpoint thread — 한 run의 interrupt가 다른 run에 누출 0."""
    if not _pg_available():
        pytest.skip("storeos-db 미가용 — durable checkpointer 테스트 skip")

    saver = build_graph_checkpointer(_DSN, run_setup=True)
    try:
        graph = _build_gate_graph(saver)
        for thread in (f"ckpt-A-{uuid.uuid4()}", f"ckpt-B-{uuid.uuid4()}"):
            result = graph.invoke({"steps": []}, {"configurable": {"thread_id": thread}})
            assert "__interrupt__" in result  # 각 thread가 독립적으로 대기
            assert "approved" not in result  # 다른 thread의 재개가 누출되지 않는다
    finally:
        saver.conn.close()
