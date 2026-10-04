"""PLAN68 K05 재개 약속 원장의 Postgres 어댑터.

규칙은 도메인(`wakeup_commitment`)이 정하고, 이 파일은 그 결과를 같은 트랜잭션에 기록한다.
DB 트리거가 같은 규칙을 한 번 더 강제한다(`0145_manager_wakeup_commitments.sql`). 업무가
monitoring 을 떠날 때의 취소는 모든 writer 를 덮도록 DB 트리거가 맡는다.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg import errors
from psycopg.rows import dict_row

from src.domain.entities.manager_case import ManagerCase
from src.domain.entities.wakeup_commitment import (
    CASE_MONITORING_RECHECK,
    WakeupCommitment,
    WakeupScheduleChange,
    WakeupStatus,
    WakeupSubjectKind,
    schedule_wakeup,
)
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import (
    ConnFactory,
    ManagerCaseConflict,
)

_COLUMNS = (
    "tenant_id,commitment_id,subject_kind,subject_id,store_id,purpose,due_at,"
    "recurrence_seconds,status,version,supersedes_id,source_ref,reason_code,created_by,"
    "created_at,closed_at"
)
_PLACEHOLDERS = ",".join(["%s"] * len(_COLUMNS.split(",")))


def _decode(row: dict[str, Any]) -> WakeupCommitment:
    return WakeupCommitment(
        tenant_id=str(row["tenant_id"]),
        commitment_id=str(row["commitment_id"]),
        subject_kind=WakeupSubjectKind(row["subject_kind"]),
        subject_id=str(row["subject_id"]),
        store_id=str(row["store_id"]) if row["store_id"] is not None else None,
        purpose=row["purpose"],
        due_at=row["due_at"],
        recurrence_seconds=row["recurrence_seconds"],
        status=WakeupStatus(row["status"]),
        version=row["version"],
        supersedes_id=str(row["supersedes_id"]) if row["supersedes_id"] is not None else None,
        source_ref=row["source_ref"],
        reason_code=row["reason_code"],
        created_by=row["created_by"],
        created_at=row["created_at"],
        closed_at=row["closed_at"],
    )


def _values(commitment: WakeupCommitment) -> tuple[Any, ...]:
    return (
        commitment.tenant_id,
        commitment.commitment_id,
        commitment.subject_kind.value,
        commitment.subject_id,
        commitment.store_id,
        commitment.purpose,
        commitment.due_at,
        commitment.recurrence_seconds,
        commitment.status.value,
        commitment.version,
        commitment.supersedes_id,
        commitment.source_ref,
        commitment.reason_code,
        commitment.created_by,
        commitment.created_at,
        commitment.closed_at,
    )


class PostgresWakeupLedger:
    """재개 약속을 기록하고 읽는다. 쓰기는 호출자의 트랜잭션 안에서만 한다."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def active_for_cases(
        self, scope: Any, case_ids: Iterable[str], *, purpose: str = CASE_MONITORING_RECHECK
    ) -> dict[str, WakeupCommitment]:
        ids = sorted(set(case_ids))
        if not ids:
            return {}
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    f"SELECT {_COLUMNS} FROM agent_wakeup_commitments "
                    "WHERE tenant_id=%s AND subject_kind='manager_case' "
                    "AND subject_id=ANY(%s::uuid[]) AND purpose=%s AND status='active'",
                    (scope.tenant_id, ids, purpose),
                )
                return {str(row["subject_id"]): _decode(row) for row in cur.fetchall()}

    def schedule_case_monitoring_in_transaction(
        self,
        cur: Any,
        case: ManagerCase,
        *,
        source_ref: str,
        created_by: str,
        now: datetime,
    ) -> WakeupCommitment:
        """monitoring 업무의 다음 확인을 원장에 등록한다.

        같은 출처의 재실행은 같은 약속을 돌려준다.
        """

        if case.lifecycle is not CaseLifecycle.MONITORING or case.next_check_at is None:
            raise ManagerCaseConflict("only a monitoring case with a next check can be scheduled")
        replay = self._select(
            cur,
            "tenant_id=%s AND purpose=%s AND source_ref=%s",
            (case.tenant_id, CASE_MONITORING_RECHECK, source_ref),
        )
        if replay is not None:
            return replay
        current = self._select(
            cur,
            "tenant_id=%s AND subject_kind='manager_case' AND subject_id=%s "
            "AND purpose=%s AND status='active' FOR UPDATE",
            (case.tenant_id, case.case_id, CASE_MONITORING_RECHECK),
        )
        change = schedule_wakeup(
            current=current,
            tenant_id=case.tenant_id,
            commitment_id=str(
                uuid5(NAMESPACE_URL, f"store-os:wakeup:{case.tenant_id}:{source_ref}")
            ),
            subject_kind=WakeupSubjectKind.MANAGER_CASE,
            subject_id=case.case_id,
            store_id=case.store_id,
            purpose=CASE_MONITORING_RECHECK,
            due_at=case.next_check_at,
            recurrence_seconds=None,
            source_ref=source_ref,
            reason_code="monitoring_resumed",
            created_by=created_by,
            now=now,
        )
        return self._apply(cur, change)

    def _apply(self, cur: Any, change: WakeupScheduleChange) -> WakeupCommitment:
        closed = change.superseded
        if closed is not None:
            cur.execute(
                "UPDATE agent_wakeup_commitments SET status=%s,closed_at=%s,version=%s "
                "WHERE tenant_id=%s AND commitment_id=%s AND version=%s AND status='active'",
                (
                    closed.status.value,
                    closed.closed_at,
                    closed.version,
                    closed.tenant_id,
                    closed.commitment_id,
                    closed.version - 1,
                ),
            )
            if cur.rowcount != 1:
                raise ManagerCaseConflict("the active wakeup commitment changed concurrently")
        try:
            cur.execute(
                f"INSERT INTO agent_wakeup_commitments({_COLUMNS}) "
                f"VALUES ({_PLACEHOLDERS}) RETURNING {_COLUMNS}",
                _values(change.commitment),
            )
        except errors.UniqueViolation as exc:
            raise ManagerCaseConflict("another active wakeup commitment was registered") from exc
        return _decode(cur.fetchone())

    @staticmethod
    def _select(cur: Any, where: str, params: tuple[Any, ...]) -> WakeupCommitment | None:
        cur.execute(f"SELECT {_COLUMNS} FROM agent_wakeup_commitments WHERE {where}", params)
        row = cur.fetchone()
        return _decode(row) if row is not None else None
