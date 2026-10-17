"""PLAN68 U04: intent review/dismiss HTTP contract with a controlled service, never PostgreSQL."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_acceptance import (
    IntentReviewState,
    ManagerIntentDismissal,
    ManagerIntentDismissRequest,
    ManagerIntentReviewItem,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.infrastructure.api.manager_intents import create_manager_intents_router
from test.unit.domain.test_manager_intent_contracts import draft

TENANT, ACTOR, INTENT, DISMISSAL, MESSAGE = (str(UUID(int=value)) for value in range(1, 6))
NOW = datetime(2026, 10, 4, 6, tzinfo=UTC)
PATH = "/v1/manager/intents/dismiss"
HEADERS = {"Authorization": "Bearer verified-token", "Idempotency-Key": "manager-dismiss-1"}
BODY = {"intent_id": INTENT, "draft_version": 1, "expected_version": 1, "preview_hash": "a" * 64}


class Service:
    def __init__(self):
        self.calls = []
        self.error = None
        self.items = ()

    def dismiss(self, identity, request, *, idempotency_key):
        self.calls.append((identity, request, idempotency_key))
        if self.error:
            raise self.error
        return ManagerIntentDismissal(
            DISMISSAL, TENANT, ACTOR, request.intent_id, 1, idempotency_key, "c" * 64, NOW
        )

    def review_drafts(self, identity, message_id):
        return self.items

    def accepted_reviews(self, identity, items):
        assert items == self.items
        return ()


def client(service):
    app = FastAPI()
    app.include_router(
        create_manager_intents_router(
            identity_resolver=lambda token: ProductIdentity(TENANT, ACTOR, "owner"),
            service=service,
        )
    )
    return TestClient(app)


def test_dismiss_returns_the_dismissal_and_passes_exact_review_and_key():
    service = Service()
    response = client(service).post(PATH, headers=HEADERS, json=BODY)
    assert response.status_code == 200
    assert response.json() == {
        "intent_id": INTENT,
        "draft_version": 1,
        "review_state": "dismissed",
        "dismissal_id": DISMISSAL,
        "dismissed_at": "2026-10-04T06:00:00Z",
    }
    assert response.headers["Cache-Control"] == "no-store"
    identity, request, key = service.calls[0]
    assert identity == ProductIdentity(TENANT, ACTOR, "owner")
    assert request == ManagerIntentDismissRequest(INTENT, 1, 1, "a" * 64)
    assert key == "manager-dismiss-1"


def test_dismiss_requires_idempotency_key_header():
    service = Service()
    headers = {"Authorization": HEADERS["Authorization"]}
    assert client(service).post(PATH, headers=headers, json=BODY).status_code == 422
    assert service.calls == []


@pytest.mark.parametrize(
    "change",
    [
        {"actor_id": ACTOR},
        {"resolved_target_refs": []},
        {"preview_hash": "short"},
        {"draft_version": 0},
        {"expected_version": "1"},
    ],
)
def test_dismiss_body_is_exact_and_bounded(change):
    service = Service()
    response = client(service).post(PATH, headers=HEADERS, json={**BODY, **change})
    assert response.status_code == 422
    assert service.calls == []


@pytest.mark.parametrize(
    "error,status,detail",
    [
        (PermissionDenied("hidden"), 404, "intent_not_found"),
        (ManagerContractConflict("stale"), 409, "manager_intent_conflict"),
        (IllegalTransition("accepted"), 409, "manager_intent_conflict"),
        (InvalidValue("key"), 422, "invalid_intent_request"),
    ],
)
def test_dismiss_maps_errors_to_existing_details(error, status, detail):
    service = Service()
    service.error = error
    response = client(service).post(PATH, headers=HEADERS, json=BODY)
    assert (response.status_code, response.json()["detail"]) == (status, detail)


def test_list_items_expose_review_state_and_dismissed_at():
    service = Service()
    first, second = draft(), draft(item_index=1)
    service.items = (
        ManagerIntentReviewItem(first, IntentReviewState.OPEN, None),
        ManagerIntentReviewItem(
            second, IntentReviewState.DISMISSED, NOW, business_date=date(2026, 7, 16)
        ),
    )
    response = client(service).get(
        "/v1/manager/intents", params={"message_id": MESSAGE}, headers=HEADERS
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert [(i["intent_id"], i["review_state"], i["dismissed_at"]) for i in items] == [
        (first.intent_id, "open", None),
        (second.intent_id, "dismissed", "2026-10-04T06:00:00Z"),
    ]
    assert items[1]["preview_hash"] == intent_preview_hash(second)
    # U04: the card shows the actual business date only when the bound evidence names one.
    assert [i["business_date"] for i in items] == [None, "2026-07-16"]


def test_autonomous_draft_and_accepted_outcome_expose_actual_run_and_goal_provenance():
    from src.domain.entities.manager_intent_acceptance import (
        IntentAcceptanceStatus,
        ManagerIntentItemOutcome,
    )
    from src.infrastructure.api.manager_intents import _outcome

    run_id, goal_id, snapshot_id, case_id = (str(UUID(int=value)) for value in range(10, 14))
    service = Service()
    proposed = replace(draft(), goal_id=goal_id, producer_run_id=run_id, producer_run_version=2)
    service.items = (ManagerIntentReviewItem(proposed, IntentReviewState.OPEN, None),)
    response = client(service).get(
        "/v1/manager/intents", params={"message_id": MESSAGE}, headers=HEADERS
    )
    assert response.status_code == 200
    assert response.json()["items"][0]["goal_id"] == goal_id
    assert response.json()["items"][0]["producer_run_id"] == run_id
    accepted = ManagerIntentItemOutcome(
        proposed.intent_id,
        proposed.version,
        IntentAcceptanceStatus.ACCEPTED,
        None,
        snapshot_id=snapshot_id,
        case_id=case_id,
        accepted_at=NOW,
        producer_run_id=run_id,
        goal_id=goal_id,
    )
    dto = _outcome(accepted, INTENT)
    assert dto.acceptance_decision_id is None
    assert dto.producer_run_id == run_id
    assert dto.goal_id == goal_id
    assert dto.case_ids == [case_id]


def test_private_native_review_exposes_exact_goal_and_conditions_without_changing_hash():
    run_id, goal_id = (str(UUID(int=value)) for value in (20, 21))
    proposed = replace(draft(), goal_id=goal_id, producer_run_id=run_id, producer_run_version=1)
    original_hash = intent_preview_hash(proposed)

    class NativeService(Service):
        def review_details(self, identity, drafts):
            assert identity == ProductIdentity(TENANT, ACTOR, "owner")
            assert drafts == (proposed,)
            return {
                proposed.intent_id: SimpleNamespace(
                    goal_title="private 목표 원문",
                    declared_completion_conditions=("서류를 확인합니다", "점주 확인"),
                )
            }

    service = NativeService()
    service.items = (ManagerIntentReviewItem(proposed, IntentReviewState.OPEN, None),)
    response = client(service).get(
        "/v1/manager/intents", params={"message_id": MESSAGE}, headers=HEADERS
    )
    assert response.status_code == 200
    body = response.json()["items"][0]
    assert body["goal_title"] == "private 목표 원문"
    assert body["declared_completion_conditions"] == ["서류를 확인합니다", "점주 확인"]
    assert body["preview_hash"] == original_hash == intent_preview_hash(proposed)


def test_legacy_review_has_nullable_new_metadata_without_new_payload_fields():
    service = Service()
    original = draft()
    service.items = (ManagerIntentReviewItem(original, IntentReviewState.OPEN, None),)
    response = client(service).get(
        "/v1/manager/intents", params={"message_id": MESSAGE}, headers=HEADERS
    )
    assert response.status_code == 200
    body = response.json()["items"][0]
    assert body["goal_title"] is None and body["declared_completion_conditions"] is None
    assert body["preview_hash"] == intent_preview_hash(original)


@pytest.mark.parametrize(
    "native,declared,expected",
    [(True, "check", "check"), (False, "check", "task"), (True, "task", "task")],
)
def test_review_kind_preserves_native_check_without_rewriting_stored_task(
    native, declared, expected
):
    original = draft()
    proposed = replace(
        original,
        payload=replace(
            original.payload,
            due_at=original.created_at + timedelta(minutes=5),
            tool_arguments={"autonomous_declaration": {"kind": declared}},
        ),
        producer_run_id=str(UUID(int=42)) if native else None,
        producer_run_version=1 if native else None,
    )
    original_hash = intent_preview_hash(proposed)

    service = Service()
    service.items = (ManagerIntentReviewItem(proposed, IntentReviewState.OPEN, None),)
    response = client(service).get(f"/v1/manager/intents?message_id={MESSAGE}", headers=HEADERS)
    assert response.status_code == 200, response.text
    item = response.json()["items"][0]
    assert item["kind"] == expected
    assert item["preview_hash"] == original_hash
    assert item["due_at"] is not None
    assert proposed.payload.kind.value == "task"
    assert intent_preview_hash(proposed) == original_hash


def test_native_check_missing_reviewed_time_is_not_presented_as_a_valid_review():
    original = draft()
    proposed = replace(
        original,
        payload=replace(
            original.payload,
            tool_arguments={"autonomous_declaration": {"kind": "check"}},
        ),
        producer_run_id=str(UUID(int=42)),
        producer_run_version=1,
    )
    service = Service()
    service.items = (ManagerIntentReviewItem(proposed, IntentReviewState.OPEN, None),)
    response = client(service).get(
        "/v1/manager/intents", params={"message_id": MESSAGE}, headers=HEADERS
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_intent_request"
