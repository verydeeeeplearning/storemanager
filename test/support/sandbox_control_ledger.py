"""샌드박스 제어 원장의 인메모리 시험 대역.

2026-10-07 PLAN_70 B5: 운영 원장은 `persistence/sandbox_control_ledger.py` 의 Postgres 구현이다
(마이그레이션 `0107_sandbox_control_ledger.sql`). 인메모리 구현은 `src/` 에서 쓰는 곳이 없고
시험 4개 파일의 fixture 로만 쓰여 `src/infrastructure/sandbox/control_ledger.py` 에서 옮겼다.
`test/integration/test_sandbox_control_ledger_contract.py` 가 이 대역과 Postgres 구현을
**같은 계약**으로 견주므로 두 구현은 같은 시험을 통과해야 한다.
"""

from __future__ import annotations

import threading
from dataclasses import replace

from src.infrastructure.sandbox.control_ledger import (
    ExecutionClaim,
    ExecutionOutcome,
    WorkspaceRecord,
    _require,
)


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
