"""Tenant/store/RBAC-scoped employee operations API and PostgreSQL service."""

from __future__ import annotations

import hmac
import json
import logging
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any, Literal, NoReturn, cast
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg import Connection, sql
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.record_attendance import (
    load_attendance_ledger,
    submit_work_session,
)
from src.application.use_cases.run_payroll import run_payroll
from src.domain.entities.attendance import AttendanceRecord, WorkSession
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.entities.payroll import PayrollInput, Payslip
from src.domain.entities.shift import Shift, TimeWindow
from src.domain.errors import InsufficientInputError, InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ActionRiskTier, Row, TenantScope, TriggerKind
from src.domain.services.attendance_classifier import classify
from src.domain.services.attendance_correction import (
    AttendanceCorrectionEvent,
    AttendanceCorrectionState,
    transition_attendance_correction,
)
from src.domain.services.labor_headcount import determine_regular_headcount
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.value_objects.approval import ApprovalContract, canonical_payload_hash
from src.domain.value_objects.manager import (
    CaseLifecycle,
    CaseOwnerKind,
    CaseSeverity,
    DataSourceMode,
    DeliveryEvidenceLevel,
    EffectCapability,
    NextActionKind,
    UserAttention,
)
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.manager_contracts import (
    FeatureEnvelopeDTO,
    FreshnessDTO,
    SourceEvidenceDTO,
)
from src.infrastructure.persistence.lab01_rules import (
    LAB01_REQUIREMENTS,
    ReviewedLab01Bundle,
    load_reviewed_lab01_bundle,
)
from src.infrastructure.persistence.manager_case_projector import PostgresFeatureCaseProjector
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger("storeos.api.operations")

ConnFactory = Callable[[], Connection]
Clock = Callable[[], datetime]
LabBundleLoader = Callable[[], ReviewedLab01Bundle]
_MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff", "auditor"})
_WRITE_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_TASK_UPDATE_ROLES = _WRITE_ROLES | {"staff"}
_INBOX_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_CLOCK_ROLES = frozenset({"staff"})
_KOREA_TIMEZONE = ZoneInfo("Asia/Seoul")
_DAILY_STATUS_FRESHNESS = timedelta(minutes=5)
_CORRECTION_FRESHNESS = timedelta(hours=24)
_LABOR_READ_ROLES = _WRITE_ROLES | {"staff"}
_Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
_IdempotencyKey = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=8, max_length=200)
]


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
    early_leave_reason: str | None = Field(default=None, alias="earlyLeaveReason", max_length=500)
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
    early_leave_reason: str | None = Field(default=None, alias="earlyLeaveReason", max_length=500)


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


