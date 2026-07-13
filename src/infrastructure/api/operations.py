"""Tenant/store/RBAC-scoped employee operations API and PostgreSQL service."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any, Literal, NoReturn, cast
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import jwt
from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection, sql
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.record_attendance import (
    load_attendance_ledger,
    submit_work_session,
)
from src.application.use_cases.run_payroll import run_payroll
from src.domain.entities.attendance import AttendanceRecord, WorkSession
from src.domain.entities.payroll import PayrollInput, Payslip
from src.domain.entities.shift import Shift, TimeWindow
from src.domain.errors import InsufficientInputError, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import Row, TenantScope, TriggerKind
from src.domain.services.attendance_classifier import classify
from src.domain.services.labor_headcount import determine_regular_headcount
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.operations")

ConnFactory = Callable[[], Connection]
IdentityResolver = Callable[[str], object]
Clock = Callable[[], datetime]
_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_TASK_UPDATE_ROLES = _WRITE_ROLES | {"staff"}
_INBOX_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_CLOCK_ROLES = frozenset({"staff"})
_KOREA_TIMEZONE = ZoneInfo("Asia/Seoul")


class OperationsConflict(Exception):
    """A durable employee-operations record already exists."""


def _tenant_scope(tenant_id: str) -> TenantScope:
    # TenantScope's mutable Protocol attribute is implemented by a frozen production scope.
    return cast(TenantScope, GucTenantScope(tenant_id))


class AttendanceSessionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    session_id: str = Field(alias="sessionId", min_length=1, max_length=200)
    staff_id: str = Field(alias="staffId", min_length=1, max_length=200)
    work_date: date = Field(alias="workDate")
    planned_start: datetime | None = Field(default=None, alias="plannedStart")
    planned_end: datetime | None = Field(default=None, alias="plannedEnd")
    actual_in: datetime | None = Field(default=None, alias="actualIn")
    actual_out: datetime | None = Field(default=None, alias="actualOut")
    break_minutes: int = Field(default=0, alias="breakMinutes", ge=0, le=1440)
    sick_leave: bool = Field(default=False, alias="sickLeave")
    early_leave_reason: str | None = Field(
        default=None, alias="earlyLeaveReason", max_length=500
    )
    source: Literal["self_report"] = "self_report"

    @model_validator(mode="after")
    def _complete_planned_window(self) -> AttendanceSessionBody:
        if (self.planned_start is None) != (self.planned_end is None):
            raise ValueError("plannedStart and plannedEnd must be supplied together")
        return self


class AttendanceClockInBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")


class AttendanceClockOutBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    break_minutes: int = Field(default=0, alias="breakMinutes", ge=0, le=1440)
    early_leave_reason: str | None = Field(
        default=None, alias="earlyLeaveReason", max_length=500
    )


class StaffTaskBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    assignee_id: str = Field(alias="assigneeId", min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=500)
    due_at: datetime | None = Field(default=None, alias="dueAt")


class StaffTaskStatusBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    status: Literal["todo", "in_progress", "done"]


class PayslipBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    staff_id: str = Field(alias="staffId", min_length=1, max_length=200)
    month: str = Field(pattern=_MONTH_PATTERN)
    hourly_wage: int = Field(alias="hourlyWage", gt=0)
    rate_set_ref: str = Field(alias="rateSetRef", min_length=1, max_length=50)


def _adapt(row: Row) -> Row:
    return {
        key: Jsonb(value) if isinstance(value, dict | list) else value
        for key, value in row.items()
    }


class _TransactionStateRepository:
    """Small StateRepository adapter bound to the caller's existing transaction."""

    _TABLES = frozenset(
        {
            "work_sessions",
            "attendance_records",
            "labor_rate_set",
            "holiday_calendar",
            "payslips",
        }
    )

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    @classmethod
    def _table(cls, entity: str) -> sql.Identifier:
        if entity not in cls._TABLES:
            raise ValueError(f"unsupported transaction entity: {entity!r}")
        return sql.Identifier(entity)

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]:
        scope.apply(self._conn)
        conditions = [
            sql.SQL("{column} = {value}").format(
                column=sql.Identifier(key), value=sql.Placeholder(key)
            )
            for key in filter
        ]
        where = sql.SQL(" AND ").join(conditions) if conditions else sql.SQL("TRUE")
        statement = sql.SQL("SELECT * FROM {table} WHERE {where}").format(
            table=self._table(entity), where=where
        )
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(statement, dict(filter))
            return list(cur.fetchall())

    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row:
        scope.apply(self._conn)
        columns = sql.SQL(", ").join(sql.Identifier(key) for key in row)
        placeholders = sql.SQL(", ").join(sql.Placeholder(key) for key in row)
        statement = sql.SQL(
            "INSERT INTO {table} ({columns}) VALUES ({placeholders}) RETURNING *"
        ).format(
            table=self._table(entity), columns=columns, placeholders=placeholders
        )
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(statement, _adapt(dict(row)))
            result = cur.fetchone()
            assert result is not None
            return dict(result)


