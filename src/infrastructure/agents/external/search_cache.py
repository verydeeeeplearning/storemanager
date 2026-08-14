"""검색 캐시 — `/shared/` 공용 저장소 위에서 외부 호출을 줄인다.

설계서 §4: `/shared/`가 매장 무관 공용이라 lazy 수집의 비용을 흡수한다. 캐시가
쌓일수록 시스템이 자연히 사전 수집에 수렴한다.

`CachedSearcher`는 순수 데코레이터(히트면 내부 미호출), `StoreSearchCache`는 스토어
어댑터다 — 둘 다 실 연결 없이 테스트된다.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from langgraph.store.base import BaseStore

from src.domain.agents.interfaces.search import SearchCache, SearchPort
from src.domain.agents.value_objects.search_result import SearchHit

_CACHE_NAMESPACE = ("shared", "search-cache")


class CachedSearcher:
    """`SearchPort`를 감싸 캐시를 앞에 둔다. 히트면 내부(외부 검색)를 부르지 않는다."""

    def __init__(self, inner: SearchPort, cache: SearchCache) -> None:
        self._inner = inner
        self._cache = cache

    def search(self, query: str, *, max_results: int) -> tuple[SearchHit, ...]:
        cached = self._cache.get(query)
        if cached is not None:
            return cached[:max_results]
        hits = self._inner.search(query, max_results=max_results)
        self._cache.put(query, hits)
        return hits


class StoreSearchCache:
    """`SearchCache` 구현. `/shared/` 네임스페이스에 질의별로 결과를 저장한다."""

    def __init__(self, store: BaseStore) -> None:
        self._store = store

    def get(self, query: str) -> tuple[SearchHit, ...] | None:
        item = self._store.get(_CACHE_NAMESPACE, _key(query))
        if item is None:
            return None
        payload = json.loads(item.value["content"])
        return tuple(
            SearchHit(url=h["url"], title=h["title"], content=h["content"]) for h in payload
        )

    def put(self, query: str, hits: tuple[SearchHit, ...]) -> None:
        payload: list[dict[str, Any]] = [
            {"url": h.url, "title": h.title, "content": h.content} for h in hits
        ]
        self._store.put(
            _CACHE_NAMESPACE,
            _key(query),
            {"content": json.dumps(payload, ensure_ascii=False), "encoding": "utf-8"},
        )


def _key(query: str) -> str:
    """질의를 안정적 키로. 정규화 후 해시 — 공백 차이로 캐시가 갈리지 않게."""
    normalized = " ".join(query.split()).casefold()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]
