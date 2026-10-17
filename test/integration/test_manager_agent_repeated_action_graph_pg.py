"""Real tool policy -> durable third choice -> canonical handover -> PG END and stop CAS."""

import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from src.application.run_context import RunContextResolver
from src.application.use_cases.manager_agent_action_choices import ManagerAgentActionChoices
from src.application.use_cases.manager_agent_followups import ManagerAgentFollowups
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import PermissionDenied
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_operational_runner import ManagerAgentOperationalGraphRunner
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    OperationalTerminalMiddleware,
)
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.tools.manager_case_followups import build_manager_case_tools
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import ClaimedRun, PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
from src.infrastructure.persistence.manager_agent_action_choices import (
    PostgresManagerAgentActionChoices,
)
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import count
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.models import ScriptedChatModel, final_message
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = [pytest.mark.integration, pytest.mark.security]


def test_actual_first_two_actions_third_handler_zero_terminal_end_and_outer_stop_cas(followup_env):
    value, context = followup_env, followup_env["context"]
    scope, admin, app = value["scope"], value["env"]["admin"], value["env"]["app"]
    value["tools"].schedule_check(
        context,
        value["case_id"],
        datetime.now(UTC) + timedelta(seconds=360),
        "previous-real-promise",
    )
    assert count(value, "agent_wakeup_commitments", "status='active'") == 1
    resolver = RunContextResolver(
        run_store=PostgresRunStateStore(app), staged_admission=frozenset({"mgr01"})
    )
    choices = ManagerAgentActionChoices(
        PostgresManagerAgentActionChoices(app, followups=value["tools"])
    )
    setup = build_graph_checkpointer(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
        ),
        require_durable=True,
        run_setup=True,
    )
    setup.conn.close()
    savers, graphs, handlers = [], [], []
    model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                id=f"saved-business-choice-{index}",
                tool_calls=[
                    {
                        "name": "record_result",
                        "args": {"summary": f"실제 원천 확인 {index}"},
                        "id": f"business-call-{index}",
                    }
                ],
            )
            for index in range(3)
        ]
        + [final_message("추가 provider 호출 금지")],
    )

    def resolve(claim, current_scope):
        return resolver.resolve(
            claim.run_id,
            current_scope,
            lease_owner=claim.lease_owner,
            run_version=claim.run_version,
        )

    def active(ctx):
        assert (
            resolve(
                ClaimedRun(ctx.identity.run_id, ctx.run_version, "running", ctx.lease_owner), scope
            )
            == ctx
        )

    def factory(ctx, guard, probe):
        saver = build_graph_checkpointer(
            os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos"),
            tenant_id=scope.tenant_id,
            require_durable=True,
            run_setup=False,
        )
        savers.append(saver)
        service = ManagerAgentFollowups(
            value["tools"], assert_current=value["sources"].assert_current
        )

        def record_result(*args):
            handlers.append(args)
            return service.record_result(*args)

        tools = build_manager_case_tools(SimpleNamespace(record_result=record_result), context=ctx)

        def choose(name, arguments, selection_id, call_id):
            outcome = choices.choose(
                ctx,
                tool_name=name,
                arguments=arguments,
                selection_id=selection_id,
                tool_call_id=call_id,
            )
            return (
                {
                    "status": "needs_takeover",
                    "result_ref": outcome.result_ref,
                    "case_version": outcome.case_version,
                }
                if outcome.handed_over
                else None
            )

        policy = StaticToolPolicyGateway(
            quota=PostgresToolQuotaEnforcer(app),
            audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app)),
        )
        graph = create_agent(
            model=model,
            tools=[tool for tool in tools if tool.name == "record_result"],
            context_schema=StoreOsContext,
            middleware=[
                OperationalTerminalMiddleware(probe),
                RunAuthorityMiddleware(assert_runnable=guard),
                ManagerServiceToolMiddleware(ctx=ctx, gateway=policy, authorized_choice=choose),
            ],
            checkpointer=saver,
        )
        graphs.append(graph)
        return graph

    runner = ManagerAgentOperationalGraphRunner(
        graph_factory=factory,
        resolve_context=resolve,
        runtime_context_for=lambda ctx: StoreOsContext(StoreId(ctx.identity.store_id)),
        operational_sources=value["sources"],
        followups=value["tools"],
        output=SimpleNamespace(
            prior_output=lambda _: None,
            publish_final=lambda *_: pytest.fail("handover output republished"),
        ),
        assert_run_lease=active,
        deadline_monotonic=lambda: 900,
        now_monotonic=lambda: 0,
    )
    claim = ClaimedRun(context.identity.run_id, context.run_version, "running", context.lease_owner)
    try:
        result = runner(claim, scope)
        assert result.done and result.termination_reason == "cancelled"
        assert len(model.calls) == 3 and len(handlers) == 2
        receipt = value["tools"].terminal_receipt(context)
        assert receipt and receipt.action == "handover" and receipt.own_run_stop
        assert receipt.tool_call_id.startswith("repeated-action:")
        assert count(value, "agent_manager_case_tool_receipts", "action='record_result'") == 2
        assert (
            count(value, "agent_manager_case_tool_receipts", "action='handover' AND terminal") == 1
        )
        assert count(value, "agent_wakeup_commitments", "status='active'") == 0
        assert_decision_ledger_absent(value["env"]["admin"])
        state = graphs[-1].get_state(
            {"configurable": {"thread_id": checkpoint_thread_id(scope.tenant_id, claim.run_id)}}
        )
        assert state.created_at and not state.next and not state.tasks
        with pytest.raises(PermissionDenied):
            value["sources"].assert_current(context)
        row = admin.execute(
            "SELECT status,run_version,stop_requested_run_version FROM graph_runs WHERE run_id=%s",
            (claim.run_id,),
        ).fetchone()
        assert row == {
            # Canonical control lets the leased step finish. The exact stop
            # marker blocks fresh execution before outer cancellation consumes it.
            "status": "running",
            "run_version": claim.run_version + 1,
            "stop_requested_run_version": claim.run_version,
        }
        queue = PostgresRunQueue(app)
        assert queue.consume_stop_request(
            claim.run_id, scope, worker_id=claim.lease_owner, run_version=claim.run_version
        )
        assert not queue.consume_stop_request(
            claim.run_id, scope, worker_id=claim.lease_owner, run_version=claim.run_version
        )
        assert admin.execute(
            "SELECT status,termination_reason,run_version,lease_owner,stop_consumed_at IS NOT NULL "
            "AS stop_consumed FROM graph_runs WHERE run_id=%s",
            (claim.run_id,),
        ).fetchone() == {
            "status": "cancelled",
            "termination_reason": "cancelled",
            "run_version": claim.run_version + 3,
            "lease_owner": None,
            "stop_consumed": True,
        }
        assert (
            admin.execute(
                "SELECT count(*) AS n FROM graph_checkpoints WHERE run_id=%s "
                "AND event_name='runtime.stop.cancelled'",
                (claim.run_id,),
            ).fetchone()["n"]
            == 1
        )
        assert queue.claim_due("next-worker", scope) == ()
        assert len(model.calls) == 3 and len(handlers) == 2
    finally:
        for saver in savers:
            if not saver.conn.closed:
                saver.conn.close()