class PostgresAutomationInbox:
    """State-backed AutomationInbox with idempotent enqueue and optional store scope."""

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def enqueue(
        self,
        *,
        automation_id: str,
        run_id: str,
        scope: TenantScope,
        summary_ref: str,
        store_id: str | None = None,
        trigger_kind: str = TriggerKind.EVENT.value,
    ) -> None:
        if not automation_id.strip() or not run_id.strip() or not summary_ref.strip():
            raise InvalidValue("automation_id, run_id, and summary_ref are required")
        if trigger_kind not in {kind.value for kind in TriggerKind}:
            raise InvalidValue(f"unsupported trigger_kind: {trigger_kind!r}")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO automation_inbox("
                    "id, tenant_id, store_id, automation_id, run_id, trigger_kind, summary_ref) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id, automation_id, run_id) DO NOTHING RETURNING *",
                    (
                        str(uuid4()),
                        scope.tenant_id,
                        store_id,
                        automation_id,
                        run_id,
                        trigger_kind,
                        summary_ref,
                    ),
                )
                stored = cur.fetchone()
                if stored is None:
                    cur.execute(
                        "SELECT * FROM automation_inbox WHERE tenant_id=%s "
                        "AND automation_id=%s AND run_id=%s",
                        (scope.tenant_id, automation_id, run_id),
                    )
                    stored = cur.fetchone()
                assert stored is not None
                stored_store = str(stored["store_id"]) if stored["store_id"] else None
                if (
                    stored_store != store_id
                    or stored["trigger_kind"] != trigger_kind
                    or stored["summary_ref"] != summary_ref
                ):
                    raise InvalidValue(
                        "automation run idempotency key was reused with different content"
                    )

    def list_pending(
        self, scope: TenantScope, *, store_id: str | None = None
    ) -> list[Row]:
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                if store_id is None:
                    cur.execute(
                        "SELECT * FROM automation_inbox WHERE status='pending' "
                        "ORDER BY created_at, id"
                    )
                else:
                    cur.execute(
                        "SELECT * FROM automation_inbox WHERE status='pending' AND store_id=%s "
                        "ORDER BY created_at, id",
                        (store_id,),
                    )
                return [dict(row) for row in cur.fetchall()]


