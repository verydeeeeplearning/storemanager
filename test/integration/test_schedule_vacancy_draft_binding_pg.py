"""Latest actual staff request intent must be a draft/approval source, not a display-only fact."""

import pytest
from src.infrastructure.outbox.aggregate_dispatch import AggregatePermanentDispatchError
from src.infrastructure.runtime.schedule_approval import build_schedule_aggregate_registry

from test.integration.test_schedule_api_pg import _STAFF_B, _auth, _draft_payload
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_confirmation_visibility_pg import _approved_commit, _snapshot
from test.integration.test_schedule_vacancy_admission_pg import _ready_vacancy
from test.integration.test_schedule_vacancy_partial_response_pg import _partial, _reply

pytestmark = pytest.mark.integration


def _draft(
    client,
    cycle,
    *,
    start="2026-07-15T01:00:00Z",
    key="reply-source:draft",
    version=0,
    basis="missing",
    ref=None,
):
    body = _draft_payload(version, key=key)
    body["assignments"] = [
        {
            "assignment_id": "reply-source-assignment",
            "staff_id": _STAFF_B,
            "start_at": start,
            "end_at": "2026-07-15T08:00:00Z",
            "break_minutes": 60,
            "availability_basis": basis,
            **({"availability_ref": ref} if ref else {}),
        }
    ]
    return client.post(f"/v1/schedules/cycles/{cycle}/drafts", headers=_auth("manager"), json=body)


def _partial_source(schedule_client):
    client, admin = schedule_client
    vacancy, _ = _ready_vacancy(schedule_client, response=None)
    cycle = admin.execute("SELECT id::text FROM schedule_cycles").fetchone()["id"]
    receipt = _reply(client, vacancy, _partial())
    assert receipt.status_code == 201, receipt.text
    return client, admin, vacancy, cycle, receipt.json()


def test_latest_partial_reply_is_the_exact_source_of_the_adjusted_assignment(schedule_client):
    client, _admin, _vacancy, cycle, receipt = _partial_source(schedule_client)
    draft = _draft(client, cycle)
    assert draft.status_code == 201, draft.text
    assert draft.json()["approval_ready"] is True
    assignment = draft.json()["assignments"][0]
    assert assignment["availability_basis"] == "employee_submission"
    assert assignment["availability_ref"] == f"state:schedule_vacancy_artifacts:{receipt['id']}"


@pytest.mark.parametrize("basis", ["missing", "manager_attestation"])
def test_old_weekly_availability_or_manager_attestation_cannot_expand_a_current_partial_reply(
    schedule_client, basis
):
    client, _admin, _vacancy, cycle, receipt = _partial_source(schedule_client)
    draft = _draft(
        client,
        cycle,
        start="2026-07-15T00:00:00Z",
        basis=basis,
        ref="attestation:synthetic-owner" if basis == "manager_attestation" else None,
    )
    assert draft.status_code == 201, draft.text
    assert draft.json()["approval_ready"] is False
    assert any(
        v["code"] == "availability_outside_current_reply"
        and v["rule_ref"] == f"state:schedule_vacancy_artifacts:{receipt['id']}"
        for v in draft.json()["hard_violations"]
    )


def test_withdrawal_makes_the_old_adjusted_draft_stale_and_blocks_a_fresh_assignment(
    schedule_client,
):
    client, admin, vacancy, cycle, _receipt = _partial_source(schedule_client)
    first = _draft(client, cycle)
    assert first.status_code == 201 and first.json()["approval_ready"] is True
    withdrawn = client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json={"reason": "지원 응답을 철회합니다.", "idempotency_key": "reply-source:withdraw"},
    )
    assert withdrawn.status_code == 201, withdrawn.text
    detail = client.get(f"/v1/schedules/cycles/{cycle}", headers=_auth("manager"))
    assert detail.status_code == 200, detail.text
    first_id = first.json()["id"]
    old_version = next(v for v in detail.json()["data"]["versions"] if v["id"] == first_id)
    assert old_version["input_stale"] is True
    fresh = _draft(client, cycle, version=1, key="reply-source:fresh-after-withdraw")
    assert fresh.status_code == 201, fresh.text
    assert fresh.json()["approval_ready"] is False
    assert any(
        v["code"] == "availability_outside_current_reply" for v in fresh.json()["hard_violations"]
    )
    assert admin.execute("SELECT count(*) AS n FROM schedule_confirmations").fetchone()["n"] == 0


def _approved_with_request(schedule_client, app_conn_factory):
    scope = {}

    def prepare():
        scope["vacancy"], _ = _ready_vacancy(schedule_client, response=None)

    setup = _approved_commit(schedule_client, app_conn_factory, prepare_inputs=prepare)
    return setup, scope["vacancy"]


def test_reply_after_exact_human_approval_prevents_the_old_fresh_commit(
    schedule_client, app_conn_factory
):
    setup, vacancy = _approved_with_request(schedule_client, app_conn_factory)
    client, admin, scope, _saga, claim, spec, _preparation, _draft_value = setup
    assert _reply(client, vacancy, _partial()).status_code == 201
    before = _snapshot(admin)
    with pytest.raises(AggregatePermanentDispatchError, match="inputs changed"):
        spec.handler(claim, scope)
    assert _snapshot(admin) == before


def _notification(setup, app_conn_factory):
    _client, _admin, scope, saga, commit, spec, _preparation, _draft_value = setup
    receipt = spec.handler(commit, scope)
    saga.finish_step(commit, scope, outcome="completed", receipt_ref=receipt)
    notification = saga.claim_next(scope, worker_id="reply-source-notification")
    assert notification is not None and notification.step_index == 1
    registry = build_schedule_aggregate_registry(app_conn_factory)
    notify_spec = registry.resolve(notification)
    assert notify_spec is not None
    return notification, notify_spec


def test_changed_reply_stops_the_old_unsent_schedule_notification(
    schedule_client, app_conn_factory
):
    setup, vacancy = _approved_with_request(schedule_client, app_conn_factory)
    client, admin, scope, *_ = setup
    notification, spec = _notification(setup, app_conn_factory)
    assert _reply(client, vacancy, _partial()).status_code == 201
    before = _snapshot(admin)
    with pytest.raises(AggregatePermanentDispatchError, match="inputs changed"):
        spec.handler(notification, scope)
    assert _snapshot(admin) == before


def test_unchanged_current_inputs_still_allow_the_exact_approved_in_app_notification(
    schedule_client, app_conn_factory
):
    setup, _vacancy = _approved_with_request(schedule_client, app_conn_factory)
    _client, admin, scope, *_ = setup
    notification, spec = _notification(setup, app_conn_factory)
    receipt = spec.handler(notification, scope)
    assert receipt.startswith("state:notification_deliveries:")
    assert spec.handler(notification, scope) == receipt
    assert admin.execute("SELECT count(*) AS n FROM notification_deliveries").fetchone()["n"] == 1
