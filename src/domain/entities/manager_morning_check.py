"""아침 점검(PLAN_70 7.8)과 점주 설정(사용자 결정 D2-10): 매장 설정이 하루 1회 점검을 엽니다.

- 점검은 사람 접수가 아닙니다. 사람이 접수한 snapshot을 만들거나 빌리지 않으므로 반복 책임의
  '사람이 접수한 것만 책임이 된다' 불변식을 완화하지 않습니다.
- 시스템 기본값은 꺼짐입니다. 켜기, 점검 시각, 매장 월 비용 한도는 점주(owner) 또는 본사 관리자가
  설정 화면에서 정합니다. 운영자가 환경 변수로 정한 값에 기대지 않습니다.
- 켜려면 시각, 월 비용 한도, 근거·동의 확인이 모두 있어야 하며 확인한 사람과 시각을 기록합니다.
- 점검 날짜는 한국 날짜 하나뿐입니다. 아무도 실행하지 않은 지난 날짜는 다시 열지 않습니다.
- 켜는 날 점검 시각이 이미 지났으면 다음 날부터 시작합니다. 켜자마자 모델 비용이 드는 점검이
  도는 일이 없습니다.
- 켜진 상태에서 점검 시각을 바꾸면 다음 한국 날짜부터 적용합니다. 오늘 점검은 바꾸기 전 시각을
  따릅니다.
- 매장 월 비용 한도는 점검 run을 만들기 전에만 판단합니다. 한도 이상이면 모델을 부르지 않습니다.

이 모듈은 시계를 갖지 않습니다. 현재 시각은 호출자가 넘깁니다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid5

from src.domain.entities.manager_responsibility import _aware, _integer, _uuid
from src.domain.errors import (
    DomainError,
    IllegalTransition,
    InvalidValue,
    ManagerContractConflict,
    PermissionDenied,
)
from src.domain.services.korea_time import KST, kst_date

MORNING_POLICY_REF = "manager.morning_check.v1"
#: 점주가 켤 때 확인하는 근거·동의 문구의 버전. 문구가 바뀌면 새 버전을 만들어 다시 확인받습니다.
MORNING_BASIS_REF = "manager.morning_check.basis.v1"
#: mgr01이 소유한 기능 중 하나를 빌립니다. 점검은 세 기능을 가로지르므로 전용 표기가 필요합니다.
MORNING_CASE_FEATURE_ID = "F05"
MORNING_CASE_SOURCE_TYPE = "manager_morning_check"
MORNING_CASE_TITLE = "오늘 아침 점검"
MORNING_ROLES = frozenset({"owner", "hq_admin"})

#: 점검 시각으로 고를 수 있는 범위(한국 시간)와 단위. 아침 점검이므로 05:00~11:30, 30분 단위입니다.
#: 점검은 tick이 시각 이후 처음 도는 때 열리므로 1분 단위의 정밀도는 의미가 없습니다.
MORNING_CHECK_FIRST_MINUTE = 5 * 60
MORNING_CHECK_LAST_MINUTE = 11 * 60 + 30
MORNING_CHECK_STEP_MINUTES = 30
#: 매장 월 비용 한도의 시스템 안전 상한(원). 오입력(0이 몇 개 더 붙은 값)을 막는 장치이며 사용자가
#: 입력한 값보다 우선합니다. 이 값을 넘는 한도는 저장되지 않습니다. 같은 값이 migration 0252의
#: CHECK 제약에 있고, 두 값이 같은지는 시험이 대조합니다.
MORNING_BUDGET_SYSTEM_CEILING_KRW = 300_000

_CHECK_TIME = re.compile(r"(\d{2}):(\d{2})")


class MorningCheckNotSetUp(DomainError):
    """The store has no morning setting yet; the owner has not saved one."""


class MorningCheckInvalid(InvalidValue):
    """점주가 보낸 값이 아침 점검 설정 규칙에 맞지 않습니다. `code`는 화면이 읽는 고정 값입니다."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class MorningCheckState(StrEnum):
    ON = "on"
    OFF = "off"


class MorningDayOutcome(StrEnum):
    OPENED = "opened"
    BUDGET_EXHAUSTED = "budget_exhausted"


