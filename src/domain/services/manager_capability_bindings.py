"""매니저가 지원하는 업무의 단일 대응표 (PLAN71 R2, RM-03).

커널 기능 ID(F03, F05, F06)는 제품 기능 F001~F064와 다른 번호 체계이다. 이 ID가 전체 기능과
workflow를 정의하는 것처럼 쓰이지 않도록, 지금 매니저가 읽고 접수하고 검증할 수 있는 업무
종류를 한 표에 모은다.
한 항목은 다음을 함께 가진다.

- 커널 기능 ID와 그 업무를 구현하는 제품 기능 작업 번호(`P71-F018` 등).
- 업무 capability(`peo01` 등)와 읽기 도구.
- 점주가 위임하는 접수 행동(`accept_schedule_work` 등).
- 완료 verifier가 요구하는 결과 사실(`result:staffing_assessment` 등).
- 효과 범위. 지금 지원하는 업무는 모두 읽기 전용 하위 Case로 열린다.

이 표는 새 값을 따로 선언하지 않는다. 이미 있는 세 표(업무 경로, 접수 행동, 결과 사실)를 합치고, 세
표의 기능 목록이 다르면 import 때 실패한다. 따라서 한 표에만 기능을 추가하고 다른 표를 잊으면 조용히
어긋나지 않는다. 표에 없는 기능은 '지원하지 않음'으로 거절되고, 새 질문 문구마다 허용 목록을 만들지
않는다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, Literal

from src.domain.errors import InvalidValue
from src.domain.services.manager_workload_catalog import (
    MANAGER_RESULT_FACTS,
    MANAGER_WORKLOAD_ROUTES,
)
from src.domain.services.standing_acceptance import STANDING_ACCEPTANCE_ACTIONS

__all__ = [
    "MANAGER_CAPABILITY_BINDINGS",
    "SUPPORTED_KERNEL_FEATURES",
    "CapabilityBinding",
    "binding_for",
    "delegation_action_for",
    "kernel_feature_of",
]

#: 제품 기능 작업 번호와의 대응. 근거는 `docs/release/plan71/feature-work-packages.md`의
#: '원문 F0x' 연결이다.
#: 한 커널 기능을 구현하는 제품 기능이 여럿일 수 있다.
_PRODUCT_FEATURES: Final[Mapping[str, tuple[str, ...]]] = MappingProxyType(
    {
        "F03": ("P71-F018", "P71-F019"),
        "F05": ("P71-F024", "P71-F025"),
        "F06": ("P71-F030", "P71-F031"),
        "F07": ("P71-F032", "P71-F033", "P71-F034"),
    }
)


@dataclass(frozen=True, slots=True)
class CapabilityBinding:
    kernel_feature_id: str
    product_feature_ids: tuple[str, ...]
    capability_ref: str
    reader_tools: tuple[str, ...]
    accept_action: str
    result_fact: str
    effect: Literal["read_only"] = "read_only"


def _build() -> Mapping[str, CapabilityBinding]:
    sources = {
        "업무 경로": set(MANAGER_WORKLOAD_ROUTES),
        "접수 행동": set(STANDING_ACCEPTANCE_ACTIONS),
        "결과 사실": set(MANAGER_RESULT_FACTS),
        "제품 기능 대응": set(_PRODUCT_FEATURES),
    }
    if len({frozenset(features) for features in sources.values()}) != 1:
        raise InvalidValue(
            "manager capability sources disagree about the supported features: "
            + ", ".join(f"{name}={sorted(features)}" for name, features in sources.items())
        )
    bindings: dict[str, CapabilityBinding] = {}
    for feature_id, route in MANAGER_WORKLOAD_ROUTES.items():
        bindings[feature_id] = CapabilityBinding(
            kernel_feature_id=feature_id,
            product_feature_ids=_PRODUCT_FEATURES[feature_id],
            capability_ref=route.business_capability_ref,
            reader_tools=tuple(
                tool for tool in (route.context_tool, route.compute_tool) if tool is not None
            ),
            accept_action=STANDING_ACCEPTANCE_ACTIONS[feature_id].action,
            result_fact=MANAGER_RESULT_FACTS[feature_id],
        )
    return MappingProxyType(bindings)


MANAGER_CAPABILITY_BINDINGS: Final = _build()
SUPPORTED_KERNEL_FEATURES: Final = frozenset(MANAGER_CAPABILITY_BINDINGS)


def binding_for(kernel_feature_id: str) -> CapabilityBinding | None:
    """지원하는 업무 종류의 대응. 지원하지 않으면 `None`이다."""
    return MANAGER_CAPABILITY_BINDINGS.get(kernel_feature_id)


def delegation_action_for(kernel_feature_id: str) -> str | None:
    """이 업무 종류의 접수를 위임하는 행동. 지원하지 않는 업무는 `None`이다."""
    binding = binding_for(kernel_feature_id)
    return None if binding is None else binding.accept_action


def kernel_feature_of(product_feature_id: str) -> str | None:
    """제품 기능 작업 번호가 속한 지원 커널 기능. 지원 범위 밖이면 `None`이다."""
    for binding in MANAGER_CAPABILITY_BINDINGS.values():
        if product_feature_id in binding.product_feature_ids:
            return binding.kernel_feature_id
    return None
