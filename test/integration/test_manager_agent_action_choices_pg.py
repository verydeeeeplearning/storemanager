"""Real private witness/Case/source/lease boundaries; authored for coordinator-only PG."""

from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from psycopg.errors import (
    CheckViolation,
    ForeignKeyViolation,
    InsufficientPrivilege,
    UniqueViolation,
)
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_agent_action_choice import ManagerAgentActionSignature
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied, RunStopRequested
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.api.finance import MenuCostEntryBody, PostgresFinanceService
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.manager_agent_action_choices import (
    PostgresManagerAgentActionChoices,
)
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_followups import _digest
from src.infrastructure.persistence.manager_source_receipts import PostgresSourceReceiptInbox
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_deadline_service_pg import deadline_env as deadline_env
from test.integration.test_manager_agent_deadline_service_pg import ensure
from test.integration.test_manager_agent_followups_pg import claimed_context, count
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_followups_pg import native_task_env as native_task_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.removed_ledger_objects import assert_decision_ledger_absent

pytestmark = [pytest.mark.integration, pytest.mark.security]


def choices(value):
    return PostgresManagerAgentActionChoices(value["env"]["app"], followups=value["tools"])


def choose(repository, ctx, number, tool="manager_grant_context", **arguments):
    return repository.choose(
        ctx,
        tool_name=tool,
        selection_id=f"saved-ai-{number}",
        tool_call_id=f"call-{number}",
        arguments=arguments,
    )


def test_first_two_real_results_then_atomic_handover_original_handler_zero_and_response_replay(
    followup_env,
):
    value, ctx = followup_env, followup_env["context"]
    repository = choices(value)
    value["tools"].schedule_check(
        ctx, value["case_id"], datetime.now(UTC) + timedelta(seconds=360), "actual-wait"
    )
    handlers = []
    for number in range(3):
        selected = choose(
            repository, ctx, number, "record_result", summary=f"실제 확인 결과 {number}"
        )
        if not selected.handed_over:
            handlers.append(
                value["tools"].record_result(
                    ctx, value["case_id"], f"실제 확인 결과 {number}", f"call-{number}"
                )
            )
    assert len(handlers) == 2 and selected.handed_over
    receipt = value["tools"].terminal_receipt(ctx)
    assert receipt.own_run_stop and receipt.result_ref == selected.result_ref
    assert receipt.tool_call_id.startswith("repeated-action:") and receipt.tool_call_id != "call-2"
    assert receipt.after_version == selected.case_version
    assert choose(repository, ctx, 2, "record_result", summary="실제 확인 결과 2") == selected
    with pytest.raises(ManagerContractConflict):
        choose(repository, ctx, 2, "record_result", summary="다른 요청")
    assert count(value, "agent_manager_action_choices") == 3
    assert count(value, "agent_wakeup_commitments", "status='active'") == 0
    assert count(value, "approval_requests") == 0
    assert_decision_ledger_absent(value["env"]["admin"])
    case = value["cases"].load(value["case_id"], value["scope"], store_id=ctx.identity.store_id)
    assert case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER and case.version == selected.case_version
    with pytest.raises((PermissionDenied, RunStopRequested)):
        choose(repository, ctx, 3)
    with pytest.raises(PermissionDenied):
        choose(
            repository,
            replace(ctx, lease_owner="obsolete-worker"),
            2,
            "record_result",
            summary="실제 확인 결과 2",
        )
    rows = (
        value["env"]["admin"]
        .execute(
            "SELECT signature,signature_hash,request_hash FROM agent_manager_action_choices "
            "ORDER BY sequence"
        )
        .fetchall()
    )
    assert len({row["signature_hash"] for row in rows}) == 1
    assert len({row["request_hash"] for row in rows}) == 3
    assert all(_digest(row["signature"]) == row["signature_hash"] for row in rows)
    assert "실제 확인 결과" not in str(rows)


def test_continue_response_replay_and_call_identity_change_do_not_add_witnesses(followup_env):
    value, ctx = followup_env, followup_env["context"]
    repository = choices(value)
    first = choose(repository, ctx, 1)
    assert choose(repository, ctx, 1) == first and count(value, "agent_manager_action_choices") == 1
    with pytest.raises(UniqueViolation):
        repository.choose(
            ctx,
            tool_name="manager_grant_context",
            selection_id="different-ai",
            tool_call_id="call-1",
            arguments={},
        )
    assert count(value, "agent_manager_action_choices") == 1


