"""Tenant/store/RBAC-scoped employee operations API and PostgreSQL service."""

from __future__ import annotations

import base64
import binascii
import hmac
import json
import logging
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime, time, timedelta
from types import MappingProxyType
from typing import Annotated, Any, Final, Literal, NoReturn, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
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

from src.application.use_cases.judge_manual_check import (
    effective_manual_check_status,
    judge_manual_check_evidence,
    latest_manual_check_judgment,
)
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.receive_manual_photo import receive_manual_photo
from src.application.use_cases.record_attendance import (
    load_attendance_ledger,
    submit_work_session,
)
from src.application.use_cases.run_payroll import run_payroll
from src.domain.entities.attendance import AttendanceRecord, WorkSession
from src.domain.entities.manager_case import ManagerCaseKind
from src.domain.entities.payroll import PayrollInput, Payslip
from src.domain.entities.shift import Shift, TimeWindow
from src.domain.errors import (
    DriverError,
    IllegalTransition,
    InsufficientInputError,
    InvalidValue,
    PermissionDenied,
)
from src.domain.interfaces.ports import (
    ActionRiskTier,
    Row,
    StoragePort,
    TenantScope,
    TriggerKind,
)
from src.domain.services.attendance_classifier import classify
from src.domain.services.attendance_correction import (
    AttendanceCorrectionEvent,
    AttendanceCorrectionState,
    available_correction_actions,
    transition_attendance_correction,
)
from src.domain.services.attendance_exception import (
    attendance_exception_affects_payroll,
    is_attendance_exception,
)
from src.domain.services.case_ownership import UNASSIGNED_STORE_MANAGER_REF
from src.domain.services.korea_time import KST
from src.domain.services.labor_headcount import determine_regular_headcount
from src.domain.services.manager_case_projection import FeatureCaseProjection
from src.domain.services.payroll_close_gate import (
    approved_corrections as approved_correction_rows,
)
from src.domain.services.payroll_close_gate import (
    evaluate_payroll_close_gate,
    payslip_warning_codes,
    unresolved_corrections,
)
from src.domain.services.task_auto_assignment import (
    AUTO_ASSIGN_FEATURE_ID,
    AutoAssignRefusal,
    ShiftCandidate,
    TaskAssignmentOrigin,
    propose_task_assignee,
)
from src.domain.value_objects.approval import ApprovalContract, canonical_payload_hash
from src.domain.value_objects.attendance import AttendanceStatus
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
from src.domain.value_objects.manual_check import available_manual_check_judgments
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.api.manager_contracts import (
    FeatureEnvelopeDTO,
    FreshnessDTO,
    SourceEvidenceDTO,
)
from src.infrastructure.drivers.web_upload import UploadDriver, sniff_image_media_type
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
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
#: 업무 지시를 **본인이 진행/완료할 수 있는** 역할.
#:
#: 🔒 공개 상수인 이유는 배정 대상 목록(`control_plane.list_assignable_members`)이
#:    이것을 그대로 읽기 때문이다. 감사자는 매장의 active 멤버라 `staff_tasks` 삽입은
#:    통과하지만 여기 없으므로 자기 업무를 끝낼 수 없다 — 그래서 고르게 두지 않는다.
#:    복제하지 않고 참조해야 이 둘이 함께 움직인다.
TASK_UPDATE_ROLES = _WRITE_ROLES | {"staff"}
#: 점검 사진을 **올리는** 사람 — 직원이 주 사용자다(PLAN_57 Phase 3).
MANUAL_CHECK_SUBMIT_ROLES = _WRITE_ROLES | {"staff"}
#: 점검 사진을 **판정하는** 사람 — 직원은 자기 제출도 판정하지 못한다(PLAN_57 Phase 4).
#: 🔒 화면이 이미 그렇게 적어 뒀다: *"예외 판정과 면제는 점주가 승인해야 반영됩니다."*
MANUAL_CHECK_JUDGE_ROLES = _WRITE_ROLES
#: 점검 사진 원본을 **여는** 사람. 판정하는 역할과 같고, 직원은 본인 제출만 연다.
#: 감사자는 여기에 없다. 사진 원본에는 매장 안쪽과 직원이 찍힐 수 있어 열람 범위를 좁힌다.
MANUAL_CHECK_PHOTO_ROLES = MANUAL_CHECK_JUDGE_ROLES | {"staff"}
#: 직원 본인 제출 목록이 거슬러 올라가는 기간과 최대 건수. 재확인은 제출 다음 날 이후에
#: 전달되는 경우가 많아 하루 봉투로는 사유를 전달할 수 없다.
MANUAL_CHECK_MINE_WINDOW = timedelta(days=14)
MANUAL_CHECK_MINE_LIMIT = 50

_INBOX_ROLES = frozenset({"owner", "hq_admin", "store_manager", "auditor"})
_CLOCK_ROLES = frozenset({"staff"})
_DAILY_STATUS_FRESHNESS = timedelta(minutes=5)
_CORRECTION_FRESHNESS = timedelta(hours=24)
_LABOR_READ_ROLES = _WRITE_ROLES | {"staff"}
_Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
_IdempotencyKey = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=8, max_length=200)
]


class OperationsUnavailable(Exception):
    """설정이 없어 그 기능을 **지금은 할 수 없다** (일시 장애가 아니다).

    🔒 일반 장애(5xx)로 접으면 화면이 *"잠시 후 다시"* 라고 말하는데 그 잠시 후는 오지
       않는다 — 이 레포가 이미 겪은 결함이다([[permanent-block-vs-transient-failure]]).
       그래서 **다른 detail** 로 내보내 화면이 구별할 수 있게 한다.
    """


class OperationsConflict(Exception):
    """A durable employee-operations record already exists."""


class OperationsNotFound(Exception):
    """요청한 기록이나 저장된 파일이 없다. 권한이 없는 경우와는 다른 사실이다."""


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


class AttendanceOpenFromShiftBody(BaseModel):
    """'기록 없음' 후보에서 기록을 여는 요청. 직원·날짜·계획 시간은 확정 근무에서 가져온다."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    shift_id: UUID = Field(alias="shiftId")


class AttendanceCloseSessionBody(BaseModel):
    """퇴근을 누르지 않은 세션을 점주가 닫는 요청. 직원·날짜·계획은 세션에서 가져온다."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    actual_out: datetime = Field(alias="actualOut")
    break_minutes: int = Field(default=0, alias="breakMinutes", ge=0, le=1440)
    early_leave_reason: str | None = Field(default=None, alias="earlyLeaveReason", max_length=500)
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _explicit_time_and_reason(self) -> AttendanceCloseSessionBody:
        if self.actual_out.tzinfo is None or self.actual_out.utcoffset() is None:
            raise ValueError("actualOut must include a UTC offset")
        self.reason = self.reason.strip()
        if not self.reason:
            raise ValueError("reason must not be blank")
        return self


class AttendanceClockInBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")


class AttendanceClockOutBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    break_minutes: int = Field(default=0, alias="breakMinutes", ge=0, le=1440)
    early_leave_reason: str | None = Field(default=None, alias="earlyLeaveReason", max_length=500)


class ManualCheckSubmitBody(BaseModel):
    """점검 사진 제출.

    ⚠️ **multipart 가 아니라 base64 JSON 이다.** 이 API 의 다른 경로가 전부 JSON 이고
       BFF 프록시가 그 모양을 전제한다 — 여기 하나만 multipart 로 열면 프록시가 갈린다
       (`knowledge.py` 의 같은 주석 참조).
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    manual_id: str = Field(alias="manualId", min_length=1, max_length=200)
    filename: str = Field(min_length=1, max_length=300)
    content_type: str = Field(alias="contentType", min_length=1, max_length=200)
    content_base64: str = Field(alias="contentBase64", min_length=1)


class ManualCheckJudgeBody(BaseModel):
    """점검 사진 판정.

    🔒 `judgment` 를 Literal 로 좁히지 **않는다** — 어휘의 정본은 도메인
       (`value_objects/manual_check.py`)이고, 여기서 또 적으면 두 곳이 갈린다.
       모르는 값은 도메인이 422 로 거부한다.
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    judgment: str = Field(min_length=1, max_length=32)
    idempotency_key: str = Field(alias="idempotencyKey", min_length=1, max_length=200)
    note: str | None = Field(default=None, max_length=2_000)


class StaffTaskBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    assignee_id: str = Field(alias="assigneeId", min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=500)
    due_at: datetime | None = Field(default=None, alias="dueAt")


