"""SourceTierMiddleware — 3차 이하 출처만 나오면 미확인으로 바꾼다.

설계서 §5: 약한 출처(언론·블로그·커뮤니티·AI 요약)만으로는 판정을 통과시키지 않는다.
여기서는 검색 결과를 감싸, 1차·2차 출처가 하나도 없으면 모델에게 미확인을 돌려주는지
실제 루프에서 확인한다.
"""

from __future__ import annotations

import json
from typing import Any

from deepagents import create_deep_agent
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.source_tier import (
    SourceTierMiddleware,
    _result_urls,
)
from src.infrastructure.agents.tools.search import SEARCH_TOOL

from test.support.models import ScriptedChatModel, final_message, tool_call_message

STORE_A = StoreId("store-001")


def _make_search(urls: list[str]) -> Any:
    @tool
    def web_search(query: str) -> str:
        """웹을 검색한다(테스트 대역). 결과 URL 목록을 JSON으로 돌려준다."""
        return json.dumps({"results": [{"url": u, "content": "..."} for u in urls]})

    return web_search


@tool
def exploding_search(query: str) -> str:
    """실패하는 검색(테스트 대역)."""
    raise ConnectionError("검색 백엔드에 닿지 못했습니다")


@tool
def draft_document(title: str) -> str:
    """초안을 만든다. 검색 툴이 아니다."""
    return title


def run(urls: list[str]) -> dict[str, Any]:
    agent = create_deep_agent(
        model=ScriptedChatModel(
            responses=[tool_call_message(SEARCH_TOOL, {"query": "규정"}), final_message()],
            calls=[],
        ),
        tools=[_make_search(urls)],
        system_prompt="test",
        middleware=[SourceTierMiddleware()],
        context_schema=StoreOsContext,
    )
    return agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        context=StoreOsContext(store_id=STORE_A),
    )


def last_tool_message(result: dict[str, Any]) -> ToolMessage:
    return [m for m in result["messages"] if isinstance(m, ToolMessage)][-1]


class TestLowTierOnlyBecomesUnconfirmed:
    def test_only_news_and_blog_returns_unconfirmed(self) -> None:
        result = run(["https://news.example.com/a", "https://blog.naver.com/x"])
        assert "미확인" in str(last_tool_message(result).content)

    def test_empty_results_returns_unconfirmed(self) -> None:
        result = run([])
        assert "미확인" in str(last_tool_message(result).content)


class TestHighTierPassesThrough:
    def test_primary_source_passes_through_unchanged(self) -> None:
        result = run(["https://www.law.go.kr/x", "https://blog.naver.com/x"])
        content = str(last_tool_message(result).content)
        assert "미확인" not in content
        assert "law.go.kr" in content

    def test_secondary_source_passes_through(self) -> None:
        result = run(["https://sbiz.or.kr/guide"])
        assert "미확인" not in str(last_tool_message(result).content)


class TestErrorsAndNonSearchAreNotMaskedAsUnconfirmed:
    def test_search_error_is_not_converted_to_unconfirmed(self) -> None:
        # 실패는 미확인으로 위장되면 안 된다 — 파싱 불가라고 근거 부재로 오인하지 않는다.
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[tool_call_message(SEARCH_TOOL, {"query": "규정"}), final_message()],
                calls=[],
            ),
            tools=[exploding_search],
            system_prompt="test",
            middleware=[SourceTierMiddleware()],
            context_schema=StoreOsContext,
        )
        result = agent.invoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        message = last_tool_message(result)
        assert message.status == "error"
        assert "미확인" not in str(message.content)

    def test_non_search_tool_is_untouched(self) -> None:
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[
                    tool_call_message("draft_document", {"title": "행복 안내문"}),
                    final_message(),
                ],
                calls=[],
            ),
            tools=[_make_search([]), draft_document],
            system_prompt="test",
            middleware=[SourceTierMiddleware()],
            context_schema=StoreOsContext,
        )
        result = agent.invoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        assert "행복 안내문" in str(last_tool_message(result).content)


class TestResultUrlParsing:
    def test_valid_payload_yields_urls(self) -> None:
        text = json.dumps({"results": [{"url": "https://law.go.kr/x"}]})
        assert _result_urls(text) == ["https://law.go.kr/x"]

    def test_unparseable_text_yields_no_urls(self) -> None:
        # 파싱 불가 → 출처 확인 불가 → 근거 없음(보수적).
        assert _result_urls("plain text not json") == []

    def test_results_not_a_list_yields_no_urls(self) -> None:
        assert _result_urls(json.dumps({"results": "oops"})) == []


class TestAsyncPathHasTheSameGuarantee:
    async def test_async_low_tier_becomes_unconfirmed(self) -> None:
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[tool_call_message(SEARCH_TOOL, {"query": "규정"}), final_message()],
                calls=[],
            ),
            tools=[_make_search(["https://cafe.daum.net/x"])],
            system_prompt="test",
            middleware=[SourceTierMiddleware()],
            context_schema=StoreOsContext,
        )
        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        assert "미확인" in str(last_tool_message(result).content)

    async def test_async_non_search_tool_is_untouched(self) -> None:
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[
                    tool_call_message("draft_document", {"title": "행복 안내문"}),
                    final_message(),
                ],
                calls=[],
            ),
            tools=[_make_search([]), draft_document],
            system_prompt="test",
            middleware=[SourceTierMiddleware()],
            context_schema=StoreOsContext,
        )
        result = await agent.ainvoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        assert "행복 안내문" in str(last_tool_message(result).content)
