"""U08 proper-subset availability, using the existing self response ledger/API."""

from copy import deepcopy

import pytest
from src.domain.value_objects.manager import CaseLifecycle

from test.integration.test_schedule_api_pg import _auth
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_vacancy_admission_pg import (
    _finish_existing_case,
    _ready_vacancy,
    _snapshot,
)

pytestmark = pytest.mark.integration

_WINDOW = {"start_at": "2026-07-15T01:00:00Z", "end_at": "2026-07-15T08:00:00Z"}


def _partial(*, key="partial-response:1", window=None):
    return {
        "response": "partially_available",
        "available_windows": [window or _WINDOW],
        "idempotency_key": key,
    }


def _reply(client, vacancy, body, *, token="staff-b"):
    return client.post(f"/v1/vacancies/{vacancy}/responses/me", headers=_auth(token), json=body)


def test_partial_response_is_recorded_as_exact_own_times_without_committing_any_shift(
    schedule_client,
):
    client, admin = schedule_client
    vacancy, _ = _ready_vacancy(schedule_client, response=None)
    before = _snapshot(admin, vacancy)
    command = _partial()
    command["note"] = "private synthetic employee reason"
    receipt = _reply(client, vacancy, command)
    assert receipt.status_code == 201, receipt.text
    assert receipt.json()["artifact_kind"] == "candidate_response"
    assert receipt.json()["payload"]["available_windows"] == [_WINDOW]
    own = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert own.status_code == 200
    assert own.json()["data"]["response_state"] == "partially_available"
    assert own.json()["data"]["available_windows"] == [_WINDOW]
    assert "private synthetic" not in own.text
    assert "withdraw_response" in own.json()["available_actions"]
    after = _snapshot(admin, vacancy)
    for table in ("shifts", "approval_requests", "outbox", "graph_runs", "graph_resumes"):
        assert after[table] == before[table]


def test_partial_receipt_replays_exactly_but_changed_time_with_same_key_cannot_replace_it(
    schedule_client,
):
    client, admin = schedule_client
    vacancy, _ = _ready_vacancy(schedule_client, response=None)
    command = _partial()
    first = _reply(client, vacancy, command)
    assert first.status_code == 201, first.text
    before = _snapshot(admin, vacancy)
    assert _reply(client, vacancy, command).json() == first.json()
    changed = deepcopy(command)
    changed["available_windows"][0]["start_at"] = "2026-07-15T02:00:00Z"
    assert _reply(client, vacancy, changed).status_code in {409, 422}
    assert _snapshot(admin, vacancy) == before


def test_partial_response_can_be_withdrawn_and_is_never_selected_as_full_shift_acceptance(
    schedule_client,
):
    client, _admin = schedule_client
    vacancy, _ = _ready_vacancy(schedule_client, response=None)
    assert _reply(client, vacancy, _partial()).status_code == 201
    selected = client.post(
        f"/v1/vacancies/{vacancy}/selection-proposals",
        headers=_auth("manager"),
        json={"candidate_id": "staff-b", "idempotency_key": "partial-response:full-selection"},
    )
    assert selected.status_code == 422, selected.text
    withdrawn = client.post(
        f"/v1/vacancies/{vacancy}/withdrawals/me",
        headers=_auth("staff-b"),
        json={"reason": "지원 응답을 철회합니다.", "idempotency_key": "partial-response:withdraw"},
    )
    assert withdrawn.status_code == 201, withdrawn.text
    current = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b")).json()["data"]
    assert current["response_state"] == "withdrawn" and current["available_windows"] == []


def test_manager_coordination_summary_shares_times_without_private_reason_or_rank(schedule_client):
    client, admin = schedule_client
    vacancy, _ = _ready_vacancy(schedule_client, response=None)
    command = _partial()
    command["note"] = "private synthetic employee reason"
    reply = _reply(client, vacancy, command)
    assert reply.status_code == 201, reply.text
    before = _snapshot(admin, vacancy)
    summary = client.get(f"/v1/vacancies/{vacancy}/coordination", headers=_auth("manager"))
    assert summary.status_code == 200, summary.text
    assert summary.json()["effect_capability"] == "PROPOSAL_ONLY"
    responses = summary.json()["data"]["responses"]
    assert len(responses) == 1
    assert responses[0]["response_state"] == "partially_available"
    assert responses[0]["available_windows"] == [_WINDOW]
    assert responses[0]["response_ref"] == f"state:schedule_vacancy_artifacts:{reply.json()['id']}"
    for forbidden in (
        "private synthetic",
        "note",
        "reason",
        "rank",
        "hard_evidence",
        "fairness_audit",
    ):
        assert forbidden not in summary.text
    assert _snapshot(admin, vacancy) == before


def test_terminal_request_keeps_old_receipt_but_accepts_no_new_partial_reply(
    schedule_client, app_conn_factory
):
    client, admin = schedule_client
    vacancy, _ = _ready_vacancy(schedule_client, response=None)
    first = _reply(client, vacancy, _partial())
    assert first.status_code == 201, first.text
    _finish_existing_case(admin, app_conn_factory, vacancy, CaseLifecycle.CANCELLED)
    before = _snapshot(admin, vacancy)
    assert _reply(client, vacancy, _partial()).json() == first.json()
    assert (
        _reply(client, vacancy, _partial(key="partial-response:new-after-cancel")).status_code
        == 409
    )
    assert _snapshot(admin, vacancy) == before


@pytest.mark.parametrize(
    "body",
    [
        {"response": "partially_available", "idempotency_key": "partial-response:empty"},
        _partial(window={"start_at": "2026-07-15T00:00:00Z", "end_at": "2026-07-15T08:00:00Z"}),
        _partial(window={"start_at": "2026-07-14T23:00:00Z", "end_at": "2026-07-15T07:00:00Z"}),
        _partial(window={"start_at": "2026-07-15T01:00:00Z", "end_at": "2026-07-15T09:00:00Z"}),
        _partial(window={"start_at": "2026-07-15T01:00:00", "end_at": "2026-07-15T08:00:00Z"}),
        _partial(window={"start_at": "2026-07-15T07:00:00Z", "end_at": "2026-07-15T01:00:00Z"}),
        {**_partial(), "response": "available"},
        {**_partial(), "response": "unavailable"},
    ],
)
def test_invalid_partial_or_mixed_full_command_never_records_a_receipt(schedule_client, body):
    client, admin = schedule_client
    vacancy, _ = _ready_vacancy(schedule_client, response=None)
    before = _snapshot(admin, vacancy)
    assert _reply(client, vacancy, body).status_code == 422
    assert _snapshot(admin, vacancy) == before
