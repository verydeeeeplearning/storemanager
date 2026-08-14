"""쿼리 마스킹 미들웨어 — 매장 식별정보의 외부 유출을 막는 자리.

설계서 §5: 마스킹은 프롬프트가 아니라 `wrap_tool_call`에 둔다. 모델에게 "식별정보를
빼라"고 지시하는 것으로는 보장되지 않는다 — 컨텍스트가 차거나 모델이 실수하면 새어
나간다. 여기에 두면 우회 경로가 없다.

이 미들웨어는 **얇다.** 무엇이 민감한지 판단하는 규칙은 순수 코어
(`domain.value_objects.masking`)에 있고, 여기서는 런타임 컨텍스트의 매장으로 민감
용어를 조회해 규칙에 넘기고, 걸리면 handler를 부르지 않을 뿐이다.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from src.domain.agents.value_objects.ids import StoreId
from src.domain.agents.value_objects.masking import query_reveals_identity
from src.infrastructure.agents.context import resolve_store_id
from src.infrastructure.agents.tools.search import SEARCH_QUERY_ARG, SEARCH_TOOL

SensitiveTermsFactory = Callable[[StoreId], frozenset[str]]
"""매장 스코프의 민감 용어(상호·상세주소)를 준다. 프로필에서의 조립은 composition root가 한다."""


class QueryMaskingMiddleware(AgentMiddleware[Any, Any]):
    """검색 툴 호출의 검색어에 매장 식별정보가 있으면 차단한다.

    사업자번호는 매장별 용어 없이 패턴만으로 막힌다. 상호·상세주소는 런타임
    컨텍스트의 매장으로 조회한 민감 용어로 막는다.
    """

    def __init__(
        self,
        *,
        sensitive_terms: SensitiveTermsFactory,
        tool_names: frozenset[str] = frozenset({SEARCH_TOOL}),
        query_arg: str = SEARCH_QUERY_ARG,
    ) -> None:
        super().__init__()
        self._sensitive_terms = sensitive_terms
        self._tool_names = tool_names
        self._query_arg = query_arg

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        block = self._blocked(request)
        return block if block is not None else handler(request)

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        block = self._blocked(request)
        return block if block is not None else await handler(request)

    def _blocked(self, request: ToolCallRequest) -> ToolMessage | None:
        """차단해야 하면 사유 메시지를, 통과면 None."""
        if request.tool_call.get("name") not in self._tool_names:
            return None

        args = request.tool_call.get("args") or {}
        query = str(args.get(self._query_arg, ""))
        store_id = resolve_store_id(request.runtime)
        reason = query_reveals_identity(query, sensitive_terms=self._sensitive_terms(store_id))
        if reason is None:
            return None

        call_id = str(request.tool_call.get("id", ""))
        detail = (
            f"검색어 차단: 매장 식별정보({reason})가 포함되어 외부로 나갈 수 없습니다. "
            "상호·상세주소·사업자번호를 빼고 일반화된 질의로 다시 시도하십시오."
        )
        return ToolMessage(content=detail, tool_call_id=call_id, status="error")
