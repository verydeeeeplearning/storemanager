"""Actual agent graph: own terminal tools reach durable END without another provider call."""

import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from langchain_core.messages import SystemMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_agent_followup import ManagerAgentCaseToolReceipt
from src.domain.errors import PermissionDenied, RunStopRequested
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_operational_runner import ManagerAgentOperationalGraphRunner
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    OperationalTerminalMiddleware,
)
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.kernel.run_queue import ClaimedRun

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message


def fixture(
    *,
    terminal=False,
    handover=False,
    forged=False,
    deep=False,
    ask_owner=False,
    own_stop=False,
    terminal_batch=False,
):
    tenant, run_id, store, case_id = (str(uuid4()) for _ in range(4))
    context = make_run_context(
        tenant_id=tenant,
        run_id=run_id,
        store_id=store,
        capability="mgr01",
        lease_owner="graph-worker",
        run_version=1,
    )
    context = replace(
        context,
        identity=replace(
            context.identity,
            authority_context={**context.identity.authority_context, "manager_case_id": case_id},
        ),
    )
    receipt, model_calls, tools, published, graphs, payloads = [None], [], [], [], [], []
    stopped = [False]
    committed = Event()
    clock, deadline = [0.0], [900.0]
    responses = [
        tool_call_message("finish_work", {}, "finish-one"),
        final_message("더 호출하면 안 됩니다."),
    ]
    if not terminal:
        responses = [final_message("현재 자료를 확인했습니다.")]
    if terminal_batch:
        responses[0].tool_calls.append(
            {"name": "record_result", "args": {}, "id": "after-terminal", "type": "tool_call"}
        )
    model = ScriptedChatModel(responses=responses, calls=model_calls)
    saver = InMemorySaver()

    def resolve(_claimed, _scope):
        if stopped[0]:
            raise RunStopRequested("own handover stopped executable run")
        return context

    @tool
    def finish_work() -> str:
        """Perform one canonical terminal mutation."""
        tools.append("finish")
        now = datetime.now(UTC)
        receipt[0] = ManagerAgentCaseToolReceipt(
            str(uuid4()),
            str(uuid4()) if forged else run_id,
            case_id,
            "finish-one",
            "ask_owner" if ask_owner else "handover" if handover else "complete_case",
            1,
            2,
            "result:opaque",
            True,
            1,
            "graph-worker",
            now,
            now + timedelta(days=14),
            own_run_stop=handover or own_stop,
        )
        stopped[0] = handover or own_stop
        committed.set()
        return "처리 기록을 남겼습니다."

    def graph_factory(_ctx, guard, probe):
        @tool
        def record_result() -> str:
            """Revalidate the current Case before writing, as the repository does."""
            assert committed.wait(2)
            guard()
            tools.append("unexpected write")
            return "must not be written"

        builder = create_agent
        options = {}
        if deep:
            from deepagents import create_deep_agent
            from deepagents.backends import StateBackend

            builder = create_deep_agent
            options["backend"] = StateBackend()
        graph = builder(
            model=model,
            tools=[finish_work, record_result] if terminal_batch else [finish_work],
            middleware=[
                OperationalTerminalMiddleware(probe),
                RunAuthorityMiddleware(assert_runnable=guard),
            ],
            checkpointer=saver,
            **options,
        )
        graphs.append(graph)
        original = graph.invoke

        def invoke(payload, *args, **kwargs):
            payloads.append(payload)
            return original(payload, *args, **kwargs)

        graph.invoke = invoke
        return graph

    followups = SimpleNamespace(
        terminal_receipt=lambda ctx: receipt[0], recover_terminal_receipt=lambda ctx: None
    )
    sources = SimpleNamespace(
        assert_current=lambda ctx: None,
        load_input=lambda ctx: "실제 원천 사건 번호 900101-1234567을 가립니다.",
    )
    output = SimpleNamespace(
        prior_output=lambda ctx: published[0][1] if published else None,
        publish_final=lambda ctx, text, call_id: (
            published.append((text, "result:private")) or "result:private"
        ),
    )
    runner = ManagerAgentOperationalGraphRunner(
        graph_factory=graph_factory,
        resolve_context=resolve,
        runtime_context_for=lambda ctx: StoreOsContext(StoreId(store)),
        operational_sources=sources,
        followups=followups,
        output=output,
        assert_run_lease=lambda ctx: None,
        deadline_monotonic=lambda: deadline[0],
        now_monotonic=lambda: clock[0],
        minimum_call_window_seconds=120,
    )
    return (
        runner,
        ClaimedRun(run_id, 1, "running", "graph-worker"),
        SimpleNamespace(tenant_id=tenant),
        model,
        tools,
        published,
        graphs,
        payloads,
        deadline,
    )


