"""Store OS 접수·대사·중지·재개. 실행 큐·checkpoint·SSE 복구는 Native SDK 소유입니다."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from typing import Any

from src.domain.errors import PermissionDenied
from src.infrastructure.agent_execution.authority import (
    ExecutionAuthority,
    FrozenExecution,
    payload_digest,
)


class ExecutionService:
    def __init__(
        self,
        authority: ExecutionAuthority,
        source: Any,
        client_for: Callable[[FrozenExecution, str | None, str | None], Any],
        *,
        replay: Any = None,
        completion_for: Callable[[Any, str], dict[str, Any] | None] | None = None,
        prepare_dispatch: Callable[[Any, str], None] | None = None,
    ):
        self.authority, self.source, self.client_for = authority, source, client_for
        self.ledger = authority.ledger
        self.replay = replay
        self._completion = completion_for
        self._prepare_dispatch = prepare_dispatch

    def completed(self, identity: Any, run_id: str) -> dict[str, Any] | None:
        return self._completion(identity, run_id) if self._completion is not None else None

    def prepare_dispatch(self, identity: Any, run_id: str) -> None:
        if self._prepare_dispatch is not None:
            self._prepare_dispatch(identity, run_id)

    @staticmethod
    def _owned(identity: Any, record: FrozenExecution) -> None:
        if (identity.tenant_id, identity.actor_id) != (record.tenant_id, record.actor_id):
            raise PermissionDenied("execution not found")

    def record(self, identity: Any, run_id: str) -> FrozenExecution:
        record = self.ledger.record(run_id)
        self._owned(identity, record)
        self.authority.check(record, executing=False)
        return record

    def _latest(self, run_id: str) -> Any:
        rows = [row for row in self.ledger.operations(run_id) if row.action in {"start", "resume"}]
        return max(
            rows, key=lambda op: (op.run_version, op.action == "resume", op.issued_at), default=None
        )

    def read_client(self, record: FrozenExecution, bearer: str | None) -> Any:
        if bearer is not None:
            return self.client_for(record, None, bearer)
        ticket = self.authority.issue(record, "read", None)
        return self.client_for(record, ticket.token, None)

    def _deliver(
        self,
        record: FrozenExecution,
        action: str,
        payload: Any,
        bearer: str | None,
        *,
        receipt: str = "",
    ) -> dict[str, Any]:
        payload = {
            **payload,
            "context": {"store_id": record.store_id},
            "config": {"recursion_limit": 150},
        }
        op = self.authority.issue(record, action, payload, receipt=receipt)
        if self.ledger.begin_send(op.operation_id):
            client = self.client_for(record, op.token, None)
            try:
                result = client.runs.create(
                    record.thread_id,
                    record.graph,
                    **payload,
                    stream_mode=["updates", "values"],
                    stream_resumable=True,
                    multitask_strategy="reject",
                )
                self.ledger.observe(op.operation_id, str(result["run_id"]))
            except Exception:  # noqa: BLE001 — receipt stays uncertain; never create again.
                return {"run_id": record.run_id, "delivery": "unconfirmed"}
        return self.view_owned(record, bearer)

    def start(
        self, identity: Any, source_run_id: str, key: str, bearer: str | None
    ) -> dict[str, Any]:
        completed = self.completed(identity, source_run_id)
        if completed is not None:
            return completed
        record = self.source.freeze(identity, source_run_id)
        self._owned(identity, record)
        self.authority.check(record, executing=False)
        record = self.ledger.admit(record, key)
        self.authority.check(record)
        payload = self.source.payload(record)
        if payload_digest(payload) != record.input_sha256:
            raise PermissionDenied("canonical execution input changed")
        op = self.authority.issue(record, "thread", None)
        if self.ledger.begin_send(op.operation_id):
            try:
                self.client_for(record, op.token, None).threads.create(thread_id=record.thread_id)
            except Exception:  # noqa: BLE001 — reconcile visibility below, not another create.
                pass
        try:
            self.read_client(record, bearer).threads.get(record.thread_id)
        except Exception:  # noqa: BLE001
            return {"run_id": record.run_id, "delivery": "unconfirmed"}
        return self._deliver(record, "start", {"input": payload, "command": None}, bearer)

    def view_owned(self, record: FrozenExecution, bearer: str | None) -> dict[str, Any]:
        self.authority.check(record, executing=False)
        op = self._latest(record.run_id)
        result: dict[str, Any] = {
            "run_id": record.run_id,
            "delivery": "unconfirmed",
            "thread_id": record.thread_id,
            "stopped": self.ledger.stopped(record.run_id),
        }
        if op is None or op.native_run_id is None:
            if op is None:
                return result
            client = self.read_client(record, bearer)
            try:
                matched = [
                    row
                    for row in client.runs.list(record.thread_id)
                    if row.get("metadata", {}).get("execution_operation_ref") == op.operation_id
                ]
            except Exception:  # noqa: BLE001
                return result
            if len(matched) != 1:
                return result
            self.ledger.observe(op.operation_id, str(matched[0]["run_id"]))
            op = self.ledger.operation(op.operation_id)
        client = self.read_client(record, bearer)
        try:
            native = client.runs.get(record.thread_id, op.native_run_id)
            state = client.threads.get_state(record.thread_id)
        except Exception:  # noqa: BLE001 — an invisible/missing native run is not completion.
            return result
        self.authority.check(record, executing=False)
        result.update(
            {
                "delivery": "submitted",
                "native_run_id": op.native_run_id,
                "native_status": native["status"],
                "next": state.get("next", []),
                "tasks": state.get("tasks", []),
                "messages": state.get("values", {}).get("messages", []),
                "structured_response": state.get("values", {}).get("structured_response"),
            }
        )
        return result

    def view(self, identity: Any, run_id: str, bearer: str | None) -> dict[str, Any]:
        completed = self.completed(identity, run_id)
        if completed is not None:
            return completed
        return self.view_owned(self.record(identity, run_id), bearer)

    def stop(self, identity: Any, run_id: str, bearer: str) -> dict[str, Any]:
        record = self.record(identity, run_id)
        self.source.stop(record, identity)
        self.ledger.stop(run_id)
        current = self._latest(run_id)
        if current is not None and current.native_run_id is not None:
            op = self.authority.issue(record, "cancel", None)
            if self.ledger.begin_send(op.operation_id):
                try:
                    self.client_for(record, op.token, None).runs.cancel(
                        record.thread_id, current.native_run_id, wait=False, action="interrupt"
                    )
                except Exception:  # noqa: BLE001 — next-call guard is already closed.
                    pass
        return {"run_id": run_id, "stop_requested": True, "effects_rolled_back": False}

    def resume(self, identity: Any, run_id: str, approval_id: str, bearer: str) -> dict[str, Any]:
        record = self.record(identity, run_id)
        native = self.client_for(record, None, bearer).threads.get_state(record.thread_id)
        # Only the canonical approval owner can produce this command, never request JSON.
        current, command = self.source.resume(record, approval_id, native)
        interrupts = {
            item["id"] for task in native.get("tasks", []) for item in task.get("interrupts", [])
        }
        if (
            not isinstance(command, dict)
            or set(command) != {"resume"}
            or not isinstance(command["resume"], dict)
            or not command["resume"]
            or set(command["resume"]) - interrupts
        ):
            raise PermissionDenied("approval command differs from its pending interrupts")
        self._owned(identity, current)
        self.ledger.advance(current)
        return self._deliver(
            current, "resume", {"input": None, "command": command}, bearer, receipt=approval_id
        )

    def stream(
        self, identity: Any, run_id: str, bearer: str, last_event_id: str | None = None
    ) -> Iterator[bytes]:
        record = self.record(identity, run_id)
        if last_event_id is not None and (
            len(last_event_id) > 512 or any(c in last_event_id for c in "\r\n")
        ):
            raise ValueError("invalid stream cursor")
        op = self._latest(run_id)
        if op is None or op.native_run_id is None:
            raise PermissionDenied("native execution is not confirmed")
        client = self.client_for(record, None, bearer)

        def events() -> Iterator[bytes]:
            for part in client.runs.join_stream(
                record.thread_id,
                op.native_run_id,
                last_event_id=last_event_id or "0-0",
                cancel_on_disconnect=False,
            ):
                self.authority.check(record, executing=False)
                event = part.event
                if not re.fullmatch(r"[a-zA-Z0-9_.:|/-]{1,200}", event):
                    raise ValueError("invalid native event")
                event_id = getattr(part, "id", None)
                if event_id and (len(event_id) > 512 or any(c in event_id for c in "\r\n")):
                    raise ValueError("invalid native event id")
                prefix = f"id: {event_id}\n" if event_id else ""
                yield (
                    prefix
                    + f"event: {event}\ndata: "
                    + json.dumps(part.data, ensure_ascii=False)
                    + "\n\n"
                ).encode()

        return events()
