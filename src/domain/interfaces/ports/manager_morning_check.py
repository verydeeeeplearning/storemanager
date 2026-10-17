"""PLAN_70 Phase 7.8과 사용자 결정 D2-10: 아침 점검의 점주 설정과 하루 점검 열기 포트.

모든 호출은 자기 트랜잭션에서 현재 membership, 서비스 주체, 설정 상태를 다시 확인합니다.
호출자는 행위자, 매장 범위, 날짜, epoch를 정하지 않습니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal, Protocol

MorningDayStatus = Literal["opened", "budget_exhausted", "dormant"]
MorningRole = Literal["owner", "hq_admin"]


@dataclass(frozen=True, slots=True)
class MorningDayResult:
    """한 매장의 오늘 점검 시도 결과. 이미 열린 날이나 시각 전인 매장은 결과가 없습니다."""

    status: MorningDayStatus
    store_id: str
    business_date: date | None = None
    run_id: str | None = None
    child_case_id: str | None = None
    day_id: str | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class MorningLastCheck:
    business_date: date
    outcome: Literal["opened", "budget_exhausted"]


@dataclass(frozen=True, slots=True)
class MorningCheckView:
    """매장 관리자가 보는 현재 설정. 점검 내용이나 결과 본문, 사용자 ID는 담지 않습니다.

    저장된 설정이 없으면 `configured`가 False이고 상태는 꺼짐, version과 epoch는 0입니다.
    """

    store_id: str
    configured: bool
    state: Literal["on", "off"]
    version: int
    epoch: int
    #: 오늘 적용되는 점검 시각. 아직 정하지 않았으면 없습니다.
    check_time: str | None
    #: 켜진 채로 바꾼 점검 시각과, 그 시각이 적용되기 시작하는 한국 날짜.
    next_check_time: str | None
    next_check_from: date | None
    #: 켠 뒤 첫 점검이 열리는 한국 날짜. 오늘이거나 지난 날짜면 비웁니다.
    starts_on: date | None
    monthly_budget_krw: int | None
    spent_krw: int
    last_check: MorningLastCheck | None
    changed_at: datetime | None
    changed_by_role: MorningRole | None
    changed_by_self: bool
    basis_confirmed_at: datetime | None
    basis_confirmed_role: MorningRole | None
    basis_confirmed_by_self: bool


class ManagerMorningSettingsPort(Protocol):
    def read(self, identity: Any, *, store_id: str) -> MorningCheckView:
        """매장 범위의 현재 운영 역할이 읽습니다. 저장된 설정이 없으면 꺼진 기본 보기를 줍니다."""
        ...

    def change(  # noqa: PLR0913 - one owner request carries all of these facts
        self,
        identity: Any,
        *,
        store_id: str,
        enabled: bool,
        check_minute: int | None,
        monthly_budget_krw: int | None,
        basis_confirmed: bool,
        expected_version: int,
        expected_epoch: int,
        idempotency_key: str,
    ) -> MorningCheckView:
        """owner 또는 hq_admin의 version·epoch CAS. 끄면 진행 중인 점검도 함께 멈춥니다."""
        ...


class ManagerMorningDaysPort(Protocol):
    def open_due(
        self, tenant_id: str, *, salt_version: str, limit: int = 20
    ) -> tuple[MorningDayResult, ...]:
        """시각이 된 켜진 매장마다 오늘 점검을 최대 한 번 엽니다. 한도 이상이면 기록만 합니다."""
        ...
