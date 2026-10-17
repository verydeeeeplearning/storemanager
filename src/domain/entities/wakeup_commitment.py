"""PLAN68 K05 재개 약속 원장: 업무를 언제 다시 확인할지는 이 기록이 정한다.

`manager_cases.next_check_at` 은 화면 표시와 업무 의도를 담는 projection 이다. 실제 due 의
권위는 이 원장의 active 약속 하나이며, 같은 대상·목적에는 active 약속이 하나만 있다. 날짜
변경은 이전 약속을 supersede 하고, 중지는 cancel 한다. 두 값이 어긋나면 `next_check_state` 가
그 차이를 드러낸다. 소비(claim·run 연결)는 K06 이 맡는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from types import MappingProxyType
from uuid import UUID

from src.domain.errors import CrossTenantAccess, IllegalTransition, InvalidValue

CASE_MONITORING_RECHECK = "case_monitoring_recheck"
#: PLAN68 K08-A: 원천 변화를 확인한 재확인 뒤의 모델 재판단. 재확인과 같은 원장이 소유한다.
CASE_REASSESSMENT = "case_reassessment"
CASE_AGENT_FOLLOWUP = "case_agent_followup"
RESPONSIBILITY_ROUND = "responsibility_round"

WAKEUP_PURPOSES: MappingProxyType[str, str] = MappingProxyType(
    {
        CASE_MONITORING_RECHECK: "manager_wakeup_ledger",
        CASE_REASSESSMENT: "manager_wakeup_ledger",
        CASE_AGENT_FOLLOWUP: "manager_wakeup_ledger",
        RESPONSIBILITY_ROUND: "manager_wakeup_ledger",
    }
)
"""닫힌 목적 어휘와 실행 소유자.

🔒 소유자가 원장 하나라는 것을 이 표가 고정한다. 기존 cron 스케줄러(`automation_registry`)는 이
   목적의 약속을 만들거나 재생하지 않는다. 새 목적은 여기에 소유자와 함께 추가한다.
