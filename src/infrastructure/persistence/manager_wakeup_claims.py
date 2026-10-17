"""재개 약속 claim 저장소와 tenant 트랜잭션 공유 기반. native 경로가 소유한다.

native 모듈이 `PostgresManagerWakeupClaims`와 `tenant_transaction`을 쓴다. 이 모듈은 지워진
옛 단계 모듈을 import하지 않는다(harness 센서가 확인한다).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row

from src.domain.entities.wakeup_claim import (
    AttentionRecoveryPolicy,
    WakeupClaim,
    link_claim_run,
    release_claim,
)
from src.domain.entities.wakeup_commitment import CASE_MONITORING_RECHECK
from src.domain.interfaces.ports.manager_wakeups import DueWakeup
from src.infrastructure.persistence.manager_case_repository import ManagerCaseConflict
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import (
    PostgresWakeupClaims,
    StoredWakeupClaim,
    db_now,
)

ConnFactory = Callable[[], Any]


@contextmanager
def tenant_transaction(connect: ConnFactory, tenant_id: str) -> Iterator[Any]:
    """tenant 범위 GUC 를 적용한 트랜잭션 1개의 커서를 연다."""

    with connect() as conn, conn.transaction():
        GucTenantScope(tenant_id).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            yield cur


def case_event_id(tenant_id: str, key: str) -> str:
    """재확인이 남기는 업무 사건의 ID. 같은 회차의 재실행은 같은 ID 를 얻는다."""

    return str(uuid5(NAMESPACE_URL, f"store-os:{tenant_id}:{key}"))


class _TenantTransactions:
    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory
        self._claims = PostgresWakeupClaims()

    def _transaction(self, tenant_id: str) -> AbstractContextManager[Any]:
        return tenant_transaction(self._connect, tenant_id)

    def _current(self, cur: Any, due: DueWakeup) -> StoredWakeupClaim:
        current = self._claims.get_in_transaction(cur, due.claim.tenant_id, due.claim.commitment_id)
        if current is None or current.version != due.version:
            raise ManagerCaseConflict("the wakeup claim changed after it was claimed")
        return current


class PostgresManagerWakeupClaims(_TenantTransactions):
    """`ManagerWakeupClaimsPort`: claim, link, release 를 각각 짧은 트랜잭션으로 기록한다.

    PLAN68 K08-A: 같은 단계를 재판단 목적에도 쓴다. 목적마다 인스턴스를 따로 만든다.
    """

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        purpose: str = CASE_MONITORING_RECHECK,
        attention_policy: AttentionRecoveryPolicy | None = None,
    ):
        super().__init__(conn_factory)
        self._purpose = purpose
        self._attention_policy = (
            AttentionRecoveryPolicy() if attention_policy is None else attention_policy
        )

    def claim_due(
        self,
        tenant_id: str,
        *,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int,
    ) -> list[DueWakeup]:
        with self._transaction(tenant_id) as cur:
            claimed = self._claims.claim_due_in_transaction(
                cur,
                tenant_id,
                owner=owner,
                lease_seconds=lease_seconds,
                limit=limit,
                max_attempts=max_attempts,
                purpose=self._purpose,
                attention_policy=self._attention_policy,
            )
        return [
            DueWakeup(item.commitment, item.stored.claim, item.stored.version) for item in claimed
        ]

    def link(self, due: DueWakeup, *, owner: str, run_id: str) -> None:
        self._move(
            due,
            lambda claim, now: link_claim_run(
                claim, owner=owner, generation=due.claim.claim_generation, run_id=run_id, now=now
            ),
        )

    def release(self, due: DueWakeup, *, owner: str, error_code: str) -> None:
        self._move(
            due,
            lambda claim, now: release_claim(
                claim,
                owner=owner,
                generation=due.claim.claim_generation,
                error_code=error_code,
                now=now,
            ),
        )

    def _move(self, due: DueWakeup, change: Callable[[WakeupClaim, datetime], WakeupClaim]) -> None:
        with self._transaction(due.claim.tenant_id) as cur:
            current = self._current(cur, due)
            self._claims.save_in_transaction(cur, change(current.claim, db_now(cur)), current)
