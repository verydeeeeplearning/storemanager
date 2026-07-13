"""Reusable tenant-bound composition for one bounded golden evaluation worker."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.application.run_context import RunContextResolver
from src.infrastructure.evaluation.golden_jobs import (
    GoldenEvalJobOutcome,
    PostgresGoldenEvalJobStore,
    PostgresGoldenEvalWorker,
)
from src.infrastructure.evaluation.runtime_eval import PostgresGoldenEvalRunner
from src.infrastructure.evaluation.shadow_runtime import PostgresGoldenShadowCaseExecutor
from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver
from src.infrastructure.runtime.run_factory import PostgresAgentRunFactory


@dataclass
class TenantGoldenEvalRuntime:
    """A worker fixed to one tenant, with explicit checkpointer cleanup."""

    tenant_id: str
    worker: PostgresGoldenEvalWorker
    executor: PostgresGoldenShadowCaseExecutor

    def run_next(
        self, *, worker_id: str, deadline_at: datetime | None = None
    ) -> GoldenEvalJobOutcome | None:
        if not worker_id.strip():
            raise ValueError("golden worker_id is required")
        return self.worker.run_next(
            tenant_id=self.tenant_id,
            worker_id=worker_id,
            deadline_at=deadline_at,
        )

    def close(self) -> None:
        self.executor.close()


def build_tenant_golden_eval_runtime(
    *,
    tenant_id: str,
    conn_factory: Any,
    policy_provider: Any,
    artifact_resolver: RuntimeArtifactResolver,
    run_store: Any,
    capability_service: Any,
    sensor_resolver: Any,
    runtime_tracer: Any,
    checkpointer: Any,
    trajectory_store: Any,
    evaluator_version: str = "trajectory-grader:v1",
    max_cases: int = 100,
) -> TenantGoldenEvalRuntime:
    """Build the production shadow worker from the same active runtime dependencies."""

    if not tenant_id.strip():
        raise ValueError("golden worker tenant_id is required")
    executor = PostgresGoldenShadowCaseExecutor(
        tenant_id=tenant_id,
        conn_factory=conn_factory,
        run_factory=PostgresAgentRunFactory(
            conn_factory,
            policy_provider=policy_provider,
            artifact_resolver=artifact_resolver,
        ),
        ctx_resolver=RunContextResolver(
            run_store=run_store,
            artifact_available=artifact_resolver.identity_available,
        ),
        service=capability_service,
        sensor_resolver=sensor_resolver,
        runtime_tracer=runtime_tracer,
        checkpointer=checkpointer,
    )
    worker = PostgresGoldenEvalWorker(
        jobs=PostgresGoldenEvalJobStore(
            conn_factory,
            evaluator_version=evaluator_version,
            max_cases=max_cases,
        ),
        runner=PostgresGoldenEvalRunner(
            conn_factory,
            trajectory_store,
            max_cases=max_cases,
        ),
        execute_case=executor,
    )
    return TenantGoldenEvalRuntime(tenant_id=tenant_id, worker=worker, executor=executor)