class AttendanceCorrectionChangeDTO(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    actual_in: datetime | None = Field(default=None, alias="actualIn")
    actual_out: datetime | None = Field(default=None, alias="actualOut")
    break_minutes: int | None = Field(default=None, alias="breakMinutes", ge=0, le=1440)
    status: (
        Literal[
            "on_time",
            "late",
            "record_missing",
            "confirmed_absence",
            "sick_leave",
            "early_leave",
            "unscheduled",
        ]
        | None
    ) = None
    absence_reason: str | None = Field(default=None, alias="absenceReason", max_length=500)

    @model_validator(mode="after")
    def _is_bounded_and_aware(self) -> AttendanceCorrectionChangeDTO:
        if not self.model_dump(exclude_none=True):
            raise ValueError("at least one proposed attendance change is required")
        for value in (self.actual_in, self.actual_out):
            if value is not None and (value.tzinfo is None or value.utcoffset() is None):
                raise ValueError("attendance correction timestamps must include a timezone")
        if (
            self.actual_in is not None
            and self.actual_out is not None
            and self.actual_out <= self.actual_in
        ):
            raise ValueError("actualOut must be after actualIn")
        if self.status == "confirmed_absence" and not (self.absence_reason or "").strip():
            raise ValueError("confirmed absence requires a human-supplied reason")
        return self


def _bounded_refs(value: tuple[str, ...]) -> tuple[str, ...]:
    normalized = tuple(item.strip() for item in value)
    if any(not item or len(item) > 300 for item in normalized):
        raise ValueError("evidence refs must be non-empty and at most 300 characters")
    if len(set(normalized)) != len(normalized):
        raise ValueError("evidence refs must be unique")
    return normalized


class AttendanceCorrectionRequestBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    staff_id: str = Field(alias="staffId", min_length=1, max_length=200)
    original_attendance_id: UUID = Field(alias="originalAttendanceId")
    proposed_change: AttendanceCorrectionChangeDTO = Field(alias="proposedChange")
    reason: _Reason
    evidence_refs: tuple[str, ...] = Field(default=(), alias="evidenceRefs", max_length=20)
    idempotency_key: _IdempotencyKey = Field(alias="idempotencyKey")

    @field_validator("evidence_refs")
    @classmethod
    def _valid_evidence_refs(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _bounded_refs(value)


class AttendanceCorrectionDecisionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    expected_preview_hash: str = Field(alias="expectedPreviewHash", pattern=r"^[0-9a-f]{64}$")
    decision: Literal["approve", "reject"]
    reason: _Reason


class AttendanceCorrectionDisputeBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    reason: _Reason
    evidence_refs: tuple[str, ...] = Field(default=(), alias="evidenceRefs", max_length=20)

    @field_validator("evidence_refs")
    @classmethod
    def _valid_evidence_refs(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        return _bounded_refs(value)


class AttendanceCorrectionWithdrawBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    expected_version: int = Field(alias="expectedVersion", ge=1)
    reason: _Reason


class AttendanceCorrectionEventDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    sequence: int = Field(ge=1)
    event_type: AttendanceCorrectionEvent
    resulting_state: AttendanceCorrectionState
    actor_id: str
    actor_role: str
    reason: str
    evidence_refs: tuple[str, ...]
    decision_ref: str | None
    supersedes_event_id: UUID | None
    created_at: datetime


class AttendanceCorrectionDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    store_id: UUID
    staff_id: str
    original_attendance_id: UUID
    proposed_change: dict[str, object]
    reason: str
    evidence_refs: tuple[str, ...]
    payroll_impact: Literal[True]
    approval_contract: Literal[ApprovalContract.A2]
    preview_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    requested_by: str
    requested_role: str
    requested_at: datetime
    state: AttendanceCorrectionState
    version: int = Field(ge=1)
    events: tuple[AttendanceCorrectionEventDTO, ...]


def _attendance_correction_case_projection(
    identity: ProductIdentity,
    correction: AttendanceCorrectionDTO,
) -> FeatureCaseProjection:
    latest = correction.events[-1]
    return FeatureCaseProjection(
        tenant_id=identity.tenant_id,
        store_id=str(correction.store_id),
        feature_id="F04",
        primary_capability_id="peo02",
        source_type="attendance_correction",
        source_ref=f"attendance-correction:{correction.id}",
        goal_ref="goal:review-attendance-correction",
        title="출퇴근 정정 검토 필요",
        kind=ManagerCaseKind.DECISION,
        severity=CaseSeverity.URGENT,
        user_attention=UserAttention.DECISION,
        owner_kind=CaseOwnerKind.STORE_MANAGER,
        owner_ref="role:store_manager",
        observed_at=correction.requested_at,
        stale_after=max(
            latest.created_at + _CORRECTION_FRESHNESS,
            correction.requested_at + _CORRECTION_FRESHNESS,
        ),
        source_watermark=f"attendance-correction-v{correction.version}:{correction.state.value}",
        confidence=1.0,
        confidence_basis="immutable_a2_preview_and_append_only_events",
        data_source_mode=DataSourceMode.USER_INPUT,
        effect_capability=EffectCapability.INTERNAL_WRITE,
        canonical_refs=(
            f"attendance-correction:{correction.id}",
            f"attendance-record:{correction.original_attendance_id}",
        ),
        evidence_refs=correction.evidence_refs,
        next_check_at=latest.created_at + _CORRECTION_FRESHNESS,
        next_action_kind=NextActionKind.REVIEW,
        next_action_label="근태 정정 검토",
        next_action_role="store_manager",
        next_action_risk=ActionRiskTier.R4,
        next_action_approval_contract=correction.approval_contract,
        next_action_preview_hash=correction.preview_hash,
        next_action_expires_at=max(
            latest.created_at + _CORRECTION_FRESHNESS,
            correction.requested_at + _CORRECTION_FRESHNESS,
        ),
        contributing_capability_refs=(
            f"lab01:payroll-impact:{correction.id}",
        ),
    )


def _adapt(row: Row) -> Row:
    return {
        key: Jsonb(value) if isinstance(value, dict | list) else value for key, value in row.items()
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
        ).format(table=self._table(entity), columns=columns, placeholders=placeholders)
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

    def list_pending(self, scope: TenantScope, *, store_id: str | None = None) -> list[Row]:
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

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        now: Clock | None = None,
        lab01_bundle_loader: LabBundleLoader | None = None,
    ) -> None:
        self._connect = conn_factory
        self._now = now or (lambda: datetime.now(_KOREA_TIMEZONE))
        self._lab01_bundle_loader = lab01_bundle_loader or load_reviewed_lab01_bundle
        self._automation_inbox = PostgresAutomationInbox(conn_factory)
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)

    def _clock_now(self) -> datetime:
        current = self._now()
        if current.tzinfo is None or current.utcoffset() is None:
            raise InvalidValue("attendance clock must be timezone-aware")
        # Attendance work_date is a Korean business-day concept.  Normalize
        # injected UTC clocks too so clock-in, schedule lookup, and "today"
        # share the same date boundary.
        return current.astimezone(_KOREA_TIMEZONE)

    @staticmethod
    def _require_store_access(cur: Any, identity: ProductIdentity, store_id: str) -> None:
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
            str(row["store_id"]) for row in memberships if row["store_id"] is not None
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
                    self._require_active_store_member(cur, identity, store_id, identity.actor_id)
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
            raise OperationsConflict("an active or same-day clock session already exists") from exc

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
                    self._require_active_store_member(cur, identity, store_id, identity.actor_id)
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
                    elapsed_minutes = int((current - actual_in).total_seconds() // 60)
                    if break_minutes > elapsed_minutes:
                        raise InvalidValue("break duration exceeds the active session")
                    planned_start = row.get("planned_start")
                    planned_end = row.get("planned_end")
                    if (planned_start is None) != (planned_end is None):
                        raise InvalidValue("clock session has an incomplete planned window")
                    planned = (
                        TimeWindow(start_at=planned_start, end_at=planned_end)
                        if isinstance(planned_start, datetime) and isinstance(planned_end, datetime)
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
                    return _clock_session_item(dict(updated), attendance=_attendance_item(record))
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
                self._require_active_store_member(cur, identity, store_id, identity.actor_id)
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
                    attendance=(_attendance_row_item(dict(attendance)) if attendance else None),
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
                    self._require_active_store_member(cur, identity, store_id, effective_staff)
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

    def get_attendance_exceptions(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        date_from: date,
        date_to: date,
    ) -> FeatureEnvelopeDTO:
        """Return only deterministic attendance exceptions; normal rows stay folded."""
        self._require_role(identity, _WRITE_ROLES)
        if date_to < date_from or (date_to - date_from).days > 366:
            raise InvalidValue("attendance exception date range is invalid")
        as_of = self._clock_now()
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT attendance.*, session.source AS source_basis, "
                    "COALESCE(session.actual_out, session.actual_in, session.planned_start) "
                    "AS source_observed_at "
                    "FROM attendance_records attendance "
                    "LEFT JOIN LATERAL ("
                    "SELECT source, actual_out, actual_in, planned_start "
                    "FROM work_sessions candidate "
                    "WHERE candidate.tenant_id=attendance.tenant_id "
                    "AND candidate.store_id=attendance.store_id "
                    "AND candidate.staff_id=attendance.staff_id "
                    "AND candidate.work_date=attendance.work_date "
                    "ORDER BY COALESCE(candidate.actual_out, candidate.actual_in, "
                    "candidate.planned_start) DESC NULLS LAST, candidate.id LIMIT 1"
                    ") session ON TRUE "
                    "WHERE attendance.tenant_id=%s AND attendance.store_id=%s "
                    "AND attendance.work_date BETWEEN %s AND %s "
                    "AND attendance.status <> 'on_time' "
                    "ORDER BY attendance.work_date, attendance.staff_id, attendance.id",
                    (identity.tenant_id, store_id, date_from, date_to),
                )
                exceptions = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT count(*) AS count FROM attendance_records "
                    "WHERE tenant_id=%s AND store_id=%s AND work_date BETWEEN %s AND %s "
                    "AND status='on_time'",
                    (identity.tenant_id, store_id, date_from, date_to),
                )
                normal_row = cur.fetchone()
                correction_by_record: dict[str, Row] = {}
                record_ids = [str(row["id"]) for row in exceptions]
                if record_ids:
                    cur.execute(
                        "SELECT correction.*, latest.id AS latest_event_id, "
                        "latest.sequence AS correction_version, "
                        "latest.resulting_state AS correction_state, "
                        "latest.created_at AS correction_observed_at "
                        "FROM attendance_corrections correction "
                        "JOIN LATERAL (SELECT id,sequence,resulting_state,created_at "
                        "FROM attendance_correction_events event "
                        "WHERE event.tenant_id=correction.tenant_id "
                        "AND event.correction_id=correction.id "
                        "ORDER BY event.sequence DESC LIMIT 1) latest ON TRUE "
                        "WHERE correction.tenant_id=%s AND correction.store_id=%s "
                        "AND correction.original_attendance_id=ANY(%s::uuid[]) "
                        "ORDER BY correction.created_at DESC, correction.id",
                        (identity.tenant_id, store_id, record_ids),
                    )
                    for row in cur.fetchall():
                        key = str(row["original_attendance_id"])
                        correction_by_record.setdefault(key, dict(row))
        return _attendance_exception_envelope(
            store_id=store_id,
            date_from=date_from,
            date_to=date_to,
            exceptions=exceptions,
            correction_by_record=correction_by_record,
            normal_hidden_count=int(normal_row["count"] if normal_row else 0),
            as_of=as_of,
        )

    @staticmethod
    def _load_correction(
        cur: Any,
        *,
        tenant_id: str,
        correction_id: str,
        for_update: bool = False,
    ) -> tuple[Row, list[Row]]:
        if for_update:
            # The correction request is immutable and the app role deliberately
            # has no UPDATE privilege.  Serialize append-only event sequencing
            # without widening that table privilege.
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"{tenant_id}:attendance-correction:{correction_id}",),
            )
        cur.execute(
            "SELECT * FROM attendance_corrections WHERE tenant_id=%s AND id=%s",
            (tenant_id, correction_id),
        )
        correction = cur.fetchone()
        if correction is None:
            raise InvalidValue("attendance correction does not exist")
        cur.execute(
            "SELECT * FROM attendance_correction_events "
            "WHERE tenant_id=%s AND correction_id=%s ORDER BY sequence,id",
            (tenant_id, correction_id),
        )
        events = [dict(row) for row in cur.fetchall()]
        if not events:
            raise OperationsConflict("attendance correction has no event history")
        return dict(correction), events

    @staticmethod
    def _append_correction_event(
        cur: Any,
        *,
        correction: Row,
        events: list[Row],
        event_type: AttendanceCorrectionEvent,
        actor: ProductIdentity,
        reason: str,
        evidence_refs: tuple[str, ...] = (),
        decision_ref: str | None = None,
    ) -> None:
        previous = events[-1]
        current = AttendanceCorrectionState(str(previous["resulting_state"]))
        resulting = transition_attendance_correction(current, event_type)
        cur.execute(
            "INSERT INTO attendance_correction_events("
            "id,tenant_id,store_id,correction_id,sequence,event_type,resulting_state,"
            "actor_id,actor_role,reason,evidence_refs,decision_ref,supersedes_event_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                str(uuid4()),
                correction["tenant_id"],
                correction["store_id"],
                correction["id"],
                int(previous["sequence"]) + 1,
                event_type.value,
                resulting.value,
                actor.actor_id,
                actor.role,
                reason.strip(),
                list(evidence_refs),
                decision_ref,
                previous["id"],
            ),
        )

    def create_attendance_correction(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        staff_id: str,
        original_attendance_id: str,
        proposed_change: Mapping[str, object],
        reason: str,
        evidence_refs: tuple[str, ...],
        idempotency_key: str,
    ) -> AttendanceCorrectionDTO:
        self._require_role(identity, _LABOR_READ_ROLES)
        if identity.role == "staff" and identity.actor_id != staff_id:
            raise PermissionDenied("staff may request corrections only for themselves")
        normalized_change = dict(proposed_change)
        preview_hash = canonical_payload_hash(
            {
                "tenant_id": identity.tenant_id,
                "store_id": store_id,
                "staff_id": staff_id,
                "original_attendance_id": original_attendance_id,
                "proposed_change": normalized_change,
                "reason": reason.strip(),
                "evidence_refs": list(evidence_refs),
                "payroll_impact": True,
                "approval_contract": ApprovalContract.A2.value,
                "requested_by": identity.actor_id,
            }
        )
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                self._require_active_store_member(cur, identity, store_id, staff_id)
                cur.execute(
                    "SELECT id,staff_id FROM attendance_records "
                    "WHERE tenant_id=%s AND store_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, store_id, original_attendance_id),
                )
                original = cur.fetchone()
                if original is None or str(original["staff_id"]) != staff_id:
                    raise InvalidValue("original attendance record does not match the subject")
                cur.execute(
                    "SELECT correction.id,correction.idempotency_key "
                    "FROM attendance_corrections correction "
                    "JOIN LATERAL (SELECT resulting_state FROM attendance_correction_events event "
                    "WHERE event.tenant_id=correction.tenant_id "
                    "AND event.correction_id=correction.id "
                    "ORDER BY event.sequence DESC LIMIT 1) latest ON TRUE "
                    "WHERE correction.tenant_id=%s AND correction.store_id=%s "
                    "AND correction.original_attendance_id=%s "
                    "AND latest.resulting_state IN ('pending','disputed') "
                    "ORDER BY correction.created_at,correction.id LIMIT 1",
                    (identity.tenant_id, store_id, original_attendance_id),
                )
                open_correction = cur.fetchone()
                if (
                    open_correction is not None
                    and open_correction["idempotency_key"] != idempotency_key
                ):
                    raise OperationsConflict(
                        "an open correction already exists for this attendance record"
                    )
                correction_id = str(uuid4())
                cur.execute(
                    "INSERT INTO attendance_corrections("
                    "id,tenant_id,store_id,staff_id,original_attendance_id,proposed_change,"
                    "reason,evidence_refs,payroll_impact,approval_contract,preview_hash,"
                    "idempotency_key,requested_by,requested_role) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,true,'A2',%s,%s,%s,%s) "
                    "ON CONFLICT (tenant_id,idempotency_key) DO NOTHING RETURNING *",
                    (
                        correction_id,
                        identity.tenant_id,
                        store_id,
                        staff_id,
                        original_attendance_id,
                        Jsonb(normalized_change),
                        reason.strip(),
                        list(evidence_refs),
                        preview_hash,
                        idempotency_key,
                        identity.actor_id,
                        identity.role,
                    ),
                )
                inserted = cur.fetchone()
                if inserted is None:
                    cur.execute(
                        "SELECT * FROM attendance_corrections "
                        "WHERE tenant_id=%s AND idempotency_key=%s",
                        (identity.tenant_id, idempotency_key),
                    )
                    existing = cur.fetchone()
                    if existing is None or not hmac.compare_digest(
                        str(existing["preview_hash"]), preview_hash
                    ):
                        raise InvalidValue(
                            "attendance correction idempotency key was reused "
                            "with different content"
                        )
                    correction_id = str(existing["id"])
                else:
                    cur.execute(
                        "INSERT INTO attendance_correction_events("
                        "id,tenant_id,store_id,correction_id,sequence,event_type,"
                        "resulting_state,actor_id,actor_role,reason,evidence_refs) "
                        "VALUES (%s,%s,%s,%s,1,'requested','pending',%s,%s,%s,%s)",
                        (
                            str(uuid4()),
                            identity.tenant_id,
                            store_id,
                            correction_id,
                            identity.actor_id,
                            identity.role,
                            reason.strip(),
                            list(evidence_refs),
                        ),
                    )
                correction, events = self._load_correction(
                    cur, tenant_id=identity.tenant_id, correction_id=correction_id
                )
                result = _correction_dto(correction, events)
        self._case_projector.project(
            _attendance_correction_case_projection(identity, result),
            scope,
            actor_type="product_user",
            actor_ref=identity.actor_id,
        )
        return result

    def get_attendance_correction(
        self, identity: ProductIdentity, *, correction_id: str
    ) -> FeatureEnvelopeDTO:
        self._require_role(identity, _LABOR_READ_ROLES)
        as_of = self._clock_now()
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                correction, events = self._load_correction(
                    cur, tenant_id=identity.tenant_id, correction_id=correction_id
                )
                self._require_store_access(cur, identity, str(correction["store_id"]))
                if identity.role == "staff" and correction["staff_id"] != identity.actor_id:
                    raise PermissionDenied("staff may read only their own corrections")
                cur.execute(
                    "SELECT attendance.*,session.source AS source_basis,"
                    "session.planned_start AS source_planned_start,"
                    "session.planned_end AS source_planned_end,"
                    "session.actual_in AS source_actual_in,"
                    "session.actual_out AS source_actual_out,"
                    "session.break_minutes AS source_break_minutes,"
                    "COALESCE(session.actual_out,session.actual_in,session.planned_start) "
                    "AS source_observed_at FROM attendance_records attendance "
                    "LEFT JOIN LATERAL (SELECT source,planned_start,planned_end,actual_in,"
                    "actual_out,break_minutes FROM work_sessions candidate "
                    "WHERE candidate.tenant_id=attendance.tenant_id "
                    "AND candidate.store_id=attendance.store_id "
                    "AND candidate.staff_id=attendance.staff_id "
                    "AND candidate.work_date=attendance.work_date "
                    "ORDER BY COALESCE(candidate.actual_out,candidate.actual_in,"
                    "candidate.planned_start) DESC NULLS LAST,candidate.id LIMIT 1) "
                    "session ON TRUE WHERE attendance.tenant_id=%s "
                    "AND attendance.store_id=%s AND attendance.id=%s",
                    (
                        identity.tenant_id,
                        correction["store_id"],
                        correction["original_attendance_id"],
                    ),
                )
                original_record = cur.fetchone()
                if original_record is None:
                    raise OperationsConflict("attendance correction original record is missing")
        return _correction_envelope(
            _correction_dto(correction, events),
            original_record=dict(original_record),
            identity=identity,
            as_of=as_of,
        )

    def decide_attendance_correction(
        self,
        identity: ProductIdentity,
        *,
        correction_id: str,
        expected_version: int,
        expected_preview_hash: str,
        decision: Literal["approve", "reject"],
        reason: str,
    ) -> AttendanceCorrectionDTO:
        self._require_role(identity, _WRITE_ROLES)
        if decision not in {"approve", "reject"}:
            raise InvalidValue("attendance correction decision is invalid")
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                correction, events = self._load_correction(
                    cur,
                    tenant_id=identity.tenant_id,
                    correction_id=correction_id,
                    for_update=True,
                )
                self._require_store_access(cur, identity, str(correction["store_id"]))
                if identity.actor_id == correction["requested_by"]:
                    raise PermissionDenied("A2 attendance correction requires maker-checker review")
                if int(events[-1]["sequence"]) != expected_version:
                    raise OperationsConflict("attendance correction version conflict")
                if not hmac.compare_digest(str(correction["preview_hash"]), expected_preview_hash):
                    raise OperationsConflict("attendance correction preview changed")
                event = (
                    AttendanceCorrectionEvent.APPROVED
                    if decision == "approve"
                    else AttendanceCorrectionEvent.REJECTED
                )
                self._append_correction_event(
                    cur,
                    correction=correction,
                    events=events,
                    event_type=event,
                    actor=identity,
                    reason=reason,
                    decision_ref=f"a2:{expected_preview_hash}",
                )
                correction, events = self._load_correction(
                    cur, tenant_id=identity.tenant_id, correction_id=correction_id
                )
                result = _correction_dto(correction, events)
        decision_ref = f"state:attendance_correction_events:{result.events[-1].id}"
        self._case_projector.transition(
            _attendance_correction_case_projection(identity, result),
            scope,
            target=CaseLifecycle.RESOLVED,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=result.events[-1].created_at,
            evidence_refs=(decision_ref,),
            completion_attestation_ref=decision_ref,
        )
        return result

    def dispute_attendance_correction(
        self,
        identity: ProductIdentity,
        *,
        correction_id: str,
        expected_version: int,
        reason: str,
        evidence_refs: tuple[str, ...],
    ) -> AttendanceCorrectionDTO:
        self._require_role(identity, frozenset({"staff"}))
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                correction, events = self._load_correction(
                    cur,
                    tenant_id=identity.tenant_id,
                    correction_id=correction_id,
                    for_update=True,
                )
                self._require_store_access(cur, identity, str(correction["store_id"]))
                if correction["staff_id"] != identity.actor_id:
                    raise PermissionDenied("staff may dispute only their own correction")
                if int(events[-1]["sequence"]) != expected_version:
                    raise OperationsConflict("attendance correction version conflict")
                self._append_correction_event(
                    cur,
                    correction=correction,
                    events=events,
                    event_type=AttendanceCorrectionEvent.DISPUTED,
                    actor=identity,
                    reason=reason,
                    evidence_refs=evidence_refs,
                )
                correction, events = self._load_correction(
                    cur, tenant_id=identity.tenant_id, correction_id=correction_id
                )
                result = _correction_dto(correction, events)
        self._case_projector.transition(
            _attendance_correction_case_projection(identity, result),
            scope,
            target=CaseLifecycle.ASSESSING,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=result.events[-1].created_at,
            evidence_refs=evidence_refs,
            reopen_signal="attendance_correction_disputed",
        )
        return result

    def withdraw_attendance_correction(
        self,
        identity: ProductIdentity,
        *,
        correction_id: str,
        expected_version: int,
        reason: str,
    ) -> AttendanceCorrectionDTO:
        self._require_role(identity, _LABOR_READ_ROLES)
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                correction, events = self._load_correction(
                    cur,
                    tenant_id=identity.tenant_id,
                    correction_id=correction_id,
                    for_update=True,
                )
                self._require_store_access(cur, identity, str(correction["store_id"]))
                if correction["requested_by"] != identity.actor_id:
                    raise PermissionDenied("only the requester may withdraw a correction")
                if int(events[-1]["sequence"]) != expected_version:
                    raise OperationsConflict("attendance correction version conflict")
                self._append_correction_event(
                    cur,
                    correction=correction,
                    events=events,
                    event_type=AttendanceCorrectionEvent.WITHDRAWN,
                    actor=identity,
                    reason=reason,
                )
                correction, events = self._load_correction(
                    cur, tenant_id=identity.tenant_id, correction_id=correction_id
                )
                result = _correction_dto(correction, events)
        withdrawal_ref = f"state:attendance_correction_events:{result.events[-1].id}"
        self._case_projector.transition(
            _attendance_correction_case_projection(identity, result),
            scope,
            target=CaseLifecycle.RESOLVED,
            actor_type="product_user",
            actor_ref=identity.actor_id,
            occurred_at=result.events[-1].created_at,
            evidence_refs=(withdrawal_ref,),
            completion_attestation_ref=withdrawal_ref,
        )
        return result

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
                    self._require_active_store_member(cur, identity, store_id, effective_assignee)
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

    def get_daily_operation_status(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        business_date: date,
    ) -> FeatureEnvelopeDTO:
        """Project real task, attendance, and manual evidence without creating alerts."""
        self._require_role(identity, _READ_ROLES)
        as_of = self._clock_now()
        scope = _tenant_scope(identity.tenant_id)
        staff_clause = " AND assignee_id=%s" if identity.role == "staff" else ""
        attendance_staff_clause = " AND attendance.staff_id=%s" if identity.role == "staff" else ""
        manual_staff_clause = " AND submitted_by::text=%s" if identity.role == "staff" else ""
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                task_params: list[object] = [identity.tenant_id, store_id, business_date]
                attendance_params: list[object] = [
                    identity.tenant_id,
                    store_id,
                    business_date,
                ]
                manual_params: list[object] = [
                    identity.tenant_id,
                    store_id,
                    business_date,
                ]
                if identity.role == "staff":
                    task_params.append(identity.actor_id)
                    attendance_params.append(identity.actor_id)
                    manual_params.append(identity.actor_id)
                cur.execute(
                    "SELECT id, assignee_id, title, status, evidence_ref, due_at "
                    "FROM staff_tasks WHERE tenant_id=%s AND store_id=%s "
                    "AND (due_at AT TIME ZONE 'Asia/Seoul')::date=%s"
                    f"{staff_clause} ORDER BY due_at, id",
                    task_params,
                )
                tasks = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT attendance.*, COALESCE(session.source, 'self_report') "
                    "AS source_basis, "
                    "COALESCE(session.actual_out, session.actual_in, session.planned_start) "
                    "AS source_observed_at "
                    "FROM attendance_records attendance "
                    "LEFT JOIN LATERAL ("
                    "SELECT source, actual_out, actual_in, planned_start "
                    "FROM work_sessions candidate "
                    "WHERE candidate.tenant_id=attendance.tenant_id "
                    "AND candidate.store_id=attendance.store_id "
                    "AND candidate.staff_id=attendance.staff_id "
                    "AND candidate.work_date=attendance.work_date "
                    "ORDER BY COALESCE(candidate.actual_out, candidate.actual_in, "
                    "candidate.planned_start) DESC NULLS LAST, candidate.id LIMIT 1"
                    ") session ON TRUE "
                    "WHERE attendance.tenant_id=%s "
                    "AND attendance.store_id=%s AND attendance.work_date=%s"
                    f"{attendance_staff_clause} ORDER BY attendance.staff_id, attendance.id",
                    attendance_params,
                )
                attendance = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT id, manual_id, submitted_by, captured_at, received_at, status "
                    "FROM manual_checks WHERE tenant_id=%s AND store_id=%s "
                    "AND (captured_at AT TIME ZONE 'Asia/Seoul')::date=%s"
                    f"{manual_staff_clause} ORDER BY captured_at, id",
                    manual_params,
                )
                manual_checks = [dict(row) for row in cur.fetchall()]

        return _daily_operation_envelope(
            store_id=store_id,
            business_date=business_date,
            tasks=tasks,
            attendance=attendance,
            manual_checks=manual_checks,
            as_of=as_of,
        )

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
                    self._require_active_store_member(cur, identity, store_id, effective_staff)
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

    def get_payroll_close(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        month: str,
    ) -> FeatureEnvelopeDTO:
        """Project payroll-review readiness without asserting pay or legal completion."""
        self._require_role(identity, _WRITE_ROLES)
        start, end = _month_bounds(month)
        as_of = self._clock_now()
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT attendance.*, session.source AS source_basis, "
                    "COALESCE(session.actual_out,session.actual_in,session.planned_start) "
                    "AS source_observed_at "
                    "FROM attendance_records attendance "
                    "LEFT JOIN LATERAL (SELECT source,actual_out,actual_in,planned_start "
                    "FROM work_sessions candidate "
                    "WHERE candidate.tenant_id=attendance.tenant_id "
                    "AND candidate.store_id=attendance.store_id "
                    "AND candidate.staff_id=attendance.staff_id "
                    "AND candidate.work_date=attendance.work_date "
                    "ORDER BY COALESCE(candidate.actual_out,candidate.actual_in,"
                    "candidate.planned_start) DESC NULLS LAST,candidate.id LIMIT 1) "
                    "session ON TRUE WHERE attendance.tenant_id=%s "
                    "AND attendance.store_id=%s AND attendance.work_date >= %s "
                    "AND attendance.work_date < %s "
                    "ORDER BY attendance.work_date,attendance.staff_id,attendance.id",
                    (identity.tenant_id, store_id, start, end),
                )
                attendance = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT correction.*,latest.id AS latest_event_id,"
                    "latest.sequence AS correction_version,"
                    "latest.resulting_state AS correction_state,"
                    "latest.created_at AS correction_observed_at "
                    "FROM attendance_corrections correction "
                    "JOIN attendance_records attendance "
                    "ON attendance.tenant_id=correction.tenant_id "
                    "AND attendance.store_id=correction.store_id "
                    "AND attendance.id=correction.original_attendance_id "
                    "JOIN LATERAL (SELECT id,sequence,resulting_state,created_at "
                    "FROM attendance_correction_events event "
                    "WHERE event.tenant_id=correction.tenant_id "
                    "AND event.correction_id=correction.id "
                    "ORDER BY event.sequence DESC LIMIT 1) latest ON TRUE "
                    "WHERE correction.tenant_id=%s AND correction.store_id=%s "
                    "AND attendance.work_date >= %s AND attendance.work_date < %s "
                    "ORDER BY correction.created_at,correction.id",
                    (identity.tenant_id, store_id, start, end),
                )
                corrections = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT * FROM payslips WHERE tenant_id=%s AND store_id=%s "
                    "AND month=%s ORDER BY staff_id,id",
                    (identity.tenant_id, store_id, month),
                )
                payslips = [dict(row) for row in cur.fetchall()]
                cur.execute(
                    "SELECT * FROM labor_rate_set WHERE (tenant_id=%s OR tenant_id IS NULL) "
                    "AND review_status='approved' AND effective_from::date <= %s "
                    "AND COALESCE(effective_to,'9999-12-31')::date >= %s "
                    "ORDER BY (tenant_id IS NOT NULL) DESC,effective_from DESC,id LIMIT 1",
                    (identity.tenant_id, end - timedelta(days=1), start),
                )
                rate_row = cur.fetchone()
                cur.execute(
                    "SELECT id,reviewed_at,approval_file_sha256,review_target_sha256,"
                    "reviewer_key_id,reviewed_by FROM holiday_calendar "
                    "WHERE (tenant_id=%s OR tenant_id IS NULL) AND review_status='approved' "
                    "AND calendar_date >= %s AND calendar_date < %s "
                    "ORDER BY (tenant_id IS NOT NULL) DESC,calendar_date,id",
                    (
                        identity.tenant_id,
                        date(start.year, 1, 1),
                        date(start.year + 1, 1, 1),
                    ),
                )
                holiday_rows = [dict(row) for row in cur.fetchall()]
        try:
            reviewed_bundle = self._lab01_bundle_loader()
            signed_requirements = {requirement: True for requirement in LAB01_REQUIREMENTS}
        except Exception as exc:  # verifier/keyring failure is a blocked product state
            # fail-closed는 유지하되 원인 타입은 남긴다 — '아직 미서명'과 '검증기/키링 장애'를
            # 운영에서 구분하기 위함(진단 #18). PII 없음(예외 타입명만).
            _log.warning(
                "lab01 reviewed bundle unavailable (%s) — payroll close stays blocked",
                type(exc).__name__,
            )
            reviewed_bundle = None
            signed_requirements = {requirement: False for requirement in LAB01_REQUIREMENTS}
        return _payroll_close_envelope(
            store_id=store_id,
            month=month,
            attendance=attendance,
            corrections=corrections,
            payslips=payslips,
            rate_row=dict(rate_row) if rate_row is not None else None,
            holiday_rows=holiday_rows,
            signed_requirements=signed_requirements,
            signed_review_target_sha256=(
                reviewed_bundle.review_target_sha256 if reviewed_bundle is not None else None
            ),
            signed_approval_file_sha256=(
                reviewed_bundle.approval_file_sha256 if reviewed_bundle is not None else None
            ),
            signed_reviewer_key_id=(
                reviewed_bundle.reviewer_key_id if reviewed_bundle is not None else None
            ),
            signed_reviewed_by=(
                reviewed_bundle.reviewed_by if reviewed_bundle is not None else None
            ),
            as_of=as_of,
        )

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

    def list_automation_inbox(self, identity: ProductIdentity, *, store_id: str) -> list[Row]:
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


