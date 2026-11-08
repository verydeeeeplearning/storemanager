"""검토 게이트 — 모델이 우회할 수 없는 자리.

설계서 7.1: 게이트를 subagent로 두면 모델이 부를지 말지 정한다. 그러면
컨텍스트가 찰 때 검토를 건너뛰고, 건너뛴 사실이 로그에 남지도 않는다.
`wrap_tool_call`에 두면 우회 경로가 없다 — 이것이 이 설계에서 프레임워크를 쓰는
가장 큰 실익이다.

이 미들웨어는 **얇다.** 처분 규칙은 `DisposeJudgmentUseCase`에 있고, 여기서는
프레임워크 타입을 도메인 타입으로 옮기고 결과에 따라 handler를 부를지만 정한다.
handler를 부르지 않으면 툴은 실행되지 않는다.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from src.application.agents.use_cases.dispose_judgment import DisposeJudgmentUseCase, ReviewOutcome
from src.domain.agents.errors import MalformedJudgmentPayloadError
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import resolve_store_id
from src.infrastructure.agents.mappers import parse_candidate_args
from src.infrastructure.agents.tools.signal import EMIT_SIGNAL_TOOL

UseCaseFactory = Callable[[StoreId], DisposeJudgmentUseCase]


class ReviewGate(AgentMiddleware[Any, Any]):
    """`emit_signal` 호출을 가로채 처분한다.

    `TenantScopeMiddleware`보다 **안쪽**에 있어야 한다. 바깥에 두면 모델이 준
    매장으로 판정하게 되고, 그것은 조용한 오적격이다.
    """

    def __init__(self, *, use_cases: UseCaseFactory, tool_name: str = EMIT_SIGNAL_TOOL) -> None:
        super().__init__()
        self._use_cases = use_cases
        self._tool_name = tool_name

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        if request.tool_call.get("name") != self._tool_name:
            return handler(request)

        decision = self._review(request)
        if isinstance(decision, ToolMessage):
            return decision
        return handler(decision)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        if request.tool_call.get("name") != self._tool_name:
            return await handler(request)

        decision = await asyncio.to_thread(self._review, request)
        if isinstance(decision, ToolMessage):
            return decision
        return await handler(decision)

    def _review(self, request: ToolCallRequest) -> ToolMessage | ToolCallRequest:
        """통과면 (case_id가 주입된) 요청을, 아니면 사유 메시지를 돌려준다."""
        call_id = str(request.tool_call.get("id", ""))
        store_id = resolve_store_id(request.runtime)
        args = request.tool_call.get("args") or {}

        try:
            candidate = parse_candidate_args(args)
        except MalformedJudgmentPayloadError as exc:
            # 후보가 되지 못한 것은 처분 대상이 아니다 — 원장을 오염시키지 않는다.
            # 다만 조용히 넘기지도 않는다. 모델이 고칠 수 있게 오류로 알린다.
            return ToolMessage(content=str(exc), tool_call_id=call_id, status="error")

        outcome = self._use_cases(store_id).execute(store_id, candidate)
        if not outcome.allows_emission:
            return self._disposition_message(outcome, call_id)

        return request.override(
            tool_call={**request.tool_call, "args": {**args, "case_id": outcome.case_id.value}}
        )

    @staticmethod
    def _disposition_message(outcome: ReviewOutcome, call_id: str) -> ToolMessage:
        disposition = outcome.disposition
        detail = f"{disposition.verdict.value}: {disposition.reason.value}"
        if disposition.merged_into is not None:
            detail += f" (case={disposition.merged_into.value})"
        if disposition.next_review_at is not None:
            detail += f" (next_review_at={disposition.next_review_at.isoformat()})"
        # 오류가 아니라 결정이다. status를 error로 두면 모델이 재시도로 반응한다.
        return ToolMessage(content=detail, tool_call_id=call_id)
