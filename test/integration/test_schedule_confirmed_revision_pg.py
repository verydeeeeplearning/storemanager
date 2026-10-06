"""U08 actual approval -> queue resume -> revision publication, synthetic PG only."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.infrastructure.outbox.aggregate_dispatch import (
    AggregateSagaWorker,
    PostgresAggregateDispatchAuthorizer,
)
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.runtime.schedule_approval import build_schedule_aggregate_registry

from test.conftest import DB_STORE_A, DB_TENANT_A
from test.integration.test_schedule_api_pg import _auth, _draft_payload
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_single_owner_approval_pg import (
    _approve,
    _dispatch,
    _settle,
    _staged,
)

pytestmark = pytest.mark.integration


def _worker(app_conn_factory):
    return AggregateSagaWorker(
        PostgresAggregateSagaService(app_conn_factory),
        build_schedule_aggregate_registry(app_conn_factory),
        PostgresAggregateDispatchAuthorizer(app_conn_factory),
    )


def _resume(state, label):
    (claim,) = state.queue.claim_due(label, state.scope, limit=1)
    assert claim.run_id == state.run_id and claim.status == "resuming"
    outcome = state.driver(claim, state.scope)
    assert outcome.done and outcome.termination_reason == "completed"
    _settle(state.queue, claim, state.scope, outcome)


def _initial(schedule_client, app_conn_factory):
    state = _staged(schedule_client, app_conn_factory)
    _approve(state)
    _resume(state, "revision-initial-resume")
    _dispatch(state, app_conn_factory)
    return state


def _draft(state, *, version=1, key="revision:draft", start=2, end=6, assignment_id="assignment-a"):
    body = _draft_payload(version, key=key, start_hour=start)
    body["assignments"][0].update(
        assignment_id=assignment_id,
        end_at=datetime(2026, 7, 13, end, tzinfo=UTC).isoformat(),
        break_minutes=30,
    )
    result = state.runtime.post(
        f"/v1/schedules/cycles/{state.prepared['cycle_id']}/drafts",
        headers=_auth("requester"),
        json=body,
    )
    assert result.status_code == 201 and result.json()["approval_ready"], result.text
    return result.json()


def _prepare(state, draft, *, key="revision:prepare"):
    result = state.runtime.post(
        f"/v1/schedules/drafts/{draft['id']}/approval-request",
        headers=_auth("requester"),
        json={
            "channel": "app",
            "expected_cost_per_recipient_krw": 0,
            "execute_before": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
            "idempotency_key": key,
        },
    )
    assert result.status_code == 201 and result.json()["runtime_linkage_status"] == "queued", (
        result.text
    )
    prepared = result.json()
    run_id = prepared["run_id"]
    (claim,) = state.queue.claim_due("revision-stage", state.scope, limit=1)
    assert claim.run_id == run_id
    outcome = state.driver(claim, state.scope)
    assert not outcome.done and outcome.termination_reason == "waiting_approval"
    _settle(state.queue, claim, state.scope, outcome)
    approval = state.admin.execute(
        "SELECT * FROM approval_requests WHERE run_id=%s", (run_id,)
    ).fetchone()
    assert approval["status"] == "pending"
    return SimpleNamespace(
        **{**vars(state), "prepared": prepared, "run_id": run_id, "approval": approval}
    )


def _approve_revision(state):
    result = state.runtime.post(
        f"/v1/approvals/approval:{state.approval['id']}/decision",
        headers=_auth("approver"),
        json={"decision": "approve", "expected_preview_hash": state.approval["preview_hash"]},
    )
    assert result.status_code == 200, result.text
    assert (
        state.admin.execute(
            "SELECT count(*) AS n FROM outbox WHERE approval_request_id=%s", (state.approval["id"],)
        ).fetchone()["n"]
        == 1
    )
    _resume(state, "revision-approved-resume")


def _assert_rejected(state):
    # dispatch counts completed effects, not attempted or permanently rejected steps.
    rows = state.admin.execute(
        "SELECT step.status FROM approved_action_steps step JOIN outbox parent "
        "ON parent.tenant_id=step.tenant_id AND parent.id=step.aggregate_outbox_id "
        "WHERE parent.approval_request_id=%s ORDER BY step.step_index",
        (state.approval["id"],),
    ).fetchall()
    assert [row["status"] for row in rows] == ["failed", "cancelled"]
    assert (
        state.admin.execute(
            "SELECT status FROM outbox WHERE approval_request_id=%s", (state.approval["id"],)
        ).fetchone()["status"]
        == "dead_letter"
    )


def _publication(state):
    return state.admin.execute("SELECT * FROM shifts ORDER BY id").fetchall()


def _staff(state):
    result = state.client.get(
        "/v1/schedules/me",
        headers=_auth("staff-a"),
        params={"store_id": DB_STORE_A, "date_from": "2026-07-13", "date_to": "2026-07-19"},
    )
    assert result.status_code == 200, result.text
    return result.json()["data"]["shifts"]


def test_revision_requires_new_schema_and_preserves_old_publication_until_approved(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    before = _publication(state)
    old = state.admin.execute("SELECT * FROM schedule_confirmations").fetchone()
    draft = _draft(state)
    revision = _prepare(state, draft)
    assert (
        revision.prepared["aggregate_steps"][0]["tool_schema_hash"]
        == "schema:schedule-shift-version-commit:v2"
    )
    payload = revision.prepared["step_payloads"][0]
    assert payload["previous_confirmation_id"] == str(old["id"])
    assert payload["previous_draft_version"] == 1
    assert payload["previous_aggregate_payload_hash"] == old["aggregate_payload_hash"]
    assert _publication(state) == before
    assert _staff(state)[0]["start_at"] == "2026-07-13T00:00:00Z"
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_confirmations").fetchone()["n"] == 1
    )


def test_changed_time_with_same_assignment_id_atomically_replaces_owned_rows_and_retains_receipts(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    old_confirmation = state.admin.execute("SELECT * FROM schedule_confirmations").fetchone()
    old_shift = _publication(state)[0]
    manual_id = str(uuid4())
    state.admin.execute(
        "INSERT INTO shifts(id,tenant_id,store_id,shift_id,staff_id,start_at,end_at,status) "
        "VALUES "
        "(%s,%s,%s,'manual:other','staff-b','2026-07-14T00:00:00Z','2026-07-14T01:00:00Z','committed')",
        (manual_id, DB_TENANT_A, DB_STORE_A),
    )
    manual = state.admin.execute("SELECT * FROM shifts WHERE id=%s", (manual_id,)).fetchone()
    revision = _prepare(state, _draft(state))
    _approve_revision(revision)
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="actual-revision") == 2
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="exact-replay") == 0
    rows = _publication(state)
    assert len(rows) == 3
    retained = next(row for row in rows if row["id"] == old_shift["id"])
    assert retained["status"] == "superseded"
    assert {k: v for k, v in retained.items() if k != "status"} == {
        k: v for k, v in old_shift.items() if k != "status"
    }
    assert next(row for row in rows if str(row["id"]) == manual_id) == manual
    latest = next(
        row for row in rows if row["staff_id"] == "staff-a" and row["status"] == "committed"
    )
    assert latest["start_at"] == datetime(2026, 7, 13, 2, tzinfo=UTC)
    assert latest["end_at"] == datetime(2026, 7, 13, 6, tzinfo=UTC)
    assert latest["schedule_assignment_id"] == "assignment-a"
    assert latest["shift_id"] == f"f03:{state.prepared['cycle_id']}:v2:assignment-a"
    confirmations = state.admin.execute(
        "SELECT * FROM schedule_confirmations ORDER BY draft_version"
    ).fetchall()
    assert len(confirmations) == 2 and confirmations[0] == old_confirmation
    assert latest["schedule_confirmation_id"] == confirmations[1]["id"]
    cycle = state.admin.execute("SELECT confirmed_version FROM schedule_cycles").fetchone()
    assert cycle["confirmed_version"] == 2
    assert len(_staff(state)) == 1 and _staff(state)[0]["start_at"] == "2026-07-13T02:00:00Z"


def test_assignment_collision_rolls_back_entire_new_confirmation(schedule_client, app_conn_factory):
    state = _staged(schedule_client, app_conn_factory)
    manual_id = str(uuid4())
    state.admin.execute(
        "INSERT INTO shifts(id,tenant_id,store_id,shift_id,staff_id,start_at,end_at,status) "
        "VALUES "
        "(%s,%s,%s,'assignment-a','staff-b','2026-07-14T00:00:00Z','2026-07-14T01:00:00Z','committed')",
        (manual_id, DB_TENANT_A, DB_STORE_A),
    )
    manual = _publication(state)
    _approve_revision(state)
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="collision-rejected") == 0
    _assert_rejected(state)
    assert _publication(state) == manual
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_confirmations").fetchone()["n"] == 0
    )
    assert (
        state.admin.execute("SELECT confirmed_version FROM schedule_cycles").fetchone()[
            "confirmed_version"
        ]
        is None
    )
    assert (
        state.admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"]
        == 0
    )


@pytest.mark.parametrize(
    "alteration",
    ["end_at=end_at+interval '5 minutes'", "shift_id='manual:changed-reference'"],
)
def test_altered_prior_row_refuses_revision_without_overwriting_manual_change(
    schedule_client, app_conn_factory, alteration
):
    state = _initial(schedule_client, app_conn_factory)
    revision = _prepare(state, _draft(state))
    _approve_revision(revision)
    # The fragments above are fixed test values, never request input.
    state.admin.execute(f"UPDATE shifts SET {alteration} WHERE status='committed'")
    before = _publication(state)
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="changed-prior-rejected") == 0
    _assert_rejected(revision)
    assert _publication(state) == before
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_confirmations").fetchone()["n"] == 1
    )
    assert (
        state.admin.execute("SELECT confirmed_version FROM schedule_cycles").fetchone()[
            "confirmed_version"
        ]
        == 1
    )


def test_new_source_after_revision_approval_preserves_prior_publication(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    revision = _prepare(state, _draft(state))
    _approve_revision(revision)
    before = _publication(state)
    result = state.client.put(
        f"/v1/schedules/cycles/{state.prepared['cycle_id']}/availability/me",
        headers=_auth("staff-a"),
        json={
            "expected_version": 1,
            "available_windows": [
                {"start_at": "2026-07-13T03:00:00Z", "end_at": "2026-07-13T08:00:00Z"}
            ],
            "idempotency_key": "revision:late-input",
        },
    )
    assert result.status_code == 200, result.text
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="stale-source-refused") == 0
    _assert_rejected(revision)
    assert _publication(state) == before
    assert (
        state.admin.execute("SELECT confirmed_version FROM schedule_cycles").fetchone()[
            "confirmed_version"
        ]
        == 1
    )


def test_new_draft_cancels_only_its_prior_queued_schedule_notice(schedule_client, app_conn_factory):
    state = _initial(schedule_client, app_conn_factory)
    old = state.admin.execute("SELECT * FROM notification_deliveries").fetchone()
    assert old["status"] == "queued"
    unrelated_id = str(uuid4())
    state.admin.execute(
        "INSERT INTO "
        "notification_deliveries(id,tenant_id,channel,template_id,"
        "target_ref,idempotency_key,status) "
        "VALUES (%s,%s,'app','other:v1','staff-a','unrelated-notice','queued')",
        (unrelated_id, DB_TENANT_A),
    )
    _draft(state)
    assert (
        state.admin.execute(
            "SELECT status FROM notification_deliveries WHERE id=%s", (old["id"],)
        ).fetchone()["status"]
        == "cancelled"
    )
    assert (
        state.admin.execute(
            "SELECT status FROM notification_deliveries WHERE id=%s", (unrelated_id,)
        ).fetchone()["status"]
        == "queued"
    )
    assert len(_staff(state)) == 1


@pytest.mark.parametrize("past_status", ["sent", "delivered"])
def test_new_draft_does_not_recall_sent_or_delivered_evidence(
    schedule_client, app_conn_factory, past_status
):
    state = _initial(schedule_client, app_conn_factory)
    # Synthetic stored provider status only: no real provider or delivery acceptance claim.
    state.admin.execute("UPDATE notification_deliveries SET status=%s", (past_status,))
    before = state.admin.execute("SELECT * FROM notification_deliveries").fetchone()
    _draft(state)
    assert state.admin.execute("SELECT * FROM notification_deliveries").fetchone() == before


def test_two_approvals_for_one_revision_cannot_materialize_two_publications(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    draft = _draft(state)
    one = _prepare(state, draft, key="revision:first")
    _approve_revision(one)
    two = _prepare(state, draft, key="revision:second")
    _approve_revision(two)
    # Normal worker processes both exact approved aggregates; only one publication wins.
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="two-revision-approvals") == 2
    statuses = state.admin.execute(
        "SELECT status FROM outbox WHERE approval_request_id IN (%s,%s)",
        (one.approval["id"], two.approval["id"]),
    ).fetchall()
    assert sorted(row["status"] for row in statuses) == ["dead_letter", "dispatched"]
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_confirmations").fetchone()["n"] == 2
    )
    assert (
        state.admin.execute("SELECT count(*) AS n FROM shifts WHERE status='committed'").fetchone()[
            "n"
        ]
        == 1
    )
    assert (
        state.admin.execute(
            "SELECT count(*) AS n FROM shifts WHERE status='superseded'"
        ).fetchone()["n"]
        == 1
    )


def test_two_initial_approvals_use_distinct_receipts_and_publish_only_once(
    schedule_client, app_conn_factory
):
    state = _staged(schedule_client, app_conn_factory)
    _approve_revision(state)
    draft = {"id": state.prepared["draft_id"]}
    other = _prepare(state, draft, key="initial:second-prepare")
    _approve_revision(other)
    assert (
        state.prepared["aggregate_steps"][0]["idempotency_key"]
        != (other.prepared["aggregate_steps"][0]["idempotency_key"])
    )
    assert _worker(app_conn_factory).dispatch(state.scope, worker_id="two-initial-approvals") == 2
    statuses = state.admin.execute(
        "SELECT status FROM outbox WHERE approval_request_id IN (%s,%s)",
        (state.approval["id"], other.approval["id"]),
    ).fetchall()
    assert sorted(row["status"] for row in statuses) == ["dead_letter", "dispatched"]
    assert (
        state.admin.execute("SELECT count(*) AS n FROM schedule_confirmations").fetchone()["n"] == 1
    )
    assert len(_staff(state)) == 1


def test_revision_provenance_is_paired_and_tenant_bound(schedule_client, app_conn_factory):
    state = _initial(schedule_client, app_conn_factory)
    row = _publication(state)[0]
    assert (
        row["schedule_confirmation_id"] is not None
        and row["schedule_assignment_id"] == "assignment-a"
    )
    with pytest.raises(Exception) as failure:
        state.admin.execute(
            "UPDATE shifts SET schedule_assignment_id=NULL WHERE id=%s", (row["id"],)
        )
    assert getattr(failure.value, "sqlstate", None) == "23514"


def test_published_draft_is_history_not_another_pending_approval_card(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    result = state.runtime.get(
        "/v1/schedules",
        headers=_auth("requester"),
        params={"store_id": DB_STORE_A, "date_from": "2026-07-13", "date_to": "2026-07-19"},
    )
    assert result.status_code == 200, result.text
    assert result.json()["data"]["current_drafts"] == []
    assert len(result.json()["data"]["confirmed_shifts"]) == 1
    draft = _draft(state)
    result = state.runtime.get(
        "/v1/schedules",
        headers=_auth("requester"),
        params={"store_id": DB_STORE_A, "date_from": "2026-07-13", "date_to": "2026-07-19"},
    )
    assert result.status_code == 200, result.text
    assert [row["id"] for row in result.json()["data"]["current_drafts"]] == [draft["id"]]
    assert len(result.json()["data"]["confirmed_shifts"]) == 1


def test_new_weekly_source_cancels_queued_notice_without_rewriting_published_shift(
    schedule_client, app_conn_factory
):
    state = _initial(schedule_client, app_conn_factory)
    before = _publication(state)
    result = state.client.put(
        f"/v1/schedules/cycles/{state.prepared['cycle_id']}/availability/me",
        headers=_auth("staff-a"),
        json={
            "expected_version": 1,
            "available_windows": [
                {"start_at": "2026-07-13T00:00:00Z", "end_at": "2026-07-13T06:00:00Z"}
            ],
            "idempotency_key": "revision:new-availability",
        },
    )
    assert result.status_code == 200, result.text
    assert _publication(state) == before
    assert (
        state.admin.execute("SELECT status FROM notification_deliveries").fetchone()["status"]
        == "cancelled"
    )