class StaffTaskAutoAssignBody(BaseModel):
    """자동배정 요청 — **담당자를 받지 않는다** (PLAN_57 Phase 5).

    🔒 `assigneeId` 가 없는 것이 이 계약의 요점이다. 있으면 *"자동배정인데 누가 고른 것"*
       이 되고, 그러면 `assignment_origin='auto'` 라는 기록이 거짓이 된다.

    🔒 `dueAt` 은 **필수**다. 마감이 없으면 *"그 시각에 근무 중인 사람"* 을 물을 수 없고,
       게다가 상류 목록이 마감으로 하루치를 거르므로 마감 없는 지시는 직원 화면에 아예
       뜨지 않는다(`staffTaskBody` 주석 참조).
    """

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    store_id: UUID = Field(alias="storeId")
    title: str = Field(min_length=1, max_length=500)
    due_at: datetime = Field(alias="dueAt")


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
        owner_ref=UNASSIGNED_STORE_MANAGER_REF,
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
        contributing_capability_refs=(f"lab01:payroll-impact:{correction.id}",),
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
            # 점검 사진 제출·판정 (PLAN_57 Phase 3·4). 증빙과 판정은 **다른 표**다.
            "manual_checks",
            "manual_check_judgments",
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
        storage: StoragePort | None = None,
    ) -> None:
        self._connect = conn_factory
        self._now = now or (lambda: datetime.now(KST))
        self._lab01_bundle_loader = lab01_bundle_loader or load_reviewed_lab01_bundle
        self._automation_inbox = PostgresAutomationInbox(conn_factory)
        self._case_projector = PostgresFeatureCaseProjector(conn_factory)
        # 🔒 **`None` 은 "미설정"이지 "무해"가 아니다.** 스토리지가 없으면 사진 제출은
        #    조용히 성공하는 대신 **fail-closed** 로 거부한다 — 증빙 없는 제출 기록이
        #    남으면 그 행은 나중에 아무것도 증명하지 못한다([[hard-fail-default-needs-a-supplier]]).
        self._storage = storage

    def _clock_now(self) -> datetime:
        current = self._now()
        if current.tzinfo is None or current.utcoffset() is None:
            raise InvalidValue("attendance clock must be timezone-aware")
        # Attendance work_date is a Korean business-day concept.  Normalize
        # injected UTC clocks too so clock-in, schedule lookup, and "today"
        # share the same date boundary.
        return current.astimezone(KST)

    @staticmethod
    def _require_store_access(cur: Any, identity: ProductIdentity, store_id: str) -> None:
        if identity.role == "staff" and identity.store_id != store_id:
            raise PermissionDenied("staff requests must remain in the verified store scope")
        require_store_in_scope(cur, identity, store_id)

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
                record = submit_work_session(
                    session=session,
                    repo=_TransactionStateRepository(conn),
                    scope=scope,
                )
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT id FROM attendance_records WHERE tenant_id=%s AND store_id=%s "
                        "AND staff_id=%s AND work_date=%s",
                        (identity.tenant_id, session.store_id, session.staff_id, session.work_date),
                    )
                    created = cur.fetchone()
                    assert created is not None
                    self._record_manual_entry(
                        cur, identity, session.store_id, str(created["id"]), "direct_input", None
                    )
                return record
        except UniqueViolation as exc:
            raise OperationsConflict("attendance already exists") from exc

    @staticmethod
    def _record_manual_entry(
        cur: Any,
        identity: ProductIdentity,
        store_id: str,
        attendance_id: str,
        kind: str,
        reason: str | None,
    ) -> None:
        """Leave the source of an attendance record a person entered or closed by hand."""
        cur.execute(
            "INSERT INTO attendance_manual_entries"
            "(tenant_id,store_id,attendance_id,entry_kind,entered_by,reason) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (identity.tenant_id, store_id, attendance_id, kind, identity.actor_id, reason),
        )

    def close_clock_session(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        session_id: str,
        actual_out: datetime,
        break_minutes: int,
        early_leave_reason: str | None,
        reason: str,
    ) -> Row:
        """Close an open clock session whose employee never clocked out.

        Staff, date and plan come from the session, never from the caller. The closing time is the
        one fact only a person can supply, so the record keeps who entered it and why.
        """
        self._require_role(identity, _WRITE_ROLES)
        as_of = self._clock_now()
        scope = _tenant_scope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._require_store_access(cur, identity, store_id)
                    cur.execute(
                        "SELECT * FROM work_sessions WHERE tenant_id=%s AND store_id=%s "
                        "AND id=%s AND source='clock' FOR UPDATE",
                        (identity.tenant_id, store_id, session_id),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise InvalidValue("clock session does not exist in this store")
                    if row["actual_out"] is not None:
                        raise OperationsConflict("clock session is already closed")
                    actual_in = row["actual_in"]
                    if not isinstance(actual_in, datetime):
                        raise InvalidValue("clock session has no clock-in")
                    if actual_out <= actual_in:
                        raise InvalidValue("clock-out must be after clock-in")
                    if actual_out > as_of:
                        raise InvalidValue("clock-out cannot be in the future")
                    if actual_out - actual_in > _CLOSE_WINDOW:
                        raise InvalidValue("clock-out must be within 24 hours of clock-in")
                    if break_minutes > int((actual_out - actual_in).total_seconds() // 60):
                        raise InvalidValue("break duration exceeds the session")
                    staff_id = str(row["staff_id"])
                    work_date = row["work_date"]
                    if isinstance(work_date, datetime):
                        work_date = work_date.date()
                    cur.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                        (f"{identity.tenant_id}:{store_id}:{staff_id}:{work_date}:attendance",),
                    )
                    planned_start, planned_end = row["planned_start"], row["planned_end"]
                    planned = (
                        TimeWindow(start_at=planned_start, end_at=planned_end)
                        if isinstance(planned_start, datetime) and isinstance(planned_end, datetime)
                        else None
                    )
                    record = classify(
                        WorkSession(
                            session_id=str(row["session_id"]),
                            staff_id=staff_id,
                            store_id=store_id,
                            work_date=work_date,
                            planned=planned,
                            actual_in=actual_in,
                            actual_out=actual_out,
                            break_minutes=break_minutes,
                            early_leave_reason=early_leave_reason,
                            source="clock",
                        )
                    )
                    cur.execute(
                        "UPDATE work_sessions SET actual_out=%s, break_minutes=%s, "
                        "early_leave_reason=%s WHERE tenant_id=%s AND id=%s",
                        (
                            actual_out,
                            break_minutes,
                            early_leave_reason,
                            identity.tenant_id,
                            session_id,
                        ),
                    )
                    attendance_id = str(uuid4())
                    cur.execute(
                        "INSERT INTO attendance_records("
                        "id, tenant_id, store_id, work_date, staff_id, status, "
                        "late_minutes, early_minutes, worked_hours, planned_hours, "
                        "early_leave_reason, rule_ref) VALUES "
                        "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (
                            attendance_id,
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
                    self._record_manual_entry(
                        cur, identity, store_id, attendance_id, "forgotten_clock_out", reason
                    )
                    return {"id": attendance_id, **_attendance_item(record)}
        except UniqueViolation as exc:
            raise OperationsConflict("attendance already exists for this staff and day") from exc

    def open_missing_record(
        self, identity: ProductIdentity, *, store_id: str, shift_id: str
    ) -> Row:
        """Open one `record_missing` row from a finished committed shift with no record.

        Staff, date and planned hours come from the shift, never from the caller, so the row
        states only what the schedule already says. The row is the original that an attendance
        correction (including a confirmed absence) can refer to.
        """
        self._require_role(identity, _WRITE_ROLES)
        as_of = self._clock_now()
        scope = _tenant_scope(identity.tenant_id)
        try:
            with self._connect() as conn, conn.transaction():
                scope.apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    self._require_store_access(cur, identity, store_id)
                    cur.execute(
                        "SELECT id, start_at, end_at, "
                        "COALESCE(staff_id, user_id::text) AS staff_id FROM shifts "
                        "WHERE tenant_id=%s AND store_id=%s AND id=%s AND status='committed' "
                        "FOR SHARE",
                        (identity.tenant_id, store_id, shift_id),
                    )
                    shift = cur.fetchone()
                    if shift is None or not shift["staff_id"]:
                        raise InvalidValue("committed shift does not exist in this store")
                    if shift["end_at"] > as_of:
                        raise OperationsConflict("the shift has not ended yet")
                    staff_id = str(shift["staff_id"])
                    work_date = shift["start_at"].astimezone(KST).date()
                    cur.execute(
                        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                        (f"{identity.tenant_id}:{store_id}:{staff_id}:{work_date}:attendance",),
                    )
                    cur.execute(
                        "SELECT (EXISTS (SELECT 1 FROM work_sessions WHERE tenant_id=%(t)s "
                        "AND store_id=%(s)s AND staff_id=%(f)s AND work_date=%(d)s) "
                        "OR EXISTS (SELECT 1 FROM attendance_records WHERE tenant_id=%(t)s "
                        "AND store_id=%(s)s AND staff_id=%(f)s AND work_date=%(d)s)) AS taken",
                        {"t": identity.tenant_id, "s": store_id, "f": staff_id, "d": work_date},
                    )
                    taken = cur.fetchone()
                    if taken is None or taken["taken"]:
                        raise OperationsConflict("attendance already exists for this staff and day")
                session = WorkSession(
                    session_id=f"missing:{shift['id']}",
                    staff_id=staff_id,
                    store_id=store_id,
                    work_date=work_date,
                    planned=TimeWindow(start_at=shift["start_at"], end_at=shift["end_at"]),
                )
                record = submit_work_session(
                    session=session,
                    repo=_TransactionStateRepository(conn),
                    scope=scope,
                )
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        "SELECT id FROM attendance_records WHERE tenant_id=%s AND store_id=%s "
                        "AND staff_id=%s AND work_date=%s",
                        (identity.tenant_id, store_id, staff_id, work_date),
                    )
                    created = cur.fetchone()
                assert created is not None
                return {"id": str(created["id"]), **_attendance_item(record)}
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
                    "AS source_observed_at, manual.entry_kind AS manual_kind, "
                    "manual.entered_by AS manual_entered_by, manual.reason AS manual_reason "
                    "FROM attendance_records attendance "
                    "LEFT JOIN attendance_manual_entries manual "
                    "ON manual.tenant_id=attendance.tenant_id "
                    "AND manual.attendance_id=attendance.id "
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
                cur.execute(
                    "SELECT count(*) AS count FROM attendance_manual_entries manual "
                    "JOIN attendance_records attendance "
                    "ON attendance.tenant_id=manual.tenant_id "
                    "AND attendance.id=manual.attendance_id "
                    "WHERE manual.tenant_id=%s AND manual.store_id=%s "
                    "AND attendance.work_date BETWEEN %s AND %s",
                    (identity.tenant_id, store_id, date_from, date_to),
                )
                manual_row = cur.fetchone()
                # 출근만 있고 퇴근이 없는 세션(P71-F020). 퇴근 시각은 사람만 알 수 있으므로
                # 읽기는 후보만 알리고 아무것도 만들지 않는다.
                cur.execute(
                    "SELECT session.id AS session_row_id, session.staff_id, session.work_date, "
                    "session.planned_start, session.planned_end, session.actual_in "
                    "FROM work_sessions session "
                    "WHERE session.tenant_id=%(tenant)s AND session.store_id=%(store)s "
                    "AND session.source='clock' AND session.actual_in IS NOT NULL "
                    "AND session.actual_out IS NULL "
                    "AND session.work_date BETWEEN %(from)s AND %(to)s "
                    "AND ((session.planned_end IS NOT NULL "
                    "AND session.planned_end + %(grace)s <= %(as_of)s) "
                    "OR (session.planned_end IS NULL "
                    "AND session.actual_in + %(limit)s <= %(as_of)s)) "
                    "ORDER BY session.work_date, session.staff_id, session.id",
                    {
                        "tenant": identity.tenant_id,
                        "store": store_id,
                        "from": date_from,
                        "to": date_to,
                        "as_of": as_of,
                        "grace": _CLOCK_OUT_GRACE,
                        "limit": _UNPLANNED_SESSION_OPEN_LIMIT,
                    },
                )
                open_session_candidates = [dict(row) for row in cur.fetchall()]
                # 끝난 확정 근무인데 출퇴근 기록이 전혀 없는 날(P71-F020). 근태 행이 없으면
                # 위 질의로는 보이지 않는다. 읽기만 하고 아무것도 만들지 않는다.
                # 근무일은 매장 시간대(`KST`, 파이썬 쪽 단일 출처)로 센다. SQL에 시간대 이름을
                # 다시 적지 않고 같은 값을 매개변수로 넘긴다.
                cur.execute(
                    "SELECT shift.id AS shift_row_id, "
                    "COALESCE(shift.staff_id, shift.user_id::text) AS staff_id, "
                    "shift.start_at, shift.end_at, "
                    "timezone(%(tz)s, shift.start_at)::date AS work_date "
                    "FROM shifts shift "
                    "WHERE shift.tenant_id=%(tenant)s AND shift.store_id=%(store)s "
                    "AND shift.status='committed' "
                    "AND COALESCE(shift.staff_id, shift.user_id::text) IS NOT NULL "
                    "AND shift.end_at <= %(as_of)s "
                    "AND timezone(%(tz)s, shift.start_at)::date BETWEEN %(from)s AND %(to)s "
                    "AND NOT EXISTS ("
                    "SELECT 1 FROM work_sessions session "
                    "WHERE session.tenant_id=shift.tenant_id AND session.store_id=shift.store_id "
                    "AND session.staff_id=COALESCE(shift.staff_id, shift.user_id::text) "
                    "AND session.work_date=timezone(%(tz)s, shift.start_at)::date) "
                    "AND NOT EXISTS ("
                    "SELECT 1 FROM attendance_records record "
                    "WHERE record.tenant_id=shift.tenant_id AND record.store_id=shift.store_id "
                    "AND record.staff_id=COALESCE(shift.staff_id, shift.user_id::text) "
                    "AND record.work_date=timezone(%(tz)s, shift.start_at)::date) "
                    "ORDER BY work_date, staff_id, shift.id",
                    {
                        "tz": KST.key,
                        "tenant": identity.tenant_id,
                        "store": store_id,
                        "as_of": as_of,
                        "from": date_from,
                        "to": date_to,
                    },
                )
                missing_record_candidates = [dict(row) for row in cur.fetchall()]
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
            missing_record_candidates=missing_record_candidates,
            open_session_candidates=open_session_candidates,
            manager_entered_count=int(manual_row["count"] if manual_row else 0),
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

    def list_my_attendance_corrections(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        date_from: date,
        date_to: date,
    ) -> list[Row]:
        """The caller's own correction requests with their latest state (P71-F020).

        The list is always about the caller. A person never reads another person's requests
        here, whatever their role; managers review requests through the exception list.
        """
        self._require_role(identity, _LABOR_READ_ROLES)
        if date_to < date_from or (date_to - date_from).days > 366:
            raise InvalidValue("attendance correction date range is invalid")
        scope = GucTenantScope(
            identity.tenant_id,
            actor_id=identity.actor_id,
            actor_role=identity.role,
        )
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT correction.id, correction.proposed_change, correction.reason, "
                    "correction.created_at, attendance.work_date, latest.sequence AS version, "
                    "latest.resulting_state AS state "
                    "FROM attendance_corrections correction "
                    "JOIN attendance_records attendance "
                    "ON attendance.tenant_id=correction.tenant_id "
                    "AND attendance.id=correction.original_attendance_id "
                    "JOIN LATERAL (SELECT sequence,resulting_state "
                    "FROM attendance_correction_events event "
                    "WHERE event.tenant_id=correction.tenant_id "
                    "AND event.correction_id=correction.id "
                    "ORDER BY event.sequence DESC LIMIT 1) latest ON TRUE "
                    "WHERE correction.tenant_id=%s AND correction.store_id=%s "
                    "AND correction.staff_id=%s "
                    "AND attendance.work_date BETWEEN %s AND %s "
                    "ORDER BY correction.created_at DESC, correction.id",
                    (identity.tenant_id, store_id, identity.actor_id, date_from, date_to),
                )
                return [
                    {
                        "id": str(row["id"]),
                        "work_date": row["work_date"],
                        "state": row["state"],
                        "version": int(row["version"]),
                        "reason": row["reason"],
                        "proposed_change": row["proposed_change"],
                        "created_at": row["created_at"],
                    }
                    for row in cur.fetchall()
                ]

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

    def submit_manual_check(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        manual_id: str,
        filename: str,
        content_type: str,
        data: bytes,
    ) -> Row:
        """점검 사진 제출 — 업로드 드라이버와 수신 use case를 잇는다 (PLAN_57 Phase 3).

        🔴 이 두 조각은 **완성돼 있었고 호출자가 0건**이었다. 그래서 `manual_checks` 는
           읽는 쪽만 있고 쓰는 쪽이 통째로 없었다 — 화면의 `체크 판정` 이 영구 공백이었던
           이유다([[readers-without-a-writer]]).

        🔒 **토큰 검증기 자리에 세션을 넣는다.** 드라이버는 tenant 를 *신뢰 가능한 출처*
           에서 받도록 설계돼 있고(`TokenVerifier`), 이 레포에는 매직링크 검증기의 실
           구현이 없다(PLAN_49 로 프론트가 웹앱 하나가 되면서 세션이 그 경계다).
           그래서 인자를 무시하지 않고 **주체가 일치할 때만** tenant 를 내준다 —
           나중에 누가 클라이언트 입력을 그 자리에 흘리면 그 순간 거부된다.
        """
        self._require_role(identity, MANUAL_CHECK_SUBMIT_ROLES)
        if self._storage is None:
            # 🔒 사진 없는 제출 기록은 증빙이 아니다. 조용히 성공시키지 않는다.
            raise OperationsUnavailable("photo storage is not configured")

        def verify(subject: str) -> str:
            if subject != identity.actor_id:
                raise PermissionDenied("upload subject does not match the session")
            return identity.tenant_id

        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
            driver = UploadDriver(
                storage=self._storage,
                verify_token=verify,
                # 🔒 서버 시각이다 — 클라이언트가 촬영 시각을 정하면 마감 판정이 무의미해진다.
                #
                # 🔴 처음엔 `datetime.now(UTC)` 를 직접 불렀다. 이 클래스는 **clock 을
                #    주입받는데**(`self._now`), 그러면 같은 요청 안에서 시계가 둘이 되고
                #    무엇보다 *"마감 직전/직후"* 를 고정 시계로 세울 수 없다 — 즉 KST
                #    자정 경계 테스트를 **쓸 수가 없다**([[timezone-boundary-defects]]).
                #    `test_clock_injection_hygiene.py` 가 그것을 잡았다.
                # ⚠️ 저장은 UTC `Z` 문자열이다(주입 시계는 KST 를 돌려준다) — 여기서
                #    변환하지 않으면 같은 컬럼에 두 표기가 섞인다.
                clock=lambda: self._clock_now().astimezone(UTC).isoformat().replace("+00:00", "Z"),
            )
            stored = driver.upload(
                token=identity.actor_id,
                store_id=store_id,
                filename=filename,
                data=data,
                content_type=content_type,
            )
            return receive_manual_photo(
                stored=stored,
                store_id=store_id,
                manual_id=manual_id,
                submitted_by=identity.actor_id,
                repo=_TransactionStateRepository(conn),
                scope=scope,
            )

    def judge_manual_check(
        self,
        identity: ProductIdentity,
        *,
        check_id: str,
        judgment: str,
        idempotency_key: str,
        note: str | None = None,
    ) -> Row:
        """점검 사진 판정 — 증빙은 그대로 두고 판정 로그에 한 줄 쌓는다 (PLAN_57 Phase 4).

        🔒 **직원은 판정하지 못한다** — 자기 제출도 마찬가지다. 화면이 이미 그렇게 적어
           뒀고(*"예외 판정과 면제는 점주가 승인해야 반영됩니다"*), 그 문장이 참이 되려면
           여기서 강제해야 한다([[ui-capability-vs-backend-authority]]).
        """
        self._require_role(identity, MANUAL_CHECK_JUDGE_ROLES)
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            repo = _TransactionStateRepository(conn)
            evidence = repo.query("manual_checks", {"id": check_id}, scope)
            if not evidence:
                raise InvalidValue(f"점검 증빙을 찾을 수 없다: {check_id!r}")
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, str(evidence[0]["store_id"]))
            return judge_manual_check_evidence(
                check_id=check_id,
                judgment=judgment,
                judged_by=identity.actor_id,
                idempotency_key=idempotency_key,
                note=note,
                repo=repo,
                scope=scope,
            )

    def read_manual_check_photo(
        self, identity: ProductIdentity, *, check_id: str
    ) -> tuple[bytes, str]:
        """점검 사진 원본 바이트와 media type을 돌려준다 (P71-F016).

        권한은 세 겹이다. 역할(점주 계열과 직원), 매장 범위(`_require_store_access`),
        직원은 본인이 올린 제출만이다. 테넌트 격리는 RLS가 맡아 남의 증빙은 없는 것으로
        보인다. 저장소 경로는 응답에 싣지 않고 이 메서드 안에서만 쓴다.
        """
        self._require_role(identity, MANUAL_CHECK_PHOTO_ROLES)
        if self._storage is None:
            raise OperationsUnavailable("photo storage is not configured")
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            evidence = _TransactionStateRepository(conn).query(
                "manual_checks", {"id": check_id}, scope
            )
            if not evidence:
                raise OperationsNotFound("manual check not found")
            row = evidence[0]
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, str(row["store_id"]))
        if identity.role == "staff" and str(row.get("submitted_by")) != identity.actor_id:
            raise PermissionDenied("staff can open only their own submission")
        key = str(row.get("photo_object_path") or "")
        # 저장된 경로가 다른 테넌트 접두사를 가리키면 열지 않는다. 행이 어긋난 경우에도
        # 다른 테넌트의 객체를 읽는 길을 만들지 않는다.
        if not key.startswith(f"{identity.tenant_id}/"):
            raise OperationsNotFound("stored photo is outside the tenant prefix")
        try:
            data = self._storage.get(key)
        except LookupError as exc:
            raise OperationsNotFound("stored photo is missing") from exc
        media_type = sniff_image_media_type(data)
        if media_type is None:
            raise DriverError("stored object is not a supported image")
        return data, media_type

    def list_my_manual_checks(self, identity: ProductIdentity, *, store_id: str) -> list[Row]:
        """본인이 올린 점검 사진과 현재 판정, 최신 판정 사유 (P71-F016).

        일일 봉투는 제출한 날만 보여 준다. 재확인 사유는 다음 날 이후에 붙는 경우가 많아
        기간 기준(최근 14일)의 별도 목록으로 전달한다. 저장소 경로는 싣지 않는다.
        """
        self._require_role(identity, MANUAL_CHECK_SUBMIT_ROLES)
        scope = _tenant_scope(identity.tenant_id)
        since = self._clock_now() - MANUAL_CHECK_MINE_WINDOW
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                cur.execute(
                    "SELECT id, manual_id, captured_at, status, "
                    "(photo_object_path IS NOT NULL AND photo_object_path <> '') AS has_photo "
                    "FROM manual_checks WHERE tenant_id=%s AND store_id=%s "
                    "AND submitted_by=%s AND captured_at >= %s "
                    "ORDER BY captured_at DESC, id DESC LIMIT %s",
                    (
                        identity.tenant_id,
                        store_id,
                        identity.actor_id,
                        since,
                        MANUAL_CHECK_MINE_LIMIT,
                    ),
                )
                checks = [dict(row) for row in cur.fetchall()]
                judgments: dict[str, list[Row]] = {}
                if checks:
                    cur.execute(
                        "SELECT manual_check_id, judgment, judged_at, note, id "
                        "FROM manual_check_judgments "
                        "WHERE tenant_id=%s AND manual_check_id = ANY(%s)",
                        (identity.tenant_id, [str(row["id"]) for row in checks]),
                    )
                    for judged in cur.fetchall():
                        judgments.setdefault(str(judged["manual_check_id"]), []).append(
                            dict(judged)
                        )
        items: list[Row] = []
        for check in checks:
            history = judgments.get(str(check["id"]), [])
            latest = latest_manual_check_judgment(history)
            items.append(
                {
                    "id": str(check["id"]),
                    "manual_id": check.get("manual_id"),
                    "captured_at": check["captured_at"],
                    "status": effective_manual_check_status(check, history),
                    "note": latest.get("note") if latest else None,
                    "judged_at": latest.get("judged_at") if latest else None,
                    "has_photo": bool(check["has_photo"]),
                }
            )
        return items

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
            # 🔒 사람이 고른 것은 **`manual`** 이다. 여기서 origin 을 안 적으면 컬럼
            #    기본값에 기대게 되고, 기본값이 바뀌는 날 이 경로가 조용히 자동배정으로
            #    보고된다([[hard-fail-default-needs-a-supplier]]).
            return self._insert_staff_task(
                conn,
                identity=identity,
                store_id=store_id,
                assignee_id=assignee_id,
                title=title,
                due_at=due_at,
                origin=TaskAssignmentOrigin.MANUAL,
                basis=None,
            )

    def auto_assign_staff_task(
        self,
        identity: ProductIdentity,
        *,
        store_id: str,
        title: str,
        due_at: datetime,
    ) -> Row:
        """점주가 *무엇을·언제까지* 를 말하고, 시스템이 **누가** 를 고른다 (PLAN_57 Phase 5).

        🔴 이 경로가 없어서 점검 현황 화면의 `자동 처리된 것` 구획은 근거 없는 주장이었다 —
           그리던 것은 그냥 기한이 지난 업무였다.

        🔒 **승인 대기열을 우회하지 않는다.** 업무 지시는 원래 점주의 직접 쓰기이고
           (`POST /v1/staff-tasks`) 거기에 승인 게이트가 있었던 적이 없다. 여기서 여는 것은
           *담당자 선택*이지 새로운 실행 권한이 아니다. 도구 게이트웨이
           (`allowed_a0_actions` 가 R3 를 동기 실행으로 바꾸는가)는 **건드리지 않는다** —
           그 결정은 PLAN_54 C3 이 소유한다.

        ⚠️ 거절은 예외가 아니다. *정책이 없다* · *점주가 껐다* · *근무자가 없다* 는 전부
           정상적인 답이고, 셋이 **서로 다른 이유**로 보고되어야 점주가 무엇을 할지 안다.
        """
        self._require_role(identity, _WRITE_ROLES)
        # 🔒 영업일은 **서울** 기준이다. UTC 날짜로 근무를 찾으면 KST 00~09 시에만 하루가
        #    밀리고, 낮에 확인하면 영원히 정상으로 보인다([[timezone-boundary-defects]]).
        if due_at.tzinfo is None or due_at.utcoffset() is None:
            raise InvalidValue("due_at must be timezone-aware")
        business_date = due_at.astimezone(KST).date()
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                # 🔒 배정은 실제 효과다. 정책을 읽은 뒤 쓰기 전에 철회가 확정되지 않도록 효과가
                #    끝날 때까지 정책 판 쓰기를 뒤로 미룬다(PLAN71 SEC-01).
                policy = PostgresDelegationPolicyRepository.compile_for_effect_from_cursor(
                    cur,
                    tenant_id=identity.tenant_id,
                    store_id=store_id,
                    feature_id=AUTO_ASSIGN_FEATURE_ID,
                    now=self._clock_now(),
                )
                # 🔒 **active 멤버만 후보다.** 나간 사람에게 배정하면 그 업무는 아무 화면에도
                #    뜨지 않으면서 목록에는 남는다 — 미이행이 되는 것이 아니라 사라진다.
                #    필터를 뒤에 두면 `PermissionDenied` 가 되어 *"점주에게 권한이 없다"* 로
                #    읽히는데, 사실은 *"오늘 맡길 사람이 없다"* 다.
                cur.execute(
                    "SELECT DISTINCT session.staff_id, session.planned_start, "
                    "session.planned_end FROM work_sessions session "
                    "JOIN tenant_memberships membership "
                    "ON membership.tenant_id=session.tenant_id "
                    "AND membership.store_id=session.store_id "
                    "AND membership.user_id=session.staff_id "
                    "AND membership.status='active' "
                    "WHERE session.tenant_id=%s AND session.store_id=%s "
                    "AND session.work_date=%s AND session.staff_id IS NOT NULL "
                    "AND session.planned_start IS NOT NULL "
                    "AND session.planned_end IS NOT NULL "
                    "ORDER BY session.staff_id",
                    (identity.tenant_id, store_id, business_date),
                )
                candidates = tuple(
                    ShiftCandidate(
                        staff_id=str(row["staff_id"]),
                        planned_start=row["planned_start"],
                        planned_end=row["planned_end"],
                    )
                    for row in cur.fetchall()
                )
            outcome = propose_task_assignee(
                due_at=due_at,
                candidates=candidates,
                allowed_actions=policy.allowed_a0_actions,
                forbidden_actions=policy.forbidden_actions,
            )
            if isinstance(outcome, AutoAssignRefusal):
                return {"status": "refused", "refusal": outcome.value, "item": None}
            return {
                "status": "assigned",
                "refusal": None,
                "item": self._insert_staff_task(
                    conn,
                    identity=identity,
                    store_id=store_id,
                    assignee_id=outcome.assignee_id,
                    title=title,
                    due_at=due_at,
                    origin=TaskAssignmentOrigin.AUTO,
                    basis=outcome.basis,
                ),
            }

    def _insert_staff_task(
        self,
        conn: Any,
        *,
        identity: ProductIdentity,
        store_id: str,
        assignee_id: str,
        title: str,
        due_at: datetime | None,
        origin: TaskAssignmentOrigin,
        basis: str | None,
    ) -> Row:
        """업무 한 줄을 적는다 — 사람이 고른 것과 시스템이 고른 것이 **같은 문**을 쓴다.

        🥇 두 벌로 두면 한쪽에만 컬럼이 붙는 날이 온다. 이 레포는 *"한 값을 만드는 경로가
           둘인데 한쪽만 테스트가 탄다"* 를 겪었다([[upsert-tests-half-the-code]]).
        """
        row: Row = {
            "id": str(uuid4()),
            "tenant_id": identity.tenant_id,
            "store_id": store_id,
            "assignee_id": assignee_id,
            "title": title.strip(),
            "status": "todo",
            "due_at": due_at,
            "assignment_origin": origin.value,
            "assignment_basis": basis,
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
                    "SELECT id, assignee_id, title, status, evidence_ref, due_at, "
                    "assignment_origin, assignment_basis, completed_at, completed_by "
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
                    "SELECT id, manual_id, submitted_by, captured_at, received_at, status, "
                    "(photo_object_path IS NOT NULL AND photo_object_path <> '') AS has_photo "
                    "FROM manual_checks WHERE tenant_id=%s AND store_id=%s "
                    "AND (captured_at AT TIME ZONE 'Asia/Seoul')::date=%s"
                    f"{manual_staff_clause} ORDER BY captured_at, id",
                    manual_params,
                )
                manual_checks = [dict(row) for row in cur.fetchall()]
                # 🔒 판정은 **다른 표**에 append-only 로 쌓인다(PLAN_57 Phase 2). 여기서
                #    한 번에 읽어 `effective_manual_check_status` 하나에 맡긴다 — 최신을
                #    고르는 규칙을 SQL 에도 적으면 두 곳이 갈린다([[upsert-tests-half-the-code]]).
                judgments: dict[str, list[Row]] = {}
                if manual_checks:
                    cur.execute(
                        "SELECT manual_check_id, judgment, judged_at, note, id "
                        "FROM manual_check_judgments "
                        "WHERE tenant_id=%s AND manual_check_id = ANY(%s)",
                        (identity.tenant_id, [str(row["id"]) for row in manual_checks]),
                    )
                    for row in cur.fetchall():
                        judgments.setdefault(str(row["manual_check_id"]), []).append(dict(row))

        return _daily_operation_envelope(
            store_id=store_id,
            business_date=business_date,
            tasks=tasks,
            attendance=attendance,
            manual_checks=manual_checks,
            manual_judgments=judgments,
            as_of=as_of,
        )

    def update_staff_task(
        self,
        identity: ProductIdentity,
        *,
        task_id: str,
        status: Literal["todo", "in_progress", "done"],
    ) -> Row:
        self._require_role(identity, TASK_UPDATE_ROLES)
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM staff_tasks WHERE tenant_id=%s AND id=%s FOR UPDATE",
                    (identity.tenant_id, task_id),
                )
                task = cur.fetchone()
                if task is None:
                    raise InvalidValue("staff task does not exist")
                store_id = str(task["store_id"])
                self._require_store_access(cur, identity, store_id)
                if identity.role == "staff" and task["assignee_id"] != identity.actor_id:
                    raise PermissionDenied("staff may update only their own tasks")
                if status == "done" and task["status"] == "done":
                    # 멱등: 이미 완료된 업무는 첫 완료 기록(시각·완료자)을 그대로 둔다.
                    return dict(task)
                # 완료로 바꿀 때만 누가 언제 표시했는지 적고, 되돌리면 비운다(P71-F022).
                # 시각은 서버 시계다. 클라이언트가 보낸 값을 받지 않는다.
                completed_at = self._clock_now() if status == "done" else None
                completed_by = identity.actor_id if status == "done" else None
                cur.execute(
                    "UPDATE staff_tasks SET status=%s, completed_at=%s, completed_by=%s "
                    "WHERE tenant_id=%s AND id=%s RETURNING *",
                    (status, completed_at, completed_by, identity.tenant_id, task_id),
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
                self._require_confirmed_wage(cur, identity, staff_id, hourly_wage)
                self._require_rate_set_covers_month(
                    cur, identity, rate_set_ref=rate_set_ref, start=start, end=end
                )
                cur.execute(
                    "SELECT id, session_id, staff_id, work_date, actual_in, actual_out, "
                    "break_minutes "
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
                approved_changes = self._approved_attendance_changes(
                    cur, identity, store_id, staff_id, start, end
                )
            # 승인된 정정은 원본 근태를 바꾸지 않고 급여 계산 입력에서만 유효 근태로 반영한다.
            effective_rows, applied_ids = _apply_approved_changes(session_rows, approved_changes)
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
                for row in effective_rows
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
            revision = self._supersede_current_payslip(
                conn, identity, store_id, staff_id, month, applied_ids
            )
            input_hash = canonical_payload_hash(
                {
                    "staff_id": staff_id,
                    "month": month,
                    "hourly_wage": hourly_wage,
                    "rate_set_ref": rate_set_ref,
                    "shifts": [
                        [shift.start_at.isoformat(), shift.end_at.isoformat(), shift.break_minutes]
                        for shift in shifts
                    ],
                    "applied_correction_ids": sorted(applied_ids),
                }
            )
            try:
                return run_payroll(
                    inp=payroll_input,
                    repo=repo,
                    scope=scope,
                    store_id=store_id,
                    extra_columns={
                        "revision": revision,
                        "input_hash": input_hash,
                        "applied_correction_ids": "{" + ",".join(sorted(applied_ids)) + "}",
                    },
                )
            except UniqueViolation as exc:
                raise OperationsConflict(
                    "a payslip draft already exists for this store, staff, and month"
                ) from exc

    @staticmethod
    def _require_confirmed_wage(
        cur: Any, identity: ProductIdentity, staff_id: str, hourly_wage: int
    ) -> None:
        """A wage the owner confirmed at hiring is the only wage payroll may use.

        Staff without a confirmed wage keep the request value, so older records still work.
        """
        cur.execute(
            "SELECT hourly_wage_krw FROM staff WHERE tenant_id=%s AND staff_id=%s",
            (identity.tenant_id, staff_id),
        )
        row = cur.fetchone()
        confirmed = None if row is None else row["hourly_wage_krw"]
        if confirmed is not None and int(confirmed) != hourly_wage:
            raise OperationsConflict("hourly wage differs from the wage the owner confirmed")

    @staticmethod
    def _approved_attendance_changes(
        cur: Any,
        identity: ProductIdentity,
        store_id: str,
        staff_id: str,
        start: date,
        end: date,
    ) -> list[Row]:
        """Corrections whose latest decision is approved, oldest decision first."""
        cur.execute(
            "SELECT correction.id,correction.proposed_change,attendance.work_date "
            "FROM attendance_corrections correction "
            "JOIN attendance_records attendance "
            "ON attendance.tenant_id=correction.tenant_id "
            "AND attendance.store_id=correction.store_id "
            "AND attendance.id=correction.original_attendance_id "
            "JOIN LATERAL (SELECT resulting_state,created_at "
            "FROM attendance_correction_events event "
            "WHERE event.tenant_id=correction.tenant_id AND event.correction_id=correction.id "
            "ORDER BY event.sequence DESC LIMIT 1) latest ON TRUE "
            "WHERE correction.tenant_id=%s AND correction.store_id=%s AND correction.staff_id=%s "
            "AND attendance.work_date >= %s AND attendance.work_date < %s "
            "AND latest.resulting_state='approved' ORDER BY latest.created_at,correction.id",
            (identity.tenant_id, store_id, staff_id, start, end),
        )
        return [dict(row) for row in cur.fetchall()]

    def _supersede_current_payslip(
        self,
        conn: Connection,
        identity: ProductIdentity,
        store_id: str,
        staff_id: str,
        month: str,
        applied_ids: list[str],
    ) -> int:
        """Revision number for the draft about to be stored.

        The current draft is replaced only when the approved corrections changed since it was
        made; asking again with nothing new is a conflict, as before.
        """
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT id,revision,applied_correction_ids FROM payslips "
                "WHERE tenant_id=%s AND store_id=%s AND staff_id=%s AND month=%s "
                "AND superseded_at IS NULL FOR UPDATE",
                (identity.tenant_id, store_id, staff_id, month),
            )
            current = cur.fetchone()
            if current is None:
                return 1
            if {str(item) for item in current["applied_correction_ids"]} == set(applied_ids):
                raise OperationsConflict(
                    "a payslip draft already exists for this store, staff, and month"
                )
            cur.execute(
                "UPDATE payslips SET superseded_at=%s WHERE id=%s",
                (self._clock_now(), current["id"]),
            )
            return int(current["revision"]) + 1

    @staticmethod
    def _require_rate_set_covers_month(
        cur: Any, identity: ProductIdentity, *, rate_set_ref: str, start: date, end: date
    ) -> None:
        """The rate set is picked by reference, so its effective period must include the month.

        A reference that names no stored set is left to the payroll loader, which reports the
        missing set. Only a stored set that does not cover the month is refused here.
        """
        try:
            effective_from = date.fromisoformat(rate_set_ref)
        except ValueError as exc:
            raise InvalidValue("rate set reference must be an effective-from date") from exc
        cur.execute(
            "SELECT effective_to FROM labor_rate_set WHERE (tenant_id=%s OR tenant_id IS NULL) "
            "AND review_status='approved' AND effective_from::date = %s",
            (identity.tenant_id, effective_from),
        )
        rows = cur.fetchall()
        last_day = end - timedelta(days=1)
        covers = any(
            effective_from <= last_day
            and (
                row["effective_to"] is None or date.fromisoformat(str(row["effective_to"])) >= start
            )
            for row in rows
        )
        if rows and not covers:
            raise InvalidValue("rate set does not cover the payslip month")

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
                clauses = ["tenant_id=%s", "store_id=%s", "superseded_at IS NULL"]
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

    @staticmethod
    def _close_gate_inputs(
        cur: Any,
        identity: ProductIdentity,
        store_id: str,
        month: str,
        start: date,
        end: date,
    ) -> tuple[list[Row], list[Row], list[Row], Row | None, list[Row]]:
        """Rows the payroll close gate judges. Close and payslip routes read the same ones."""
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
            "AND month=%s AND superseded_at IS NULL ORDER BY staff_id,id",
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
        return attendance, corrections, payslips, dict(rate_row) if rate_row else None, holiday_rows

    def _reviewed_bundle_state(self) -> tuple[Any, dict[str, bool]]:
        """Signed expert-review bundle, or None with every requirement unsigned (fail closed)."""
        try:
            reviewed_bundle = self._lab01_bundle_loader()
            return reviewed_bundle, {requirement: True for requirement in LAB01_REQUIREMENTS}
        except Exception as exc:  # verifier/keyring failure is a blocked product state
            _log.warning(
                "lab01 reviewed bundle unavailable (%s) - payroll amounts stay hidden",
                type(exc).__name__,
            )
            return None, {requirement: False for requirement in LAB01_REQUIREMENTS}

    def _amounts_exposable_by_month(
        self,
        cur: Any,
        identity: ProductIdentity,
        store_id: str,
        months: set[str],
    ) -> dict[str, bool]:
        """Whether the close gate lets payroll amounts out, per month (one gate, every route)."""
        bundle, signed_requirements = self._reviewed_bundle_state()
        exposable: dict[str, bool] = {}
        for month in months:
            start, end = _month_bounds(month)
            _, corrections, payslips, rate_row, holiday_rows = self._close_gate_inputs(
                cur, identity, store_id, month, start, end
            )
            gate = evaluate_payroll_close_gate(
                required_requirements=LAB01_REQUIREMENTS,
                signed_requirements=signed_requirements,
                rate_row=rate_row,
                holiday_rows=holiday_rows,
                corrections=corrections,
                has_payslips=bool(payslips),
                applied_correction_ids=_applied_correction_ids(payslips),
                signed_review_target_sha256=bundle.review_target_sha256 if bundle else None,
                signed_approval_file_sha256=bundle.approval_file_sha256 if bundle else None,
                signed_reviewer_key_id=bundle.reviewer_key_id if bundle else None,
                signed_reviewed_by=bundle.reviewed_by if bundle else None,
            )
            exposable[month] = gate.amounts_exposable
        return exposable

    def payslip_amounts_exposable(
        self, identity: ProductIdentity, *, store_id: str, months: set[str]
    ) -> dict[str, bool]:
        self._require_role(identity, _READ_ROLES)
        scope = _tenant_scope(identity.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                self._require_store_access(cur, identity, store_id)
                return self._amounts_exposable_by_month(cur, identity, store_id, months)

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
                attendance, corrections, payslips, rate_row, holiday_rows = self._close_gate_inputs(
                    cur, identity, store_id, month, start, end
                )
        reviewed_bundle, signed_requirements = self._reviewed_bundle_state()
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


def _applied_correction_ids(payslips: list[Row]) -> frozenset[str]:
    """Corrections the current payslip revisions took into their input."""

    return frozenset(
        str(item) for row in payslips for item in (row.get("applied_correction_ids") or ())
    )


def _apply_approved_changes(
    session_rows: list[Row], changes: list[Row]
) -> tuple[list[Row], list[str]]:
    """Project approved corrections onto the completed work sessions used for payroll.

    Only clock times and break minutes change what is paid. A correction that changes them but
    cannot be mapped to exactly one completed session of that day is refused instead of being
    skipped, so an approved correction never disappears from payroll without anyone noticing.
    """
    rows = [dict(row) for row in session_rows]
    applied: list[str] = []
    for change in changes:
        patch = {
            key: value
            for key, value in dict(change["proposed_change"]).items()
            if key in {"actual_in", "actual_out", "break_minutes"}
        }
        if patch:
            same_day = [row for row in rows if row["work_date"] == change["work_date"]]
            if len(same_day) != 1:
                raise OperationsConflict(
                    "an approved attendance correction cannot be mapped to one completed work "
                    "session; review it before drafting payroll"
                )
            target = same_day[0]
            for key in ("actual_in", "actual_out"):
                if key in patch:
                    target[key] = _store_local_naive(datetime.fromisoformat(str(patch[key])))
            if "break_minutes" in patch:
                target["break_minutes"] = int(patch["break_minutes"])
            if _store_local_naive(target["actual_out"]) <= _store_local_naive(target["actual_in"]):
                raise OperationsConflict("an approved attendance correction leaves no worked time")
        applied.append(str(change["id"]))
    return rows, applied


_PAYSLIP_AMOUNT_FIELDS: Final = ("items", "deductions", "gross", "net", "rule_ref")


def _hide_payslip_amounts(row: Row, exposable: bool) -> Row:
    """급여 금액은 마감 게이트가 허용할 때만 관리 역할에 내보낸다. 숨길 때는 이유를 함께 알린다."""

    if exposable:
        return row
    hidden = {key: (None if key in _PAYSLIP_AMOUNT_FIELDS else value) for key, value in row.items()}
    hidden["amounts_hidden"] = True
    hidden["amounts_hidden_reason"] = "expert_review_pending"
    return hidden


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
    # 제시 액션은 서버 강제와 같은 도메인 술어로 산출한다(진단 #21) — 자체 매트릭스를 두면
    # 강제와 어긋나 "눌러도 403인 버튼"·"권한이 있는데 없는 버튼"이 생긴다.
    actions = available_correction_actions(
        actor_role=identity.role,
        actor_id=identity.actor_id,
        subject_staff_id=correction.staff_id,
        requested_by=correction.requested_by,
        state=correction.state,
    )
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

#: 확정 근무는 끝났는데 출퇴근 기록(`work_sessions`, `attendance_records`)이 전혀 없는 날의
#: 후보 근거(P71-F020). 결근 확정이 아니라 사실 확인 요청이다.
MISSING_RECORD_CANDIDATE_BASIS = "committed_shift_without_record"

#: 출근만 있고 퇴근이 없는 세션의 후보 근거(P71-F020). 퇴근 시각은 사람이 입력해야 한다.
CLOCK_OUT_MISSING_CANDIDATE_BASIS = "clock_session_without_clock_out"
#: 계획 퇴근 뒤 이 시간이 지나면 후보가 된다. 계획이 없으면 출근 뒤 16시간이다.
_CLOCK_OUT_GRACE = timedelta(hours=3)
_UNPLANNED_SESSION_OPEN_LIMIT = timedelta(hours=16)
#: 점주가 입력하는 퇴근 시각은 출근 뒤 24시간 안이어야 한다.
_CLOSE_WINDOW = timedelta(hours=24)

#: 근태 정정 후보의 **종류 어휘 전량** (PLAN_54 C6 Phase 1).
#:
#: 🔒 화면(`LaborCorrectionSection.TYPE_LABEL`)이 이것을 번역한다. 여기 값이 늘었는데
#:    표가 안 늘면 **그 값이 올 때만** 영문 코드가 한 줄 샌다 — 화면은 정상으로 보인다.
#:    `test_contract_enum_label_parity` 가 그 대조를 강제한다.
ATTENDANCE_CORRECTION_TYPES = frozenset(_ATTENDANCE_EXCEPTION_TYPE.values())

#: 후보로만 나타나고 정정 요청이 이어지지 않는 예외 종류(P71-F020). 퇴근을 누르지 않은 출근
#: 세션은 근태 기록 행이 없어 정정의 원본이 될 수 없고, 점주가 퇴근 시각을 입력해 닫는다.
CLOCK_OUT_MISSING_TYPE = "clock_out_missing"

#: 근태 예외 목록 항목이 가질 수 있는 `type` 전체. 웹 번역표가 이 목록을 모두 덮어야 한다.
ATTENDANCE_EXCEPTION_TYPES = ATTENDANCE_CORRECTION_TYPES | {CLOCK_OUT_MISSING_TYPE}

#: 일일 운영 요약의 예외 kind 어휘. 도메인 `EXCEPTION_STATUSES` 전체를 덮어야 한다 —
#: 과거 4개만 있어 sick_leave·unscheduled가 예외에서도 정상요약에서도 빠졌다(진단 #21).
#: 커버리지는 test/unit/api/test_daily_exception_kind_coverage.py가 강제한다.
_DAILY_ATTENDANCE_EXCEPTION_KIND = {
    AttendanceStatus.RECORD_MISSING: "attendance_record_missing",
    AttendanceStatus.CONFIRMED_ABSENCE: "attendance_confirmed_absence",
    AttendanceStatus.LATE: "attendance_late",
    AttendanceStatus.EARLY_LEAVE: "attendance_early_leave",
    AttendanceStatus.SICK_LEAVE: "attendance_sick_leave",
    AttendanceStatus.UNSCHEDULED: "attendance_unscheduled",
}

#: 근태에서 오지 않는 일일 예외 kind (PLAN_54 C6 Phase 1).
#:
#: 🔴 이 둘은 만들어지는 자리에 **문자열 리터럴로 박혀** 있었다. 그래서 일일 예외 어휘의
#:    정본이 두 군데로 갈렸고, 화면 라벨 표(`ChecklistJudgmentBoard.KIND_LABEL`)와
#:    대조할 대상 자체가 없었다 — 그 표는 8개를 번역하는데 그것이 맞는지 아무도 안 봤다.
DAILY_TASK_EXCEPTION_KIND = "staff_task_missing"
DAILY_MANUAL_CHECK_EXCEPTION_KIND = "manual_check_incomplete"

#: 일일 운영 요약이 낼 수 있는 **예외 kind 전량**. 화면이 번역해야 하는 집합이다.
DAILY_EXCEPTION_KINDS = frozenset(
    {DAILY_TASK_EXCEPTION_KIND, DAILY_MANUAL_CHECK_EXCEPTION_KIND}
    | set(_DAILY_ATTENDANCE_EXCEPTION_KIND.values())
)

#: 급여 마감 상태 코드 → 그 상태의 우리말(= 응답의 `completion_language`).
#:
#: 🔴 이 한국어는 **이미 응답에 실려 나가고 있었다.** 그런데 화면은 그 옆의 영문 코드를
#:    골라 그렸다 — 점주가 `blocked_pending_independent_review` 를 읽고 있었다는 뜻이다.
#:    코드와 우리말이 두 곳에서 따로 자라지 않도록 여기 한 표로 묶는다.
PAYROLL_CLOSE_STATES: Mapping[str, str] = MappingProxyType(
    {
        "blocked_pending_independent_review": "전문가 검수 대기",
        "needs_attendance_review": "출퇴근 예외 검토 중",
        "blocked_recalculation_required": "승인된 정정 반영 초안 재생성 필요",
        "not_prepared": "급여 검토용 초안 미준비",
        "ready_for_human_review": "급여 검토용 초안 준비",
    }
)

#: 급여 금액 노출을 막는 사유 **전량**(선언 순서 = 응답 순서). 화면이 번역해야 한다.
PAYROLL_CLOSE_BLOCKERS: tuple[str, ...] = (
    "independent_lab01_ed25519_review_missing_or_invalid",
    "approved_rate_or_holiday_provenance_missing",
    "attendance_corrections_unresolved",
    "approved_correction_not_bound_to_payroll_draft",
)

#: 막힌 것을 **푸는 방법** 전량. `available_actions` 로 나간다.
#:
#: 🔴 이 목록은 오래도록 아무 화면도 읽지 않았다 — 상류는 "무엇을 하면 열리는지" 를
#:    말해 왔는데 점주는 "막혔다" 까지만 봤다.
PAYROLL_CLOSE_ACTIONS: tuple[str, ...] = (
    "resolve_attendance_corrections",
    "regenerate_payroll_review_draft",
    "obtain_independent_expert_review",
)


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
    missing_record_candidates: list[Row] | None = None,
    open_session_candidates: list[Row] | None = None,
    manager_entered_count: int = 0,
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
                # 급여 검토 요구 여부는 도메인 정본이 소유한다(진단 #21 발산 조사).
                # 과거 여기서 unscheduled를 "급여 영향 없음"으로 표시했으나, 급여 엔진은
                # planned 유무를 보지 않고 실근무를 전액 지급한다 — 사실과 반대였다.
                "payroll_impact": attendance_exception_affects_payroll(
                    AttendanceStatus(str(row["status"]))
                ),
                "employee_fault_confirmed": False,
                # 점주가 직접 입력했거나 닫은 기록이면 누가 왜 입력했는지 보인다.
                "entry_provenance": (
                    {
                        "kind": row["manual_kind"],
                        "entered_by": row["manual_entered_by"],
                        "reason": row["manual_reason"],
                    }
                    if row.get("manual_kind")
                    else None
                ),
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
    # 확정 근무가 있었는데 출퇴근 기록이 전혀 없는 날. 결근으로 단정하지 않고 기존 중립 상태
    # `record_missing` 으로만 보인다. 원본 기록 행이 없어서 정정 요청은 이어지지 않는다.
    for candidate in missing_record_candidates or []:
        shift_ref = f"state:shifts:{candidate['shift_row_id']}"
        planned_hours = (candidate["end_at"] - candidate["start_at"]).total_seconds() / 3600
        items.append(
            {
                "record_ref": shift_ref,
                "shift_ref": shift_ref,
                "candidate_basis": MISSING_RECORD_CANDIDATE_BASIS,
                "work_date": candidate["work_date"],
                "staff_id": candidate["staff_id"],
                "type": _ATTENDANCE_EXCEPTION_TYPE[AttendanceStatus.RECORD_MISSING.value],
                "status": AttendanceStatus.RECORD_MISSING.value,
                "deterministic_basis": {
                    "rule_ref": MISSING_RECORD_CANDIDATE_BASIS,
                    "late_minutes": 0,
                    "early_minutes": 0,
                    "planned_hours": round(planned_hours, 6),
                    "worked_hours": 0.0,
                },
                "payroll_impact": attendance_exception_affects_payroll(
                    AttendanceStatus.RECORD_MISSING
                ),
                "employee_fault_confirmed": False,
                "correction": None,
            }
        )
        evidence.append(
            _daily_source_evidence(
                source_ref=shift_ref,
                mode=DataSourceMode.USER_INPUT,
                watermark=f"{candidate['work_date']}:no_record",
                observed_at=None,
                as_of=as_of,
                missing_fields=("source_observed_at",),
            )
        )
    # 출근만 있고 퇴근이 없는 세션. 결근이나 무단 이탈로 단정하지 않는다. 점주가 퇴근 시각을
    # 입력해 닫으면 그때 근태 기록이 만들어진다.
    for candidate in open_session_candidates or []:
        session_ref = f"state:work_sessions:{candidate['session_row_id']}"
        planned_start, planned_end = candidate["planned_start"], candidate["planned_end"]
        planned_hours = (
            (planned_end - planned_start).total_seconds() / 3600
            if isinstance(planned_start, datetime) and isinstance(planned_end, datetime)
            else 0.0
        )
        items.append(
            {
                "record_ref": session_ref,
                "session_ref": session_ref,
                "candidate_basis": CLOCK_OUT_MISSING_CANDIDATE_BASIS,
                "work_date": candidate["work_date"],
                "staff_id": candidate["staff_id"],
                "actual_in": candidate["actual_in"],
                "type": CLOCK_OUT_MISSING_TYPE,
                "status": CLOCK_OUT_MISSING_TYPE,
                "deterministic_basis": {
                    "rule_ref": CLOCK_OUT_MISSING_CANDIDATE_BASIS,
                    "late_minutes": 0,
                    "early_minutes": 0,
                    "planned_hours": round(planned_hours, 6),
                    "worked_hours": 0.0,
                },
                "payroll_impact": True,
                "employee_fault_confirmed": False,
                "entry_provenance": None,
                "correction": None,
            }
        )
        evidence.append(
            _daily_source_evidence(
                source_ref=session_ref,
                mode=DataSourceMode.USER_INPUT,
                watermark=f"{candidate['work_date']}:no_clock_out",
                observed_at=candidate["actual_in"],
                as_of=as_of,
                missing_fields=(),
            )
        )
    items.sort(key=lambda item: (str(item["work_date"]), str(item["staff_id"]), item["record_ref"]))
    return FeatureEnvelopeDTO(
        data={
            "store_id": store_id,
            "date_from": date_from,
            "date_to": date_to,
            "exceptions": items,
            "exception_counts": dict(Counter(item["type"] for item in items)),
            "manager_entered_count": manager_entered_count,
            "normal_hidden_count": normal_hidden_count,
            "normal_records_folded": True,
            "employee_fault_inference": False,
        },
        primary_capability_id="peo02",
        delivery_evidence_level=DeliveryEvidenceLevel.LOCAL_INTEGRATED,
        data_source_mode=_aggregate_source_mode(evidence),
        source_evidence=tuple(evidence),
        effect_capability=EffectCapability.INTERNAL_WRITE,
        available_actions=(
            ("request_a2_correction", "close_clock_session")
            if open_session_candidates
            else ("request_a2_correction",)
        ),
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
        datetime.combine(valid_until + timedelta(days=1), time.min, tzinfo=KST)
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
    # 노출 경계 판정은 도메인이 소유한다(진단 #21) — 여기는 결과를 DTO로 조립만 한다.
    gate = evaluate_payroll_close_gate(
        required_requirements=LAB01_REQUIREMENTS,
        signed_requirements=signed_requirements,
        rate_row=rate_row,
        holiday_rows=holiday_rows,
        corrections=corrections,
        has_payslips=bool(payslips),
        applied_correction_ids=_applied_correction_ids(payslips),
        signed_review_target_sha256=signed_review_target_sha256,
        signed_approval_file_sha256=signed_approval_file_sha256,
        signed_reviewer_key_id=signed_reviewer_key_id,
        signed_reviewed_by=signed_reviewed_by,
    )
    requirement_status = gate.requirement_status
    persisted_rules_ready = gate.persisted_rules_ready
    expert_ready = gate.expert_ready
    approved_corrections_unproven = gate.approved_corrections_unproven
    amounts_exposable = gate.amounts_exposable
    unresolved = unresolved_corrections(corrections)
    approved_corrections = approved_correction_rows(corrections)
    # evidence watermark 조립용 파생값(판정 아님 — 아래 _rule_source_evidence가 소비).
    rate_target = str(rate_row.get("review_target_sha256") or "") if rate_row else ""
    rate_approval = str(rate_row.get("approval_file_sha256") or "") if rate_row else ""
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
        common: Row = {
            "id": str(row["id"]),
            "staff_id": staff_id,
            "month": row["month"],
            "draft": True,
            "external_effect": False,
            "rate_set_version": rate_version,
            "review_status": gate.review_status,
            "calculation_scope": "deterministic_payroll_review_draft",
            "source_record_refs": tuple(attendance_refs_by_staff.get(staff_id, ())),
            "correction_refs": tuple(correction_refs_by_staff.get(staff_id, ())),
            "warnings": payslip_warning_codes(
                staff_id, unresolved=unresolved, approved=approved_corrections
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
        key=lambda row: row.get("reviewed_at") or datetime.min.replace(tzinfo=KST),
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

    # 🔒 코드 목록은 위 상수가 정본이고 여기서는 조건만 잇는다(`strict=True`). 한쪽에만
    #    코드를 더하면 조립이 즉시 터져, 화면 번역표가 조용히 낡는 일을 막는다.
    blockers = tuple(
        code
        for condition, code in zip(
            (
                not all(requirement_status.values()),
                not persisted_rules_ready,
                bool(unresolved),
                approved_corrections_unproven,
            ),
            PAYROLL_CLOSE_BLOCKERS,
            strict=True,
        )
        if condition
    )
    if not expert_ready:
        state = "blocked_pending_independent_review"
    elif unresolved:
        state = "needs_attendance_review"
    elif approved_corrections_unproven:
        state = "blocked_recalculation_required"
    elif not safe_drafts:
        state = "not_prepared"
    else:
        state = "ready_for_human_review"
    completion_language = PAYROLL_CLOSE_STATES[state]
    actions = tuple(
        action
        for condition, action in zip(
            (bool(unresolved), approved_corrections_unproven, not expert_ready),
            PAYROLL_CLOSE_ACTIONS,
            strict=True,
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
            "approved_corrections_applied_to_draft": (
                (bool(payslips) and not approved_corrections_unproven)
                if approved_corrections
                else None
            ),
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
            "blockers": blockers,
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
    manual_judgments: dict[str, list[Row]],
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
            # 🔴 **담당자를 누가 골랐나** (PLAN_57 Phase 5). 이 두 칸이 없어서 화면은
            #    `tasks.filter(overdue)` 를 `자동 처리된 것` 이라고 부르고 있었다 —
            #    봉투에 자동배정 표식이 아예 없었으므로 근거 없는 주장이었다.
            # 🔒 근거(`assignment_basis`)를 함께 싣는다. *"자동으로 골랐다"* 만 말하고
            #    *"왜 이 사람인가"* 를 못 말하면 점주는 그것을 검증할 수 없다.
            "assignment_origin": row.get("assignment_origin"),
            "assignment_basis": row.get("assignment_basis"),
            # 요청(배정)과 수행(누가 언제 완료로 표시했나)을 구별한다(P71-F022).
            # 기록 도입 전의 완료는 둘 다 None 이며 지어내지 않는다.
            "completed_at": row.get("completed_at"),
            "completed_by": row.get("completed_by"),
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
    # 🔒 화면이 읽는 `status` 는 **지금 판정**이다 — 판정이 없으면 제출 상태(`received`)로
    #    남고 화면은 그것을 `확인 필요` 로 그린다. 증빙 행의 `status` 를 덮어쓰지 않는
    #    이유가 이것이다: 원본은 그대로 두고 여기서 합친다(PLAN_57 Phase 2).
    manual_items = []
    #: 점검별 지금 판정. 아래 예외 목록과 근거 워터마크도 이 값을 읽는다.
    #: 증빙 행의 `status` 는 언제나 제출 상태(`received`)라
    #: 거기서 읽으면 FAIL·INVALID 가 보이지 않는다.
    manual_status: dict[str, str] = {}
    for row in manual_checks:
        history = manual_judgments.get(str(row["id"]), [])
        status = effective_manual_check_status(row, history)
        manual_status[str(row["id"])] = status
        latest_judgment = latest_manual_check_judgment(history)
        manual_items.append(
            {
                "id": str(row["id"]),
                "manual_id": row.get("manual_id"),
                "submitted_by": str(row["submitted_by"]) if row.get("submitted_by") else None,
                "captured_at": row["captured_at"],
                "status": status,
                # 사진 원본은 별도 열람 경로로만 연다. 봉투에는 있는지 여부만 싣고
                # 저장소 경로나 서명 URL은 싣지 않는다(P71-F016).
                "has_photo": bool(row.get("has_photo")),
                # 가장 최근 판정에 붙은 사유. 상태와 같은 행에서 읽는다.
                "judgment_note": latest_judgment.get("note") if latest_judgment else None,
                # 🔒 **화면이 짐작하지 않게 한다.** 어느 판정을 붙일 수 있는지는 도메인
                #    전이표가 정하고, 화면은 받은 것만 그린다. 짐작하면 눌렀을 때 409 가
                #    나는 버튼이 생긴다([[ui-capability-vs-backend-authority]]).
                "available_judgments": list(available_manual_check_judgments(status)),
            }
        )

    exceptions: list[dict[str, object]] = []
    exceptions.extend(
        {
            "kind": DAILY_TASK_EXCEPTION_KIND,
            "source_ref": f"state:staff_tasks:{row['id']}",
            "status": row["status"],
        }
        for row in tasks
        if row["status"] != "done"
        and isinstance(row.get("due_at"), datetime)
        and row["due_at"] <= as_of
    )
    exceptions.extend(
        {
            "kind": _DAILY_ATTENDANCE_EXCEPTION_KIND[AttendanceStatus(str(row["status"]))],
            "source_ref": f"state:attendance_records:{row['id']}",
            "status": row["status"],
        }
        for row in attendance
        if is_attendance_exception(AttendanceStatus(str(row["status"])))
    )
    exceptions.extend(
        {
            "kind": DAILY_MANUAL_CHECK_EXCEPTION_KIND,
            "source_ref": f"state:manual_checks:{row['id']}",
            "status": manual_status[str(row["id"])],
        }
        for row in manual_checks
        if manual_status[str(row["id"])] in {"FAIL", "INVALID"}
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
                watermark=f"{manual_status[str(row['id'])]}:{row['received_at']}",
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
                # 🔒 화면이 `tasks` 를 다시 세지 않게 한다 — 서버가 거른 창과 화면이 받은
                #    목록이 어긋나면(필터·페이지) 그 숫자는 조용히 거짓이 된다.
                "auto_assigned_tasks": sum(
                    row.get("assignment_origin") == TaskAssignmentOrigin.AUTO.value for row in tasks
                ),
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
        if isinstance(exc, OperationsUnavailable):
            # 🔒 503 이되 detail 이 다르다 — *"설정이 없다"* 와 *"잠깐 죽었다"* 는 다른 사실이고
            #    화면이 하는 말도 달라야 한다.
            raise HTTPException(status_code=503, detail="feature_not_configured") from exc
        if isinstance(exc, DriverError):
            # 업로드 거부(위장 파일·크기 초과 등)는 **입력 문제**다. 500 으로 새면
            # 서버 결함처럼 보이고, 그 오해가 진짜 결함을 가린다.
            raise HTTPException(status_code=422, detail="invalid_or_incomplete_input") from exc
        if isinstance(exc, IllegalTransition):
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

    @router.post("/v1/attendance/records/open-from-shift", status_code=201)
    def open_missing_record_route(
        body: AttendanceOpenFromShiftBody, request: Request
    ) -> dict[str, object]:
        try:
            record = _configured().open_missing_record(
                _identity(request), store_id=str(body.store_id), shift_id=str(body.shift_id)
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "record": record}

    @router.post("/v1/attendance/sessions/{session_id}/close", status_code=201)
    def close_clock_session_route(
        session_id: UUID, body: AttendanceCloseSessionBody, request: Request
    ) -> dict[str, object]:
        try:
            record = _configured().close_clock_session(
                _identity(request),
                store_id=str(body.store_id),
                session_id=str(session_id),
                actual_out=body.actual_out,
                break_minutes=body.break_minutes,
                early_leave_reason=body.early_leave_reason,
                reason=body.reason,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "closed", "record": record}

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

    @router.get("/v1/attendance/corrections/mine")
    def list_my_attendance_corrections_route(
        request: Request,
        store_id: Annotated[UUID, Query()],
        date_from: Annotated[date, Query()],
        date_to: Annotated[date, Query()],
    ) -> dict[str, object]:
        try:
            items = _configured().list_my_attendance_corrections(
                _identity(request),
                store_id=str(store_id),
                date_from=date_from,
                date_to=date_to,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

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

    @router.post("/v1/operations/manual-checks", status_code=201)
    def submit_manual_check_route(
        body: ManualCheckSubmitBody, request: Request
    ) -> dict[str, object]:
        """직원이 점검 사진을 올린다 (PLAN_57 Phase 3).

        🔴 이 라우트가 없어서 `manual_checks` 는 **읽는 쪽만 있고 쓰는 쪽이 통째로**
           **없었다.** 업로드 드라이버와 수신 use case 는 완성돼 있었고 호출자가 0건이었다.
        """
        try:
            data = base64.b64decode(body.content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            # 🔒 깨진 base64 는 **입력 문제**다. 500 으로 새면 서버 결함처럼 보인다.
            raise HTTPException(status_code=422, detail="invalid_or_incomplete_input") from exc
        try:
            item = _configured().submit_manual_check(
                _identity(request),
                store_id=str(body.store_id),
                manual_id=body.manual_id,
                filename=body.filename,
                content_type=body.content_type,
                data=data,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "created", "item": item}

    @router.get("/v1/operations/manual-checks/mine")
    def list_my_manual_checks_route(
        request: Request, store_id: Annotated[UUID, Query(alias="storeId")]
    ) -> dict[str, object]:
        """직원 본인의 최근 점검 사진, 현재 판정, 재확인 사유 (P71-F016)."""
        try:
            items = _configured().list_my_manual_checks(_identity(request), store_id=str(store_id))
        except Exception as exc:
            _translate(exc)
        return {"status": "ok", "items": items}

    @router.get("/v1/operations/manual-checks/{check_id}/photo")
    def read_manual_check_photo_route(check_id: UUID, request: Request) -> Response:
        """점주가 판정 전에 사진 원본을 본다 (P71-F016).

        바이트를 직접 내보낸다. 로컬 저장소 대역은 서명 URL을 만들지 못하고, 서명 URL은
        만료 전까지 다른 곳으로 전달될 수 있기 때문이다. 캐시와 타입 추측을 모두 막는다.
        """
        try:
            data, media_type = _configured().read_manual_check_photo(
                _identity(request), check_id=str(check_id)
            )
        except OperationsNotFound as exc:
            raise HTTPException(status_code=404, detail="not_found") from exc
        except Exception as exc:
            _translate(exc)
        return Response(
            content=data,
            media_type=media_type,
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": "inline",
            },
        )

    @router.post("/v1/operations/manual-checks/{check_id}/judge")
    def judge_manual_check_route(
        check_id: UUID, body: ManualCheckJudgeBody, request: Request
    ) -> dict[str, object]:
        """점주가 제출된 점검을 판정한다 (PLAN_57 Phase 4).

        🔒 증빙은 건드리지 않는다 — 판정은 별도 append-only 로그다.
        """
        try:
            item = _configured().judge_manual_check(
                _identity(request),
                check_id=str(check_id),
                judgment=body.judgment,
                idempotency_key=body.idempotency_key,
                note=body.note,
            )
        except Exception as exc:
            _translate(exc)
        return {"status": "judged", "item": item}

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

    @router.post("/v1/staff-tasks/auto-assign")
    def auto_assign_staff_task_route(
        body: StaffTaskAutoAssignBody, request: Request
    ) -> dict[str, object]:
        """점주가 *무엇을·언제까지* 를 말하고 시스템이 **누가** 를 고른다 (PLAN_57 Phase 5).

        ⚠️ **거절도 200 이다.** *정책이 없다* · *점주가 껐다* · *근무자가 없다* 는 전부
           정상적인 답이지 오류가 아니다. 4xx 로 돌려주면 화면이 *"실패했습니다"* 라고
           말하고, 점주는 고장이라고 읽고 다시 누른다
           ([[permanent-block-vs-transient-failure]]).

        🔒 그래서 결과는 **본문의 `status`** 가 가른다 — HTTP 코드가 아니라. 그리고 셋을
           한 문장으로 뭉치지 않고 `refusal` 로 **구별해** 돌려준다: 점주가 해야 할 행동이
           셋 다 다르다.
        """
        try:
            return dict(
                _configured().auto_assign_staff_task(
                    _identity(request),
                    store_id=str(body.store_id),
                    title=body.title,
                    due_at=body.due_at,
                )
            )
        except Exception as exc:
            _translate(exc)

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
        exposable = _configured().payslip_amounts_exposable(
            _identity(request), store_id=str(body.store_id), months={body.month}
        )
        return {
            "status": "created",
            "item": _hide_payslip_amounts(
                _payslip_item(slip, str(body.store_id)), exposable.get(body.month, False)
            ),
        }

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
        decoded = _decode_payslip_rows(items)
        identity = _identity(request)
        if identity.role == "staff":
            # 직원 본인 열람은 다른 질문(본인 정보 열람권)이라 관리 역할에만 건다.
            return {"status": "ok", "items": decoded}
        exposable = _configured().payslip_amounts_exposable(
            identity, store_id=str(store_id), months={str(row["month"]) for row in decoded}
        )
        return {
            "status": "ok",
            "items": [
                _hide_payslip_amounts(row, exposable.get(str(row["month"]), False))
                for row in decoded
            ],
        }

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
