"""운영 조립에는 general-purpose 하위 에이전트가 없다. PLAN_70 Phase 4 (4.2, 4.7).

## 결함

`create_deep_agent` 는 하위 에이전트를 하나도 넘기지 않아도 general-purpose(GP) 하위
에이전트를 자동으로 붙인다. GP 는 부모 도구를 전부 받고, 부모 `middleware=` 에 넣은
TenantScope·ReviewGate·HITL 은 받지 않는다(설치본 `deepagents==0.7.5` 실측). 그래서
patrol 의 `emit_signal` 과 concierge 의 `agent_execute` 를 모델이 매장 ID 를 바꿔 넣거나
사람 승인 없이 부를 수 있었다.

## 이 파일이 재는 것

- 운영 조립(`build_patrol_agent`, `build_concierge_agent`, 운영 진입점
  `parts._default_agent_graph`)에서 `task` 도구가 허용하는 하위 에이전트에 GP 가 없다.
- 하네스 프로필 키가 어긋난 모델에서 GP 가 살아남으면 조립이 **실패한다**(fail-closed).
- 프레임워크 내장 `execute` 도구는 모델에게 보이지 않는다.
- 위 읽기 도구가 눈먼 채 초록이 되지 않도록, GP 가 실제로 보이는 양성 대조군을 둔다.

⚠️ 하네스 프로필 레지스트리는 프로세스 전역이다. 대조군은 운영 조립이 등록하는 모델
클래스와 다른 전용 클래스(`ControlModel`)를 쓴다.
"""

from __future__ import annotations

from typing import Any

import pytest
from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from src.domain.errors import SubagentPolicyError
from src.infrastructure.agents.apps import (
    build_concierge_agent,
    build_patrol_agent,
    inherited_subagent_middleware,
)
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory
from src.infrastructure.agents.subagents.analyst import build_analyst

from test.builders import make_run_context
from test.support.agent_graph_probe import (
    GENERAL_PURPOSE,
    ControlModel,
    ShellStateBackend,
    ToolRecordingModel,
    bare_deep_agent,
    final_reply_model,
    graph_tool_names,
    model_visible_tool_names,
    subagent_names,
    with_shell_backend,
)
from test.support.models import ScriptedChatModel

pytestmark = pytest.mark.security


class _Executor:
    def execute(self, store_id: Any, action: str, detail: str) -> str:
        return f"실행됨: {action}"


def _container() -> Any:
    return build_container(store=InMemoryStore())


def _analyst(container: Any, model: Any) -> Any:
    """부모 가드를 싣는 analyst. 싣지 않은 spec 은 조립이 거부한다(PLAN_70 4.12)."""
    return build_analyst(
        model=model,
        tools=list(container.retrieval_tools),
        middleware=inherited_subagent_middleware(container),
    )


def _gateway_bound_model() -> Any:
    """운영 모델 클래스. 조립만 확인하므로 게이트웨이는 호출되지 않는다."""
    factory = GatewayBoundModelFactory(ctx=make_run_context(), gateway=object())
    return factory("deepseek-chat")


# ---------------------------------------------------------------------------
# 양성 대조군: 읽는 도구가 GP 를 실제로 볼 수 있는가
# ---------------------------------------------------------------------------


def test_probe_sees_general_purpose_on_a_bare_deep_agent() -> None:
    """프레임워크 기본 조립에서는 GP 가 보인다. 이 시험이 빨개지면 아래 초록은 믿을 수 없다."""
    graph = bare_deep_agent(final_reply_model(ControlModel))

    assert subagent_names(graph) == {GENERAL_PURPOSE}


def test_probe_reads_a_named_subagent_next_to_general_purpose() -> None:
    """대조군: 이름 있는 하위 에이전트와 GP 가 함께 있으면 둘 다 읽힌다."""
    named: Any = {
        "name": "scout",
        "description": "대조군 하위 에이전트",
        "system_prompt": "조사한다",
        "tools": [],
    }
    graph = create_deep_agent(model=final_reply_model(ControlModel), subagents=[named])

    assert subagent_names(graph) == {GENERAL_PURPOSE, "scout"}


def test_probe_sees_the_builtin_execute_tool_when_the_backend_can_run_commands() -> None:
    """대조군: 백엔드가 명령 실행을 지원하면 내장 `execute` 가 모델에게 보인다."""

    class _RecordingControl(ToolRecordingModel):
        """운영 조립 시험이 등록하는 모델 클래스와 겹치지 않는 대조군 전용 클래스."""

    model = _RecordingControl(responses=[AIMessage(content="확인")])
    graph = create_deep_agent(
        model=model, backend=CompositeBackend(default=ShellStateBackend(), routes={})
    )

    assert "execute" in model_visible_tool_names(graph, model)


# ---------------------------------------------------------------------------
# 운영 조립에는 GP 가 없다
# ---------------------------------------------------------------------------


def test_patrol_has_no_general_purpose() -> None:
    graph = build_patrol_agent(_container(), model=final_reply_model())

    assert subagent_names(graph) == frozenset()
    assert "task" not in graph_tool_names(graph)


def test_patrol_with_analyst_has_only_analyst() -> None:
    container = _container()
    model = final_reply_model()

    graph = build_patrol_agent(container, model=model, subagents=[_analyst(container, model)])

    assert subagent_names(graph) == {"analyst"}


def test_concierge_has_no_general_purpose() -> None:
    graph = build_concierge_agent(
        _container(),
        model=final_reply_model(),
        executor=_Executor(),
        checkpointer=InMemorySaver(),
    )

    assert subagent_names(graph) == frozenset()


