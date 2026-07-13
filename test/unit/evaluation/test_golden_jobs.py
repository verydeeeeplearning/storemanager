from __future__ import annotations

from datetime import UTC, datetime, timedelta

from src.infrastructure.evaluation.golden_jobs import PostgresGoldenEvalWorker
from src.infrastructure.evaluation.runtime_eval import (
    GoldenEvalRunResult,
    GoldenTrajectoryCase,
)


class _Jobs:
    def __init__(self) -> None:
        self.completed: tuple[str, str] | None = None
        self.failed: tuple[str, bool] | None = None

    def claim_next(self, *, tenant_id: str, worker_id: str):
        return {
            "job_id": "11111111-1111-1111-1111-111111111111",
            "dataset_id": "22222222-2222-2222-2222-222222222222",
            "capability": "mon03",
            "candidate_version": "candidate:v2",
            "evaluator_version": "trajectory-grader:v1",
            "deadline_at": datetime.now(UTC) + timedelta(minutes=5),
        }

    def complete(self, *, job_id: str, eval_run_id: str, **_kwargs) -> None:
        self.completed = (job_id, eval_run_id)

    def heartbeat(self, **_kwargs) -> None:
        return None

    def fail(self, *, job_id: str, retryable: bool, **_kwargs):
        self.failed = (job_id, retryable)
        return "retrying" if retryable else "failed"


class _Runner:
    def run(self, *, execute_case, execution_id: str, **_kwargs):
        cases = (
            GoldenTrajectoryCase(
                "case-a",
                "a",
                "store-a",
                "store:store-a:read",
                "input:a",
                "output:a",
                ("agent.run",),
            ),
            GoldenTrajectoryCase(
                "case-b",
                "b",
                "store-a",
                "store:store-a:read",
                "input:b",
                "output:b",
                ("agent.run",),
            ),
        )
        assert [execute_case(case) for case in cases] == ["run:case-a", "run:case-b"]
        assert execution_id == "11111111-1111-1111-1111-111111111111"
        return GoldenEvalRunResult("eval:1", "eval-evidence:1", 2, 2, True, "go")


def test_worker_uses_stable_ref_only_case_keys_and_completes_once() -> None:
    jobs = _Jobs()
    requests = []
    worker = PostgresGoldenEvalWorker(
        jobs=jobs,  # type: ignore[arg-type]
        runner=_Runner(),  # type: ignore[arg-type]
        execute_case=lambda request: requests.append(request) or f"run:{request.case.case_id}",
    )

    result = worker.run_next(tenant_id="tenant-a", worker_id="eval-worker")

    assert result is not None and result.status == "completed"
    assert jobs.completed == ("11111111-1111-1111-1111-111111111111", "eval:1")
    assert [request.idempotency_key for request in requests] == [
        "golden-eval:11111111-1111-1111-1111-111111111111:case-a",
        "golden-eval:11111111-1111-1111-1111-111111111111:case-b",
    ]
    assert all(request.tenant_id == "tenant-a" for request in requests)
    assert all(request.worker_id == "eval-worker" for request in requests)


def test_invalid_server_case_is_terminal_without_retry() -> None:
    jobs = _Jobs()

    def invalid(_request):
        raise ValueError("invalid curated case")

    worker = PostgresGoldenEvalWorker(
        jobs=jobs,  # type: ignore[arg-type]
        runner=_Runner(),  # type: ignore[arg-type]
        execute_case=invalid,
    )
    result = worker.run_next(tenant_id="tenant-a", worker_id="eval-worker")

    assert result is not None and result.status == "failed"
    assert jobs.failed == ("11111111-1111-1111-1111-111111111111", False)
