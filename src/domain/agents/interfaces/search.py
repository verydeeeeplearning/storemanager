"""외부 검색 포트.

Searcher는 이 포트 뒤의 무엇이 실제 검색을 하는지 모른다 — Tavily든 대역이든.
매장 스코프·마스킹은 바깥(툴·미들웨어)에서 강제하므로, 포트는 질의와 상한만 받는다.
"""

from __future__ import annotations

from typing import Protocol

from src.domain.agents.value_objects.search_result import SearchHit


class SearchPort(Protocol):
    """질의를 외부에서 탐색해 결과 후보를 돌려준다."""

    def search(self, query: str, *, max_results: int) -> tuple[SearchHit, ...]: ...


class SearchCache(Protocol):
    """검색 결과 캐시. 히트하면 외부 탐색을 건너뛴다(`/shared/` 공용)."""

    def get(self, query: str) -> tuple[SearchHit, ...] | None: ...

    def put(self, query: str, hits: tuple[SearchHit, ...]) -> None: ...
