"""스케줄 도메인 — 교대(Shift)·직원 프로필·근로기준법 제약/충돌 결과 VO.

PLAN_05 PEO-01 Phase 1 · SPEC §8.2. 결정적 제약 체크(LLM 없음)의 값 표현.
제약 판정 규칙은 services/labor_constraints.py(단일 모듈 캡슐화, PLAN_31 T5-F2).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from ..errors import ConsentRequired, InvalidValue, ThirdPartyDataRejected


class ConstraintCode(StrEnum):
    """근로기준법 제약 위반 코드 — 결정적 룰엔진 산출(추정 없음)."""

    WEEKLY_HOURS_EXCEEDED = "weekly_hours_exceeded"  # 제53조 주52h 초과
    INSUFFICIENT_BREAK = "insufficient_break"  # 제54조 휴게 미준수
    CONSECUTIVE_DAYS_EXCEEDED = "consecutive_days_exceeded"  # 제55조 주휴일 미보장
    MINOR_NIGHT_WORK = "minor_night_work"  # 제70조 연소자 야간근로 금지
    MINOR_HOURS_EXCEEDED = "minor_hours_exceeded"  # 제69조 연소자 근로시간 한도


class ConflictCode(StrEnum):
    """스케줄 충돌 코드 — 배정 무결성."""

    DOUBLE_BOOKING = "double_booking"  # 동일 직원 시간 중복 배정
    INSUFFICIENT_BREAK = "insufficient_break"  # 휴게 미준수(교대 내)


@dataclass(frozen=True)
class StaffProfile:
    """직원 프로필 — 제약 판정에 필요한 최소 속성. 동의·선호 확장은 Phase 2.

    is_minor는 연소자(18세 미만, 제69·70조 보호대상) 여부. 미상이면 프로필을 만들지
    않고(또는 명시하지 않고) 룰엔진이 InsufficientInputError를 던지게 한다(추정 금지).
    """

    staff_id: str
    is_minor: bool = False
    # 입사일 — 연차·퇴직금 계속근로기간 산정용(LAB-01 §9-7). None=미상 → 자격 판정 use case가
    # 추정하지 않고 fail-closed(InsufficientInputError) 한다.
    hire_date: date | None = None


@dataclass(frozen=True)
class Shift:
    """교대 1건. start_at/end_at은 매장 로컬 naive datetime(now() 미사용·주입)."""

    shift_id: str
    staff_id: str
    start_at: datetime
    end_at: datetime
    break_minutes: int = 0

    def __post_init__(self) -> None:
        if self.end_at <= self.start_at:
            raise InvalidValue(f"교대 종료가 시작 이전/동일: {self.shift_id}")
        if self.break_minutes < 0:
            raise InvalidValue(f"휴게시간 음수: {self.shift_id}")

    @property
    def gross_hours(self) -> float:
        """근무 구간 총시간(휴게 포함)."""
        return round((self.end_at - self.start_at).total_seconds() / 3600, 6)

    @property
    def worked_hours(self) -> float:
        """실근로시간 = 총시간 - 휴게(주52h·연소자 한도 산정 기준)."""
        return round(self.gross_hours - self.break_minutes / 60, 6)


class EmploymentStatus(StrEnum):
    """고용 상태 — APPLICANT(지원자·제3자)는 등록 금지(개인정보보호법, D6)."""

    EMPLOYED = "employed"
    APPLICANT = "applicant"


@dataclass(frozen=True)
class TimeWindow:
    """시간 구간(가용시간·선호·수요 슬롯 공용). naive datetime(주입)."""

    start_at: datetime
    end_at: datetime

    def __post_init__(self) -> None:
        if self.end_at <= self.start_at:
            raise InvalidValue("TimeWindow 종료가 시작 이전/동일")

    def overlaps(self, other: TimeWindow) -> bool:
        return self.start_at < other.end_at and other.start_at < self.end_at

    def contains(self, other: TimeWindow) -> bool:
        return self.start_at <= other.start_at and other.end_at <= self.end_at


@dataclass(frozen=True)
class Availability:
    """직원 가용시간(USER-INPUT). windows 안에서만 배정 가능."""

    staff_id: str
    windows: tuple[TimeWindow, ...] = ()


@dataclass(frozen=True)
class StaffPreference:
    """직원별 가중치·선호도 — 현장제약 수용을 위한 생성 알고리즘 동적조정 입력(D5).

    weight: 배정 우선 가중치(>0, 클수록 더 많은 시간 선호). preferred/avoid는 선호/기피 구간.
    """

    staff_id: str
    weight: float = 1.0
    preferred: tuple[TimeWindow, ...] = ()
    avoid: tuple[TimeWindow, ...] = ()

    def __post_init__(self) -> None:
        if self.weight <= 0:
            raise InvalidValue(f"가중치는 양수여야 함: {self.weight}")


@dataclass(frozen=True)
class StaffingDemand:
    """시간 슬롯별 필요 인원 수요."""

    window: TimeWindow
    required_headcount: int

    def __post_init__(self) -> None:
        if self.required_headcount < 0:
            raise InvalidValue(f"필요 인원 음수: {self.required_headcount}")


@dataclass(frozen=True)
class StaffRegistration:
    """직원 등록 — 개인정보보호법 동의 게이트(D6). 생성 시점에 불변식 강제(방어적).

    - 고용된 직원만(EMPLOYED). 지원자/제3자(APPLICANT) 등록 → ThirdPartyDataRejected.
    - 본인 동의 증빙(self_consent_ref) 필수. 빈 값 → ConsentRequired.
    """

    staff_id: str
    name: str
    employment_status: EmploymentStatus
    self_consent_ref: str
    is_minor: bool = False
    hire_date: date | None = None  # 계속근로기간 산정용(LAB-01 §9-7). None=미상 → 판정 fail-closed.

    def __post_init__(self) -> None:
        if not self.staff_id.strip() or not self.name.strip():
            raise InvalidValue("직원 등록에 staff_id·name 필수")
        if self.employment_status is not EmploymentStatus.EMPLOYED:
            raise ThirdPartyDataRejected(
                f"미고용/제3자 등록 금지: {self.staff_id} ({self.employment_status})"
            )
        if not self.self_consent_ref.strip():
            raise ConsentRequired(f"본인 동의 증빙 없음: {self.staff_id}")

    def to_profile(self) -> StaffProfile:
        """제약 판정용 프로필로 투영(연소자 여부·입사일 보존)."""
        return StaffProfile(
            staff_id=self.staff_id, is_minor=self.is_minor, hire_date=self.hire_date
        )


@dataclass(frozen=True)
class ConstraintViolation:
    """근로기준법 위반 1건. rule_ref는 법제처→OKF RuleReference 근거(면책)."""

    code: ConstraintCode
    staff_id: str
    detail: str
    rule_ref: str


@dataclass(frozen=True)
class ScheduleConflict:
    """스케줄 충돌 1건(중복 배정·휴게 미준수)."""

    code: ConflictCode
    staff_id: str
    detail: str
