"""테스트용 결정론 채팅 모델.

LLM 응답을 스크립트로 고정해 에이전트 배선·미들웨어·권한을 실호출 없이 검증한다.
실제 모델 호출이 필요한 테스트는 `@pytest.mark.live`로 따로 표시한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class ScriptedChatModel(BaseChatModel):
    """입력을 무시하고 미리 정한 메시지를 순서대로 낸다.

    마지막 메시지에 도달하면 그것을 계속 반환하므로, 에이전트 루프가
    스크립트보다 길어져도 무한루프 대신 종료로 수렴한다.
    """

    responses: list[BaseMessage]
    calls: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(list(messages))
        index = min(len(self.calls) - 1, len(self.responses) - 1)
        message = self.responses[index]
        return ChatResult(generations=[ChatGeneration(message=message)])

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> BaseChatModel:
        # 스크립트가 이미 고정되어 있으므로 툴 바인딩은 무시한다.
        return self


def tool_call_message(name: str, args: dict[str, Any], call_id: str = "call-1") -> AIMessage:
    """단일 툴 호출을 담은 AI 메시지."""
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


def final_message(text: str = "done") -> AIMessage:
    """툴 호출 없는 종료 메시지."""
    return AIMessage(content=text)
