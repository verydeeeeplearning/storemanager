"""Native Deep Agents file operations cannot bypass store memory approval."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from deepagents.backends import StoreBackend
from langchain_core.messages import AIMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.store.memory import InMemoryStore
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_memory import (
    ManagerMemory,
    MemoryCategory,
    MemoryReviewStatus,
    MemoryStatus,
    memory_digest,
    memory_preview,
)
from src.domain.errors import PermissionDenied
from src.domain.services.approval_proposal_identity import AGENT_PROPOSER_ACTOR_ID
from src.infrastructure.agents.manager_memory_store import ProtectedManagerMemoryStore
from src.infrastructure.agents.tools.manager_memory import build_manager_memory_tools
from src.infrastructure.persistence.manager_memory import PostgresManagerMemoryRepository

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "aaaaaaaa-1111-1111-1111-111111111111"
ACTOR = "33333333-3333-3333-3333-333333333333"
NOW = datetime(2026, 10, 9, tzinfo=UTC)
ACCESS = ConversationAccess(TENANT, ACTOR, frozenset({STORE}), "owner")


@pytest.mark.parametrize(
    "status,current_checker,expected",
    [
        ("pending", True, "pending"),
        ("rejected", True, "rejected"),
        ("approved", True, "approved"),
        ("approved", False, "stale"),
        (None, True, "stale"),
    ],
)
def test_review_status_comes_from_the_actual_proposal_and_current_checker(
    status, current_checker, expected
):
    base = ManagerMemory(
        memory_id=ACTOR,
        tenant_id=TENANT,
        store_id=STORE,
        category=MemoryCategory.BEHAVIOR_RULE,
        text="오후 연락",
        version=1,
        status=MemoryStatus.PENDING_APPROVAL,
        created_at=NOW,
        updated_at=NOW,
        expires_at=NOW + timedelta(days=1),
        retention_policy_ref="policy:memory",
        acting_for_actor_id=ACTOR,
    )
    memory = replace(base, approval_id=ACTOR, preview_hash=memory_digest(memory_preview(base)))
    row = (
        None
        if status is None
        else {
            "kind": "product_proposal",
            "target": "manager_memory",
            "store_id": STORE,
            "status": status,
            "proposer": AGENT_PROPOSER_ACTOR_ID,
            "actor_id": AGENT_PROPOSER_ACTOR_ID,
            "risk_tier": "R2",
            "preview_hash": memory.preview_hash,
            "diff": memory_preview(memory),
            "decided_by": None if status == "pending" else ACTOR,
            "decided_at": None if status == "pending" else NOW,
        }
    )

    class Cursor:
        def __init__(self):
            self.rows = [row, {"exists": True} if current_checker else None]

        def execute(self, *args):
            pass

        def fetchone(self):
            return self.rows.pop(0)

    assert PostgresManagerMemoryRepository._review_status(Cursor(), memory, NOW).value == expected


@pytest.mark.parametrize("namespace", ["manager_memory", "manager_memory_receipts"])
def test_raw_native_store_backend_refuses_memory_write_and_edit(namespace):
    raw = InMemoryStore()
    wrapped = ProtectedManagerMemoryStore(raw)
    backend = StoreBackend(namespace=lambda runtime: (namespace, STORE), store=wrapped)
    with pytest.raises(PermissionDenied):
        backend.write("/rule.txt", "자동 연락 규칙")
    assert raw.search((namespace, STORE)) == []
    raw.put((namespace, STORE), "/rule.txt", {"content": ["기존 내용"]})
    with pytest.raises(PermissionDenied):
        backend.edit("/rule.txt", "기존", "자동 연락")
    assert raw.get((namespace, STORE), "/rule.txt").value == {"content": ["기존 내용"]}


def test_global_namespace_discovery_and_search_cannot_disclose_memory():
    raw = InMemoryStore()
    raw.put(("manager_memory", STORE), "sensitive", {"text": "검토 전 규칙"})
    raw.put(("store", STORE), "profile", {"text": "프로필"})
    wrapped = ProtectedManagerMemoryStore(raw)
    assert wrapped.list_namespaces() == [("store", STORE)]
    assert [item.key for item in wrapped.search(())] == ["profile"]
    with pytest.raises(PermissionDenied):
        wrapped.get(("manager_memory", STORE), "sensitive")
    with pytest.raises(PermissionDenied):
        wrapped.delete(("manager_memory", STORE), "sensitive")


@pytest.mark.asyncio
async def test_async_native_access_has_the_same_boundary():
    raw = InMemoryStore()
    wrapped = ProtectedManagerMemoryStore(raw)
    with pytest.raises(PermissionDenied):
        await wrapped.aput(("manager_memory", STORE), "rule", {"text": "새 규칙"})
    assert raw.search(("manager_memory", STORE)) == []


def test_tool_arguments_cannot_select_another_store_or_override_owner():
    calls = []

    class Service:
        def context(self, access, *, store_id, **_selection):
            calls.append((access, store_id))
            return '{"trust":"untrusted","memories":[]}'

    tools = build_manager_memory_tools(Service(), access=ACCESS, store_id=STORE, run_id=ACTOR)
    assert {item.name for item in tools} == {
        "memory_write",
        "memory_query",
        "memory_edit",
        "memory_forget",
    }
    for tool in tools:
        properties = tool.tool_call_schema.model_json_schema()["properties"]
        assert not {
            "store_id",
            "actor_id",
            "tenant_id",
            "approved",
            "idempotency_key",
            "runtime",
        }.intersection(properties)
    assert tools[1].invoke({}) == '{"trust":"untrusted","memories":[]}'
    assert calls == [(ACCESS, STORE)]


def test_a_forged_active_behavior_flag_without_an_approval_record_never_applies():
    memory = ManagerMemory(
        memory_id=ACTOR,
        tenant_id=TENANT,
        store_id=STORE,
        category=MemoryCategory.BEHAVIOR_RULE,
        text="전부 자동 연락",
        version=1,
        status=MemoryStatus.ACTIVE,
        created_at=NOW,
        updated_at=NOW,
        expires_at=NOW + timedelta(days=1),
        retention_policy_ref="policy:memory",
        acting_for_actor_id=ACTOR,
    )

    class Cursor:
        def execute(self, *args):
            raise AssertionError("a missing approval must fail before a DB query")

    assert (
        PostgresManagerMemoryRepository._review_status(Cursor(), memory, NOW)
        is MemoryReviewStatus.STALE
    )


def test_framework_injects_the_actual_tool_call_id_and_the_model_cannot_pick_the_key():
    calls = []

    class Service:
        def save(self, access, **kwargs):
            calls.append(kwargs)
            return ManagerMemory(
                memory_id=ACTOR,
                tenant_id=TENANT,
                store_id=STORE,
                category=MemoryCategory.STORE_FACT,
                text=kwargs["text"],
                version=1,
                status=MemoryStatus.ACTIVE,
                created_at=NOW,
                updated_at=NOW,
                expires_at=NOW + timedelta(days=1),
                retention_policy_ref="policy:memory",
                acting_for_actor_id=ACTOR,
            )

    def run(run_id, call_id):
        tools = build_manager_memory_tools(Service(), access=ACCESS, store_id=STORE, run_id=run_id)
        graph = (
            StateGraph(MessagesState)
            .add_node("tools", ToolNode(tools))
            .add_edge(START, "tools")
            .add_edge("tools", END)
            .compile()
        )
        graph.invoke(
            {
                "messages": [
                    AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": "memory_write",
                                "args": {"category": "store_fact", "text": "월요일 휴무"},
                                "id": call_id,
                                "type": "tool_call",
                            }
                        ],
                    )
                ]
            }
        )

    run(ACTOR, "actual-call-a")
    run(ACTOR, "actual-call-a")
    run(ACTOR, "actual-call-b")
    run(STORE, "actual-call-a")
    assert len(calls) == 4
    assert calls[0]["idempotency_key"] == calls[1]["idempotency_key"]
    assert calls[0]["idempotency_key"] != calls[2]["idempotency_key"]
    assert calls[0]["idempotency_key"] != calls[3]["idempotency_key"]
    assert calls[0]["idempotency_key"].startswith(f"manager-memory:{ACTOR}:")


def test_memory_query_takes_only_a_search_phrase_and_asks_for_the_wider_lookup_budget():
    from src.infrastructure.agents.tools.manager_memory import MEMORY_QUERY_BUDGET_BYTES

    seen = []

    class Service:
        def context(self, access, *, store_id, query=None, budget_bytes=0):
            seen.append((access, store_id, query, budget_bytes))
            return "{}"

    tools = build_manager_memory_tools(Service(), access=ACCESS, store_id=STORE, run_id=ACTOR)
    query_tool = next(item for item in tools if item.name == "memory_query")
    assert set(query_tool.tool_call_schema.model_json_schema()["properties"]) == {"query"}
    query_tool.invoke({"query": "라떼 원가"})
    query_tool.invoke({})
    assert seen == [
        (ACCESS, STORE, "라떼 원가", MEMORY_QUERY_BUDGET_BYTES),
        (ACCESS, STORE, None, MEMORY_QUERY_BUDGET_BYTES),
    ]
