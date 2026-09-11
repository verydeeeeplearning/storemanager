"""HQ02 HTTP contract checks with a port double; no database/provider effects."""

from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.errors import UniqueViolation
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import DeclarationInboxPort
from src.infrastructure.api.declaration_inbox import create_declaration_inbox_router
from src.infrastructure.persistence.declaration_inbox import DeclarationInboxConflict

_TENANT = "aaaaaaaa-1111-4111-8111-111111111111"
_STORE = "bbbbbbbb-1111-4111-8111-111111111111"
_ACTOR = "cccccccc-1111-4111-8111-111111111111"
_DIST = "dddddddd-1111-4111-8111-111111111111"
_TEMPLATE = "eeeeeeee-1111-4111-8111-111111111111"
_RECEIPT = "ffffffff-1111-4111-8111-111111111111"
_IDENTITY = ProductIdentity(tenant_id=_TENANT, actor_id=_ACTOR, role="hq_admin")
_HEADERS = {"Authorization": "Bearer verified"}
_ROOT = "/v1/operations"
_NOW = "2026-10-01T00:00:00Z"


def _client(service):
    app = FastAPI()
    app.include_router(
        create_declaration_inbox_router(identity_resolver=lambda _token: _IDENTITY, service=service)
    )
    return TestClient(app)


def _header():
    return {
        "distributionId": _DIST,
        "templateId": _TEMPLATE,
        "templateVersion": 1,
        "contentSha256": "a" * 64,
        "operationKind": "opening",
        "applicationScope": "all_tenant_stores",
        "declarationStoreId": None,
        "effectiveFrom": "2026-11-01T00:00:00Z",
        "distributedAt": _NOW,
        "distributedBy": _ACTOR,
        "effectivity": "scheduled",
        "acknowledgementScope": "distribution_receipt",
    }


def _receipt():
    return {
        "receiptId": _RECEIPT,
        "distributionId": _DIST,
        "storeId": _STORE,
        "actorId": _ACTOR,
        "actorRole": "hq_admin",
        "membershipId": _ACTOR,
        "membershipStoreId": None,
        "confirmedAt": _NOW,
        "contentSha256": "a" * 64,
        "scope": "distribution_receipt",
    }


def _target():
    return {
        "storeId": _STORE,
        "receiptState": "legacy_unattributed",
        "firstConfirmation": None,
        "myConfirmation": None,
        "confirmationCount": 0,
        "legacyReachedAt": _NOW,
        "canAcknowledge": True,
    }


def test_hq_list_returns_scheduled_effectivity_and_distinct_receipt_counts():
    service = Mock(spec=DeclarationInboxPort)
    summary = {
        **_header(),
        "recipientStoreCount": 2,
        "confirmedStoreCount": 1,
        "unconfirmedStoreCount": 1,
        "legacyUnattributedCount": 1,
    }
    service.list_distributions.return_value = {"items": [summary], "observedAt": _NOW}
    with _client(service) as client:
        response = client.get(f"{_ROOT}/distributions", headers=_HEADERS)
    assert response.status_code == 200
    assert response.json() == {"items": [summary], "nextCursor": None, "observedAt": _NOW}
    service.list_distributions.assert_called_once_with(_IDENTITY, limit=50, cursor=None)


def test_store_inbox_keeps_verified_actor_and_canonical_store_scope():
    service = Mock(spec=DeclarationInboxPort)
    page = {
        "storeId": _STORE,
        "items": [{"distribution": _header(), "receipt": _target()}],
        "nextCursor": "next-page",
        "observedAt": _NOW,
    }
    service.store_inbox.return_value = page
    with _client(service) as client:
        response = client.get(
            f"{_ROOT}/distribution-inbox",
            headers=_HEADERS,
            params={"storeId": _STORE.upper(), "limit": 3, "cursor": "opaque-page"},
        )
    assert response.status_code == 200
    assert response.json() == page
    service.store_inbox.assert_called_once_with(
        _IDENTITY, store_id=_STORE, limit=3, cursor="opaque-page"
    )


def test_detail_preserves_pinned_declaration_options_gates_and_item_fields():
    service = Mock(spec=DeclarationInboxPort)
    snapshot = {
        "declarationRef": f"template:{_TEMPLATE}@1",
        "contentSha256": "a" * 64,
        "operationKind": "opening",
        "timezone": "Asia/Seoul",
        "calendarRule": "daily",
        "items": [
            {
                "itemId": "check-fridge",
                "label": "Check fridge",
                "requiredRole": "staff",
                "dueOffsetMinutes": 30,
                "severityOnMiss": "warning",
                "evidenceRule": {
                    "allowedKinds": ["photo"],
                    "minimumCount": 1,
                    "acknowledgmentRequired": False,
                },
                "privacyClass": "internal",
                "dependsOn": [],
                "standardText": "Check the dial",
                "provisional": False,
                "defaultSource": None,
            }
        ],
        "recurrence": "daily",
        "recurrenceExpr": None,
        "triggerKind": "schedule",
        "anchor": "forward",
        "leadDays": [],
        "gates": [{"gateId": "ready", "condition": "confirmed", "onViolation": "warn"}],
    }
    page = {
        "distribution": _header(),
        "targets": [_target()],
        "observedAt": _NOW,
        "declaration": snapshot,
    }
    service.detail.return_value = page
    with _client(service) as client:
        response = client.get(f"{_ROOT}/distributions/{_DIST}", headers=_HEADERS)
    assert response.status_code == 200
    assert response.json() == page
    service.detail.assert_called_once_with(_IDENTITY, distribution_id=_DIST, store_id=None)


