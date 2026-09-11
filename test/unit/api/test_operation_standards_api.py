"""HQ authoring HTTP boundary regression checks; no database or provider calls."""

from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.errors import UniqueViolation
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.work_plan_draft import WorkPlanReviewConflict
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import WorkPlanAuthoringPort
from src.infrastructure.api.operation_standards import create_operation_standards_router
from src.infrastructure.persistence.work_plan_drafts import WorkPlanDraftConflict

_DRAFT = "aaaaaaaa-1111-4111-8111-111111111111"
_STORE = "bbbbbbbb-1111-4111-8111-111111111111"
_ROOT = "/v1/operations/standards/drafts"
_HEADERS = {"Authorization": "Bearer verified"}
_IDENTITY = ProductIdentity(
    tenant_id="cccccccc-1111-4111-8111-111111111111",
    actor_id="dddddddd-1111-4111-8111-111111111111",
    role="hq_admin",
)


def _client(service):
    app = FastAPI()
    app.include_router(
        create_operation_standards_router(
            identity_resolver=lambda _token: _IDENTITY, service=service
        )
    )
    return TestClient(app)


@pytest.mark.parametrize(
    "body",
    [
        {"operationKind": " "},
        {"operationKind": "opening", "items": [{"itemId": "a"}, {"itemId": "a"}]},
    ],
)
def test_invalid_domain_conversion_returns_422_before_any_service_write(body):
    service = Mock(spec=WorkPlanAuthoringPort)
    with _client(service) as client:
        response = client.post(
            _ROOT,
            headers=_HEADERS,
            json={"draftId": _DRAFT, "expectedBaseVersion": 0, "body": body},
        )
    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_or_incomplete_work_plan"
    service.create.assert_not_called()


@pytest.mark.parametrize(
    "patch",
    [
        {"effectiveFrom": "2026-10-01T09:00:00"},
        {"inFlightPolicy": "switch"},
        {"tenantId": _IDENTITY.tenant_id},
    ],
)
def test_review_rejects_unbound_or_unsupported_request_fields(patch):
    service = Mock(spec=WorkPlanAuthoringPort)
    payload = {
        "expectedRevision": 1,
        "expectedBodyDigest": "a" * 64,
        "effectiveFrom": "2026-10-01T09:00:00+09:00",
        "notificationStoreIds": [_STORE],
        **patch,
    }
    with _client(service) as client:
        response = client.post(f"{_ROOT}/{_DRAFT}/reviews", headers=_HEADERS, json=payload)
    assert response.status_code == 422
    service.review.assert_not_called()


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (PermissionDenied, 403, "forbidden"),
        (CrossTenantAccess, 403, "forbidden"),
        (KeyError, 404, "draft_not_found"),
        (WorkPlanDraftConflict, 409, "draft_or_review_changed"),
        (WorkPlanReviewConflict, 409, "draft_or_review_changed"),
        (UniqueViolation, 409, "draft_or_review_changed"),
        (InvalidValue, 422, "invalid_or_incomplete_work_plan"),
    ],
)
def test_service_failures_keep_meaning_without_exposing_internal_details(error, status, detail):
    service = Mock(spec=WorkPlanAuthoringPort)
    service.get.side_effect = error("internal tenant and SQL details must stay private")
    with _client(service) as client:
        response = client.get(f"{_ROOT}/{_DRAFT}", headers=_HEADERS)
    assert response.status_code == status
    assert response.json() == {"detail": detail}


def test_unconfigured_authoring_is_unavailable_not_an_empty_success():
    with _client(None) as client:
        response = client.get(f"{_ROOT}/{_DRAFT}", headers=_HEADERS)
    assert response.status_code == 503
    assert response.json() == {"detail": "headquarters_authoring_not_configured"}


def test_missing_bearer_cannot_read_drafts():
    service = Mock(spec=WorkPlanAuthoringPort)
    with _client(service) as client:
        response = client.get(f"{_ROOT}/{_DRAFT}")
    assert response.status_code == 401
    service.get.assert_not_called()


@pytest.mark.parametrize("published", [False, True])
def test_publication_recovery_returns_the_typed_receipt_or_null(published):
    service = Mock(spec=WorkPlanAuthoringPort)
    receipt = (
        {
            "draftId": _DRAFT,
            "reviewId": "eeeeeeee-1111-4111-8111-111111111111",
            "distributionId": "ffffffff-1111-4111-8111-111111111111",
            "templateId": "11111111-1111-4111-8111-111111111111",
            "templateVersion": 1,
            "contentSha256": "a" * 64,
            "effectiveFrom": "2026-10-01T00:00:00Z",
            "applicationScope": "all_tenant_stores",
            "notificationStoreIds": [_STORE],
            "inFlightPolicy": "keep",
            "stores": [
                {
                    "storeId": _STORE,
                    "layer": "brand",
                    "overridden": False,
                    "declarationRef": "template:11111111-1111-4111-8111-111111111111@1",
                    "contentSha256": "a" * 64,
                }
            ],
            "cancelledSessionIds": [],
        }
        if published
        else None
    )
    service.publication.return_value = receipt
    with _client(service) as client:
        response = client.get(f"{_ROOT}/{_DRAFT}/publication", headers=_HEADERS)
    assert response.status_code == 200
    assert response.json() == receipt
    service.publication.assert_called_once_with(_IDENTITY, draft_id=_DRAFT)


def test_publication_recovery_preserves_live_authorization_failure():
    service = Mock(spec=WorkPlanAuthoringPort)
    service.publication.side_effect = PermissionDenied("membership was revoked")
    with _client(service) as client:
        response = client.get(f"{_ROOT}/{_DRAFT}/publication", headers=_HEADERS)
    assert response.status_code == 403
    assert response.json() == {"detail": "forbidden"}
