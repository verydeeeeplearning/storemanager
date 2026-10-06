"""K07 staff reply inbox reaches its exact reviewed staffing Case, not finance work."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.infrastructure.api.schedules import VacancyResponseBody
from src.infrastructure.persistence.manager_source_event_store import (
    PostgresSourceEventTargets,
    PostgresSourceReceiptInbox,
    _decode,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.manager_work_sources import PostgresManagerWorkSources

from test.builders import make_identity
from test.integration.test_manager_contact_preparation_pg import inquiry as inquiry
from test.integration.test_manager_contact_preparation_pg import (
    prepare,
)
from test.integration.test_manager_contact_source_transaction_pg import (
    StaffingGateway,
)
from test.integration.test_manager_contact_source_transaction_pg import (
    contact_source as contact_source,
)
from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import recheck_worker as recheck_worker
from test.integration.test_manager_recheck_tick_e2e_pg import wait_until_due
from test.integration.test_manager_source_inbox_pg import _service_principal, _stage
from test.integration.test_schedule_reply_receipts_pg import command, ready

pytestmark = [pytest.mark.integration, pytest.mark.security]


@pytest.fixture(autouse=True)
def matching_staffing_date(monkeypatch, request):
    # Only the controlled model's initial business date changes. The intake,
    # planning, confirm and evidence owners still create every actual source row.
    complete = StaffingGateway.complete
    offset = getattr(request, "param", 2)

    def complete_for_period(self, *args, **kwargs):
        result = complete(self, *args, **kwargs)
        if result.tool_calls[0].name == "ManagerInterpretationOutput":
            result.tool_calls[0].arguments["items"][0]["business_date"] = (
                (datetime.now(UTC) + timedelta(days=offset)).date().isoformat()
            )
        return result

    monkeypatch.setattr(StaffingGateway, "complete", complete_for_period)


def receipt(item, source_id):
    row = item.admin.execute(
        "SELECT * FROM agent_source_event_receipts WHERE source_row_id=%s", (source_id,)
    ).fetchone()
    assert row is not None
    return _decode(dict(row))


def staffing_read(item):
    start = item.admin.execute(
        "SELECT shift_start_at FROM schedule_vacancies WHERE id=%s", (item.vacancy,)
    ).fetchone()["shift_start_at"]
    identity = make_identity(
        tenant_id=item.owner.tenant_id,
        store_id=item.owner.store_id,
        actor_id=item.owner.actor_id,
        caller_actor_id=item.owner.actor_id,
        actor_role="owner",
        authority_context={
            "manager_feature_id": "F03",
            "manager_business_date": start.date().isoformat(),
        },
    )
    reader = PostgresManagerWorkSources(item.source.env["app"], expected_grant_sources=("bizinfo",))
    return reader.read(identity, GucTenantScope(item.owner.tenant_id))


def test_only_exact_prepared_vacancy_recipient_reaches_the_accepted_staffing_case(inquiry):
    item = inquiry
    ready(item, "response")
    prepare(item)
    saved = command(item, "response", "staff-source:route")
    targets = PostgresSourceEventTargets(item.source.env["app"]).find(receipt(item, saved.id))
    assert [target.target.case_id for target in targets] == [item.source.case_id]
    assert targets[0].target.store_id == item.owner.store_id
    assert targets[0].target.intent_id == str(
        item.admin.execute(
            "SELECT intent_id FROM agent_accepted_intent_snapshots WHERE case_id=%s",
            (item.source.case_id,),
        ).fetchone()["intent_id"]
    )


def test_three_reply_replays_publish_one_event_and_schedule_one_current_case_recheck(inquiry):
    item = inquiry
    ready(item, "response")
    prepare(item)
    saved = command(item, "response", "staff-source:inbox")
    assert command(item, "response", "staff-source:inbox") == saved
    assert command(item, "response", "staff-source:inbox") == saved
    _service_principal(item.source.env)
    report = _stage(item.source.env).run(item.owner.tenant_id)
    assert report.errors == ()
    assert report.outcomes == ((receipt(item, saved.id).receipt_id, "applied"),)
    again = _stage(item.source.env).run(item.owner.tenant_id)
    assert again.errors == () and again.outcomes == ()
    events = item.admin.execute(
        "SELECT * FROM agent_manager_events WHERE source='schedule.vacancy_replies'"
    ).fetchall()
    assert len(events) == 1
    assert events[0]["correlation_ref"].startswith("intent_draft:")
    assert events[0]["payload_ref"] == f"source-receipt:{receipt(item, saved.id).receipt_id}"
    case = item.admin.execute(
        "SELECT lifecycle,next_check_at FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
    ).fetchone()
    assert case["lifecycle"] == "monitoring" and isinstance(case["next_check_at"], datetime)
    commitments = item.admin.execute(
        "SELECT * FROM agent_wakeup_commitments WHERE subject_id=%s", (item.source.case_id,)
    ).fetchall()
    assert len(commitments) == 1 and commitments[0]["status"] == "active"
    assert commitments[0]["due_at"] == case["next_check_at"]
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
    assert item.admin.execute("SELECT count(*) AS n FROM approval_requests").fetchone()["n"] == 0


def test_staffing_reobservation_changes_its_minimal_watermark_after_a_reply(inquiry):
    item = inquiry
    ready(item, "response")
    before = staffing_read(item)
    saved = command(item, "response", "staff-source:observe")
    after = staffing_read(item)
    assert before["data"]["vacancy_reply_artifact_count"] == 0
    assert after["data"]["vacancy_reply_artifact_count"] == 1
    assert before["data"]["vacancy_reply_watermark"] != after["data"]["vacancy_reply_watermark"]
    assert "synthetic private staff reason" not in str(after)
    assert item.recipients[0] not in str(after) and "candidate_order" not in str(after)
    assert receipt(item, saved.id).status.value == "pending"


@pytest.mark.parametrize("matching_staffing_date", [-14], indirect=True)
def test_preparation_cannot_route_a_reply_into_a_different_accepted_work_week(inquiry, monkeypatch):
    from src.infrastructure.persistence.manager_contact_preparations import (
        PostgresManagerContactPreparations,
    )

    item = inquiry
    ready(item, "response")
    # Simulate a preparation created before the producer's weekly-period fence.
    # Restore that fence before exercising the unchanged real reply consumer.
    # The separate reviewed-period suite covers the current producer's refusal.
    with monkeypatch.context() as legacy:
        legacy.setattr(
            PostgresManagerContactPreparations,
            "_require_reviewed_period",
            staticmethod(lambda *_: None),
        )
        prepare(item)
    saved = command(item, "response", "staff-source:wrong-week")
    assert PostgresSourceEventTargets(item.source.env["app"]).find(receipt(item, saved.id)) == []


def test_a_candidate_outside_the_reviewed_recipient_list_does_not_wake_the_work(inquiry):
    item = inquiry
    ready(item, "response")
    prepare(item, contact=replace(item.contact, recipient_ids=item.recipients[:1]))
    saved = item.service.submit_vacancy_response(
        replace(item.owner, actor_id=item.recipients[1], role="staff"),
        vacancy_id=item.vacancy,
        body=VacancyResponseBody(response="available", idempotency_key="staff-source:other"),
    )
    assert PostgresSourceEventTargets(item.source.env["app"]).find(receipt(item, saved.id)) == []
    _service_principal(item.source.env)
    report = _stage(item.source.env).run(item.owner.tenant_id)
    assert report.errors == ()
    assert report.outcomes == ((receipt(item, saved.id).receipt_id, "no_target"),)
    assert (
        item.admin.execute(
            "SELECT count(*) AS n FROM agent_manager_events WHERE source='schedule.vacancy_replies'"
        ).fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize("change", ["row", "store", "actor", "hash"])
def test_actual_staff_source_validation_rejects_mismatched_receipt_binding(inquiry, change):
    from uuid import uuid4

    item = inquiry
    ready(item, "response")
    saved = command(item, "response", "staff-source:binding")
    original = receipt(item, saved.id)
    changes = {
        "row": {"source_row_id": str(uuid4())},
        "store": {"store_id": str(uuid4())},
        "actor": {"actor_ref": item.recipients[1]},
        "hash": {"payload_hash": "b" * 64},
    }
    inbox = PostgresSourceReceiptInbox(item.source.env["app"])
    assert inbox.source_mismatch(original) is None
    assert (
        inbox.source_mismatch(replace(original, **changes[change]))
        == {
            "row": "source_row_missing",
            "store": "source_scope_mismatch",
            "actor": "source_actor_mismatch",
            "hash": "payload_hash_mismatch",
        }[change]
    )


def test_normal_tick_consumes_one_staff_event_and_rechecks_the_same_case_without_a_model_call(
    inquiry, recheck_worker, monkeypatch
):
    item = inquiry
    ready(item, "response")
    prepare(item)
    saved = command(item, "response", "staff-source:real-tick")
    assert command(item, "response", "staff-source:real-tick") == saved
    assert command(item, "response", "staff-source:real-tick") == saved
    _service_principal(item.source.env)
    monkeypatch.setenv("MANAGER_SOURCE_EVENTS_ENABLED", "1")
    # Rebuild the actual default worker from durable state. This is a fresh
    # runtime instance in the same process, not an independent-process crash proof.
    runner, gateway, runtime = recheck_worker()
    assert runtime.source_event_pass is not None
    report = runner()
    assert report["manager_source_events_configured"] is True
    assert report["manager_source_event_errors"] == []
    assert report["manager_source_event_outcomes"] == [
        [item.owner.tenant_id, receipt(item, saved.id).receipt_id, "applied"]
    ]
    results = item.admin.execute(
        "SELECT * FROM agent_manager_recheck_results WHERE case_id=%s", (item.source.case_id,)
    ).fetchall()
    if not results:
        due = item.admin.execute(
            "SELECT next_check_at FROM manager_cases WHERE case_id=%s", (item.source.case_id,)
        ).fetchone()["next_check_at"]
        assert due - datetime.now(UTC) < timedelta(seconds=10)
        wait_until_due(due)
        runner()
        results = item.admin.execute(
            "SELECT * FROM agent_manager_recheck_results WHERE case_id=%s", (item.source.case_id,)
        ).fetchall()
    assert len(results) == 1
    result = results[0]
    assert result["source_coverage"] == "partial" and result["source_read_state"] == "no_baseline"
    assert result["source_digest"] and result["outcome"] == "keep_monitoring"
    assert staffing_read(item)["data"]["vacancy_reply_artifact_count"] == 1
    runs = item.admin.execute(
        "SELECT run_id,status FROM graph_runs "
        "WHERE runtime_identity->'authority_context'->>'manager_stage'='recheck'"
    ).fetchall()
    assert len(runs) == 1 and runs[0]["status"] == "completed"
    assert result["run_id"] == runs[0]["run_id"]
    assert gateway.stages == [], "source inbox and recheck must not invoke a model"
    replay = runner()
    assert replay["manager_source_event_outcomes"] == [] and replay["manager_wakeup_outcomes"] == []
    assert (
        item.admin.execute(
            "SELECT count(*) AS n FROM graph_runs "
            "WHERE runtime_identity->'authority_context'->>'manager_stage'='recheck'"
        ).fetchone()["n"]
        == 1
    )
    assert item.admin.execute("SELECT count(*) AS n FROM outbox").fetchone()["n"] == 0
