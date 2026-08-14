"""web_search 툴 — 검색 어댑터를 감싸 우리 미들웨어가 아는 형태로 낸다.

Tavily의 네이티브 툴 이름은 `tavily_search`라서 그대로 쓰면 마스킹·예산·출처등급
미들웨어(모두 `web_search`로 매칭)를 우회한다. 그래서 `SearchPort`를 감싼 `web_search`
툴로 노출한다. 여기서는 대역 SearchPort로 직렬화 형태만 hermetic하게 검증한다.
"""

import json
from typing import Any

from src.domain.agents.value_objects.search_result import SearchHit
from src.infrastructure.agents.tools.search import (
    SEARCH_TOOL,
    build_web_search_tool,
)


class FakeSearcher:
    def __init__(self, hits: tuple[SearchHit, ...]) -> None:
        self.hits = hits
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, *, max_results: int) -> tuple[SearchHit, ...]:
        self.calls.append((query, max_results))
        return self.hits


def _invoke(tool: Any, query: str) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(tool.invoke({"query": query}))
    return payload


class TestToolShape:
    def test_tool_name_matches_the_middleware_target(self) -> None:
        # 이름이 어긋나면 마스킹·예산·출처등급이 검색을 못 알아본다.
        tool = build_web_search_tool(FakeSearcher(()))
        assert tool.name == SEARCH_TOOL

    def test_hits_serialize_to_results_with_url(self) -> None:
        hits = (
            SearchHit(url="https://law.go.kr/x", title="식품위생법", content="제3조..."),
            SearchHit(url="https://sbiz.or.kr/y", title="안내", content="..."),
        )
        payload = _invoke(build_web_search_tool(FakeSearcher(hits)), "게시 의무")
        assert [r["url"] for r in payload["results"]] == [
            "https://law.go.kr/x",
            "https://sbiz.or.kr/y",
        ]
        assert payload["results"][0]["title"] == "식품위생법"

    def test_no_hits_serialize_to_empty_results(self) -> None:
        payload = _invoke(build_web_search_tool(FakeSearcher(())), "없는 것")
        assert payload["results"] == []


class TestMaxResultsIsPassedThrough:
    def test_searcher_receives_configured_max_results(self) -> None:
        searcher = FakeSearcher(())
        build_web_search_tool(searcher, max_results=3).invoke({"query": "q"})
        assert searcher.calls == [("q", 3)]
