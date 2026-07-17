"""기본 capability driver — write=waiting_approval / read=done (PLAN_38 F-D-3 6.4 회귀).

OODA placeholder는 무조건 done=True였다. capability 그래프로 교체 후 write는 park(durable HITL),
read는 즉시 done임을 실 PG로 검증한다. State Plane PG 필요(미가용 시 skip).
"""

import json
import uuid

import pytest
from src.application.capability_tick import CapabilityTickService
from src.application.run_context import RunContextResolver
from src.domain.interfaces.ports import Observation, ToolResult
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.observability.runtime_trace import PostgresTrajectoryStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.graph_driver import build_capability_driver

from test.builders import make_identity, make_model_usage, make_policy
from test.fakes import FakeSensor

pytestmark = [pytest.mark.integration]

_BUDGET = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 200_000,
    "max_output_tokens": 40_000,
    "max_cost_krw": 5_000,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}


class _Provider:
    """allowed_tools를 채운 PolicyProvider(StaticPolicyProvider는 deny-all이라 park 검증 불가)."""

    def __init__(self, allowed_tools):
        self._allowed = allowed_tools

    def snapshot_for(self, identity):
        return make_policy(
            tenant_id=identity.tenant_id,
            allowed_tools=self._allowed,
            provider_allowlist=("openai",),
            budget_caps=_BUDGET,
        )


def _model_output(payload):
    candidates = payload["input"]["candidate_tools"]
    name = candidates[0]["name"] if candidates else None
    arguments = {"query": "지원사업"} if name == "okf_search" else {}
    return json.dumps(
        {
            "action": "USE_TOOL" if name else "NO_ACTION",
            "tool_name": name,
            "arguments": arguments,
            "evidence_refs": [],
            "reason": "typed test decision",
            "uncertainty": "low",
        }
    )


class _Execution:
    supported_tools = ("okf_search",)

    def execute(self, call, scope, *, context=None, decision=None):
        return ToolResult(call.tool_call_id, True, payload_ref="okf-search:test")


def _driver(signals, conn_factory, *, runtime_tracer=None):
    service = CapabilityTickService(
        sensor=FakeSensor(
            Observation(
                capability="mon03",
                summary_ref="state:mon03-observation",
                signals=signals,
            )
        ),
        model_gateway=StaticModelGateway(
            provider=lambda payload: (_model_output(payload), make_model_usage()),
            provider_name="openai", model_name="claude",
        ),
        tool_policy=StaticToolPolicyGateway(),
    )
    ctx_resolver = RunContextResolver(run_store=PostgresRunStateStore(conn_factory))
    return build_capability_driver(
        service=service,
        ctx_resolver=ctx_resolver,
        conn_factory=conn_factory,
        tool_execution_registry=_Execution(),
        runtime_tracer=runtime_tracer,
    )


def _seed(conn_factory, scope, allowed_tools, *, capability: str = "mon03") -> str:
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=scope.tenant_id,
        run_id=run_id,
        actor_id=str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"storeos:platform-service-account:{scope.tenant_id}",
            )
        ),
        auth_type="platform_service_account",
    )
    policy = _Provider(allowed_tools).snapshot_for(identity)
    PostgresRunStateStore(conn_factory).create(
        identity,
        policy,
        scope,
        capability=capability,
    )
    return run_id


def test_write_run_parks_waiting_approval(seed_tenants, app_conn_factory):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = _seed(app_conn_factory, scope, {"propose_x": "R2"})
    driver = _driver(
        {"source": "state:proposal_inputs", "row_count": "1"},
        app_conn_factory,
    )
    outcome = driver(ClaimedRun(run_id=run_id, run_version=0, status="created"), scope)
    assert outcome.done is False  # 회귀: OODA는 done=True였음
    assert outcome.termination_reason == "waiting_approval"


