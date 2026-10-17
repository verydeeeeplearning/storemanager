"""Full manager composition counts parent choices, never research-child observations."""

import json
import os
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from psycopg.types.json import Jsonb
from src.application.run_context import RunContextResolver
from src.application.use_cases.autonomous_manager_intents import AutonomousManagerIntents
from src.application.use_cases.manager_agent_action_choices import ManagerAgentActionChoices
from src.application.use_cases.manager_memory import ManagerMemoryService
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ModelToolCall
from src.domain.services.checkpoint_safety import checkpoint_thread_id
from src.domain.services.manager_workload_catalog import MANAGER_AGENT_TOOL_NAMES
from src.domain.services.model_token_estimator import estimate_input_tokens
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.agents import manager_agent as agent_assembly
from src.infrastructure.agents.middleware.manager_privacy import protect_manager_checkpointer
from src.infrastructure.composition import config
from src.infrastructure.composition.manager_agent import ManagerAgentServices, _drive_manager_agent
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.kernel.run_queue import ClaimedRun, PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.observability.otel_exporter import OtelTraceExporter
from src.infrastructure.observability.runtime_trace import (
    ActiveRuntimeTracer,
    PostgresTrajectoryStore,
    RuntimeTracePublisher,
)
from src.infrastructure.persistence.manager_agent_action_choices import (
    PostgresManagerAgentActionChoices,
)
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_memory import PostgresManagerMemoryRepository
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.manager_request_window import manager_request_window

from test.builders import make_model_usage
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import count
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = [pytest.mark.integration, pytest.mark.security]

_FULL_MANAGER_CAPS = {
    "max_turns": 40,
    "step_budget": 400,
    "max_input_tokens": 100_000,
    "max_output_tokens_per_call": 512,
    "max_output_tokens": 20_480,
    "max_cost_krw": 10_000,
    "max_no_progress_turns": 20,
    "max_repeated_tool_calls": 30,
}


@pytest.fixture(autouse=True)
def checkpoint_schema(pg_admin, proposed_env, monkeypatch):
    del pg_admin
    saver = build_graph_checkpointer(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
        ),
        require_durable=True,
        run_setup=True,
    )
    saver.conn.close()
    monkeypatch.setattr(
        config,
        "state_db_dsn",
        lambda: os.environ.get(
            "STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos"
        ),
    )
    monkeypatch.setenv("STOREOS_RUN_CHECKPOINTER_SETUP", "0")
    provider = proposed_env[0]._wakeups._runs._policy_provider
    snapshot = provider.snapshot_from_cursor

    def native_snapshot(*args, **kwargs):
        return replace(
            snapshot(*args, **kwargs),
            data_classification_policy_ref="manager-dc-v1",
            budget_caps=dict(_FULL_MANAGER_CAPS),
        )

    # The upcoming real operational allocation freezes the actual DCM-009 policy.
    # The accepted producer's existing snapshot and the gateway checks stay intact.
    monkeypatch.setattr(provider, "snapshot_from_cursor", native_snapshot)


@dataclass
class RecordingGateway(StaticModelGateway):
    requests: list[Any] = field(default_factory=list)
    budgets: list[Any] = field(default_factory=list)

    def complete(self, request, policy, budget):
        self.requests.append(request)
        self.budgets.append(budget)
        return super().complete(request, policy, budget)


def full_services(value):
    env, tools = value["env"], value["tools"]
    wakeups = value["repository"]._wakeups
    return ManagerAgentServices(
        processing=env["processing"],
        sources=tools._work,
        registry=StaticToolRegistry(),
        policies=wakeups._runs._policy_provider,
        access=wakeups._access,
        wakeups=wakeups,
        messages=PostgresManagerAgentMessages(wakeups),
        memory=ManagerMemoryService(
            PostgresManagerMemoryRepository(env["app"]),
            retention_policy_ref="retention:choice-graph:memory",
            retention_seconds=3600,
        ),
        intents=AutonomousManagerIntents(
            value["repository"],
            wakeups._access,
            run_access=wakeups.resolve_access,
            assert_current=wakeups.assert_current,
        ),
        operational_sources=value["sources"],
        followups=tools,
        output=PostgresManagerAgentOperationalOutput(env["app"], sources=value["sources"]),
        action_choices=ManagerAgentActionChoices(
            PostgresManagerAgentActionChoices(env["app"], followups=tools)
        ),
    )