def _correction_dto(correction: Row, events: list[Row]) -> AttendanceCorrectionDTO:
    projected_events = tuple(
        AttendanceCorrectionEventDTO(
            id=row["id"],
            sequence=int(row["sequence"]),
            event_type=AttendanceCorrectionEvent(str(row["event_type"])),
            resulting_state=AttendanceCorrectionState(str(row["resulting_state"])),
            actor_id=str(row["actor_id"]),
            actor_role=str(row["actor_role"]),
            reason=str(row["reason"]),
            evidence_refs=tuple(row.get("evidence_refs") or ()),
            decision_ref=(str(row["decision_ref"]) if row.get("decision_ref") else None),
            supersedes_event_id=row.get("supersedes_event_id"),
            created_at=row["created_at"],
        )
        for row in events
    )
    latest = projected_events[-1]
    change = correction["proposed_change"]
    if not isinstance(change, dict):
        raise OperationsConflict("attendance correction payload is not an object")
    return AttendanceCorrectionDTO(
        id=correction["id"],
        store_id=correction["store_id"],
        staff_id=str(correction["staff_id"]),
        original_attendance_id=correction["original_attendance_id"],
        proposed_change=dict(change),
        reason=str(correction["reason"]),
        evidence_refs=tuple(correction.get("evidence_refs") or ()),
        payroll_impact=True,
        approval_contract=ApprovalContract.A2,
        preview_hash=str(correction["preview_hash"]),
        requested_by=str(correction["requested_by"]),
        requested_role=str(correction["requested_role"]),
        requested_at=correction["created_at"],
        state=latest.resulting_state,
        version=latest.sequence,
        events=projected_events,
    )


