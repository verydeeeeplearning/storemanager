"""출처 등급 미들웨어 — 약한 출처만 나온 검색 결과를 미확인으로 바꾼다.

설계서 §5: 3차 이하(언론·블로그·커뮤니티·AI 요약) 출처만으로는 판정을 통과시키지
않는다. 등급 분류 규칙은 순수 코어(`domain.value_objects.source_tier`)에 있고,
여기서는 검색 **결과**를 받아 그 안의 URL을 분류해, 1차·2차가 하나도 없으면
미확인으로 치환한다.

마스킹·예산과 달리 이 미들웨어는 handler를 **먼저 부른 뒤** 결과를 본다 — 판정
대상이 결과(출처)이기 때문이다. 오류·비검색 결과는 손대지 않는다: 실패를 근거 부재로
위장하면 조용한 실패가 된다.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.agents.middleware.types import ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import Command

from src.domain.agents.value_objects.source_tier import classify_source, only_low_tier
from src.infrastructure.agents.tools.search import SEARCH_TOOL

_UNCONFIRMED = (
    "미확인: 신뢰할 만한 출처(1차 정부·법령, 2차 공공기관)가 없습니다. "
    "언론·블로그·커뮤니티만으로는 판정 근거가 되지 않습니다. 근거가 없으면 미확인으로 두십시오."
)


class SourceTierMiddleware(AgentMiddleware[Any, Any]):
    """검색 결과의 출처가 3차 이하뿐이면 미확인으로 치환한다."""

    def __init__(self, *, tool_names: frozenset[str] = frozenset({SEARCH_TOOL})) -> None:
        super().__init__()
        self._tool_names = tool_names

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        if request.tool_call.get("name") not in self._tool_names:
            return handler(request)
        return self._screen(handler(request))

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        if request.tool_call.get("name") not in self._tool_names:
            return await handler(request)
        return self._screen(await handler(request))

    def _screen(self, result: ToolMessage | Command[Any]) -> ToolMessage | Command[Any]:
        # 오류·비-ToolMessage 결과는 판정하지 않는다 — 실패를 미확인으로 위장하지 않는다.
        if not isinstance(result, ToolMessage) or result.status == "error":
            return result

        tiers = [classify_source(url) for url in _result_urls(result.text)]
        if only_low_tier(tiers):
            return ToolMessage(content=_UNCONFIRMED, tool_call_id=result.tool_call_id)
        return result


def _result_urls(text: str) -> list[str]:
    """검색 결과 텍스트에서 출처 URL을 뽑는다. `{"results":[{"url":...}]}` 또는 배열.

    파싱 불가면 빈 목록 — 출처를 확인할 수 없으면 근거 없음으로 본다(보수적).
    """
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return []
    results = payload.get("results") if isinstance(payload, dict) else payload
    if not isinstance(results, list):
        return []
    return [str(item.get("url", "")) for item in results if isinstance(item, dict)]