def saved_calls(messages, tool_name):
    return {
        (message.id, call["id"])
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
        if call["name"] == tool_name
    }


@pytest.mark.parametrize(
    ("child_name", "read_name"),
    [
        ("grant-research", "manager_grant_context"),
        ("margin-research", "manager_margin_evidence"),
    ],
)
def test_full_manager_parent_witnesses_exclude_real_research_child_reads(
    followup_env, monkeypatch, child_name, read_name
):
    value, context = followup_env, followup_env["context"]
    env, scope = value["env"], value["scope"]
    app, admin, run_id = env["app"], env["admin"], context.identity.run_id
    services = full_services(value)
    assert context.policy.data_classification_policy_ref == "manager-dc-v1"
    assert dict(context.policy.budget_caps) == _FULL_MANAGER_CAPS
    assert context.control == RunContextResolver._control_from_policy(
        context.policy, "mgr01", reference_only=True
    )
    assert admin.execute(
        "SELECT policy_snapshot->>'data_classification_policy_ref' classification,"
        "policy_snapshot->>'snapshot_hash' policy_hash,"
        "policy_snapshot->'budget_caps' budget_caps FROM graph_runs "
        "WHERE tenant_id=%s AND run_id=%s",
        (scope.tenant_id, run_id),
    ).fetchone() == {
        "classification": context.policy.data_classification_policy_ref,
        "policy_hash": context.policy.snapshot_hash,
        "budget_caps": _FULL_MANAGER_CAPS,
    }
    admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (
            scope.tenant_id,
            Jsonb([context.identity.model_name]),
            Jsonb(list(MANAGER_AGENT_TOOL_NAMES)),
        ),
    )
    # This is a real future promise, written under the accepted CHECK and current lease.
    value["tools"].schedule_check(
        context,
        value["case_id"],
        datetime.now(UTC) + timedelta(seconds=360),
        "full-composition-promise",
    )
    assert count(value, "agent_wakeup_commitments", "status='active'") == 1

    graphs, assemblies, handlers = [], [], []
    actual_builder, actual_read = agent_assembly.build_manager_agent, services.sources.read

    def build(*args, **kwargs):
        graph = actual_builder(*args, **kwargs)
        graphs.append(graph)
        assemblies.append((args[0], kwargs))
        return graph

    def read(identity, current_scope):
        result = actual_read(identity, current_scope)
        handlers.append(identity)
        return result

    monkeypatch.setattr(agent_assembly, "build_manager_agent", build)
    monkeypatch.setattr(services.sources, "read", read)
    arguments = (
        {"business_date": datetime.now(UTC).date().isoformat()}
        if read_name == "manager_margin_evidence"
        else {}
    )

    def observation():
        return (ModelToolCall(name=read_name, arguments=dict(arguments), call_id=str(uuid4())),)

    responses = [
        ("", observation()),
        (
            "",
            (
                ModelToolCall(
                    name="task",
                    arguments={
                        "description": "연결된 매장 근거를 조회하고 미확인 사항을 보고합니다.",
                        "subagent_type": child_name,
                    },
                    call_id=str(uuid4()),
                ),
            ),
        ),
        ("", observation()),
        ("", observation()),
        ("", observation()),
        ("원천 조회 결과와 미확인 사항을 주 에이전트에 전달합니다.", ()),
        ("", observation()),
        ("", observation()),
    ]
    calls, input_estimates = [], []
    expected_choices = [0, 1, 1, 1, 1, 1, 1, 2]
    expected_handlers = [0, 1, 1, 2, 3, 4, 4, 5]

    def provider(payload):
        index = len(calls)
        assert index < len(responses), "provider executed after the canonical handover"
        calls.append(payload)
        # Admission precedes the server-only sampling envelope; measure its real input.
        assert not any(key.startswith("_model_") for key in gateway.requests[-1].raw_payload)
        admitted = {key: item for key, item in payload.items() if not key.startswith("_model_")}
        version, estimated = estimate_input_tokens(admitted)
        input_estimates.append((version, estimated))
        budget = gateway.budgets[-1]
        assert budget == context.control.token_budget
        assert 0 < estimated <= budget.max_input_tokens == _FULL_MANAGER_CAPS["max_input_tokens"]
        assert budget.max_output_tokens == _FULL_MANAGER_CAPS["max_output_tokens_per_call"]
        assert budget.max_cost_krw == _FULL_MANAGER_CAPS["max_cost_krw"]
        assert payload["_model_max_tokens"] == budget.max_output_tokens
        assert payload["tools"] == list(gateway.requests[-1].tool_schemas)
        assert (
            admin.execute(
                "SELECT count(*) n FROM agent_manager_action_choices "
                "WHERE tenant_id=%s AND run_id=%s",
                (scope.tenant_id, run_id),
            ).fetchone()["n"]
            == expected_choices[index]
        )
        assert len(handlers) == expected_handlers[index]
        names = {schema["function"]["name"] for schema in gateway.requests[-1].tool_schemas}
        if 2 <= index <= 5:
            assert read_name in names and "task" not in names and "record_result" not in names
        else:
            assert {read_name, "task", "record_result"} <= names
        text, tool_calls = responses[index]
        return (
            text,
            make_model_usage(
                model_name=context.identity.model_name, input_tokens=32, output_tokens=16
            ),
            tool_calls,
        )

    gateway = RecordingGateway(
        provider=provider,
        provider_name="anthropic",
        model_name=context.identity.model_name,
        budget_ledger=PostgresModelBudgetLedger(app),
    )
    run_store = PostgresRunStateStore(app)
    resolver = RunContextResolver(run_store=run_store, staged_admission=frozenset({"mgr01"}))
    trajectory = PostgresTrajectoryStore(app)
    tracer = ActiveRuntimeTracer(
        publisher=RuntimeTracePublisher(
            trajectory_store=trajectory, otel_exporter=OtelTraceExporter(tracer=None)
        ),
        trajectory_store=trajectory,
        run_store=run_store,
        conn_factory=app,
    )
    claim = ClaimedRun(run_id, context.run_version, "running", context.lease_owner)
    with manager_request_window(900):
        result = _drive_manager_agent(
            services,
            app,
            claimed=claim,
            scope=scope,
            resolver=resolver,
            gateway=gateway,
            tracer=tracer,
            initial_context=resolver.resolve(
                run_id, scope, lease_owner=claim.lease_owner, run_version=claim.run_version
            ),
        )
    assert result.done and result.termination_reason == "cancelled"
    assert len(calls) == 8 and len(handlers) == 5
    reservations = admin.execute(
        "SELECT request_id,status,policy_snapshot_hash,estimator_version,reserved_input_tokens,"
        "reserved_output_tokens,actual_input_tokens,actual_output_tokens "
        "FROM model_budget_reservations "
        "WHERE tenant_id=%s AND run_id=%s",
        (scope.tenant_id, run_id),
    ).fetchall()
    assert len(reservations) == len(calls)
    reserved_by_request = {str(row["request_id"]): row for row in reservations}
    for request, (version, estimated) in zip(gateway.requests, input_estimates, strict=True):
        row = reserved_by_request[request.request_id]
        assert (
            row["status"] == "settled"
            and row["policy_snapshot_hash"] == context.policy.snapshot_hash
        )
        assert row["estimator_version"] == version and row["reserved_input_tokens"] == estimated
        assert row["reserved_output_tokens"] == _FULL_MANAGER_CAPS["max_output_tokens_per_call"]
        assert row["actual_input_tokens"] == 32 and row["actual_output_tokens"] == 16
    assert len(graphs) == 1
    container, assembly = assemblies[0]
    parent_read = next(tool for tool in container.retrieval_tools if tool.name == read_name)
    [child_read] = assembly["subagent_tools"][child_name]
    assert parent_read is not child_read

    # Reopen the same tenant-bound durable saver after the production driver closes it.
    saver = build_graph_checkpointer(
        os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos"),
        tenant_id=scope.tenant_id,
        require_durable=True,
        run_setup=False,
    )
    try:
        graphs[0].checkpointer = protect_manager_checkpointer(saver)
        thread = {"configurable": {"thread_id": checkpoint_thread_id(scope.tenant_id, run_id)}}
        state = graphs[0].get_state(thread)
        assert state.created_at and not state.next and not state.tasks
        parent_calls = saved_calls(state.values["messages"], read_name)
        assert len(parent_calls) == 3 and all(selection for selection, _ in parent_calls)
        child_calls = {
            pair
            for checkpoint in saver.list(thread)
            if checkpoint.config["configurable"].get("checkpoint_ns")
            for pair in saved_calls(
                checkpoint.checkpoint["channel_values"].get("messages", ()), read_name
            )
        } - parent_calls
        assert len(child_calls) == 3 and all(selection for selection, _ in child_calls)
    finally:
        saver.conn.close()
    choices = admin.execute(
        "SELECT selection_id,tool_call_id,handed_over,signature_hash,handover_receipt_id "
        "FROM agent_manager_action_choices WHERE tenant_id=%s AND run_id=%s ORDER BY sequence",
        (scope.tenant_id, run_id),
    ).fetchall()
    assert [(row["handed_over"]) for row in choices] == [False, False, True]
    assert len({row["signature_hash"] for row in choices}) == 1
    assert {(row["selection_id"], row["tool_call_id"]) for row in choices} == parent_calls
    assert not {call for _, call in child_calls} & {row["tool_call_id"] for row in choices}
    audit = [
        json.loads(row["diff_ref"])
        for row in admin.execute(
            "SELECT diff_ref FROM audit_log WHERE tenant_id=%s "
            "AND action='tool_policy.record_result'",
            (scope.tenant_id,),
        ).fetchall()
    ]
    reads = [
        entry
        for entry in audit
        if entry.get("run_id") == run_id and entry.get("tool_name") == read_name
    ]
    source_reads = [
        entry
        for entry in reads
        if entry.get("result_ref", "").startswith("state:manager-work-context:")
    ]
    assert len(reads) == 6 and len(source_reads) == 5
    assert all(entry["success"] == "True" for entry in reads)
    assert {call for _, call in child_calls} <= {entry["tool_call_id"] for entry in source_reads}
    handovers = [
        entry for entry in reads if entry["result_ref"].startswith("ref:manager-action-handover:")
    ]
    assert len(handovers) == 1 and handovers[0]["tool_call_id"] == choices[-1]["tool_call_id"]
    receipt = value["tools"].terminal_receipt(context)
    assert receipt and receipt.action == "handover" and receipt.own_run_stop
    assert receipt.receipt_id == str(choices[-1]["handover_receipt_id"])
    assert (
        admin.execute(
            "SELECT lifecycle FROM manager_cases WHERE tenant_id=%s AND case_id=%s",
            (scope.tenant_id, value["case_id"]),
        ).fetchone()["lifecycle"]
        == CaseLifecycle.NEEDS_TAKEOVER.value
    )
    assert count(value, "agent_wakeup_commitments", "status='active'") == 0
    assert_decision_ledger_absent(value["env"]["admin"])
    assert count(value, "agent_manager_operational_outputs") == 0
    with pytest.raises(PermissionDenied):
        value["sources"].assert_current(context)
    assert admin.execute(
        "SELECT status,run_version,stop_requested_run_version FROM graph_runs "
        "WHERE tenant_id=%s AND run_id=%s",
        (scope.tenant_id, run_id),
    ).fetchone() == {
        "status": "running",
        "run_version": claim.run_version + 1,
        "stop_requested_run_version": claim.run_version,
    }
    queue = PostgresRunQueue(app)
    assert queue.consume_stop_request(
        run_id, scope, worker_id=claim.lease_owner, run_version=claim.run_version
    )
    assert not queue.consume_stop_request(
        run_id, scope, worker_id=claim.lease_owner, run_version=claim.run_version
    )
    assert admin.execute(
        "SELECT status,termination_reason FROM graph_runs WHERE tenant_id=%s AND run_id=%s",
        (scope.tenant_id, run_id),
    ).fetchone() == {"status": "cancelled", "termination_reason": "cancelled"}
    assert len(calls) == 8 and len(handlers) == 5
