"""Authored only: actual writer action JSON and fresh private note/list scopes agree."""

from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.domain.entities.manager_case import resume_manager_case_monitoring
from src.domain.errors import PermissionDenied
from src.domain.value_objects.manager import NextActionKind
from src.infrastructure.persistence.manager_agent_case_notes import PostgresManagerAgentCaseNotes
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_check_recovery_pg import env as env
from test.integration.test_manager_agent_followups_pg import ask_owner
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = pytest.mark.integration


def saved_question(value):
    case = ask_owner(value)
    receipt = value["tools"].terminal_receipt(value["context"])
    return case, receipt.result_ref.rsplit(":", 1)[-1]


@pytest.mark.parametrize("env", ["owner", "hq_admin", "store_manager"], indirect=True)
def test_fresh_actor_scope_lists_the_exact_retained_question_from_actual_writer(followup_env):
    value = followup_env
    case, note_id = saved_question(value)
    access, store_id = value["env"]["access"], case.store_id
    with (
        value["env"]["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        cur.execute(
            "SELECT next_user_action->>'kind' AS kind FROM manager_cases "
            "WHERE tenant_id=%s AND case_id=%s",
            (access.tenant_id, case.case_id),
        )
        assert cur.fetchone()["kind"] == NextActionKind.PROVIDE_FACTS.value
    reader = PostgresManagerAgentCaseNotes(value["env"]["app"])
    note = reader.read_note(note_id, access, store_id=store_id)
    assert note is not None
    [pending] = reader.pending_questions(access, store_id=store_id)
    assert pending == note and pending.note_id == note_id
    assert reader.pending_questions(value["env"]["other"], store_id=store_id) == ()


@pytest.mark.security
@pytest.mark.parametrize("change", ["head", "role_revoked", "natural_expiry"])
def test_pending_question_cannot_survive_actual_current_head_role_or_retention_change(
    followup_env,
    monkeypatch,
    change,
):
    value = followup_env
    if change == "natural_expiry":
        monkeypatch.setattr(value["tools"], "_retention_seconds", 1)
    case, note_id = saved_question(value)
    access, store_id = value["env"]["access"], case.store_id
    reader = PostgresManagerAgentCaseNotes(value["env"]["app"])
    assert reader.pending_questions(access, store_id=store_id)[0].note_id == note_id
    if change == "head":
        now = datetime.now(UTC)
        resumed = resume_manager_case_monitoring(
            case=case,
            expected_tenant_id=case.tenant_id,
            expected_store_id=store_id,
            monitoring_ref="human:question-review-resume",
            next_check_at=now + timedelta(hours=1),
            event_id=str(uuid4()),
            idempotency_key="resume-question-head",
            actor_ref=access.actor_id,
            occurred_at=now,
        )
        value["cases"].compare_and_set(resumed, case.version, value["scope"], store_id=store_id)
    elif change == "role_revoked":
        value["env"]["admin"].execute(
            "UPDATE tenant_memberships SET status='revoked' WHERE tenant_id=%s AND user_id=%s",
            (access.tenant_id, access.actor_id),
        )
    else:
        sleep(1.1)
    if change == "role_revoked":
        with pytest.raises(PermissionDenied):
            reader.pending_questions(access, store_id=store_id)
    else:
        assert reader.pending_questions(access, store_id=store_id) == ()
        assert reader.read_note(note_id, access, store_id=store_id) is None