def test_acknowledgement_uses_verified_identity_and_only_the_pinned_digest_input():
    service = Mock(spec=DeclarationInboxPort)
    service.acknowledge.return_value = _receipt()
    with _client(service) as client:
        response = client.post(
            f"{_ROOT}/distributions/{_DIST}/acknowledgements",
            headers=_HEADERS,
            json={"storeId": _STORE, "expectedContentSha256": "a" * 64},
        )
    assert response.status_code == 200
    assert response.json() == _receipt()
    service.acknowledge.assert_called_once_with(
        _IDENTITY, distribution_id=_DIST, store_id=_STORE, expected_content_sha256="a" * 64
    )


def test_acknowledgement_history_keeps_store_and_cursor_binding():
    service = Mock(spec=DeclarationInboxPort)
    page = {"distributionId": _DIST, "storeId": _STORE, "items": [_receipt()], "nextCursor": None}
    service.acknowledgements.return_value = page
    with _client(service) as client:
        response = client.get(
            f"{_ROOT}/distributions/{_DIST}/acknowledgements",
            headers=_HEADERS,
            params={"storeId": _STORE, "limit": 2, "cursor": "opaque-page"},
        )
    assert response.status_code == 200
    assert response.json() == page
    service.acknowledgements.assert_called_once_with(
        _IDENTITY, distribution_id=_DIST, store_id=_STORE, limit=2, cursor="opaque-page"
    )


@pytest.mark.parametrize(
    "field", ["actorId", "actorRole", "confirmedAt", "idempotencyKey", "scope"]
)
def test_client_cannot_supply_receipt_authority_or_attribution(field):
    service = Mock(spec=DeclarationInboxPort)
    with _client(service) as client:
        response = client.post(
            f"{_ROOT}/distributions/{_DIST}/acknowledgements",
            headers=_HEADERS,
            json={"storeId": _STORE, "expectedContentSha256": "a" * 64, field: "forged"},
        )
    assert response.status_code == 422
    service.acknowledge.assert_not_called()


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"cursor": ""}])
def test_list_request_limits_fail_before_the_service(params):
    service = Mock(spec=DeclarationInboxPort)
    with _client(service) as client:
        response = client.get(f"{_ROOT}/distributions", headers=_HEADERS, params=params)
    assert response.status_code == 422
    service.list_distributions.assert_not_called()


@pytest.mark.parametrize(
    "path", ["/distribution-inbox", f"/distributions/{_DIST}/acknowledgements"]
)
def test_store_scoped_queries_require_an_explicit_store(path):
    service = Mock(spec=DeclarationInboxPort)
    with _client(service) as client:
        response = client.get(f"{_ROOT}{path}", headers=_HEADERS)
    assert response.status_code == 422
    assert not service.method_calls


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (PermissionDenied, 403, "forbidden"),
        (CrossTenantAccess, 403, "forbidden"),
        (KeyError, 404, "distribution_not_found"),
        (DeclarationInboxConflict, 409, "distribution_receipt_conflict"),
        (UniqueViolation, 409, "distribution_receipt_conflict"),
        (InvalidValue, 422, "invalid_distribution_request"),
    ],
)
def test_domain_failures_keep_their_meaning_without_exposing_details(error, status, detail):
    service = Mock(spec=DeclarationInboxPort)
    service.acknowledge.side_effect = error("private SQL and membership details")
    with _client(service) as client:
        response = client.post(
            f"{_ROOT}/distributions/{_DIST}/acknowledgements",
            headers=_HEADERS,
            json={"storeId": _STORE, "expectedContentSha256": "a" * 64},
        )
    assert response.status_code == status
    assert response.json() == {"detail": detail}


def test_unconfigured_inbox_is_unavailable_and_missing_bearer_is_unauthorized():
    with _client(None) as client:
        response = client.get(f"{_ROOT}/distributions", headers=_HEADERS)
    assert response.status_code == 503
    assert response.json() == {"detail": "declaration_inbox_not_configured"}
    service = Mock(spec=DeclarationInboxPort)
    with _client(service) as client:
        response = client.get(f"{_ROOT}/distributions")
    assert response.status_code == 401
    service.list_distributions.assert_not_called()
