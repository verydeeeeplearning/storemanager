"""Production golden evaluation runtime over already finished candidate shadow runs.

The shadow case executor (`shadow_runtime.py`) needs a capability decision service that was
removed with the old agent layer (PLAN_44 Phase 3), so the production worker had no factory.
This runtime needs none: for each curated case it resolves the one finished candidate shadow
trajectory of the frozen variant (`PostgresCandidateTrajectoryResolver`) and lets the existing
`PostgresGoldenEvalRunner` grade it and write the server-generated evidence. It calls no model
gateway, no checkpointer and no tool, so a tick cannot create cost or an external effect here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.infrastructure.evaluation.golden_jobs import (
    GoldenEvalJobOutcome,
    PostgresCandidateTrajectoryResolver,
    PostgresGoldenEvalJobStore,
    PostgresGoldenEvalWorker,
)
from src.infrastructure.evaluation.runtime_eval import PostgresGoldenEvalRunner


@dataclass
class TenantTrajectoryGoldenEvalRuntime:
    """A worker fixed to one tenant. Holds no connection, so `close` has nothing to release."""

    tenant_id: str
    worker: PostgresGoldenEvalWorker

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
        return None


def build_trajectory_golden_eval_runtime_factory(
    *,
    conn_factory: Any,
    trajectory_store: Any,
    evaluator_version: str,
    max_cases: int,
) -> Callable[[str], TenantTrajectoryGoldenEvalRuntime]:
    """Return the `golden_eval_runtime_factory` that `build_tick_runtime` expects."""

    def factory(tenant_id: str) -> TenantTrajectoryGoldenEvalRuntime:
        if not tenant_id.strip():
            raise ValueError("golden worker tenant_id is required")
        worker = PostgresGoldenEvalWorker(
            jobs=PostgresGoldenEvalJobStore(
                conn_factory,
                evaluator_version=evaluator_version,
                max_cases=max_cases,
            ),
            runner=PostgresGoldenEvalRunner(conn_factory, trajectory_store, max_cases=max_cases),
            execute_case=PostgresCandidateTrajectoryResolver(conn_factory),
        )
        return TenantTrajectoryGoldenEvalRuntime(tenant_id=tenant_id, worker=worker)

    return factory
