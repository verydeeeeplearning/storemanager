"""매장 스코프 강제 미들웨어.

설계서 6장: 매장 스코프는 **코드로** 주입한다.

프롬프트로 "당신의 매장만 조회하세요"라고 적는 것은 보장이 아니다.
미들웨어는 모델이 건너뛸 수 없으므로, 여기서 덮어쓰면 모델이 무엇을 넣든
컨텍스트의 매장으로 확정된다.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from src.infrastructure.agents.context import resolve_store_id

STORE_ID_ARG = "store_id"
"""조회 툴이 받는 매장 인자 이름. 모델이 채워도 항상 덮어쓴다."""


class TenantScopeMiddleware(AgentMiddleware[Any, Any]):
    """조회 툴 호출에 런타임 컨텍스트의 매장 ID를 주입한다.

    조회 툴이 아닌 호출은 손대지 않는다 — 초안 작성이나 집행 툴까지 매장 인자를
    끼워넣으면 스키마가 맞지 않아 실패한다.
    """

    def __init__(self, *, tool_names: frozenset[str]) -> None:
        super().__init__()
        self._tool_names = tool_names

    @property
    def tool_names(self) -> frozenset[str]:
        """스코프 주입 대상 툴. 조립 검증용으로 공개한다."""
        return self._tool_names

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        return handler(self._with_scope(request))

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        return await handler(self._with_scope(request))

    def _with_scope(self, request: ToolCallRequest) -> ToolCallRequest:
        if request.tool_call.get("name") not in self._tool_names:
            return request

        # 원본을 변조하지 않는다. 직접 대입은 deprecated이고 공유 상태를 건드린다.
        store_id = resolve_store_id(request.runtime)
        args = {**(request.tool_call.get("args") or {}), STORE_ID_ARG: store_id.value}
        return request.override(tool_call={**request.tool_call, "args": args})
