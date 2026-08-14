"""Guardrail 스위트 — 모델 경계의 입력·출력 검증.

설계서 §7: 반드시 일어나야 하는 것은 미들웨어에 둔다. 여기서는 두 훅을 확인한다 —
`after_model`이 산출물에서 식별정보(사업자번호)를 가리고, `before_model`이 모델 호출
폭주를 하드 상한으로 끊는다.
"""

from __future__ import annotations

from typing import Any

import pytest
from deepagents import create_deep_agent
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import tool
from src.domain.agents.errors import GuardrailError
from src.infrastructure.agents.middleware.guardrails import (
    IdentityOutputGuard,
    ModelCallBudget,
)

from test.support.models import ScriptedChatModel, final_message, tool_call_message


@tool
def echo(text: str) -> str:
    """되돌려준다(대역)."""
    return text


def last_ai_text(result: dict[str, Any]) -> str:
    ai = [m for m in result["messages"] if isinstance(m, AIMessage)]
    return str(ai[-1].content)


class TestIdentityOutputGuard:
    def test_business_number_is_redacted_from_output(self) -> None:
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[final_message("사업자번호 123-45-67890 확인 바랍니다")], calls=[]
            ),
            tools=[echo],
            system_prompt="test",
            middleware=[IdentityOutputGuard()],
        )
        result = agent.invoke({"messages": [{"role": "user", "content": "go"}]})
        text = last_ai_text(result)
        assert "123-45-67890" not in text
        assert "███" in text

    def test_clean_output_is_left_unchanged(self) -> None:
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[final_message("영업시간 게시 안내입니다")], calls=[]
            ),
            tools=[echo],
            system_prompt="test",
            middleware=[IdentityOutputGuard()],
        )
        result = agent.invoke({"messages": [{"role": "user", "content": "go"}]})
        assert last_ai_text(result) == "영업시간 게시 안내입니다"


class TestOutputGuardEdgeStates:
    """루프에선 마지막이 항상 AI 메시지지만, 방어 분기가 안전히 no-op인지 직접 확인."""

    def test_empty_messages_is_noop(self) -> None:
        assert IdentityOutputGuard().after_model({"messages": []}, None) is None

    def test_non_ai_last_message_is_noop(self) -> None:
        state = {"messages": [HumanMessage(content="사업자 123-45-67890")]}
        assert IdentityOutputGuard().after_model(state, None) is None


class TestModelCallBudget:
    def test_exceeding_the_budget_raises(self) -> None:
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[tool_call_message("echo", {"text": "a"}), final_message()], calls=[]
            ),
            tools=[echo],
            system_prompt="test",
            middleware=[ModelCallBudget(max_model_calls=1)],
        )
        with pytest.raises(GuardrailError, match="모델 호출"):
            agent.invoke({"messages": [{"role": "user", "content": "go"}]})

    def test_under_the_budget_completes(self) -> None:
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[tool_call_message("echo", {"text": "a"}), final_message("끝")], calls=[]
            ),
            tools=[echo],
            system_prompt="test",
            middleware=[ModelCallBudget(max_model_calls=5)],
        )
        result = agent.invoke({"messages": [{"role": "user", "content": "go"}]})
        assert last_ai_text(result) == "끝"
