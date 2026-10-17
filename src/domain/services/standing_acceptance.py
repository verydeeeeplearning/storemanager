"""위임 근거로 매니저의 업무 제안을 접수하는 규칙 (PLAN71 R2.1, RM-01).

옛 경로는 매니저가 제안한 업무를 모두 검토 초안으로 두고 사람이 접수해야 실행했다. 점주가 "마진
점검 업무는 알아서 접수해도 돼"처럼 이미 위임했는데도 같은 확인을 반복시키는 것은 제품 방향과
충돌한다. 이 모듈은 위임 정책에서 읽은 허용·금지 목록으로 접수 여부를 정하는 순수한 규칙만 가진다.
저장, 현재 권한 검사, 잠금은 영속 계층이 맡는다.

## 규칙

1. 접수 행동은 업무 기능(F03, F05, F06)마다 하나다. 기능마다 따로 위임하고 따로 철회한다.
2. 묶음의 모든 항목이 위임되어야 접수한다. 한 목표의 항목을 일부만 접수하면 목표가 반쪽으로 남는다.
3. 금지가 위임보다 이긴다. 기존 정책 합성과 같은 방향이다.
4. 접수 근거를 항상 남긴다. 위임으로 접수한 것은 사람이 검토했다고 읽히면 안 된다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from src.domain.errors import InvalidValue


class AcceptanceBasis(StrEnum):
    """접수 근거. 사람이 검토했는지, 위임이 근거인지를 구분한다."""

    HUMAN_REVIEW = "human_review"
    STANDING_DELEGATION = "standing_delegation"


class StandingAcceptanceRefusal(StrEnum):
    """위임으로 접수하지 않은 이유. 접수하지 않은 제안은 검토 초안으로 남는다."""

    NOT_DELEGATED = "not_delegated"
    PROHIBITED = "prohibited"
    UNSUPPORTED_FEATURE = "unsupported_feature"


@dataclass(frozen=True)
class StandingAcceptanceAction:
    """업무 기능 하나의 접수 행동. 점주에게 보이는 이름과 함께 둔다."""

    action: str
    feature_id: str
    label: str


STANDING_ACCEPTANCE_ACTIONS = MappingProxyType(
    {
        "F03": StandingAcceptanceAction(
            "accept_schedule_work", "F03", "근무표·결원 관련 업무를 검토 없이 접수"
        ),
        "F05": StandingAcceptanceAction(
            "accept_margin_work", "F05", "마진 점검 관련 업무를 검토 없이 접수"
        ),
        "F06": StandingAcceptanceAction(
            "accept_grant_work", "F06", "지원사업 관련 업무를 검토 없이 접수"
        ),
        "F07": StandingAcceptanceAction(
            "accept_inventory_work", "F07", "재고·입고 점검 업무를 검토 없이 접수"
        ),
    }
)
ACCEPT_ACTION_BY_FEATURE = MappingProxyType(
    {feature: item.action for feature, item in STANDING_ACCEPTANCE_ACTIONS.items()}
)


@dataclass(frozen=True)
class FeatureDelegation:
    """기능 하나의 현재 위임 정책에서 읽은 사실. 접수 근거로 남길 정책 판 참조를 함께 담는다."""

    feature_id: str
    allowed: tuple[str, ...]
    forbidden: tuple[str, ...]
    policy_refs: tuple[str, ...]
    compiled_digest: str


@dataclass(frozen=True)
class StandingAcceptanceDecision:
    """접수 여부. 접수하면 근거로 쓴 행동을, 접수하지 않으면 이유를 담는다."""

    accepted: bool
    refusal: StandingAcceptanceRefusal | None
    actions: tuple[str, ...]


def _refuse(refusal: StandingAcceptanceRefusal) -> StandingAcceptanceDecision:
    return StandingAcceptanceDecision(False, refusal, ())


def decide_standing_acceptance(
    feature_ids: Sequence[str],
    *,
    allowed_by_feature: Mapping[str, Sequence[str]],
    forbidden_by_feature: Mapping[str, Sequence[str]],
) -> StandingAcceptanceDecision:
    """제안 묶음을 위임 근거로 접수할 수 있는지 정한다. 모두 위임되었을 때만 접수한다."""

    if not feature_ids:
        raise InvalidValue("a proposal batch needs at least one item")
    relied: set[str] = set()
    for feature in feature_ids:
        item = STANDING_ACCEPTANCE_ACTIONS.get(feature)
        if item is None:
            return _refuse(StandingAcceptanceRefusal.UNSUPPORTED_FEATURE)
        if item.action in forbidden_by_feature.get(feature, ()):
            return _refuse(StandingAcceptanceRefusal.PROHIBITED)
        if item.action not in allowed_by_feature.get(feature, ()):
            return _refuse(StandingAcceptanceRefusal.NOT_DELEGATED)
        relied.add(item.action)
    return StandingAcceptanceDecision(True, None, tuple(sorted(relied)))


__all__ = [
    "ACCEPT_ACTION_BY_FEATURE",
    "STANDING_ACCEPTANCE_ACTIONS",
    "AcceptanceBasis",
    "FeatureDelegation",
    "StandingAcceptanceAction",
    "StandingAcceptanceDecision",
    "StandingAcceptanceRefusal",
    "decide_standing_acceptance",
]