@pytest.mark.parametrize("handover", [False, True])
def test_terminal_tool_reaches_actual_checkpoint_end_with_zero_following_provider_calls(handover):
    runner, claimed, scope, model, tools, published, graphs, payloads, _ = fixture(
        terminal=True, handover=handover
    )
    outcome = runner(claimed, scope)
    assert outcome.done and outcome.event_name == "manager.operational_terminal"
    assert outcome.termination_reason == ("cancelled" if handover else "completed")
    assert len(model.calls) == 1 and tools == ["finish"]
    assert published == []
    snapshot = graphs[0].get_state(
        {"configurable": {"thread_id": checkpoint_thread_id(scope.tenant_id, claimed.run_id)}}
    )
    assert snapshot.created_at and not snapshot.next and not snapshot.tasks
    assert isinstance(payloads[0]["messages"][0], SystemMessage)
    assert "900101-1234567" not in payloads[0]["messages"][0].content


def test_nonterminal_final_answer_uses_operational_output_once_without_fake_user_message():
    runner, claimed, scope, model, _, published, _, payloads, _ = fixture()
    assert runner(claimed, scope).done
    assert len(model.calls) == 1
    assert published == [("현재 자료를 확인했습니다.", "result:private")]
    assert isinstance(payloads[0]["messages"][0], SystemMessage)
    assert runner(claimed, scope).done
    assert len(model.calls) == 1 and len(published) == 1


def test_forged_other_run_terminal_receipt_never_grants_end_or_another_model_call():
    runner, claimed, scope, model, *_ = fixture(terminal=True, forged=True)
    with pytest.raises((PermissionDenied, RuntimeError)):
        runner(claimed, scope)
    assert len(model.calls) == 1


def test_insufficient_request_window_runs_no_provider_and_publishes_nothing():
    runner, claimed, scope, model, _, published, _, _, deadline = fixture()
    deadline[0] = 149
    outcome = runner(claimed, scope)
    assert not outcome.done and outcome.termination_reason == "running"
    assert not model.calls and not published


def test_terminal_receipt_at_piece_boundary_resumes_only_explicit_end_hook(monkeypatch):
    from src.infrastructure.agents import manager_operational_runner as module

    monkeypatch.setattr(module, "piece_recursion_limit", lambda graph: 1)
    runner, claimed, scope, model, tools, _, graphs, *_ = fixture(terminal=True, handover=True)
    assert runner(claimed, scope).done
    snapshot = graphs[0].get_state(
        {"configurable": {"thread_id": checkpoint_thread_id(scope.tenant_id, claimed.run_id)}}
    )
    assert snapshot.created_at and not snapshot.next and not snapshot.tasks
    assert len(model.calls) == 1 and tools == ["finish"]


def test_actual_deep_agent_terminal_piece_boundary_skips_builtin_summarization_and_provider(
    monkeypatch,
):
    from src.infrastructure.agents import manager_operational_runner as module

    monkeypatch.setattr(module, "piece_recursion_limit", lambda graph: 1)
    runner, claimed, scope, model, tools, _, graphs, *_ = fixture(
        terminal=True, handover=True, deep=True
    )
    assert runner(claimed, scope).done
    snapshot = graphs[0].get_state(
        {"configurable": {"thread_id": checkpoint_thread_id(scope.tenant_id, claimed.run_id)}}
    )
    assert snapshot.created_at and not snapshot.next and not snapshot.tasks
    assert len(model.calls) == 1 and tools == ["finish"]


@pytest.mark.parametrize("limit", [2, 6])
@pytest.mark.parametrize("handover", [False, True])
def test_verified_terminal_end_on_last_allowed_step_is_not_a_failed_run(
    monkeypatch, limit, handover
):
    from src.infrastructure.agents import manager_operational_runner as module

    monkeypatch.setattr(module, "piece_recursion_limit", lambda graph: limit)
    runner, claimed, scope, model, tools, published, graphs, *_ = fixture(
        terminal=True, handover=handover, deep=True
    )
    outcome = runner(claimed, scope)
    assert outcome.done and outcome.event_name == "manager.operational_terminal"
    assert outcome.termination_reason == ("cancelled" if handover else "completed")
    snapshot = graphs[0].get_state(
        {"configurable": {"thread_id": checkpoint_thread_id(scope.tenant_id, claimed.run_id)}}
    )
    assert snapshot.created_at and not snapshot.next and not snapshot.tasks
    assert len(model.calls) == 1 and tools == ["finish"] and published == []


