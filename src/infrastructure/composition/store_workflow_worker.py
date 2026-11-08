"""Compose only Studio messages and their native manager graph runs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from threading import Event
from time import monotonic
from typing import Any

from src.infrastructure.composition import config, parts
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.store_workflow_worker import (
    PostgresWorkflowWorkerHealth,
    ScopedWorkflowMessageProcessing,
)
from src.infrastructure.runtime.store_workflow_worker import (
    ScopedWorkflowWorker,
    WorkflowWorkerScope,
)


class WorkflowRunQueue(PostgresRunQueue):
    def __init__(
        self, connect: Callable[[], Any], *, processing: Any, stop: Event, lease_seconds: int
    ) -> None:
        super().__init__(connect, lease_seconds=lease_seconds)
        self.processing, self.stop = processing, stop

    def claim_due(self, worker_id: str, scope: Any, **kwargs: Any) -> Any:
        if self.stop.is_set():
            return ()
        included = self.processing.run_ids()
        if self.stop.is_set():
            return ()
        return super().claim_due(worker_id, scope, include_run_ids=included, **kwargs)


class _NoWorkflowOutbox:
    def dispatch(self, *_args: Any, **_kwargs: Any) -> int:
        # Studio tools persist in-app results; this worker cannot dispatch other workloads.
        return 0


def build_store_workflow_worker(
    scope: WorkflowWorkerScope,
    *,
    schedules: Any,
    worker_id: str = "studio-worker",
    stop: Event | None = None,
    budget_limits: Mapping[str, int] | None = None,
) -> tuple[ScopedWorkflowWorker, Any]:
    from src.application.run_context import RunContextResolver
    from src.infrastructure.composition.manager_agent import build_manager_agent_message_runtime
    from src.infrastructure.composition.runtime import (
        _build_tick_model_gateway,
        build_active_runtime_tracer,
        build_agent_tick_driver,
    )
    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.persistence.tenant_scope import GucTenantScope
    from src.infrastructure.runtime.manager_request_window import manager_request_window
    from src.infrastructure.runtime.tenant_quota import PostgresTenantRunQuota
    from src.infrastructure.runtime.tick import run_tick

    dsn = config.state_db_dsn()
    if not dsn:
        raise RuntimeError("workflow worker requires its configured database")
    connect = config._conn_factory(dsn)
    exporter: Any = None
    try:
        maintenance = parts.manager_maintenance_connector()
        stop = stop if stop is not None else Event()
        processing = ScopedWorkflowMessageProcessing(
            connect, maintenance_conn_factory=maintenance, scope=scope, stop=stop
        )
        exporter = parts.build_trace_exporter()
        tracer = build_active_runtime_tracer(connect, trace_exporter=exporter)
        artifacts = parts.build_runtime_artifact_resolver(required=True)
        gateway = _build_tick_model_gateway(connect)
        manager = build_manager_agent_message_runtime(
            connect,
            artifacts=artifacts,
            mcp_runtime=None,
            gateway=gateway,
            worker_id=worker_id,
            tracer=tracer,
            processing=processing,
            budget_limits=budget_limits,
        )
        if manager is None or manager.agent_for is None:
            raise RuntimeError("workflow worker native manager is unavailable")
        store = PostgresRunStateStore(connect)

        def refuse_other(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("workflow worker only admits scoped native manager runs")

        driver = build_agent_tick_driver(
            resolve_context=RunContextResolver(
                run_store=store, staged_admission=manager.staged_admission
            ).resolve,
            approvals=None,
            gateway=gateway,
            instruction_for=refuse_other,
            checkpointer_for=refuse_other,
            prepared_decision_for=refuse_other,
            kernel_tools_for=refuse_other,
            manager_agent_for=manager.agent_for,
            tracer=tracer,
        )
        timing = parts._outer_run_timing_from_env()
        queue = WorkflowRunQueue(
            connect, processing=processing, stop=stop, lease_seconds=timing.lease_seconds
        )

        def drive() -> dict[str, Any]:
            with manager_request_window(timing.tick_timeout_seconds):
                report = run_tick(
                    queue=queue,
                    run_store=store,
                    outbox=_NoWorkflowOutbox(),
                    driver=driver,
                    dispatcher=refuse_other,
                    scope=GucTenantScope(scope.tenant_id),
                    worker_id=worker_id,
                    limit=timing.live_runs_per_request,
                    quota=PostgresTenantRunQuota(connect),
                    lease_heartbeat_seconds=timing.heartbeat_seconds,
                    deadline_monotonic=monotonic()
                    + timing.tick_timeout_seconds
                    - timing.safety_margin_seconds,
                    required_run_window_seconds=timing.run_window_seconds,
                    on_run_failed=lambda run_id, run_scope: tracer.record_failed_terminal(
                        run_id, str(run_scope.tenant_id)
                    ),
                )
            return {
                "advanced": list(report.advanced),
                "completed": list(report.completed),
                "errors": (
                    ["run_failure"] if report.failed or report.failure_recording_errors else []
                ),
                "quota_denied": list(report.quota_denied),
            }

        health = PostgresWorkflowWorkerHealth(connect, maintenance)
        return ScopedWorkflowWorker(
            scope=scope,
            schedules=schedules,
            messages=lambda: manager.run_pass(scope.tenant_id),
            drive=drive,
            record=partial(health.record, scope),
            stop=stop,
        ), exporter
    except BaseException:
        if exporter is not None:
            for operation in (exporter.force_flush, exporter.shutdown):
                try:
                    operation()
                except Exception:  # noqa: BLE001 — preserve the assembly error and finish cleanup
                    pass
        config.close_connection_pools()
        raise
