from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime

import pytest
from src.domain.interfaces.ports import ActionRiskTier, ToolResult
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.policy_hook import (
    TOOL_SPECS,
    PolicyBoundExecutor,
    StaticToolPolicyGateway,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.tool_call_store import PostgresToolAuthorizationStore
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry

from test.builders import (
    make_identity,
    make_policy,
    make_run_context,
    make_sync_decision,
    make_tool_call,
)
from test.fakes import InMemoryStateRepository

pytestmark = pytest.mark.integration


def test_tool_quota_audit_indexes_are_installed(pg_admin):
    rows = pg_admin.execute(
        "SELECT indexname FROM pg_indexes WHERE schemaname='public' AND tablename='audit_log'"
    ).fetchall()
    names = {row["indexname"] for row in rows}
    assert {
        "audit_log_tenant_action_ts_idx",
        "audit_log_tool_quota_run_idx",
        "audit_log_tenant_target_idx",
    }.issubset(names)


def test_tool_audit_uses_existing_rls_table_and_is_idempotent(seed_tenants, pg_repo):
    tenant_a = seed_tenants["tenant_a"]
    tenant_b = seed_tenants["tenant_b"]
    call_id = f"tool-call-{uuid.uuid4()}"
    event = {
        "audit_event_id": f"tool:{tenant_a}:run-1:{call_id}:authorize",
        "event": "authorize",
        "tenant_id": tenant_a,
        "actor_id": "",
        "actor_role": "platform_service_account",
        "run_id": "run-1",
        "trace_id": "trace-1",
        "tool_call_id": call_id,
        "tool_name": "state_query",
        "category": "read",
        "risk_tier": "R0",
        "policy_version": "pv1",
        "tool_registry_version": "tools-v1",
        "decision": "EXECUTE_SYNC",
        "payload_hash": "abc",
    }
    sink = RepositoryToolAuditSink(pg_repo)

    sink.record(event)
    sink.record(event)

    rows_a = pg_repo.query("audit_log", {"target": call_id}, GucTenantScope(tenant_a))
    rows_b = pg_repo.query("audit_log", {"target": call_id}, GucTenantScope(tenant_b))
    assert len(rows_a) == 1
    assert rows_a[0]["action"] == "tool_policy.authorize"
    assert rows_b == []


def _quota_call(tenant_id: str, run_id: str, call_id: str):
    return replace(
        make_tool_call(
            "state_query",
            category="read",
            tier=ActionRiskTier.R0,
            identity=make_identity(tenant_id=tenant_id, run_id=run_id),
        ),
        tool_call_id=call_id,
    )


def test_tool_quota_is_durable_idempotent_and_enforces_run_and_day_caps(
    seed_tenants, app_conn_factory
):
    tenant = seed_tenants["tenant_a"]
    quota = PostgresToolQuotaEnforcer(app_conn_factory)
    first = _quota_call(tenant, "quota-run-1", "quota-call-1")
    second = _quota_call(tenant, "quota-run-1", "quota-call-2")
    next_run = _quota_call(tenant, "quota-run-2", "quota-call-3")

    assert quota.admit(first, per_run_limit=1, tenant_daily_limit=10)
    assert quota.admit(first, per_run_limit=1, tenant_daily_limit=10)
    assert not quota.admit(second, per_run_limit=1, tenant_daily_limit=10)
    assert not quota.admit(next_run, per_run_limit=5, tenant_daily_limit=1)


def test_tool_quota_serializes_concurrent_admission(seed_tenants, app_conn_factory):
    tenant = seed_tenants["tenant_b"]
    quota = PostgresToolQuotaEnforcer(app_conn_factory)
    calls = (
        _quota_call(tenant, "quota-concurrent", "quota-concurrent-1"),
        _quota_call(tenant, "quota-concurrent", "quota-concurrent-2"),
    )

    with ThreadPoolExecutor(max_workers=2) as pool:
        admitted = tuple(
            pool.map(
                lambda call: quota.admit(call, per_run_limit=1, tenant_daily_limit=10),
                calls,
            )
        )
    assert sorted(admitted) == [False, True]


def test_policy_bound_executor_persists_quota_authorize_and_result(
    seed_tenants, app_conn_factory, pg_repo
):
    tenant = seed_tenants["tenant_a"]
    spec = TOOL_SPECS["state_query"]
    call_id = f"tool-e2e-{uuid.uuid4()}"
    identity = make_identity(tenant_id=tenant, run_id=f"run-{uuid.uuid4()}")
    call = make_tool_call(
        spec.name,
        category=spec.category,
        tier=spec.action_risk_tier,
        identity=identity,
        tool_call_id=call_id,
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
    )
    policy = make_policy(
        tenant_id=tenant,
        allowed_tools={spec.name: spec.action_risk_tier.value},
        autonomy_limits={"max_tool_calls": 1, "max_tool_calls_per_day": 100},
    )
    gateway = StaticToolPolicyGateway(
        receipt_key=b"integration-receipt-key-at-least-32b",
        quota=PostgresToolQuotaEnforcer(app_conn_factory),
        audit_sink=RepositoryToolAuditSink(pg_repo),
    )

    result = PolicyBoundExecutor(gateway).execute(
        call,
        policy,
        lambda _args: ToolResult(
            tool_call_id=call.tool_call_id, success=True, payload_ref="result:state-query"
        ),
    )

    assert result.success
    rows = pg_repo.query("audit_log", {"target": call_id}, GucTenantScope(tenant))
    assert {row["action"] for row in rows} == {
        "tool_policy.quota_reserve",
        "tool_policy.authorize",
        "tool_policy.record_result",
    }


def test_sanitized_call_is_the_exact_persisted_and_executed_authority(
    seed_tenants, app_conn_factory, scope_a
):
    tenant = seed_tenants["tenant_a"]
    store = seed_tenants["store_a"]
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=tenant,
        store_id=store,
        run_id=run_id,
        actor_id=str(uuid.uuid4()),
    )
    policy = make_policy(
        tenant_id=tenant,
        allowed_tools={"notify_attendance": "R2"},
    )
    run_store = PostgresRunStateStore(app_conn_factory)
    run_store.create(
        identity,
        policy,
        scope_a,
        RunStatus.RUNNING,
        capability="peo02",
    )
    context = replace(
        make_run_context(),
        identity=identity,
        policy=policy,
        capability="peo02",
    )
    raw_call = make_tool_call(
        "notify_attendance",
        category="notify",
        tier=ActionRiskTier.R2,
        identity=identity,
        tool_call_id=f"notify-{uuid.uuid4()}",
        arguments={"session_id": "  ws1  "},
    )
    gateway = StaticToolPolicyGateway(receipt_key=b"c" * 32)
    prepared = gateway.prepare(raw_call, policy)
    authorization_store = PostgresToolAuthorizationStore(app_conn_factory)
    authorization_ref = authorization_store.put(prepared.call, prepared.decision, context, scope_a)
    loaded = authorization_store.load(authorization_ref, context, scope_a)

    assert raw_call.arguments == {"session_id": "  ws1  "}
    assert loaded.call.arguments == {"session_id": "ws1"}
    assert loaded.call.input_payload_ref == f"sha256:{prepared.payload_hash}"
    assert prepared.canonical_bytes == b'{"session_id":"ws1"}'
    gateway.verify_authorization(loaded.call, loaded.decision, policy)

    work_date = date(2026, 7, 13)
    repo = InMemoryStateRepository(
        rows=[
            {
                "_entity": "work_sessions",
                "id": "ws-row",
                "tenant_id": tenant,
                "store_id": store,
                "session_id": "ws1",
                "staff_id": "staff-a",
                "work_date": work_date,
                "actual_in": datetime(2026, 7, 13, 9),
                "actual_out": datetime(2026, 7, 13, 18),
                "break_minutes": 60,
                "source": "self_report",
            },
            {
                "_entity": "attendance_records",
                "id": "attendance-row",
                "tenant_id": tenant,
                "store_id": store,
                "staff_id": "staff-a",
                "work_date": work_date,
                "status": "on_time",
                "worked_hours": 8,
                "planned_hours": 8,
            },
            {
                "_entity": "users",
                "id": "manager",
                "tenant_id": tenant,
                "store_id": store,
                "role": "store_mgr",
            },
        ]
    )
    result = ToolExecutionRegistry(repo).execute(
        loaded.call, scope_a, decision=make_sync_decision()
    )

    assert result.success
    assert len(repo.query("notification_deliveries", {}, scope_a)) == 1