def test_a_terminal_tool_message_requires_the_independent_end_verifier(monkeypatch):
    from src.infrastructure.agents import manager_operational_runner as module
    from src.infrastructure.agents.tick_driver import AgentGraphDriver, AgentNodeFailure

    def unverified(**kwargs):
        return AgentGraphDriver(**{**kwargs, "verified_terminal_end": lambda: False})

    monkeypatch.setattr(module, "AgentGraphDriver", unverified)
    monkeypatch.setattr(module, "piece_recursion_limit", lambda graph: 2)
    runner, claimed, scope, model, tools, *_ = fixture(terminal=True, deep=True)
    with pytest.raises(AgentNodeFailure, match="GraphRecursionError"):
        runner(claimed, scope)
    assert len(model.calls) == 1 and tools == ["finish"]


@pytest.mark.parametrize("own_stop", [False, True])
def test_ask_owner_uses_exact_stop_evidence_and_no_following_provider_or_tool(own_stop):
    runner, claimed, scope, model, tools, published, graphs, *_ = fixture(
        terminal=True, ask_owner=True, own_stop=own_stop, deep=True
    )
    outcome = runner(claimed, scope)
    assert outcome.termination_reason == ("cancelled" if own_stop else "completed")
    assert len(model.calls) == 1 and tools == ["finish"] and published == []
    snapshot = graphs[0].get_state(
        {"configurable": {"thread_id": checkpoint_thread_id(scope.tenant_id, claimed.run_id)}}
    )
    assert not snapshot.next and not snapshot.tasks


class HardExit(BaseException):
    pass


