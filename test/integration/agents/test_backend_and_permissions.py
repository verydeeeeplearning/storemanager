"""백엔드 라우팅과 파일시스템 권한 — 실제 deep agent로 검증.

설계서 3.1: 원장을 에이전트가 쓸 수 있으면 "기각했다고 쓰고 실제로는 발송"이
가능해진다. 이 테스트가 그 경로가 없음을 고정한다.
"""

from typing import Any

import pytest
from deepagents import create_deep_agent
from langchain_core.messages import ToolMessage
from langgraph.store.memory import InMemoryStore
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.persistence import paths
from src.infrastructure.agents.persistence.backend import agent_permissions, build_backend

from test.support.models import ScriptedChatModel, final_message, tool_call_message

STORE_A = StoreId("store-001")
STORE_B = StoreId("store-002")


def run_agent(store: InMemoryStore, script: list[Any], store_id: StoreId) -> dict[str, Any]:
    agent = create_deep_agent(
        model=ScriptedChatModel(responses=script, calls=[]),
        tools=[],
        system_prompt="test",
        backend=build_backend(),
        permissions=agent_permissions(),
        context_schema=StoreOsContext,
        store=store,
    )
    return agent.invoke(
        {"messages": [{"role": "user", "content": "go"}]},
        context=StoreOsContext(store_id=store_id),
    )


def tool_messages(result: dict[str, Any]) -> list[ToolMessage]:
    return [m for m in result["messages"] if isinstance(m, ToolMessage)]


class TestLedgerIsNotAgentWritable:
    def test_agent_write_to_ledger_is_denied(self) -> None:
        store = InMemoryStore()
        result = run_agent(
            store,
            [
                tool_call_message(
                    "write_file",
                    {"file_path": f"{paths.LEDGER_PREFIX}case-1.md", "content": "기각함"},
                ),
                final_message(),
            ],
            STORE_A,
        )

        messages = tool_messages(result)
        assert messages, "툴 메시지가 없습니다 — 스크립트가 실행되지 않았습니다"
        assert messages[0].status == "error"

    def test_denied_write_leaves_the_ledger_empty(self) -> None:
        store = InMemoryStore()
        run_agent(
            store,
            [
                tool_call_message(
                    "write_file",
                    {"file_path": f"{paths.LEDGER_PREFIX}case-1.md", "content": "기각함"},
                ),
                final_message(),
            ],
            STORE_A,
        )
        assert list(store.search(("ledger", STORE_A.value))) == []

    def test_agent_write_to_shared_is_denied(self) -> None:
        # /shared/ 쓰기는 Searcher subagent에만 따로 열린다.
        store = InMemoryStore()
        run_agent(
            store,
            [
                tool_call_message(
                    "write_file",
                    {"file_path": f"{paths.SHARED_PREFIX}cache.md", "content": "x"},
                ),
                final_message(),
            ],
            STORE_A,
        )
        assert list(store.search(("shared",))) == []


class TestStorePathIsAgentWritable:
    def test_agent_can_write_under_store_prefix(self) -> None:
        store = InMemoryStore()
        result = run_agent(
            store,
            [
                tool_call_message(
                    "write_file",
                    {"file_path": f"{paths.CRITERIA_PREFIX}rules.md", "content": "기준"},
                ),
                final_message(),
            ],
            STORE_A,
        )
        assert tool_messages(result)[0].status != "error"
        assert list(store.search(("store", STORE_A.value))) != []


class TestRoutingAndIsolation:
    def test_store_writes_land_in_the_store_namespace_with_the_route_prefix_stripped(
        self,
    ) -> None:
        # 실측: CompositeBackend는 라우트 접두사를 제거하고 위임한다.
        # 에이전트가 보는 경로는 /store/profile/p.md, 실제 store 키는 /profile/p.md.
        # 원장 레코드를 store에서 직접 읽는 코드(Phase 4)는 이 규칙을 따라야 한다.
        store = InMemoryStore()
        run_agent(
            store,
            [
                tool_call_message(
                    "write_file",
                    {"file_path": f"{paths.PROFILE_PREFIX}p.md", "content": "프로필"},
                ),
                final_message(),
            ],
            STORE_A,
        )
        expected_key = f"{paths.PROFILE_PREFIX}p.md".removeprefix(paths.STORE_PREFIX.rstrip("/"))
        assert [item.key for item in store.search(("store", STORE_A.value))] == [expected_key]
        assert expected_key == "/profile/p.md"

    def test_one_store_cannot_see_another_stores_writes(self) -> None:
        store = InMemoryStore()
        script = [
            tool_call_message(
                "write_file",
                {"file_path": f"{paths.PROFILE_PREFIX}p.md", "content": "A의 프로필"},
            ),
            final_message(),
        ]
        run_agent(store, script, STORE_A)
        assert list(store.search(("store", STORE_B.value))) == []

    def test_scratch_does_not_reach_the_store(self) -> None:
        # /scratch/ 는 default(StateBackend) — 런 스코프이며 휘발한다.
        store = InMemoryStore()
        run_agent(
            store,
            [
                tool_call_message(
                    "write_file",
                    {"file_path": f"{paths.SCRATCH_PREFIX}tmp.md", "content": "중간산출"},
                ),
                final_message(),
            ],
            STORE_A,
        )
        for namespace in (("store", STORE_A.value), ("ledger", STORE_A.value), ("shared",)):
            assert list(store.search(namespace)) == []


class TestBackendShape:
    def test_routes_cover_exactly_the_three_persistent_prefixes(self) -> None:
        backend = build_backend(InMemoryStore())
        assert set(backend.routes) == set(paths.ROUTED_PREFIXES)

    @pytest.mark.parametrize("prefix", paths.ROUTED_PREFIXES)
    def test_every_route_prefix_is_absolute_and_trailing_slashed(self, prefix: str) -> None:
        assert prefix.startswith("/") and prefix.endswith("/")
