"""TavilySearcher 실호출 — 실제 Tavily에서 SearchHit로 옮긴다 (`-m live`).

    uv run pytest -m live tests/integration/infrastructure/test_tavily_searcher.py

TAVILY_API_KEY가 있어야 돈다. 어댑터는 live 전용 글루라 여기서만 검증된다 —
결과 형식(url/title/content)이 우리가 기대한 대로 오는지 실 응답으로 확인한다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.agents.config.settings import Settings
from src.infrastructure.agents.external.tavily_searcher import TavilySearcher

_KEY = Settings().tavily_api_key

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not _KEY, reason="TAVILY_API_KEY가 없습니다"),
]


def _key() -> str:
    assert _KEY is not None
    return _KEY


def test_tavily_search_returns_hits_with_urls() -> None:
    searcher = TavilySearcher(_key(), max_results=3)
    hits = searcher.search("소상공인 영업시간 게시 의무 법령", max_results=3)
    assert 1 <= len(hits) <= 3
    # 모든 결과에 확인 가능한 url이 있어야 출처 등급을 매길 수 있다.
    assert all(hit.url.startswith("http") for hit in hits)


def test_max_results_caps_the_hit_count() -> None:
    searcher = TavilySearcher(_key(), max_results=5)
    hits = searcher.search("식품위생법 위생 기준", max_results=2)
    assert len(hits) <= 2
