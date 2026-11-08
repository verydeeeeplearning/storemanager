"""TenantScope 아래의 영속 operation 원장. 업무 입력·JWT·서명 키는 저장하지 않습니다."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agent_execution.authority import ExecutionOperation, FrozenExecution
from src.infrastructure.agent_execution.ledger import operation_parse, operation_wire


class PostgresExecutionLedger:
    def __init__(self, connect: Callable[[], Any], scope: Any):
        self._connect, self._scope = connect, scope

    def _one(self, sql: str, params: tuple[Any, ...], *, required: bool = True) -> Any:
        with self._connect() as conn, conn.transaction():
            self._scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
        if row is None and required:
            raise PermissionDenied("execution receipt unavailable")
        return row

    def admit(self, source: FrozenExecution, key: str) -> FrozenExecution:
        if source.tenant_id != self._scope.tenant_id:
            raise PermissionDenied("execution tenant differs from the database scope")
        digest = hashlib.sha256(f"{source.tenant_id}:{source.actor_id}:{key}".encode()).hexdigest()
        self._one(
            "INSERT INTO agent_remote_executions(tenant_id,run_id,request_key,source,"
            "graph_run_id,job_id) VALUES (%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT DO NOTHING RETURNING run_id",
            (
                source.tenant_id,
                source.run_id,
                digest,
                Jsonb(source.wire()),
                None if source.context_run_id else source.run_id,
                source.run_id if source.context_run_id else None,
            ),
            required=False,
        )
        row = self._one(
            "SELECT source FROM agent_remote_executions e WHERE tenant_id=%s AND run_id=%s "
            "AND NOT EXISTS (SELECT 1 FROM agent_remote_executions other "
            "WHERE other.tenant_id=e.tenant_id AND other.request_key=%s "
            "AND other.run_id<>e.run_id)",
            (source.tenant_id, source.run_id, digest),
        )
        found = FrozenExecution.parse(row["source"])
        if found != source:
            raise InvalidValue("execution idempotency key conflicts with its source")
        return found

    def record(self, run_id: str) -> FrozenExecution:
        row = self._one(
            "SELECT source FROM agent_remote_executions WHERE tenant_id=%s AND run_id=%s",
            (self._scope.tenant_id, run_id),
        )
        return FrozenExecution.parse(row["source"])

    def stopped(self, run_id: str) -> bool:
        row = self._one(
            "SELECT stopped FROM agent_remote_executions WHERE tenant_id=%s AND run_id=%s",
            (self._scope.tenant_id, run_id),
        )
        return bool(row["stopped"])

    def stop(self, run_id: str) -> None:
        self._one(
            "UPDATE agent_remote_executions SET stopped=true WHERE tenant_id=%s AND run_id=%s "
            "RETURNING run_id",
            (self._scope.tenant_id, run_id),
        )

    def ensure_operation(self, op: ExecutionOperation) -> ExecutionOperation:
        self._one(
            "INSERT INTO agent_remote_operations(tenant_id,operation_id,run_id,value) VALUES "
            "(%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING operation_id",
            (
                self._scope.tenant_id,
                op.operation_id,
                op.run_id,
                Jsonb(json.loads(operation_wire(op))),
            ),
            required=False,
        )
        found = self.operation(op.operation_id)
        if (found.run_id, found.run_version, found.action, found.payload_hash) != (
            op.run_id,
            op.run_version,
            op.action,
            op.payload_hash,
        ):
            raise InvalidValue("execution operation input changed")
        return found

    def operation(self, op_id: str) -> ExecutionOperation:
        row = self._one(
            "SELECT value,sending,consumed,native_run_id FROM agent_remote_operations WHERE "
            "tenant_id=%s AND operation_id=%s",
            (self._scope.tenant_id, op_id),
        )
        return replace(
            operation_parse(json.dumps(row["value"])),
            sending=row["sending"],
            consumed=row["consumed"],
            native_run_id=str(row["native_run_id"]) if row["native_run_id"] else None,
        )

    def operations(self, run_id: str) -> list[ExecutionOperation]:
        with self._connect() as conn, conn.transaction():
            self._scope.apply(conn)
            ids = conn.execute(
                "SELECT operation_id FROM agent_remote_operations WHERE tenant_id=%s AND "
                "run_id=%s ORDER BY created_at,operation_id",
                (self._scope.tenant_id, run_id),
            ).fetchall()
        return [self.operation(str(row[0])) for row in ids]

    def begin_send(self, op_id: str) -> bool:
        return (
            self._one(
                "UPDATE agent_remote_operations SET sending=true WHERE tenant_id=%s AND "
                "operation_id=%s AND sending=false RETURNING operation_id",
                (self._scope.tenant_id, op_id),
                required=False,
            )
            is not None
        )

    def consume(self, op_id: str, native_run_id: str | None) -> bool:
        return (
            self._one(
                "UPDATE agent_remote_operations SET "
                "consumed=true,native_run_id=COALESCE(%s::uuid,native_run_id) WHERE "
                "tenant_id=%s AND operation_id=%s AND consumed=false RETURNING operation_id",
                (native_run_id, self._scope.tenant_id, op_id),
                required=False,
            )
            is not None
        )

    def observe(self, op_id: str, native_run_id: str) -> None:
        self._one(
            "UPDATE agent_remote_operations SET native_run_id=%s WHERE tenant_id=%s AND "
            "operation_id=%s AND (native_run_id IS NULL OR native_run_id=%s) RETURNING "
            "operation_id",
            (native_run_id, self._scope.tenant_id, op_id, native_run_id),
        )

    def advance(self, source: FrozenExecution) -> None:
        previous = self.record(source.run_id)
        if (
            replace(previous, run_version=source.run_version) != source
            or source.run_version < previous.run_version
        ):
            raise PermissionDenied("resume cannot change the frozen source")
        self._one(
            "UPDATE agent_remote_executions SET source=%s WHERE tenant_id=%s AND run_id=%s AND "
            "source->>'run_version'=%s RETURNING run_id",
            (Jsonb(source.wire()), self._scope.tenant_id, source.run_id, str(previous.run_version)),
        )
