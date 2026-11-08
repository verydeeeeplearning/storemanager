"""Selected parent choices reach new native children without changing existing Tasks."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from time import sleep

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_accepted_goal_projection import (
    PostgresManagerAcceptedGoals,
)
from src.infrastructure.persistence.manager_agent_case_notes import PostgresManagerAgentCaseNotes
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from src.infrastructure.persistence.manager_interaction import PostgresManagerInteraction
from src.infrastructure.persistence.manager_native_responsibility_controls import (
    PostgresManagerNativeResponsibilityControls,
)
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_native_responsibilities_pg import accept_responsibility
from test.integration.test_manager_native_rounds_pg import SALT, adapters, claim_one

pytestmark = pytest.mark.integration


def test_new_round_inherits_a_private_choice_and_keeps_its_own_revision(proposed_env):
    _, _, rounds = adapters(proposed_env)
    source, cases = proposed_env[2], proposed_env[4]
    access, store = source["access"], source["conversation"].store_ids[0]
    parent = accept_responsibility(proposed_env, starts_in=timedelta(hours=-2, minutes=-5))
    settings = PostgresManagerInteraction(source["app"])
    selected = settings.change(
        access,
        store_id=store,
        case_id=parent.case_id,
        mode="collaborative",
        expected_version=0,
        idempotency_key="parent-collaborative-before-round",
    )
    _, due = claim_one(source)
    opened = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    child = settings.get(access, store_id=store, case_id=opened.child_case_id)
    assert child is not None and child.mode == "collaborative" and child.version == 1
    assert child.source == "inherited" and child.inherited_from_case_id == parent.case_id
    assert child.inherited_from_version == selected.version
    assert settings.for_run(access, store_id=store, case_id=child.case_id) == child
    changed_parent = settings.change(
        access,
        store_id=store,
        case_id=parent.case_id,
        mode="autonomous",
        expected_version=selected.version,
        idempotency_key="parent-future-rounds-autonomous",
    )
    assert settings.get(access, store_id=store, case_id=child.case_id) == child
    changed_child = settings.change(
        access,
        store_id=store,
        case_id=child.case_id,
        mode="autonomous",
        expected_version=child.version,
        idempotency_key="only-this-round-autonomous",
    )
    assert changed_child.source == "task" and changed_child.inherited_from_case_id is None
    assert settings.get(access, store_id=store, case_id=parent.case_id) == changed_parent
    with pytest.raises(PermissionDenied):
        settings.get(
            replace(access, actor_id=source["other"].actor_id),
            store_id=store,
            case_id=child.case_id,
        )
    case = cases.load(child.case_id, GucTenantScope(access.tenant_id), store_id=store)
    projection = PostgresManagerAcceptedGoals(source["app"])
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, store)
    assert projection.interaction_available(identity, case) is True
    context = projection.conversation_context(identity, case)
    assert context == {
        "conversation_id": source["conversation"].conversation_id,
        "message_id": source["message"].message_id,
        "store_id": store,
    }


def test_legacy_round_does_not_infer_a_choice_from_later_parent_changes(proposed_env):
    _, _, rounds = adapters(proposed_env)
    source = proposed_env[2]
    access, store = source["access"], source["conversation"].store_ids[0]
    parent = accept_responsibility(proposed_env, starts_in=timedelta(hours=-2, minutes=-5))
    _, due = claim_one(source)
    opened = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    settings = PostgresManagerInteraction(source["app"])
    assert settings.get(access, store_id=store, case_id=opened.child_case_id) is None
    settings.change(
        access,
        store_id=store,
        case_id=parent.case_id,
        mode="collaborative",
        expected_version=0,
        idempotency_key="parent-selected-after-round",
    )
    assert settings.for_run(access, store_id=store, case_id=opened.child_case_id) is None


@pytest.mark.parametrize("resume", ["reply", "mode"])
def test_round_feedback_continues_the_same_child_with_a_new_claim(proposed_env, resume):
    sources, _, rounds = adapters(proposed_env)
    env, cases = proposed_env[2], proposed_env[4]
    access, store = env["access"], env["conversation"].store_ids[0]
    parent = accept_responsibility(proposed_env, starts_in=timedelta(hours=-2, minutes=-5))
    settings = PostgresManagerInteraction(env["app"])
    settings.change(
        access,
        store_id=store,
        case_id=parent.case_id,
        mode="collaborative",
        expected_version=0,
        idempotency_key="parent-feedback-choice",
    )
    _, due = claim_one(env)
    opened = rounds.ensure_due(due, owner="round-worker", salt_version=SALT)
    scope = GucTenantScope(access.tenant_id, access.actor_id, access.role)
    context = claimed_context(env, opened.run_id, scope)
    tools = PostgresManagerAgentFollowups(
        env["app"],
        operational_sources=sources,
        cases=cases,
        ledger=PostgresWakeupLedger(env["app"]),
        work_sources=PostgresManagerWorkSources(env["app"], expected_grant_sources=("bizinfo",)),
        retention_policy_ref="retention:round-feedback:test",
        retention_seconds=86400,
    )
    result = tools.record_result(
        context, opened.child_case_id, "이번 회차의 자료를 확인했습니다.", "round-result"
    )
    artifact = next(
        ref
        for ref in reversed(result.evidence_refs)
        if ref.startswith("manager-agent-case-result:")
    )
    tools.ask_owner(
        context,
        result.case_id,
        "이번 결과에 추가할 내용이 있나요?",
        "round-feedback",
        question_purpose="feedback",
        artifact_ref=artifact,
        expected_interaction_version=1,
    )
    env["admin"].execute(
        "UPDATE graph_runs SET status='cancelled' WHERE run_id=%s", (opened.run_id,)
    )
    notes = PostgresManagerAgentCaseNotes(env["app"])
    [question] = notes.pending_feedback(access, store_id=store)
    if resume == "reply":
        reply = notes.reply_feedback(
            question.binding.note_id,
            access,
            store_id=store,
            body="전 회차와 차이도 확인해 주세요.",
            idempotency_key="round-feedback-answer",
            artifact_ref=artifact,
            expected_interaction_version=question.binding.interaction_version,
        )
        due_at = reply.next_check_at
    else:
        current = settings.get(access, store_id=store, case_id=result.case_id)
        settings.change(
            access,
            store_id=store,
            case_id=result.case_id,
            mode="autonomous",
            expected_version=current.version,
            idempotency_key="round-feedback-release",
        )
        due_at = cases.load(result.case_id, scope, store_id=store).next_check_at
    sleep(max(0, (due_at - datetime.now(UTC)).total_seconds()) + 0.02)
    [claim] = PostgresManagerWakeupClaims(env["app"], purpose="case_agent_followup").claim_due(
        access.tenant_id,
        owner="round-followup",
        lease_seconds=120,
        limit=1,
        max_attempts=3,
    )
    wakeups = PostgresManagerAgentCaseWakeups(sources, proposed_env[0]._wakeups._runs)
    run = wakeups.ensure_due(claim, owner="round-followup", salt_version=SALT)
    assert run.run_id != opened.run_id and run.subject_id == result.case_id
    with pytest.raises(PermissionDenied):
        wakeups.ensure_due(claim, owner="round-followup", salt_version=SALT)
    next_context = claimed_context(env, run.run_id, scope)
    value = json.loads(sources.load_input(next_context))
    assert value["case_id"] == result.case_id and value["input_kind"] == "responsibility_round"
    if resume == "reply":
        assert value["owner_response"]["purpose"] == "feedback"
        assert value["owner_response"]["body"] == "전 회차와 차이도 확인해 주세요."
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_native_rounds").fetchone()["n"]
        == 1
    )
    assert env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0
    controls = PostgresManagerNativeResponsibilityControls(env["app"])
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, store)
    parent_id = str(
        env["admin"]
        .execute("SELECT responsibility_id FROM agent_manager_native_responsibilities")
        .fetchone()["responsibility_id"]
    )
    view = controls.get(identity, parent_id, store_id=store)
    controls.stop(
        identity,
        parent_id,
        store_id=store,
        expected_version=view.version,
        expected_stop_epoch=view.stop_epoch,
        idempotency_key="stop-resumed-round",
    )
    with pytest.raises(PermissionDenied):
        sources.assert_current(next_context)
    statuses = (
        env["admin"]
        .execute(
            "SELECT status,stop_requested_at,stop_reason FROM graph_runs "
            "WHERE run_id=ANY(%s::uuid[])",
            ([opened.run_id, run.run_id],),
        )
        .fetchall()
    )
    assert len(statuses) == 2 and all(
        row["status"] in {"cancelled", "cancelling"}
        or (
            row["status"] == "running"
            and row["stop_requested_at"] is not None
            and row["stop_reason"] == "manager.stop_after_step"
        )
        for row in statuses
    )
    assert (
        env["admin"]
        .execute("SELECT count(*) n FROM agent_wakeup_commitments WHERE status='active'")
        .fetchone()["n"]
        == 0
    )