@pytest.mark.parametrize(
    "change",
    ["role_revoked", "lease", "service", "policy", "control", "schema", "date", "system_reason"],
)
def test_current_authority_frozen_policy_and_invalid_business_preflight_write_zero(
    followup_env, change
):
    value, ctx = followup_env, followup_env["context"]
    args, tool = {}, "manager_grant_context"
    if change == "role_revoked":
        value["env"]["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
            (ctx.identity.tenant_id, ctx.identity.caller_actor_id),
        )
    elif change == "lease":
        ctx = replace(ctx, lease_owner="stale-worker")
    elif change == "service":
        value["env"]["admin"].execute(
            "UPDATE proactive_service_principals SET active=false,"
            "revocation_epoch=revocation_epoch+1,change_reason_ref='audit:choice-revoke' "
            "WHERE tenant_id=%s",
            (ctx.identity.tenant_id,),
        )
    elif change == "policy":
        ctx = replace(ctx, policy=replace(ctx.policy, allowed_tools={}))
    elif change == "control":
        ctx = replace(ctx, control=replace(ctx.control, max_turns=ctx.control.max_turns + 1))
    elif change == "schema":
        args = {"acting_for_actor_id": str(uuid4())}
    elif change == "date":
        tool, args = "manager_schedule_context", {"business_date": "2026-10-99"}
    else:
        tool, args = "handover", {"reason_code": "repeated_action"}
    with pytest.raises((PermissionDenied, InvalidValue, VersionUnavailable, InsufficientPrivilege)):
        choose(choices(value), ctx, 1, tool, **args)
    assert count(value, "agent_manager_action_choices") == 0


@pytest.mark.parametrize("native_task_env", [True], indirect=True)
def test_actual_missing_human_confirmation_is_not_a_successful_completion_choice(native_task_env):
    value = native_task_env
    value["tools"].record_result(
        value["context"], value["case_id"], "실제 자료를 확인했습니다.", "actual-result"
    )
    with pytest.raises(IllegalTransition, match="human_attestation"):
        choose(choices(value), value["context"], 1, "complete_case")
    assert count(value, "agent_manager_action_choices") == 0


def test_source_only_case_uses_the_same_durable_two_then_three_rule(deadline_env):
    env, sources, _, tools, _, owner = deadline_env
    allocated = ensure(deadline_env)
    scope = GucTenantScope(
        env["access"].tenant_id, str(owner["accepted_by"]), owner["acting_for_role"]
    )
    ctx = claimed_context(env, allocated.run_id, scope)
    repository = PostgresManagerAgentActionChoices(env["app"], followups=tools)
    for number in range(3):
        result = choose(
            repository, ctx, number, "record_result", summary=f"현재 지원사업 원천 {number}"
        )
        if not result.handed_over:
            tools.record_result(
                ctx, allocated.subject_id, f"현재 지원사업 원천 {number}", f"call-{number}"
            )
    assert result.handed_over and tools.terminal_receipt(ctx).own_run_stop
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_action_choices").fetchone()["n"]
        == 3
    )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_accepted_intent_snapshots")
        .fetchone()["n"]
        == 0
    )


def test_direct_false_third_handover_claim_rolls_back_at_deferred_commit(followup_env, monkeypatch):
    value, ctx = followup_env, followup_env["context"]
    repository = choices(value)
    choose(repository, ctx, 1)
    choose(repository, ctx, 2)
    original = value["tools"].handover_repeated_action_in_transaction

    def false_receipt(cur, context, access, source, **kwargs):
        receipt, _, _ = value["tools"].repeated_action_handover_key(
            context, source.current_case.case_id, **kwargs
        )
        from types import SimpleNamespace

        return SimpleNamespace(
            receipt_id=receipt,
            result_ref=f"manager-agent-handover:{receipt}",
            after_version=source.current_case.version + 1,
        )

    monkeypatch.setattr(value["tools"], "handover_repeated_action_in_transaction", false_receipt)
    with pytest.raises((CheckViolation, ForeignKeyViolation, PermissionDenied)):
        choose(repository, ctx, 3)
    monkeypatch.setattr(value["tools"], "handover_repeated_action_in_transaction", original)
    assert count(value, "agent_manager_action_choices") == 2
    assert count(value, "agent_manager_case_tool_receipts") == 0


def test_short_private_note_ttl_does_not_reset_the_retained_case_counter(followup_env, monkeypatch):
    value, ctx = followup_env, followup_env["context"]
    monkeypatch.setattr(value["tools"], "_retention_seconds", 1)
    repository = choices(value)
    choose(repository, ctx, 1)
    choose(repository, ctx, 2)
    sleep(1.1)
    assert choose(repository, ctx, 3).handed_over
    with value["tools"]._connect() as conn, conn.transaction():
        value["scope"].apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute("SELECT expires_at FROM agent_manager_action_choices").fetchall()
    expected = (
        value["env"]["admin"]
        .execute(
            "SELECT expires_at FROM agent_accepted_intent_snapshots WHERE snapshot_id=%s",
            (value["snapshot_id"],),
        )
        .fetchone()["expires_at"]
    )
    assert len(rows) == 3 and all(row["expires_at"] == expected for row in rows)


