from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.infrastructure.api.store_workflows import create_store_workflows_router
from test.unit.api.test_store_workflow_api import OWNER, STORE, WORKFLOW, Repository


def test_controls_require_a_separate_current_control_version():
    repo = Repository()
    app = FastAPI()
    app.include_router(
        create_store_workflows_router(
            service=StoreWorkflowService(repo), identity_resolver=lambda _: OWNER
        )
    )
    with TestClient(app) as http:
        response = http.post(
            f"/v1/manager/workflows/{WORKFLOW}/control?store_id={STORE}",
            headers={"Authorization": "Bearer owner"},
            json={"command_id": WORKFLOW, "expected_active_revision": 1, "action": "pause"},
        )
    assert response.status_code == 422
    assert repo.commands == []


def test_trial_api_is_separate_from_operational_submission_and_preserves_scope():
    calls = []

    class Trials:
        def submit(self, identity, store, workflow, **kwargs):
            calls.append((identity, store, workflow, kwargs))
            return {"trial_id": WORKFLOW, "simulation_only": True, "mode": "deterministic"}

        def list(self, identity, store, workflow):
            return [{"trial_id": WORKFLOW, "simulation_only": True}]

    repo = Repository()
    service = StoreWorkflowService(repo, trial_service=Trials())
    app = FastAPI()
    app.include_router(
        create_store_workflows_router(service=service, identity_resolver=lambda _: OWNER)
    )
    body = {
        "command_id": WORKFLOW,
        "draft_revision": 1,
        "business_date": "2026-10-24",
        "synthetic_inputs": {"sales_krw": 100000, "direct_cost_krw": 30000},
    }
    with TestClient(app) as http:
        headers = {"Authorization": "Bearer owner"}
        url = f"/v1/manager/workflows/{WORKFLOW}/trials?store_id={STORE}"
        assert (
            http.post(url, headers=headers, json={**body, "actor_id": OWNER.actor_id}).status_code
            == 422
        )
        response = http.post(url, headers=headers, json=body)
        assert response.status_code == 200 and response.json()["simulation_only"] is True
        assert http.get(url, headers=headers).json()["trials"][0]["trial_id"] == WORKFLOW
    assert len(calls) == 1 and calls[0][:3] == (OWNER, STORE, WORKFLOW)
    assert calls[0][3]["synthetic_inputs"] == body["synthetic_inputs"]
    assert repo.commands == []


def test_missing_trial_runner_does_not_manufacture_a_trial_result():
    app = FastAPI()
    app.include_router(
        create_store_workflows_router(
            service=StoreWorkflowService(Repository()), identity_resolver=lambda _: OWNER
        )
    )
    with TestClient(app) as http:
        response = http.post(
            f"/v1/manager/workflows/{WORKFLOW}/trials?store_id={STORE}",
            headers={"Authorization": "Bearer owner"},
            json={
                "command_id": WORKFLOW,
                "draft_revision": 1,
                "business_date": "2026-10-24",
                "synthetic_inputs": {"sales_krw": 0, "direct_cost_krw": 0},
            },
        )
    assert response.status_code == 503


def test_capabilities_distinguish_scheduler_support_from_a_missing_worker():
    service = StoreWorkflowService(Repository(), scheduling_configured=True)
    value = service.capabilities(OWNER, STORE)
    assert value["scheduling_configured"] is True
    assert value["execution_worker"]["status"] == "unconfigured"
