"""SQLite는 합성 평가 전용입니다. 운영 원장은 Postgres 어댑터를 사용합니다."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agent_execution.authority import ExecutionOperation, FrozenExecution


def operation_wire(op: ExecutionOperation) -> str:
    value = asdict(op)
    value.pop("token")
    value["issued_at"], value["expires_at"] = op.issued_at.isoformat(), op.expires_at.isoformat()
    return json.dumps(value)


def operation_parse(raw: str) -> ExecutionOperation:
    value = json.loads(raw)
    for name in ("issued_at", "expires_at"):
        value[name] = datetime.fromisoformat(value[name])
    return ExecutionOperation(**value)


class SqliteExecutionLedger:
    def __init__(self, path: Path, *, evaluation_only: bool):
        if evaluation_only is not True:
            raise ValueError("SQLite execution ledger is evaluation-only")
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS executions (
                    run_id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL,
                    source TEXT NOT NULL, stopped INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS operations (
                    operation_id TEXT PRIMARY KEY, run_id TEXT NOT NULL,
                    value TEXT NOT NULL, sending INTEGER NOT NULL DEFAULT 0,
                    consumed INTEGER NOT NULL DEFAULT 0, native_run_id TEXT);
            """)

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=5)

    def admit(self, source: FrozenExecution, key: str) -> FrozenExecution:
        digest = hashlib.sha256(f"{source.tenant_id}:{source.actor_id}:{key}".encode()).hexdigest()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT source FROM executions WHERE run_id=? OR request_key=?",
                (source.run_id, digest),
            ).fetchall()
            if existing:
                found = FrozenExecution.parse(json.loads(existing[0][0]))
                if any(FrozenExecution.parse(json.loads(row[0])) != source for row in existing):
                    raise InvalidValue("execution idempotency key conflicts with its source")
                return found
            db.execute(
                "INSERT INTO executions(run_id,request_key,source) VALUES (?,?,?)",
                (source.run_id, digest, json.dumps(source.wire())),
            )
        return source

    def record(self, run_id: str) -> FrozenExecution:
        with self.connect() as db:
            row = db.execute("SELECT source FROM executions WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise PermissionDenied("execution not found")
        return FrozenExecution.parse(json.loads(row[0]))

    def stopped(self, run_id: str) -> bool:
        with self.connect() as db:
            row = db.execute("SELECT stopped FROM executions WHERE run_id=?", (run_id,)).fetchone()
        return row is None or bool(row[0])

    def stop(self, run_id: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE executions SET stopped=1 WHERE run_id=?", (run_id,))

    def ensure_operation(self, op: ExecutionOperation) -> ExecutionOperation:
        with self.connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO operations(operation_id,run_id,value) VALUES (?,?,?)",
                (op.operation_id, op.run_id, operation_wire(op)),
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
        with self.connect() as db:
            row = db.execute(
                "SELECT value,sending,consumed,native_run_id FROM operations WHERE operation_id=?",
                (op_id,),
            ).fetchone()
        if row is None:
            raise PermissionDenied("operation not found")
        from dataclasses import replace

        return replace(
            operation_parse(row[0]),
            sending=bool(row[1]),
            consumed=bool(row[2]),
            native_run_id=row[3],
        )

    def begin_send(self, op_id: str) -> bool:
        return self._claim("sending", op_id)

    def operations(self, run_id: str) -> list[ExecutionOperation]:
        with self.connect() as db:
            ids = db.execute(
                "SELECT operation_id FROM operations WHERE run_id=? ORDER BY rowid", (run_id,)
            ).fetchall()
        return [self.operation(row[0]) for row in ids]

    def advance(self, source: FrozenExecution) -> None:
        previous = self.record(source.run_id)
        if (
            replace(previous, run_version=source.run_version) != source
            or source.run_version < previous.run_version
        ):
            raise PermissionDenied("resume cannot change the frozen source")
        with self.connect() as db:
            changed = db.execute(
                "UPDATE executions SET source=? WHERE run_id=? "
                "AND json_extract(source,'$.run_version')=?",
                (json.dumps(source.wire()), source.run_id, previous.run_version),
            ).rowcount
        if changed != 1:
            raise PermissionDenied("resume source changed concurrently")

    def consume(self, op_id: str, native_run_id: str | None) -> bool:
        return self._claim("consumed", op_id, native_run_id)

    def observe(self, op_id: str, native_run_id: str) -> None:
        from uuid import UUID

        UUID(native_run_id)
        with self.connect() as db:
            changed = db.execute(
                "UPDATE operations SET native_run_id=? WHERE operation_id=? "
                "AND (native_run_id IS NULL OR native_run_id=?)",
                (native_run_id, op_id, native_run_id),
            ).rowcount
        if changed != 1:
            raise PermissionDenied("native run differs from its accepted operation")

    def _claim(self, field: str, op_id: str, native: str | None = None) -> bool:
        assert field in {"sending", "consumed"}
        with self.connect() as db:
            return (
                db.execute(
                    f"UPDATE operations SET {field}=1,native_run_id=COALESCE(?,native_run_id) "
                    f"WHERE operation_id=? AND {field}=0",
                    (native, op_id),
                ).rowcount
                == 1
            )
