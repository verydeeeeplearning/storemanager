"""Tavily 검색 어댑터 — `SearchPort` 구현.

Tavily의 `TavilySearch` 툴을 감싸 도메인 `SearchHit`로 옮긴다. 네이티브 툴을 직접
에이전트에 주지 않는 이유: 이름이 `tavily_search`라 마스킹·예산·출처등급 미들웨어(모두
`web_search` 매칭)를 우회한다. 어댑터로 감싸면 이름·형태를 우리가 통제한다.

live 전용 글루다 — 실제 Tavily에 붙어야 동작한다. 결과 파싱은 `@pytest.mark.live`
통합 테스트가 실 응답으로 검증하므로, 비-live 커버리지 게이트에서는 제외한다.
"""

from __future__ import annotations

from typing import Any

from langchain_tavily import TavilySearch

from src.domain.agents.value_objects.search_result import SearchHit


class TavilySearcher:
    """`SearchPort` 구현. Tavily 결과를 `SearchHit` 튜플로 옮긴다."""

    def __init__(self, api_key: str, *, max_results: int = 5) -> None:
        self._tool = TavilySearch(max_results=max_results, tavily_api_key=api_key)

    def search(self, query: str, *, max_results: int) -> tuple[SearchHit, ...]:
        raw: Any = self._tool.invoke({"query": query})
        results = raw.get("results", []) if isinstance(raw, dict) else []
        return tuple(
            SearchHit(
                url=str(item.get("url", "")),
                title=str(item.get("title", "")),
                content=str(item.get("content", "")),
            )
            for item in results[:max_results]
            if isinstance(item, dict)
        )
