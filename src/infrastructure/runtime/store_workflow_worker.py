"""A scoped Studio poll; the existing manager graph owns model and tool execution."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from threading import Event
from typing import Any
from uuid import UUID


@dataclass(frozen=True)
class WorkflowWorkerScope:
    tenant_id: str
    store_ids: tuple[str, ...]
    workflow_ids: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "tenant_id", str(UUID(self.tenant_id)))
        if not self.store_ids or len(self.store_ids) > 100:
            raise ValueError("workflow worker requires one to 100 stores")
        object.__setattr__(self, "store_ids", tuple(sorted({str(UUID(s)) for s in self.store_ids})))
        if self.workflow_ids is not None:
            if len(self.workflow_ids) > 100:
                raise ValueError("workflow worker workflow scope exceeds 100")
            object.__setattr__(
                self, "workflow_ids", tuple(sorted({str(UUID(w)) for w in self.workflow_ids}))
            )


class ScopedWorkflowWorker:
    def __init__(
        self,
        *,
        scope: WorkflowWorkerScope,
        schedules: Any,
        messages: Callable[[], Any],
        drive: Callable[[], dict[str, Any]],
        record: Callable[..., None],
        stop: Event | None = None,
        limit: int = 5,
    ) -> None:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("workflow worker limit must be between one and 100")
        self.scope, self.schedules = scope, schedules
        self._messages, self._drive, self._record = messages, drive, record
        self.stop = stop if stop is not None else Event()
        self.limit = limit

    def poll(self) -> dict[str, Any]:
        if self.stop.is_set():
            return {"errors": [], "stopped": True}
        self._record(running=True, success=False, error=None)
        errors: list[str] = []
        result: dict[str, Any] = {}
        try:
            scheduled = self.schedules.run_once(
                tenant_id=self.scope.tenant_id,
                store_ids=self.scope.store_ids,
                workflow_ids=self.scope.workflow_ids,
                limit=self.limit,
            )
            if isinstance(scheduled, dict) and scheduled.get("errors"):
                errors.append("schedule_error")
            if not self.stop.is_set():
                admitted = self._messages()
                if admitted.errors:
                    errors.append("message_error")
            if not self.stop.is_set():
                result = self._drive()
                errors.extend(result.get("errors", []))
            if not self.stop.is_set():
                settled = self._messages()
                if settled.errors:
                    errors.append("message_error")
        except Exception as exc:  # noqa: BLE001 — private exception text stays private
            errors.append(type(exc).__name__)
        self._record(
            running=not self.stop.is_set(),
            success=not errors and not self.stop.is_set(),
            error=errors[0] if errors else None,
        )
        return {**result, "errors": errors}
