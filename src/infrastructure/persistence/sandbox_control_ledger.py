"""샌드박스 제어 서비스의 **내구 원장** (PLAN_65 Phase 3).

## 🔴 프로세스 안의 원장은 인스턴스가 둘이면 둘이 된다

Phase 2 가 만든 `InMemorySandboxControlLedger` 는 단일 프로세스용이다. 인스턴스가 둘이면
원장도 둘이고, 재시도가 다른 인스턴스에 닿는 순간 멱등성이 사라져 **같은 요청이 두 번
실행된다.** 그 상태는 화면에서 정상과 구별되지 않는다.

## 🔒 선점은 한 문장으로 한다

`created` 를 `executing` 으로 옮기는 일은 `UPDATE ... WHERE phase = 'created' RETURNING`
한 문장이다. 읽고 나서 쓰는 형태로 나누면 동시에 도착한 재시도 둘이 모두 `created` 를 보고
**둘 다 선점**한다. 조건부 UPDATE 는 그 경합을 데이터베이스가 판정하게 한다.

## 🔒 RLS 와 명시 조건을 **둘 다** 건다

정책은 `sandbox.tenant_id` GUC 에 걸려 있고(마이그레이션 0107), 이 모듈은 트랜잭션마다
그 값을 설정한다. 그런데 질의문에도 `tenant_id = %(tenant)s` 를 그대로 적는다. 한쪽이
무력화되는 경로(권한 상승, 정책 삭제, 다른 역할로의 접속)가 생겼을 때 남은 한쪽이
여전히 테넌트를 가른다.

⚠️ **GUC 는 트랜잭션 로컬이다.** `set_config(..., true)` 이므로 트랜잭션 밖에서 설정하면
   질의까지 살아남지 못한다. 그래서 모든 연산이 `with self.connect() as conn,
   conn.transaction():` 로 열고 그 **첫 문장**에서 범위를 건다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from psycopg import Connection
from psycopg.types.json import Json

from src.domain.interfaces.ports import SandboxLimits
from src.infrastructure.sandbox.control_ledger import (
    ExecutionClaim,
    ExecutionOutcome,
    WorkspaceRecord,
    _require,
)
from src.infrastructure.sandbox.refs import OPAQUE_ID

ConnFactory = Callable[[], Connection]

_COLUMNS = (
    "tenant_id, run_id, request_id, request_digest, workspace_id, phase, limits, "
    "exit_code, stdout_ref, stderr_ref, artifact_refs, teardown_ref"
)

_SELECT = f"SELECT {_COLUMNS} FROM sandbox_control_requests "
_WHERE = "WHERE tenant_id = %(tenant)s AND request_id = %(request)s"


def _record(row: Any) -> WorkspaceRecord | None:
    if row is None:
        return None
    (
        tenant_id,
        run_id,
        request_id,
        request_digest,
        workspace_id,
        phase,
        limits,
        exit_code,
        stdout_ref,
        stderr_ref,
        artifact_refs,
        teardown_ref,
    ) = row
    return WorkspaceRecord(
        tenant_id=tenant_id,
        run_id=run_id,
        request_id=request_id,
        request_digest=request_digest,
        workspace_id=workspace_id,
        phase=phase,
        limits=SandboxLimits(**limits),
        exit_code=exit_code,
        stdout_ref=stdout_ref,
        stderr_ref=stderr_ref,
        artifact_refs=tuple(artifact_refs or ()),
        teardown_ref=teardown_ref,
    )


def _limits_payload(record: WorkspaceRecord) -> dict[str, int]:
    """🔒 한도 없는 요청은 저장할 수 없다.

    🔴 여기서 기본값을 채우면 운영자가 건 상한보다 넓은 값이 조용히 들어간다. 자원 상한은
       blast radius 이므로 그 방향의 오차가 나쁘다.
    """
    if record.limits is None:
        raise ValueError("sandbox_limits_required")
    return {
        "cpu_millis": record.limits.cpu_millis,
        "memory_mb": record.limits.memory_mb,
        "max_processes": record.limits.max_processes,
        "timeout_ms": record.limits.timeout_ms,
        "max_output_bytes": record.limits.max_output_bytes,
        "max_artifact_bytes": record.limits.max_artifact_bytes,
    }


def _scoped(conn: Connection, tenant_id: str) -> None:
    """RLS 가 읽는 GUC 를 이 트랜잭션에만 건다."""
    if not OPAQUE_ID.fullmatch(tenant_id):
        raise ValueError("sandbox_tenant_id_invalid")
    conn.execute("SELECT set_config('sandbox.tenant_id', %s, true)", (tenant_id,))


@dataclass(frozen=True)
class PostgresSandboxControlLedger:
    """제어 평면 전용 역할로 접속하는 요청 원장.

    🔒 연결 팩토리만 받는다. 팩토리가 주는 것을 변수에 담지 않는 이유는 풀 팩토리가
       연결이 아니라 컨텍스트 매니저를 주기 때문이다(`test_connection_factory_contract.py`).
    """

    connect: ConnFactory

    def read(self, *, tenant_id: str, request_id: str) -> WorkspaceRecord | None:
        with self.connect() as conn, conn.transaction():
            _scoped(conn, tenant_id)
            row = conn.execute(
                _SELECT + _WHERE, {"tenant": tenant_id, "request": request_id}
            ).fetchone()
        return _record(row)

    def open(self, record: WorkspaceRecord) -> WorkspaceRecord:
        """없으면 넣고, 있으면 **있는 것**을 돌려준다.

        🔴 `ON CONFLICT DO NOTHING` 은 충돌 시 아무 행도 돌려주지 않는다. 그때 이미 있는
           행을 다시 읽지 않으면 재시도가 `None` 을 받고, 호출자는 생성이 실패했다고 읽는다.
        """
        with self.connect() as conn, conn.transaction():
            _scoped(conn, record.tenant_id)
            inserted = conn.execute(
                "INSERT INTO sandbox_control_requests "
                "(tenant_id, run_id, request_id, request_digest, workspace_id, phase, limits) "
                "VALUES (%(tenant)s, %(run)s, %(request)s, %(digest)s, %(workspace)s, "
                "'created', %(limits)s) "
                "ON CONFLICT (tenant_id, request_id) DO NOTHING "
                f"RETURNING {_COLUMNS}",
                {
                    "tenant": record.tenant_id,
                    "run": record.run_id,
                    "request": record.request_id,
                    "digest": record.request_digest,
                    "workspace": record.workspace_id,
                    "limits": Json(_limits_payload(record)),
                },
            ).fetchone()
            if inserted is None:
                inserted = conn.execute(
                    _SELECT + _WHERE,
                    {"tenant": record.tenant_id, "request": record.request_id},
                ).fetchone()
        existing = _record(inserted)
        if existing is None:  # pragma: no cover - 삽입도 조회도 실패하는 경로는 없다
            raise LookupError("sandbox_control_open_failed")
        return existing

    def begin_execution(self, *, tenant_id: str, request_id: str) -> ExecutionClaim | None:
        """조건부 UPDATE 한 문장으로 선점한다."""
        with self.connect() as conn, conn.transaction():
            _scoped(conn, tenant_id)
            claimed = conn.execute(
                "UPDATE sandbox_control_requests SET phase = 'executing' "
                f"{_WHERE} AND phase = 'created' "
                f"RETURNING {_COLUMNS}",
                {"tenant": tenant_id, "request": request_id},
            ).fetchone()
            if claimed is not None:
                return ExecutionClaim(_require(_record(claimed)), claimed=True)
            existing = conn.execute(
                _SELECT + _WHERE, {"tenant": tenant_id, "request": request_id}
            ).fetchone()
        record = _record(existing)
        if record is None:
            return None
        return ExecutionClaim(record, claimed=False)

    def complete_execution(
        self, *, tenant_id: str, request_id: str, outcome: ExecutionOutcome
    ) -> WorkspaceRecord:
        """실행 결과를 적는다.

        🔒 **두 번째 완료는 첫 번째를 덮지 않는다.** 재시도가 결과를 갈아 끼우면 이미 그
           값을 읽어 간 호출자와 원장이 어긋난다. 조건을 `phase = 'executing'` 으로 좁혀
           두 번째 호출이 아무 행도 건드리지 못하게 한다.
        """
        with self.connect() as conn, conn.transaction():
            _scoped(conn, tenant_id)
            updated = conn.execute(
                "UPDATE sandbox_control_requests SET phase = 'executed', "
                "exit_code = %(exit_code)s, stdout_ref = %(stdout)s, stderr_ref = %(stderr)s, "
                "artifact_refs = %(artifacts)s "
                f"{_WHERE} AND phase = 'executing' "
                f"RETURNING {_COLUMNS}",
                {
                    "tenant": tenant_id,
                    "request": request_id,
                    "exit_code": outcome.exit_code,
                    "stdout": outcome.stdout_ref,
                    "stderr": outcome.stderr_ref,
                    "artifacts": Json(list(outcome.artifact_refs)),
                },
            ).fetchone()
            if updated is None:
                updated = conn.execute(
                    _SELECT + _WHERE, {"tenant": tenant_id, "request": request_id}
                ).fetchone()
        return _require(_record(updated))

    def tear_down(self, *, tenant_id: str, request_id: str, teardown_ref: str) -> WorkspaceRecord:
        """철거를 적는다. 두 번째 철거는 **첫 참조를 유지**한다."""
        with self.connect() as conn, conn.transaction():
            _scoped(conn, tenant_id)
            updated = conn.execute(
                "UPDATE sandbox_control_requests "
                "SET phase = 'torn_down', teardown_ref = %(teardown)s "
                f"{_WHERE} AND teardown_ref IS NULL "
                f"RETURNING {_COLUMNS}",
                {"tenant": tenant_id, "request": request_id, "teardown": teardown_ref},
            ).fetchone()
            if updated is None:
                updated = conn.execute(
                    _SELECT + _WHERE, {"tenant": tenant_id, "request": request_id}
                ).fetchone()
        return _require(_record(updated))
