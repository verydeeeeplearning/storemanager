"""운영 run이 현재 위임 안에서 여는 파생 업무 (PLAN71 R2, RM-02).

아침 점검이나 반복 회차 같은 운영 run은 일하다가 새 업무가 필요하다는 것을 알게 된다. 예를 들어
아침 점검에서 원두 마진이 낮은 것을 보면 마진 점검 업무를 따로 열어야 한다. 옛 구조에서는 새
업무를 제안하는 도구가 점주의 대화 run에만 있었고, 접수 정본이 점주의 대화 메시지에 묶여 있어서
운영 run이 새 업무를 만들 수 없었다.

파생 업무는 그 접수 정본을 빌리지 않는다. 사람이 접수했다고 읽히는 기록을 만들지 않고, 점주의
위임 정책 판과 부모 Case, 부모 run을 근거로 남긴다. 규칙은 다음과 같다.

1. 파생 업무는 업무 기능(F03, F05, F06)마다 따로 위임되어야 열린다. 위임 행동은 R2.1의
   접수 행동(`accept_*_work`)과 같다. 금지는 위임보다 이긴다.
2. 파생 업무는 다른 파생 업무를 열 수 없다. 연쇄로 비용과 업무가 늘어나는 일을 막는다.
3. run 하나가 여는 업무와 매장이 하루에 여는 업무에 상한을 둔다.
4. 같은 도구 호출은 항상 같은 업무를 가리킨다. 재전송이 업무를 늘리지 않는다.

이 모듈은 시계와 저장소를 갖지 않는다. 위임 정책에서 읽은 사실과 이미 열린 개수는 호출자가 넘긴다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from uuid import UUID, uuid5

from src.domain.entities.manager_responsibility import _integer, _text, _uuid
from src.domain.entities.source_event_receipt import source_payload_hash
from src.domain.errors import InvalidValue
from src.domain.services.manager_capability_bindings import delegation_action_for
from src.domain.services.standing_acceptance import FeatureDelegation

DERIVED_TASK_CASE_SOURCE_TYPE = "manager_derived_task"
DERIVED_TASK_ROLES = frozenset({"owner", "hq_admin"})

#: run 하나가 열 수 있는 파생 업무 수. 같은 숫자가 migration 0308의 제약에 있고, 시험이 대조한다.
MAX_TASKS_PER_RUN = 3
#: 매장이 한국 날짜 하루에 열 수 있는 파생 업무 수. 같은 숫자가 migration 0308의 트리거에 있다.
MAX_TASKS_PER_STORE_DAY = 10
SUMMARY_MAX_LENGTH = 300
CONDITION_MAX_COUNT = 8
CONDITION_MAX_LENGTH = 200
TOOL_CALL_ID_MAX_LENGTH = 200


class DerivedTaskRefusal(StrEnum):
    """파생 업무를 열지 않은 이유. 호출한 run은 이 이유로 점주에게 묻거나 사람에게 넘긴다."""

    NOT_DELEGATED = "not_delegated"
    PROHIBITED = "prohibited"
    UNSUPPORTED_FEATURE = "unsupported_feature"
    NESTED = "nested"
    RUN_LIMIT = "run_limit"
    STORE_DAY_LIMIT = "store_day_limit"
    INVENTORY_TARGET_UNAVAILABLE = "inventory_target_unavailable"


def derived_task_id(tenant_id: str, parent_run_id: str, tool_call_id: str) -> str:
    """부모 run과 도구 호출 하나가 업무 하나를 가리킨다. 재전송은 같은 ID를 얻는다."""
    _uuid(tenant_id, "derived task tenant")
    _uuid(parent_run_id, "derived task parent run")
    if (
        not isinstance(tool_call_id, str)
        or not tool_call_id.strip()
        or len(tool_call_id) > TOOL_CALL_ID_MAX_LENGTH
    ):
        raise InvalidValue("derived task requires the actual bounded runtime call identity")
    return str(uuid5(UUID(tenant_id), f"derived-task:{parent_run_id}:{tool_call_id}"))


def derived_case_id(task_id: str) -> str:
    _uuid(task_id, "derived task")
    return str(uuid5(UUID(task_id), "case"))


def derived_source_ref(task_id: str) -> str:
    _uuid(task_id, "derived task")
    return f"derived-task:{task_id}"


def derived_origin_hash(*, task_id: str, parent_run_id: str, business_date: date) -> str:
    """증인이 곧 출처다. 바인딩 트리거가 같은 세 값으로 이 해시를 다시 계산해 대조한다."""
    _uuid(task_id, "derived task")
    _uuid(parent_run_id, "derived task parent run")
    return source_payload_hash(
        {
            "business_date": business_date.isoformat(),
            "parent_run_id": parent_run_id,
            "task_id": task_id,
        }
    )


@dataclass(frozen=True, slots=True)
class DerivedTaskRequest:
    """모델이 정하는 것은 어느 기능의 어떤 업무인지와 완료 조건뿐이다.

    범위와 권한은 서버가 정한다.
    """

    feature_id: str
    work_summary: str
    completion_conditions: tuple[str, ...] = ()
    inventory_demand_id: str | None = None

    def __post_init__(self) -> None:
        _text(self.feature_id, "derived task feature")
        _text(self.work_summary, "derived task summary")
        if len(self.work_summary) > SUMMARY_MAX_LENGTH:
            raise InvalidValue(f"derived task summary is at most {SUMMARY_MAX_LENGTH} characters")
        if not isinstance(self.completion_conditions, tuple):
            raise InvalidValue("derived task conditions must be an immutable tuple")
        if len(self.completion_conditions) > CONDITION_MAX_COUNT:
            raise InvalidValue(f"derived task has at most {CONDITION_MAX_COUNT} conditions")
        for condition in self.completion_conditions:
            _text(condition, "derived task condition")
            if len(condition) > CONDITION_MAX_LENGTH:
                raise InvalidValue(
                    f"a derived task condition is at most {CONDITION_MAX_LENGTH} characters"
                )
        if len(set(self.completion_conditions)) != len(self.completion_conditions):
            raise InvalidValue("derived task conditions must be unique")
        if self.inventory_demand_id is not None:
            _uuid(self.inventory_demand_id, "inventory demand target")
            if self.feature_id != "F07" or self.completion_conditions:
                raise InvalidValue("inventory target requires F07 with ledger verified completion")


@dataclass(frozen=True, slots=True)
class DerivedTaskDecision:
    """열 수 있으면 근거로 쓴 위임 행동과 위임 사실을, 열 수 없으면 이유를 담는다."""

    opened: bool
    refusal: DerivedTaskRefusal | None
    action: str | None = None
    delegation: FeatureDelegation | None = None


def _refuse(refusal: DerivedTaskRefusal) -> DerivedTaskDecision:
    return DerivedTaskDecision(False, refusal)


def decide_derived_task(
    request: DerivedTaskRequest,
    *,
    parent_source_type: str,
    opened_in_run: int,
    opened_in_store_today: int,
    delegation: FeatureDelegation | None,
) -> DerivedTaskDecision:
    """파생 업무를 열 수 있는지 정한다.

    구조적으로 안 되는 요청(지원하지 않는 기능, 연쇄)을 먼저 거절한다. 다음으로 위임을 확인하고,
    위임이 있을 때만 상한을 센다. 위임이 없는 요청이 상한 때문에 거절된 것처럼 보이지 않게 한다.
    """
    _integer(opened_in_run, "derived tasks opened in this run", 0)
    _integer(opened_in_store_today, "derived tasks opened by this store today", 0)
    action = delegation_action_for(request.feature_id)
    if action is None:
        return _refuse(DerivedTaskRefusal.UNSUPPORTED_FEATURE)
    if parent_source_type == DERIVED_TASK_CASE_SOURCE_TYPE:
        return _refuse(DerivedTaskRefusal.NESTED)
    if delegation is not None and action in delegation.forbidden:
        return _refuse(DerivedTaskRefusal.PROHIBITED)
    if delegation is None or delegation.feature_id != request.feature_id:
        return _refuse(DerivedTaskRefusal.NOT_DELEGATED)
    if action not in delegation.allowed:
        return _refuse(DerivedTaskRefusal.NOT_DELEGATED)
    if opened_in_run >= MAX_TASKS_PER_RUN:
        return _refuse(DerivedTaskRefusal.RUN_LIMIT)
    if opened_in_store_today >= MAX_TASKS_PER_STORE_DAY:
        return _refuse(DerivedTaskRefusal.STORE_DAY_LIMIT)
    return DerivedTaskDecision(True, None, action, delegation)


__all__ = [
    "CONDITION_MAX_COUNT",
    "CONDITION_MAX_LENGTH",
    "DERIVED_TASK_CASE_SOURCE_TYPE",
    "DERIVED_TASK_ROLES",
    "MAX_TASKS_PER_RUN",
    "MAX_TASKS_PER_STORE_DAY",
    "SUMMARY_MAX_LENGTH",
    "DerivedTaskDecision",
    "DerivedTaskRefusal",
    "DerivedTaskRequest",
    "decide_derived_task",
    "derived_case_id",
    "derived_origin_hash",
    "derived_source_ref",
    "derived_task_id",
]
