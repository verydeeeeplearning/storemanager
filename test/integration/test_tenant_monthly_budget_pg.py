"""BUD-01: tenant-wide KST-month admission across run and runless ledgers."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from uuid import uuid4

import pytest
from src.domain.interfaces.ports import TokenBudget
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.spend_ledger import PostgresRunlessSpendLedger
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_identity, make_model_request, make_policy

pytestmark = pytest.mark.integration

_CAP = TokenBudget(max_input_tokens=1_000, max_output_tokens=1_000, max_cost_krw=1_000)
_POLICY_CAPS = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 1_000,
    "max_output_tokens": 1_000,
    "max_cost_krw": 1_000,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}


def _policy(tenant_id: str):
    return make_policy(tenant_id=tenant_id, budget_caps=_POLICY_CAPS)


def _run_request(*, tenant_id: str, store_id: str, request_id: str):
    identity = make_identity(
        tenant_id=tenant_id,
        store_id=store_id,
        run_id=str(uuid4()),
        model_name="claude",
    )
    return identity, make_model_request(request_id=request_id, identity=identity)


def _reserve_run(
    app_conn_factory,
    *,
    tenant_id: str,
    store_id: str,
    request_id: str,
    cost: int,
):
    identity, request = _run_request(tenant_id=tenant_id, store_id=store_id, request_id=request_id)
    policy = _policy(tenant_id)
    PostgresRunStateStore(app_conn_factory).create(identity, policy, GucTenantScope(tenant_id))
    with app_conn_factory() as conn:
        scope = GucTenantScope(tenant_id)
        scope.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner='bud-worker',"
            "lease_expires_at=now()+interval '5 minutes' "
            "WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, identity.run_id),
        )
    request = replace(request, lease_owner="bud-worker", run_version=0)
    return (
        PostgresModelBudgetLedger(app_conn_factory).reserve(
            request,
            policy,
            _CAP,
            estimator_version="bud-input-v1",
            estimated_input_tokens=10,
            reserved_output_tokens=10,
            reserved_cost_krw=cost,
        ),
        identity,
    )


def _reserve_runless(
    app_conn_factory, *, tenant_id: str, store_id: str, request_id: str, cost: int
):
    identity, request = _run_request(tenant_id=tenant_id, store_id=store_id, request_id=request_id)
    result = PostgresRunlessSpendLedger(app_conn_factory).reserve(
        request,
        _policy(tenant_id),
        _CAP,
        estimator_version="bud-input-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=10,
        reserved_cost_krw=cost,
    )
    return result, identity


def _insert_policy(pg_admin, tenant_id: str, cap: int) -> None:
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,%s,0,%s,%s)",
        (tenant_id, cap, '["claude"]', "[]"),
    )


def test_run_and_runless_stores_share_one_monthly_cap(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store_a = seed_tenants["store_a"]
    store_a2 = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
        (store_a2, tenant_id),
    )
    _insert_policy(pg_admin, tenant_id, 100)

    first, identity = _reserve_run(
        app_conn_factory,
        tenant_id=tenant_id,
        store_id=store_a,
        request_id="run-60",
        cost=60,
    )
    assert first.allowed, first.reason

    second, _ = _reserve_runless(
        app_conn_factory,
        tenant_id=tenant_id,
        store_id=store_a2,
        request_id="chat-40",
        cost=40,
    )
    assert second.allowed, second.reason

    denied, _ = _reserve_runless(
        app_conn_factory,
        tenant_id=tenant_id,
        store_id=store_a,
        request_id="chat-over-cap",
        cost=1,
    )
    assert denied.allowed is False
    assert denied.reason == "tenant monthly model budget exhausted"

    row = pg_admin.execute(
        "SELECT count(*) AS n,sum(reserved_cost_krw) AS total,"
        "count(*) FILTER (WHERE source='run') AS runs,"
        "count(*) FILTER (WHERE source='runless') AS runless "
        "FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s",
        (tenant_id,),
    ).fetchone()
    assert row == {"n": 2, "total": 100, "runs": 1, "runless": 1}
    assert identity.store_id == store_a

    # A separate tenant has an independent cap and is not starved by A.
    other, _ = _reserve_runless(
        app_conn_factory,
        tenant_id=seed_tenants["tenant_b"],
        store_id=seed_tenants["store_b"],
        request_id="tenant-b-100",
        cost=100,
    )
    assert other.allowed, other.reason


def test_concurrent_reservations_are_serialized_at_tenant_month_boundary(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store_a2 = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A2')",
        (store_a2, tenant_id),
    )
    _insert_policy(pg_admin, tenant_id, 100)
    barrier = Barrier(2)

    def attempt(store_id: str, request_id: str):
        barrier.wait()
        return _reserve_runless(
            app_conn_factory,
            tenant_id=tenant_id,
            store_id=store_id,
            request_id=request_id,
            cost=60,
        )[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                attempt,
                (seed_tenants["store_a"], store_a2),
                ("concurrent-a", "concurrent-a2"),
            )
        )

    assert sorted(result.allowed for result in results) == [False, True]
    denied = next(result for result in results if not result.allowed)
    assert denied.reason == "tenant monthly model budget exhausted"
    row = pg_admin.execute(
        "SELECT count(*) AS n,sum(reserved_cost_krw) AS total "
        "FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s",
        (tenant_id,),
    ).fetchone()
    assert row == {"n": 1, "total": 60}


def test_kst_month_isolated_from_previous_month(seed_tenants, pg_admin, app_conn_factory) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _insert_policy(pg_admin, tenant_id, 100)
    previous = pg_admin.execute(
        "SELECT (date_trunc('month', timezone('Asia/Seoul', now())) "
        "- interval '1 month')::date AS month_start"
    ).fetchone()["month_start"]
    pg_admin.execute(
        "INSERT INTO tenant_monthly_model_budget_reservations("
        "tenant_id,month_start,source,reservation_key,request_id,store_id,"
        "policy_snapshot_hash,budget_policy_version,model_name,"
        "reserved_input_tokens,reserved_output_tokens,reserved_cost_krw,"
        "actual_input_tokens,actual_output_tokens,actual_cost_krw,status,settled_at) "
        "VALUES (%s,%s,'runless','old-month','old-month',%s,'legacy','legacy','claude',"
        "10,10,100,10,10,100,'settled',now())",
        (tenant_id, previous, store_id),
    )

    allowed, _ = _reserve_runless(
        app_conn_factory,
        tenant_id=tenant_id,
        store_id=store_id,
        request_id="current-month",
        cost=100,
    )
    assert allowed.allowed, allowed.reason
    current = pg_admin.execute(
        "SELECT date_trunc('month', timezone('Asia/Seoul', now()))::date AS month_start"
    ).fetchone()["month_start"]
    row = pg_admin.execute(
        "SELECT month_start,reserved_cost_krw FROM tenant_monthly_model_budget_reservations "
        "WHERE tenant_id=%s AND source='runless' AND reservation_key='current-month'",
        (tenant_id,),
    ).fetchone()
    assert row == {"month_start": current, "reserved_cost_krw": 100}


def test_replay_is_idempotent_and_cancelled_run_never_reserves(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _insert_policy(pg_admin, tenant_id, 100)

    first, _ = _reserve_runless(
        app_conn_factory,
        tenant_id=tenant_id,
        store_id=store_id,
        request_id="retry-once",
        cost=50,
    )
    replay, _ = _reserve_runless(
        app_conn_factory,
        tenant_id=tenant_id,
        store_id=store_id,
        request_id="retry-once",
        cost=50,
    )
    assert first.allowed
    assert replay.allowed is False
    assert replay.reason == "tenant monthly model budget request already reserved"

    identity, request = _run_request(
        tenant_id=tenant_id, store_id=store_id, request_id="cancelled-run"
    )
    policy = _policy(tenant_id)
    PostgresRunStateStore(app_conn_factory).create(identity, policy, GucTenantScope(tenant_id))
    pg_admin.execute(
        "UPDATE graph_runs SET status='cancelled',termination_reason='cancelled' "
        "WHERE tenant_id=%s AND run_id=%s",
        (tenant_id, identity.run_id),
    )
    cancelled = PostgresModelBudgetLedger(app_conn_factory).reserve(
        replace(request, lease_owner="bud-worker", run_version=0),
        policy,
        _CAP,
        estimator_version="bud-input-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=10,
        reserved_cost_krw=50,
    )
    assert cancelled.allowed is False
    assert cancelled.reason == "run is not model-callable"
    row = pg_admin.execute(
        "SELECT count(*) AS n FROM tenant_monthly_model_budget_reservations "
        "WHERE tenant_id=%s AND reservation_key='cancelled-run'",
        (tenant_id,),
    ).fetchone()
    assert row["n"] == 0
