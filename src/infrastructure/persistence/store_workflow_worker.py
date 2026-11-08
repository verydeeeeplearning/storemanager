"""Metadata-only Studio discovery, scoped health, and a tenant singleton lease."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from threading import Event
from typing import Any
from uuid import UUID

from psycopg.rows import dict_row

from src.domain.entities.manager_conversation import DueManagerMessage
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.interfaces.ports import AuthoringIdentity
from src.infrastructure.persistence.manager_agent_message_processing import (
    PostgresManagerAgentMessageProcessingRepository,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.runtime.store_workflow_worker import WorkflowWorkerScope


def _scope_args(scope: WorkflowWorkerScope) -> tuple[Any, ...]:
    return (
        scope.tenant_id,
        list(scope.store_ids),
        None if scope.workflow_ids is None else list(scope.workflow_ids),
    )


class ScopedWorkflowMessageProcessing(PostgresManagerAgentMessageProcessingRepository):
    def __init__(
        self,
        conn_factory: Any,
        *,
        maintenance_conn_factory: Any,
        scope: WorkflowWorkerScope,
        stop: Event,
    ) -> None:
        super().__init__(conn_factory, maintenance_conn_factory=maintenance_conn_factory)
        self.scope, self.stop = scope, stop

    def due_messages(self, *, tenant_id: str, limit: int) -> tuple[DueManagerMessage, ...]:
        if tenant_id != self.scope.tenant_id:
            raise ValueError("workflow discovery cannot change tenant")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("workflow discovery limit must be between one and 100")
        if self.stop.is_set() or self.scope.workflow_ids == ():
            return ()
        with self._maintenance_cursor() as cur:
            cur.execute(
                "SELECT * FROM app.due_store_workflow_messages(%s,%s,%s,%s)",
                (*_scope_args(self.scope), limit),
            )
            return tuple(
                DueManagerMessage(
                    tenant_id=tenant_id,
                    message_id=str(row["message_id"]),
                    owner_actor_id=str(row["owner_actor_id"]),
                    owner_role=row["owner_role"],
                )
                for row in cur.fetchall()
            )

    def claim_or_renew(self, *args: Any, **kwargs: Any) -> Any:
        if self.stop.is_set():
            return None
        return super().claim_or_renew(*args, **kwargs)

    def run_ids(self) -> tuple[str, ...]:
        if self.stop.is_set() or self.scope.workflow_ids == ():
            return ()
        with self._maintenance_cursor() as cur:
            cur.execute(
                "SELECT run_id FROM app.store_workflow_worker_runs(%s,%s,%s)",
                _scope_args(self.scope),
            )
            return tuple(str(row["run_id"]) for row in cur.fetchall())


class PostgresWorkflowWorkerHealth:
    def __init__(
        self, conn_factory: Callable[[], Any], maintenance_conn_factory: Callable[[], Any]
    ) -> None:
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._maintenance = maintenance_conn_factory

    def record(
        self, scope: WorkflowWorkerScope, *, running: bool, success: bool, error: str | None
    ) -> None:
        with self._maintenance() as conn:
            conn.execute(
                "SELECT app.record_store_workflow_worker(%s,%s,%s,%s,%s,%s)",
                (*_scope_args(scope), running, success, error),
            )

    def status(
        self, identity: AuthoringIdentity, store_id: str, *, stale_seconds: int = 60
    ) -> dict[str, Any]:
        if not 1 <= stale_seconds <= 86400:
            raise ValueError("workflow worker stale window is invalid")
        scope = ManagerWorkScope(identity.tenant_id, str(UUID(store_id)))
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            cur.execute(
                "SELECT h.running,h.last_poll_at,h.last_success_at,h.last_error,h.workflow_ids,"
                "clock_timestamp() AS observed_at, "
                "app.store_workflow_worker_busy(h.tenant_id,h.store_id) AS busy "
                "FROM store_workflow_worker_health h "
                "WHERE h.tenant_id=%s AND h.store_id=%s",
                (scope.tenant_id, scope.store_id),
            )
            row = cur.fetchone()
        if row is None:
            return {
                "status": "stopped",
                "workflow_ids": [],
                "last_poll_at": None,
                "last_success_at": None,
                "last_error": None,
            }
        fresh = (
            timedelta(0)
            <= row["observed_at"] - row["last_poll_at"]
            <= timedelta(seconds=stale_seconds)
        )
        status = (
            "stopped"
            if not row["running"]
            else "stale"
            if row["last_error"]
            else "busy"
            if row["busy"]
            else "stale"
            if not fresh
            else "busy"
            if row["last_success_at"] is None or row["last_poll_at"] > row["last_success_at"]
            else "running"
        )
        return {
            "status": status,
            "workflow_ids": [str(value) for value in row["workflow_ids"]]
            if row["workflow_ids"] is not None
            else None,
            **{
                key: row[key].isoformat() if row[key] else None
                for key in ("last_poll_at", "last_success_at")
            },
            "last_error": row["last_error"],
        }


@contextmanager
def workflow_worker_singleton(connect: Callable[[], Any], tenant_id: str) -> Iterator[None]:
    """A session advisory lock survives transactions and dies with the worker connection."""
    tenant = str(UUID(tenant_id))
    with connect() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT pg_try_advisory_lock(hashtext('store-workflow-worker'),"
                "hashtext(%s)) AS acquired",
                (tenant,),
            )
            if not cur.fetchone()["acquired"]:
                raise RuntimeError("workflow_worker_already_running")
        conn.commit()
        try:
            yield
        finally:
            conn.execute(
                "SELECT pg_advisory_unlock(hashtext('store-workflow-worker'),hashtext(%s))",
                (tenant,),
            )