def hard_exit_fixture(*, pending_tools=True, action="complete_case", bad_hash=False, deep=False):
    tenant, run_id, store, case_id = (str(uuid4()) for _ in range(4))
    context = make_run_context(
        tenant_id=tenant,
        run_id=run_id,
        store_id=store,
        capability="mgr01",
        lease_owner="first-worker",
        run_version=1,
    )
    context = replace(
        context,
        identity=replace(
            context.identity,
            authority_context={
                **context.identity.authority_context,
                "manager_case_id": case_id,
            },
        ),
    )
    current_context, receipt, calls, tools, graphs, published = [context], [None], [], [], [], []
    args = {} if action == "complete_case" else {"question": "원래 조건을 확인해 주세요."}
    message = tool_call_message(action, args, "committed-call")
    model = ScriptedChatModel(
        responses=[message, final_message("호출하면 안 됩니다.")], calls=calls
    )
    saver = InMemorySaver()
    canonical_args = (
        {} if action == "complete_case" else {**args, "conflicting_instructions": False}
    )
    digest = hashlib.sha256(
        json.dumps(
            {"action": action, "case_id": case_id, "arguments": canonical_args},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
    ).hexdigest()

    def commit():
        tools.append(action)
        now = datetime.now(UTC)
        receipt[0] = ManagerAgentCaseToolReceipt(
            str(uuid4()),
            run_id,
            case_id,
            "committed-call",
            action,
            1,
            2,
            "result:committed",
            True,
            1,
            "first-worker",
            now,
            now + timedelta(days=14),
            arguments_sha256="0" * 64 if bad_hash else digest,
            result_lifecycle="resolved" if action == "complete_case" else "needs_takeover",
        )
        if pending_tools:
            raise HardExit("process exits after database commit before tool checkpoint")
        return json.dumps({"case_version": 2, "lifecycle": receipt[0].result_lifecycle})

    @tool
    def complete_case() -> str:
        """Commit canonical completion before a possible hard exit."""
        return commit()

    @tool
    def ask_owner(question: str, conflicting_instructions: bool = False) -> str:
        """Commit a canonical private question before a possible hard exit."""
        return commit()

    def active(_ctx):
        if receipt[0] is not None:
            raise PermissionDenied("ordinary guard rejects a terminal Case")

    def terminal(ctx):
        if receipt[0] is not None and ctx.run_version == 1:
            return receipt[0]
        return None

    def recover(ctx):
        assert ctx.run_version == current_context[0].run_version
        assert ctx.lease_owner == current_context[0].lease_owner
        return receipt[0] if ctx.run_version > 1 else None

    def build(_ctx, guard, probe):
        def terminal_hook():
            value = probe()
            if value is not None and not pending_tools and current_context[0].run_version == 1:
                raise HardExit("process exits after tools checkpoint before END")
            return value

        builder, options = create_agent, {}
        if deep:
            from deepagents import create_deep_agent
            from deepagents.backends import StateBackend

            builder, options = create_deep_agent, {"backend": StateBackend()}
        graph = builder(
            model=model,
            tools=[complete_case, ask_owner],
            middleware=[
                OperationalTerminalMiddleware(terminal_hook),
                RunAuthorityMiddleware(assert_runnable=guard),
            ],
            checkpointer=saver,
            **options,
        )
        graphs.append(graph)
        return graph

    runner = ManagerAgentOperationalGraphRunner(
        graph_factory=build,
        resolve_context=lambda claim, scope: current_context[0],
        runtime_context_for=lambda ctx: StoreOsContext(StoreId(store)),
        operational_sources=SimpleNamespace(
            assert_current=active, load_input=lambda ctx: "정본 접수 업무"
        ),
        followups=SimpleNamespace(terminal_receipt=terminal, recover_terminal_receipt=recover),
        output=SimpleNamespace(
            prior_output=lambda ctx: None, publish_final=lambda *args: published.append(args)
        ),
        assert_run_lease=active,
        deadline_monotonic=lambda: 900.0,
        now_monotonic=lambda: 0.0,
    )
    return (
        runner,
        current_context,
        SimpleNamespace(tenant_id=tenant),
        model,
        tools,
        graphs,
        published,
        build,
    )


@pytest.mark.parametrize("pending_tools", [True, False])
@pytest.mark.parametrize("action", ["complete_case", "ask_owner"])
@pytest.mark.parametrize("deep", [False, True])
def test_new_claim_recovers_committed_terminal_hard_exit_to_durable_end_without_calls(
    pending_tools, action, deep
):
    runner, contexts, scope, model, tools, graphs, published, build = hard_exit_fixture(
        pending_tools=pending_tools,
        action=action,
        deep=deep,
    )
    first = ClaimedRun(contexts[0].identity.run_id, 1, "running", "first-worker")
    with pytest.raises(HardExit):
        runner(first, scope)
    assert len(model.calls) == 1 and tools == [action]
    contexts[0] = replace(contexts[0], run_version=2, lease_owner="new-worker")
    runner = replace(runner, terminal_graph_factory=build)
    outcome = runner(ClaimedRun(first.run_id, 2, "running", "new-worker"), scope)
    assert outcome.done and outcome.termination_reason == "completed"
    assert len(model.calls) == 1 and tools == [action] and not published
    state = graphs[-1].get_state(
        {"configurable": {"thread_id": checkpoint_thread_id(scope.tenant_id, first.run_id)}}
    )
    assert state.created_at and not state.next and not state.tasks
    assert runner(ClaimedRun(first.run_id, 2, "running", "new-worker"), scope).done
    assert len(model.calls) == 1 and tools == [action]


@pytest.mark.parametrize("bad_hash,parallel", [(True, False), (False, True)])
def test_new_claim_refuses_unproved_pending_tools_without_executing_any_call(bad_hash, parallel):
    runner, contexts, scope, model, tools, graphs, published, build = hard_exit_fixture(
        bad_hash=bad_hash,
    )
    first = ClaimedRun(contexts[0].identity.run_id, 1, "running", "first-worker")
    with pytest.raises(HardExit):
        runner(first, scope)
    before = list(tools)
    if parallel:
        config = {
            "configurable": {
                "thread_id": checkpoint_thread_id(scope.tenant_id, first.run_id),
            }
        }
        saved = graphs[-1].get_state(config).values["messages"][-1]
        conflicting = saved.model_copy(
            update={
                "tool_calls": [
                    *saved.tool_calls,
                    {
                        "name": "complete_case",
                        "args": {},
                        "id": "other-call",
                        "type": "tool_call",
                    },
                ]
            }
        )
        # A checkpoint with additional unfinished work has no single-result proof.
        graphs[-1].update_state(config, {"messages": [conflicting]}, as_node="model")
    contexts[0] = replace(contexts[0], run_version=2, lease_owner="new-worker")
    runner = replace(runner, terminal_graph_factory=build)
    with pytest.raises((PermissionDenied, RuntimeError)):
        runner(ClaimedRun(first.run_id, 2, "running", "new-worker"), scope)
    assert len(model.calls) == 1 and tools == before and not published


def test_new_claim_without_current_terminal_proof_keeps_ordinary_closed_case_guard():
    runner, contexts, scope, model, tools, _, published, build = hard_exit_fixture(deep=True)
    first = ClaimedRun(contexts[0].identity.run_id, 1, "running", "first-worker")
    with pytest.raises(HardExit):
        runner(first, scope)
    contexts[0] = replace(contexts[0], run_version=2, lease_owner="new-worker")
    runner.followups.recover_terminal_receipt = lambda context: None
    runner = replace(runner, terminal_graph_factory=build)
    with pytest.raises(PermissionDenied, match="ordinary guard"):
        runner(ClaimedRun(first.run_id, 2, "running", "new-worker"), scope)
    assert len(model.calls) == 1 and tools == ["complete_case"] and not published
