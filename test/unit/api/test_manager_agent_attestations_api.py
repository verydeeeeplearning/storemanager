from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_agent_attestation import (
    ManagerAgentHumanAttestation,
    ManagerCompletionReview,
)
from src.infrastructure.api.manager_agent_attestations import create_manager_attestations_router

TENANT, ACTOR, STORE, CASE, SNAPSHOT, PROOF = (str(uuid4()) for _ in range(6))
NOW = datetime(2026, 10, 9, tzinfo=UTC)
HEADERS = {"Authorization": "Bearer verified", "Idempotency-Key": "completion-confirmation-1"}
BODY = {
    "store_id": STORE,
    "accepted_snapshot_id": SNAPSHOT,
    "contract_hash": "a" * 64,
    "expected_case_version": 3,
    "confirmed": True,
}


class Service:
    def __init__(self):
        self.calls = []

    def review(self, identity, **values):
        self.calls.append(values)
        return ManagerCompletionReview(
            CASE, STORE, SNAPSHOT, "a" * 64, 3, ("확인한 조건",), True, None
        )

    def confirm(self, identity, **values):
        self.calls.append(values)
        return ManagerAgentHumanAttestation(
            PROOF,
            TENANT,
            STORE,
            CASE,
            SNAPSHOT,
            "a" * 64,
            3,
            values["confirmed"],
            ACTOR,
            f"manager-completion-attestation:{PROOF}",
            NOW,
            NOW + timedelta(hours=1),
        )


def client(service, role="owner"):
    app = FastAPI()
    app.include_router(
        create_manager_attestations_router(
            service=service, identity_resolver=lambda token: ProductIdentity(TENANT, ACTOR, role)
        )
    )
    return TestClient(app)


def test_reading_conditions_is_private_and_does_not_create_confirmation():
    service = Service()
    response = client(service).get(
        f"/v1/manager/cases/{CASE}/completion-attestation?store_id={STORE}", headers=HEADERS
    )
    assert response.status_code == 200
    assert response.json()["latest_confirmation"] is None
    assert response.json()["completion_conditions"] == ["확인한 조건"]
    assert response.headers["cache-control"] == "private, no-store"
    assert service.calls == [{"store_id": STORE, "case_id": CASE}]


@pytest.mark.security
@pytest.mark.parametrize(
    "extra",
    [
        {"actor_id": ACTOR},
        {"recorded_at": NOW.isoformat()},
        {"evidence_ref": "model-proof"},
        {"confirmed": 1},
        {"expected_case_version": True},
    ],
)
def test_forged_authority_or_nonexplicit_confirmation_never_reaches_service(extra):
    service = Service()
    response = client(service).post(
        f"/v1/manager/cases/{CASE}/completion-attestation", headers=HEADERS, json={**BODY, **extra}
    )
    assert response.status_code == 422
    assert service.calls == []


def test_negative_confirmation_does_not_announce_business_completion():
    service = Service()
    response = client(service).post(
        f"/v1/manager/cases/{CASE}/completion-attestation",
        headers=HEADERS,
        json={**BODY, "confirmed": False},
    )
    assert response.status_code == 200
    assert response.json() == {
        "attestation_id": PROOF,
        "confirmed": False,
        "recorded_at": NOW.isoformat().replace("+00:00", "Z"),
    }
    assert service.calls[0]["confirmed"] is False


@pytest.mark.security
def test_staff_cannot_confirm_for_the_owner():
    service = Service()
    response = client(service, role="staff").post(
        f"/v1/manager/cases/{CASE}/completion-attestation", headers=HEADERS, json=BODY
    )
    assert response.status_code == 403 and service.calls == []


def test_store_manager_confirmation_reaches_the_original_acceptor_scope_guard():
    service = Service()
    response = client(service, role="store_manager").post(
        f"/v1/manager/cases/{CASE}/completion-attestation", headers=HEADERS, json=BODY
    )
    assert response.status_code == 200 and service.calls[0]["store_id"] == STORE
