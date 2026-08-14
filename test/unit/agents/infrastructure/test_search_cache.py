"""검색 캐시 — 히트 시 외부(Tavily) 호출 0회.

설계서 §4: `/shared/`는 매장 무관 공용 캐시다. 캐시가 쌓일수록 외부 호출이 준다.
여기서는 캐시 데코레이터(히트 시 내부 미호출)와 스토어 캐시 왕복을 검증한다.
"""

from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.search_result import SearchHit
from src.infrastructure.agents.external.search_cache import CachedSearcher, StoreSearchCache

HITS = (
    SearchHit(url="https://law.go.kr/x", title="식품위생법", content="제3조"),
    SearchHit(url="https://sbiz.or.kr/y", title="안내", content="..."),
)


class SpySearcher:
    def __init__(self, hits: tuple[SearchHit, ...]) -> None:
        self.hits = hits
        self.call_count = 0

    def search(self, query: str, *, max_results: int) -> tuple[SearchHit, ...]:
        self.call_count += 1
        return self.hits


class TestStoreSearchCacheRoundtrip:
    def test_miss_returns_none(self) -> None:
        cache = StoreSearchCache(InMemoryStore())
        assert cache.get("처음 보는 질의") is None

    def test_put_then_get_roundtrips_hits(self) -> None:
        cache = StoreSearchCache(InMemoryStore())
        cache.put("게시 의무", HITS)
        assert cache.get("게시 의무") == HITS

    def test_different_query_is_a_miss(self) -> None:
        cache = StoreSearchCache(InMemoryStore())
        cache.put("게시 의무", HITS)
        assert cache.get("다른 질의") is None


class TestCachedSearcherAvoidsExternalOnHit:
    def test_miss_calls_inner_and_populates_cache(self) -> None:
        inner = SpySearcher(HITS)
        store = InMemoryStore()
        cached = CachedSearcher(inner, StoreSearchCache(store))
        result = cached.search("게시 의무", max_results=5)
        assert result == HITS
        assert inner.call_count == 1

    def test_second_identical_query_hits_cache_without_calling_inner(self) -> None:
        # 핵심(Test 6.17): 캐시 히트면 외부 검색을 다시 부르지 않는다.
        inner = SpySearcher(HITS)
        cached = CachedSearcher(inner, StoreSearchCache(InMemoryStore()))
        cached.search("게시 의무", max_results=5)
        cached.search("게시 의무", max_results=5)
        assert inner.call_count == 1

    def test_hit_respects_max_results(self) -> None:
        inner = SpySearcher(HITS)
        cached = CachedSearcher(inner, StoreSearchCache(InMemoryStore()))
        cached.search("게시 의무", max_results=5)
        assert cached.search("게시 의무", max_results=1) == HITS[:1]
