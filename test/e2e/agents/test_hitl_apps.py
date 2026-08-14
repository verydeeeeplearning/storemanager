"""HITL 스위트 + patrol/concierge — 사람 승인 경계.

설계서 7B: 집행(execute)은 사람 승인을 거친다(승인/편집/거부). 무인 배치(patrol)에는
집행 툴이 없다 — 승인할 사람이 없는 곳의 인터럽트는 정지일 뿐이다. emit_signal은 HITL
대상이 아니다(ReviewGate가 이미 게이트) — 이중 게이트를 만들지 않는다.

여기서는 `ScriptedChatModel`로 루프를 고정하고 인터럽트/재개(Command)를 결정론적으로 본다.
"""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.apps import (
    EXECUTE_INTERRUPT_CONFIG,
    build_concierge_agent,
    build_patrol_agent,
    concierge_tools,
    patrol_tools,
)
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.agents.tools.signal import EMIT_SIGNAL_TOOL

from test.support.models import ScriptedChatModel, final_message, tool_call_message

STORE_A = StoreId("store-001")
EXECUTE_ARGS = {"action": "게시", "detail": "영업시간 안내문 게시"}


class RecordingExecutor:
    def __init__(self) -> None:
        self.calls: list[tuple[StoreId, str, str]] = []

    def execute(self, store_id: StoreId, action: str, detail: str) -> str:
        self.calls.append((store_id, action, detail))
        return f"실행됨: {action}"


def _concierge(executor: RecordingExecutor) -> Any:
    return build_concierge_agent(
        build_container(store=InMemoryStore()),
        model=ScriptedChatModel(
            responses=[tool_call_message(EXECUTE_TOOL, EXECUTE_ARGS), final_message("완료")],
            calls=[],
        ),
        executor=executor,
        checkpointer=MemorySaver(),
    )


def _config() -> dict[str, Any]:
    return {"configurable": {"thread_id": "case-0001"}}


def _start(agent: Any) -> dict[str, Any]:
    result: dict[str, Any] = agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        config=_config(),
        context=StoreOsContext(store_id=STORE_A),
    )
    return result


def _resume(agent: Any, decision: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = agent.invoke(
        Command(resume={"decisions": [decision]}),
        config=_config(),
        context=StoreOsContext(store_id=STORE_A),
    )
    return result


class TestExecuteRequiresApproval:
    def test_execute_interrupts_before_running(self) -> None:
        executor = RecordingExecutor()
        result = _start(_concierge(executor))
        assert "__interrupt__" in result
        assert executor.calls == []  # 승인 전에는 실행되지 않는다

    def test_approve_runs_the_execution(self) -> None:
        executor = RecordingExecutor()
        agent = _concierge(executor)
        _start(agent)
        _resume(agent, {"type": "approve"})
        assert len(executor.calls) == 1
        assert executor.calls[0][1:] == ("게시", "영업시간 안내문 게시")

    def test_edit_applies_corrected_args(self) -> None:
        executor = RecordingExecutor()
        agent = _concierge(executor)
        _start(agent)
        _resume(
            agent,
            {
                "type": "edit",
                "edited_action": {
                    "name": EXECUTE_TOOL,
                    "args": {"action": "게시", "detail": "교정된 안내문", "store_id": "store-001"},
                },
            },
        )
        assert executor.calls[0][2] == "교정된 안내문"

    def test_reject_blocks_the_execution(self) -> None:
        executor = RecordingExecutor()
        agent = _concierge(executor)
        _start(agent)
        _resume(agent, {"type": "reject", "feedback": "권한 없음"})
        assert executor.calls == []


class TestPatrolHasNoExecution:
    def test_patrol_tools_exclude_execute(self) -> None:
        container = build_container(store=InMemoryStore())
        names = {t.name for t in patrol_tools(container)}
        assert EXECUTE_TOOL not in names

    def test_concierge_tools_include_execute(self) -> None:
        container = build_container(store=InMemoryStore())
        names = {t.name for t in concierge_tools(container, RecordingExecutor())}
        assert EXECUTE_TOOL in names

    def test_patrol_builds_a_runnable_agent(self) -> None:
        container = build_container(store=InMemoryStore())
        agent = build_patrol_agent(
            container, model=ScriptedChatModel(responses=[final_message()], calls=[])
        )
        assert hasattr(agent, "invoke")


class TestNoDoubleGate:
    def test_emit_signal_is_not_a_hitl_target(self) -> None:
        # emit_signal은 ReviewGate가 게이트한다. HITL에도 넣으면 이중 게이트다.
        assert EMIT_SIGNAL_TOOL not in EXECUTE_INTERRUPT_CONFIG

    def test_execute_is_the_hitl_target(self) -> None:
        assert EXECUTE_TOOL in EXECUTE_INTERRUPT_CONFIG