def morning_setting_id(tenant_id: str, store_id: str) -> str:
    """매장당 설정 하나. 어느 요청이 먼저 만들어도 같은 ID를 얻습니다."""
    _uuid(tenant_id, "morning tenant")
    _uuid(store_id, "morning store")
    return str(uuid5(UUID(tenant_id), f"morning-setting:{store_id}"))


def morning_day_id(tenant_id: str, store_id: str, business_date: date) -> str:
    _uuid(tenant_id, "morning tenant")
    _uuid(store_id, "morning store")
    return str(uuid5(UUID(tenant_id), f"morning-day:{store_id}:{business_date.isoformat()}"))


def morning_case_id(day_id: str) -> str:
    _uuid(day_id, "morning day")
    return str(uuid5(UUID(day_id), "case"))


def morning_source_ref(setting_id: str, business_date: date) -> str:
    return f"morning-check:{setting_id}:{business_date.isoformat()}"


def morning_slot_at(business_date: date, check_minute: int) -> datetime:
    """그 한국 날짜의 점검 시각."""
    _integer(check_minute, "morning check minute", 0)
    if check_minute > 1439:
        raise InvalidValue("morning check minute must be within one day")
    return datetime.combine(business_date, time(check_minute // 60, check_minute % 60), tzinfo=KST)


def format_check_time(check_minute: int) -> str:
    return f"{check_minute // 60:02d}:{check_minute % 60:02d}"


def parse_check_time(value: object) -> int:
    """'HH:MM' 형식의 점검 시각을 분으로 바꿉니다. 허용 범위와 단위를 벗어나면 거절합니다."""
    match = _CHECK_TIME.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise MorningCheckInvalid(
            "morning_check_time_invalid", "the check time must be written as HH:MM"
        )
    return validate_check_minute(int(match.group(1)) * 60 + int(match.group(2)))


def validate_check_minute(minute: object) -> int:
    if (
        type(minute) is not int
        or not MORNING_CHECK_FIRST_MINUTE <= minute <= MORNING_CHECK_LAST_MINUTE
        or minute % MORNING_CHECK_STEP_MINUTES
    ):
        raise MorningCheckInvalid(
            "morning_check_time_invalid",
            "the check time must be a half hour between 05:00 and 11:30",
        )
    return minute


def validate_monthly_budget(value: object) -> int:
    """월 비용 한도는 0을 넘는 정수이며 시스템 안전 상한을 넘을 수 없습니다."""
    if type(value) is not int or not 1 <= value <= MORNING_BUDGET_SYSTEM_CEILING_KRW:
        raise MorningCheckInvalid(
            "morning_check_budget_invalid",
            "the monthly limit must be a whole amount from 1 to "
            f"{MORNING_BUDGET_SYSTEM_CEILING_KRW}",
        )
    return value


@dataclass(frozen=True, slots=True)
class MorningCheckSetting:
    tenant_id: str
    store_id: str
    state: MorningCheckState
    version: int
    epoch: int
    check_minute: int | None
    monthly_budget_krw: int | None
    created_at: datetime
    changed_at: datetime
    changed_by: str | None = None
    changed_by_role: str | None = None
    #: 점검 시각 변경이 아직 적용되지 않은 동안, 오늘까지 적용 중인 이전 시각.
    previous_check_minute: int | None = None
    #: `check_minute`가 적용되기 시작하는 한국 날짜. 그 전 날짜는 이전 시각을 따릅니다.
    check_minute_effective_from: date | None = None
    #: 켠 뒤 점검이 열릴 수 있는 첫 한국 날짜. 꺼져 있으면 없습니다.
    active_from: date | None = None
    basis_confirmed_by: str | None = None
    basis_confirmed_at: datetime | None = None
    basis_confirmed_role: str | None = None
    basis_ref: str | None = None

    def __post_init__(self) -> None:
        _uuid(self.tenant_id, "morning tenant")
        _uuid(self.store_id, "morning store")
        if not isinstance(self.state, MorningCheckState):
            raise InvalidValue("morning check state is outside its vocabulary")
        _integer(self.version, "morning check version", 1)
        _integer(self.epoch, "morning check epoch", 0)
        for minute, label in (
            (self.check_minute, "morning check minute"),
            (self.previous_check_minute, "morning previous check minute"),
        ):
            if minute is not None:
                _integer(minute, label, 0)
                if minute > 1439:
                    raise InvalidValue("morning check minute must be within one day")
        if self.monthly_budget_krw is not None:
            _integer(self.monthly_budget_krw, "morning monthly budget", 0)
        _aware(self.created_at, "morning check created_at")
        _aware(self.changed_at, "morning check changed_at")
        if self.changed_by is not None:
            _uuid(self.changed_by, "morning check changed_by")
        if self.changed_by_role is not None and self.changed_by_role not in MORNING_ROLES:
            raise InvalidValue("morning check changed_by_role must be an owner or head office")
        if (self.previous_check_minute is None) != (self.check_minute_effective_from is None):
            raise InvalidValue("a pending check time needs both its old time and its first day")
        if self.basis_confirmed_by is not None:
            _uuid(self.basis_confirmed_by, "morning check basis_confirmed_by")
        if self.basis_confirmed_at is not None:
            _aware(self.basis_confirmed_at, "morning check basis_confirmed_at")
        if self.basis_confirmed_role is not None and self.basis_confirmed_role not in MORNING_ROLES:
            raise InvalidValue("morning check basis role must be an owner or head office")
        if self.state is MorningCheckState.ON:
            self._require_complete_on()

    def _require_complete_on(self) -> None:
        if self.check_minute is None:
            raise InvalidValue("an on morning check needs its check time")
        if self.monthly_budget_krw is None or self.monthly_budget_krw < 1:
            raise InvalidValue("an on morning check needs a monthly limit above zero")
        if self.active_from is None:
            raise InvalidValue("an on morning check needs the first day it may open")
        if (
            self.basis_confirmed_by is None
            or self.basis_confirmed_at is None
            or self.basis_confirmed_role is None
            or not self.basis_ref
        ):
            raise InvalidValue("an on morning check needs its basis and consent confirmation")

    @property
    def setting_id(self) -> str:
        return morning_setting_id(self.tenant_id, self.store_id)

    def check_minute_on(self, business_date: date) -> int | None:
        """그 한국 날짜에 적용되는 점검 시각. 변경한 시각은 적용 시작일부터 따릅니다."""
        if (
            self.check_minute_effective_from is not None
            and business_date < self.check_minute_effective_from
        ):
            return self.previous_check_minute
        return self.check_minute


@dataclass(frozen=True, slots=True)
class MorningDayPlan:
    business_date: date
    slot_at: datetime


def plan_morning_day(setting: MorningCheckSetting, *, now: datetime) -> MorningDayPlan | None:
    """지금 한국 날짜의 점검 하나. 꺼졌거나 시작일 전이거나 시각 전이면 없습니다."""
    _aware(now, "morning check clock")
    if setting.state is not MorningCheckState.ON:
        return None
    day = kst_date(now)
    if setting.active_from is None or day < setting.active_from:
        return None
    minute = setting.check_minute_on(day)
    if minute is None:
        return None
    slot = morning_slot_at(day, minute)
    if now < slot:
        return None
    return MorningDayPlan(day, slot)


def change_morning_check(  # noqa: PLR0913 - one owner request carries all of these facts
    current: MorningCheckSetting | None,
    *,
    tenant_id: str,
    store_id: str,
    actor_id: str,
    actor_role: str,
    enabled: bool,
    check_minute: int | None,
    monthly_budget_krw: int | None,
    basis_confirmed: bool,
    expected_version: int,
    expected_epoch: int,
    now: datetime,
) -> MorningCheckSetting:
    """점주의 저장 요청 하나를 적용합니다. 켜기, 끄기, 값 변경이 모두 version CAS입니다.

    - 저장된 행이 없으면 version 0, epoch 0을 기대해야 하고, 결과는 version 1입니다.
    - epoch는 켜짐과 꺼짐이 바뀔 때만 올라갑니다. 값만 바꾸면 version만 올라갑니다.
    - 켜는 요청은 시각, 월 비용 한도, 근거·동의 확인(`basis_confirmed is True`)이 필요합니다.
    """
    _aware(now, "morning check clock")
    _uuid(tenant_id, "morning tenant")
    _uuid(store_id, "morning store")
    _uuid(actor_id, "morning actor")
    if actor_role not in MORNING_ROLES:
        raise PermissionDenied("only an owner or head office can change the morning check")
    if type(enabled) is not bool:
        raise InvalidValue("morning check change needs an explicit on or off")
    observed = (current.version, current.epoch) if current else (0, 0)
    if (expected_version, expected_epoch) != observed:
        raise ManagerContractConflict("morning check changed before it could be updated")
    new_minute = None if check_minute is None else validate_check_minute(check_minute)
    new_budget = None if monthly_budget_krw is None else validate_monthly_budget(monthly_budget_krw)

    was_on = current is not None and current.state is MorningCheckState.ON
    minute = new_minute if new_minute is not None else (current.check_minute if current else None)
    budget = (
        new_budget if new_budget is not None else (current.monthly_budget_krw if current else None)
    )
    if current is None and not enabled and minute is None and budget is None:
        raise IllegalTransition("there is nothing to save for the morning check")
    unchanged = (
        current is not None
        and enabled == was_on
        and minute == current.check_minute
        and budget == current.monthly_budget_krw
    )
    if unchanged:
        raise IllegalTransition(
            f"the morning check is already {'on' if enabled else 'off'} with these values"
        )

    today = kst_date(now)
    values: dict[str, Any] = {
        "state": MorningCheckState.ON if enabled else MorningCheckState.OFF,
        "check_minute": minute,
        "monthly_budget_krw": budget,
        "version": (current.version if current else 0) + 1,
        "epoch": (current.epoch if current else 0) + (1 if enabled != was_on else 0),
        "changed_at": now,
        "changed_by": actor_id,
        "changed_by_role": actor_role,
    }
    if enabled and not was_on:
        if minute is None:
            raise MorningCheckInvalid(
                "morning_check_time_required", "turning the morning check on needs a check time"
            )
        if budget is None:
            raise MorningCheckInvalid(
                "morning_check_budget_required",
                "turning the morning check on needs a monthly limit for the store",
            )
        if basis_confirmed is not True:
            raise MorningCheckInvalid(
                "morning_check_basis_required",
                "turning the morning check on needs the basis and consent confirmation",
            )
        first_day = today if now < morning_slot_at(today, minute) else today + timedelta(days=1)
        values.update(
            previous_check_minute=None,
            check_minute_effective_from=None,
            active_from=first_day,
            basis_confirmed_by=actor_id,
            basis_confirmed_at=now,
            basis_confirmed_role=actor_role,
            basis_ref=MORNING_BASIS_REF,
        )
    elif enabled:
        assert current is not None  # 이미 켜져 있던 설정입니다.
        if minute != current.check_minute:
            # 켜진 채로 시각을 바꾸면 오늘 점검은 적용 중인 시각을 따르고, 새 시각은 내일부터입니다.
            values.update(
                previous_check_minute=current.check_minute_on(today),
                check_minute_effective_from=today + timedelta(days=1),
            )
    else:
        # 꺼져 있는 동안에는 점검이 열리지 않으므로 값은 바로 적용되고 시작일은 비웁니다.
        values.update(
            previous_check_minute=None, check_minute_effective_from=None, active_from=None
        )
    base = current or MorningCheckSetting(
        tenant_id=tenant_id,
        store_id=store_id,
        state=MorningCheckState.OFF,
        version=1,
        epoch=0,
        check_minute=None,
        monthly_budget_krw=None,
        created_at=now,
        changed_at=now,
    )
    return replace(base, **values)


def decide_morning_budget(*, spent_krw: int, cap_krw: int) -> MorningDayOutcome:
    """한도 이상 썼으면 모델을 부르기 전에 멈춥니다. 한도 0은 항상 멈춥니다."""
    for value, label in ((spent_krw, "spent"), (cap_krw, "cap")):
        if type(value) is not int or value < 0:
            raise InvalidValue(f"morning budget {label} must be a whole non-negative amount")
    return MorningDayOutcome.OPENED if spent_krw < cap_krw else MorningDayOutcome.BUDGET_EXHAUSTED
