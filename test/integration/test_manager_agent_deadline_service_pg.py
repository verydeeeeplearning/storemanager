"""Authored only: real deadline source records service audit and readonly observations."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.application.use_cases.notify_deadline import DeadlineAlert
from src.domain.errors import FollowupScheduleRejected, IllegalTransition, PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle, EffectCapability
from src.infrastructure.persistence.manager_agent_deadline_sources import (
    PostgresManagerAgentDeadlineSources,
)
from src.infrastructure.persistence.manager_source_receipts import PostgresSourceReceiptInbox
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.grant_deadline_sweep import PostgresDeadlineAlertLog

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_operational_inputs_pg import adapters
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture
def deadline_env(proposed_env):
    sources, native, tools = adapters(proposed_env)
    env = proposed_env[2]
    tenant, store = env["access"].tenant_id, env["conversation"].store_ids[0]
    day = datetime.now(UTC).date()
    alert = DeadlineAlert(
        store, str(uuid4()), "실제 마감 알림", day + timedelta(days=7), 7, day, "unknown"
    )
    publisher = PostgresManagerAgentDeadlineSources(
        retention_policy_ref="retention:deadline-service", retention_seconds=14 * 86400
    )
    log = PostgresDeadlineAlertLog(env["app"], source_publisher=publisher.publish_in_transaction)
    assert log.deliver_once(tenant, alert).recorded
    receipts = PostgresSourceReceiptInbox(env["app"]).claim_due(
        tenant, owner="deadline-service-worker", lease_seconds=120, limit=10, max_attempts=3
    )
    [receipt] = [item for item in receipts if item.source == "grant.deadline_alerts"]
    with env["app"]() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        GucTenantScope(tenant).apply(conn)
        cur.execute("SELECT * FROM app.manager_agent_deadline_owner(%s,%s)", (tenant, store))
        expected_owner = cur.fetchone()
    assert expected_owner is not None
    return env, sources, native, tools, receipt, expected_owner


def ensure(value):
    env, _, native, _, receipt, _ = value
    [result] = native.ensure_source(
        receipt, owner="deadline-service-worker", salt_version="native-v1"
    )
    assert result.run_id and result.subject_id
    return result


def test_source_only_deadline_case_event_uses_service_principal_and_keeps_original_owner_binding(
    deadline_env,
):
    env, _, _, _, _, owner = deadline_env
    result = ensure(deadline_env)
    principal = (
        env["admin"]
        .execute(
            "SELECT principal_id FROM proactive_service_principals WHERE tenant_id=%s",
            (env["access"].tenant_id,),
        )
        .fetchone()["principal_id"]
    )
    [event] = (
        env["admin"]
        .execute("SELECT * FROM manager_case_events WHERE case_id=%s", (result.subject_id,))
        .fetchall()
    )
    assert event["actor_type"] == "platform_service_account"
    assert event["actor_ref"] == str(principal)
    assert event["actor_ref"] != str(owner["accepted_by"])
    binding = (
        env["admin"]
        .execute(
            "SELECT acting_for_actor_id,acting_for_role FROM agent_manager_wakeups WHERE run_id=%s",
            (result.run_id,),
        )
        .fetchone()
    )
    assert binding["acting_for_actor_id"] == owner["accepted_by"]
    assert binding["acting_for_role"] == owner["acting_for_role"]
    run = (
        env["admin"]
        .execute("SELECT runtime_identity FROM graph_runs WHERE run_id=%s", (result.run_id,))
        .fetchone()["runtime_identity"]
    )
    assert run["actor_id"] == str(principal)
    assert run["caller_actor_id"] == str(owner["accepted_by"])
    for table in (
        "agent_intent_drafts",
        "agent_accepted_intent_snapshots",
        "approval_requests",
        "outbox",
    ):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0
    assert_decision_ledger_absent(env["admin"])


def test_revoked_service_keeps_plain_alert_without_creating_case_event_or_run(deadline_env):
    env, _, native, _, receipt, _ = deadline_env
    before = env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"]
    env["admin"].execute(
        "UPDATE proactive_service_principals SET active=false,revocation_epoch=revocation_epoch+1,"
        "change_reason_ref='audit:deadline-service-revoked' WHERE tenant_id=%s",
        (env["access"].tenant_id,),
    )
    with pytest.raises(PermissionDenied):
        native.ensure_source(receipt, owner="deadline-service-worker", salt_version="native-v1")
    for table in ("manager_cases", "manager_case_events", "agent_manager_case_run_bindings"):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == before
    assert env["admin"].execute("SELECT count(*) n FROM grant_deadline_alerts").fetchone()["n"] == 1


def test_verified_source_only_case_records_readonly_result_without_fake_signed_completion(
    deadline_env,
):
    env, sources, _, tools, _, owner = deadline_env
    result = ensure(deadline_env)
    scope = GucTenantScope(
        env["access"].tenant_id, str(owner["accepted_by"]), owner["acting_for_role"]
    )
    ctx = claimed_context(env, result.run_id, scope)
    with sources.session(sources.resolve_access(ctx), ctx.identity.store_id) as cur:
        source = sources.validate_in_transaction(
            cur, sources.resolve_access(ctx), ctx, case_id=result.subject_id
        )
    assert source.accepted_snapshot is None and source.grant_readiness == "unknown"
    assert source.current_case.effect_capability is EffectCapability.READ_ONLY
    observed = tools.record_result(
        ctx,
        result.subject_id,
        "실제 마감 알림은 7일 전이며 현재 신청 준비 상태는 확인되지 않았습니다.",
        "readonly-record",
    )
    assert observed.version == source.current_case.version + 4
    assert observed.lifecycle is CaseLifecycle.EXECUTING and observed.resolved_at is None
    assert observed.approval_refs == observed.outbox_refs == ()
    sources.assert_current(ctx)
    with pytest.raises(PermissionDenied, match="signed accepted completion contract"):
        tools.complete_case(ctx, result.subject_id, "forbidden-source-only-complete")
    within_retention = datetime.now(UTC) + timedelta(hours=1)
    assert within_retention < source.operational_expires_at
    with pytest.raises(IllegalTransition, match="only a monitoring case"):
        tools.schedule_check(
            ctx,
            result.subject_id,
            within_retention,
            "forbidden-source-only-schedule",
        )
    with pytest.raises(FollowupScheduleRejected, match="retention") as rejected:
        tools.schedule_check(
            ctx,
            result.subject_id,
            source.operational_expires_at + timedelta(seconds=1),
            "forbidden-source-only-schedule-past-retention",
        )
    assert rejected.value.reason_code == "outside_operational_retention"
    assert rejected.value.retention_expires_at == source.operational_expires_at
    rows = (
        env["admin"]
        .execute(
            "SELECT action,terminal,before_version,after_version FROM "
            "agent_manager_case_tool_receipts WHERE run_id=%s",
            (result.run_id,),
        )
        .fetchall()
    )
    assert len(rows) == 1 and rows[0]["action"] == "record_result" and not rows[0]["terminal"]
    assert rows[0]["after_version"] == rows[0]["before_version"] + 4
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_accepted_intent_snapshots")
        .fetchone()["n"]
        == 0
    )
