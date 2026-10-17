"""Actual private question -> retained human answer -> same Case native recheck."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from time import sleep
from uuid import uuid4

import pytest
from src.domain.entities.manager_case import transition_manager_case
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_agent_case_notes import PostgresManagerAgentCaseNotes
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import ask_owner, claimed_context
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def question(value, *, finish=True):
    case = ask_owner(value)
    note_id = value["tools"].terminal_receipt(value["context"]).result_ref.rsplit(":", 1)[-1]
    if finish:
        value["env"]["admin"].execute(
            "UPDATE graph_runs SET status='cancelled' WHERE run_id=%s",
            (value["context"].identity.run_id,),
        )
    return PostgresManagerAgentCaseNotes(value["env"]["app"]), case, note_id


def answer(
    notes, case, note_id, access, *, body="기존 기준으로 확인해 주세요.", key="owner-reply-one"
):
    return notes.reply(note_id, access, store_id=case.store_id, body=body, idempotency_key=key)


def test_answer_is_atomic_idempotent_and_reaches_actual_native_input(followup_env):
    value = followup_env
    notes, case, note_id = question(value)
    access, admin = value["env"]["access"], value["env"]["admin"]
    reply = answer(notes, case, note_id, access)
    assert answer(notes, case, note_id, access) == reply
    assert notes.pending_questions(access, store_id=case.store_id) == ()
    current = value["cases"].load(case.case_id, value["scope"], store_id=case.store_id)
    assert current.version == case.version + 1 and current.next_user_action is None
    assert reply.response_ref in current.evidence_refs
    assert (
        admin.execute("SELECT count(*) n FROM agent_manager_question_replies").fetchone()["n"] == 1
    )
    assert admin.execute("SELECT count(*) n FROM approval_requests").fetchone()["n"] == 0
    assert admin.execute("SELECT count(*) n FROM outbox").fetchone()["n"] == 0
    # Follow the real immutable promise rather than changing its signed due time.
    sleep(max(0, (reply.next_check_at - datetime.now(UTC)).total_seconds()) + 0.02)
    claims = PostgresManagerWakeupClaims(
        value["env"]["app"], purpose="case_agent_followup"
    ).claim_due(access.tenant_id, owner="reply-worker", lease_seconds=120, limit=1, max_attempts=3)
    result = PostgresManagerAgentCaseWakeups(
        value["sources"], value["repository"]._wakeups._runs
    ).ensure_due(claims[0], owner="reply-worker", salt_version="manager-routing-v1")
    context = claimed_context(value["env"], result.run_id, value["scope"])
    model_input = json.loads(value["sources"].load_input(context))
    assert model_input["owner_response"]["body"] == "기존 기준으로 확인해 주세요."
    assert model_input["owner_response"]["response_ref"] == reply.response_ref
    assert model_input["owner_response"]["question_ref"] == f"manager-agent-case-question:{note_id}"
    assert "어느 지시를 먼저" in model_input["owner_response"]["question"]
    # A reviewed/private source deletion must revoke even an already allocated native input.
    admin.execute("DELETE FROM agent_manager_case_notes WHERE note_id=%s", (note_id,))
    assert (
        admin.execute("SELECT count(*) n FROM agent_manager_question_replies").fetchone()["n"] == 0
    )
    with pytest.raises(PermissionDenied):
        value["sources"].load_input(context)


@pytest.mark.parametrize(
    "change", ["different_actor", "role_changed", "revoked", "head_changed", "producer_running"]
)
@pytest.mark.security
def test_no_write_after_original_actor_role_head_or_producer_changes(followup_env, change):
    value = followup_env
    notes, case, note_id = question(value, finish=change != "producer_running")
    access = value["env"]["access"]
    if change == "different_actor":
        access = value["env"]["other"]
    elif change == "role_changed":
        access = replace(access, role="hq_admin" if access.role != "hq_admin" else "owner")
    elif change == "revoked":
        value["env"]["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
            (access.tenant_id, access.actor_id),
        )
    elif change == "head_changed":
        changed = transition_manager_case(
            case=case,
            expected_tenant_id=case.tenant_id,
            expected_store_id=case.store_id,
            target=CaseLifecycle.CANCELLED,
            event_id=str(uuid4()),
            idempotency_key="cancel-question",
            actor_type="human",
            actor_ref=access.actor_id,
            occurred_at=datetime.now(UTC),
        )
        value["cases"].compare_and_set(
            changed, case.version, value["scope"], store_id=case.store_id
        )
    with pytest.raises((PermissionDenied, IllegalTransition)):
        answer(notes, case, note_id, access)
    assert (
        value["env"]["admin"]
        .execute("SELECT count(*) n FROM agent_manager_question_replies")
        .fetchone()["n"]
        == 0
    )


def test_an_answer_cannot_be_replaced_by_a_different_retry(followup_env):
    notes, case, note_id = question(followup_env)
    access = followup_env["env"]["access"]
    answer(notes, case, note_id, access)
    with pytest.raises(IllegalTransition):
        answer(
            notes, case, note_id, access, body="바뀐 기준으로 진행해 주세요.", key="owner-reply-one"
        )
    with pytest.raises(IllegalTransition):
        answer(notes, case, note_id, access, key="different-request")


@pytest.mark.security
@pytest.mark.parametrize("body", ["010-1234-5678로 연락해 주세요.", "password=synthetic-example"])
def test_private_reply_storage_reuses_the_existing_intake_privacy_boundary(followup_env, body):
    notes, case, note_id = question(followup_env)
    with pytest.raises(InvalidValue):
        answer(notes, case, note_id, followup_env["env"]["access"], body=body)
    assert (
        followup_env["env"]["admin"]
        .execute("SELECT count(*) n FROM agent_manager_question_replies")
        .fetchone()["n"]
        == 0
    )