def test_new_actual_source_wakeup_keeps_case_selection_history(native_task_env):
    value, ctx = native_task_env, native_task_env["context"]
    repository = choices(value)
    assert not choose(repository, ctx, 1, "manager_margin_evidence").handed_over
    assert not choose(repository, ctx, 2, "manager_margin_evidence").handed_over
    assert PostgresRunQueue(value["env"]["app"]).complete(
        ctx.identity.run_id, value["scope"], worker_id=ctx.lease_owner, run_version=ctx.run_version
    )
    access = value["env"]["access"]
    identity = ProductIdentity(
        access.tenant_id, access.actor_id, access.role, ctx.identity.store_id
    )
    PostgresFinanceService(value["env"]["app"], stale_after=timedelta(hours=24)).record_menu_cost(
        identity,
        MenuCostEntryBody(
            store_id=ctx.identity.store_id,
            menu_id="new-case-wakeup-menu",
            name="차",
            unit_cost_krw=500,
            sell_price_krw=2000,
            effective_from=datetime.now(UTC).date(),
        ),
    )
    receipts = PostgresSourceReceiptInbox(value["env"]["app"]).claim_due(
        access.tenant_id, owner="new-selection-source", lease_seconds=120, limit=10, max_attempts=3
    )
    incoming = next(row for row in receipts if row.source == "finance.menu_costs")
    [allocated] = PostgresManagerAgentCaseWakeups(
        value["sources"], value["repository"]._wakeups._runs, ledger=value["tools"]._ledger
    ).ensure_source(incoming, owner="new-selection-source", salt_version="new-selection-v1")
    assert allocated.subject_id == value["case_id"] and allocated.run_id != ctx.identity.run_id
    fresh = claimed_context(value["env"], allocated.run_id, value["scope"])
    result = choose(repository, fresh, 3, "manager_margin_evidence")
    assert result.handed_over and value["tools"].terminal_receipt(fresh).own_run_stop
    assert count(value, "agent_manager_action_choices") == 3


@pytest.fixture
def frozen_forbidden_env(proposed_env, monkeypatch, request):
    provider = proposed_env[0]._wakeups._runs._policy_provider
    original = provider.snapshot_from_cursor

    def frozen(cur, identity, **kwargs):
        return replace(
            original(cur, identity, **kwargs), forbidden_actions=("manager_grant_context",)
        )

    monkeypatch.setattr(provider, "snapshot_from_cursor", frozen)
    return followup_env.__wrapped__(proposed_env, request)


def test_frozen_forbidden_action_has_zero_direct_port_and_direct_db_witnesses(frozen_forbidden_env):
    value, ctx = frozen_forbidden_env, frozen_forbidden_env["context"]
    assert "manager_grant_context" in ctx.policy.allowed_tools
    assert "manager_grant_context" in ctx.policy.forbidden_actions
    with pytest.raises(PermissionDenied):
        choose(choices(value), ctx, 1)
    with pytest.raises(InsufficientPrivilege):
        with value["tools"]._command(ctx, value["case_id"]) as (cur, access, source):
            projection = value["tools"].preflight_action_in_transaction(
                cur,
                ctx,
                access,
                source,
                tool_name="manager_grant_context",
                arguments={},
                witness_id=str(uuid4()),
            )
            signature = ManagerAgentActionSignature(
                "manager_grant_context",
                "READ",
                f"{projection['coverage']}:none",
                tuple(sorted(set(projection["missing_inputs"]))),
            )
            now = cur.execute("SELECT clock_timestamp() AS now").fetchone()["now"]
            cur.execute(
                "INSERT INTO agent_manager_action_choices(tenant_id,choice_id,store_id,case_id,"
                "run_id,selection_id,tool_call_id,tool_name,acting_for_actor_id,acting_for_role,"
                "case_version,signature,signature_hash,request_hash,handed_over,"
                "producer_run_version,producer_lease_owner,created_at,expires_at,"
                "retention_policy_ref) VALUES (%s,%s,%s,%s,%s,'db-ai','db-call',"
                "'manager_grant_context',%s,%s,%s,%s,%s,%s,false,%s,%s,%s,%s,%s)",
                (
                    access.tenant_id,
                    str(uuid4()),
                    source.current_case.store_id,
                    value["case_id"],
                    ctx.identity.run_id,
                    access.actor_id,
                    access.role,
                    source.current_case.version,
                    Jsonb(asdict(signature)),
                    _digest(asdict(signature)),
                    _digest({"tool_name": "manager_grant_context", "arguments": {}}),
                    ctx.run_version,
                    ctx.lease_owner,
                    now,
                    source.operational_expires_at,
                    source.retention_policy_ref,
                ),
            )
    assert count(value, "agent_manager_action_choices") == 0