def _correction_envelope(
    correction: AttendanceCorrectionDTO,
    *,
    original_record: Row,
    identity: ProductIdentity,
    as_of: datetime,
) -> FeatureEnvelopeDTO:
    latest = correction.events[-1]
    stale_after = latest.created_at + _CORRECTION_FRESHNESS
    correction_evidence = SourceEvidenceDTO(
        source_ref=f"state:attendance_correction_events:{latest.id}",
        source_mode=DataSourceMode.USER_INPUT,
        observed_at=latest.created_at,
        watermark=f"{correction.version}:{correction.state.value}",
        freshness=FreshnessDTO(
            source_mode=DataSourceMode.USER_INPUT,
            observed_at=latest.created_at,
            watermark=f"{correction.version}:{correction.state.value}",
            stale_after=stale_after,
            is_stale=as_of > stale_after,
            completeness_ratio=1,
        ),
    )
    original_observed = original_record.get("source_observed_at")
    original_evidence = _daily_source_evidence(
        source_ref=f"state:attendance_records:{correction.original_attendance_id}",
        mode=_attendance_source_mode(original_record),
        watermark=f"{original_record['work_date']}:{original_record['status']}",
        observed_at=original_observed if isinstance(original_observed, datetime) else None,
        as_of=as_of,
        missing_fields=(() if isinstance(original_observed, datetime) else ("source_observed_at",)),
    )
    actions: tuple[str, ...] = ()
    if identity.role == "staff":
        if correction.state in {
            AttendanceCorrectionState.APPROVED,
            AttendanceCorrectionState.REJECTED,
        }:
            actions = ("dispute",)
        elif (
            correction.state is AttendanceCorrectionState.PENDING
            and correction.requested_by == identity.actor_id
        ):
            actions = ("withdraw",)
    elif correction.state in {
        AttendanceCorrectionState.PENDING,
        AttendanceCorrectionState.DISPUTED,
    }:
        actions = ("record_a2_decision",)
    return FeatureEnvelopeDTO(
        data={
            "correction": correction.model_dump(mode="json"),
            "original_record": {
                "record_ref": f"state:attendance_records:{correction.original_attendance_id}",
                **_attendance_row_item(original_record),
                "planned_start": original_record.get("source_planned_start"),
                "planned_end": original_record.get("source_planned_end"),
                "actual_in": original_record.get("source_actual_in"),
                "actual_out": original_record.get("source_actual_out"),
                "break_minutes": int(original_record.get("source_break_minutes") or 0),
            },
            "original_record_mutated": False,
            "external_effect": False,
            "completion_language": "출퇴근 예외 검토 중",
            "forbidden_claims": (
                "employee_fault_confirmed",
                "payroll_finalized",
                "payment_completed",
            ),
        },
        primary_capability_id="peo02",
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=_aggregate_source_mode([original_evidence, correction_evidence]),
        source_evidence=(original_evidence, correction_evidence),
        effect_capability=EffectCapability.INTERNAL_WRITE,
        available_actions=actions,
        projection_as_of=as_of,
    )


