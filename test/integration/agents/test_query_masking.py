"""QueryMaskingMiddleware — 검색어의 매장 식별정보를 외부로 내보내기 전에 차단.

설계서 §5: 마스킹은 프롬프트가 아니라 `wrap_tool_call`에서 강제한다. 모델이
식별정보를 넣어 검색하려 해도 툴에 닿기 전에 막힌다. 여기서는 그 보장을 실제
에이전트 루프(동기·비동기)에서 확인한다.
"""

from __future__ import annotations

from typing import Any

from deepagents import create_deep_agent
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.query_masking import QueryMaskingMiddleware
from src.infrastructure.agents.tools.search import SEARCH_TOOL

from test.support.models import ScriptedChatModel, final_message, tool_call_message

STORE_A = StoreId("store-001")
SENSITIVE_TERMS = {"store-001": frozenset({"행복카페", "테헤란로 123"})}

searched: list[str] = []


@tool
def web_search(query: str) -> str:
    """웹을 검색한다(테스트 대역)."""
    searched.append(query)
    return f"결과: {query}"


@tool
def draft_document(title: str) -> str:
    """초안을 만든다. 검색 툴이 아니다."""
    return title


def _terms_for(store_id: StoreId) -> frozenset[str]:
    return SENSITIVE_TERMS.get(store_id.value, frozenset())


def run(script: list[Any], *, store_id: StoreId = STORE_A) -> dict[str, Any]:
    searched.clear()
    agent = create_deep_agent(
        model=ScriptedChatModel(responses=script, calls=[]),
        tools=[web_search, draft_document],
        system_prompt="test",
        middleware=[
            QueryMaskingMiddleware(sensitive_terms=_terms_for, tool_names=frozenset({SEARCH_TOOL})),
        ],
        context_schema=StoreOsContext,
    )
    return agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        context=StoreOsContext(store_id=store_id),
    )


def tool_messages(result: dict[str, Any]) -> list[ToolMessage]:
    return [m for m in result["messages"] if isinstance(m, ToolMessage)]


class TestSensitiveQueriesAreBlocked:
    def test_store_name_query_never_reaches_the_tool(self) -> None:
        run([tool_call_message(SEARCH_TOOL, {"query": "행복카페 영업시간"}), final_message()])
        assert searched == []

    def test_business_number_query_never_reaches_the_tool(self) -> None:
        run([tool_call_message(SEARCH_TOOL, {"query": "123-45-67890 규정"}), final_message()])
        assert searched == []

    def test_block_is_reported_to_the_model_as_error(self) -> None:
        result = run([tool_call_message(SEARCH_TOOL, {"query": "행복카페 위생"}), final_message()])
        message = tool_messages(result)[0]
        assert message.status == "error"
        assert "차단" in str(message.content)


class TestCleanQueriesPass:
    def test_generic_query_reaches_the_tool(self) -> None:
        run(
            [
                tool_call_message(SEARCH_TOOL, {"query": "소상공인 영업시간 게시 의무"}),
                final_message(),
            ]
        )
        assert searched == ["소상공인 영업시간 게시 의무"]

    def test_non_search_tool_is_not_masked(self) -> None:
        # 마스킹은 검색 툴에만 건다 — 다른 툴 인자에 상호가 있어도 통과한다.
        result = run(
            [tool_call_message("draft_document", {"title": "행복카페 안내문"}), final_message()]
        )
        assert "행복카페 안내문" in str(tool_messages(result)[0].content)


class TestAsyncPathHasTheSameGuarantee:
    async def test_async_sensitive_query_is_blocked(self) -> None:
        searched.clear()
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[
                    tool_call_message(SEARCH_TOOL, {"query": "행복카페 영업시간"}),
                    final_message(),
                ],
                calls=[],
            ),
            tools=[web_search],
            system_prompt="test",
            middleware=[
                QueryMaskingMiddleware(
                    sensitive_terms=_terms_for, tool_names=frozenset({SEARCH_TOOL})
                ),
            ],
            context_schema=StoreOsContext,
        )
        await agent.ainvoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        assert searched == []
