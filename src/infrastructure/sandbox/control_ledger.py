"""샌드박스 제어 서비스의 원장 계약 (PLAN_65 Phase 2·3).

## 🔴 왜 HTTP 앱에서 떼어 냈는가

원장은 제어 서비스의 정본이지만 **HTTP 와 아무 관계가 없다.** 계약이 앱 모듈 안에 있으면
원장을 쓰는 모든 쪽이 FastAPI 를 함께 들여온다. 실행기, 배치 작업, 마이그레이션 도구처럼
HTTP 표면이 필요 없는 쪽까지 웹 프레임워크를 지고 가고, 내구 원장(Postgres)이 앱을
import 하면 그 순간 순환이 생긴다.

🔒 그래서 여기에는 **상태와 규칙만** 둔다. 라우팅·인증·응답 조립은
`src/infrastructure/api/sandbox_control.py` 가 소유하고, 그 모듈이 이 이름들을 다시
내보내므로 기존 호출자는 그대로 쓴다.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from src.domain.interfaces.ports import SandboxLimits

#: 원장이 인정하는 다섯 상태. 클라이언트가 같은 집합을 알고 있다.
PHASES = ("not_found", "created", "executing", "executed", "torn_down")


@dataclass(frozen=True)
class WorkspaceRecord:
    """원장 한 줄. 되울림 값과 phase 가 여기서 나온다."""

    tenant_id: str
    run_id: str
    request_id: str
    request_digest: str
    workspace_id: str
    phase: str
    #: 🔒 생성 시점의 자원 상한. 실행기가 타임아웃을 여기서 읽는다.
    limits: SandboxLimits | None = None
    exit_code: int | None = None
    stdout_ref: str | None = None
    stderr_ref: str | None = None
    artifact_refs: tuple[str, ...] = ()
    teardown_ref: str | None = None


@dataclass(frozen=True)
class ExecutionClaim:
    """실행 선점 결과. `claimed` 가 참인 호출만 실행 엔진을 부른다."""

    record: WorkspaceRecord
    claimed: bool


@dataclass(frozen=True)
class ExecutionOutcome:
    """실행 엔진이 돌려주는 것 — 값이 아니라 **참조**다."""

    exit_code: int
    stdout_ref: str | None = None
    stderr_ref: str | None = None
    artifact_refs: tuple[str, ...] = ()


class SandboxControlLedger(Protocol):
    """요청 원장.

    🔒 상태 전이는 **원장 구현이 원자적으로** 해야 한다. 읽고 나서 쓰는 형태로 나누면
       동시에 도착한 재시도 둘이 모두 `created` 를 읽고 **둘 다 실행**한다.
    """

    def read(self, *, tenant_id: str, request_id: str) -> WorkspaceRecord | None: ...

    def open(self, record: WorkspaceRecord) -> WorkspaceRecord:
        """없으면 넣고, 있으면 있는 것을 돌려준다(삽입 멱등)."""
        ...

    def begin_execution(self, *, tenant_id: str, request_id: str) -> ExecutionClaim | None:
        """`created` 를 `executing` 으로 **원자적으로** 옮기고 선점 여부를 함께 말한다.

        🔴 선점 여부를 원장이 말해야 한다. 호출자가 앞서 읽은 phase 로 판단하면, 읽기와
           쓰기 사이에 도착한 재시도가 같은 결론에 이르러 **둘 다 실행**한다.
        """
        ...

    def complete_execution(
        self, *, tenant_id: str, request_id: str, outcome: ExecutionOutcome
    ) -> WorkspaceRecord: ...

    def tear_down(
        self, *, tenant_id: str, request_id: str, teardown_ref: str
    ) -> WorkspaceRecord: ...


class SandboxExecutor(Protocol):
    """실행 엔진 포트. PLAN_65 Phase 3 이 Cloud Run Job 과 로컬 프로세스로 구현한다."""

    def run(
        self,
        record: WorkspaceRecord,
        *,
        argv: Sequence[str],
        timeout_ms: int,
        max_output_bytes: int,
        max_artifact_bytes: int,
    ) -> ExecutionOutcome: ...


def _require(record: WorkspaceRecord | None) -> WorkspaceRecord:
    """🔒 없는 요청을 완료하거나 철거할 수 없다.

    🔴 두 구현이 **같은 예외**를 던져야 한다. 프로세스 원장이 `KeyError` 를, 내구 원장이
       `LookupError` 를 던지면 호출자의 예외 처리가 배포에서만 다르게 동작한다.
    """
    if record is None:
        raise LookupError("sandbox_control_request_not_found")
    return record


class InMemorySandboxControlLedger:
    """단일 프로세스 원장.

    🔴 **운영에 쓰면 안 된다.** 인스턴스가 둘이면 원장도 둘이고, 그러면 재시도가 다른
       인스턴스에 닿는 순간 멱등성이 사라진다. 이 구현은 로컬 관통 검증과 계약 대조용이며,
       내구 원장은 PLAN_65 Phase 2 후속(Postgres)이 소유한다.
    """

    def __init__(self) -> None:
        self._rows: dict[tuple[str, str], WorkspaceRecord] = {}
        self._lock = threading.Lock()

    def read(self, *, tenant_id: str, request_id: str) -> WorkspaceRecord | None:
        with self._lock:
            return self._rows.get((tenant_id, request_id))

    def open(self, record: WorkspaceRecord) -> WorkspaceRecord:
        key = (record.tenant_id, record.request_id)
        with self._lock:
            existing = self._rows.get(key)
            if existing is not None:
                return existing
            self._rows[key] = record
            return record

    def begin_execution(self, *, tenant_id: str, request_id: str) -> ExecutionClaim | None:
        key = (tenant_id, request_id)
        with self._lock:
            existing = self._rows.get(key)
            if existing is None:
                return None
            if existing.phase != "created":
                return ExecutionClaim(existing, claimed=False)
            moved = replace(existing, phase="executing")
            self._rows[key] = moved
            return ExecutionClaim(moved, claimed=True)

    def complete_execution(
        self, *, tenant_id: str, request_id: str, outcome: ExecutionOutcome
    ) -> WorkspaceRecord:
        key = (tenant_id, request_id)
        with self._lock:
            existing = _require(self._rows.get(key))
            if existing.phase != "executing":
                # 🔒 **두 번째 완료는 첫 번째를 덮지 않는다.** 재시도가 결과를 갈아 끼우면
                #    이미 그 값을 읽어 간 호출자와 원장이 어긋난다. 내구 원장은 같은 규칙을
                #    `WHERE phase = 'executing'` 으로 강제하므로 두 구현이 같아야 한다.
                return existing
            finished = replace(
                existing,
                phase="executed",
                exit_code=outcome.exit_code,
                stdout_ref=outcome.stdout_ref,
                stderr_ref=outcome.stderr_ref,
                artifact_refs=tuple(outcome.artifact_refs),
            )
            self._rows[key] = finished
            return finished

    def tear_down(self, *, tenant_id: str, request_id: str, teardown_ref: str) -> WorkspaceRecord:
        key = (tenant_id, request_id)
        with self._lock:
            existing = _require(self._rows.get(key))
            if existing.phase == "torn_down" and existing.teardown_ref is not None:
                return existing
            removed = replace(existing, phase="torn_down", teardown_ref=teardown_ref)
            self._rows[key] = removed
            return removed
