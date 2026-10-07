"""RunContextResolver — 실 PG로 ClaimedRun→RunContext 하이드레이션 (PLAN_38 F-D-2 US-18).

State Plane PG. DB 미가용 시 skip(STOREOS_REQUIRE_PG=1이면 fail).
"""

import uuid

import psycopg
import pytest
from src.application.run_context import RunContextResolver
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider

from test.builders import make_identity

pytestmark = [pytest.mark.integration]


def test_resolve_builds_runcontext_with_real_budget_and_policy(seed_tenants, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    store = PostgresRunStateStore(app_conn_factory)
    run_id = str(uuid.uuid4())
    provider = StaticPolicyProvider()
    seed_identity = make_identity(
        tenant_id=tenant,
        run_id=run_id,
        model_name="gpt-4o-mini",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    pinned = provider.snapshot_for(seed_identity)
    store.create(seed_identity, pinned, scope, capability="mon03")

    resolver = RunContextResolver(run_store=store)
    ctx = resolver.resolve(run_id, scope)

    assert ctx.capability == "mon03"
    assert ctx.policy.tenant_id == scope.tenant_id
    assert ctx.control.token_budget is not None
    assert ctx.control.token_budget.max_input_tokens > 0  # default 0 아님
    assert ctx.control.max_turns > 0
    assert ctx.identity.tenant_id == scope.tenant_id
    assert ctx.identity == seed_identity
    assert ctx.policy == pinned


def test_legacy_nonterminal_run_is_version_unavailable(seed_tenants, app_conn_factory, pg_admin):
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status, capability) "
        "VALUES (%s, %s, 0, 'created', 'mon03')",
        (run_id, tenant),
    )

    resolver = RunContextResolver(run_store=PostgresRunStateStore(app_conn_factory))
    with pytest.raises(VersionUnavailable) as exc:
        resolver.resolve(run_id, scope)

    assert exc.value.failure_class == "version_unavailable"


def test_resolver_binds_claim_version_and_rejects_stale_worker(
    seed_tenants, app_conn_factory, pg_admin
):
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    store = PostgresRunStateStore(app_conn_factory)
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=tenant,
        run_id=run_id,
        model_name="gpt-4o-mini",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    store.create(identity, StaticPolicyProvider().snapshot_for(identity), scope, capability="mon03")
    queue = PostgresRunQueue(app_conn_factory)
    [first] = queue.claim_due("worker-a", scope)
    resolver = RunContextResolver(run_store=store)

    ctx = resolver.resolve(
        run_id,
        scope,
        lease_owner=first.lease_owner,
        run_version=first.run_version,
        model_call_id="graph:decide:1",
    )
    assert (ctx.lease_owner, ctx.run_version, ctx.model_call_id) == (
        "worker-a",
        first.run_version,
        "graph:decide:1",
    )

    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at=now() - interval '1 second' WHERE run_id=%s",
        (run_id,),
    )
    # Expiry recovery now spends a durable outer retry allowance before the
    # successor may claim.  Exercise that transition, then advance only the
    # persisted retry deadline for deterministic test timing.
    assert queue.claim_due("worker-b", scope) == ()
    pg_admin.execute(
        "UPDATE graph_runs SET retry_not_before=now() - interval '1 second' WHERE run_id=%s",
        (run_id,),
    )
    [second] = queue.claim_due("worker-b", scope)
    assert second.run_version > first.run_version
    with pytest.raises(VersionUnavailable, match="stale run claim"):
        resolver.resolve(
            run_id,
            scope,
            lease_owner=first.lease_owner,
            run_version=first.run_version,
            model_call_id="graph:decide:1",
        )


def _create_run_for(tenant: str, store: PostgresRunStateStore, scope: GucTenantScope) -> str:
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=tenant,
        run_id=run_id,
        model_name="gpt-4o-mini",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    store.create(identity, StaticPolicyProvider().snapshot_for(identity), scope, capability="mon03")
    return run_id


@pytest.mark.security
def test_a_scope_of_another_tenant_cannot_resolve_the_run(seed_tenants, app_conn_factory):
    """호출자가 다른 tenant 의 scope 를 내밀어도 그 tenant 의 run 문맥을 복원하지 못한다.

    C7a: 삭제된 `application/context.py` 의 '호출자 입력은 tenant 를 바꾸지 못한다'를 실 저장소
    (app 역할 + RLS)에서 잰다. 단위 시험의 저장소 대역은 scope 를 무시하므로
    이 판정은 여기서만 난다.
    """
    scope_a = GucTenantScope(seed_tenants["tenant_a"])
    scope_b = GucTenantScope(seed_tenants["tenant_b"])
    store = PostgresRunStateStore(app_conn_factory)
    run_id = _create_run_for(seed_tenants["tenant_a"], store, scope_a)
    resolver = RunContextResolver(run_store=store)

    assert resolver.resolve(run_id, scope_a).identity.tenant_id == seed_tenants["tenant_a"]
    with pytest.raises(KeyError):
        resolver.resolve(run_id, scope_b)


@pytest.mark.security
def test_the_frozen_identity_of_a_run_cannot_be_rewritten_to_another_tenant(
    seed_tenants, app_conn_factory, pg_admin
):
    """run 생성 뒤에는 superuser 도 identity 의 tenant 를 바꾸지 못하고, 복원 결과도 그대로다."""
    scope_a = GucTenantScope(seed_tenants["tenant_a"])
    store = PostgresRunStateStore(app_conn_factory)
    run_id = _create_run_for(seed_tenants["tenant_a"], store, scope_a)

    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="immutable"):
        pg_admin.execute(
            "UPDATE graph_runs SET runtime_identity = "
            "jsonb_set(runtime_identity, '{tenant_id}', to_jsonb(%s::text)) WHERE run_id = %s",
            (seed_tenants["tenant_b"], run_id),
        )

    restored = RunContextResolver(run_store=store).resolve(run_id, scope_a)
    assert restored.identity.tenant_id == seed_tenants["tenant_a"]
