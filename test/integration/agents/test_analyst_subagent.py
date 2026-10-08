"""Analyst subagent 배선.

설계서 4장: Analyst는 판정 위임 대상이므로 subagent다(컨텍스트 격리 이득이 크다).
재현율 우선으로 튜닝하고, 후보를 자르는 일은 ReviewGate가 한다.

여기서 고정할 것은 배선이다 — 어떤 툴이 보이고, 어떤 모델을 쓰고,
스키마가 붙었는가. 실제 구조화 출력 품질은 live 테스트에서 본다.
"""

from typing import Any

import pytest
from deepagents import create_deep_agent
from langchain_core.tools import BaseTool, tool
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError
from src.domain.errors import SubagentPolicyError
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.schemas import JUDGMENT_SCHEMA
from src.infrastructure.agents.subagents.analyst import (
    ANALYST_NAME,
    ANALYST_PROMPT,
    build_analyst,
)

from test.support.models import ScriptedChatModel, final_message


@tool
def execute_something(payload: str) -> str:
    """집행 툴. Analyst에게 보이면 안 된다."""
    return payload


def analyst_spec(tools: list[BaseTool] | None = None) -> dict[str, Any]:
    container = build_container(store=InMemoryStore())
    return dict(
        build_analyst(
            model=container.settings.analyst_model,
            tools=tools if tools is not None else container.retrieval_tools,
        )
    )


class TestSubAgentShape:
    def test_has_the_required_subagent_keys(self) -> None:
        spec = analyst_spec()
        assert {"name", "description", "system_prompt"} <= set(spec)

    def test_name_is_stable_because_the_model_calls_it_by_name(self) -> None:
        assert analyst_spec()["name"] == ANALYST_NAME == "analyst"

    def test_carries_its_own_system_prompt_because_it_is_not_inherited(self) -> None:
        # subagent의 system_prompt는 main agent에서 상속되지 않는다.
        assert analyst_spec()["system_prompt"] == ANALYST_PROMPT

    def test_declares_the_judgment_schema(self) -> None:
        assert analyst_spec()["response_format"] == JUDGMENT_SCHEMA


class TestToolExposure:
    def test_tools_are_declared_so_inherited_tools_are_replaced(self) -> None:
        # tools를 명시하면 상속 툴을 전부 대체한다. 명시하지 않으면 집행 툴까지 딸려온다.
        assert "tools" in analyst_spec()

    def test_only_retrieval_tools_are_exposed(self) -> None:
        container = build_container(store=InMemoryStore())
        names = {t.name for t in analyst_spec()["tools"]}
        assert names == {t.name for t in container.retrieval_tools}

    def test_execution_tools_are_not_reachable(self) -> None:
        spec = analyst_spec()
        assert "execute_something" not in {t.name for t in spec["tools"]}

    def test_an_unregistered_tool_is_refused_by_the_builder(self) -> None:
        # 예전에는 실수로 넘긴 도구가 그대로 노출됐다. 이제 등록부에 없는 도구는 효과를 알 수 없어
        # 하위 에이전트에 주지 않는다(PLAN_70 Phase 4 · 4.12, 주 세션 결정 2026-10-08).
        with pytest.raises(SubagentPolicyError, match="등록부"):
            analyst_spec(tools=[execute_something])


class TestModelSlot:
    def test_uses_the_analyst_model_slot(self) -> None:
        container = build_container(store=InMemoryStore())
        assert analyst_spec()["model"] == container.settings.analyst_model

    def test_does_not_use_the_review_model(self) -> None:
        # 설계서 7.1: 근거 대조는 다른 모델이어야 한다. 여기서 같아지면 그 전제가 깨진다.
        container = build_container(store=InMemoryStore())
        assert analyst_spec()["model"] != container.settings.review_model


class TestPromptEncodesRecallFirst:
    def test_prompt_forbids_claims_without_evidence(self) -> None:
        assert "근거" in ANALYST_PROMPT

    def test_prompt_states_that_filtering_is_not_its_job(self) -> None:
        # 재현율 우선. 자르는 일은 ReviewGate가 한다.
        assert "재현율" in ANALYST_PROMPT


def assemble(analyst_model: Any) -> Any:
    container = build_container(store=InMemoryStore())
    return create_deep_agent(
        model=ScriptedChatModel(responses=[final_message()], calls=[]),
        tools=list(container.retrieval_tools),
        system_prompt="test",
        subagents=[build_analyst(model=analyst_model, tools=container.retrieval_tools)],
        backend=container.backend,
        permissions=container.permissions,
        store=container.store,
    )


class TestAgentAssembly:
    def test_main_agent_builds_with_the_analyst_registered(self) -> None:
        agent = assemble(ScriptedChatModel(responses=[final_message()], calls=[]))
        assert agent is not None

    def test_graph_is_compiled(self) -> None:
        agent = assemble(ScriptedChatModel(responses=[final_message()], calls=[]))
        assert agent.get_graph().nodes


class TestModelStringsResolveEagerly:
    """실측: create_deep_agent은 subagent 모델 문자열을 **조립 시점에** resolve한다.

    `ChatDeepSeek`은 생성자에서 `DEEPSEEK_API_KEY`를 요구하므로, 키가 없으면
    첫 호출이 아니라 조립에서 실패한다. 운영 관점에서는 바람직한 fail-fast지만,
    "키 없이 조립만 해보는" 경로는 존재하지 않는다는 뜻이기도 하다.
    """

    def test_missing_credentials_fail_at_assembly_not_at_first_call(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
        with pytest.raises(ValidationError, match="DEEPSEEK_API_KEY"):
            assemble("deepseek:deepseek-chat")

    def test_a_model_instance_bypasses_resolution(self) -> None:
        # 그래서 배선 테스트는 문자열이 아니라 인스턴스를 넘긴다.
        assert assemble(ScriptedChatModel(responses=[final_message()], calls=[])) is not None
