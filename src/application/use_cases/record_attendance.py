"""PEO-02 출퇴근·근태 use case — 입력→분류→영속→기록부 (PLAN_35 §7).

Clean Arch: 포트(StateRepository)·도메인(attendance_classifier)에만 의존. DB 세부는 모른다.
근태 분류는 결정론 도메인 서비스가 수행하고, 본 use case는 영속·조회만 오케스트레이션한다.
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import uuid4

from src.domain.entities.attendance import AttendanceLedger, AttendanceRecord, WorkSession
from src.domain.interfaces.ports import Row, StateRepository, TenantScope
from src.domain.services.attendance_classifier import (
    DEFAULT_GRACE_MINUTES,
    build_ledger,
    classify,
)
from src.domain.value_objects.attendance import AttendanceStatus


def _session_row(session: WorkSession, tenant_id: str) -> Row:
    return {
        "id": str(uuid4()),
        "tenant_id": tenant_id,
        "store_id": session.store_id,
        "session_id": session.session_id,
        "staff_id": session.staff_id,
        "work_date": session.work_date,
        "planned_start": session.planned.start_at if session.planned else None,
        "planned_end": session.planned.end_at if session.planned else None,
        "actual_in": session.actual_in,
        "actual_out": session.actual_out,
        "break_minutes": session.break_minutes,
        "sick_leave": session.sick_leave,
        "early_leave_reason": session.early_leave_reason,
        "source": session.source,
    }


def _record_row(record: AttendanceRecord, *, store_id: str, tenant_id: str) -> Row:
    return {
        "id": str(uuid4()),
        "tenant_id": tenant_id,
        "store_id": store_id,
        "work_date": record.work_date,
        "staff_id": record.staff_id,
        "status": record.status.value,
        "late_minutes": record.late_minutes,
        "early_minutes": record.early_minutes,
        "worked_hours": record.worked_hours,
        "planned_hours": record.planned_hours,
        "early_leave_reason": record.early_leave_reason,
        "rule_ref": record.rule_ref,
    }


def _row_to_record(row: Row) -> AttendanceRecord:
    wd = row["work_date"]
    if isinstance(wd, datetime):
        wd = wd.date()
    return AttendanceRecord(
        work_date=wd,
        staff_id=row["staff_id"],
        status=AttendanceStatus(row["status"]),
        late_minutes=int(row["late_minutes"] or 0),
        early_minutes=int(row["early_minutes"] or 0),
        worked_hours=float(row["worked_hours"] or 0),
        planned_hours=float(row["planned_hours"] or 0),
        early_leave_reason=row.get("early_leave_reason"),
        rule_ref=row.get("rule_ref") or "",
    )


def submit_work_session(
    *,
    session: WorkSession,
    repo: StateRepository,
    scope: TenantScope,
    grace_minutes: int = DEFAULT_GRACE_MINUTES,
) -> AttendanceRecord:
    """결정론 분류 → 근무 세션·근태 기록 영속. 분류 결과 반환(점주 알림 입력)."""
    record = classify(session, grace_minutes=grace_minutes)
    repo.insert("work_sessions", _session_row(session, scope.tenant_id), scope)
    repo.insert(
        "attendance_records",
        _record_row(record, store_id=session.store_id, tenant_id=scope.tenant_id),
        scope,
    )
    return record


def load_attendance_ledger(
    *,
    staff_id: str,
    month: str,
    repo: StateRepository,
    scope: TenantScope,
    store_id: str | None = None,
) -> AttendanceLedger:
    """월 출퇴근 기록부 집계(노무사 친화, LAB-01 입력원)."""
    filters: Row = {"staff_id": staff_id}
    if store_id is not None:
        filters["store_id"] = store_id
    rows = repo.query("attendance_records", filters, scope)
    records = [_row_to_record(r) for r in rows if _in_month(r["work_date"], month)]
    return build_ledger(records, month)


def _in_month(work_date: date | datetime, month: str) -> bool:
    d = work_date.date() if isinstance(work_date, datetime) else work_date
    return f"{d.year:04d}-{d.month:02d}" == month
