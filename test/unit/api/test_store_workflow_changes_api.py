"""Change-set and standard-check routes keep the same trust boundary as other workflow routes."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.store_workflows import StoreWorkflowService
from src.domain.entities.store_workflow import WorkflowConflict
from src.infrastructure.api.store_workflows import create_store_workflows_router
from src.infrastructure.runtime.store_workflow_evaluator import SyntheticWorkflowEvaluator
from test.unit.api.test_store_workflow_api import OWNER, STORE, WORKFLOW, Repository

HEADERS = {"Authorization": "Bearer unit"}
CHANGE = str(uuid4())


class Changes:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def list(self, identity, store_id, workflow_id):
        return [{"change_id": CHANGE, "status": "applied", "summary": ["'x' 단계 추가"]}]

    def cancel(self, identity, store_id, workflow_id, change_id, *, command_id):
        self.calls.append(("cancel", change_id, command_id))
        raise WorkflowConflict("현재 변경안 상태에서는 요청한 처리를 할 수 없습니다.")

    def undo(self, identity, store_id, workflow_id, change_id, *, command_id):
        self.calls.append(("undo", change_id, command_id))
        return {"change_id": change_id, "status": "undone"}


def app_client(*, changes=None, evaluator=None):
    app = FastAPI()
    app.include_router(
        create_store_workflows_router(
            service=StoreWorkflowService(Repository(), evaluator=evaluator, changes=changes),
            identity_resolver=lambda _: OWNER,
        )
    )
    return TestClient(app)


@pytest.fixture
def ledger():
    changes = Changes()
    with app_client(changes=changes, evaluator=SyntheticWorkflowEvaluator()) as http:
        yield http, changes


def test_change_list_undo_and_cancel_map_to_the_ledger(ledger):
    http, changes = ledger
    base = f"/v1/manager/workflows/{WORKFLOW}/changes"
    listed = http.get(f"{base}?store_id={STORE}", headers=HEADERS)
    assert listed.status_code == 200
    assert listed.json()["changes"][0]["change_id"] == CHANGE
    command = str(uuid4())
    undone = http.post(
        f"{base}/{CHANGE}/undo?store_id={STORE}", headers=HEADERS, json={"command_id": command}
    )
    assert undone.status_code == 200 and undone.json()["status"] == "undone"
    cancelled = http.post(
        f"{base}/{CHANGE}/cancel?store_id={STORE}", headers=HEADERS, json={"command_id": command}
    )
    assert cancelled.status_code == 409
    assert [call[:2] for call in changes.calls] == [("undo", CHANGE), ("cancel", CHANGE)]


@pytest.mark.parametrize(
    ("change_id", "body"),
    [
        (CHANGE, {"command_id": "not-a-uuid"}),
        (CHANGE, {"command_id": str(uuid4()), "expected_revision": 1}),
        ("not-a-uuid", {"command_id": str(uuid4())}),
    ],
)
def test_malformed_change_requests_never_reach_the_ledger(ledger, change_id, body):
    http, changes = ledger
    response = http.post(
        f"/v1/manager/workflows/{WORKFLOW}/changes/{change_id}/undo?store_id={STORE}",
        headers=HEADERS,
        json=body,
    )
    assert response.status_code == 422
    assert changes.calls == []


def test_standard_check_returns_the_server_report(ledger):
    http, _ = ledger
    response = http.post(
        f"/v1/manager/workflows/{WORKFLOW}/check?store_id={STORE}",
        headers=HEADERS,
        json={"draft_revision": 1, "business_date": "2026-10-25"},
    )
    assert response.status_code == 200
    report = response.json()
    assert report["status"] == "passed"
    assert {case["case_id"] for case in report["cases"]} == {"normal", "incomplete", "stale"}


def test_change_and_check_routes_are_unavailable_without_their_adapters():
    with app_client() as http:
        base = f"/v1/manager/workflows/{WORKFLOW}"
        assert http.get(f"{base}/changes?store_id={STORE}", headers=HEADERS).status_code == 503
        response = http.post(
            f"{base}/check?store_id={STORE}",
            headers=HEADERS,
            json={"draft_revision": 1, "business_date": "2026-10-25"},
        )
        assert response.status_code == 503
