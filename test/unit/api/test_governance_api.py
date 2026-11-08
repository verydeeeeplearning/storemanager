"""PLAN_66 GOV route contract tests without a database."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.governance import create_governance_router
from src.infrastructure.governance.store import (
    GovernanceReturnReplacementUnavailable,
    PostgresGovernanceService,
)


class _StubGovernance:
    def create_consent_term(self, _identity, **kwargs: Any) -> dict[str, Any]:
        return {"version": kwargs["version"], "approvalState": kwargs["approval_state"]}

    def append_consent_event(self, _identity, **kwargs: Any) -> dict[str, Any]:
        return {"eventType": kwargs["event_type"], "idempotencyKey": kwargs["idempotency_key"]}

    def list_consent_terms(self, _identity, **_kwargs: Any) -> list[dict[str, Any]]:
        return []

    def list_consent_events(self, _identity, **_kwargs: Any) -> list[dict[str, Any]]:
        return []

    def current_consent(self, _identity, **_kwargs: Any) -> dict[str, Any] | None:
        return None

    def request_store_offboarding(self, _identity, **kwargs: Any) -> dict[str, Any]:
        return {"storeId": kwargs["store_id"], "status": "requested"}

    def approve_store_offboarding(self, _identity, request_id: str) -> dict[str, Any]:
        return {"requestId": request_id, "status": "approved"}

    def activate_store_offboarding(self, _identity, request_id: str) -> dict[str, Any]:
        return {"requestId": request_id, "status": "effective"}

    def get_store_offboarding(self, _identity, request_id: str) -> dict[str, Any]:
        return {"requestId": request_id, "status": "effective"}

    def replace_store_return_scope(self, _identity, request_id: str) -> dict[str, Any]:
        return {"requestId": request_id, "status": "requested"}

    def mark_offboarding_exported(
        self, _identity, request_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return {"requestId": request_id, "status": "exported"}

    def plan_purge(self, _identity, **kwargs: Any) -> dict[str, Any]:
        return {"scopeKind": kwargs["scope_kind"], "status": "planned"}

    def record_purge_outcome(
        self, _identity, request_id: str, item_id: str, **_kwargs: Any
    ) -> dict[str, Any]:
        return {"requestId": request_id, "itemId": item_id}

    def reconcile_purge(self, _identity, request_id: str) -> dict[str, Any]:
        return {"requestId": request_id, "status": "completed"}

    def retry_purge(self, _identity, request_id: str) -> dict[str, Any]:
        return {"requestId": request_id, "status": "running"}

    def approve_purge(self, _identity, request_id: str, **kwargs: Any) -> dict[str, Any]:
        return {"requestId": request_id, **kwargs}

    def execute_purge(self, _identity, request_id: str, **kwargs: Any) -> dict[str, Any]:
        return {"requestId": request_id, **kwargs}


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(
        create_governance_router(
            identity_resolver=lambda _token: ProductIdentity(
                "11111111-1111-1111-1111-111111111111",
                "owner-a",
                "owner",
                "aaaaaaaa-1111-1111-1111-111111111111",
            ),
            service=_StubGovernance(),  # type: ignore[arg-type]
        )
    )
    return TestClient(app)


def test_consent_term_and_event_routes_preserve_explicit_approval_inputs() -> None:
    client = _client()
    headers = {"Authorization": "Bearer test"}
    term = client.post(
        "/v1/governance/consent-terms",
        headers=headers,
        json={
            "purpose": "attendance",
            "channel": "web",
            "version": "2026-09",
            "contentDigest": "a" * 64,
            "sourceRef": "drive://terms",
            "approvalRef": "legal-review://1",
            "approvedAt": datetime(2026, 9, 10, tzinfo=UTC).isoformat(),
        },
    )
    assert term.status_code == 201
    assert term.json()["item"] == {"version": "2026-09", "approvalState": "approved"}

    event = client.post(
        "/v1/governance/consent-events",
        headers=headers,
        json={
            "subjectId": "owner-a",
            "purpose": "attendance",
            "channel": "web",
            "termsVersion": "2026-09",
            "eventType": "revoked",
            "idempotencyKey": "event-1",
        },
    )
    assert event.status_code == 201
    assert event.json()["item"]["eventType"] == "revoked"


def test_offboarding_and_purge_routes_expose_separate_reviewable_steps() -> None:
    client = _client()
    headers = {"Authorization": "Bearer test"}
    now = datetime.now(UTC)
    offboarding = client.post(
        "/v1/governance/offboarding",
        headers=headers,
        json={
            "storeId": "aaaaaaaa-1111-1111-1111-111111111111",
            "effectiveAt": (now + timedelta(hours=1)).isoformat(),
            "returnCutoffAt": now.isoformat(),
            "returnKinds": ["sales"],
            "authorityRef": "contract://offboarding",
        },
    )
    assert offboarding.status_code == 201

    purge = client.post(
        "/v1/governance/purge",
        headers=headers,
        json={
            "scopeKind": "store",
            "storeId": "aaaaaaaa-1111-1111-1111-111111111111",
            "legalHoldState": "held",
            "legalHoldRef": "legal-hold://case-1",
            "resourceKinds": ["knowledge_index", "backup"],
            "authorityRef": "contract://purge",
        },
    )
    assert purge.status_code == 201
    assert purge.json()["item"]["scopeKind"] == "store"


def test_purge_api_only_accepts_manifest_approval_and_bounded_execution():
    client = _client()
    headers = {"Authorization": "Bearer test"}
    request_id = "aaaaaaaa-1111-1111-1111-111111111111"
    root = f"/v1/governance/purge/{request_id}"
    approved = client.post(
        root + "/approve",
        headers=headers,
        json={
            "manifestDigest": "a" * 64,
            "approvalRef": "review://explicit",
        },
    )
    assert approved.status_code == 200
    assert approved.json()["item"]["manifest_digest"] == "a" * 64
    assert (
        client.post(root + "/execute", headers=headers, json={"batchSize": 10}).status_code == 200
    )
    assert (
        client.post(root + "/execute", headers=headers, json={"batchSize": 101}).status_code == 422
    )
    assert (
        client.post(
            root + f"/items/{request_id}", headers=headers, json={"status": "completed"}
        ).status_code
        == 422
    )


def test_unconfigured_purge_execution_returns_503_before_database_access():
    def never_connect():
        raise AssertionError("missing service configuration must be checked first")

    app = FastAPI()
    app.include_router(
        create_governance_router(
            identity_resolver=lambda _: ProductIdentity(
                "11111111-1111-1111-1111-111111111111", "owner", "owner"
            ),
            service=PostgresGovernanceService(never_connect),
        )
    )
    response = TestClient(app).post(
        "/v1/governance/purge/aaaaaaaa-1111-1111-1111-111111111111/execute",
        headers={"Authorization": "Bearer test"},
        json={"batchSize": 1},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "purge_execution_not_configured"


def test_return_replacement_starts_a_fresh_scope_review() -> None:
    client = _client()
    request_id = "aaaaaaaa-1111-1111-1111-111111111111"
    response = client.post(
        f"/v1/governance/offboarding/{request_id}/replacement",
        headers={"Authorization": "Bearer test"},
        json={},
    )
    assert response.status_code == 201
    assert response.json()["item"]["status"] == "requested"


def test_return_replacement_schema_unavailability_is_a_service_response(monkeypatch) -> None:
    def unavailable(*_args):
        raise GovernanceReturnReplacementUnavailable("synthetic old schema")

    monkeypatch.setattr(_StubGovernance, "replace_store_return_scope", unavailable)
    response = _client().post(
        "/v1/governance/offboarding/aaaaaaaa-1111-1111-1111-111111111111/replacement",
        headers={"Authorization": "Bearer test"},
        json={},
    )
    assert response.status_code == 503
    assert response.json() == {"detail": "return_replacement_not_configured"}
