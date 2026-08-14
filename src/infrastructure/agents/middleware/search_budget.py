"""검색 예산 미들웨어 — 상한에 닿으면 검색을 멈추고 미확인을 돌려준다.

설계서 §5: 상한(호출 수·토큰)에 닿으면 억지로 답을 만들지 않는다. 판정 규칙은 순수
코어(`domain.value_objects.search_budget`)에 있고, 여기서는 **현재 실행의 상태**에서
지금까지의 검색 호출 수·토큰을 세어 규칙에 넘긴다.

호출 수·토큰을 상태의 메시지에서 유도하는 이유: 미들웨어 인스턴스에 카운터를 두면
동시 실행끼리 새어 섞인다. 상태에서 세면 실행 단위로 정확히 스코프된다. (한 번의
모델 턴이 검색을 여러 개 배치로 내면 그 배치는 함께 통과할 수 있다 — 예산은 정밀
회계가 아니라 안전 상한이므로 순차 ReAct 경로에서 성립하면 충분하다.)

시간 축은 실행 시작 시각이라는 경계가 필요하므로 여기 두지 않는다 — Searcher 결선(6B-5)에서 다룬다.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from src.domain.agents.value_objects.search_budget import budget_verdict, estimate_tokens
from src.infrastructure.agents.tools.search import SEARCH_TOOL


class SearchBudgetMiddleware(AgentMiddleware[Any, Any]):
    """검색 툴 호출을 호출 수·토큰 상한으로 제한한다.

    상한에 닿으면 툴을 부르지 않고 `미확인` 메시지를 돌려준다 — 오류가 아니라
    결정이므로 status를 error로 두지 않는다(모델이 재시도로 반응하지 않게).
    """

    def __init__(
        self,
        *,
        max_calls: int,
        max_tokens: int,
        tool_names: frozenset[str] = frozenset({SEARCH_TOOL}),
    ) -> None:
        super().__init__()
        self._max_calls = max_calls
        self._max_tokens = max_tokens
        self._tool_names = tool_names

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        block = self._over_budget(request)
        return block if block is not None else handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        block = self._over_budget(request)
        return block if block is not None else await handler(request)

    def _over_budget(self, request: ToolCallRequest) -> ToolMessage | None:
        if request.tool_call.get("name") not in self._tool_names:
            return None

        prior = self._prior_searches(request)
        calls = len(prior)
        # message.text는 문자열 내용도 블록 목록도 텍스트로 평탄화한다(MCP 결과 대비).
        tokens = sum(estimate_tokens(message.text) for message in prior)
        reason = budget_verdict(
            calls=calls, tokens=tokens, max_calls=self._max_calls, max_tokens=self._max_tokens
        )
        if reason is None:
            return None

        call_id = str(request.tool_call.get("id", ""))
        detail = (
            f"미확인: 검색 예산 초과({reason}). 더 검색하지 말고 지금까지의 근거만으로 "
            "판단하거나, 근거가 부족하면 미확인으로 두십시오."
        )
        return ToolMessage(content=detail, tool_call_id=call_id)

    def _prior_searches(self, request: ToolCallRequest) -> list[ToolMessage]:
        """이번 실행에서 이미 나간 검색 결과 메시지들."""
        messages = request.state.get("messages", []) if request.state else []
        return [
            message
            for message in messages
            if isinstance(message, ToolMessage) and message.name in self._tool_names
        ]
