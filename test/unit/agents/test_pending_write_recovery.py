"""RUN-01: successful task writes are not a durable graph END checkpoint."""

from types import SimpleNamespace

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from src.infrastructure.agents.tick_driver import AgentGraphDriver, AgentNodeFailure
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.run_queue import ClaimedRun
from typing_extensions import TypedDict

_TENANT = "11111111-1111-4111-8111-111111111111"
_RUN = "22222222-2222-4222-8222-222222222222"
_SCOPE = SimpleNamespace(tenant_id=_TENANT)
_CLAIM = ClaimedRun(_RUN, 1, "running", "worker-1")
_CONFIG = {"configurable": {"thread_id": f"{_TENANT}:{_RUN}"}}


class _State(TypedDict):
    value: int


class _FailBeforeNextCheckpoint(InMemorySaver):
    """Inject at the public saver API, after task writes but before checkpoint put."""

    armed = True
    fail_step = 1

    def put(self, config, checkpoint, metadata, new_versions):
        if self.armed and metadata["step"] == self.fail_step:
            self.armed = False
            raise RuntimeError("simulated process loss before successor checkpoint")
        return super().put(config, checkpoint, metadata, new_versions)


@pytest.mark.parametrize(
    "first_result", [{"value": 1}, {}, None], ids=["updated", "empty-result", "no-output"]
)
@pytest.mark.parametrize("has_successor", [True, False], ids=["next-node", "end-boundary"])
def test_committed_task_result_is_settled_without_repeating_the_completed_node(
    first_result, has_successor
):
    calls = []
    acknowledgements = []
    seeds = []

    def first(_state):
        calls.append("first")
        return first_result

    def second(state):
        calls.append("second")
        return {"value": state["value"] + 1}

    builder = StateGraph(_State)
    builder.add_node("first", first)
    builder.add_edge(START, "first")
    if has_successor:
        builder.add_node("second", second)
        builder.add_edge("first", "second")
        builder.add_edge("second", END)
    else:
        builder.add_edge("first", END)
    graph = builder.compile(checkpointer=_FailBeforeNextCheckpoint())

    def initial(*_):
        seeds.append("seed")
        return {"value": 0}

    def acknowledge(*_):
        settled = graph.get_state(_CONFIG)
        assert settled.next == () and settled.tasks == ()
        acknowledgements.append("ack")

    bridge = SimpleNamespace(
        prepare=lambda *_: SimpleNamespace(decision="yes"), acknowledge=acknowledge
    )
    driver = AgentGraphDriver(
        graph=graph, context_for=lambda *_: None, initial_input=initial, approval_resume=bridge
    )
    with pytest.raises(AgentNodeFailure):
        driver(_CLAIM, _SCOPE)
    interrupted_commit = graph.get_state(_CONFIG)
    assert interrupted_commit.next == ()  # This used to be mistaken for graph completion.
    assert interrupted_commit.metadata["source"] == "loop"
    assert len(interrupted_commit.tasks) == 1
    assert interrupted_commit.tasks[0].result == (first_result or {})
    assert calls == ["first"] and acknowledgements == []

    outcome = driver(_CLAIM, _SCOPE)
    assert outcome.termination_reason == "completed"
    assert calls == (["first", "second"] if has_successor else ["first"])
    assert seeds == ["seed"]
    assert acknowledgements == ["ack"]
    assert graph.get_state(_CONFIG).tasks == ()


def test_single_channel_successful_none_result_still_requires_settling():
    calls = []

    def first(_value):
        calls.append("first")
        return None

    def second(_value):
        calls.append("second")
        return 2

    builder = StateGraph(int)
    builder.add_node("first", first)
    builder.add_node("second", second)
    builder.add_edge(START, "first")
    builder.add_edge("first", "second")
    builder.add_edge("second", END)
    graph = builder.compile(checkpointer=_FailBeforeNextCheckpoint())
    driver = AgentGraphDriver(graph=graph, context_for=lambda *_: None, initial_input=lambda *_: 0)
    with pytest.raises(AgentNodeFailure):
        driver(_CLAIM, _SCOPE)
    snapshot = graph.get_state(_CONFIG)
    assert not snapshot.next and len(snapshot.tasks) == 1
    assert snapshot.tasks[0].result is None
    assert driver(_CLAIM, _SCOPE).termination_reason == "completed"
    assert calls == ["first", "second"]
    assert graph.get_state(_CONFIG).values == 2


