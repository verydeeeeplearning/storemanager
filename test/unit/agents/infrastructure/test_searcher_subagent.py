"""Searcher subagent 사양 — 격리·상한·권한이 배선됐는지.

설계서 §5: Searcher는 상한·마스킹·출처등급 미들웨어를 두르고, `/shared/`만 쓸 수
있으며, 확인됨/미확인 스키마로 답한다. 여기서는 그 사양(dict)이 맞게 조립되는지
hermetic하게 본다 — 실제 탐색 행위는 상위(6B/live)에서 확인한다.
"""

from typing import Any

from langchain_core.tools import tool
from src.infrastructure.agents.persistence.backend import searcher_permissions
from src.infrastructure.agents.schemas import SEARCH_RESULT_SCHEMA
from src.infrastructure.agents.subagents.searcher import SEARCHER_NAME, build_searcher


@tool
def web_search(query: str) -> str:
    """검색(대역)."""
    return "{}"


def build() -> dict[str, Any]:
    return dict(build_searcher(model="deepseek:deepseek-chat", tools=[web_search], middleware=[]))


class TestSearcherSpec:
    def test_name_is_stable(self) -> None:
        assert build()["name"] == SEARCHER_NAME

    def test_uses_the_search_result_schema(self) -> None:
        assert build()["response_format"] is SEARCH_RESULT_SCHEMA

    def test_can_write_shared_but_not_ledger(self) -> None:
        # /shared/ 캐시 쓰기만 열리고 원장 쓰기는 막힌다.
        assert build()["permissions"] == searcher_permissions()

    def test_exposes_only_the_given_tools(self) -> None:
        # 명시한 툴이 전부다 — 집행 툴이 딸려가면 검색하다가 집행한다.
        assert [t.name for t in build()["tools"]] == ["web_search"]


class TestSearchResultSchema:
    def test_status_is_confirmed_or_unconfirmed(self) -> None:
        status = SEARCH_RESULT_SCHEMA["properties"]["status"]
        assert set(status["enum"]) == {"confirmed", "unconfirmed"}

    def test_evidence_requires_the_three_anchors(self) -> None:
        item = SEARCH_RESULT_SCHEMA["properties"]["evidence"]["items"]
        assert set(item["required"]) == {"source_uri", "anchor", "quote"}
