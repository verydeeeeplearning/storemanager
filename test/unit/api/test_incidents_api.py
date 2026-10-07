from __future__ import annotations

from typing import cast

from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.incidents import (
    IncidentContactPreviewDTO,
    IncidentDTO,
    PostgresIncidentService,
)
from src.infrastructure.api.main import create_app


def _client() -> TestClient:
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
            incident_service=cast(PostgresIncidentService, object()),
        )
    )


def test_incident_router_exposes_only_bounded_local_lifecycle():
    paths = _client().app.openapi()["paths"]
    incident = "/v1/incidents/{incident_id}"

    assert set(paths["/v1/incidents"]) == {"get", "post"}
    assert set(paths["/v1/incidents/manual-signal-attestations"]) == {"post"}
    assert "/v1/incidents/internal-signals" not in paths
    assert set(paths[incident]) == {"get"}
    assert set(paths[f"{incident}/facts"]) == {"post"}
    assert set(paths[f"{incident}/acknowledge"]) == {"post"}
    assert set(paths[f"{incident}/steps/{{step_code}}/complete"]) == {"post"}
    assert set(paths[f"{incident}/manual-attestations"]) == {"post"}
    assert set(paths[f"{incident}/reopen"]) == {"post"}
    # PLAN_70 Phase 2: `assign`·`close` 는 `acknowledge`·`manual-attestations` 와 같은 서비스
    # 메서드를 부르는 별칭이었고 호출처가 없어 지웠다. 다시 만들면 여기서 빨개진다.
    assert f"{incident}/assign" not in paths
    assert f"{incident}/close" not in paths
    assert set(paths[f"{incident}/take-over"]) == {"post"}
    assert set(paths[f"{incident}/approval-request"]) == {"post"}
    assert set(paths["/v1/runbooks/{runbook_id}/versions/{version}"]) == {"get"}
    for forbidden in (
        "emergency-call",
        "call-112",
        "call-119",
        "dispatch-technician",
        "insurance-decision",
        "legal-decision",
        "physical-control",
    ):
        assert f"{incident}/{forbidden}" not in paths


def test_incident_intake_rejects_raw_text_and_user_owned_severity():
    response = _client().post(
        "/v1/incidents",
        headers={"Authorization": "Bearer owner"},
        json={
            "storeId": "aaaaaaaa-1111-1111-1111-111111111111",
            "incidentType": "safety_or_medical",
            "sourceRef": "report:1",
            "redactedSummaryRef": "redacted:1",
            "startedAt": "2026-07-14T09:00:00+09:00",
            "nextCheckAt": "2026-07-14T09:10:00+09:00",
            "rawBody": "person name and medical details",
            "severity": "S0",
        },
    )

    assert response.status_code == 422


def test_manual_signal_attestation_rejects_raw_summary_and_contact_fields():
    response = _client().post(
        "/v1/incidents/manual-signal-attestations",
        headers={"Authorization": "Bearer owner"},
        json={
            "storeId": "aaaaaaaa-1111-1111-1111-111111111111",
            "signals": [
                {
                    "kind": "runtime_connector",
                    "sourceRef": "signal:connector-1",
                    "stateCode": "failed",
                    "observedAt": "2026-07-14T09:00:00+09:00",
                    "staleAfter": "2026-07-14T09:30:00+09:00",
                    "confidence": 1,
                    "consecutiveFailures": 3,
                }
            ],
            "rawSummary": "provider credential and customer details",
            "phoneNumber": "01012345678",
        },
    )

    assert response.status_code == 422


def test_incident_response_contract_never_exposes_execution_or_raw_payload_fields():
    schema = str(IncidentDTO.model_json_schema(by_alias=True))

    assert "externalEffectPerformed" in schema
    assert "executionPerformed" in schema
    assert "rawBody" not in schema
    assert "phoneNumber" not in schema
    assert "emergencyReceipt" not in schema


def test_incident_contact_contract_is_preview_only_exact_a1():
    schema = str(IncidentContactPreviewDTO.model_json_schema(by_alias=True))

    for field in (
        "payloadHash",
        "riskTier",
        "approvalContract",
        "approvalCreated",
        "outboxCreated",
        "externalEffectPerformed",
    ):
        assert field in schema
    for forbidden in ("messageBody", "phoneNumber", "providerReceipt"):
        assert forbidden not in schema
