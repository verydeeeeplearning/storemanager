"""P71-F019 + PLAN_70 7.7: the exact staff reply to a native contact wakes its own Case once.

Real native F03 CHECK Case -> `manager_prepare_staff_contact` -> human approval -> the existing
saga and APP publisher -> the staff member answers in the app (`submit_vacancy_response`) -> the
source-receipt intake (`consume_manager_agent_sources`) -> one new run on the same Case.
Controls: another staff member, a reply that came before the contact, another Case and a replay.
The only replaced object is the DB dispatch clock, as in `test_manager_staff_contact_native_pg`.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.rows import dict_row
from src.application.use_cases.consume_manager_agent_inputs import consume_manager_agent_sources
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.errors import PermissionDenied
from src.infrastructure.api.schedules import PostgresScheduleService, VacancyResponseBody
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_source_receipts import PostgresSourceReceiptInbox
from src.infrastructure.persistence.wakeup_repository import PostgresWakeupLedger

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_staff_contact_native_pg import (
    approve,
    at,
    count,
    prepare,
    set_clock,
)
from test.integration.test_manager_staff_contact_native_pg import (
    native_contact as native_contact,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


def deliver(item, request=None):
    """Prepare, approve and send the contact in daytime; return the preparation."""
    prepared = prepare(item, request=request)
    approve(item, prepared)
    set_clock(item.admin, at(item, 12, 0))
    sent = len((request or item.request).recipient_ids)
    assert item.worker.dispatch(item.scope, worker_id="reply:deliver") == sent
    assert count(item.admin, "manager_staff_contact_receipts", "result='app_available'") == sent
    return prepared


def answer(item, staff, key, response="available"):
    return PostgresScheduleService(item.app).submit_vacancy_response(
        ProductIdentity(item.owner.tenant_id, staff, "staff", item.owner.store_id),
        vacancy_id=item.vacancy,
        body=VacancyResponseBody(response=response, note=None, idempotency_key=key),
    )


@pytest.fixture
def intake(native_contact, proposed_env):
    repository, _original, _env, _state, _cases = proposed_env
    item = native_contact
    sources = PostgresManagerAgentOperationalSources(
        item.app, access_resolver=PostgresManagerConversationAccess(item.app), input_ttl_seconds=120
    )
    native = PostgresManagerAgentCaseWakeups(
        sources, repository._wakeups._runs, ledger=PostgresWakeupLedger(item.app)
    )

    def consume():
        return consume_manager_agent_sources(
            item.owner.tenant_id,
            inbox=PostgresSourceReceiptInbox(item.app),
            wakeups=native,
            owner="reply-worker",
            salt_version="native-source-v1",
        )

    item.consume = consume
    item.proposed = proposed_env
    return item


def source_wakeups(item):
    return item.admin.execute(
        "SELECT subject_id::text AS subject_id, run_id::text AS run_id FROM agent_manager_wakeups "
        "WHERE kind='source_receipt' ORDER BY prepared_at"
    ).fetchall()


def reply_receipts(item):
    return count(item.admin, "agent_source_event_receipts", "source='schedule.vacancy_replies'")


def test_exact_reply_to_a_delivered_contact_wakes_the_same_case_once(intake):
    item = intake
    deliver(item)
    first = answer(item, item.recipients[0], "reply:one")
    assert reply_receipts(item) == 1

    report = item.consume()
    assert report.errors == ()
    assert [(d.subject_id, d.status) for d in report.details] == [(item.case_id, "created")]
    wakes = source_wakeups(item)
    assert [w["subject_id"] for w in wakes] == [item.case_id]
    run_id = wakes[0]["run_id"]

    # The same reply sent again (same command key) creates no new receipt, no wake, no run.
    assert answer(item, item.recipients[0], "reply:one") == first
    assert reply_receipts(item) == 1
    again = item.consume()
    assert again.errors == () and again.details == ()
    assert [w["run_id"] for w in source_wakeups(item)] == [run_id]
    assert count(item.admin, "graph_runs", f"run_id='{run_id}' AND capability='mgr01'") == 1


def test_a_candidate_who_was_not_contacted_does_not_wake_the_case(intake):
    item = intake
    only_first = replace(item.request, recipient_ids=(item.recipients[0],))
    deliver(item, only_first)
    answer(item, item.recipients[1], "reply:uncontacted")
    report = item.consume()
    assert report.errors == ()
    assert [d.status for d in report.details] == ["no_run"]
    assert source_wakeups(item) == []

    # The contacted staff member is still bound to this Case and wakes it.
    answer(item, item.recipients[0], "reply:contacted")
    woke = item.consume()
    assert [(d.subject_id, d.status) for d in woke.details] == [(item.case_id, "created")]
    assert len(source_wakeups(item)) == 1


def test_a_reply_cannot_precede_the_contact_and_the_later_reply_wakes_the_case(intake):
    item = intake
    prepared = prepare(item)
    approve(item, prepared)
    # Approved, but still held at night: nothing reached the staff app, so the staff member
    # cannot even see the request. No reply and no source receipt can exist yet.
    set_clock(item.admin, at(item, 23, 0))
    assert item.worker.dispatch(item.scope, worker_id="reply:hold") == 0
    with pytest.raises(PermissionDenied):
        answer(item, item.recipients[0], "reply:early")
    assert reply_receipts(item) == 0
    assert item.consume().details == ()

    set_clock(item.admin, at(item, 12, 0))
    assert item.worker.dispatch(item.scope, worker_id="reply:send") == 2
    answer(item, item.recipients[0], "reply:after-contact", response="unavailable")
    late = item.consume()
    assert [(d.subject_id, d.status) for d in late.details] == [(item.case_id, "created")]
    assert len(source_wakeups(item)) == 1


def test_a_reply_wakes_only_the_case_that_made_the_contact(intake):
    item = intake
    repository, _original, env, _state, _cases = item.proposed
    day = item.day
    other = propose(
        item.proposed,
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.CHECK,
                "F03",
                "다른 결원 확인",
                due_at=datetime.now(UTC) + timedelta(hours=2),
                business_date=day,
            ),
        ),
        call_id="draft-other-case",
    )
    other_case = (
        repository.confirm(reviews(other), env["access"], idempotency_key="accept-other-f03")
        .outcomes[0]
        .case_id
    )
    assert other_case != item.case_id

    deliver(item)
    answer(item, item.recipients[0], "reply:two-cases")
    report = item.consume()
    assert report.errors == ()
    assert [(d.subject_id, d.status) for d in report.details] == [(item.case_id, "created")]
    assert [w["subject_id"] for w in source_wakeups(item)] == [item.case_id]
    assert other_case not in {w["subject_id"] for w in source_wakeups(item)}


def test_old_contact_path_still_reaches_its_case(intake):
    """The PLAN68 preparation table keeps its meaning until Phase 8 removes it."""
    item = intake
    preview = {
        "schema_version": 1,
        "contact": {
            "purpose": "transactional_information",
            "recipient_ids": [item.recipients[0]],
            "channel": "app",
            "message": "옛 경로 문구",
            "window_start": "2030-01-01T00:00:00+00:00",
            "window_end": "2030-01-02T00:00:00+00:00",
            "initial_count": 1,
            "followup_count": 0,
            "sender": {"kind": "human", "principal_id": item.owner.actor_id},
        },
        "manager_binding": {
            "tenant_id": item.owner.tenant_id,
            "store_id": item.owner.store_id,
            "decision_id": str(uuid4()),
            "decision_version": 1,
            "head_version": 1,
            "subject_kind": "case",
            "subject_id": item.case_id,
            "subject_version": 1,
            "stop_epoch": 0,
            "policy_version": 1,
            "policy_hash": "a" * 64,
            "basis_hash": "b" * 64,
            "canonical_decision_hash": "c" * 64,
        },
        "prepared_at": "2029-12-31T00:00:00+00:00",
        "review_expires_at": "2030-01-02T00:00:00+00:00",
        "private_snapshot_hash": "d" * 64,
    }
    cycle = item.admin.execute(
        "SELECT c.id FROM schedule_cycles c WHERE c.tenant_id=%s", (item.owner.tenant_id,)
    ).fetchone()
    item.admin.execute("SET session_replication_role = replica")
    item.admin.execute(
        "INSERT INTO manager_vacancy_contact_preparations(id,tenant_id,store_id,case_id,"
        "vacancy_id,cycle_id,cycle_version,candidate_input_watermark,vacancy_payload_hash,"
        "manager_contact_preview,manager_contact_semantic_hash,step_payloads,aggregate_steps,"
        "aggregate_payload_hash,execute_before,prepared_by,created_at,idempotency_key,request_hash)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb,%s::jsonb,%s,%s,%s,%s,%s,%s)",
        (
            str(uuid4()),
            item.owner.tenant_id,
            item.owner.store_id,
            item.case_id,
            item.vacancy,
            str(cycle["id"]),
            0,
            "e" * 64,
            "f" * 64,
            json.dumps(preview),
            "1" * 64,
            json.dumps([{}]),
            json.dumps([{}]),
            "2" * 64,
            "2030-01-02T00:00:00+00:00",
            item.owner.actor_id,
            "2029-12-31T00:00:00+00:00",
            "old-path",
            "3" * 64,
        ),
    )
    item.admin.execute("SET session_replication_role = DEFAULT")
    # The old preparation sends nothing here; only the ranking that makes the request reachable.
    with item.app() as conn, conn.transaction():
        item.scope.apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT * FROM schedule_vacancies WHERE tenant_id=%s AND id=%s",
                (item.owner.tenant_id, item.vacancy),
            )
            PostgresScheduleService(item.app)._create_candidate_snapshot(
                cur, item.owner, cur.fetchone()
            )
    item.admin.execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s", (item.context.identity.run_id,)
    )
    answer(item, item.recipients[0], "reply:old-path")
    report = item.consume()
    assert report.errors == ()
    assert [(d.subject_id, d.status) for d in report.details] == [(item.case_id, "created")]