class PostgresOperationsService:
    """Atomic employee operations over app-role PostgreSQL connections."""

    def __init__(self, conn_factory: ConnFactory, *, now: Clock | None = None) -> None:
        self._connect = conn_factory
        self._now = now or (lambda: datetime.now(_KOREA_TIMEZONE))
        self._automation_inbox = PostgresAutomationInbox(conn_factory)

    def _clock_now(self) -> datetime:
        current = self._now()
        if current.tzinfo is None or current.utcoffset() is None:
            raise InvalidValue("attendance clock must be timezone-aware")
        # Attendance work_date is a Korean business-day concept.  Normalize
        # injected UTC clocks too so clock-in, schedule lookup, and "today"
        # share the same date boundary.
        return current.astimezone(_KOREA_TIMEZONE)

    @staticmethod
    def _require_store_access(
        cur: Any, identity: ProductIdentity, store_id: str
    ) -> None:
        if identity.role == "staff" and identity.store_id != store_id:
            raise PermissionDenied("staff requests must remain in the verified store scope")
        cur.execute(
            "SELECT store_id FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
            "AND role=%s AND status='active' FOR SHARE",
            (identity.tenant_id, identity.actor_id, identity.role),
        )
        memberships = cur.fetchall()
        if not memberships:
            raise PermissionDenied("active tenant membership is required")
        allowed_stores = {
            str(row["store_id"])
            for row in memberships
            if row["store_id"] is not None
        }
        if identity.role != "hq_admin" and store_id not in allowed_stores:
            raise PermissionDenied("store is outside the active membership scope")
        cur.execute(
            "SELECT 1 FROM stores WHERE tenant_id=%s AND id=%s FOR SHARE",
            (identity.tenant_id, store_id),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("store is outside the tenant scope")

    @staticmethod
    def _require_active_store_member(
        cur: Any, identity: ProductIdentity, store_id: str, actor_id: str
    ) -> None:
        cur.execute(
            "SELECT 1 FROM tenant_memberships WHERE tenant_id=%s AND store_id=%s "
            "AND user_id=%s AND status='active' FOR SHARE",
            (identity.tenant_id, store_id, actor_id),
        )
        if cur.fetchone() is None:
            raise PermissionDenied("target must be an active member of the store")

    @staticmethod
    def _require_role(identity: ProductIdentity, allowed: frozenset[str]) -> None:
        if identity.role not in allowed:
            raise PermissionDenied(f"role={identity.role!r} is not permitted")

    def submit_attendance(
        self, identity: ProductIdentity, session: WorkSession
    ) -> AttendanceRecord:
        self._require_role(identity, _WRITE_ROLES)
        scope = _tenant_scope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._require_store_access(cur, identity, session.store_id)
                    self._require_active_store_member(
                        cur, identity, session.store_id, session.staff_id
                    )
                return submit_work_session(
                    session=session,
                    repo=_TransactionStateRepository(conn),
                    scope=scope,
                )
        except UniqueViolation as exc:
            raise OperationsConflict("attendance already exists") from exc

    def clock_in(self, identity: ProductIdentity, *, store_id: str) -> Row:
        """Create one server-timestamped staff-owned work session without classifying it."""
        self._require_role(identity, _CLOCK_ROLES)
        current = self._clock_now()
        work_date = current.date()
        day_start = datetime.combine(work_date, time.min, tzinfo=current.tzinfo)
        day_end = day_start + timedelta(days=1)
        scope = _tenant_scope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._require_store_access(cur, identity, store_id)
                    self._require_active_store_member(
                        cur, identity, store_id, identity.actor_id
                    )
                    cur.execute(
                        "SELECT id, shift_id, start_at, end_at FROM shifts "
                        "WHERE tenant_id=%s AND store_id=%s "
                        "AND (staff_id=%s OR (staff_id IS NULL AND user_id::text=%s)) "
                        "AND status='committed' AND start_at >= %s AND start_at < %s "
                        "ORDER BY start_at, id FOR SHARE",
                        (
                            identity.tenant_id,
                            store_id,
                            identity.actor_id,
                            identity.actor_id,
                            day_start,
                            day_end,
                        ),
                    )
                    shifts = cur.fetchall()
                    if len(shifts) > 1:
                        raise OperationsConflict(
                            "multiple committed shifts require an explicit schedule resolution"
                        )
                    planned_start: datetime | None = None
                    planned_end: datetime | None = None
                    if shifts:
                        planned_start = shifts[0]["start_at"]
                        planned_end = shifts[0]["end_at"]
                        if not isinstance(planned_start, datetime) or not isinstance(
                            planned_end, datetime
                        ):
                            raise InvalidValue("committed shift has an incomplete time window")
                    session_id = f"clock:{uuid4()}"
                    cur.execute(
                        "INSERT INTO work_sessions("
                        "id, tenant_id, store_id, session_id, staff_id, work_date, "
                        "planned_start, planned_end, actual_in, break_minutes, source) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,0,'clock') RETURNING *",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            session_id,
                            identity.actor_id,
                            work_date,
                            planned_start,
                            planned_end,
                            current,
                        ),
                    )
                    row = cur.fetchone()
                    assert row is not None
                    return _clock_session_item(dict(row))
        except UniqueViolation as exc:
            raise OperationsConflict(
                "an active or same-day clock session already exists"
            ) from exc

    def clock_out(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        break_minutes: int,
        early_leave_reason: str | None,
    ) -> Row:
        """Finalize the caller's active session and classify it in one transaction."""
        self._require_role(identity, _CLOCK_ROLES)
        current = self._clock_now()
        scope = _tenant_scope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._require_store_access(cur, identity, store_id)
                    self._require_active_store_member(
                        cur, identity, store_id, identity.actor_id
                    )
                    cur.execute(
                        "SELECT * FROM work_sessions WHERE tenant_id=%s AND store_id=%s "
                        "AND staff_id=%s AND source='clock' AND actual_in IS NOT NULL "
                        "AND actual_out IS NULL ORDER BY actual_in, id FOR UPDATE",
                        (identity.tenant_id, store_id, identity.actor_id),
                    )
                    rows = cur.fetchall()
                    if not rows:
                        raise OperationsConflict("no active clock session exists")
                    if len(rows) != 1:
                        raise OperationsConflict("multiple active clock sessions require repair")
                    row = dict(rows[0])
                    actual_in = row.get("actual_in")
                    if not isinstance(actual_in, datetime) or current <= actual_in:
                        raise InvalidValue("clock-out must be after clock-in")
                    elapsed_minutes = int(
                        (current - actual_in).total_seconds() // 60
                    )
                    if break_minutes > elapsed_minutes:
                        raise InvalidValue("break duration exceeds the active session")
                    planned_start = row.get("planned_start")
                    planned_end = row.get("planned_end")
                    if (planned_start is None) != (planned_end is None):
                        raise InvalidValue("clock session has an incomplete planned window")
                    planned = (
                        TimeWindow(start_at=planned_start, end_at=planned_end)
                        if isinstance(planned_start, datetime)
                        and isinstance(planned_end, datetime)
                        else None
                    )
                    work_date = row.get("work_date")
                    if isinstance(work_date, datetime):
                        work_date = work_date.date()
                    if not isinstance(work_date, date):
                        raise InvalidValue("clock session work date is invalid")
                    session = WorkSession(
                        session_id=str(row["session_id"]),
                        staff_id=identity.actor_id,
                        store_id=store_id,
                        work_date=work_date,
                        planned=planned,
                        actual_in=actual_in,
                        actual_out=current,
                        break_minutes=break_minutes,
                        early_leave_reason=early_leave_reason,
                        source="clock",
                    )
                    record = classify(session)
                    cur.execute(
                        "UPDATE work_sessions SET actual_out=%s, break_minutes=%s, "
                        "early_leave_reason=%s WHERE tenant_id=%s AND id=%s RETURNING *",
                        (
                            current,
                            break_minutes,
                            early_leave_reason,
                            identity.tenant_id,
                            row["id"],
                        ),
                    )
                    updated = cur.fetchone()
                    assert updated is not None
                    cur.execute(
                        "INSERT INTO attendance_records("
                        "id, tenant_id, store_id, work_date, staff_id, status, "
                        "late_minutes, early_minutes, worked_hours, planned_hours, "
                        "early_leave_reason, rule_ref) VALUES "
                        "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            record.work_date,
                            record.staff_id,
                            record.status.value,
                            record.late_minutes,
                            record.early_minutes,
                            record.worked_hours,
                            record.planned_hours,
                            record.early_leave_reason,
                            record.rule_ref,
                        ),
                    )
                    return _clock_session_item(
                        dict(updated), attendance=_attendance_item(record)
                    )
        except UniqueViolation as exc:
            raise OperationsConflict("attendance was already finalized") from exc

    def get_today_clock(self, identity: ProductIdentity, *, store_id: str) -> Row:
        """Return only the caller's current-day clock lifecycle state."""
        self._require_role(identity, _CLOCK_ROLES)
        work_date = self._clock_now().date()
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                self._require_active_store_member(
                    cur, identity, store_id, identity.actor_id
                )
                cur.execute(
                    "SELECT * FROM work_sessions WHERE tenant_id=%s AND store_id=%s "
                    "AND staff_id=%s AND source='clock' "
                    "AND (work_date=%s OR actual_out IS NULL) "
                    "ORDER BY (actual_out IS NULL) DESC, work_date DESC, id LIMIT 1",
                    (identity.tenant_id, store_id, identity.actor_id, work_date),
                )
                session = cur.fetchone()
                if session is None:
                    return {
                        "store_id": store_id,
                        "staff_id": identity.actor_id,
                        "work_date": work_date,
                        "state": "not_clocked_in",
                        "attendance": None,
                    }
                session_work_date = session["work_date"]
                cur.execute(
                    "SELECT * FROM attendance_records WHERE tenant_id=%s AND store_id=%s "
                    "AND staff_id=%s AND work_date=%s",
                    (
                        identity.tenant_id,
                        store_id,
                        identity.actor_id,
                        session_work_date,
                    ),
                )
                attendance = cur.fetchone()
                return _clock_session_item(
                    dict(session),
                    attendance=(
                        _attendance_row_item(dict(attendance)) if attendance else None
                    ),
                )

    def list_attendance(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        month: str,
        staff_id: str | None,
    ) -> list[Row]:
        self._require_role(identity, _READ_ROLES)
        effective_staff = identity.actor_id if identity.role == "staff" else staff_id
        if identity.role == "staff" and staff_id not in {None, identity.actor_id}:
            raise PermissionDenied("staff may read only their own attendance")
        start, end = _month_bounds(month)
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                if effective_staff is not None:
                    self._require_active_store_member(
                        cur, identity, store_id, effective_staff
                    )
                params: list[object] = [identity.tenant_id, store_id, start, end]
                staff_clause = ""
                if effective_staff is not None:
                    staff_clause = " AND staff_id=%s"
                    params.append(effective_staff)
                cur.execute(
                    "SELECT * FROM attendance_records WHERE tenant_id=%s AND store_id=%s "
                    "AND work_date >= %s AND work_date < %s"
                    f"{staff_clause} ORDER BY work_date, staff_id, id",
                    params,
                )
                return [dict(row) for row in cur.fetchall()]

    def create_staff_task(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        assignee_id: str,
        title: str,
        due_at: datetime | None,
    ) -> Row:
        self._require_role(identity, _WRITE_ROLES)
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                self._require_active_store_member(cur, identity, store_id, assignee_id)
            row: Row = {
                "id": str(uuid4()),
                "tenant_id": identity.tenant_id,
                "store_id": store_id,
                "assignee_id": assignee_id,
                "title": title.strip(),
                "status": "todo",
                "due_at": due_at,
            }
            columns = sql.SQL(", ").join(sql.Identifier(key) for key in row)
            placeholders = sql.SQL(", ").join(sql.Placeholder(key) for key in row)
            statement = sql.SQL(
                "INSERT INTO staff_tasks ({columns}) VALUES ({placeholders}) RETURNING *"
            ).format(columns=columns, placeholders=placeholders)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(statement, row)
                result = cur.fetchone()
                assert result is not None
                return dict(result)

    def list_staff_tasks(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        assignee_id: str | None,
    ) -> list[Row]:
        self._require_role(identity, _READ_ROLES)
        effective_assignee = identity.actor_id if identity.role == "staff" else assignee_id
        if identity.role == "staff" and assignee_id not in {None, identity.actor_id}:
            raise PermissionDenied("staff may read only their own tasks")
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                if effective_assignee is not None:
                    self._require_active_store_member(
                        cur, identity, store_id, effective_assignee
                    )
                params: list[object] = [identity.tenant_id, store_id]
                assignee_clause = ""
                if effective_assignee is not None:
                    assignee_clause = " AND assignee_id=%s"
                    params.append(effective_assignee)
                cur.execute(
                    "SELECT * FROM staff_tasks WHERE tenant_id=%s AND store_id=%s"
                    f"{assignee_clause} ORDER BY due_at NULLS LAST, id",
                    params,
                )
                return [dict(row) for row in cur.fetchall()]

    def update_staff_task(
        self,
        identity: ProductIdentity,
        *,
        task_id: str,
        status: Literal["todo", "in_progress", "done"],
    ) -> Row:
        self._require_role(identity, _TASK_UPDATE_ROLES)
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id, store_id, assignee_id FROM staff_tasks "
                    "WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, task_id),
                )
                task = cur.fetchone()
                if task is None:
                    raise InvalidValue("staff task does not exist")
                store_id = str(task["store_id"])
                self._require_store_access(cur, identity, store_id)
                if identity.role == "staff" and task["assignee_id"] != identity.actor_id:
                    raise PermissionDenied("staff may update only their own tasks")
                cur.execute(
                    "UPDATE staff_tasks SET status=%s WHERE tenant_id=%s AND id=%s RETURNING *",
                    (status, identity.tenant_id, task_id),
                )
                updated = cur.fetchone()
                assert updated is not None
                return dict(updated)

    def create_payslip(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        staff_id: str,
        month: str,
        hourly_wage: int,
        rate_set_ref: str,
    ) -> Payslip:
        self._require_role(identity, _WRITE_ROLES)
        start, end = _month_bounds(month)
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                self._require_active_store_member(cur, identity, store_id, staff_id)
                cur.execute(
                    "SELECT id, session_id, staff_id, actual_in, actual_out, break_minutes "
                    "FROM work_sessions WHERE tenant_id=%s AND store_id=%s AND staff_id=%s "
                    "AND work_date >= %s AND work_date < %s "
                    "AND actual_in IS NOT NULL AND actual_out IS NOT NULL "
                    "ORDER BY actual_in, id",
                    (identity.tenant_id, store_id, staff_id, start, end),
                )
                session_rows = cur.fetchall()
                cur.execute(
                    "SELECT work_date, staff_id FROM work_sessions "
                    "WHERE tenant_id=%s AND store_id=%s AND work_date >= %s AND work_date < %s "
                    "AND staff_id IS NOT NULL "
                    "AND (planned_start IS NOT NULL OR actual_in IS NOT NULL) "
                    "ORDER BY work_date, staff_id",
                    (identity.tenant_id, store_id, start, end),
                )
                headcount_rows = cur.fetchall()
            shifts = tuple(
                Shift(
                    shift_id=str(row["session_id"] or row["id"]),
                    staff_id=staff_id,
                    # ponytail: wall-clock stripping is the deliberate ceiling for the current
                    # store-local naive contract; upgrade to timezone conversion only after an
                    # explicit store timezone field becomes authoritative.
                    start_at=_store_local_naive(row["actual_in"]),
                    end_at=_store_local_naive(row["actual_out"]),
                    break_minutes=int(row["break_minutes"] or 0),
                )
                for row in session_rows
            )
            repo = _TransactionStateRepository(conn)
            ledger = load_attendance_ledger(
                staff_id=staff_id,
                month=month,
                repo=repo,
                scope=scope,
                store_id=store_id,
            )
            workers_by_day: dict[date, set[str]] = {}
            for row in headcount_rows:
                work_date = row["work_date"]
                if not isinstance(work_date, date):
                    work_date = date.fromisoformat(str(work_date))
                workers_by_day.setdefault(work_date, set()).add(str(row["staff_id"]))
            headcount = determine_regular_headcount(workers_by_day)
            payroll_input = PayrollInput(
                staff_id=staff_id,
                month=month,
                hourly_wage=hourly_wage,
                rate_set_ref=rate_set_ref,
                worked_shifts=shifts,
                ledger=ledger,
                regular_headcount=headcount.average_workers,
                five_plus_applicable=headcount.five_plus_applicable,
            )
            try:
                return run_payroll(
                    inp=payroll_input,
                    repo=repo,
                    scope=scope,
                    store_id=store_id,
                )
            except UniqueViolation as exc:
                raise OperationsConflict(
                    "a payslip draft already exists for this store, staff, and month"
                ) from exc

    def list_payslips(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        staff_id: str | None,
        month: str | None,
    ) -> list[Row]:
        self._require_role(identity, _READ_ROLES)
        effective_staff = identity.actor_id if identity.role == "staff" else staff_id
        if identity.role == "staff" and staff_id not in {None, identity.actor_id}:
            raise PermissionDenied("staff may read only their own payslips")
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                if effective_staff is not None:
                    self._require_active_store_member(
                        cur, identity, store_id, effective_staff
                    )
                clauses = ["tenant_id=%s", "store_id=%s"]
                params: list[object] = [identity.tenant_id, store_id]
                if effective_staff is not None:
                    clauses.append("staff_id=%s")
                    params.append(effective_staff)
                if month is not None:
                    _month_bounds(month)
                    clauses.append("month=%s")
                    params.append(month)
                cur.execute(
                    "SELECT * FROM payslips WHERE "
                    + " AND ".join(clauses)
                    + " ORDER BY month DESC, staff_id, id",
                    params,
                )
                return [dict(row) for row in cur.fetchall()]

    def enqueue_automation(
        self,
        *,
        automation_id: str,
        run_id: str,
        scope: TenantScope,
        store_id: str,
        summary_ref: str,
        trigger_kind: str = TriggerKind.EVENT.value,
    ) -> None:
        self._automation_inbox.enqueue(
            automation_id=automation_id,
            run_id=run_id,
            scope=scope,
            store_id=store_id,
            summary_ref=summary_ref,
            trigger_kind=trigger_kind,
        )

    def list_automation_inbox(
        self, identity: ProductIdentity, *, store_id: str
    ) -> list[Row]:
        self._require_role(identity, _INBOX_ROLES)
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT * FROM automation_inbox WHERE tenant_id=%s AND store_id=%s "
                    "AND status='pending' ORDER BY created_at, id",
                    (identity.tenant_id, store_id),
                )
                return [dict(row) for row in cur.fetchall()]


