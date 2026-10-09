"""Real autonomous bindings and publication surround a fixed-response graph."""

import pytest
from langchain.agents import create_agent
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from src.application.run_context import RunContextResolver
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_runner import ManagerAgentGraphRunner
from src.infrastructure.agents.middleware.guardrails import ModelCallBudget
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_agent_publication_pg import live_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = pytest.mark.integration


def graph_runner(wakeups, env, *, tool_answer=False, mutation=None):
    context = live_context(wakeups, env)
    messages = PostgresManagerAgentMessages(wakeups)
    scope = GucTenantScope(env["access"].tenant_id, env["access"].actor_id, env["access"].role)
    resolver = RunContextResolver(
        run_store=PostgresRunStateStore(env["app"]), staged_admission=frozenset({"mgr01"})
    )
    responses = [final_message("원가 자료를 확인할 수 있습니다.")]
    if tool_answer:
        responses.insert(
            0,
            tool_call_message(
                "manager_answer", {"text": "대화에 확인 결과를 저장했습니다."}, "answer-one"
            ),
        )
    if mutation:
        responses.insert(0, tool_call_message("make_change", {}, "change-one"))
    model = ScriptedChatModel(responses=responses, calls=[])
    saver = InMemorySaver()

    @tool
    def make_change() -> str:
        """Apply the operator's test authority change."""
        if mutation == "membership":
            env["admin"].execute(
                "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
                (env["access"].actor_id,),
            )
        elif mutation == "lease":
            env["admin"].execute(
                "UPDATE graph_runs SET lease_owner='new-worker' WHERE run_id=%s",
                (context.identity.run_id,),
            )
        return "ok"

    def factory(ctx, guard):
        return create_agent(
            model=model,
            tools=[make_change, build_manager_answer_tool(messages, context=ctx)],
            middleware=[
                RunAuthorityMiddleware(assert_runnable=guard),
                ModelCallBudget(max_model_calls=400),
            ],
            checkpointer=saver,
            context_schema=StoreOsContext,
        )

    runner = ManagerAgentGraphRunner(
        graph_factory=factory,
        resolve_context=lambda claimed, bound_scope: resolver.resolve(
            claimed.run_id,
            bound_scope,
            lease_owner=claimed.lease_owner,
            run_version=claimed.run_version,
        ),
        runtime_context_for=lambda ctx: StoreOsContext(StoreId(ctx.identity.store_id)),
        wakeups=wakeups,
        messages=messages,
        deadline_monotonic=lambda: 900.0,
        now_monotonic=lambda: 0.0,
        minimum_call_window_seconds=120,
    )
    claimed = ClaimedRun(context.identity.run_id, 1, "running", lease_owner="graph-worker")
    return runner, claimed, scope, model, messages, context


@pytest.mark.parametrize("tool_answer", [False, True])
def test_tool_or_final_answer_is_committed_once_under_actual_source_run_authority(
    wakeups, env, tool_answer
):
    runner, claimed, scope, model, messages, context = graph_runner(
        wakeups, env, tool_answer=tool_answer
    )
    outcome = runner(claimed, scope)
    assert outcome.done and outcome.termination_reason == "completed"
    result_id = messages.published_answer(context)
    assert result_id
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 1
    )
    before = len(model.calls)
    assert runner(claimed, scope).termination_reason == "completed"
    assert len(model.calls) == before and messages.published_answer(context) == result_id


@pytest.mark.security
@pytest.mark.parametrize(
    "mutation,error", [("membership", PermissionDenied), ("lease", VersionUnavailable)]
)
def test_current_db_authority_change_inside_tool_blocks_next_model_and_answer(
    wakeups, env, mutation, error
):
    runner, claimed, scope, model, _, _ = graph_runner(wakeups, env, mutation=mutation)
    with pytest.raises(error):
        runner(claimed, scope)
    assert len(model.calls) == 1
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_message_publications")
        .fetchone()["n"]
        == 0
    )
