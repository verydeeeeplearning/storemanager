from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.eval_promotion import create_eval_promotion_router


class _Service:
    def __init__(self) -> None:
        self.request: dict[str, str] | None = None
        self.case_request: dict[str, object] | None = None

    def enqueue_eval_run(self, identity, **request):
        self.request = {"tenant_id": identity.tenant_id, **request}
        return {
            "job_id": "11111111-1111-1111-1111-111111111111",
            "status": "queued",
        }

    def get_eval_job(self, identity, *, job_id: str):
        return {"job_id": job_id, "status": "queued", "tenant_id": identity.tenant_id}

    def curate_golden_case(self, identity, **request):
        self.case_request = {"tenant_id": identity.tenant_id, **request}
        return {
            "case_id": "33333333-3333-3333-3333-333333333333",
            "dataset_id": request["dataset_id"],
            "store_id": request["store_id"],
        }


def _client(service: _Service) -> TestClient:
    app = FastAPI()
    app.include_router(
        create_eval_promotion_router(
            identity_resolver=lambda _token: ProductIdentity("tenant-a", "owner-a", "owner"),
            service=service,  # type: ignore[arg-type]
        )
    )
    return TestClient(app)


def test_eval_run_api_accepts_no_client_metrics_or_evaluator() -> None:
    service = _Service()
    client = _client(service)
    payload = {
        "datasetId": "22222222-2222-2222-2222-222222222222",
        "candidateVersion": "candidate:v2",
        "idempotencyKey": "eval-request:1",
    }

    response = client.post(
        "/v1/evals/runs", headers={"Authorization": "Bearer owner"}, json=payload
    )
    injected = client.post(
        "/v1/evals/runs",
        headers={"Authorization": "Bearer owner"},
        json=payload | {"metrics": {"adoptionSuccesses": 999}, "evaluatorVersion": "evil"},
    )

    assert response.status_code == 202
    assert service.request == {
        "tenant_id": "tenant-a",
        "dataset_id": "22222222-2222-2222-2222-222222222222",
        "candidate_version": "candidate:v2",
        "idempotency_key": "eval-request:1",
    }
    assert injected.status_code == 422


def test_golden_case_api_never_accepts_client_input_ref_or_metrics() -> None:
    service = _Service()
    client = _client(service)
    dataset_id = "22222222-2222-2222-2222-222222222222"
    payload = {
        "caseKey": "store-opening-1",
        "storeId": "44444444-4444-4444-4444-444444444444",
        "expectedOutputRef": "object://eval/expected-1",
        "requiredEvents": ["agent.run", "trace.persist"],
    }

    created = client.post(
        f"/v1/evals/datasets/{dataset_id}/cases",
        headers={"Authorization": "Bearer owner"},
        json=payload,
    )
    forged = client.post(
        f"/v1/evals/datasets/{dataset_id}/cases",
        headers={"Authorization": "Bearer owner"},
        json=payload
        | {
            "inputRef": "sha256:attacker-controlled",
            "metrics": {"passed": 999},
        },
    )

    assert created.status_code == 201
    assert service.case_request == {
        "tenant_id": "tenant-a",
        "dataset_id": dataset_id,
        "case_key": "store-opening-1",
        "store_id": "44444444-4444-4444-4444-444444444444",
        "expected_output_ref": "object://eval/expected-1",
        "required_events": ("agent.run", "trace.persist"),
    }
    assert forged.status_code == 422


def test_eval_run_api_says_when_no_golden_runner_exists() -> None:
    """PLAN_70 Phase 3 D-20 - 실행기가 없는 배포는 202 로 쌓지 않고 409 와 명확한 코드를 준다."""
    from src.infrastructure.api.eval_promotion import EvalRunnerUnavailable

    class _NoRunner(_Service):
        def enqueue_eval_run(self, identity, **request):
            raise EvalRunnerUnavailable("no golden evaluation runner is configured")

    response = _client(_NoRunner()).post(
        "/v1/evals/runs",
        headers={"Authorization": "Bearer owner"},
        json={
            "datasetId": "22222222-2222-2222-2222-222222222222",
            "candidateVersion": "candidate:v2",
            "idempotencyKey": "eval-request:1",
        },
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "golden_eval_runner_unavailable"
