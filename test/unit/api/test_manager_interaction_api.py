from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_interaction import InteractionDefault, TaskInteraction
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.infrastructure.api.manager_interaction import create_manager_interaction_router

TENANT, ACTOR, STORE, CASE = (str(uuid4()) for _ in range(4))
IDENTITY = ProductIdentity(TENANT, ACTOR, "owner")


def client(service):
    app = FastAPI()
    app.include_router(
        create_manager_interaction_router(
            service=service, identity_resolver=lambda _token: IDENTITY
        )
    )
    return TestClient(app)


def test_personal_default_uses_current_identity_and_a_separate_store_command():
    now = datetime.now(UTC)
    item = InteractionDefault(
        TENANT,
        STORE,
        ACTOR,
        "collaborative",
        1,
        now,
        now + timedelta(hours=1),
        "test:private-retention",
    )
    seen = []
    service = SimpleNamespace(
        get_default=lambda *_a, **_kw: item,
        change_default=lambda identity, **kw: seen.append((identity, kw)) or item,
    )
    response = client(service).patch(
        "/v1/manager/interaction-default",
        headers={"Authorization": "Bearer test", "Idempotency-Key": "personal-default-one"},
        json={"store_id": STORE, "mode": "collaborative", "expected_version": 0},
    )
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    assert seen == [
        (
            IDENTITY,
            {
                "store_id": STORE,
                "mode": "collaborative",
                "expected_version": 0,
                "idempotency_key": "personal-default-one",
            },
        )
    ]
    assert "case_id" not in response.json()["interaction"]


def test_only_selected_task_parameters_reach_the_service_and_response_is_private():
    now = datetime.now(UTC)
    item = TaskInteraction(
        TENANT, STORE, CASE, ACTOR, "autonomous", "task", 1, now, now + timedelta(hours=1)
    )
    seen = []
    service = SimpleNamespace(
        get=lambda *_args, **_kwargs: item,
        change=lambda identity, **kw: seen.append((identity, kw)) or item,
    )
    response = client(service).patch(
        f"/v1/manager/cases/{CASE}/interaction",
        headers={"Authorization": "Bearer test", "Idempotency-Key": "interaction-one"},
        json={"store_id": STORE, "mode": "autonomous", "expected_version": 0},
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert seen[0][0] == IDENTITY
    assert seen[0][1] == dict(
        store_id=STORE,
        case_id=CASE,
        mode="autonomous",
        expected_version=0,
        idempotency_key="interaction-one",
    )


@pytest.mark.parametrize(
    "change",
    [
        {"mode": "approval"},
        {"expected_version": True},
        {"actor_id": ACTOR},
        {"expected_version": -1},
    ],
)
def test_invalid_or_authority_fields_never_reach_service(change):
    service = SimpleNamespace(change=lambda *_a, **_k: pytest.fail("invalid input reached service"))
    response = client(service).patch(
        f"/v1/manager/cases/{CASE}/interaction",
        headers={"Authorization": "Bearer test", "Idempotency-Key": "interaction-one"},
        json={"store_id": STORE, "mode": "autonomous", "expected_version": 0, **change},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "error,status",
    [(PermissionDenied("private secret"), 403), (ManagerContractConflict("private secret"), 409)],
)
def test_conflicts_and_denials_do_not_expose_private_exception_text(error, status):
    def get(*_args, **_kwargs):
        raise error

    response = client(SimpleNamespace(get=get)).get(
        f"/v1/manager/cases/{CASE}/interaction?store_id={STORE}",
        headers={"Authorization": "Bearer test"},
    )
    assert response.status_code == status
    assert "private secret" not in response.text
