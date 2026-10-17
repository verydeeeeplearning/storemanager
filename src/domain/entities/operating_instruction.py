"""점주의 구두 운영 지시를 위임 정책 판으로 바꾸는 규칙 (PLAN71 R1-A).

점주가 대화에서 "앞으로 직원 업무는 알아서 배정해도 돼"처럼 명확히 말하면, 그 말은 같은 내용의
승인 버튼을 다시 거치지 않고 기존 위임 정책의 새 판이 된다. 이 모듈은 순수한 규칙만 가진다.
저장과 현재 권한 검사는 영속 계층이 맡는다.

## 닫힌 범위

- 행동은 `SUPPORTED_DELEGATIONS`에 있는 것만 정책이 된다. 소비 경로가 없는 행동을 허용 정책으로
  저장하면 점주는 자동으로 처리된다고 믿지만 아무 일도 일어나지 않는다.
- 효과는 허용(`allow`)과 철회(`revoke`)뿐이다. 철회는 허용을 걷고 금지를 쓴다. 금지가 이기는
  기존 정책 합성(`compile_delegation_policy`)과 같은 방향이다.
- 범위는 이 매장과 모든 매장이다. 금액, 횟수, 기간 같은 한도는 아직 받지 않는다. 판 하나의
  만료가 같은 흐름의 다른 행동 허용까지 함께 없애기 때문이며, 행동별 유효기간 설계가 먼저다.

## 근거 문장

모델은 점주 원문에서 지시를 표현한 문장을 그대로 인용해야 한다. 서버가 그 문장이 원문에 있는지
확인한다. 문서나 메일에서 읽은 명령은 점주가 한 말이 아니므로 이 확인을 통과하지 못한다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType

from src.domain.entities.manager_inventory import (
    APPORTION_RECEIVED_STOCK_ACTION,
    REALLOCATE_PENDING_STOCK_ACTION,
)
from src.domain.errors import InvalidValue
from src.domain.services.delegation_policy import (
    DelegationPolicyVersion,
    DelegationScope,
    create_delegation_policy_version,
    delegation_policy_stream_id,
)
from src.domain.services.standing_acceptance import STANDING_ACCEPTANCE_ACTIONS
from src.domain.services.task_auto_assignment import AUTO_ASSIGN_ACTION, AUTO_ASSIGN_FEATURE_ID

MAX_ACTION_CHARS = 80
MAX_QUOTE_CHARS = 200
DEFAULT_GOAL = "점주 구두 위임"


class QuoteNotInSource(InvalidValue):
    """인용한 문장이 점주의 메시지에 없다. 모델이 고쳐 다시 말할 수 있는 거절이다."""


class InstructionEffect(StrEnum):
    ALLOW = "allow"
    REVOKE = "revoke"


class InstructionScope(StrEnum):
    THIS_STORE = "this_store"
    ALL_STORES = "all_stores"


class InstructionOutcome(StrEnum):
    """기록 시점의 결과. 이후 판이 바뀌어도 이 값은 바뀌지 않는다."""

    APPLIED = "applied"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class SupportedDelegation:
    """정책으로 바꿀 수 있는 행동. 소비 경로가 실제로 읽는 행동만 올린다."""

    action: str
    feature_id: str
    label: str


SUPPORTED_DELEGATIONS = MappingProxyType(
    {
        AUTO_ASSIGN_ACTION: SupportedDelegation(
            AUTO_ASSIGN_ACTION, AUTO_ASSIGN_FEATURE_ID, "직원 업무 담당자 자동 배정"
        ),
        APPORTION_RECEIVED_STOCK_ACTION: SupportedDelegation(
            APPORTION_RECEIVED_STOCK_ACTION, "F07", "기록된 여유 입고의 수요 자동 배정"
        ),
        REALLOCATE_PENDING_STOCK_ACTION: SupportedDelegation(
            REALLOCATE_PENDING_STOCK_ACTION,
            "F07",
            "늦은 주문 미입고 잔량의 다른 기간 수요 자동 배분",
        ),
        # 매니저가 제안한 업무를 검토 없이 접수하는 행동이다. 소비 경로는 제안 접수(RM-01)다.
        **{
            item.action: SupportedDelegation(item.action, item.feature_id, item.label)
            for item in STANDING_ACCEPTANCE_ACTIONS.values()
        },
    }
)


def resolve_delegation(action: str) -> SupportedDelegation | None:
    return SUPPORTED_DELEGATIONS.get(action)


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def quote_in_source(quote: str, source_text: str) -> bool:
    """인용이 원문에 그대로 있는가. 띄어쓰기와 줄바꿈 차이는 무시하고, 빈 인용은 없는 것이다."""

    squashed = _squash(quote)
    return bool(squashed) and squashed in _squash(source_text)


@dataclass(frozen=True)
class OperatingInstructionDeclaration:
    """모델이 선언하는 지시. 매장, 화자, 메시지, 호출 신원은 서버가 정한다."""

    action: str
    effect: InstructionEffect
    scope: InstructionScope
    source_quote: str

    def __post_init__(self) -> None:
        if not self.action.strip() or len(self.action) > MAX_ACTION_CHARS:
            raise InvalidValue("action must be a bounded non-empty name")
        if not isinstance(self.effect, InstructionEffect):
            raise InvalidValue("effect must be allow or revoke")
        if not isinstance(self.scope, InstructionScope):
            raise InvalidValue("scope must be this_store or all_stores")
        if not _squash(self.source_quote) or len(self.source_quote) > MAX_QUOTE_CHARS:
            raise InvalidValue("source_quote must quote the owner's words within the limit")

    def require_quoted_in(self, source_text: str) -> None:
        """인용이 점주 원문에 그대로 있어야 한다. 띄어쓰기와 줄바꿈 차이는 무시한다."""

        if not quote_in_source(self.source_quote, source_text):
            raise QuoteNotInSource("source_quote is not in the owner's message")


class DelegationState(StrEnum):
    """현재 정책에서 읽은 한 행동의 위임 상태. 금지가 이긴다."""

    DELEGATED = "delegated"
    PROHIBITED = "prohibited"
    NOT_DELEGATED = "not_delegated"


def delegation_state(
    action: str, *, allowed: Sequence[str], forbidden: Sequence[str]
) -> DelegationState:
    if action in forbidden:
        return DelegationState.PROHIBITED
    if action in allowed:
        return DelegationState.DELEGATED
    return DelegationState.NOT_DELEGATED


def render_delegation_context(states: Mapping[str, DelegationState]) -> str:
    """모델 문맥에 넣을 현재 위임 상태. 정책에서 읽은 사실만 담고 사용자 문장은 담지 않는다."""

    return json.dumps(
        {
            "authority": "server_policy",
            "delegations": [
                {
                    "action": item.action,
                    "label": item.label,
                    "state": states.get(item.action, DelegationState.NOT_DELEGATED).value,
                }
                for item in SUPPORTED_DELEGATIONS.values()
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


@dataclass(frozen=True)
class OperatingInstructionReceipt:
    """기록 결과. 모델과 점주에게 보이는 사실만 담는다.

    `policy_version`은 이 지시를 반영한 정책 판이다. 지원하지 않는 행동이면 None이다.
    """

    instruction_id: str
    outcome: InstructionOutcome
    action: str
    effect: InstructionEffect
    scope: InstructionScope
    label: str | None
    policy_version: int | None
    replayed: bool


@dataclass(frozen=True)
class PolicyChange:
    """정책 흐름에 쓸 다음 판. 이미 같은 상태이면 `policy`가 None이다."""

    policy: DelegationPolicyVersion | None
    expected_version: int
    linked_version: int


def _target(
    declaration: OperatingInstructionDeclaration, store_id: str
) -> tuple[DelegationScope, str | None]:
    if declaration.scope is InstructionScope.THIS_STORE:
        return DelegationScope.STORE_FEATURE, store_id
    return DelegationScope.FEATURE, None


def plan_policy_change(
    *,
    declaration: OperatingInstructionDeclaration,
    supported: SupportedDelegation | None,
    tenant_id: str,
    store_id: str,
    actor_id: str,
    current: DelegationPolicyVersion | None,
    now: datetime,
) -> PolicyChange:
    if supported is None or supported.action != declaration.action:
        raise InvalidValue("delegation action is not supported")
    scope_kind, target_store = _target(declaration, store_id)
    if current is not None and (
        current.tenant_id != tenant_id
        or current.scope_kind is not scope_kind
        or current.store_id != target_store
        or current.feature_id != supported.feature_id
    ):
        raise InvalidValue("current policy version belongs to another policy stream")

    expired = current is not None and current.expires_at is not None and current.expires_at <= now
    allowed = set(current.allowed_a0_actions) if current else set()
    forbidden = set(current.forbidden_actions) if current else set()
    if declaration.effect is InstructionEffect.ALLOW:
        allowed.add(declaration.action)
        forbidden.discard(declaration.action)
    else:
        allowed.discard(declaration.action)
        forbidden.add(declaration.action)

    expected = current.version if current else 0
    if (
        current is not None
        and not expired
        and set(current.allowed_a0_actions) == allowed
        and set(current.forbidden_actions) == forbidden
    ):
        return PolicyChange(policy=None, expected_version=expected, linked_version=current.version)

    policy = create_delegation_policy_version(
        policy_id=delegation_policy_stream_id(
            tenant_id, scope_kind, target_store, supported.feature_id
        ),
        tenant_id=tenant_id,
        scope_kind=scope_kind,
        store_id=target_store,
        feature_id=supported.feature_id,
        version=expected + 1,
        goal=current.goal if current else DEFAULT_GOAL,
        thresholds=current.thresholds if current else None,
        digest_schedule=current.digest_schedule if current else (),
        escalation_chain=current.escalation_chain if current else ("owner",),
        allowed_a0_actions=tuple(sorted(allowed)),
        a1_bundle_limits=current.a1_bundle_limits if current else None,
        forbidden_actions=tuple(sorted(forbidden)),
        retention_days=current.retention_days if current else None,
        effective_from=now,
        expires_at=None if current is None or expired else current.expires_at,
        created_by=actor_id,
        approved_by=actor_id,
        supersedes_version=expected or None,
    )
    return PolicyChange(policy=policy, expected_version=expected, linked_version=policy.version)


__all__ = [
    "SUPPORTED_DELEGATIONS",
    "DelegationState",
    "InstructionEffect",
    "InstructionOutcome",
    "InstructionScope",
    "OperatingInstructionDeclaration",
    "OperatingInstructionReceipt",
    "PolicyChange",
    "QuoteNotInSource",
    "SupportedDelegation",
    "delegation_state",
    "plan_policy_change",
    "render_delegation_context",
    "resolve_delegation",
]
