"""기본 capability driver — write=waiting_approval / read=done (PLAN_38 F-D-3 6.4 회귀).

OODA placeholder는 무조건 done=True였다. capability 그래프로 교체 후 write는 park(durable HITL),
read는 즉시 done임을 실 PG로 검증한다. State Plane PG 필요(미가용 시 skip).
"""

import uuid

import pytest
from src.application.capability_tick import CapabilityTickService
from src.application.run_context import RunContextResolver
from src.domain.interfaces.ports import Observation
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.graph_driver import build_capability_driver

from test.builders import make_policy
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


def _driver(signals, allowed_tools, conn_factory):
    service = CapabilityTickService(
        sensor=FakeSensor(Observation(capability="mon03", summary_ref="s", signals=signals)),
        model_gateway=StaticModelGateway(provider=lambda payload: "out"),
        tool_policy=StaticToolPolicyGateway(),
    )
    ctx_resolver = RunContextResolver(
        run_store=PostgresRunStateStore(conn_factory), policy_provider=_Provider(allowed_tools)
    )
    return build_capability_driver(
        service=service, ctx_resolver=ctx_resolver, conn_factory=conn_factory
    )


def _seed(conn_factory, scope) -> str:
    run_id = str(uuid.uuid4())
    PostgresRunStateStore(conn_factory).create(run_id, scope)
    return run_id


def test_write_run_parks_waiting_approval(seed_tenants, app_conn_factory):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = _seed(app_conn_factory, scope)
    driver = _driver(
        {"tool_name": "propose_x", "category": "propose", "tier": "R2"},
        {"propose_x": "R2"},
        app_conn_factory,
    )
    outcome = driver(ClaimedRun(run_id=run_id, run_version=0, status="created"), scope)
    assert outcome.done is False  # 회귀: OODA는 done=True였음
    assert outcome.termination_reason == "waiting_approval"


def test_read_run_completes(seed_tenants, app_conn_factory):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    run_id = _seed(app_conn_factory, scope)
    driver = _driver(
        {"tool_name": "okf_search", "category": "read"}, {"okf_search": "R1"}, app_conn_factory
    )
    outcome = driver(ClaimedRun(run_id=run_id, run_version=0, status="created"), scope)
    assert outcome.done is True  # read는 즉시 완료(starvation 없음)