_ATTENDANCE_EXCEPTION_TYPE = {
    "record_missing": "missing_in_or_record",
    "confirmed_absence": "confirmed_absence",
    "late": "late",
    "early_leave": "early",
    "sick_leave": "sick_leave",
    "unscheduled": "unmatched",
}


def _aggregate_source_mode(evidence: list[SourceEvidenceDTO]) -> DataSourceMode:
    modes = {item.source_mode for item in evidence}
    if not modes:
        return DataSourceMode.LIVE
    return next(iter(modes)) if len(modes) == 1 else DataSourceMode.MIXED


def _attendance_exception_envelope(
    *,
    store_id: str,
    date_from: date,
    date_to: date,
    exceptions: list[Row],
    correction_by_record: Mapping[str, Row],
    normal_hidden_count: int,
    as_of: datetime,
) -> FeatureEnvelopeDTO:
    items: list[Row] = []
    evidence: list[SourceEvidenceDTO] = []
    for row in exceptions:
        record_id = str(row["id"])
        correction = correction_by_record.get(record_id)
        items.append(
            {
                "record_ref": f"state:attendance_records:{record_id}",
                "work_date": row["work_date"],
                "staff_id": row["staff_id"],
                "type": _ATTENDANCE_EXCEPTION_TYPE.get(str(row["status"]), "unmatched"),
                "status": row["status"],
                "deterministic_basis": {
                    "rule_ref": row.get("rule_ref"),
                    "late_minutes": int(row.get("late_minutes") or 0),
                    "early_minutes": int(row.get("early_minutes") or 0),
                    "planned_hours": float(row.get("planned_hours") or 0),
                    "worked_hours": float(row.get("worked_hours") or 0),
                },
                "payroll_impact": row["status"] != "unscheduled",
                "employee_fault_confirmed": False,
                "correction": (
                    None
                    if correction is None
                    else {
                        "id": str(correction["id"]),
                        "state": correction["correction_state"],
                        "version": int(correction["correction_version"]),
                        "approval_contract": "A2",
                    }
                ),
            }
        )
        observed_at = row.get("source_observed_at")
        evidence.append(
            _daily_source_evidence(
                source_ref=f"state:attendance_records:{record_id}",
                mode=_attendance_source_mode(row),
                watermark=f"{row['work_date']}:{row['status']}",
                observed_at=observed_at if isinstance(observed_at, datetime) else None,
                as_of=as_of,
                missing_fields=(
                    () if isinstance(observed_at, datetime) else ("source_observed_at",)
                ),
            )
        )
        if correction is not None:
            correction_observed = correction.get("correction_observed_at")
            evidence.append(
                _daily_source_evidence(
                    source_ref=(
                        f"state:attendance_correction_events:{correction['latest_event_id']}"
                    ),
                    mode=DataSourceMode.USER_INPUT,
                    watermark=(
                        f"{correction['correction_version']}:{correction['correction_state']}"
                    ),
                    observed_at=(
                        correction_observed if isinstance(correction_observed, datetime) else None
                    ),
                    as_of=as_of,
                    missing_fields=(
                        () if isinstance(correction_observed, datetime) else ("source_observed_at",)
                    ),
                )
            )
    return FeatureEnvelopeDTO(
        data={
            "store_id": store_id,
            "date_from": date_from,
            "date_to": date_to,
            "exceptions": items,
            "exception_counts": dict(Counter(item["type"] for item in items)),
            "normal_hidden_count": normal_hidden_count,
            "normal_records_folded": True,
            "employee_fault_inference": False,
        },
        primary_capability_id="peo02",
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=_aggregate_source_mode(evidence),
        source_evidence=tuple(evidence),
        effect_capability=EffectCapability.INTERNAL_WRITE,
        available_actions=("request_a2_correction",),
        projection_as_of=as_of,
    )


