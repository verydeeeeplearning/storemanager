"""PLAN68 K05 재개 약속 원장의 Postgres 어댑터.

규칙은 도메인(`wakeup_commitment`)이 정하고, 이 파일은 그 결과를 같은 트랜잭션에 기록한다.
DB 트리거가 같은 규칙을 한 번 더 강제한다(`0145_manager_wakeup_commitments.sql`). 업무가
monitoring 을 떠날 때의 취소는 모든 writer 를 덮도록 DB 트리거가 맡는다.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg import errors
from psycopg.rows import dict_row

from src.domain.entities.manager_case import ManagerCase
from src.domain.entities.wakeup_commitment import (
    CASE_MONITORING_RECHECK,
    CASE_REASSESSMENT,
    WakeupCommitment,
    WakeupScheduleChange,
    WakeupStatus,
    WakeupSubjectKind,
    consume_wakeup,
    schedule_wakeup,
)
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_case_repository import (
    ConnFactory,
    ManagerCaseConflict,
)

COMMITMENT_COLUMNS = (
    "tenant_id,commitment_id,subject_kind,subject_id,store_id,purpose,due_at,"
    "recurrence_seconds,status,version,supersedes_id,source_ref,reason_code,created_by,"
    "created_at,closed_at"
)
_PLACEHOLDERS = ",".join(["%s"] * len(COMMITMENT_COLUMNS.split(",")))


def decode_commitment(row: dict[str, Any]) -> WakeupCommitment:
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
                    f"SELECT {COMMITMENT_COLUMNS} FROM agent_wakeup_commitments "
                    "WHERE tenant_id=%s AND subject_kind='manager_case' "
                    "AND subject_id=ANY(%s::uuid[]) AND purpose=%s AND status='active'",
                    (scope.tenant_id, ids, purpose),
                )
                return {str(row["subject_id"]): decode_commitment(row) for row in cur.fetchall()}

    def schedule_case_monitoring_in_transaction(
        self,
        cur: Any,
        case: ManagerCase,
        *,
        source_ref: str,
        created_by: str,
        now: datetime,
        reason_code: str = "monitoring_resumed",
    ) -> WakeupCommitment:
        """monitoring 업무의 다음 확인을 원장에 등록한다.

        같은 출처의 재실행은 같은 약속을 돌려준다.
        """

        if case.lifecycle is not CaseLifecycle.MONITORING or case.next_check_at is None:
            raise ManagerCaseConflict("only a monitoring case with a next check can be scheduled")
        return self._schedule_case(
            cur,
            case,
            purpose=CASE_MONITORING_RECHECK,
            due_at=case.next_check_at,
            source_ref=source_ref,
            reason_code=reason_code,
            created_by=created_by,
            now=now,
        )

    def schedule_case_reassessment_in_transaction(
        self,
        cur: Any,
        case: ManagerCase,
        *,
        source_ref: str,
        due_at: datetime,
        created_by: str,
        now: datetime,
    ) -> WakeupCommitment:
        """PLAN68 K08-A: monitoring 업무의 모델 재판단을 원장에 예약한다.

        같은 사실(같은 출처)의 재예약은 같은 약속을 돌려준다. 더 새 사실의 예약은 이전 예약을
        supersede 한다. 재판단 예약은 업무의 다음 확인 시각을 바꾸지 않는다.
        """

        if case.lifecycle is not CaseLifecycle.MONITORING:
            raise ManagerCaseConflict("only a monitoring case can be reassessed")
        return self._schedule_case(
            cur,
            case,
            purpose=CASE_REASSESSMENT,
            due_at=due_at,
            source_ref=source_ref,
            reason_code="source_changed",
            created_by=created_by,
            now=now,
        )

    def _schedule_case(
        self,
        cur: Any,
        case: ManagerCase,
        *,
        purpose: str,
        due_at: datetime,
        source_ref: str,
        reason_code: str,
        created_by: str,
        now: datetime,
    ) -> WakeupCommitment:
        """같은 출처의 재실행은 같은 약속을 돌려주고, 새 출처는 같은 목적의 활성 약속을
        supersede 한다."""

        replay = self._select(
            cur,
            "tenant_id=%s AND purpose=%s AND source_ref=%s",
            (case.tenant_id, purpose, source_ref),
        )
        if replay is not None:
            return replay
        current = self._select(
            cur,
            "tenant_id=%s AND subject_kind='manager_case' AND subject_id=%s "
            "AND purpose=%s AND status='active' FOR UPDATE",
            (case.tenant_id, case.case_id, purpose),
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
            purpose=purpose,
            due_at=due_at,
            recurrence_seconds=None,
            source_ref=source_ref,
            reason_code=reason_code,
            created_by=created_by,
            now=now,
        )
        return self._apply(cur, change)

    def get_in_transaction(
        self, cur: Any, tenant_id: str, commitment_id: str, *, lock: bool = False
    ) -> WakeupCommitment | None:
        return self._select(
            cur,
            "tenant_id=%s AND commitment_id=%s" + (" FOR UPDATE" if lock else ""),
            (tenant_id, commitment_id),
        )

    def consume_in_transaction(
        self, cur: Any, current: WakeupCommitment, *, now: datetime
    ) -> WakeupCommitment:
        consumed = consume_wakeup(current, now=now)
        cur.execute(
            "UPDATE agent_wakeup_commitments SET status=%s,closed_at=%s,version=%s "
            "WHERE tenant_id=%s AND commitment_id=%s AND version=%s AND status='active' "
            f"RETURNING {COMMITMENT_COLUMNS}",
            (
                consumed.status.value,
                consumed.closed_at,
                consumed.version,
                consumed.tenant_id,
                consumed.commitment_id,
                current.version,
            ),
        )
        row = cur.fetchone()
        if row is None:
            raise ManagerCaseConflict("the active wakeup commitment changed concurrently")
        return decode_commitment(row)

    def consecutive_rounds_in_transaction(
        self, cur: Any, commitment: WakeupCommitment, *prefixes: str
    ) -> int:
        """이 약속부터 supersedes 를 거슬러 올라가며 출처가 `prefixes` 중 하나인 약속이 이어진 수.

        사람이 monitoring 을 다시 재개하면 그 약속의 출처가 달라지므로 수는 0 부터 다시 센다.
        PLAN68 K07: 새 자료가 앞당긴 약속도 회차에 포함한다(사용자 결정 2026-10-05). 호출자가
        두 출처를 모두 넘긴다.
        """

        if not prefixes:
            raise ValueError("at least one source prefix is required")
        patterns = list(prefixes)
        cur.execute(
            "WITH RECURSIVE chain AS ("
            "SELECT commitment_id,supersedes_id,source_ref FROM agent_wakeup_commitments "
            "WHERE tenant_id=%s AND commitment_id=%s "
            "UNION ALL SELECT w.commitment_id,w.supersedes_id,w.source_ref "
            "FROM agent_wakeup_commitments w JOIN chain ON w.commitment_id=chain.supersedes_id "
            "WHERE w.tenant_id=%s AND EXISTS(SELECT 1 FROM unnest(%s::text[]) p "
            "WHERE starts_with(chain.source_ref,p))) "
            "SELECT count(*) AS n FROM chain WHERE EXISTS(SELECT 1 FROM unnest(%s::text[]) p "
            "WHERE starts_with(source_ref,p))",
            (
                commitment.tenant_id,
                commitment.commitment_id,
                commitment.tenant_id,
                patterns,
                patterns,
            ),
        )
        return int(cur.fetchone()["n"])

    def recheck_interval_in_transaction(
        self, cur: Any, commitment: WakeupCommitment, *, advanced_prefix: str
    ) -> timedelta | None:
        """앞당기기 전의 확인 간격. supersedes 를 거슬러 올라가 앞당긴 약속이 아닌 첫 약속의 간격.

        PLAN68 K07: 새 자료가 약속을 앞당겨도 다음 회차는 원래 간격으로 돌아간다(사용자 결정
        2026-10-05). 사슬 전체가 앞당긴 약속이면(자료 대기 monitoring 으로 시작) None 이다.
        """

        cur.execute(
            "WITH RECURSIVE chain AS ("
            "SELECT commitment_id,supersedes_id,source_ref,due_at,created_at,0 AS depth "
            "FROM agent_wakeup_commitments WHERE tenant_id=%s AND commitment_id=%s "
            "UNION ALL SELECT w.commitment_id,w.supersedes_id,w.source_ref,w.due_at,"
            "w.created_at,chain.depth+1 FROM agent_wakeup_commitments w "
            "JOIN chain ON w.commitment_id=chain.supersedes_id WHERE w.tenant_id=%s "
            "AND starts_with(chain.source_ref,%s)) "
            "SELECT due_at-created_at AS interval FROM chain "
            "WHERE NOT starts_with(source_ref,%s) ORDER BY depth LIMIT 1",
            (
                commitment.tenant_id,
                commitment.commitment_id,
                commitment.tenant_id,
                advanced_prefix,
                advanced_prefix,
            ),
        )
        row = cur.fetchone()
        return row["interval"] if row is not None else None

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
                f"INSERT INTO agent_wakeup_commitments({COMMITMENT_COLUMNS}) "
                f"VALUES ({_PLACEHOLDERS}) RETURNING {COMMITMENT_COLUMNS}",
                _values(change.commitment),
            )
        except errors.UniqueViolation as exc:
            raise ManagerCaseConflict("another active wakeup commitment was registered") from exc
        return decode_commitment(cur.fetchone())

    @staticmethod
    def _select(cur: Any, where: str, params: tuple[Any, ...]) -> WakeupCommitment | None:
        cur.execute(
            f"SELECT {COMMITMENT_COLUMNS} FROM agent_wakeup_commitments WHERE {where}", params
        )
        row = cur.fetchone()
        return decode_commitment(row) if row is not None else None
