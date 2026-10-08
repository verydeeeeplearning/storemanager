"""실행 확인 middleware 는 모델 호출 전과 도구 호출 전에 run 이 아직 구동 가능한지 본다.

PLAN_70 Phase 4 (4.4, 4.9) · 설계 §4.5 2번, §4.11 5번

## 결함

중지 요청(`graph_runs.stop_requested_at`)은 `graph.invoke` 가 끝난 뒤에야 `run_tick` 이
소비한다. 그래프 안에는 중지를 읽는 곳이 없어서, 모델 호출이 상한(400회)까지 이어지는 동안
중지가 무시되고, 중지 뒤에도 도구가 실행될 수 있다. run 버전도 driver 시작에서 한 번만 본다.

## 이 파일이 재는 것 (PG 없음)

1. 도구가 실행되는 동안 중지가 들어오면 **다음 모델 호출이 일어나지 않는다**.
2. 같은 대본에서 중지가 없으면 정상 종료한다(무조건 던지는 구현을 걸러 내는 대조군).
3. 모델이 도구 호출을 낸 뒤 중지가 들어오면 **그 도구가 실행되지 않는다**.
4. run 버전 불일치(`VersionUnavailable`)는 도구 오류 메시지로 바뀌지 않고 그대로 올라온다.
5. 비동기 실행 경로(`ainvoke`)에서도 같다.
6. 컨테이너가 이 middleware 를 `TenantScope` 바로 뒤, `ReviewGate` 와 커널 middleware 보다
   바깥에 둔다. 안쪽에 두면 커널 도구 호출은 `handler` 를 부르지 않고 직접 답하므로 가드에
   도달하지 않는다.

PG 로 실제 중지 요청을 읽는 확인은 `test/integration/test_agent_stop_mid_graph_pg.py` 가 한다.
"""

from __future__ import annotations

from typing import Any

import pytest
from deepagents import create_deep_agent
from langchain_core.tools import tool
from langgraph.store.memory import InMemoryStore
from src.domain.errors import RunStopRequested
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.agents.apps import online_middleware
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware

from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = pytest.mark.security


class _Switch:
    """시험이 켜고 끄는 '중지 요청이 들어왔는가' 스위치. 확인 함수가 이것을 본다."""

    def __init__(self, error: Exception | None = None) -> None:
        self.on = False
        self.checks = 0
        self._error = error or RunStopRequested("run has a durable stop request")

    def assert_runnable(self) -> None:
        self.checks += 1
        if self.on:
            raise self._error


def _agent(switch: _Switch, model: Any, tool_body: Any) -> Any:
    @tool
    def echo() -> str:
        """시험용 도구."""
        return tool_body()

    return create_deep_agent(
        model=model,
        tools=[echo],
        middleware=[RunAuthorityMiddleware(assert_runnable=switch.assert_runnable)],
    )


def _script() -> list[Any]:
    return [tool_call_message("echo", {}), final_message("끝")]


def _input() -> dict[str, Any]:
    return {"messages": [{"role": "user", "content": "점검"}]}


def test_a_stop_requested_during_a_tool_call_blocks_the_next_model_call() -> None:
    switch = _Switch()
    model = ScriptedChatModel(responses=_script(), calls=[])

    def body() -> str:
        switch.on = True  # 첫 단계가 도는 중에 중지 요청이 들어왔다
        return "ok"

    with pytest.raises(RunStopRequested):
        _agent(switch, model, body).invoke(_input())

    assert len(model.calls) == 1, "중지 요청 뒤에 모델이 다시 호출됐다"


def test_without_a_stop_request_the_same_script_completes() -> None:
    """대조군: 중지가 없으면 모델이 두 번 불리고 끝난다. 무조건 던지는 구현이면 여기서 빨개진다."""
    switch = _Switch()
    model = ScriptedChatModel(responses=_script(), calls=[])

    result = _agent(switch, model, lambda: "ok").invoke(_input())

    assert len(model.calls) == 2
    assert result["messages"][-1].text == "끝"
    assert switch.checks >= 3  # 모델 호출 전 2번 + 도구 호출 전 1번 이상