def test_read_run_completes(seed_tenants, app_conn_factory):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = _seed(app_conn_factory, scope, {"okf_search": "R1"})
    driver = _driver({"source": "state:knowledge", "row_count": "1"}, app_conn_factory)
    outcome = driver(ClaimedRun(run_id=run_id, run_version=0, status="created"), scope)
    assert outcome.done is True  # read는 즉시 완료(starvation 없음)


def test_default_read_run_persists_active_runtime_trajectory(seed_tenants, app_conn_factory):
    from src.infrastructure.composition import build_active_runtime_tracer

    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_store = PostgresRunStateStore(app_conn_factory)
    run_id = _seed(
        app_conn_factory,
        scope,
        {"okf_search": "R1"},
        capability="mon03",
    )
    driver = _driver(
        {"source": "state:knowledge", "row_count": "1"},
        app_conn_factory,
        runtime_tracer=build_active_runtime_tracer(
            app_conn_factory,
            run_store=run_store,
        ),
    )

    outcome = driver(ClaimedRun(run_id=run_id, run_version=0, status="created"), scope)
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    names = tuple(
        event.event_name
        for event in trajectory.list_run(
            tenant_id=scope.tenant_id,
            run_id=run_id,
        )
    )

    assert outcome.done
    assert names == (
        "agent.run",
        "agent.step",
        "privacy.policy_decision",
        "redaction.apply",
        "model.turn",
        "output.sanitize",
        "eval.sample_decision",
        "tool.call",
        "driver.call",
        "trace.persist",
    )
    assert trajectory.coverage_for_run(
        tenant_id=scope.tenant_id,
        run_id=run_id,
        terminal_path="sync_success",
    ).complete


def test_default_write_interrupt_persists_approval_trajectory(seed_tenants, app_conn_factory):
    from src.infrastructure.composition import build_active_runtime_tracer

    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_store = PostgresRunStateStore(app_conn_factory)
    run_id = _seed(
        app_conn_factory,
        scope,
        {"propose_x": "R2"},
        capability="mon03",
    )
    driver = _driver(
        {"source": "state:proposal_inputs", "row_count": "1"},
        app_conn_factory,
        runtime_tracer=build_active_runtime_tracer(
            app_conn_factory,
            run_store=run_store,
        ),
    )

    outcome = driver(ClaimedRun(run_id=run_id, run_version=0, status="created"), scope)
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    names = tuple(
        event.event_name
        for event in trajectory.list_run(tenant_id=scope.tenant_id, run_id=run_id)
    )

    assert not outcome.done and outcome.termination_reason == "waiting_approval"
    assert names[-3:] == ("tool.call", "approval.gate", "trace.persist")
    assert trajectory.coverage_for_run(
        tenant_id=scope.tenant_id,
        run_id=run_id,
        terminal_path="interrupt",
    ).complete


def test_outbox_dispatch_is_appended_to_owning_run_trajectory(seed_tenants, app_conn_factory):
    from src.infrastructure.composition import build_active_runtime_tracer

    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = _seed(
        app_conn_factory,
        scope,
        {"notify_send": "R3"},
        capability="mon03",
    )
    tracer = build_active_runtime_tracer(app_conn_factory)
    tracer.record_run(run_id, scope.tenant_id, "agent.run", "run:start")
    outbox = OutboxService(app_conn_factory, trace_hook=tracer.record_outbox)
    outbox.enqueue(
        idempotency_key=f"act:{run_id}",
        job_type="capability_act",
        payload_ref=f"act:{run_id}",
        scope=scope,
    )

    assert outbox.dispatch(scope, lambda _ref: "provider:ok") == 1
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    names = tuple(
        event.event_name
        for event in trajectory.list_run(tenant_id=scope.tenant_id, run_id=run_id)
    )
    assert names == ("agent.run", "outbox.dispatch", "trace.persist")
    assert trajectory.coverage_for_run(
        tenant_id=scope.tenant_id,
        run_id=run_id,
        terminal_path="outbox_success",
    ).complete
