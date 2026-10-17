"""아침 점검의 조회·저장과 tick pass (PLAN_70 7.8, 사용자 결정 D2-10).

역할과 식별자는 여기서 한 번 확인하고, 포트가 현재 membership과 매장 범위를 다시 확인합니다.
기능 제공 여부(전역 플래그)는 점주 설정과 따로입니다. 제공되지 않아도 점주는 상태를 읽고 끌 수
있지만 켤 수는 없습니다.
점검 pass는 하루 점검 열기만 부르며 다음 행동을 직접 정하지 않습니다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.application.use_cases.consume_manager_agent_inputs import ManagerAgentInputConsumption
from src.domain.entities.manager_agent_input_report import ManagerAgentInputOutcome
from src.domain.entities.manager_conversation import _uuid
from src.domain.entities.manager_morning_check import MORNING_ROLES, parse_check_time
from src.domain.errors import DomainError, InvalidValue, PermissionDenied

if TYPE_CHECKING:
    from src.domain.interfaces.ports import AuthoringIdentity
    from src.domain.interfaces.ports.manager_morning_check import (
        ManagerMorningDaysPort,
        ManagerMorningSettingsPort,
        MorningCheckView,
    )

_READ_ROLES = frozenset({"owner", "hq_admin", "store_manager"})


class MorningCheckFeatureUnavailable(DomainError):
    """The morning check is not provided in this deployment, so it cannot be turned on."""


class ManagerMorningCheck:
    def __init__(self, settings: ManagerMorningSettingsPort, *, feature_available: bool) -> None:
        self._settings = settings
        self.feature_available = feature_available

    def read(self, identity: AuthoringIdentity, *, store_id: str) -> MorningCheckView:
        if identity.role not in _READ_ROLES:
            raise PermissionDenied("the morning check requires a current operations role")
        _uuid(store_id, "morning check store")
        return self._settings.read(identity, store_id=store_id)

    def change(  # noqa: PLR0913 - one owner request carries all of these facts
        self,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        enabled: bool,
        check_time: str | None,
        monthly_budget_krw: int | None,
        basis_confirmed: bool,
        expected_version: int,
        expected_epoch: int,
        idempotency_key: str,
    ) -> MorningCheckView:
        if identity.role not in MORNING_ROLES:
            raise PermissionDenied("only an owner or head office can change the morning check")
        _uuid(store_id, "morning check store")
        if type(enabled) is not bool:
            raise InvalidValue("morning check change needs an explicit on or off")
        if type(expected_version) is not int or expected_version < 0:
            raise InvalidValue("morning check change needs the observed version")
        if type(expected_epoch) is not int or expected_epoch < 0:
            raise InvalidValue("morning check change needs the observed epoch")
        check_minute = None if check_time is None else parse_check_time(check_time)
        if enabled and not self.feature_available:
            raise MorningCheckFeatureUnavailable("the morning check is not provided right now")
        return self._settings.change(
            identity,
            store_id=store_id,
            enabled=enabled,
            check_minute=check_minute,
            monthly_budget_krw=monthly_budget_krw,
            basis_confirmed=basis_confirmed,
            expected_version=expected_version,
            expected_epoch=expected_epoch,
            idempotency_key=idempotency_key,
        )


def consume_manager_morning_checks(
    tenant_id: str,
    *,
    days: ManagerMorningDaysPort,
    salt_version: str,
) -> ManagerAgentInputConsumption:
    """한 tick의 점검 pass. 점주가 켠 매장의 오늘 점검만 열고, 실패해도 다른 일을 막지 않습니다."""
    outcomes: list[tuple[str, str]] = []
    errors: list[tuple[str, str]] = []
    details: list[ManagerAgentInputOutcome] = []
    runs = 0
    try:
        results = days.open_due(tenant_id, salt_version=salt_version)
    except Exception as exc:  # noqa: BLE001 - one failing pass must not stop the other due work
        errors.append(("morning_check", type(exc).__name__))
        results = ()
    for result in results:
        runs += result.status == "opened"
        label = f"morning_{result.status}"
        if result.status == "opened" and result.run_id:
            label += f":{result.run_id}"
        elif result.status == "dormant" and result.reason:
            label += f":{result.reason}"
        outcomes.append((result.store_id, label))
        details.append(
            ManagerAgentInputOutcome(
                result.day_id or result.store_id, result.child_case_id, result.run_id, result.status
            )
        )
    return ManagerAgentInputConsumption(
        len(results), runs, 0, 0, tuple(outcomes), tuple(errors), tuple(details)
    )
