"""RUN-02: acknowledge only a durable successful completion, including retry fast path."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from src.infrastructure.agents.tick_driver import AgentGraphDriver, AgentNodeFailure
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.run_queue import ClaimedRun
from typing_extensions import TypedDict

_SCOPE = SimpleNamespace(tenant_id="11111111-1111-4111-8111-111111111111")
_CLAIM = ClaimedRun("22222222-2222-4222-8222-222222222222", 3, "created", "worker-1")


class _State(TypedDict, total=False):
    decision: dict


def _graph(effects, *, fail=False):
    def act(_state):
        decision = interrupt(
            {
                "action_requests": [
                    {"name": EXECUTE_TOOL, "args": {"action": "send", "detail": "approved detail"}}
                ]
            }
        )
        if fail:
            raise RuntimeError("private-provider-error")
        effects.append(decision)
        return {"decision": decision}

    builder = StateGraph(_State)
    builder.add_node("act", act)
    builder.add_edge(START, "act")
    builder.add_edge("act", END)
    return builder.compile(checkpointer=InMemorySaver())


def _driver(graph, bridge):
    return AgentGraphDriver(
        graph=graph,
        context_for=lambda *_: None,
        initial_input=lambda *_: {},
        stage_for=lambda *_: None,
        resume_for=lambda *_: pytest.fail("latest decision reader must not supply an approval"),
        approval_resume=bridge,
    )


def test_ack_is_after_successful_checkpoint_and_retry_does_not_reinvoke():
    effects = []
    graph = _graph(effects)
    bridge = Mock()
    binding = SimpleNamespace(decision="yes")
    bridge.prepare.return_value = None
    driver = _driver(graph, bridge)
    assert driver(_CLAIM, _SCOPE).termination_reason == "waiting_approval"
    assert not bridge.acknowledge.called
    bridge.prepare.return_value = binding
    resumed = replace(_CLAIM, status="resuming", run_version=4)

    def acknowledge(claimed, scope, supplied):
        state = graph.get_state(
            {"configurable": {"thread_id": f"{scope.tenant_id}:{claimed.run_id}"}}
        )
        assert state.created_at and not state.next
        assert claimed is resumed and scope is _SCOPE and supplied is binding
        raise RuntimeError("private-database-error")

    bridge.acknowledge.side_effect = acknowledge
    with pytest.raises(AgentNodeFailure) as caught:
        driver(resumed, _SCOPE)
    assert "private-database-error" not in str(caught.value)
    assert len(effects) == 1
    bridge.acknowledge.side_effect = None
    assert driver(resumed, _SCOPE).termination_reason == "completed"
    assert bridge.acknowledge.call_count == 2
    assert len(effects) == 1


def test_failed_graph_never_acknowledges_approval():
    bridge = Mock()
    graph = _graph([], fail=True)
    driver = _driver(graph, bridge)
    driver(_CLAIM, _SCOPE)
    bridge.prepare.return_value = SimpleNamespace(decision="yes")
    with pytest.raises(AgentNodeFailure):
        driver(replace(_CLAIM, status="resuming"), _SCOPE)
    bridge.acknowledge.assert_not_called()


def test_rejected_decision_can_complete_without_acknowledgement():
    bridge = Mock()
    driver = _driver(_graph([]), bridge)
    driver(_CLAIM, _SCOPE)
    bridge.prepare.return_value = SimpleNamespace(decision="no")
    assert driver(replace(_CLAIM, status="resuming"), _SCOPE).done
    bridge.acknowledge.assert_not_called()


def test_conflicting_binding_stops_before_command_resume():
    effects = []
    bridge = Mock()
    driver = _driver(_graph(effects), bridge)
    driver(_CLAIM, _SCOPE)
    bridge.prepare.side_effect = RuntimeError("private-mismatch")
    with pytest.raises(AgentNodeFailure) as caught:
        driver(replace(_CLAIM, status="resuming"), _SCOPE)
    assert "private-mismatch" not in str(caught.value)
    assert effects == []
    bridge.acknowledge.assert_not_called()


def test_execution_resume_requires_an_acknowledgement_bridge():
    effects = []
    graph = _graph(effects)
    driver = AgentGraphDriver(
        graph=graph,
        context_for=lambda *_: None,
        initial_input=lambda *_: {},
        stage_for=lambda *_: None,
        resume_for=lambda *_: "yes",
    )
    driver(_CLAIM, _SCOPE)
    with pytest.raises(AgentNodeFailure, match="bridge"):
        driver(replace(_CLAIM, status="resuming"), _SCOPE)
    assert effects == []


def test_ack_requires_an_actual_terminal_checkpoint_after_invoke():
    graph = Mock()
    graph.get_state.return_value = SimpleNamespace(next=(), created_at=None, tasks=())
    bridge = Mock()
    bridge.prepare.return_value = SimpleNamespace(decision="yes")
    with pytest.raises(AgentNodeFailure, match="checkpoint"):
        _driver(graph, bridge)(_CLAIM, _SCOPE)
    bridge.acknowledge.assert_not_called()
