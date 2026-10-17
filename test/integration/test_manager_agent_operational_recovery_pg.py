"""Authored only: a committed terminal mutation survives a new claim without replay."""

import json
import os
from dataclasses import replace
from datetime import timedelta
from time import sleep
from types import SimpleNamespace

import pytest
from langchain.agents import create_agent
from langchain_core.tools import tool
from src.application.run_context import RunContextResolver
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import PermissionDenied
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_operational_runner import ManagerAgentOperationalGraphRunner
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    OperationalTerminalMiddleware,
)
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.tick_driver import AgentNodeFailure
from src.infrastructure.kernel.run_queue import ClaimedRun, PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.models import ScriptedChatModel, final_message, tool_call_message

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.mark.parametrize("pending_tools", [True, False])
def test_actual_terminal_commit_new_claim_reflects_exact_result_to_pg_end_without_calls(
    followup_env,
    pending_tools,
):
    value, context = followup_env, followup_env["context"]
    admin, scope, executions, published = value["env"]["admin"], value["scope"], [], []
    resolver = RunContextResolver(
        run_store=PostgresRunStateStore(value["env"]["app"]),
        staged_admission=frozenset({"mgr01"}),
    )
    setup = build_graph_checkpointer(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
        ),
        require_durable=True,
        run_setup=True,
    )
    setup.conn.close()
    savers, graphs = [], []
    model = ScriptedChatModel(
        responses=[
            tool_call_message("complete_case", {}, "committed-completion"),
            final_message("재실행하면 안 됩니다."),
        ],
    )

    def factory(ctx, guard, probe):
        saver = build_graph_checkpointer(
            os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos"),
            tenant_id=scope.tenant_id,
            require_durable=True,
            run_setup=False,
        )
        savers.append(saver)

        @tool
        def complete_case() -> str:
            """Record the real accepted completion once before an injected process boundary."""
            executions.append(ctx.run_version)
            result = value["tools"].complete_case(ctx, value["case_id"], "committed-completion")
            if pending_tools:
                raise RuntimeError("injected exit after committed database mutation")
            return json.dumps({"case_version": result.version, "lifecycle": result.lifecycle.value})

        def before_model():
            result = probe()
            if result is not None and not pending_tools and ctx.run_version == context.run_version:
                raise RuntimeError("injected exit before durable END")
            return result

        graph = create_agent(
            model=model,
            tools=[complete_case],
            middleware=[
                OperationalTerminalMiddleware(before_model),
                RunAuthorityMiddleware(assert_runnable=guard),
            ],
            checkpointer=saver,
        )
        graphs.append(graph)
        return graph

    def resolve(claim, current_scope):
        return resolver.resolve(
            claim.run_id,
            current_scope,
            lease_owner=claim.lease_owner,
            run_version=claim.run_version,
        )

    def active(ctx):
        value["sources"].assert_current(ctx)
        actual = resolve(
            ClaimedRun(ctx.identity.run_id, ctx.run_version, "running", ctx.lease_owner), scope
        )
        assert actual == ctx

    runner = ManagerAgentOperationalGraphRunner(
        graph_factory=factory,
        terminal_graph_factory=factory,
        resolve_context=resolve,
        runtime_context_for=lambda ctx: StoreOsContext(StoreId(ctx.identity.store_id)),
        operational_sources=value["sources"],
        followups=value["tools"],
        output=SimpleNamespace(
            prior_output=lambda ctx: None, publish_final=lambda *args: published.append(args)
        ),
        assert_run_lease=active,
        deadline_monotonic=lambda: 900,
        now_monotonic=lambda: 0,
    )
    claimed = ClaimedRun(
        context.identity.run_id, context.run_version, "running", context.lease_owner
    )
    try:
        with pytest.raises(AgentNodeFailure, match=r"\(RuntimeError\)"):
            runner(claimed, scope)
        assert len(model.calls) == 1 and executions == [context.run_version]
        with pytest.raises(PermissionDenied):
            value["sources"].assert_current(context)
        receipt = value["tools"].terminal_receipt(context)
        assert receipt and receipt.arguments_sha256 and receipt.result_lifecycle == "resolved"
        # Only the graph lease expires. The immutable retained operational source,
        # accepted snapshot and receipt are preserved, as after a worker hard exit.
        expired = admin.execute(
            "UPDATE graph_runs SET lease_expires_at=clock_timestamp()-interval '1 second' "
            "WHERE run_id=%s RETURNING lease_expires_at",
            (claimed.run_id,),
        ).fetchone()["lease_expires_at"]
        queue = PostgresRunQueue(value["env"]["app"], lease_seconds=900)
        assert queue.claim_due("terminal-recovery-worker", scope, limit=1) == ()
        held = admin.execute(
            "SELECT r.status,r.run_version,r.lease_owner,r.lease_expires_at,r.stop_requested_at,"
            "r.retry_not_before,r.outer_failure_count,"
            "extract(epoch FROM greatest(r.retry_not_before,w.expires_at)-clock_timestamp()) "
            "AS remaining_seconds FROM graph_runs r JOIN agent_manager_wakeups w "
            "ON w.tenant_id=r.tenant_id AND w.run_id=r.run_id WHERE r.run_id=%s",
            (claimed.run_id,),
        ).fetchone()
        assert held["status"] == "running" and held["outer_failure_count"] == 1
        assert held["run_version"] == claimed.run_version + 1
        assert held["lease_owner"] is None and held["lease_expires_at"] is None
        assert held["stop_requested_at"] is None
        assert held["retry_not_before"] == expired + timedelta(seconds=30)
        assert queue.claim_due("terminal-recovery-worker", scope, limit=1) == ()
        # Respect the real frozen retry delay and let the original 30-second
        # execution input expire naturally. Retained proof alone may finish END.
        assert 0 < held["remaining_seconds"] <= 40
        sleep(float(held["remaining_seconds"]) + 0.05)
        assert admin.execute(
            "SELECT w.expires_at<=clock_timestamp() AS input_expired,"
            "r.outer_failure_count FROM graph_runs r JOIN agent_manager_wakeups w "
            "ON w.tenant_id=r.tenant_id AND w.run_id=r.run_id WHERE r.run_id=%s",
            (claimed.run_id,),
        ).fetchone() == {"input_expired": True, "outer_failure_count": 1}
        [new_claim] = queue.claim_due(
            "terminal-recovery-worker",
            scope,
            limit=1,
        )
        assert new_claim.run_id == claimed.run_id and new_claim.run_version > claimed.run_version
        savers[0].conn.close()
        new_context = resolve(new_claim, scope)
        with pytest.raises(PermissionDenied):
            value["sources"].assert_current(new_context)
        recovered = value["tools"].recover_terminal_receipt(new_context)
        assert recovered == receipt
        result = runner(new_claim, scope)
        assert result.done and result.termination_reason == "completed"
        assert len(model.calls) == 1 and executions == [context.run_version] and not published
        snapshot = graphs[-1].get_state(
            {
                "configurable": {
                    "thread_id": checkpoint_thread_id(scope.tenant_id, claimed.run_id),
                }
            }
        )
        assert snapshot.created_at and not snapshot.next and not snapshot.tasks
        assert (
            admin.execute(
                "SELECT count(*) n FROM agent_manager_case_tool_receipts "
                "WHERE run_id=%s AND terminal",
                (claimed.run_id,),
            ).fetchone()["n"]
            == 1
        )
        with pytest.raises(VersionUnavailable, match="lease"):
            runner(replace(new_claim, lease_owner="forged-recovery-worker"), scope)
        assert len(model.calls) == 1 and executions == [context.run_version]
    finally:
        for saver in savers:
            if not saver.conn.closed:
                saver.conn.close()
