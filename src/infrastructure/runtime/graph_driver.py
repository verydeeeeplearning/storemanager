"""실 LangGraph GraphDriver — StateGraph + checkpointer + interrupt/resume (TRAJECTORY B).

Phase A의 seam driver를 실 LangGraph로 교체한다. `/tick`이 호출하는 콜러블 시그니처
(claimed, scope)→DriveOutcome를 유지하므로 run_tick은 무변경으로 실 그래프를 구동한다.
thread_id=run_id로 체크포인트 격리. state.next가 비면 완료, 남으면 interrupt(사람 대기).

⚠️ 체크포인터는 InMemorySaver(프로세스 내). 크로스-tick durable HITL은 langgraph PostgresSaver
(session-mode 연결, PLAN_34 §3.6)로 교체하는 후속 작업이다 — 본 모듈은 그래프 구동 통합을 확립한다.
시크릿/외부 의존은 composition root에서만(여기 import는 infra 한정, domain/application 무참조).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from src.infrastructure.runtime.tick import DriveOutcome


class OodaState(TypedDict):
    """capability 운영 루프 상태(최소) — Sense→Decide→Act 단계 기록."""

    steps: list[str]
    approved: bool


def _sense(state: OodaState) -> dict[str, Any]:
    return {"steps": [*state["steps"], "sense"]}


def _decide(state: OodaState) -> dict[str, Any]:
    return {"steps": [*state["steps"], "decide"]}


def _act(state: OodaState) -> dict[str, Any]:
    return {"steps": [*state["steps"], "act"]}


def build_ooda_graph(*, checkpointer: Any | None = None) -> Any:
    """완결형 capability 루프 그래프(Sense→Decide→Act) — 자동 실행(HITL 없음)."""
    graph = StateGraph(OodaState)
    graph.add_node("sense", _sense)
    graph.add_node("decide", _decide)
    graph.add_node("act", _act)
    graph.add_edge(START, "sense")
    graph.add_edge("sense", "decide")
    graph.add_edge("decide", "act")
    graph.add_edge("act", END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


def _gate(state: OodaState) -> dict[str, Any]:
    answer = interrupt({"ask": "approve?"})  # 사람 승인 대기(HITL)
    return {"approved": answer == "yes", "steps": [*state["steps"], "gate"]}


def build_hitl_graph(*, checkpointer: Any | None = None) -> Any:
    """HITL 그래프(Sense→승인 게이트→Act) — interrupt에서 멈추고 Command(resume)로 재개."""
    graph = StateGraph(OodaState)
    graph.add_node("sense", _sense)
    graph.add_node("gate", _gate)
    graph.add_node("act", _act)
    graph.add_edge(START, "sense")
    graph.add_edge("sense", "gate")
    graph.add_edge("gate", "act")
    graph.add_edge("act", END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


class GraphRunDriver:
    """compiled StateGraph를 /tick driver 시그니처로 감싼다 — (claimed, scope)→DriveOutcome.

    크로스-tick durable HITL: interrupt에서 멈춘 run은 다음 tick(혹은 새 프로세스)이 재claim한다.
    재구동 시 `resume_resolver(run_id, scope)`로 승인 결정을 조회 — 결정이 있으면 Command(resume),
    없으면(아직 미승인) 그래프를 다시 invoke하지 않고 대기 유지(durable interrupt 보존). 결정 소스는
    composition root에서 주입한다(승인 테이블 reader 등) — 본 클래스는 그 seam만 제공한다.
    """

    def __init__(
        self,
        graph: Any,
        *,
        initial_state: dict[str, Any] | None = None,
        resume_resolver: Callable[[str, Any], Any] | None = None,
    ) -> None:
        self._graph = graph
        self._initial = initial_state or {"steps": [], "approved": False}
        self._resume_resolver = resume_resolver

    def __call__(self, claimed: Any, scope: Any) -> DriveOutcome:
        resume = self._resume_resolver(claimed.run_id, scope) if self._resume_resolver else None
        return self.drive(
            claimed.run_id, resume=resume, tenant_id=getattr(scope, "tenant_id", None)
        )

    @staticmethod
    def _thread_id(run_id: str, tenant_id: str | None) -> str:
        """checkpoint thread 키 — 테넌트 제공 시 '{tenant_id}:{run_id}'로 격리(PLAN_34 A.5·D34-8).

        scope 없으면 run_id 그대로(하위호환). 동일 run_id라도 테넌트가 다르면 독립 thread.
        """
        return f"{tenant_id}:{run_id}" if tenant_id else run_id

    def drive(
        self, run_id: str, *, resume: Any | None = None, tenant_id: str | None = None
    ) -> DriveOutcome:
        """run을 다음 interrupt 또는 완료까지 구동(상태 인지).

        이미 interrupt 대기 중인 thread를 결정 없이 재구동하지 않는다(중복 invoke 방지) — 신규 run은
        초기 입력, interrupt+결정은 Command(resume)로 재개한다. state.next가 남으면 interrupt 유지.
        """
        config = {"configurable": {"thread_id": self._thread_id(run_id, tenant_id)}}
        interrupted = bool(self._graph.get_state(config).next)
        if interrupted and resume is None:
            return DriveOutcome(  # 미승인 — durable interrupt 보존, 진행 0
                done=False,
                event_name="graph.waiting",
                termination_reason="waiting_approval",
            )
        payload: Any = Command(resume=resume) if interrupted else dict(self._initial)
        self._graph.invoke(payload, config)
        if self._graph.get_state(config).next:  # interrupt에서 멈춤 — 사람 승인 대기
            return DriveOutcome(
                done=False,
                event_name="graph.interrupted",
                termination_reason="waiting_approval",
            )
        return DriveOutcome(done=True, event_name="graph.completed", termination_reason="completed")