def _rule_source_evidence(
    *,
    source_ref: str,
    row: Row | None,
    watermark: str | None,
    valid_until: date | None,
    as_of: datetime,
    complete: bool,
) -> SourceEvidenceDTO:
    observed = row.get("reviewed_at") if row is not None else None
    observed_at = observed if isinstance(observed, datetime) else as_of
    stale_after = (
        datetime.combine(valid_until + timedelta(days=1), time.min, tzinfo=_KOREA_TIMEZONE)
        if valid_until is not None
        else as_of
    )
    missing = () if complete and isinstance(observed, datetime) else ("verified_provenance",)
    return SourceEvidenceDTO(
        source_ref=source_ref,
        source_mode=DataSourceMode.MANUAL_ATTESTATION,
        observed_at=observed_at,
        watermark=watermark,
        freshness=FreshnessDTO(
            source_mode=DataSourceMode.MANUAL_ATTESTATION,
            observed_at=observed_at,
            watermark=watermark,
            stale_after=stale_after,
            is_stale=bool(missing) or as_of > stale_after,
            missing_fields=missing,
            completeness_ratio=1 if not missing else 0,
        ),
    )


def _payroll_close_envelope(
    *,
    store_id: str,
    month: str,
    attendance: list[Row],
    corrections: list[Row],
    payslips: list[Row],
    rate_row: Row | None,
    holiday_rows: list[Row],
    signed_requirements: Mapping[str, bool],
    as_of: datetime,
    signed_review_target_sha256: str | None = None,
    signed_approval_file_sha256: str | None = None,
    signed_reviewer_key_id: str | None = None,
    signed_reviewed_by: str | None = None,
) -> FeatureEnvelopeDTO:
    requirement_status = {
        requirement: signed_requirements.get(requirement) is True
        for requirement in sorted(LAB01_REQUIREMENTS)
    }
    rate_target = str(rate_row.get("review_target_sha256") or "") if rate_row else ""
    rate_approval = str(rate_row.get("approval_file_sha256") or "") if rate_row else ""
    holiday_targets = {str(row.get("review_target_sha256") or "") for row in holiday_rows}
    holiday_approvals = {str(row.get("approval_file_sha256") or "") for row in holiday_rows}
    holiday_reviewer_keys = {str(row.get("reviewer_key_id") or "") for row in holiday_rows}
    holiday_reviewers = {str(row.get("reviewed_by") or "") for row in holiday_rows}
    persisted_rules_ready = bool(
        rate_row
        and signed_review_target_sha256
        and signed_approval_file_sha256
        and signed_reviewer_key_id
        and signed_reviewed_by
        and rate_target == signed_review_target_sha256
        and rate_approval == signed_approval_file_sha256
        and str(rate_row.get("reviewer_key_id") or "") == signed_reviewer_key_id
        and str(rate_row.get("reviewed_by") or "") == signed_reviewed_by
        and holiday_rows
        and holiday_targets == {signed_review_target_sha256}
        and holiday_approvals == {signed_approval_file_sha256}
        and holiday_reviewer_keys == {signed_reviewer_key_id}
        and holiday_reviewers == {signed_reviewed_by}
    )
    expert_ready = all(requirement_status.values()) and persisted_rules_ready
    unresolved = [row for row in corrections if row["correction_state"] in {"pending", "disputed"}]
    approved_corrections = [row for row in corrections if row["correction_state"] == "approved"]
    # ponytail: legacy payslips do not persist correction refs. Keep their amounts
    # hidden after any approved correction until versioned provenance is added.
    approved_corrections_unproven = bool(approved_corrections and payslips)
    amounts_exposable = expert_ready and not approved_corrections_unproven
    attendance_status_counts = dict(Counter(str(row["status"]) for row in attendance))
    attendance_watermark = canonical_payload_hash(
        {
            "store_id": store_id,
            "month": month,
            "records": [
                {
                    "id": str(row["id"]),
                    "work_date": str(row["work_date"]),
                    "staff_id": str(row["staff_id"]),
                    "status": str(row["status"]),
                    "source_observed_at": (
                        row["source_observed_at"].isoformat()
                        if isinstance(row.get("source_observed_at"), datetime)
                        else None
                    ),
                }
                for row in attendance
            ],
            "corrections": [
                {
                    "id": str(row["id"]),
                    "version": int(row["correction_version"]),
                    "state": str(row["correction_state"]),
                }
                for row in corrections
            ],
        }
    )
    rate_version = (
        f"{rate_row['effective_from']}:{rate_row.get('effective_to') or 'open'}"
        if rate_row
        else None
    )
    attendance_refs_by_staff: dict[str, list[str]] = {}
    for record in attendance:
        attendance_refs_by_staff.setdefault(str(record["staff_id"]), []).append(
            f"state:attendance_records:{record['id']}"
        )
    correction_refs_by_staff: dict[str, list[str]] = {}
    for correction in corrections:
        correction_refs_by_staff.setdefault(str(correction["staff_id"]), []).append(
            f"state:attendance_corrections:{correction['id']}"
        )
    safe_drafts: list[Row] = []
    for row in _decode_payslip_rows(payslips):
        staff_id = str(row["staff_id"])
        review_status = (
            "blocked_correction_recalculation_required"
            if approved_corrections_unproven
            else (
                "independent_review_verified"
                if expert_ready
                else "blocked_pending_independent_review"
            )
        )
        common: Row = {
            "id": str(row["id"]),
            "staff_id": staff_id,
            "month": row["month"],
            "draft": True,
            "external_effect": False,
            "rate_set_version": rate_version,
            "review_status": review_status,
            "calculation_scope": "deterministic_payroll_review_draft",
            "source_record_refs": tuple(attendance_refs_by_staff.get(staff_id, ())),
            "correction_refs": tuple(correction_refs_by_staff.get(staff_id, ())),
            "warnings": tuple(
                warning
                for condition, warning in (
                    (
                        any(str(item["staff_id"]) == staff_id for item in unresolved),
                        "attendance_correction_unresolved",
                    ),
                    (
                        any(str(item["staff_id"]) == staff_id for item in approved_corrections),
                        "approved_correction_not_bound_to_this_draft",
                    ),
                )
                if condition
            ),
        }
        if amounts_exposable:
            common.update(
                items=row.get("items"),
                deductions=row.get("deductions"),
                gross=row.get("gross"),
                net=row.get("net"),
                rule_ref=row.get("rule_ref"),
            )
        safe_drafts.append(common)

    evidence: list[SourceEvidenceDTO] = []
    observed_attendance = [
        value
        for row in attendance
        if isinstance((value := row.get("source_observed_at")), datetime)
    ]
    if attendance:
        attendance_modes = {_attendance_source_mode(row) for row in attendance}
        attendance_mode = (
            next(iter(attendance_modes)) if len(attendance_modes) == 1 else DataSourceMode.MIXED
        )
        evidence.append(
            _daily_source_evidence(
                source_ref=f"state:attendance_records:{store_id}:{month}",
                mode=attendance_mode,
                watermark=attendance_watermark,
                observed_at=max(observed_attendance) if observed_attendance else None,
                as_of=as_of,
                missing_fields=(
                    () if len(observed_attendance) == len(attendance) else ("source_observed_at",)
                ),
            )
        )
    if corrections:
        correction_times = [
            row["correction_observed_at"]
            for row in corrections
            if isinstance(row.get("correction_observed_at"), datetime)
        ]
        evidence.append(
            _daily_source_evidence(
                source_ref=f"state:attendance_corrections:{store_id}:{month}",
                mode=DataSourceMode.USER_INPUT,
                watermark=canonical_payload_hash(
                    {
                        str(row["id"]): [
                            int(row["correction_version"]),
                            str(row["correction_state"]),
                        ]
                        for row in corrections
                    }
                ),
                observed_at=max(correction_times) if correction_times else None,
                as_of=as_of,
                missing_fields=(() if correction_times else ("source_observed_at",)),
            )
        )
    if payslips:
        evidence.append(
            _daily_source_evidence(
                source_ref=f"state:payslips:{store_id}:{month}",
                mode=DataSourceMode.LIVE,
                watermark=canonical_payload_hash(
                    {"draft_ids": [str(row["id"]) for row in payslips]}
                ),
                observed_at=None,
                as_of=as_of,
                missing_fields=("source_observed_at",),
            )
        )
    valid_until: date | None = None
    if rate_row and rate_row.get("effective_to"):
        try:
            valid_until = date.fromisoformat(str(rate_row["effective_to"]))
        except ValueError:
            valid_until = None
    evidence.append(
        _rule_source_evidence(
            source_ref="rule:labor_rate_set",
            row=rate_row,
            watermark=rate_version,
            valid_until=valid_until,
            as_of=as_of,
            complete=expert_ready,
        )
    )
    holiday_row = max(
        holiday_rows,
        key=lambda row: row.get("reviewed_at") or datetime.min.replace(tzinfo=_KOREA_TIMEZONE),
        default=None,
    )
    evidence.append(
        _rule_source_evidence(
            source_ref="rule:holiday_calendar",
            row=holiday_row,
            watermark=rate_target or None,
            valid_until=valid_until,
            as_of=as_of,
            complete=expert_ready,
        )
    )

    blockers: list[str] = []
    if not all(requirement_status.values()):
        blockers.append("independent_lab01_ed25519_review_missing_or_invalid")
    if not persisted_rules_ready:
        blockers.append("approved_rate_or_holiday_provenance_missing")
    if unresolved:
        blockers.append("attendance_corrections_unresolved")
    if approved_corrections_unproven:
        blockers.append("approved_correction_not_bound_to_payroll_draft")
    if not expert_ready:
        state = "blocked_pending_independent_review"
        completion_language = "전문가 검수 대기"
    elif unresolved:
        state = "needs_attendance_review"
        completion_language = "출퇴근 예외 검토 중"
    elif approved_corrections_unproven:
        state = "blocked_recalculation_required"
        completion_language = "승인된 정정 반영 초안 재생성 필요"
    elif not safe_drafts:
        state = "not_prepared"
        completion_language = "급여 검토용 초안 미준비"
    else:
        state = "ready_for_human_review"
        completion_language = "급여 검토용 초안 준비"
    actions = tuple(
        action
        for condition, action in (
            (bool(unresolved), "resolve_attendance_corrections"),
            (approved_corrections_unproven, "regenerate_payroll_review_draft"),
            (not expert_ready, "obtain_independent_expert_review"),
        )
        if condition
    )
    return FeatureEnvelopeDTO(
        data={
            "store_id": store_id,
            "month": month,
            "state": state,
            "completion_language": completion_language,
            "attendance_watermark": attendance_watermark,
            "attendance_exception_counts": {
                key: value for key, value in attendance_status_counts.items() if key != "on_time"
            },
            "normal_attendance_hidden_count": attendance_status_counts.get("on_time", 0),
            "correction_counts": dict(Counter(str(row["correction_state"]) for row in corrections)),
            "unresolved_refs": tuple(str(row["id"]) for row in unresolved),
            "approved_correction_refs": tuple(str(row["id"]) for row in approved_corrections),
            "approved_corrections_applied_to_draft": (False if approved_corrections else None),
            "rate_set_version": rate_version,
            "holiday_calendar_version": rate_target if persisted_rules_ready else None,
            "drafts": safe_drafts,
            "draft": True,
            "external_effect": False,
            "payment_or_filing_performed": False,
            "expert_readiness": {
                "status": "verified" if expert_ready else "pending",
                "independent_expert_signoff": expert_ready,
                "requirements": requirement_status,
                "persisted_rule_provenance_matches": persisted_rules_ready,
                "review_target_sha256": rate_target if expert_ready else None,
                "approval_file_sha256": rate_approval if expert_ready else None,
                "reviewer_key_id": (
                    str(rate_row.get("reviewer_key_id")) if expert_ready and rate_row else None
                ),
            },
            "blockers": tuple(blockers),
            "forbidden_claims": (
                "payroll_finalized",
                "payment_completed",
                "leave_or_severance_eligibility_finalized",
                "legal_judgment_completed",
            ),
        },
        primary_capability_id="lab01",
        contributing_capability_refs=(("peo02",) if attendance else ()),
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=_aggregate_source_mode(evidence),
        source_evidence=tuple(evidence),
        effect_capability=(
            EffectCapability.READ_ONLY
            if expert_ready and not approved_corrections_unproven
            else EffectCapability.BLOCKED
        ),
        available_actions=actions,
        projection_as_of=as_of,
    )


