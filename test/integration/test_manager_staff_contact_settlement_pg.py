"""ctp: the contact tool settles the due promise its run was opened for.

A scheduled check run has to apply its due `case_agent_followup` promise, or the next due pass
closes the claim as `run_ended_unapplied` and hands the Case to a human, which cancels the
pending approval. A real model can prepare a contact and end the run without a settling tool.
These tests drive the real native F03 Case and run (the fixture of the native contact tests) with
the settlement wired in, the same wiring `build_manager_agent_tools` uses in production.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.manager_staff_contact import ManagerStaffContacts
from src.domain.entities.wakeup_commitment import CASE_AGENT_FOLLOWUP
from src.domain.errors import InvalidValue
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_staff_contact_native_pg import (
    approve,
    at,
    count,
    set_clock,
)
from test.integration.test_manager_staff_contact_native_pg import (
    native_contact as native_contact,
)

pytestmark = [pytest.mark.integration, pytest.mark.security]


def settling(item):
    """The use case with its follow-up settlement, as the production tool wiring builds it."""
    return ManagerStaffContacts(
        item.native,
        assert_current=item.native._sources.assert_current,
        followup_settlement=item.tools,
    )


def followups(item):
    return item.admin.execute(
        "SELECT commitment_id,status,reason_code,due_at,supersedes_id "
        "FROM agent_wakeup_commitments "
        "WHERE subject_id=%s AND purpose='case_agent_followup' ORDER BY created_at",
        (item.case_id,),
    ).fetchall()


def case_row(item):
    return item.admin.execute(
        "SELECT lifecycle,version,next_check_at FROM manager_cases WHERE case_id=%s",
        (item.case_id,),
    ).fetchone()


def receipts(item):
    return item.admin.execute(
        "SELECT action,terminal,before_version,after_version,result_ref "
        "FROM agent_manager_case_tool_receipts WHERE case_id=%s ORDER BY before_version",
        (item.case_id,),
    ).fetchall()


def due_pass(item):
    return PostgresManagerWakeupClaims(item.app, purpose=CASE_AGENT_FOLLOWUP).claim_due(
        item.owner.tenant_id, owner="ctp-worker", lease_seconds=120, limit=10, max_attempts=3
    )


def end_run(item, prepared):
    item.admin.execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s", (prepared.run_id,)
    )


def test_preparation_replaces_the_runs_due_promise_with_one_approval_wait_promise(native_contact):
    item = native_contact
    [due] = followups(item)
    assert due["status"] == "active"
    before = case_row(item)
    prepared = settling(item).prepare(item.context, item.request, "call-1")

    old, wait = followups(item)
    assert old["commitment_id"] == due["commitment_id"] and old["status"] == "superseded"
    assert wait["status"] == "active" and wait["reason_code"] == "contact_approval_wait"
    assert wait["supersedes_id"] == due["commitment_id"]
    # The promise waits until the contact window (and the approval review) ends.
    assert wait["due_at"] == prepared.window_end
    after = case_row(item)
    assert after["lifecycle"] == "monitoring" and after["next_check_at"] == wait["due_at"]
    assert after["version"] == before["version"] + 1 == prepared.case_version + 1
    [receipt] = receipts(item)
    assert (receipt["action"], receipt["terminal"]) == ("schedule_check", False)
    assert receipt["before_version"] == prepared.case_version
    assert receipt["result_ref"] == f"wakeup:{wait['commitment_id']}"
    approval = item.admin.execute(
        "SELECT status FROM approval_requests WHERE id=%s", (prepared.approval_request_id,)
    ).fetchone()
    assert approval["status"] == "pending"


@pytest.mark.parametrize("settled", [True, False], ids=["settled", "unsettled_control"])
def test_a_run_that_ends_after_the_contact_is_not_handed_over(native_contact, settled):
    item = native_contact
    service = settling(item) if settled else item.service
    prepared = service.prepare(item.context, item.request, "call-1")
    end_run(item, prepared)
    claims = due_pass(item)
    if settled:
        # The superseded promise is no longer claimable; the approval wait is not due yet.
        assert claims == []
        return
    # Control: the same run without the settlement ends unapplied and is handed to a human.
    [claim] = claims
    assert claim.claim.status.value == "attention"
    assert claim.claim.error_code == "run_ended_unapplied"


def test_approved_contact_is_still_released_and_sent_after_the_settlement(native_contact):
    item = native_contact
    prepared = settling(item).prepare(item.context, item.request, "call-1")
    approve(item, prepared)
    set_clock(item.admin, at(item, 12, 0))
    assert item.worker.dispatch(item.scope, worker_id="ctp:day") == 2
    assert count(item.admin, "notification_deliveries") == 2
    assert [r["status"] for r in followups(item)].count("active") == 1


def test_a_schedule_check_after_the_contact_supersedes_it_without_a_double_promise(native_contact):
    item = native_contact
    prepared = settling(item).prepare(item.context, item.request, "call-1")
    later = datetime.now(UTC) + timedelta(hours=24)
    item.tools.schedule_check(item.context, item.case_id, later, "call-2")

    rows = followups(item)
    assert [r["status"] for r in rows] == ["superseded", "superseded", "active"]
    assert rows[-1]["reason_code"] == "agent_next_check" and rows[-1]["due_at"] == later
    assert [(r["action"], r["terminal"]) for r in receipts(item)] == [("schedule_check", False)] * 2
    assert case_row(item)["next_check_at"] == later
    # Both receipts are non-terminal agent receipts, so the approval chain stays valid.
    approve(item, prepared)
    set_clock(item.admin, at(item, 12, 0))
    assert item.worker.dispatch(item.scope, worker_id="ctp:chain") == 2


def test_replaying_the_same_tool_call_settles_once(native_contact):
    item = native_contact
    service = settling(item)
    first = service.prepare(item.context, item.request, "call-1")
    assert service.prepare(item.context, item.request, "call-1") == first
    assert [r["status"] for r in followups(item)] == ["superseded", "active"]
    assert len(receipts(item)) == 1
    assert count(item.admin, "approval_requests") == 1


def test_failed_preparation_leaves_the_promise_and_the_case_alone(native_contact):
    item = native_contact
    before_rows, before_case = followups(item), case_row(item)
    night = at(item, 22, 30)
    refused = replace(item.request, starts_at=night, ends_at=night + timedelta(hours=2))
    with pytest.raises(InvalidValue):
        settling(item).prepare(item.context, refused, "call-1")
    assert followups(item) == before_rows and case_row(item) == before_case
    assert receipts(item) == [] and count(item.admin, "approval_requests") == 0


def test_a_run_without_an_active_promise_is_not_settled(native_contact):
    item = native_contact
    item.admin.execute(
        "UPDATE agent_wakeup_commitments SET status='cancelled',closed_at=clock_timestamp(),"
        "version=version+1,reason_code='test_closed' WHERE subject_id=%s",
        (item.case_id,),
    )
    before = case_row(item)
    prepared = settling(item).prepare(item.context, item.request, "call-1")
    assert [r["status"] for r in followups(item)] == ["cancelled"]
    assert receipts(item) == [] and case_row(item) == before
    assert prepared.case_version == before["version"]
