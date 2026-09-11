"""PLAN_66 RUN-02: real HITL checkpoints survive failed approval persistence.

Only the approval database is a double. It preserves PostgresApprovalStager's
one immutable approval per run contract; it is not a multi-approval implementation.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.apps import build_concierge_agent
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.executor_seam import ApprovalBoundExecutor
from src.infrastructure.agents.tick_driver import AgentGraphDriver, AgentNodeFailure
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.run_queue import ClaimedRun

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message

_TENANT = "11111111-1111-4111-8111-111111111111"
_RUN = "22222222-2222-4222-8222-222222222222"
_STORE = "33333333-3333-4333-8333-333333333333"
_ACTION = "  Follow up  "
_DETAIL = "\nAsk staff for the closing photo.\n"
_CONFIG = {"configurable": {"thread_id": f"{_TENANT}:{_RUN}"}}


class _Scope:
    tenant_id = _TENANT


class _ApprovalStore:
    def __init__(self, *, fail_at: str | None = None) -> None:
        self.fail_at = fail_at
        self.rows: dict[str, dict[str, Any]] = {}
        self.approved = False

    def stage(self, run_id: str, _scope: Any, intent: dict[str, Any]) -> str:
        if self.fail_at == "before_insert":
            self.fail_at = None
            raise RuntimeError("database row contains private@example.com")
        key = f"approve:{run_id}"
        existing = self.rows.setdefault(key, dict(intent))
        if existing != intent:
            raise RuntimeError("approval idempotency replay changed its immutable envelope")
        if self.fail_at == "after_commit":
            self.fail_at = None
            raise ConnectionError("lost acknowledgement for private@example.com")
        return key


def _executor(store: _ApprovalStore) -> ApprovalBoundExecutor:
    return ApprovalBoundExecutor(
        ctx=make_run_context(tenant_id=_TENANT, run_id=_RUN, store_id=_STORE),
        scope=_Scope(),
        stage_approval=store.stage,
        approval_status=lambda _id, _scope: "approved" if store.approved else "pending",
        outbox_ref=lambda _id, _scope: "approved-job" if store.approved else None,
    )


def _graph(executor: ApprovalBoundExecutor, *, multiple: bool = False) -> Any:
    response = tool_call_message(
        EXECUTE_TOOL, {"store_id": _STORE, "action": _ACTION, "detail": _DETAIL}
    )
    if multiple:
        response = AIMessage(
            content="",
            tool_calls=[
                *response.tool_calls,
                {
                    "id": "different-request",
                    "name": EXECUTE_TOOL,
                    "args": {"store_id": _STORE, "action": "Second action", "detail": "Other"},
                },
            ],
        )
    return build_concierge_agent(
        build_container(),
        model=ScriptedChatModel(responses=[response, final_message("Reviewed")]),
        executor=executor,
        checkpointer=InMemorySaver(),
    )


def _driver(graph: Any, executor: ApprovalBoundExecutor, store: _ApprovalStore) -> AgentGraphDriver:
    def stage(_c: ClaimedRun, _s: Any, action: str, detail: str) -> None:
        executor.stage(action=action, detail=detail)

    return AgentGraphDriver(
        graph=graph,
        context_for=lambda _c, _s: StoreOsContext(store_id=StoreId(_STORE)),
        initial_input=lambda _c, _s: {"messages": [{"role": "user", "content": "Follow up"}]},
        stage_for=stage,
        resume_for=lambda _c, _s: "yes" if store.approved else None,
        # This test owns staging recovery; acknowledgement persistence has its own PG tests.
        approval_resume=SimpleNamespace(
            prepare=lambda _c, _s: SimpleNamespace(decision="yes") if store.approved else None,
            acknowledge=lambda _c, _s, _binding: None,
        ),
    )


@pytest.mark.parametrize("fail_at", ["before_insert", "after_commit"])
def test_retry_persists_one_approval_without_advancing_the_interrupted_graph(
    fail_at: str, caplog: pytest.LogCaptureFixture
) -> None:
    store = _ApprovalStore(fail_at=fail_at)
    executor = _executor(store)
    graph = _graph(executor)
    claimed = ClaimedRun(run_id=_RUN, run_version=0, status="running")

    with pytest.raises(AgentNodeFailure, match="approval staging") as raised:
        _driver(graph, executor, store)(claimed, _Scope())
    failed = graph.get_state(_CONFIG)
    assert failed.next and failed.interrupts
    assert len(store.rows) == (1 if fail_at == "after_commit" else 0)
    assert "private@example.com" not in str(raised.value) + caplog.text

    # A new driver reuses the checkpoint; approval persistence is retried, not the model/tool.
    waiting = _driver(graph, executor, store)(claimed, _Scope())
    recovered = graph.get_state(_CONFIG)
    assert waiting.termination_reason == "waiting_approval"
    assert not waiting.done
    assert len(store.rows) == 1
    assert recovered.values["messages"] == failed.values["messages"]
    assert recovered.next == failed.next
    assert recovered.interrupts == failed.interrupts

    # The exact tool arguments must hash to the same approval during actual tool execution.
    store.approved = True
    completed = _driver(graph, executor, store)(claimed, _Scope())
    assert completed.done and completed.termination_reason == "completed"
    assert len(store.rows) == 1
    assert "outbox:approved-job" in str(graph.get_state(_CONFIG).values["messages"])


def test_partial_legacy_approval_cannot_resume_a_distinct_multi_request_interrupt() -> None:
    store = _ApprovalStore()
    executor = _executor(store)
    executor.stage(action=_ACTION, detail=_DETAIL)
    store.approved = True
    graph = _graph(executor, multiple=True)
    graph.invoke(
        {"messages": [{"role": "user", "content": "Follow up"}]},
        _CONFIG,
        context=StoreOsContext(store_id=StoreId(_STORE)),
    )
    before = graph.get_state(_CONFIG)
    assert before.next and before.interrupts

    with pytest.raises(AgentNodeFailure, match="approval staging"):
        _driver(graph, executor, store)(
            ClaimedRun(run_id=_RUN, run_version=0, status="running"), _Scope()
        )
    after = graph.get_state(_CONFIG)
    assert after.values["messages"] == before.values["messages"]
    assert after.next == before.next
    assert len(store.rows) == 1


def test_staging_failure_prevents_reading_a_resume_signal() -> None:
    graph = _graph(_executor(_ApprovalStore()))
    graph.invoke(
        {"messages": [{"role": "user", "content": "Follow up"}]},
        _CONFIG,
        context=StoreOsContext(store_id=StoreId(_STORE)),
    )
    before = graph.get_state(_CONFIG)
    queried: list[str] = []

    def unavailable(*_args: Any) -> None:
        raise TimeoutError("approval persistence unavailable")

    def decision(_c: ClaimedRun, _s: Any) -> str:
        queried.append("queried")
        return "yes"

    driver = AgentGraphDriver(
        graph=graph,
        context_for=lambda _c, _s: StoreOsContext(store_id=StoreId(_STORE)),
        initial_input=lambda _c, _s: {},
        stage_for=unavailable,
        resume_for=decision,
    )
    with pytest.raises(AgentNodeFailure, match="approval staging"):
        driver(ClaimedRun(run_id=_RUN, run_version=0, status="running"), _Scope())
    assert queried == []
    assert graph.get_state(_CONFIG).values == before.values
