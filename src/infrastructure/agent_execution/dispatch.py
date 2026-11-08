"""서울의 접수·대사·결과 반영. Native Server의 실행 루프를 호출하지 않습니다."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID, uuid5

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agent_execution.authority import FrozenExecution
from src.infrastructure.agent_execution.service import ExecutionService
from src.infrastructure.agent_execution.service_scope import ServiceIdentity


@dataclass(frozen=True)
class AgentWork:
    identity: ProductIdentity | ServiceIdentity
    run_id: str

    def __post_init__(self) -> None:
        for value in (self.run_id, self.identity.tenant_id, self.identity.actor_id):
            UUID(value)
        if not isinstance(self.identity, ServiceIdentity) and self.identity.role not in {
            "owner",
            "hq_admin",
            "store_manager",
        }:
            raise PermissionDenied("canonical acting identity is required")


class WorkQueue(Protocol):
    tenant_id: str

    def pending(self, limit: int) -> Sequence[AgentWork]: ...

    def observed(self, item: AgentWork) -> None: ...


class ResultOwner(Protocol):
    """업무 원장이 동일 키의 동시 반영·재시작을 원자적으로 대사해야 합니다."""

    def receipt(self, record: FrozenExecution, key: str) -> str | None: ...

    def apply(self, record: FrozenExecution, result: Mapping[str, Any], key: str) -> str: ...


class ResultPending(Exception):
    """Native ended, but canonical child work or its projection is still pending."""


@dataclass(frozen=True)
class AgentDispatchWorker:
    queues: Callable[[], Sequence[WorkQueue]]
    services: Callable[[ProductIdentity | ServiceIdentity], ExecutionService] | None
    owners: Callable[[ProductIdentity | ServiceIdentity], ResultOwner] | None
    limit: int = 25
    for_work: Callable[[AgentWork], tuple[ExecutionService, ResultOwner]] | None = None

    def __post_init__(self) -> None:
        if type(self.limit) is not int or not 1 <= self.limit <= 100:
            raise InvalidValue("dispatch pass limit must be between 1 and 100 per tenant")

    def run_once(self) -> dict[str, Any]:
        outcomes, errors = [], []
        for queue in self.queues():
            try:
                work = queue.pending(self.limit)
                if len(work) > self.limit:
                    raise InvalidValue("queue exceeded its bounded pass")
                for item in work:
                    try:
                        if item.identity.tenant_id != queue.tenant_id:
                            raise PermissionDenied("candidate differs from its tenant queue")
                        outcomes.append(self.step(item))
                    except Exception as exc:  # noqa: BLE001 -- independent work continues
                        errors.append({"run_id": item.run_id, "reason": type(exc).__name__})
                    finally:
                        if item.identity.tenant_id == queue.tenant_id:
                            queue.observed(item)
            except Exception as exc:  # noqa: BLE001 -- isolate the tenant source
                errors.append({"tenant_id": queue.tenant_id, "reason": type(exc).__name__})
        return {"outcomes": outcomes, "errors": errors}

    def step(self, item: AgentWork) -> dict[str, Any]:
        if self.for_work is not None:
            service, owner = self.for_work(item)
        else:
            if self.services is None or self.owners is None:
                raise InvalidValue("dispatch requires canonical bindings for each work item")
            service, owner = self.services(item.identity), self.owners(item.identity)
        if service is None or owner is None:
            raise InvalidValue("execution and canonical result owner must be bound")
        completed = service.completed(item.identity, item.run_id)
        if completed is not None:
            return {
                "run_id": item.run_id,
                "native_run_id": completed.get("native_run_id"),
                "state": "applied",
                "receipt_ref": completed["result_ref"],
            }
        service.prepare_dispatch(item.identity, item.run_id)
        try:
            service.record(item.identity, item.run_id)
        except PermissionDenied:
            value = service.start(item.identity, item.run_id, "agent-dispatch:" + item.run_id, None)
        else:
            op = service._latest(item.run_id)
            record = service.record(item.identity, item.run_id)
            current = service.authority.check(record, executing=False)
            if current.run_version != record.run_version:
                raise PermissionDenied("dispatch source version changed")
            if op is None and (current.stopped or service.ledger.stopped(item.run_id)):
                key = str(uuid5(UUID(record.run_id), f"result:{record.run_version}:unstarted-stop"))
                value = {
                    "run_id": record.run_id,
                    "thread_id": record.thread_id,
                    "native_status": "not_started",
                    "stopped": True,
                }
                return self._apply(
                    record, owner, value, key, {"run_id": item.run_id, "native_run_id": None}
                )
            if op is None or op.action == "start" and not op.sending:
                value = service.start(
                    item.identity, item.run_id, "agent-dispatch:" + item.run_id, None
                )
            else:
                value = service.view(item.identity, item.run_id, None)
        if value.get("delivery") == "unconfirmed":
            value = service.view(item.identity, item.run_id, None)
        outcome = {"run_id": item.run_id, "native_run_id": value.get("native_run_id")}
        if value.get("delivery") != "submitted":
            return {**outcome, "state": "unconfirmed"}
        record = service.record(item.identity, item.run_id)
        current = service.authority.check(record, executing=False)
        op = service._latest(item.run_id)
        if (
            value.get("thread_id") != record.thread_id
            or op is None
            or op.native_run_id != value.get("native_run_id")
            or not op.consumed
            or op.run_version != record.run_version
            or current.run_version != record.run_version
        ):
            raise PermissionDenied("native result differs from its consumed current operation")
        status = value.get("native_status")
        stopped = bool(current.stopped or value.get("stopped"))
        interrupts = any(task.get("interrupts") for task in value.get("tasks", []))
        if interrupts and not stopped and status in {"success", "interrupted"}:
            return {**outcome, "state": "waiting_approval"}
        if status in {"pending", "running"} or (
            status == "success" and value.get("next") and not stopped
        ):
            return {**outcome, "state": "pending"}
        if status == "interrupted" and not stopped:
            return {**outcome, "state": "unconfirmed"}
        if status not in {"success", "error", "timeout", "interrupted"}:
            return {**outcome, "state": "unconfirmed"}
        key = str(uuid5(UUID(record.run_id), f"result:{record.run_version}:{op.native_run_id}"))
        return self._apply(record, owner, {**value, "stopped": stopped}, key, outcome)

    @staticmethod
    def _apply(
        record: FrozenExecution,
        owner: ResultOwner,
        value: Mapping[str, Any],
        key: str,
        outcome: Mapping[str, Any],
    ) -> dict[str, Any]:
        # Existing business receipt/transaction owns exactly-once publication. A lost
        # application acknowledgement reuses this key; it never restarts the model.
        receipt = owner.receipt(record, key)
        if receipt is None:
            try:
                receipt = owner.apply(record, value, key)
            except ResultPending:
                return {**outcome, "state": "pending"}
        if not isinstance(receipt, str) or len(receipt) > 351:
            raise InvalidValue("result owner did not confirm a durable receipt")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,49}:[^\s]{1,300}", receipt):
            try:
                UUID(receipt)
            except ValueError:
                raise InvalidValue("result owner must return an opaque receipt reference") from None
        return {**outcome, "state": "applied", "receipt_ref": receipt}
