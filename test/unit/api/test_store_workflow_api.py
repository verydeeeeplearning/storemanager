"""HTTP trust boundaries and unavailable execution never return canned success."""

from copy import deepcopy
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow import WorkflowConflict, WorkflowDefinition
from src.domain.errors import PermissionDenied
from src.infrastructure.api.store_workflows import create_store_workflows_router
from test.unit.domain.test_store_workflow import margin_definition

STORE = str(uuid4())
WORKFLOW = str(uuid4())
OWNER = ProductIdentity(str(uuid4()), str(uuid4()), "owner", STORE)


class Repository:
    """Unit double only; durable CAS and RLS have separate PostgreSQL tests."""

    def __init__(self):
        definition = WorkflowDefinition.from_dict(margin_definition())
        self.workflow = {
            "workflow_id": WORKFLOW,
            "store_id": STORE,
            "draft_revision": 1,
            "active_revision": None,
            "layout_revision": 1,
            "state": "draft",
            "control_version": 0,
            "cancellation_epoch": 0,
            "schedule": {
                "next_due_at": None,
                "timezone": None,
                "activation_command_id": None,
                "last_error": None,
                "last_checked_at": None,
            },
            "title": "매일 마진 확인",
            "definition": definition.to_dict(),
            "layout": {"positions": []},
            "semantic_digest": definition.semantic_digest,
            "validation": definition.validation(),
            "updated_at": "2026-10-24T00:00:00+00:00",
        }
        self.commands = []

    def page(self, identity, store_id):
        if store_id != STORE:
            raise PermissionDenied("outside store")
        return [deepcopy(self.workflow)]

    def get(self, identity, store_id, workflow_id, *, active=False):
        self.page(identity, store_id)
        return deepcopy(self.workflow)

    def command(self, identity, store_id, workflow_id, *, command_id, operation, payload):
        self.page(identity, store_id)
        self.commands.append((identity, command_id, operation, deepcopy(payload)))
        if operation == "draft" and payload["expected_revision"] != 1:
            raise WorkflowConflict("stale draft")
        return deepcopy(self.workflow)

    def revisions(self, identity, store_id, workflow_id):
        self.page(identity, store_id)
        return []


@pytest.fixture
def client():
    repository = Repository()
    app = FastAPI()
    app.include_router(
        create_store_workflows_router(
            service=StoreWorkflowService(repository),
            identity_resolver=lambda _: OWNER,
        )
    )
    with TestClient(app) as client:
        yield client, repository


def test_store_workflow_api_authentication_precedes_body_validation(client):
    http, repository = client
    response = http.post(f"/v1/manager/workflows?store_id={STORE}", json={})
    assert response.status_code == 401
    assert repository.commands == []


def test_store_workflow_api_rejects_identity_in_body_and_current_store_mismatch(client):
    http, repository = client
    body = {
        "command_id": str(uuid4()),
        "definition": margin_definition(),
        "actor_id": OWNER.actor_id,
    }
    assert (
        http.post(
            f"/v1/manager/workflows?store_id={STORE}",
            headers={"Authorization": "Bearer unit"},
            json=body,
        ).status_code
        == 422
    )
    assert (
        http.get(
            f"/v1/manager/workflows?store_id={uuid4()}", headers={"Authorization": "Bearer unit"}
        ).status_code
        == 403
    )
    assert repository.commands == []


def test_store_workflow_api_create_and_draft_share_authenticated_service(client):
    http, repository = client
    headers = {"Authorization": "Bearer unit"}
    body = {"command_id": str(uuid4()), "definition": margin_definition()}
    response = http.post(f"/v1/manager/workflows?store_id={STORE}", headers=headers, json=body)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.json()["workflow_id"] == WORKFLOW
    assert repository.commands[0][0] is OWNER
    response = http.patch(
        f"/v1/manager/workflows/{WORKFLOW}/draft?store_id={STORE}",
        headers=headers,
        json={**body, "expected_revision": 2},
    )
    assert response.status_code == 409


def test_store_workflow_api_unsupported_nodes_never_reach_persistence(client):
    http, repository = client
    definition = margin_definition()
    definition["nodes"][1]["type"] = "payment"
    response = http.post(
        f"/v1/manager/workflows?store_id={STORE}",
        headers={"Authorization": "Bearer unit"},
        json={"command_id": str(uuid4()), "definition": definition},
    )
    assert response.status_code == 422
    assert repository.commands == []


def test_store_workflow_api_missing_runtime_is_unavailable(client):
    http, _ = client
    base = f"/v1/manager/workflows/{WORKFLOW}/runs?store_id={STORE}"
    headers = {"Authorization": "Bearer unit"}
    assert http.get(base, headers=headers).status_code == 503
    response = http.post(
        base, headers=headers, json={"command_id": str(uuid4()), "draft_revision": 1}
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "workflow_unavailable"


def test_store_workflow_service_freezes_revision_for_submitter_and_rejects_paused():
    repository = Repository()
    calls = []

    def submit(identity, store, workflow, command):
        if workflow["state"] in {"paused", "stopped"}:
            raise WorkflowConflict("runtime blocks a new stopped workflow command")
        calls.append((identity, store, workflow, command))
        return {"run_id": "actual-runtime-receipt", "state": "running"}

    service = StoreWorkflowService(repository, submit)
    command = str(uuid4())
    receipt = service.submit_run(OWNER, STORE, WORKFLOW, command_id=command, draft_revision=1)
    assert receipt["state"] == "running"
    assert calls[0][2]["semantic_digest"] == repository.workflow["semantic_digest"]
    repository.workflow["state"] = "paused"
    with pytest.raises(WorkflowConflict):
        service.submit_run(OWNER, STORE, WORKFLOW, command_id=str(uuid4()), draft_revision=1)
    assert len(calls) == 1