"""

MIN_RECURRENCE_SECONDS = 300
MAX_WAKEUP_HORIZON = timedelta(days=366)

_CODE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class WakeupSubjectKind(StrEnum):
    MANAGER_CASE = "manager_case"
    RESPONSIBILITY = "responsibility"


class WakeupStatus(StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    CANCELLED = "cancelled"
    CONSUMED = "consumed"


class NextCheckState(StrEnum):
    """화면의 다음 확인 시각과 원장의 관계."""

    NONE = "none"
    SCHEDULED = "scheduled"
    OVERDUE = "overdue"
    UNREGISTERED = "unregistered"
    MISMATCH = "mismatch"
    ORPHANED = "orphaned"


def _required(value: str | None, label: str) -> None:
    if not value or not value.strip():
        raise InvalidValue(f"{label} is required")


def _uuid(value: str | None, label: str) -> None:
    try:
        UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise InvalidValue(f"{label} must be a UUID") from exc


def _aware(value: datetime | None, label: str) -> None:
    if value is None or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{label} must be timezone-aware")


def _code(value: str, label: str) -> None:
    if not _CODE.fullmatch(value or ""):
        raise InvalidValue(f"{label} must be a lowercase code")


@dataclass(frozen=True, slots=True)
class WakeupCommitment:
    tenant_id: str
    commitment_id: str
    subject_kind: WakeupSubjectKind
    subject_id: str
    store_id: str | None
    purpose: str
    due_at: datetime
    recurrence_seconds: int | None
    status: WakeupStatus
    version: int
    supersedes_id: str | None
    source_ref: str
    reason_code: str
    created_by: str
    created_at: datetime
    closed_at: datetime | None

    def __post_init__(self) -> None:
        for value, label in (
            (self.tenant_id, "tenant_id"),
            (self.commitment_id, "commitment_id"),
            (self.subject_id, "subject_id"),
        ):
            _uuid(value, label)
        if self.store_id is not None:
            _uuid(self.store_id, "store_id")
        if self.supersedes_id is not None:
            _uuid(self.supersedes_id, "supersedes_id")
        if self.purpose not in WAKEUP_PURPOSES:
            raise InvalidValue("wakeup purpose is not in the closed vocabulary")
        if not isinstance(self.subject_kind, WakeupSubjectKind):
            raise InvalidValue("subject_kind must be a WakeupSubjectKind")
        if not isinstance(self.status, WakeupStatus):
            raise InvalidValue("status must be a WakeupStatus")
        _aware(self.due_at, "due_at")
        _aware(self.created_at, "created_at")
        if self.recurrence_seconds is not None and (
            type(self.recurrence_seconds) is not int
            or self.recurrence_seconds < MIN_RECURRENCE_SECONDS
        ):
            raise InvalidValue(f"recurrence_seconds must be at least {MIN_RECURRENCE_SECONDS}")
        if type(self.version) is not int or self.version < 1:
            raise InvalidValue("version must be a positive integer")
        _required(self.source_ref, "source_ref")
        _required(self.created_by, "created_by")
        _code(self.reason_code, "reason_code")
        if (self.status is WakeupStatus.ACTIVE) != (self.closed_at is None):
            raise InvalidValue("only an active commitment has no closed_at")
        if self.closed_at is not None:
            _aware(self.closed_at, "closed_at")

    @property
    def is_recurring(self) -> bool:
        return self.recurrence_seconds is not None


@dataclass(frozen=True, slots=True)
class WakeupScheduleChange:
    commitment: WakeupCommitment
    superseded: WakeupCommitment | None


def _close(current: WakeupCommitment, status: WakeupStatus, now: datetime) -> WakeupCommitment:
    if current.status is not WakeupStatus.ACTIVE:
        raise IllegalTransition("only an active wakeup commitment can be closed")
    _aware(now, "now")
    return replace(current, status=status, closed_at=now, version=current.version + 1)


def schedule_wakeup(
    *,
    current: WakeupCommitment | None,
    tenant_id: str,
    commitment_id: str,
    subject_kind: WakeupSubjectKind,
    subject_id: str,
    store_id: str | None,
    purpose: str,
    due_at: datetime,
    recurrence_seconds: int | None,
    source_ref: str,
    reason_code: str,
    created_by: str,
    now: datetime,
) -> WakeupScheduleChange:
    """새 active 약속을 만든다. 같은 대상·목적의 active 약속이 있으면 그것을 supersede 한다."""

    _aware(now, "now")
    _aware(due_at, "due_at")
    if due_at <= now:
        raise InvalidValue("wakeup due_at must be in the future")
    if due_at > now + MAX_WAKEUP_HORIZON:
        raise InvalidValue("wakeup due_at is beyond the scheduling horizon")
    superseded = None
    if current is not None:
        if current.tenant_id != tenant_id or current.store_id != store_id:
            raise CrossTenantAccess("wakeup commitment tenant/store scope mismatch")
        if (current.subject_kind, current.subject_id, current.purpose) != (
            subject_kind,
            subject_id,
            purpose,
        ):
            raise InvalidValue("a commitment can supersede only its own subject and purpose")
        superseded = _close(current, WakeupStatus.SUPERSEDED, now)
    commitment = WakeupCommitment(
        tenant_id=tenant_id,
        commitment_id=commitment_id,
        subject_kind=subject_kind,
        subject_id=subject_id,
        store_id=store_id,
        purpose=purpose,
        # 원장은 UTC 로 저장한다. 표시는 Asia/Seoul 로 바꾸지만 비교는 같은 순간끼리 한다.
        due_at=due_at.astimezone(UTC),
        recurrence_seconds=recurrence_seconds,
        status=WakeupStatus.ACTIVE,
        version=1,
        supersedes_id=current.commitment_id if current is not None else None,
        source_ref=source_ref,
        reason_code=reason_code,
        created_by=created_by,
        created_at=now,
        closed_at=None,
    )
    return WakeupScheduleChange(commitment=commitment, superseded=superseded)


def cancel_wakeup(
    current: WakeupCommitment, *, reason_code: str, now: datetime
) -> WakeupCommitment:
    _code(reason_code, "reason_code")
    return replace(_close(current, WakeupStatus.CANCELLED, now), reason_code=reason_code)


def consume_wakeup(current: WakeupCommitment, *, now: datetime) -> WakeupCommitment:
    """K06 재확인이 업무를 완료로 옮길 때 그 회차의 약속을 소비한 것으로 닫는다."""

    return _close(current, WakeupStatus.CONSUMED, now)


def next_check_state(
    *, next_check_at: datetime | None, active: WakeupCommitment | None, now: datetime
) -> NextCheckState:
    """화면이 보여 줄 다음 확인이 원장에 등록된 약속인지 구분한다.

    🔒 원장에 없는 시각을 '예정' 으로 표시하지 않는다. 원장과 다르면 그 차이를 그대로 드러낸다.
    """

    _aware(now, "now")
    if next_check_at is not None:
        _aware(next_check_at, "next_check_at")
    if active is None:
        return NextCheckState.NONE if next_check_at is None else NextCheckState.UNREGISTERED
    if active.status is not WakeupStatus.ACTIVE:
        raise InvalidValue("next_check_state compares only the active commitment")
    if next_check_at is None:
        return NextCheckState.ORPHANED
    if next_check_at != active.due_at:
        return NextCheckState.MISMATCH
    return NextCheckState.OVERDUE if active.due_at <= now else NextCheckState.SCHEDULED