def test_committed_start_result_recovers_without_reseeding_or_losing_initial_input():
    saver = _FailBeforeNextCheckpoint()
    saver.fail_step = 0
    calls = []
    seeds = []

    def first(state):
        calls.append(state["value"])
        return {"value": state["value"] + 1}

    builder = StateGraph(_State)
    builder.add_node("first", first)
    builder.add_edge(START, "first")
    builder.add_edge("first", END)
    graph = builder.compile(checkpointer=saver)

    def initial(*_):
        seeds.append("seed")
        return {"value": 41}

    driver = AgentGraphDriver(graph=graph, context_for=lambda *_: None, initial_input=initial)
    with pytest.raises(AgentNodeFailure):
        driver(_CLAIM, _SCOPE)
    snapshot = graph.get_state(_CONFIG)
    assert snapshot.metadata["source"] == "input"
    assert snapshot.next == () and len(snapshot.tasks) == 1
    assert snapshot.tasks[0].name == "__start__"
    assert calls == [] and seeds == ["seed"]
    assert driver(_CLAIM, _SCOPE).termination_reason == "completed"
    assert calls == [41] and seeds == ["seed"]
    assert graph.get_state(_CONFIG).values == {"value": 42}


@pytest.mark.parametrize("previous_marker", ["interrupt", "error"])
@pytest.mark.parametrize("has_successor", [True, False], ids=["next-node", "end-boundary"])
def test_successful_resume_or_retry_settles_despite_retained_old_marker(
    previous_marker, has_successor
):
    saver = _FailBeforeNextCheckpoint()
    saver.armed = False
    attempts = []
    effects = []
    seeds = []
    acknowledgements = []
    approved = False

    def first(_state):
        attempts.append("first")
        if previous_marker == "interrupt":
            interrupt(
                {
                    "action_requests": [
                        {
                            "name": EXECUTE_TOOL,
                            "args": {"action": "send", "detail": "frozen approved action"},
                        }
                    ]
                }
            )
        elif len(attempts) == 1:
            raise TimeoutError("temporary failure before first completion")
        effects.append("first")
        return {"value": 1}

    def second(_state):
        effects.append("second")
        return {"value": 2}

    builder = StateGraph(_State)
    builder.add_node("first", first)
    builder.add_edge(START, "first")
    if has_successor:
        builder.add_node("second", second)
        builder.add_edge("first", "second")
        builder.add_edge("second", END)
    else:
        builder.add_edge("first", END)
    graph = builder.compile(checkpointer=saver)
    invoke_configs = []
    checkpoint_reads = []

    def invoke(payload, config, **kwargs):
        # Pinned checkpoint lookup is read-only. Time-travel invoke would repeat first.
        assert "checkpoint_id" not in config["configurable"]
        invoke_configs.append(config)
        return graph.invoke(payload, config, **kwargs)

    def get_state(config):
        checkpoint_reads.append(config)
        return graph.get_state(config)

    def initial(*_):
        seeds.append("seed")
        return {"value": 0}

    def acknowledge(*_):
        assert graph.get_state(_CONFIG).tasks == ()
        acknowledgements.append("ack")

    bridge = SimpleNamespace(
        prepare=lambda *_: SimpleNamespace(decision="yes") if approved else None,
        acknowledge=acknowledge,
    )
    driver = AgentGraphDriver(
        graph=SimpleNamespace(get_state=get_state, invoke=invoke),
        context_for=lambda *_: None,
        initial_input=initial,
        stage_for=lambda *_: None,
        approval_resume=bridge,
    )
    if previous_marker == "interrupt":
        assert driver(_CLAIM, _SCOPE).termination_reason == "waiting_approval"
    else:
        with pytest.raises(AgentNodeFailure):
            driver(_CLAIM, _SCOPE)
    approved = True
    saver.armed = True
    with pytest.raises(AgentNodeFailure):
        driver(_CLAIM, _SCOPE)
    snapshot = graph.get_state(_CONFIG)
    assert snapshot.next == () and len(snapshot.tasks) == 1
    assert snapshot.tasks[0].result == {"value": 1}
    if previous_marker == "interrupt":
        assert snapshot.interrupts
    else:
        assert snapshot.tasks[0].error is not None
    assert effects == ["first"] and acknowledgements == []

    recovered = driver(_CLAIM, _SCOPE)
    assert recovered.termination_reason == "completed"
    assert effects == (["first", "second"] if has_successor else ["first"])
    assert attempts == ["first", "first"]
    assert seeds == ["seed"]
    assert acknowledgements == ["ack"]
    assert any("checkpoint_id" in config["configurable"] for config in checkpoint_reads)
