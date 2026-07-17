from __future__ import annotations

from typing import cast

from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.customer_cases import PostgresCustomerCaseService
from src.infrastructure.api.main import create_app


def _client() -> TestClient:
    service = cast(PostgresCustomerCaseService, object())
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: ProductIdentity(
                "11111111-1111-1111-1111-111111111111",
                "owner-1",
                "owner",
                "aaaaaaaa-1111-1111-1111-111111111111",
            ),
            customer_case_service=service,
        )
    )


def test_customer_case_router_mounts_only_bounded_manual_effect_surface():
    paths = _client().app.openapi()["paths"]
    case = "/v1/customer-cases/{case_id}"

    assert set(paths["/v1/customer-cases"]) == {"get", "post"}
    assert set(paths[case]) == {"get"}
    assert set(paths[f"{case}/fact-requests"]) == {"post"}
    assert set(paths[f"{case}/fact-responses"]) == {"post"}
    assert set(paths[f"{case}/drafts"]) == {"post"}
    assert set(paths[f"{case}/manual-publish-attestations"]) == {"post"}
    assert set(paths[f"{case}/customer-response"]) == {"post"}
    assert set(paths[f"{case}/resolve"]) == {"post"}
    assert f"{case}/publish" not in paths
    assert f"{case}/refund" not in paths
    assert f"{case}/vendor-send" not in paths


def test_manual_intake_rejects_raw_body_at_the_http_boundary():
    response = _client().post(
        "/v1/customer-cases",
        headers={"Authorization": "Bearer owner"},
        json={
            "storeId": "aaaaaaaa-1111-1111-1111-111111111111",
            "caseType": "inquiry",
            "sourceRef": "manual:1",
            "channelRef": "signed-link",
            "redactedBodyRef": "redacted:1",
            "occurredAt": "2026-07-14T09:00:00+09:00",
            "slaDueAt": "2026-07-15T09:00:00+09:00",
            "rawBody": "card=4111111111111111",
        },
    )

    assert response.status_code == 422


def test_fact_request_accepts_only_redacted_question_bundle_refs():
    response = _client().post(
        "/v1/customer-cases/55555555-5555-4555-8555-555555555555/fact-requests",
        headers={"Authorization": "Bearer owner"},
        params={"storeId": "aaaaaaaa-1111-1111-1111-111111111111"},
        json={
            "expectedVersion": 1,
            "requestedFrom": "staff",
            "questionBundleRef": "raw customer complaint text",
            "purposeRef": "purpose:customer-response-grounding",
            "occurredAt": "2026-07-14T09:01:00+09:00",
        },
    )

    assert response.status_code == 422


def test_fact_response_rejects_raw_values_evidence_and_client_authority():
    path = "/v1/customer-cases/55555555-5555-4555-8555-555555555555/fact-responses"
    base = {
        "expectedVersion": 3,
        "factRequestRef": "fact-request:request-1",
        "redactedValueRef": "redacted:fact-value:1",
        "redactedEvidenceRefs": ["redacted:fact-evidence:1"],
        "idempotencyKey": "fact-response-1",
        "occurredAt": "2026-07-14T09:02:00+09:00",
    }
    for unsafe in (
        {**base, "redactedValueRef": "raw:secret"},
        {**base, "redactedEvidenceRefs": ["evidence:raw-upload"]},
        {**base, "rawValue": "secret"},
        {**base, "actorId": "forged-manager"},
    ):
        response = _client().post(
            path,
            headers={"Authorization": "Bearer owner"},
            params={"storeId": "aaaaaaaa-1111-1111-1111-111111111111"},
            json=unsafe,
        )
        assert response.status_code == 422
