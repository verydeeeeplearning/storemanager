"""Native 반복 책임: 사람이 접수한 선언을 부모로 인수하고, 회차 키와 중지 전이를 정한다.

PLAN_70 Phase 7.1. 이 모듈은 값만 계산하며 활성화, 예약, 실행 권한을 주지 않는다.

- 부모는 사람이 접수한 원 snapshot 하나에서 생긴다. 원 snapshot, review hash, JSON은 바꾸지
  않고, 부모는 접수자와 검토 기간과 중지 상태만 가진다.
- 회차 키는 원 snapshot, 부모의 stop epoch, slot 순번을 묶는다. 같은 키의 재실행은 같은 회차로
  수렴하고, 중지 뒤의 새 epoch는 이전 키를 다시 쓰지 않는다.
- 밀린 회차는 가장 최근 slot 하나로 합친다(P6). 중지된 부모는 어떤 시각에도 회차가 없다(P7).
- 회차의 업무 날짜는 그 회차 slot의 한국 날짜다(D5). 원 검토가 말한 날짜를 반복해서 쓰지 않는다.
- 옛 PLAN68 `ResponsibilityRound`는 Phase 8에서 제거되므로 쓰지 않는다. 순수 계산인
  `latest_reviewed_slot`만 재사용한다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid5

from src.domain.entities.manager_recurring_intent import (
    ManagerResponsibilitySchedule,
    latest_reviewed_slot,
)
from src.domain.entities.manager_responsibility import _aware, _integer, _uuid
from src.domain.errors import IllegalTransition, InvalidValue, ManagerContractConflict
from src.domain.services.korea_time import kst_date

_ROLES = frozenset({"owner", "hq_admin", "store_manager"})
_KEY_PREFIX = "native-responsibility-round"

#: 이미 시작된 검토 기간에 인수한 부모의 첫 확인은 다음 tick이 처리한다.
#: 약속은 미래 시각만 허용하므로 인수 시각에 이 간격을 더한다.
NATIVE_FIRST_WAKE_DELAY = timedelta(seconds=1)


class NativeResponsibilityState(StrEnum):
    ACTIVE = "active"
    STOPPED = "stopped"


def native_responsibility_id(tenant_id: str, snapshot_id: str) -> str:
    """원 snapshot당 부모 하나. 재인수와 backlog 인수가 같은 ID를 얻는다."""
    return str(uuid5(UUID(tenant_id), f"native-responsibility:{snapshot_id}"))


def native_round_business_date(slot_at: datetime) -> date:
    """D5: 회차 업무는 그 slot의 한국 날짜로 일한다. SQL도 같은 날짜를 다시 계산한다."""
    return kst_date(slot_at)


@dataclass(frozen=True, slots=True)
class NativeResponsibility:
    tenant_id: str
    snapshot_id: str
    origin_case_id: str
    store_id: str
    accepted_by: str
    acting_for_role: str
    feature_id: str
    schedule: ManagerResponsibilitySchedule
    expires_at: datetime
    created_at: datetime
    state: NativeResponsibilityState = NativeResponsibilityState.ACTIVE
    version: int = 1
    stop_epoch: int = 0
    stopped_at: datetime | None = None

    def __post_init__(self) -> None:
        for label in ("tenant_id", "snapshot_id", "origin_case_id", "store_id", "accepted_by"):
            _uuid(getattr(self, label), label)
        if self.acting_for_role not in _ROLES:
            raise InvalidValue("a native responsibility keeps its acceptor's operations role")
        if not isinstance(self.feature_id, str) or not self.feature_id.strip():
            raise InvalidValue("a native responsibility keeps its reviewed business feature")
        if not isinstance(self.schedule, ManagerResponsibilitySchedule):
            raise InvalidValue("a native responsibility requires its exact reviewed schedule")
        _aware(self.expires_at, "responsibility retention expiry")
        _aware(self.created_at, "responsibility created_at")
        if self.schedule.ends_at > self.expires_at:
            raise InvalidValue("responsibility retention must cover the whole reviewed window")
        if not isinstance(self.state, NativeResponsibilityState):
            raise InvalidValue("responsibility state is outside its vocabulary")
        _integer(self.version, "responsibility version", 1)
        _integer(self.stop_epoch, "responsibility stop epoch", 0)
        if (self.state is NativeResponsibilityState.STOPPED) != (self.stopped_at is not None):
            raise InvalidValue("only a stopped responsibility has a stop time")
        if self.stopped_at is not None:
            _aware(self.stopped_at, "responsibility stopped_at")

    @property
    def responsibility_id(self) -> str:
        return native_responsibility_id(self.tenant_id, self.snapshot_id)

    @property
    def first_commitment_id(self) -> str:
        return str(uuid5(UUID(self.tenant_id), f"{self.first_source_ref}"))

    @property
    def first_source_ref(self) -> str:
        return f"{_KEY_PREFIX}:{self.snapshot_id}:e{self.stop_epoch}:first"

    def is_open(self, now: datetime) -> bool:
        """진행 중인 부모. 검토 기간이 끝났거나 중지됐으면 열려 있지 않다."""
        _aware(now, "responsibility clock")
        return (
            self.state is NativeResponsibilityState.ACTIVE
            and now < self.schedule.ends_at
            and now < self.expires_at
        )


@dataclass(frozen=True, slots=True)
class NativeResponsibilityRound:
    tenant_id: str
    responsibility_id: str
    snapshot_id: str
    stop_epoch: int
    ordinal: int
    slot_at: datetime
    next_due_at: datetime | None

    def __post_init__(self) -> None:
        for label in ("tenant_id", "responsibility_id", "snapshot_id"):
            _uuid(getattr(self, label), label)
        _integer(self.stop_epoch, "round stop epoch", 0)
        _integer(self.ordinal, "round ordinal", 0)
        _aware(self.slot_at, "round slot")
        if self.next_due_at is not None:
            _aware(self.next_due_at, "next round due")
            if self.next_due_at <= self.slot_at:
                raise InvalidValue("the next round must follow its slot")

    @property
    def key(self) -> str:
        return f"{_KEY_PREFIX}:{self.snapshot_id}:e{self.stop_epoch}:r{self.ordinal}"

    @property
    def round_id(self) -> str:
        return str(uuid5(UUID(self.tenant_id), self.key))

    @property
    def case_id(self) -> str:
        return str(uuid5(UUID(self.round_id), "case"))

    @property
    def business_date(self) -> date:
        return native_round_business_date(self.slot_at)

    @property
    def next_source_ref(self) -> str | None:
        if self.next_due_at is None:
            return None
        return f"{_KEY_PREFIX}:{self.snapshot_id}:e{self.stop_epoch}:r{self.ordinal + 1}"

    @property
    def next_commitment_id(self) -> str | None:
        """다음 약속의 ID는 회차가 정한다. 재실행이 같은 약속을 가리킨다."""
        if self.next_due_at is None:
            return None
        return str(uuid5(UUID(self.round_id), "next-wakeup"))


def first_wakeup_due_at(schedule: ManagerResponsibilitySchedule, *, now: datetime) -> datetime:
    """인수할 때 등록하는 첫 약속 시각. 기간 시작 전이면 시작 시각, 아니면 다음 tick이다."""
    _aware(now, "first wakeup clock")
    return max(schedule.starts_at, now + NATIVE_FIRST_WAKE_DELAY)


def plan_native_round(
    responsibility: NativeResponsibility, *, now: datetime
) -> NativeResponsibilityRound | None:
    """부모의 가장 최근 slot 회차 하나. 중지됐거나 기간 밖이면 회차가 없다(P6, P7)."""
    _aware(now, "round planning clock")
    if (
        responsibility.state is not NativeResponsibilityState.ACTIVE
        or now >= responsibility.expires_at
    ):
        return None
    slot = latest_reviewed_slot(responsibility.schedule, now=now)
    if slot is None:
        return None
    ordinal, slot_at = slot
    following = slot_at + timedelta(seconds=responsibility.schedule.recurrence_seconds)
    return NativeResponsibilityRound(
        tenant_id=responsibility.tenant_id,
        responsibility_id=responsibility.responsibility_id,
        snapshot_id=responsibility.snapshot_id,
        stop_epoch=responsibility.stop_epoch,
        ordinal=ordinal,
        slot_at=slot_at,
        next_due_at=following if following < responsibility.schedule.ends_at else None,
    )


def stop_native_responsibility(
    responsibility: NativeResponsibility,
    *,
    expected_version: int,
    expected_stop_epoch: int,
    now: datetime,
) -> NativeResponsibility:
    """중지는 version과 epoch를 함께 비교하는 CAS다. 이미 중지된 부모는 다시 중지되지 않는다."""
    _aware(now, "responsibility stop clock")
    if (
        responsibility.state is not NativeResponsibilityState.ACTIVE
        or responsibility.version != expected_version
        or responsibility.stop_epoch != expected_stop_epoch
    ):
        raise ManagerContractConflict("responsibility changed before it could be stopped")
    return replace(
        responsibility,
        state=NativeResponsibilityState.STOPPED,
        version=responsibility.version + 1,
        stop_epoch=responsibility.stop_epoch + 1,
        stopped_at=now,
    )


def admit_native_round(responsibility: NativeResponsibility) -> NativeResponsibility:
    """회차를 처음 등록하면 부모의 활동 version이 하나 올라간다. 같은 관측의 중지는 409다."""
    if responsibility.state is not NativeResponsibilityState.ACTIVE:
        raise IllegalTransition("a stopped responsibility admits no round")
    return replace(responsibility, version=responsibility.version + 1)


def resume_native_responsibility(responsibility: NativeResponsibility) -> NativeResponsibility:
    """재개는 지원하지 않는다. 중지된 책임을 다시 맡기려면 새 검토를 접수해야 한다."""
    raise IllegalTransition(
        "a responsibility cannot resume; a new review must be accepted instead"
        if responsibility.state is NativeResponsibilityState.STOPPED
        else "a responsibility that is not stopped has nothing to resume"
    )
