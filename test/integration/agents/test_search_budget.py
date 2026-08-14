"""SearchBudgetMiddleware — 상한에 닿으면 미확인을 반환한다.

설계서 §5: 호출 수·토큰 상한 중 하나라도 닿으면 억지로 답을 만들지 않는다. 여기서는
상태(이전 검색 결과)에서 센 호출 수·토큰으로 다음 검색을 막는지 실제 루프에서 확인한다.
시간 축은 6B-5(Searcher 결선)에서 다룬다.
"""

from __future__ import annotations

from typing import Any

from deepagents import create_deep_agent
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.search_budget import SearchBudgetMiddleware
from src.infrastructure.agents.tools.search import SEARCH_TOOL

from test.support.models import ScriptedChatModel, final_message, tool_call_message

STORE_A = StoreId("store-001")
calls: list[str] = []


def _make_search(payload: str) -> Any:
    @tool
    def web_search(query: str) -> str:
        """웹을 검색한다(테스트 대역)."""
        calls.append(query)
        return payload

    return web_search


@tool
def draft_document(title: str) -> str:
    """초안을 만든다. 검색 툴이 아니다 — 예산 대상이 아니다."""
    return title


def run(script: list[Any], *, payload: str, budget: SearchBudgetMiddleware) -> dict[str, Any]:
    calls.clear()
    agent = create_deep_agent(
        model=ScriptedChatModel(responses=script, calls=[]),
        tools=[_make_search(payload)],
        system_prompt="test",
        middleware=[budget],
        context_schema=StoreOsContext,
    )
    return agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        context=StoreOsContext(store_id=STORE_A),
    )


def tool_messages(result: dict[str, Any]) -> list[ToolMessage]:
    return [m for m in result["messages"] if isinstance(m, ToolMessage)]


def _n_searches(n: int) -> list[Any]:
    return [tool_call_message(SEARCH_TOOL, {"query": f"q{i}"}) for i in range(n)] + [
        final_message()
    ]


class TestCallCap:
    def test_search_stops_at_the_call_cap(self) -> None:
        # max_calls=2면 세 번째 검색은 툴에 닿지 않는다.
        result = run(
            _n_searches(3),
            payload="짧은 결과",
            budget=SearchBudgetMiddleware(max_calls=2, max_tokens=1_000_000),
        )
        assert len(calls) == 2
        assert "미확인" in str(tool_messages(result)[-1].content)

    def test_under_the_cap_all_searches_run(self) -> None:
        run(
            _n_searches(2),
            payload="짧은 결과",
            budget=SearchBudgetMiddleware(max_calls=6, max_tokens=1_000_000),
        )
        assert len(calls) == 2


class TestTokenCap:
    def test_search_stops_when_accumulated_tokens_reach_the_cap(self) -> None:
        # 각 결과가 큰 토큰을 먹으면 호출 수 여유가 있어도 토큰에서 멈춘다.
        big = "가" * 500  # estimate_tokens = (500+3)//4 = 125
        result = run(
            _n_searches(5),
            payload=big,
            budget=SearchBudgetMiddleware(max_calls=99, max_tokens=250),
        )
        # 125 + 125 = 250 >= 250 이라 두 번은 통과, 세 번째(250 누적)에서 막힌다.
        assert len(calls) == 2
        assert "미확인" in str(tool_messages(result)[-1].content)


class TestNonSearchToolsPassThrough:
    def test_non_search_tool_is_never_budgeted(self) -> None:
        # 예산은 검색 툴에만 건다 — 다른 툴은 상한과 무관하게 지나간다.
        calls.clear()
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[
                    tool_call_message("draft_document", {"title": "안내문"}),
                    final_message(),
                ],
                calls=[],
            ),
            tools=[_make_search("결과"), draft_document],
            system_prompt="test",
            middleware=[SearchBudgetMiddleware(max_calls=0, max_tokens=0)],
            context_schema=StoreOsContext,
        )
        result = agent.invoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        # max_calls=0이라 검색이면 즉시 막히지만, draft는 검색이 아니므로 실행된다.
        assert "안내문" in str(tool_messages(result)[-1].content)


class TestAsyncPathHasTheSameGuarantee:
    async def test_async_path_enforces_the_same_cap(self) -> None:
        calls.clear()
        agent = create_deep_agent(
            model=ScriptedChatModel(responses=_n_searches(3), calls=[]),
            tools=[_make_search("결과")],
            system_prompt="test",
            middleware=[SearchBudgetMiddleware(max_calls=2, max_tokens=1_000_000)],
            context_schema=StoreOsContext,
        )
        await agent.ainvoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        assert len(calls) == 2
