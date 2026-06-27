"""RunContextResolver — 실 PG로 ClaimedRun→RunContext 하이드레이션 (PLAN_38 F-D-2 US-18).

State Plane PG. DB 미가용 시 skip(STOREOS_REQUIRE_PG=1이면 fail).
"""
import uuid

import pytest
from src.application.run_context import RunContextResolver
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider

pytestmark = [pytest.mark.integration]


def test_resolve_builds_runcontext_with_real_budget_and_policy(seed_tenants, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    store = PostgresRunStateStore(app_conn_factory)
    run_id = str(uuid.uuid4())
    store.create(run_id, scope, capability="mon03")

    resolver = RunContextResolver(run_store=store, policy_provider=StaticPolicyProvider())
    ctx = resolver.resolve(run_id, scope)

    assert ctx.capability == "mon03"
    assert ctx.policy.tenant_id == scope.tenant_id
    assert ctx.control.token_budget is not None
    assert ctx.control.token_budget.max_input_tokens > 0  # default 0 아님
    assert ctx.control.max_turns > 0
    assert ctx.identity.tenant_id == scope.tenant_id
