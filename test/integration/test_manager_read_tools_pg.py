"""PLAN_70 매니저의 실행 가능한 읽기·정본 계산·현재 권한·durable 감사."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES
from src.infrastructure.agents.tools.manager_reads import ManagerReadToolAdapter
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway
from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository

from test.builders import make_run_context
from test.integration.test_manager_work_sources_pg import work_sources as _existing_work_sources

pytestmark = [pytest.mark.integration, pytest.mark.security]
work_sources = _existing_work_sources


def _adapter(data: Any, app_conn_factory: Any, *, day: bool = True) -> tuple[Any, Any]:
    reader, identity, scope, _, _ = data
    service = str(uuid4())
    authority = {
        "manager_stage": "agent",
        "acting_for_actor_id": identity.actor_id,
        "acting_for_role": identity.actor_role,
    }
    if day:
        authority["manager_business_date"] = identity.authority_context["manager_business_date"]
    ctx = make_run_context(
        capability="mgr01",
        tenant_id=identity.tenant_id,
        store_id=identity.store_id,
        actor_id=service,
        actor_role="platform_service_account",
        caller_actor_id=identity.actor_id,
        authority_context=authority,
    )
    ctx = replace(
        ctx,
        identity=replace(ctx.identity, auth_type="platform_service_account"),
        policy=replace(
            ctx.policy,
            tenant_id=identity.tenant_id,
            allowed_tools={
                name: TOOL_SPECS[name].action_risk_tier.value for name in MANAGER_TOOL_NAMES
            },
        ),
    )
    gateway = StaticToolPolicyGateway(
        audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app_conn_factory))
    )
    adapter = ManagerReadToolAdapter(
        ctx=ctx,
        access=ConversationAccess(
            identity.tenant_id,
            identity.actor_id,
            frozenset({identity.store_id}),
            identity.actor_role,
        ),
        sources=reader,
        gateway=gateway,
        scope=scope,
        assert_runnable=lambda: None,
    )
    return adapter, ctx


def test_real_margin_evidence_and_compute_use_the_same_canonical_arithmetic(
    work_sources: Any, app_conn_factory: Any, pg_admin: Any
) -> None:
    adapter, ctx = _adapter(work_sources, app_conn_factory, day=False)
    arguments = {"business_date": "2026-07-14"}
    evidence = json.loads(adapter.call("manager_margin_evidence", arguments, "evidence-1"))
    computed = json.loads(adapter.call("manager_margin_compute", arguments, "compute-1"))
    assert evidence["data"]["direct_cost_margin_rate"] == pytest.approx(0.7)
    assert computed["data"] == evidence["data"]
    assert computed["data"]["total_sales_krw"] == 100000
    assert "manager_business_date" not in ctx.identity.authority_context
    rows = pg_admin.execute(
        "SELECT actor_id,action,diff_ref FROM audit_log ORDER BY action"
    ).fetchall()
    assert len(rows) == 4
    assert all(str(row["actor_id"]) == ctx.identity.actor_id for row in rows)
    assert {row["action"] for row in rows} == {"tool_policy.authorize", "tool_policy.record_result"}
    assert pg_admin.execute("SELECT count(*) FROM margin_snapshots").fetchone()["count"] == 0


def test_no_period_is_unknown_and_not_current_day_data(
    work_sources: Any, app_conn_factory: Any
) -> None:
    adapter, _ = _adapter(work_sources, app_conn_factory, day=False)
    result = json.loads(
        adapter.call("manager_margin_evidence", {"business_date": None}, "missing-date")
    )
    assert result["coverage"] == "unknown" and result["missing_inputs"] == ["input:date"]


def test_current_revocation_blocks_previously_bound_read_tools(
    work_sources: Any, app_conn_factory: Any, pg_admin: Any
) -> None:
    adapter, _ = _adapter(work_sources, app_conn_factory)
    assert json.loads(adapter.call("manager_margin_evidence", {}, "before-revoke"))["data"]
    member = work_sources[3]
    pg_admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE id=%s", (member,))
    with pytest.raises(PermissionDenied):
        adapter.call("manager_margin_evidence", {}, "after-revoke")
    row = pg_admin.execute(
        "SELECT diff_ref FROM audit_log WHERE target='after-revoke' "
        "AND action='tool_policy.record_result'"
    ).fetchone()
    assert json.loads(row["diff_ref"])["success"] == "False"


def test_schedule_and_grants_route_to_real_current_source_readers(
    work_sources: Any, app_conn_factory: Any
) -> None:
    adapter, _ = _adapter(work_sources, app_conn_factory)
    schedule = json.loads(adapter.call("manager_schedule_context", {}, "schedule-read"))
    grants = json.loads(adapter.call("manager_grant_context", {}, "grant-read"))
    assert schedule["feature_id"] == "F03" and schedule["coverage"] == "unknown"
    assert grants["feature_id"] == "F06" and grants["coverage"] == "unknown"
    assert grants["data"]["eligibility_status"] == "not_evaluated"


def test_explicit_date_routes_schedule_to_the_existing_cycle_without_mutating_authority(
    work_sources: Any, app_conn_factory: Any, pg_admin: Any
) -> None:
    adapter, ctx = _adapter(work_sources, app_conn_factory, day=False)
    cycle = str(uuid4())
    pg_admin.execute(
        "INSERT INTO schedule_cycles(id,tenant_id,store_id,week_start,timezone,"
        "idempotency_key,created_by) VALUES (%s,%s,%s,'2026-07-13','Asia/Seoul',"
        "'read-date-cycle',%s)",
        (cycle, ctx.identity.tenant_id, ctx.identity.store_id, work_sources[1].actor_id),
    )
    result = json.loads(
        adapter.call("manager_schedule_context", {"business_date": "2026-07-14"}, "schedule-date")
    )
    assert result["data"]["cycle_ref"] == f"state:schedule_cycles:{cycle}"
    assert result["coverage"] == "partial"
    assert "manager_business_date" not in ctx.identity.authority_context


def test_invalid_date_is_audited_without_entering_business_source_reader(
    work_sources: Any, app_conn_factory: Any, pg_admin: Any, monkeypatch: Any
) -> None:
    adapter, _ = _adapter(work_sources, app_conn_factory, day=False)

    def unexpected(*_args: Any) -> None:
        raise AssertionError("invalid date reached the real source reader")

    monkeypatch.setattr(work_sources[0], "read", unexpected)
    with pytest.raises(InvalidValue):
        adapter.call("manager_margin_evidence", {"business_date": "2026-02-30"}, "invalid-date")
    row = pg_admin.execute(
        "SELECT diff_ref FROM audit_log WHERE target='invalid-date' "
        "AND action='tool_policy.record_result'"
    ).fetchone()
    assert json.loads(row["diff_ref"])["success"] == "False"
