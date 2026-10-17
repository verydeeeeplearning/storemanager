"""Authored only: real native acceptance/due/finance/deadline -> scoped service runs."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4

import pytest
from src.application.use_cases.notify_deadline import DeadlineAlert
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.errors import PermissionDenied
from src.infrastructure.api.finance import MenuCostEntryBody, PostgresFinanceService
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_deadline_sources import (
    PostgresManagerAgentDeadlineSources,
)
from src.infrastructure.persistence.manager_agent_due_attention import (
    PostgresManagerAgentDueAttention,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_source_receipts import PostgresSourceReceiptInbox
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.grant_deadline_sweep import PostgresDeadlineAlertLog
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = pytest.mark.integration


def adapters(value):
    repository, _, env, _, cases = value
    sources = PostgresManagerAgentOperationalSources(
        env["app"], access_resolver=PostgresManagerConversationAccess(env["app"])
    )
    ledger = PostgresWakeupLedger(env["app"])
    native = PostgresManagerAgentCaseWakeups(sources, repository._wakeups._runs, ledger=ledger)
    followups = PostgresManagerAgentFollowups(
        env["app"],
        operational_sources=sources,
        cases=cases,
        ledger=ledger,
        work_sources=PostgresManagerWorkSources(env["app"], expected_grant_sources=("bizinfo",)),
        retention_policy_ref="retention:operational-test",
        retention_seconds=14 * 86400,
    )
    return sources, native, followups


def accept(value, feature="F05", *, check=False):
    repository, _, env, _, _ = value
    day = datetime.now(UTC).date()
    proposal = propose(
        value,
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.CHECK if check else AutonomousIntentKind.TASK,
                feature,
                "원래 검토한 운영 자료 확인",
                business_date=day if feature != "F06" else None,
                due_at=datetime.now(UTC) + timedelta(seconds=8) if check else None,
            ),
        ),
    )
    receipt = repository.confirm(
        reviews(proposal), env["access"], idempotency_key="operational-accept"
    )
    return receipt.outcomes[0], day


def cost_receipt(env, day):
    identity = ProductIdentity(
        env["access"].tenant_id,
        env["access"].actor_id,
        env["access"].role,
        env["conversation"].store_ids[0],
    )
    PostgresFinanceService(env["app"], stale_after=timedelta(hours=24)).record_menu_cost(
        identity,
        MenuCostEntryBody(
            store_id=identity.store_id,
            menu_id="phase6-menu",
            name="커피",
            unit_cost_krw=1000,
            sell_price_krw=4000,
            effective_from=day,
        ),
    )
    receipts = PostgresSourceReceiptInbox(env["app"]).claim_due(
        env["access"].tenant_id, owner="source-worker", lease_seconds=60, limit=10, max_attempts=3
    )
    return next(r for r in receipts if r.source == "finance.menu_costs")


def test_due_original_signed_check_creates_one_run_even_after_private_source_expires(proposed_env):
    sources, native, followups = adapters(proposed_env)
    outcome, _ = accept(proposed_env, check=True)
    env = proposed_env[2]
    with sources.session(env["access"], env["conversation"].store_ids[0]) as cur:
        followups.activate_accepted_check_in_transaction(
            cur, snapshot_id=outcome.snapshot_id, access=env["access"]
        )
    env["admin"].execute(
        "UPDATE agent_conversation_contents SET expires_at=created_at+interval '1 millisecond'"
    )
    claims = PostgresManagerWakeupClaims(env["app"], purpose="case_agent_followup")
    deadline, dues = monotonic() + 15, []
    while not dues and monotonic() < deadline:
        dues = claims.claim_due(
            env["access"].tenant_id, owner="due-worker", lease_seconds=60, limit=10, max_attempts=3
        )
        if not dues:
            sleep(0.1)
    assert len(dues) == 1
    result = native.ensure_due(dues[0], owner="due-worker", salt_version="native-source-v1")
    assert result.status == "created"
    ctx = context(env, result)
    assert ctx.identity.actor_role == "platform_service_account"
    assert ctx.identity.caller_actor_id == env["access"].actor_id
    assert outcome.case_id in sources.load_input(ctx)
    assert (
        str(env["admin"].execute("SELECT run_id FROM agent_wakeup_claims").fetchone()["run_id"])
        == result.run_id
    )
    assert_decision_ledger_absent(env["admin"])


@pytest.mark.parametrize("change", ["none", "revoked", "forged_case", "service"])
def test_source_run_current_guard_keeps_exact_case_owner_and_current_service(proposed_env, change):
    sources, native, _ = adapters(proposed_env)
    outcome, day = accept(proposed_env)
    env = proposed_env[2]
    receipt = cost_receipt(env, day)
    [result] = native.ensure_source(receipt, owner="source-worker", salt_version="native-source-v1")
    ctx = context(env, result)
    if change == "revoked":
        env["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
            (env["access"].actor_id,),
        )
    elif change == "forged_case":
        ctx = replace(
            ctx,
            identity=replace(
                ctx.identity,
                authority_context={
                    **ctx.identity.authority_context,
                    "manager_case_id": str(uuid4()),
                },
            ),
        )
    elif change == "service":
        env["admin"].execute(
            "UPDATE proactive_service_principals SET credential_version='rotated',"
            "revocation_epoch=revocation_epoch+1,change_reason_ref='audit://rotation'"
        )
    if change == "none":
        assert outcome.case_id in sources.load_input(ctx)
        assert sources.assert_current(ctx) is None
    else:
        with pytest.raises(PermissionDenied):
            sources.assert_current(ctx)


def test_deadline_same_alert_creates_one_informational_source_case_without_private_draft(
    proposed_env,
):
    sources, native, _ = adapters(proposed_env)
    env = proposed_env[2]
    day, grant = datetime.now(UTC).date(), str(uuid4())
    alert = DeadlineAlert(
        env["conversation"].store_ids[0],
        grant,
        "지원사업",
        day + timedelta(days=7),
        7,
        day,
        "unknown",
    )
    publisher = PostgresManagerAgentDeadlineSources(
        retention_policy_ref="retention:deadline-test", retention_seconds=14 * 86400
    )
    log = PostgresDeadlineAlertLog(env["app"], source_publisher=publisher.publish_in_transaction)
    assert log.deliver_once(env["access"].tenant_id, alert).recorded
    assert not log.deliver_once(env["access"].tenant_id, alert).recorded
    receipts = PostgresSourceReceiptInbox(env["app"]).claim_due(
        env["access"].tenant_id, owner="source-worker", lease_seconds=60, limit=10, max_attempts=3
    )
    [receipt] = [r for r in receipts if r.source == "grant.deadline_alerts"]
    [result] = native.ensure_source(receipt, owner="source-worker", salt_version="native-source-v1")
    assert sources.load_input(context(env, result))
    case = env["admin"].execute("SELECT * FROM manager_cases").fetchone()
    assert case["title"] == "지원사업 마감 확인" and case["source_type"] == "grant_deadline"
    assert case["goal_ref"].startswith("goal:grant-deadline:")
    for table in (
        "agent_intent_drafts",
        "agent_accepted_intent_snapshots",
    ):
        assert env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"] == 0
    assert_decision_ledger_absent(env["admin"])
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_deadline_sources")
        .fetchone()["n"]
        == 1
    )


def test_owner_bound_to_one_store_keeps_canonical_tenant_wide_operational_authority(proposed_env):
    sources, native, _ = adapters(proposed_env)
    outcome, day = accept(proposed_env)
    env = proposed_env[2]
    membership_store = str(uuid4())
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'점주의 다른 매장')",
        (membership_store, env["access"].tenant_id),
    )
    env["admin"].execute(
        "UPDATE tenant_memberships SET store_id=%s WHERE user_id=%s AND role='owner'",
        (membership_store, env["access"].actor_id),
    )
    receipt = cost_receipt(env, day)
    [result] = native.ensure_source(receipt, owner="source-worker", salt_version="native-source-v1")
    assert outcome.case_id in sources.load_input(context(env, result))


def test_exhausted_due_claim_uses_current_accepted_case_control_without_inventing_a_run(
    proposed_env,
):
    sources, native, followups = adapters(proposed_env)
    outcome, _ = accept(proposed_env, check=True)
    env = proposed_env[2]
    with sources.session(env["access"], env["conversation"].store_ids[0]) as cur:
        followups.activate_accepted_check_in_transaction(
            cur, snapshot_id=outcome.snapshot_id, access=env["access"]
        )
    claims = PostgresManagerWakeupClaims(env["app"], purpose="case_agent_followup")
    deadline, dues = monotonic() + 15, []
    while not dues and monotonic() < deadline:
        dues = claims.claim_due(
            env["access"].tenant_id, owner="due-worker", lease_seconds=60, limit=10, max_attempts=1
        )
        if not dues:
            sleep(0.1)
    assert len(dues) == 1
    claims.release(dues[0], owner="due-worker", error_code="transient_source")
    [attention] = claims.claim_due(
        env["access"].tenant_id, owner="due-worker", lease_seconds=60, limit=10, max_attempts=1
    )
    PostgresManagerAgentDueAttention(
        native, canonical_handover=followups.handover_due_in_transaction
    ).handover_due(attention, reason_code="attempt_limit")
    current = (
        env["admin"]
        .execute(
            "SELECT lifecycle,run_refs FROM manager_cases WHERE case_id=%s", (outcome.case_id,)
        )
        .fetchone()
    )
    assert current["lifecycle"] == "needs_takeover" and current["run_refs"] == []
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_wakeup_commitments WHERE status='active'")
        .fetchone()["n"]
        == 0
    )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_case_run_bindings")
        .fetchone()["n"]
        == 0
    )


def test_deadline_without_current_authorized_owner_leaves_plain_alert_and_no_model_run(
    proposed_env,
):
    sources, native, _ = adapters(proposed_env)
    env = proposed_env[2]
    day = datetime.now(UTC).date()
    publisher = PostgresManagerAgentDeadlineSources(
        retention_policy_ref="retention:deadline-test", retention_seconds=14 * 86400
    )
    alert = DeadlineAlert(
        env["conversation"].store_ids[0],
        str(uuid4()),
        "지원사업",
        day + timedelta(days=3),
        3,
        day,
        "unknown",
    )
    PostgresDeadlineAlertLog(
        env["app"], source_publisher=publisher.publish_in_transaction
    ).deliver_once(env["access"].tenant_id, alert)
    env["admin"].execute("UPDATE tenant_memberships SET status='revoked'")
    [receipt] = PostgresSourceReceiptInbox(env["app"]).claim_due(
        env["access"].tenant_id, owner="source-worker", lease_seconds=60, limit=10, max_attempts=3
    )
    assert (
        native.ensure_source(receipt, owner="source-worker", salt_version="native-source-v1") == ()
    )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_manager_case_run_bindings")
        .fetchone()["n"]
        == 0
    )
    assert env["admin"].execute("SELECT count(*) n FROM grant_deadline_alerts").fetchone()["n"] == 1