def test_a_stop_requested_before_a_tool_call_blocks_the_tool() -> None:
    switch = _Switch()
    executed: list[str] = []

    class _StopsAfterFirstResponse(ScriptedChatModel):
        def _generate(self, *args: Any, **kwargs: Any) -> Any:
            result = super()._generate(*args, **kwargs)
            switch.on = True  # 모델이 도구 호출을 낸 직후, 도구가 실행되기 전에 중지가 들어왔다
            return result

    model = _StopsAfterFirstResponse(responses=_script(), calls=[])

    def body() -> str:
        executed.append("echo")
        return "ok"

    with pytest.raises(RunStopRequested):
        _agent(switch, model, body).invoke(_input())

    assert executed == [], "중지 요청 뒤에 도구가 실행됐다"


def test_a_changed_run_version_surfaces_as_version_unavailable_not_as_a_tool_error() -> None:
    """도구 실행 중 오류는 보통 ToolMessage 로 모델에게 돌아간다. 권한 상실은 그러면 안 된다."""
    switch = _Switch(error=VersionUnavailable("stale run claim: expected version 1, found 2"))
    model = ScriptedChatModel(responses=_script(), calls=[])

    def body() -> str:
        switch.on = True
        return "ok"

    with pytest.raises(VersionUnavailable):
        _agent(switch, model, body).invoke(_input())

    assert len(model.calls) == 1


async def test_the_async_path_blocks_the_next_model_call_too() -> None:
    switch = _Switch()
    model = ScriptedChatModel(responses=_script(), calls=[])

    def body() -> str:
        switch.on = True
        return "ok"

    with pytest.raises(RunStopRequested):
        await _agent(switch, model, body).ainvoke(_input())

    assert len(model.calls) == 1


# ---------------------------------------------------------------------------
# 6. 컨테이너가 정하는 순서
# ---------------------------------------------------------------------------


def _names(container: Any) -> list[str]:
    return [type(item).__name__ for item in online_middleware(container, max_model_calls=10)]


def _guard() -> RunAuthorityMiddleware:
    return RunAuthorityMiddleware(assert_runnable=lambda: None)


def test_the_guard_sits_right_after_tenant_scope_and_outside_the_review_gate() -> None:
    container = build_container(store=InMemoryStore(), run_guard=_guard())

    assert _names(container) == [
        "TenantScopeMiddleware",
        "RunAuthorityMiddleware",
        "ReviewGate",
        "ModelCallBudget",
        "IdentityOutputGuard",
    ]


def test_without_a_guard_the_order_is_unchanged() -> None:
    """가드는 선택 필드다. 주지 않은 컨테이너의 순서는 그대로다."""
    container = build_container(store=InMemoryStore())

    assert _names(container) == [
        "TenantScopeMiddleware",
        "ReviewGate",
        "ModelCallBudget",
        "IdentityOutputGuard",
    ]


def test_the_guard_stays_outside_the_kernel_tool_middleware() -> None:
    """커널 middleware 는 handler 를 부르지 않고 직접 답한다. 가드가 그보다 안쪽이면 닿지 못한다."""
    from src.infrastructure.agents.middleware.kernel_tools import KernelToolMiddleware

    container = build_container(store=InMemoryStore(), run_guard=_guard())
    kernel = object.__new__(KernelToolMiddleware)
    container = _with_kernel(container, kernel)

    names = _names(container)

    assert names.index("RunAuthorityMiddleware") < names.index("KernelToolMiddleware")
    assert names.index("TenantScopeMiddleware") < names.index("RunAuthorityMiddleware")
    assert names.index("RunAuthorityMiddleware") < names.index("ReviewGate")


def _with_kernel(container: Any, kernel: Any) -> Any:
    import dataclasses

    return dataclasses.replace(container, kernel_middleware=kernel)