def _daily_operation_envelope(
    *,
    store_id: str,
    business_date: date,
    tasks: list[Row],
    attendance: list[Row],
    manual_checks: list[Row],
    as_of: datetime,
) -> FeatureEnvelopeDTO:
    task_items = [
        {
            "id": str(row["id"]),
            "assignee_id": row["assignee_id"],
            "title": row["title"],
            "status": row["status"],
            "evidence_ref": row.get("evidence_ref"),
            "due_at": row.get("due_at"),
        }
        for row in tasks
    ]
    attendance_items = [
        {
            "id": str(row["id"]),
            "staff_id": row["staff_id"],
            "work_date": row["work_date"],
            # Preserve the canonical fact. In particular, record_missing is not absence.
            "status": row["status"],
            "late_minutes": int(row.get("late_minutes") or 0),
            "early_minutes": int(row.get("early_minutes") or 0),
            "source_mode": _attendance_source_mode(row).value,
        }
        for row in attendance
    ]
    manual_items = [
        {
            "id": str(row["id"]),
            "manual_id": row.get("manual_id"),
            "submitted_by": str(row["submitted_by"]) if row.get("submitted_by") else None,
            "captured_at": row["captured_at"],
            "status": row["status"],
        }
        for row in manual_checks
    ]

    exceptions: list[dict[str, object]] = []
    exceptions.extend(
        {
            "kind": "staff_task_missing",
            "source_ref": f"state:staff_tasks:{row['id']}",
            "status": row["status"],
        }
        for row in tasks
        if row["status"] != "done"
        and isinstance(row.get("due_at"), datetime)
        and row["due_at"] <= as_of
    )
    attendance_exception_kinds = {
        "record_missing": "attendance_record_missing",
        "confirmed_absence": "attendance_confirmed_absence",
        "late": "attendance_late",
        "early_leave": "attendance_early_leave",
    }
    exceptions.extend(
        {
            "kind": attendance_exception_kinds[str(row["status"])],
            "source_ref": f"state:attendance_records:{row['id']}",
            "status": row["status"],
        }
        for row in attendance
        if str(row["status"]) in attendance_exception_kinds
    )
    exceptions.extend(
        {
            "kind": "manual_check_incomplete",
            "source_ref": f"state:manual_checks:{row['id']}",
            "status": row["status"],
        }
        for row in manual_checks
        if row["status"] in {"FAIL", "INVALID"}
    )

    evidence: list[SourceEvidenceDTO] = []
    for row in tasks:
        evidence.append(
            _daily_source_evidence(
                source_ref=f"state:staff_tasks:{row['id']}",
                mode=DataSourceMode.USER_INPUT,
                watermark=f"{row['status']}:{row.get('due_at') or ''}",
                observed_at=None,
                as_of=as_of,
                missing_fields=("source_observed_at",),
            )
        )
    for row in attendance:
        mode = _attendance_source_mode(row)
        evidence.append(
            _daily_source_evidence(
                source_ref=f"state:attendance_records:{row['id']}",
                mode=mode,
                watermark=f"{row['work_date']}:{row['status']}",
                observed_at=row.get("source_observed_at"),
                as_of=as_of,
                missing_fields=(
                    () if row.get("source_observed_at") is not None else ("source_observed_at",)
                ),
            )
        )
    for row in manual_checks:
        evidence.append(
            _daily_source_evidence(
                source_ref=f"state:manual_checks:{row['id']}",
                mode=DataSourceMode.USER_INPUT,
                watermark=f"{row['status']}:{row['received_at']}",
                observed_at=row["received_at"],
                as_of=as_of,
            )
        )
    source_modes = {item.source_mode for item in evidence}
    aggregate_mode = (
        next(iter(source_modes))
        if len(source_modes) == 1
        else DataSourceMode.MIXED
        if source_modes
        else DataSourceMode.LIVE
    )
    return FeatureEnvelopeDTO(
        data={
            "store_id": store_id,
            "business_date": business_date,
            "tasks": task_items,
            "attendance": attendance_items,
            "manual_checks": manual_items,
            "owner_exceptions": exceptions,
            "manager_notification_required": bool(exceptions),
            "normal_summary": {
                "completed_tasks": sum(row["status"] == "done" for row in tasks),
                "on_time_attendance": sum(row["status"] == "on_time" for row in attendance),
                "manual_evidence_received": len(manual_checks),
            },
        },
        primary_capability_id="exe01",
        contributing_capability_refs=("peo02",),
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=aggregate_mode,
        source_evidence=tuple(evidence),
        effect_capability=EffectCapability.READ_ONLY,
        available_actions=(),
        projection_as_of=as_of,
    )


