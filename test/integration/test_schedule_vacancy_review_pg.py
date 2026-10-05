"""PLAN68: owner review, Case transition and employee result are one receipt."""

from __future__ import annotations

import pytest
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.api.schedules import ScheduleVersionConflict
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector

from test.integration.test_schedule_api_pg import _auth
from test.integration.test_schedule_api_pg import schedule_client as schedule_client
from test.integration.test_schedule_vacancy_admission_pg import (
    _finish_existing_case,
    _ready_vacancy,
    _snapshot,
)

pytestmark = pytest.mark.integration


def _request_review(schedule_client, *, key="owner-review:employee"):
    client, _admin = schedule_client
    vacancy, _ = _ready_vacancy(schedule_client, response=None)
    response = client.post(
        f"/v1/vacancies/{vacancy}/objections/me",
        headers=_auth("staff-b"),
        json={"reason": "private synthetic employee reason", "idempotency_key": key},
    )
    assert response.status_code == 201
    return vacancy, response.json()["id"]


def _body(objection, *, key="owner-review:decision", outcome="confirmed_fair"):
    return {
        "objection_id": objection,
        "outcome": outcome,
        "reason": "private synthetic owner reasoning",
        "idempotency_key": key,
    }


def _review(client, vacancy, body, *, token="manager"):
    return client.post(f"/v1/vacancies/{vacancy}/fairness-reviews", headers=_auth(token), json=body)


def test_review_failure_after_actual_case_transition_rolls_back_the_whole_receipt(
    schedule_client, monkeypatch
):
    client, admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    before = _snapshot(admin, vacancy)
    # The real production projector runs before the synthetic failure. The old
    # separate-transaction path is intercepted as well, so its partial commit is visible.
    original = PostgresFeatureCaseProjector.transition
    original_tx = PostgresFeatureCaseProjector.transition_in_transaction

    def fail_after_transition(self, *args, **kwargs):
        original(self, *args, **kwargs)
        raise ScheduleVersionConflict("synthetic post-transition failure")

    def fail_after_tx_transition(self, *args, **kwargs):
        original_tx(self, *args, **kwargs)
        raise ScheduleVersionConflict("synthetic post-transition failure")

    monkeypatch.setattr(PostgresFeatureCaseProjector, "transition", fail_after_transition)
    monkeypatch.setattr(
        PostgresFeatureCaseProjector, "transition_in_transaction", fail_after_tx_transition
    )
    response = _review(client, vacancy, _body(objection))
    assert response.status_code == 409
    assert _snapshot(admin, vacancy) == before
    own = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert own.json()["data"]["objection_state"] == "pending"


def test_review_and_transition_are_invisible_until_the_same_commit(schedule_client, monkeypatch):
    client, admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    before = _snapshot(admin, vacancy)
    observations = []
    original = PostgresFeatureCaseProjector.transition
    original_tx = PostgresFeatureCaseProjector.transition_in_transaction

    def observe_separate(self, *args, **kwargs):
        value = original(self, *args, **kwargs)
        observations.append(_snapshot(admin, vacancy) == before)
        return value

    def observe_tx(self, *args, **kwargs):
        value = original_tx(self, *args, **kwargs)
        observations.append(_snapshot(admin, vacancy) == before)
        return value

    monkeypatch.setattr(PostgresFeatureCaseProjector, "transition", observe_separate)
    monkeypatch.setattr(PostgresFeatureCaseProjector, "transition_in_transaction", observe_tx)
    response = _review(client, vacancy, _body(objection))
    assert response.status_code == 201
    assert observations == [True]
    after = _snapshot(admin, vacancy)
    assert len(after["artifacts"]) == len(before["artifacts"]) + 1
    assert len(after["manager_case_events"]) == len(before["manager_case_events"]) + 1
    for table in ("approval_requests", "graph_runs", "graph_resumes", "outbox", "shifts"):
        assert after[table] == before[table]


@pytest.mark.parametrize("outcome", ["confirmed_fair", "adjustment_required"])
@pytest.mark.security
def test_employee_sees_only_the_outcome_of_their_current_review(schedule_client, outcome):
    client, _admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    assert _review(client, vacancy, _body(objection, outcome=outcome)).status_code == 201
    own = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b"))
    assert own.status_code == 200
    data = own.json()["data"]
    assert data["objection_state"] == "reviewed"
    assert data["latest_review_outcome"] == outcome
    assert data["latest_review_ref"].startswith("state:schedule_vacancy_artifacts:")
    assert "private synthetic" not in own.text
    assert "reviewer_id" not in data and "fairness_reviews" not in data
    assert data["external_effect_count"] == 0


def test_review_of_superseded_own_objection_is_rejected_without_writes(schedule_client):
    client, admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    newer = client.post(
        f"/v1/vacancies/{vacancy}/objections/me",
        headers=_auth("staff-b"),
        json={"reason": "new current request", "idempotency_key": "employee:new"},
    )
    assert newer.status_code == 201
    before = _snapshot(admin, vacancy)
    assert _review(client, vacancy, _body(objection)).status_code == 409
    assert _snapshot(admin, vacancy) == before
    current = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b")).json()["data"]
    assert current["objection_state"] == "pending"
    assert current.get("latest_review_outcome") is None


