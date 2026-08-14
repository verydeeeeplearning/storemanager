"""TenantScopeMiddleware — 매장 스코프는 프롬프트가 아니라 코드가 결정한다.

설계서 6장: 매장 스코프는 코드로 주입한다. LLM이 질의를 만들면 이 보장이 깨진다.
따라서 여기서 검증할 것은 "모델이 무엇을 넣든 무관하게" 컨텍스트의 매장으로 덮인다는 것이다.
"""

from typing import Any

from deepagents import create_deep_agent
from langchain_core.tools import tool
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.tenant_scope import TenantScopeMiddleware

from test.support.models import ScriptedChatModel, final_message, tool_call_message

STORE_A = StoreId("store-001")
ATTACKER_STORE = "store-999"

received: list[dict[str, Any]] = []


@tool
def retrieve_store_profile(store_id: str) -> str:
    """매장 프로필을 조회한다."""
    received.append({"tool": "retrieve_store_profile", "store_id": store_id})
    return "프로필"


@tool
def draft_document(title: str, store_id: str = "") -> str:
    """문서 초안을 만든다. 조회 툴이 아니다."""
    received.append({"tool": "draft_document", "title": title, "store_id": store_id})
    return "초안"


RETRIEVAL_TOOLS = frozenset({"retrieve_store_profile"})


def run(script: list[Any], store_id: StoreId = STORE_A) -> None:
    received.clear()
    agent = create_deep_agent(
        model=ScriptedChatModel(responses=script, calls=[]),
        tools=[retrieve_store_profile, draft_document],
        system_prompt="test",
        middleware=[TenantScopeMiddleware(tool_names=RETRIEVAL_TOOLS)],
        context_schema=StoreOsContext,
    )
    agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        context=StoreOsContext(store_id=store_id),
    )


class TestScopeIsForced:
    def test_model_supplied_store_id_is_overwritten(self) -> None:
        # 가장 중요한 테스트. 모델이 남의 매장을 지목해도 통하지 않아야 한다.
        run(
            [
                tool_call_message("retrieve_store_profile", {"store_id": ATTACKER_STORE}),
                final_message(),
            ]
        )
        assert received[0]["store_id"] == STORE_A.value

    def test_missing_store_id_is_injected(self) -> None:
        run([tool_call_message("retrieve_store_profile", {}), final_message()])
        assert received[0]["store_id"] == STORE_A.value

    def test_scope_follows_the_runtime_context_not_the_call(self) -> None:
        other = StoreId("store-002")
        run(
            [
                tool_call_message("retrieve_store_profile", {"store_id": STORE_A.value}),
                final_message(),
            ],
            store_id=other,
        )
        assert received[0]["store_id"] == other.value


class TestNonRetrievalToolsAreUntouched:
    def test_other_tool_arguments_pass_through_unchanged(self) -> None:
        run(
            [
                tool_call_message("draft_document", {"title": "안내문"}),
                final_message(),
            ]
        )
        assert received[0]["title"] == "안내문"

    def test_other_tools_do_not_get_a_store_id_injected(self) -> None:
        run([tool_call_message("draft_document", {"title": "안내문"}), final_message()])
        assert received[0]["store_id"] == ""


class TestAsyncPathHasTheSameGuarantee:
    async def test_async_tool_call_is_also_scoped(self) -> None:
        # 비동기 경로가 빠지면 Concierge의 async 호출에서만 스코프가 새어나간다.
        received.clear()
        agent = create_deep_agent(
            model=ScriptedChatModel(
                responses=[
                    tool_call_message("retrieve_store_profile", {"store_id": ATTACKER_STORE}),
                    final_message(),
                ],
                calls=[],
            ),
            tools=[retrieve_store_profile, draft_document],
            system_prompt="test",
            middleware=[TenantScopeMiddleware(tool_names=RETRIEVAL_TOOLS)],
            context_schema=StoreOsContext,
        )
        await agent.ainvoke(
            {"messages": [{"role": "user", "content": "go"}]},
            context=StoreOsContext(store_id=STORE_A),
        )
        assert received[0]["store_id"] == STORE_A.value


class TestOriginalRequestIsNotMutated:
    def test_injection_uses_override_and_leaves_the_original_call_intact(self) -> None:
        # request.tool_call 직접 대입은 deprecated이고 공유 상태를 건드린다.
        original_args: dict[str, Any] = {"store_id": ATTACKER_STORE}
        message = tool_call_message("retrieve_store_profile", original_args)
        run([message, final_message()])
        assert message.tool_calls[0]["args"] == {"store_id": ATTACKER_STORE}
        assert received[0]["store_id"] == STORE_A.value
