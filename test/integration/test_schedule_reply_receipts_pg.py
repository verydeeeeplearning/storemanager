"""K07 actual staff source writes leave one durable receipt in the same commit."""

from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest
from psycopg.errors import CheckViolation
from psycopg.rows import dict_row
from src.domain.entities.source_event_receipt import source_payload_hash
from src.domain.services.korea_time import KST
from src.infrastructure.api.schedules import (
    VacancyObjectionBody,
    VacancyResponseBody,
    VacancyWithdrawalBody,
)
from src.infrastructure.persistence.manager_source_event_store import (
    PostgresSourceReceiptInbox,
    _decode,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_contact_preparation_pg import inquiry as inquiry
from test.integration.test_manager_contact_source_transaction_pg import (
    contact_source as contact_source,
)
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_schedule_artifact_privacy_pg import detect

pytestmark = [pytest.mark.integration, pytest.mark.security]

_SOURCE = "schedule.vacancy_replies"
_PRIVATE = "synthetic private staff reason, never an event payload"


def command(item, operation, key):
    mine = replace(item.owner, actor_id=item.recipients[0], role="staff")
    if operation == "response":
        return item.service.submit_vacancy_response(
            mine,
            vacancy_id=item.vacancy,
            body=VacancyResponseBody(response="available", note=_PRIVATE, idempotency_key=key),
        )
    if operation == "withdrawal":
        return item.service.withdraw_vacancy_response(
            mine,
            vacancy_id=item.vacancy,
            body=VacancyWithdrawalBody(reason=_PRIVATE, idempotency_key=key),
        )
    return item.service.create_vacancy_objection(
        mine,
        vacancy_id=item.vacancy,
        body=VacancyObjectionBody(reason=_PRIVATE, idempotency_key=key),
    )


def ready(item, operation):
    detect(item)
    if operation == "withdrawal":
        return command(item, "response", "staff-source:initial")
    return None


def snapshot(item):
    result = {}
    for table in (
        "schedule_vacancy_artifacts",
        "agent_source_event_receipts",
        "manager_cases",
        "manager_case_events",
        "manager_case_links",
        "notification_deliveries",
        "outbox",
        "shifts",
    ):
        result[table] = tuple(
            row["digest"]
            for row in item.admin.execute(
                f"SELECT md5(to_jsonb(source_row)::text) AS digest "
                f"FROM {table} source_row ORDER BY digest"
            ).fetchall()
        )
    return result


@pytest.mark.parametrize("operation", ["response", "withdrawal", "objection"])
def test_three_exact_staff_replays_keep_one_pending_source_receipt(inquiry, operation):
    item = inquiry
    previous = ready(item, operation)
    key = f"staff-source:{uuid4()}"
    original = command(item, operation, key)
    assert command(item, operation, key) == command(item, operation, key) == original
    # A separate normal app connection sees the already committed source and inbox row.
    with (
        item.source.env["app"]() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        GucTenantScope(item.owner.tenant_id).apply(conn)
        rows = cur.execute(
            "SELECT * FROM agent_source_event_receipts WHERE tenant_id=%s "
            "AND source=%s AND source_row_id=%s",
            (item.owner.tenant_id, _SOURCE, original.id),
        ).fetchall()
        assert len(rows) == 1
        (receipt,) = rows
        source = cur.execute(
            "SELECT artifact_kind,payload FROM schedule_vacancy_artifacts "
            "WHERE tenant_id=%s AND id=%s",
            (item.owner.tenant_id, original.id),
        ).fetchone()
        start = cur.execute(
            "SELECT shift_start_at FROM schedule_vacancies WHERE id=%s", (item.vacancy,)
        ).fetchone()["shift_start_at"]
    expected = {"vacancy_id": item.vacancy, "artifact_kind": source["artifact_kind"]}
    if operation == "response":
        expected["response"] = "available"
    elif operation == "withdrawal":
        assert previous is not None
        expected["withdrawn_response_id"] = previous.id
    else:
        expected["review_required"] = True
    assert receipt["payload_hash"] == source_payload_hash(expected)
    assert str(receipt["store_id"]) == item.owner.store_id
    assert receipt["business_date"] == start.astimezone(KST).date()
    assert receipt["actor_ref"] == item.recipients[0]
    assert (
        receipt["status"] == "pending" and receipt["claim_generation"] == receipt["attempts"] == 0
    )
    assert receipt["available_at"] == receipt["created_at"] == receipt["updated_at"]
    assert _PRIVATE not in str(receipt) and "payload" not in receipt


@pytest.mark.parametrize("operation", ["response", "withdrawal", "objection"])
def test_receipt_insert_failure_rolls_back_the_actual_staff_command(inquiry, operation):
    item = inquiry
    ready(item, operation)
    before = snapshot(item)
    item.admin.execute(
        "CREATE FUNCTION public.reject_owned_staff_receipt() RETURNS trigger "
        "LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic receipt failure' "
        "USING ERRCODE='23514'; END $$"
    )
    item.admin.execute(
        "CREATE TRIGGER owned_staff_receipt_failure BEFORE INSERT ON agent_source_event_receipts "
        "FOR EACH ROW WHEN (NEW.source='schedule.vacancy_replies') "
        "EXECUTE FUNCTION public.reject_owned_staff_receipt()"
    )
    try:
        with pytest.raises(CheckViolation, match="synthetic receipt failure"):
            command(item, operation, f"staff-source:fail:{uuid4()}")
        assert snapshot(item) == before
    finally:
        item.admin.execute(
            "DROP TRIGGER owned_staff_receipt_failure ON agent_source_event_receipts"
        )
        item.admin.execute("DROP FUNCTION public.reject_owned_staff_receipt()")


@pytest.mark.parametrize("response", ["partially_available", "unavailable", "question"])
def test_actual_other_reply_shapes_keep_their_minimal_source_hash(inquiry, response):
    item = inquiry
    detect(item)
    windows = []
    if response == "partially_available":
        start = item.admin.execute(
            "SELECT shift_start_at FROM schedule_vacancies WHERE id=%s", (item.vacancy,)
        ).fetchone()["shift_start_at"]
        windows = [{"start_at": start, "end_at": start + timedelta(hours=1)}]
    body = VacancyResponseBody(
        response=response,
        note=_PRIVATE,
        available_windows=windows,
        idempotency_key=f"staff-source:shape:{response}",
    )
    mine = replace(item.owner, actor_id=item.recipients[0], role="staff")
    saved = item.service.submit_vacancy_response(mine, vacancy_id=item.vacancy, body=body)
    expected = {
        "vacancy_id": item.vacancy,
        "artifact_kind": "candidate_response",
        "response": response,
    }
    if response == "partially_available":
        expected["available_windows"] = [
            window.model_dump(mode="json") for window in body.available_windows
        ]
    rows = item.admin.execute(
        "SELECT * FROM agent_source_event_receipts WHERE source_row_id=%s", (saved.id,)
    ).fetchall()
    assert len(rows) == 1 and rows[0]["payload_hash"] == source_payload_hash(expected)
    assert _PRIVATE not in str(rows)
    assert (
        PostgresSourceReceiptInbox(item.source.env["app"]).source_mismatch(_decode(dict(rows[0])))
        is None
    )


@pytest.mark.parametrize("inquiry", [{"shift_hour": 23, "followup_seconds": 1800}], indirect=True)
def test_actual_receipt_and_inbox_share_the_korea_day_across_utc_midnight(inquiry):
    item = inquiry
    ready(item, "response")
    saved = command(item, "response", "staff-source:korea-midnight")
    row = item.admin.execute(
        "SELECT * FROM agent_source_event_receipts WHERE source_row_id=%s", (saved.id,)
    ).fetchone()
    start = item.admin.execute(
        "SELECT shift_start_at FROM schedule_vacancies WHERE id=%s", (item.vacancy,)
    ).fetchone()["shift_start_at"]
    assert row["business_date"] == start.astimezone(KST).date()
    assert row["business_date"] != start.date()
    assert (
        PostgresSourceReceiptInbox(item.source.env["app"]).source_mismatch(_decode(dict(row)))
        is None
    )