def test_review_cannot_replace_an_already_committed_outcome_with_a_new_key(schedule_client):
    client, admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    assert _review(client, vacancy, _body(objection)).status_code == 201
    before = _snapshot(admin, vacancy)
    other = _body(objection, key="owner-review:second-decision", outcome="adjustment_required")
    assert _review(client, vacancy, other).status_code == 409
    assert _snapshot(admin, vacancy) == before


def test_exact_review_receipt_replay_after_case_cancel_does_not_reopen_or_write(
    schedule_client, app_conn_factory
):
    client, admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    command = _body(objection)
    recorded = _review(client, vacancy, command)
    assert recorded.status_code == 201
    _finish_existing_case(admin, app_conn_factory, vacancy, CaseLifecycle.CANCELLED)
    before = _snapshot(admin, vacancy)
    replay = _review(client, vacancy, command)
    assert replay.status_code == 201
    assert replay.json() == recorded.json()
    assert _snapshot(admin, vacancy) == before


def test_new_review_of_cancelled_work_is_a_conflict_without_a_partial_receipt(
    schedule_client, app_conn_factory
):
    client, admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    _finish_existing_case(admin, app_conn_factory, vacancy, CaseLifecycle.CANCELLED)
    before = _snapshot(admin, vacancy)
    assert _review(client, vacancy, _body(objection)).status_code == 409
    assert _snapshot(admin, vacancy) == before


@pytest.mark.parametrize("token", ["staff-b", "forged"])
@pytest.mark.security
def test_review_reuses_current_store_manager_authority_and_does_not_grant_staff_access(
    schedule_client, token
):
    client, admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    before = _snapshot(admin, vacancy)
    assert _review(client, vacancy, _body(objection), token=token).status_code == 403
    assert _snapshot(admin, vacancy) == before


@pytest.mark.security
def test_shared_review_projection_keeps_private_artifact_payloads_off_the_transport(
    schedule_client,
):
    client, admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    before = _snapshot(admin, vacancy)
    shared = client.get(f"/v1/vacancies/{vacancy}/fairness-reviews", headers=_auth("manager"))
    assert shared.status_code == 200
    data = shared.json()["data"]
    assert data["id"] == vacancy
    assert len(data["requests"]) == 1
    request = data["requests"][0]
    assert request["id"] == objection and request["outcome"] is None
    assert request["review_ref"] is None
    assert set(request) == {"id", "created_at", "outcome", "review_ref"}
    assert "private synthetic" not in shared.text
    for forbidden in ("subject_staff_id", "reviewer_id", "candidate_order", "reason", "payload"):
        assert forbidden not in data
        assert forbidden not in request
    assert shared.json()["effect_capability"] == "PROPOSAL_ONLY"
    assert data["external_effect_count"] == 0
    assert _snapshot(admin, vacancy) == before


@pytest.mark.parametrize(
    "token,status",
    [
        ("staff-b", 403),
        ("staff-b-cross-store", 403),
        ("staff-b-cross-tenant", 422),
        ("forged", 403),
        ("manager-a2", 403),
    ],
)
@pytest.mark.security
def test_shared_review_read_preserves_existing_manager_access_boundary(
    schedule_client, token, status
):
    client, admin = schedule_client
    vacancy, _objection = _request_review(schedule_client)
    before = _snapshot(admin, vacancy)
    denied = client.get(f"/v1/vacancies/{vacancy}/fairness-reviews", headers=_auth(token))
    assert denied.status_code == status
    assert "private synthetic" not in denied.text
    assert _snapshot(admin, vacancy) == before


def test_new_employee_request_supersedes_old_result_in_both_role_projections(schedule_client):
    client, _admin = schedule_client
    vacancy, objection = _request_review(schedule_client)
    assert _review(client, vacancy, _body(objection)).status_code == 201
    newer = client.post(
        f"/v1/vacancies/{vacancy}/objections/me",
        headers=_auth("staff-b"),
        json={"reason": "new current request", "idempotency_key": "employee:new"},
    )
    assert newer.status_code == 201
    shared = client.get(f"/v1/vacancies/{vacancy}/fairness-reviews", headers=_auth("manager"))
    assert shared.status_code == 200
    assert len(shared.json()["data"]["requests"]) == 1
    latest = shared.json()["data"]["requests"][0]
    assert latest["id"] == newer.json()["id"] and latest["outcome"] is None
    assert latest["review_ref"] is None
    own = client.get(f"/v1/vacancies/{vacancy}/me", headers=_auth("staff-b")).json()["data"]
    assert own["objection_state"] == "pending"
    assert own["latest_review_outcome"] is None and own["latest_review_ref"] is None
