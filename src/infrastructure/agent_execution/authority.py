"""Replay 서명 계약을 재사용하는 operation별 실행 권한. 모델 판단을 구현하지 않습니다."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.evaluation.replay_auth import (
    ReplayGrant,
    decode_grant,
    encode_grant,
    sign_grant,
    verify_grant,
)


def payload_digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


@dataclass(frozen=True)
class FrozenExecution:
    run_id: str
    tenant_id: str
    store_id: str
    actor_id: str
    graph: str
    run_version: int
    source_ref: str
    input_expires_at: datetime
    input_sha256: str
    stopped: bool = False
    authority_sha256: str = ""
    context_run_id: str | None = None
    context_run_version: int | None = None

    def __post_init__(self) -> None:
        if self.context_run_id is not None or self.context_run_version is not None:
            if (
                self.graph != "dossier"
                or self.context_run_id is None
                or type(self.context_run_version) is not int
                or self.context_run_version < 0
                or self.context_run_id == self.run_id
            ):
                raise InvalidValue(
                    "a dossier job requires its distinct canonical parent and version"
                )
            UUID(self.context_run_id)
        for name in ("run_id", "tenant_id", "store_id", "actor_id"):
            UUID(getattr(self, name))
        if self.graph not in {"manager", "patrol", "concierge", "dossier", "replay"}:
            raise InvalidValue("unsupported remote graph")
        if type(self.run_version) is not int or self.run_version < 1:
            raise InvalidValue("remote run needs its frozen version")
        if not self.source_ref or self.input_expires_at.utcoffset() is None:
            raise InvalidValue("remote run needs its private input source and aware deadline")
        if len(self.input_sha256) != 64 or any(
            c not in "0123456789abcdef" for c in self.input_sha256
        ):
            raise InvalidValue("remote input needs its canonical digest")

    @property
    def thread_id(self) -> str:
        return str(uuid5(NAMESPACE_URL, "storeos:agent-thread:" + self.run_id))

    def wire(self) -> dict[str, Any]:
        return {**self.__dict__, "input_expires_at": self.input_expires_at.isoformat()}

    @classmethod
    def parse(cls, value: dict[str, Any]) -> FrozenExecution:
        return cls(
            **{**value, "input_expires_at": datetime.fromisoformat(value["input_expires_at"])}
        )


@dataclass(frozen=True)
class ExecutionOperation:
    operation_id: str
    run_id: str
    run_version: int
    action: str
    payload_hash: str
    issued_at: datetime
    expires_at: datetime
    sending: bool = False
    consumed: bool = False
    native_run_id: str | None = None
    token: str = ""


class ExecutionAuthority:
    def __init__(
        self,
        *,
        key: bytes,
        ledger: Any,
        current: Callable[[FrozenExecution], FrozenExecution],
        clock: Callable[[], datetime],
    ):
        if len(key) < 32:
            raise InvalidValue("execution signing key must be at least 32 bytes")
        self._key, self.ledger, self._current, self.clock = key, ledger, current, clock

    def check(self, record: FrozenExecution, *, executing: bool = True) -> FrozenExecution:
        current = self._current(record)
        expected = {**record.__dict__, "stopped": False}
        if not executing:
            expected["run_version"] = current.run_version
        if (
            expected != {**current.__dict__, "stopped": False}
            or self.clock() >= current.input_expires_at
            or executing
            and (current.stopped or self.ledger.stopped(record.run_id))
        ):
            raise PermissionDenied("execution source is expired, stopped or changed")
        return current

    def check_operation(self, ref: str) -> FrozenExecution:
        op = self.ledger.operation(ref)
        record = self.ledger.record(op.run_id)
        self.check(record, executing=op.action not in {"cancel", "read"})
        if op.run_version != record.run_version or (
            not op.consumed and self.clock() >= op.expires_at
        ):
            raise PermissionDenied("execution operation is not current")
        return record

    def _grant(self, op: ExecutionOperation, record: FrozenExecution) -> ReplayGrant:
        # The signed source reference covers every server-owned operation field.
        source = payload_digest(
            {
                "run_id": record.run_id,
                "thread_id": record.thread_id,
                "graph": record.graph,
                "version": op.run_version,
                "action": op.action,
                "payload_hash": op.payload_hash,
                "source_ref": record.source_ref,
                "input_sha256": record.input_sha256,
            }
        )
        return sign_grant(
            self._key,
            ReplayGrant(
                grant_id=op.operation_id,
                source_run_id=source,
                tenant_id=record.tenant_id,
                store_id=record.store_id,
                actor_id=record.actor_id,
                issued_at=op.issued_at,
                expires_at=op.expires_at,
            ),
        )

    def issue(
        self, record: FrozenExecution, action: str, payload: Any, *, receipt: str = ""
    ) -> ExecutionOperation:
        self.check(record, executing=action not in {"cancel", "read"})
        if action not in {"thread", "start", "resume", "cancel", "read"}:
            raise PermissionDenied("unsupported execution operation")
        if action == "read" and payload is not None:
            raise PermissionDenied("read operation cannot carry an execution payload")
        now = self.clock()
        if action == "read":
            receipt = str(int(now.timestamp()) // 300)
        op_id = str(uuid5(UUID(record.run_id), f"{record.run_version}:{action}:{receipt}"))
        op = self.ledger.ensure_operation(
            ExecutionOperation(
                op_id,
                record.run_id,
                record.run_version,
                action,
                payload_digest(payload),
                now,
                min(now + timedelta(minutes=5), record.input_expires_at),
            )
        )
        return replace(op, token=encode_grant(self._grant(op, record)))

    def verify(self, token: str) -> tuple[ExecutionOperation, FrozenExecution]:
        grant = verify_grant(self._key, decode_grant(token), self.clock())
        op = self.ledger.operation(grant.grant_id)
        record = self.ledger.record(op.run_id)
        self.check(record, executing=op.action not in {"cancel", "read"})
        if grant != self._grant(op, record) or op.run_version != record.run_version:
            raise PermissionDenied("execution ticket differs from its frozen operation")
        return op, record

    def consume(
        self,
        token: str,
        *,
        action: str,
        thread_id: str,
        graph: str,
        payload_hash: str,
        native_run_id: str | None = None,
    ) -> ExecutionOperation:
        op, record = self.verify(token)
        if op.action == "read":
            raise PermissionDenied("read operation cannot be consumed for a mutation")
        if (action, thread_id, graph, payload_hash) != (
            op.action,
            record.thread_id,
            record.graph,
            op.payload_hash,
        ):
            raise PermissionDenied("execution operation or input differs from its ticket")
        if not self.ledger.consume(op.operation_id, native_run_id):
            raise PermissionDenied("execution operation already consumed")
        return self.ledger.operation(op.operation_id)
