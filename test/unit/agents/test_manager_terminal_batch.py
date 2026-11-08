"""A verified terminal receipt closes sibling calls without weakening ordinary denials."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from src.domain.entities.manager_agent_followup import ManagerAgentCaseToolReceipt
from src.domain.errors import PermissionDenied
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    OperationalTerminalMiddleware,
)

from test.unit.agents.test_manager_operational_runner import fixture


@pytest.mark.parametrize("deep", [False, True])
def test_terminal_question_and_following_denial_reach_durable_end_without_calls(deep):
    runner, claimed, scope, model, tools, published, graphs, _, _ = fixture(
        terminal=True,
        ask_owner=True,
        own_stop=True,
        terminal_batch=True,
        deep=deep,
    )
    outcome = runner(claimed, scope)
    assert outcome.done and outcome.event_name == "manager.operational_terminal"
    assert outcome.termination_reason == "cancelled"
    assert len(model.calls) == 1 and tools == ["finish"] and published == []
    snapshot = graphs[0].get_state(
        {
            "configurable": {
                "thread_id": checkpoint_thread_id(scope.tenant_id, claimed.run_id),
            }
        }
    )
    assert snapshot.created_at and not snapshot.next and not snapshot.tasks
    skipped = next(
        m
        for m in snapshot.values["messages"]
        if getattr(m, "tool_call_id", None) == "after-terminal"
    )
    assert skipped.status == "error" and '"status":"not_executed"' in skipped.content


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("timing", ["before_handler", "during_handler", "absent", "other_error"])
def test_only_verified_terminal_permission_denial_can_become_a_skipped_tool(asynchronous, timing):
    receipt = Mock(spec=ManagerAgentCaseToolReceipt)
    current = [receipt if timing == "before_handler" else None]
    calls = []
    middleware = OperationalTerminalMiddleware(lambda: current[0])
    request = SimpleNamespace(tool_call={"id": "sibling", "name": "record_result"})

    def handler(_):
        calls.append("handler")
        if timing != "absent":
            current[0] = receipt
        if timing == "other_error":
            raise RuntimeError("independent failure must remain visible")
        raise PermissionDenied("Case is closed")

    async def async_handler(value):
        return handler(value)

    def invoke():
        if asynchronous:
            return asyncio.run(middleware.awrap_tool_call(request, async_handler))
        return middleware.wrap_tool_call(request, handler)

    if timing in {"absent", "other_error"}:
        with pytest.raises(PermissionDenied if timing == "absent" else RuntimeError):
            invoke()
    else:
        result = invoke()
        assert result.tool_call_id == "sibling" and result.name == "record_result"
        assert result.status == "error" and '"status":"not_executed"' in result.content
    assert calls == ([] if timing == "before_handler" else ["handler"])
