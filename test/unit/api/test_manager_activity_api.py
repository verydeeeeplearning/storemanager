"""Fixed metadata DTOs require authenticated explicit scope and never admit writes."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_activity import ActivityEntry, ActivityKind, ActivityPage
from src.domain.errors import PermissionDenied
from src.infrastructure.api.manager_activity import create_manager_activity_router

NOW = datetime(2026, 10, 9, tzinfo=UTC)
STORE, TENANT, ACTOR, CASE = (str(uuid4()) for _ in range(4))


class Service:
    def __init__(self):
        self.calls = []

    def list(self, identity, **kwargs):
        self.calls.append((identity, kwargs))
        return ActivityPage(
            (
                ActivityEntry(
                    entry_id=f"followup_scheduled:{uuid4()}",
                    kind=ActivityKind.FOLLOWUP_SCHEDULED,
                    store_id=STORE,
                    occurred_at=NOW,
                    status="active",
                    scheduled_for=NOW + timedelta(hours=1),
                    case_id=CASE,
                ),
            ),
            None,
            NOW,
        )


def client(service, role="owner"):
    app = FastAPI()
    app.include_router(
        create_manager_activity_router(
            service=service, identity_resolver=lambda token: ProductIdentity(TENANT, ACTOR, role)
        )
    )
    return TestClient(app)


def test_authenticated_fixed_feed_has_no_raw_body_actor_or_runtime_identity():
    service = Service()
    response = client(service).get(
        f"/v1/manager/activity?store_id={STORE}", headers={"Authorization": "Bearer verified"}
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["items"][0]["label"] == "다음 확인을 예약했어요."
    assert set(response.json()["items"][0]) == {
        "entry_id",
        "kind",
        "store_id",
        "occurred_at",
        "label",
        "status",
        "scheduled_for",
        "case_id",
        "approval_id",
    }
    assert service.calls[0][1]["store_id"] == STORE


@pytest.mark.parametrize(
    "query",
    ["", f"store_id={STORE}&actor_id={ACTOR}", "store_id=invalid", f"store_id={STORE}&limit=101"],
)
def test_invalid_or_unscoped_query_never_reaches_sources(query):
    service = Service()
    response = client(service).get(
        f"/v1/manager/activity?{query}", headers={"Authorization": "Bearer verified"}
    )
    assert response.status_code == 422 and service.calls == []


def test_role_authentication_and_current_adapter_rejection_are_preserved():
    service = Service()
    assert client(service).get(f"/v1/manager/activity?store_id={STORE}").status_code == 401
    assert (
        client(service, role="staff")
        .get(f"/v1/manager/activity?store_id={STORE}", headers={"Authorization": "Bearer verified"})
        .status_code
        == 403
    )

    def deny(*args, **kwargs):
        raise PermissionDenied("current store membership was revoked")

    service.list = deny
    assert (
        client(service)
        .get(f"/v1/manager/activity?store_id={STORE}", headers={"Authorization": "Bearer verified"})
        .status_code
        == 403
    )
    assert (
        client(service)
        .post("/v1/manager/activity", headers={"Authorization": "Bearer verified"})
        .status_code
        == 405
    )