def _attendance_source_mode(row: Row) -> DataSourceMode:
    return DataSourceMode.LIVE if row.get("source_basis") == "clock" else DataSourceMode.USER_INPUT


def _daily_source_evidence(
    *,
    source_ref: str,
    mode: DataSourceMode,
    watermark: str,
    observed_at: datetime | None,
    as_of: datetime,
    missing_fields: tuple[str, ...] = (),
) -> SourceEvidenceDTO:
    effective_observed_at = observed_at or as_of
    stale_after = effective_observed_at + _DAILY_STATUS_FRESHNESS
    is_stale = bool(missing_fields) or effective_observed_at > as_of or as_of > stale_after
    freshness = FreshnessDTO(
        source_mode=mode,
        observed_at=effective_observed_at,
        watermark=watermark,
        stale_after=stale_after,
        is_stale=is_stale,
        missing_fields=missing_fields,
        completeness_ratio=0.5 if missing_fields else 1,
    )
    return SourceEvidenceDTO(
        source_ref=source_ref,
        source_mode=mode,
        observed_at=effective_observed_at,
        watermark=watermark,
        freshness=freshness,
    )


def create_operations_router(
    *,
    identity_resolver: IdentityResolver | None,
    service: PostgresOperationsService | None,
) -> APIRouter:
    router = APIRouter()

    def _identity(request: Request) -> ProductIdentity:
        if identity_resolver is None:
            raise HTTPException(status_code=503, detail="identity_not_configured")
        return resolve_http_product_identity(
            request, identity_resolver, _log, "operations identity verification unavailable"
        )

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
    def submit_attendance_route(body: AttendanceSessionBody, request: Request) -> dict[str, object]:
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
    def clock_in_route(body: AttendanceClockInBody, request: Request) -> dict[str, object]:
        try:
            session = _configured().clock_in(_identity(request), store_id=str(body.store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "session": session}

    @router.post("/v1/attendance/clock-out")
    def clock_out_route(body: AttendanceClockOutBody, request: Request) -> dict[str, object]:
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
            session = _configured().get_today_clock(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "session": session}

    @router.get("/v1/attendance")
    def list_attendance_route(
        request: Request,
        store_id: Annotated[UUID, Query(alias="storeId")],
        month: Annotated[str, Query(pattern=_MONTH_PATTERN)],
        staff_id: Annotated[str | None, Query(alias="staffId", max_length=200)] = None,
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

    @router.get("/v1/attendance/exceptions", response_model=FeatureEnvelopeDTO)
    def list_attendance_exceptions_route(
        request: Request,
        store_id: Annotated[UUID, Query()],
        date_from: Annotated[date, Query()],
        date_to: Annotated[date, Query()],
    ) -> FeatureEnvelopeDTO:
        try:
            return _configured().get_attendance_exceptions(
                _identity(request),
                store_id=str(store_id),
                date_from=date_from,
                date_to=date_to,
            )
        except Exception as exc:
            _translate(exc)

    @router.post(
        "/v1/attendance/corrections",
        status_code=201,
        response_model=AttendanceCorrectionDTO,
    )
    def create_attendance_correction_route(
        body: AttendanceCorrectionRequestBody, request: Request
    ) -> AttendanceCorrectionDTO:
        try:
            return _configured().create_attendance_correction(
                _identity(request),
                store_id=str(body.store_id),
                staff_id=body.staff_id,
                original_attendance_id=str(body.original_attendance_id),
                proposed_change=body.proposed_change.model_dump(mode="json", exclude_none=True),
                reason=body.reason,
                evidence_refs=body.evidence_refs,
                idempotency_key=body.idempotency_key,
            )
        except Exception as exc:
            _translate(exc)

    @router.get(
        "/v1/attendance/corrections/{correction_id}",
        response_model=FeatureEnvelopeDTO,
    )
    def get_attendance_correction_route(
        correction_id: UUID, request: Request
    ) -> FeatureEnvelopeDTO:
        try:
            return _configured().get_attendance_correction(
                _identity(request), correction_id=str(correction_id)
            )
        except Exception as exc:
            _translate(exc)

    @router.post(
        "/v1/attendance/corrections/{correction_id}/decision",
        response_model=AttendanceCorrectionDTO,
    )
    def decide_attendance_correction_route(
        correction_id: UUID,
        body: AttendanceCorrectionDecisionBody,
        request: Request,
    ) -> AttendanceCorrectionDTO:
        try:
            return _configured().decide_attendance_correction(
                _identity(request),
                correction_id=str(correction_id),
                expected_version=body.expected_version,
                expected_preview_hash=body.expected_preview_hash,
                decision=body.decision,
                reason=body.reason,
            )
        except Exception as exc:
            _translate(exc)

    @router.post(
        "/v1/attendance/corrections/{correction_id}/dispute",
        response_model=AttendanceCorrectionDTO,
    )
    def dispute_attendance_correction_route(
        correction_id: UUID,
        body: AttendanceCorrectionDisputeBody,
        request: Request,
    ) -> AttendanceCorrectionDTO:
        try:
            return _configured().dispute_attendance_correction(
                _identity(request),
                correction_id=str(correction_id),
                expected_version=body.expected_version,
                reason=body.reason,
                evidence_refs=body.evidence_refs,
            )
        except Exception as exc:
            _translate(exc)

    @router.post(
        "/v1/attendance/corrections/{correction_id}/withdraw",
        response_model=AttendanceCorrectionDTO,
    )
    def withdraw_attendance_correction_route(
        correction_id: UUID,
        body: AttendanceCorrectionWithdrawBody,
        request: Request,
    ) -> AttendanceCorrectionDTO:
        try:
            return _configured().withdraw_attendance_correction(
                _identity(request),
                correction_id=str(correction_id),
                expected_version=body.expected_version,
                reason=body.reason,
            )
        except Exception as exc:
            _translate(exc)

    @router.post("/v1/staff-tasks", status_code=201)
    def create_staff_task_route(body: StaffTaskBody, request: Request) -> dict[str, object]:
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
        assignee_id: Annotated[str | None, Query(alias="assigneeId", max_length=200)] = None,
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

    @router.get("/v1/operations/daily-status", response_model=FeatureEnvelopeDTO)
    def daily_operation_status_route(
        request: Request,
        store_id: Annotated[UUID, Query()],
        business_date: Annotated[date, Query(alias="date")],
    ) -> FeatureEnvelopeDTO:
        try:
            return _configured().get_daily_operation_status(
                _identity(request),
                store_id=str(store_id),
                business_date=business_date,
            )
        except Exception as exc:
            _translate(exc)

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
        staff_id: Annotated[str | None, Query(alias="staffId", max_length=200)] = None,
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

    @router.get("/v1/labor/close", response_model=FeatureEnvelopeDTO)
    def get_payroll_close_route(
        request: Request,
        store_id: Annotated[UUID, Query()],
        month: Annotated[str, Query(pattern=_MONTH_PATTERN)],
    ) -> FeatureEnvelopeDTO:
        try:
            return _configured().get_payroll_close(
                _identity(request), store_id=str(store_id), month=month
            )
        except Exception as exc:
            _translate(exc)

    @router.get("/v1/automation-inbox")
    def list_automation_inbox_route(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, object]:
        try:
            items = _configured().list_automation_inbox(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    return router