def test_concierge_with_analyst_has_only_analyst() -> None:
    container = _container()
    model = final_reply_model()

    graph = build_concierge_agent(
        container,
        model=model,
        executor=_Executor(),
        checkpointer=InMemorySaver(),
        subagents=[_analyst(container, model)],
    )

    assert subagent_names(graph) == {"analyst"}


def test_the_real_gateway_model_class_has_no_general_purpose() -> None:
    """운영 모델 클래스(`GatewayBoundModel`)로도 같다.

    프로필 키를 시험용 모델에서만 맞게 계산하면, 시험은 초록이고 운영에서 GP 가 남는다.
    """
    container = _container()

    patrol = build_patrol_agent(container, model=_gateway_bound_model())
    concierge = build_concierge_agent(
        container,
        model=_gateway_bound_model(),
        executor=_Executor(),
        checkpointer=InMemorySaver(),
    )

    assert subagent_names(patrol) == frozenset()
    assert subagent_names(concierge) == frozenset()


@pytest.mark.parametrize("tavily_key", ["", "tvly-test-key"])
@pytest.mark.parametrize("with_executor", [False, True])
def test_the_production_entry_point_has_no_general_purpose(
    monkeypatch: pytest.MonkeyPatch, tavily_key: str, with_executor: bool
) -> None:
    """운영 유일 진입점 `parts._default_agent_graph` 가 운영 하위 에이전트 목록으로 조립한다.

    Tavily 키가 있으면 searcher 가 붙는다. 어느 쪽이든 GP 는 없어야 한다.
    """
    from src.infrastructure.composition import parts
    from src.infrastructure.composition.runtime import build_agent_subagents

    monkeypatch.setenv("TAVILY_API_KEY", tavily_key)
    container = _container()
    model = _gateway_bound_model()
    subagents = build_agent_subagents(
        ctx=make_run_context(), scope=None, container=container, model=model, tracer=None
    )

    graph = parts._default_agent_graph(
        container=container,
        model=model,
        checkpointer=InMemorySaver(),
        subagents=subagents,
        executor=_Executor() if with_executor else None,
    )

    expected = {"analyst", "searcher"} if tavily_key else {"analyst"}
    assert subagent_names(graph) == expected


# ---------------------------------------------------------------------------
# 프레임워크 내장 execute 도구
#
# 지금 운영 백엔드는 명령 실행을 지원하지 않아 deepagents 가 `execute` 를 스스로 숨긴다.
# 그 숨김은 백엔드 종류에 기대고 있으므로, 백엔드가 바뀌어도 숨겨지는지를 명령 실행을
# 지원하는 시험용 백엔드로 잰다.
# ---------------------------------------------------------------------------


def _visible_names_of_patrol() -> frozenset[str]:
    class _PatrolRecorder(ToolRecordingModel):
        pass

    model = _PatrolRecorder(responses=[AIMessage(content="확인")])
    graph = build_patrol_agent(with_shell_backend(_container()), model=model)
    return model_visible_tool_names(graph, model)


def _visible_names_of_concierge() -> frozenset[str]:
    class _ConciergeRecorder(ToolRecordingModel):
        pass

    model = _ConciergeRecorder(responses=[AIMessage(content="확인")])
    graph = build_concierge_agent(
        with_shell_backend(_container()),
        model=model,
        executor=_Executor(),
        checkpointer=InMemorySaver(),
    )
    return model_visible_tool_names(graph, model)


def test_the_builtin_execute_tool_is_hidden_from_the_patrol_model() -> None:
    assert "execute" not in _visible_names_of_patrol()


def test_the_builtin_execute_tool_is_hidden_from_the_concierge_model_but_agent_execute_stays() -> (
    None
):
    """내장 `execute` 는 숨기고, 사람 승인 경계를 지는 `agent_execute` 는 그대로 둔다."""
    visible = _visible_names_of_concierge()

    assert "execute" not in visible
    assert "agent_execute" in visible


# ---------------------------------------------------------------------------
# 조립 시점 fail-closed 와 멱등
# ---------------------------------------------------------------------------


def test_disabling_is_idempotent_for_the_same_model_class(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """같은 모델 클래스로 여러 번 조립해도 목록이 같고, 레지스트리 등록은 한 번이다."""
    from deepagents import register_harness_profile
    from src.infrastructure.agents import deep_agent_assembly

    registrations: list[str] = []

    def spy(key: str, profile: Any) -> None:
        registrations.append(key)
        register_harness_profile(key, profile)

    monkeypatch.setattr(deep_agent_assembly, "register_harness_profile", spy)

    class _IdempotentProbeModel(ScriptedChatModel):
        pass

    container = _container()
    first = build_patrol_agent(
        container, model=_IdempotentProbeModel(responses=[AIMessage(content="a")])
    )
    second = build_patrol_agent(
        container, model=_IdempotentProbeModel(responses=[AIMessage(content="b")])
    )

    assert subagent_names(first) == subagent_names(second) == frozenset()
    assert len(registrations) == 1


def test_assembly_fails_closed_when_general_purpose_survives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """프로필 등록이 듣지 않은 상태에서 GP 가 남으면 조립이 실패한다.

    키 계산이 틀려도 조용히 GP 가 살아남지 않는다는 증명이다.
    """
    from src.infrastructure.agents import deep_agent_assembly

    monkeypatch.setattr(deep_agent_assembly, "register_harness_profile", lambda key, profile: None)

    class _UnregisteredProbeModel(ScriptedChatModel):
        pass

    with pytest.raises(SubagentPolicyError, match=GENERAL_PURPOSE):
        build_patrol_agent(
            _container(), model=_UnregisteredProbeModel(responses=[AIMessage(content="x")])
        )
