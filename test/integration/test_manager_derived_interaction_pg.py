"""An accepted Task's delegated child keeps its choice, privacy and original objective."""

import json
from datetime import UTC, datetime
from time import sleep

import pytest
from psycopg.errors import ForeignKeyViolation
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_accepted_goal_projection import (
    PostgresManagerAcceptedGoals,
)
from src.infrastructure.persistence.manager_agent_case_notes import PostgresManagerAgentCaseNotes
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks
from src.infrastructure.persistence.manager_interaction import PostgresManagerInteraction
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_followups_pg import native_task_env as native_task_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_derived_task_pg import GRANT, request, write_policy

pytestmark = pytest.mark.integration


def test_derived_choice_and_feedback_continue_the_same_delegated_task(native_task_env, monkeypatch):
    value = native_task_env
    env, sources, scope = value["env"], value["sources"], value["scope"]
    access, store = env["access"], value["context"].identity.store_id
    settings = PostgresManagerInteraction(env["app"])
    parent = settings.change(
        access,
        store_id=store,
        case_id=value["case_id"],
        mode="collaborative",
        expected_version=0,
        idempotency_key="derived-parent-choice",
    )
    write_policy(env, "F06", allowed=(GRANT,))
    tasks = PostgresManagerDerivedTasks(
        sources,
        value["repository"]._wakeups._runs,
        retention_policy_ref="retention:derived-choice:test",
        retention_seconds=86400,
        salt_version="derived-choice-v1",
        delegation=PostgresStandingDelegation(),
    )
    child = tasks.open(value["context"], request("F06", "지원사업 자료 확인", ()), "derived-choice")
    assert child.opened
    choice = settings.get(access, store_id=store, case_id=child.child_case_id)
    assert choice.source == "inherited" and choice.mode == "collaborative"
    assert (
        choice.inherited_from_case_id == parent.case_id
        and choice.inherited_from_version == parent.version
    )
    context = claimed_context(env, child.run_id, scope)
    result = value["tools"].record_result(
        context, child.child_case_id, "지원사업 자료를 확인했습니다.", "derived-result"
    )
    artifact = next(
        ref
        for ref in reversed(result.evidence_refs)
        if ref.startswith("manager-agent-case-result:")
    )
    value["tools"].ask_owner(
        context,
        result.case_id,
        "이 결과에서 더 확인할 내용이 있나요?",
        "derived-feedback",
        question_purpose="feedback",
        artifact_ref=artifact,
        expected_interaction_version=choice.version,
    )
    env["admin"].execute(
        "UPDATE graph_runs SET status='cancelled' WHERE run_id=%s", (child.run_id,)
    )
    notes = PostgresManagerAgentCaseNotes(env["app"])
    [question] = notes.pending_feedback(access, store_id=store)
    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role, store)
    case = value["cases"].load(child.child_case_id, scope, store_id=store)
    original = PostgresManagerAcceptedGoals(env["app"]).conversation_context(identity, case)
    assert original["conversation_id"] == env["conversation"].conversation_id
    activities = env["repo"].activities(
        env["conversation"].conversation_id,
        access,
        as_of=datetime.now(UTC),
        before=None,
        limit=100,
        now=datetime.now(UTC),
    )
    assert {a.kind for a in activities if a.case_id == case.case_id} == {"artifact", "feedback"}
    with pytest.raises(PermissionDenied):
        env["repo"].activities(
            env["conversation"].conversation_id,
            env["other"],
            as_of=datetime.now(UTC),
            before=None,
            limit=100,
            now=datetime.now(UTC),
        )
    reply = notes.reply_feedback(
        question.binding.note_id,
        access,
        store_id=store,
        body="신청 조건도 비교해 주세요.",
        idempotency_key="derived-feedback-answer",
        artifact_ref=artifact,
        expected_interaction_version=question.binding.interaction_version,
    )
    sleep(max(0, (reply.next_check_at - datetime.now(UTC)).total_seconds()) + 0.02)
    [claim] = PostgresManagerWakeupClaims(env["app"], purpose="case_agent_followup").claim_due(
        access.tenant_id,
        owner="derived-feedback",
        lease_seconds=120,
        limit=1,
        max_attempts=3,
    )
    allocator = PostgresManagerAgentCaseWakeups(sources, value["repository"]._wakeups._runs)
    before_runs = env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"]
    with monkeypatch.context() as patch:
        patch.setattr(allocator._claims, "save_in_transaction", lambda *_: None)
        with pytest.raises(ForeignKeyViolation, match="derived.*claim"):
            allocator.ensure_due(claim, owner="derived-feedback", salt_version="derived-choice-v1")
    assert env["admin"].execute("SELECT count(*) n FROM graph_runs").fetchone()["n"] == before_runs
    run = allocator.ensure_due(
        claim,
        owner="derived-feedback",
        salt_version="derived-choice-v1",
    )
    assert run.subject_id == case.case_id and run.run_id != child.run_id
    next_context = claimed_context(env, run.run_id, scope)
    source = json.loads(sources.load_input(next_context))
    assert source["input_kind"] == "derived_task" and source["case_id"] == case.case_id
    assert source["owner_response"]["purpose"] == "feedback"
    assert source["owner_response"]["body"] == "신청 조건도 비교해 주세요."
    assert (
        env["admin"].execute("SELECT count(*) n FROM agent_manager_derived_tasks").fetchone()["n"]
        == 1
    )
    assert env["admin"].execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0
    waiting = value["tools"].ask_owner(
        next_context,
        case.case_id,
        "실제 신청 자격을 확인할 수 있는 자료가 있나요?",
        "derived-facts",
    )
    current = settings.get(access, store_id=store, case_id=case.case_id)
    settings.change(
        access,
        store_id=store,
        case_id=case.case_id,
        mode="autonomous",
        expected_version=current.version,
        idempotency_key="derived-facts-still-required",
    )
    after = value["cases"].load(case.case_id, scope, store_id=store)
    assert after.version == waiting.version and after.next_user_action == waiting.next_user_action
    assert len(notes.pending_questions(access, store_id=store)) == 1
    assert notes.pending_feedback(access, store_id=store) == ()