def _month_bounds(month: str) -> tuple[date, date]:
    try:
        year, month_number = (int(part) for part in month.split("-", 1))
        start = date(year, month_number, 1)
    except (TypeError, ValueError) as exc:
        raise InvalidValue("month must use YYYY-MM") from exc
    if month_number == 12:
        return start, date(year + 1, 1, 1)
    return start, date(year, month_number + 1, 1)


def _store_local_naive(value: object) -> datetime:
    if not isinstance(value, datetime):
        raise InvalidValue("work session timestamp is missing or invalid")
    return value.replace(tzinfo=None) if value.tzinfo is not None else value


def _attendance_item(record: AttendanceRecord) -> Row:
    return {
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


def _attendance_row_item(row: Row) -> Row:
    return {
        "work_date": row["work_date"],
        "staff_id": row["staff_id"],
        "status": row["status"],
        "late_minutes": int(row.get("late_minutes") or 0),
        "early_minutes": int(row.get("early_minutes") or 0),
        "worked_hours": float(row.get("worked_hours") or 0),
        "planned_hours": float(row.get("planned_hours") or 0),
        "early_leave_reason": row.get("early_leave_reason"),
        "rule_ref": row.get("rule_ref") or "",
    }


def _clock_session_item(row: Row, *, attendance: Row | None = None) -> Row:
    actual_out = row.get("actual_out")
    return {
        "session_id": row["session_id"],
        "store_id": str(row["store_id"]),
        "staff_id": row["staff_id"],
        "work_date": row["work_date"],
        "state": "clocked_out" if actual_out is not None else "clocked_in",
        "planned_start": row.get("planned_start"),
        "planned_end": row.get("planned_end"),
        "actual_in": row.get("actual_in"),
        "actual_out": actual_out,
        "break_minutes": int(row.get("break_minutes") or 0),
        "early_leave_reason": row.get("early_leave_reason"),
        "attendance": attendance,
    }


def _payslip_item(slip: Payslip, store_id: str) -> Row:
    return {
        "store_id": store_id,
        "staff_id": slip.staff_id,
        "month": slip.month,
        "items": {key.value: value for key, value in slip.items.items()},
        "deductions": dict(slip.deductions),
        "gross": slip.gross,
        "net": slip.net,
        "rule_ref": slip.rule_ref,
        "status": "draft",
        "external_effect": False,
    }


def _decode_payslip_rows(rows: list[Row]) -> list[Row]:
    result: list[Row] = []
    for source in rows:
        row = dict(source)
        for key in ("items", "deductions"):
            if isinstance(row.get(key), str):
                row[key] = json.loads(row[key])
        row["status"] = "draft"
        row["external_effect"] = False
        result.append(row)
    return result


def create_operations_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresOperationsService | None,
) -> APIRouter:
    router = APIRouter()

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        authorization = request.headers.get("Authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        if not token:
            raise HTTPException(status_code=401, detail="unauthorized")
        try:
            identity = identity_resolver(token)
        except jwt.InvalidTokenError as exc:
            raise HTTPException(status_code=401, detail="unauthorized") from exc
        except Exception as exc:  # verifier/JWKS outage is availability, not invalid identity
            _log.exception("operations identity verification unavailable")
            raise HTTPException(
                status_code=503, detail="identity_verification_unavailable"
            ) from exc
        if not isinstance(identity, ProductIdentity):
            raise HTTPException(status_code=401, detail="unauthorized")
        return identity

    def _configured() -> PostgresOperationsService:
        if service is None:
            raise HTTPException(status_code=503, detail="operations_api_not_configured")
        return service

    def _translate(exc: Exception) -> NoReturn:
        if isinstance(exc, PermissionDenied):
            raise HTTPException(status_code=403, detail="forbidden") from exc
        if isinstance(exc, OperationsConflict):
            raise HTTPException(status_code=409, detail="record_conflict") from exc
        if isinstance(exc, InvalidValue | InsufficientInputError):
            raise HTTPException(status_code=422, detail="invalid_or_incomplete_input") from exc
        raise exc

    @router.post("/v1/attendance/sessions", status_code=201)
    def submit_attendance_route(
        body: AttendanceSessionBody, request: Request
    ) -> dict[str, object]:
        try:
            planned = (
                TimeWindow(start_at=body.planned_start, end_at=body.planned_end)
                if body.planned_start is not None and body.planned_end is not None
                else None
            )
            session = WorkSession(
                session_id=body.session_id,
                staff_id=body.staff_id,
                store_id=str(body.store_id),
                work_date=body.work_date,
                planned=planned,
                actual_in=body.actual_in,
                actual_out=body.actual_out,
                break_minutes=body.break_minutes,
                sick_leave=body.sick_leave,
                early_leave_reason=body.early_leave_reason,
                source=body.source,
            )
            record = _configured().submit_attendance(_identity(request), session)
        except Exception as exc:  # mapped domain failures only; unknown errors bubble to safe 500
            _translate(exc)
        return {"status": "created", "record": _attendance_item(record)}

    @router.post("/v1/attendance/clock-in", status_code=201)
    def clock_in_route(
        body: AttendanceClockInBody, request: Request
    ) -> dict[str, object]:
        try:
            session = _configured().clock_in(
                _identity(request), store_id=str(body.store_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "session": session}

    @router.post("/v1/attendance/clock-out")
    def clock_out_route(
        body: AttendanceClockOutBody, request: Request
    ) -> dict[str, object]:
        try:
            session = _configured().clock_out(
                _identity(request),
                store_id=str(body.store_id),
                break_minutes=body.break_minutes,
                early_leave_reason=body.early_leave_reason,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "finalized", "session": session}

    @router.get("/v1/attendance/today")
    def get_today_clock_route(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
    ) -> dict[str, object]:
        try:
            session = _configured().get_today_clock(
                _identity(request), store_id=str(store_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "session": session}

    @router.get("/v1/attendance")
    def list_attendance_route(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        month: Annotated[str, Query(pattern=_MONTH_PATTERN)],
        staff_id: Annotated[
            str | None, Query(alias="staffId", max_length=200)
        ] = None,
    ) -> dict[str, object]:
        try:
            items = _configured().list_attendance(
                _identity(request),
                store_id=str(store_id),
                month=month,
                staff_id=staff_id,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.post("/v1/staff-tasks", status_code=201)
    def create_staff_task_route(
        body: StaffTaskBody, request: Request
    ) -> dict[str, object]:
        try:
            item = _configured().create_staff_task(
                _identity(request),
                store_id=str(body.store_id),
                assignee_id=body.assignee_id,
                title=body.title,
                due_at=body.due_at,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/v1/staff-tasks")
    def list_staff_tasks_route(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        assignee_id: Annotated[
            str | None, Query(alias="assigneeId", max_length=200)
        ] = None,
    ) -> dict[str, object]:
        try:
            items = _configured().list_staff_tasks(
                _identity(request),
                store_id=str(store_id),
                assignee_id=assignee_id,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.patch("/v1/staff-tasks/{task_id}")
    def update_staff_task_route(
        task_id: UUID, body: StaffTaskStatusBody, request: Request
    ) -> dict[str, object]:
        try:
            item = _configured().update_staff_task(
                _identity(request), task_id=str(task_id), status=body.status
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "updated", "item": item}

    @router.post("/v1/labor/payslips", status_code=201)
    def create_payslip_route(body: PayslipBody, request: Request) -> dict[str, object]:
        try:
            slip = _configured().create_payslip(
                _identity(request),
                store_id=str(body.store_id),
                staff_id=body.staff_id,
                month=body.month,
                hourly_wage=body.hourly_wage,
                rate_set_ref=body.rate_set_ref,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": _payslip_item(slip, str(body.store_id))}

    @router.get("/v1/labor/payslips")
    def list_payslips_route(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        staff_id: Annotated[
            str | None, Query(alias="staffId", max_length=200)
        ] = None,
        month: Annotated[str | None, Query(pattern=_MONTH_PATTERN)] = None,
    ) -> dict[str, object]:
        try:
            items = _configured().list_payslips(
                _identity(request),
                store_id=str(store_id),
                staff_id=staff_id,
                month=month,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": _decode_payslip_rows(items)}

    @router.get("/v1/automation-inbox")
    def list_automation_inbox_route(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, object]:
        try:
            items = _configured().list_automation_inbox(
                _identity(request), store_id=str(store_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    return router
