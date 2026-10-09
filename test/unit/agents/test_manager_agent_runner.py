"""A conversation resumes real graph checkpoints within the same request window."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from langchain.agents import create_agent
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import InvalidValue, RunStopRequested
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_runner import REQUEST_WINDOW_EVENT, ManagerAgentGraphRunner
from src.infrastructure.agents.middleware.guardrails import ModelCallBudget
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.tick_driver import AgentNodeFailure
from src.infrastructure.kernel.run_queue import ClaimedRun

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message

_TENANT = "11111111-1111-4111-8111-111111111111"
_RUN = "22222222-2222-4222-8222-222222222222"
_STORE = "33333333-3333-4333-8333-333333333333"


def runner_fixture(*, turns=9, maximum=400, tool_seconds=0, stop_after_tool=False):
    clock = [0.0]
    deadline = [900.0]
    stopped = [False]
    published, inputs, slices, checks = [], [], [], []
    model = ScriptedChatModel(
        responses=[
            *(tool_call_message("lookup", {}, f"call-{n}") for n in range(turns)),
            final_message("확인을 마쳤습니다."),
        ],
        calls=[],
    )
    saver = InMemorySaver()
    context = make_run_context(
        capability="mgr01",
        tenant_id=_TENANT,
        store_id=_STORE,
        run_id=_RUN,
        lease_owner="graph-worker",
        run_version=0,
    )

    def resolve(_claimed, _scope):
        checks.append("run")
        if stopped[0]:
            raise RunStopRequested("run stopped")
        return context

    @tool
    def lookup() -> str:
        """Return a current store fact."""
        clock[0] += tool_seconds
        stopped[0] = stop_after_tool
        return "ok"

    def source(_context):
        inputs.append("source")
        return "번호 900101-1234567을 가리고 현재 매장을 확인합니다."

    def factory(_context, guard):
        graph = create_agent(
            model=model,
            tools=[lookup],
            middleware=[
                RunAuthorityMiddleware(assert_runnable=guard),
                ModelCallBudget(max_model_calls=maximum),
            ],
            checkpointer=saver,
        )
        original = graph.invoke

        def invoke(*args, **kwargs):
            before = len(model.calls)
            try:
                return original(*args, **kwargs)
            finally:
                slices.append((len(model.calls) - before, args[0], kwargs["durability"]))

        graph.invoke = invoke
        return graph

    messages = SimpleNamespace(
        assert_run_lease=lambda _context: checks.append("lease"),
        published_answer=lambda _context: published[0][1] if published else None,
        publish_answer=lambda ctx, text, call_id: (
            published.append((text, "result-id", call_id)) or "result-id"
        ),
    )
    runner = ManagerAgentGraphRunner(
        graph_factory=factory,
        resolve_context=resolve,
        runtime_context_for=lambda _context: StoreOsContext(StoreId(_STORE)),
        wakeups=SimpleNamespace(
            assert_current=lambda _context: checks.append("source"), load_input=source
        ),
        messages=messages,
        deadline_monotonic=lambda: deadline[0],
        now_monotonic=lambda: clock[0],
        minimum_call_window_seconds=120,
    )
    return (
        runner,
        ClaimedRun(_RUN, 0, "running", lease_owner="graph-worker"),
        SimpleNamespace(tenant_id=_TENANT),
        model,
        inputs,
        slices,
        published,
        clock,
        deadline,
    )


def test_immediate_continuation_uses_four_call_pieces_and_one_initial_source():
    runner, claimed, scope, model, inputs, slices, published, *_ = runner_fixture()
    outcome = runner(claimed, scope)
    assert outcome.done and outcome.termination_reason == "completed"
    assert len(model.calls) == 10 and len(slices) > 1
    assert all(calls <= 4 for calls, _, _ in slices)
    assert inputs == ["source"]
    assert slices[0][1]["files"] and "900101-1234567" not in str(slices[0][1])
    assert all(payload is None for _, payload, _ in slices[1:])
    assert all(durability == "sync" for _, _, durability in slices)
    assert published == [("확인을 마쳤습니다.", "result-id", "final-answer")]


def test_request_window_yields_a_checkpoint_and_next_request_resumes_it():
    runner, claimed, scope, model, inputs, slices, published, clock, deadline = runner_fixture(
        tool_seconds=250
    )
    outcome = runner(claimed, scope)
    assert not outcome.done and outcome.event_name == REQUEST_WINDOW_EVENT
    calls = len(model.calls)
    assert calls > 0 and not published
    deadline[0] = clock[0] + 10_000
    finished = runner(claimed, scope)
    assert finished.done and len(model.calls) == 10 and len(model.calls) > calls
    assert inputs == ["source"] and published


def test_run_model_limit_keeps_budget_exhausted_and_publishes_no_success():
    runner, claimed, scope, model, _, _, published, *_ = runner_fixture(maximum=3)
    outcome = runner(claimed, scope)
    assert outcome.done and outcome.termination_reason == "budget_exhausted"
    assert len(model.calls) == 3 and not published


def test_current_stop_between_calls_is_preserved_and_no_answer_is_published():
    runner, claimed, scope, model, _, _, published, *_ = runner_fixture(stop_after_tool=True)
    with pytest.raises(RunStopRequested):
        runner(claimed, scope)
    assert len(model.calls) == 1 and not published


def test_exhausted_request_window_never_seeds_or_runs_the_graph():
    runner, claimed, scope, model, inputs, slices, published, clock, _ = runner_fixture()
    clock[0] = 800
    outcome = runner(claimed, scope)
    assert not outcome.done and outcome.event_name == REQUEST_WINDOW_EVENT
    assert model.calls == [] and inputs == [] and slices == [] and published == []


def test_recursion_failure_without_a_continuable_checkpoint_stays_a_failure():
    runner, claimed, scope, _, _, _, published, *_ = runner_fixture()

    def fail(*_args, **_kwargs):
        raise GraphRecursionError("broken graph has no checkpoint")

    graph = SimpleNamespace(
        get_graph=lambda: SimpleNamespace(nodes={}),
        get_state=lambda _config: SimpleNamespace(created_at=None, next=(), tasks=()),
        invoke=fail,
    )
    runner = replace(runner, graph_factory=lambda *_args: graph)
    with pytest.raises(AgentNodeFailure):
        runner(claimed, scope)
    assert published == []


def test_an_empty_final_model_message_cannot_be_claimed_as_a_successful_answer():
    runner, claimed, scope, model, _, _, published, *_ = runner_fixture(turns=0)
    model.responses = [final_message("")]
    with pytest.raises(InvalidValue, match="no durable answer"):
        runner(claimed, scope)
    assert published == []


def test_a_prior_answer_is_reused_when_the_graph_has_no_extra_final_text():
    runner, claimed, scope, model, _, _, published, *_ = runner_fixture(turns=0)
    model.responses = [final_message("")]
    published.append(("이미 저장한 답변입니다.", "prior-result", "answer-one"))
    outcome = runner(claimed, scope)
    assert outcome.done and outcome.termination_reason == "completed"
    assert published == [("이미 저장한 답변입니다.", "prior-result", "answer-one")]
