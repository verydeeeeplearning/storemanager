"""Memory HTTP requests preserve scope, privacy and current-version controls."""

from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_memory import ManagerMemory, MemoryCategory, MemoryStatus
from src.infrastructure.api.manager_memory import create_manager_memory_router

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "aaaaaaaa-1111-1111-1111-111111111111"
ACTOR = "33333333-3333-3333-3333-333333333333"
NOW = datetime(2026, 10, 9, tzinfo=UTC)
HEADERS = {"Authorization": "Bearer verified", "Idempotency-Key": "memory-api-one"}


class Service:
    def __init__(self):
        self.calls = []

    def save(self, access, **kwargs):
        self.calls.append((access, kwargs))
        return ManagerMemory(
            memory_id=ACTOR,
            tenant_id=TENANT,
            store_id=STORE,
            category=MemoryCategory(kwargs["category"]),
            text=kwargs["text"],
            version=1,
            status=MemoryStatus.ACTIVE,
            created_at=NOW,
            updated_at=NOW,
            expires_at=NOW + timedelta(days=1),
            retention_policy_ref="policy:memory",
            acting_for_actor_id=ACTOR,
        )

    def list(self, access, **kwargs):
        self.calls.append((access, kwargs))
        return ()


def client(service, *, role="owner"):
    app = FastAPI()
    app.include_router(
        create_manager_memory_router(
            service=service,
            identity_resolver=lambda token: ProductIdentity(TENANT, ACTOR, role),
        )
    )
    return TestClient(app)


def test_create_requires_authenticated_scope_and_discards_unknown_approval_fields():
    service = Service()
    response = client(service).post(
        "/v1/manager/memories",
        headers=HEADERS,
        json={
            "store_id": STORE,
            "category": "store_fact",
            "text": "월요일 휴무",
        },
    )
    assert response.status_code == 200
    assert response.json()["memory_id"] == ACTOR
    assert response.headers["cache-control"] == "private, no-store"
    assert service.calls[0][0].authorized_store_ids == frozenset({STORE})
    rejected = client(service).post(
        "/v1/manager/memories",
        headers=HEADERS,
        json={
            "store_id": STORE,
            "category": "behavior_rule",
            "text": "항상 연락",
            "approved": True,
        },
    )
    assert rejected.status_code == 422
    assert len(service.calls) == 1


def test_storeless_list_is_rejected_instead_of_becoming_a_tenant_wildcard():
    service = Service()
    assert client(service).get("/v1/manager/memories", headers=HEADERS).status_code == 422
    assert service.calls == []


def test_staff_cannot_read_or_write_owner_memory():
    service = Service()
    response = client(service, role="staff").get(
        "/v1/manager/memories",
        params={"store_id": STORE},
        headers=HEADERS,
    )
    assert response.status_code == 403
    assert service.calls == []


def test_missing_identity_is_unauthorized_and_missing_service_is_unavailable():
    service = Service()
    assert (
        client(service).get("/v1/manager/memories", params={"store_id": STORE}).status_code == 401
    )
    assert (
        client(None)
        .get(
            "/v1/manager/memories",
            params={"store_id": STORE},
            headers=HEADERS,
        )
        .status_code
        == 503
    )


def test_edits_and_forgetting_require_the_observed_version_and_idempotency_key():
    api = client(Service())
    response = api.patch(
        f"/v1/manager/memories/{ACTOR}",
        headers=HEADERS,
        json={
            "store_id": STORE,
            "category": "store_fact",
            "text": "변경",
        },
    )
    assert response.status_code == 422
    response = api.delete(
        f"/v1/manager/memories/{ACTOR}", params={"store_id": STORE}, headers=HEADERS
    )
    assert response.status_code == 422
    response = api.post(
        "/v1/manager/memories",
        headers={"Authorization": "Bearer verified"},
        json={"store_id": STORE, "category": "store_fact", "text": "사실"},
    )
    assert response.status_code == 422
