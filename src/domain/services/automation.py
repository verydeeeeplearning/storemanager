"""Automation 발동 정합 + 트리아지 라우팅 — 순수 도메인 (PLAN_33 P3 · 갭 ④).

`TriggerSpec`의 kind↔필드 정합을 강제하고, 자동 발동 결과의 트리아지 경로를 **fail-closed**로
결정한다. 자동 제출 금지(T3)를 라우팅 단계로 전진 배치한다. 스케줄러 cron 실행·이벤트 버스·
`AutomationInbox` 영속은 infrastructure/PLAN_07 소유 — 여기는 *정합·라우팅 규칙*만 강제한다.
"""

from __future__ import annotations

from typing import Literal

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier, Automation, TriggerKind, TriggerSpec

# archive/discard 라우팅은 AutomationInbox 구현(PLAN_07) 시 추가 — 현재 결정 함수가 산출하는 3종만.
TriageRoute = Literal["auto_execute", "await_approval", "human_review"]

# 자동 발동이 직접 commit할 수 없는 위험 등급(비가역·고위험 → 자동제출금지 T3).
_HIGH_RISK = frozenset({ActionRiskTier.R3, ActionRiskTier.R4})


def validate_trigger_spec(trigger: TriggerSpec) -> None:
    """`TriggerSpec` kind↔필드 정합. 위반 시 `InvalidValue`."""
    if trigger.kind is TriggerKind.SCHEDULE and not trigger.cron_expr:
        raise InvalidValue(f"{trigger.trigger_id}: SCHEDULE는 cron_expr 필수")
    if trigger.kind is TriggerKind.EVENT and not trigger.event_name:
        raise InvalidValue(f"{trigger.trigger_id}: EVENT는 event_name 필수")
    if trigger.kind is TriggerKind.GOAL and not trigger.goal_ref:
        raise InvalidValue(f"{trigger.trigger_id}: GOAL은 goal_ref 필수")


def validate_automation(automation: Automation) -> None:
    """Automation 불변식 — TriggerSpec 정합 + GOAL은 Phase 2 fail-closed(현재 enabled 금지)."""
    validate_trigger_spec(automation.trigger)
    if automation.trigger.kind is TriggerKind.GOAL and automation.enabled:
        raise InvalidValue(
            f"{automation.automation_id}: GOAL 트리거는 Phase 2 — 현재 enabled 금지(fail-closed)"
        )


def decide_triage_route(*, risk_tier: ActionRiskTier, judge_passed: bool) -> TriageRoute:
    """자동 발동 결과의 트리아지 경로 결정 — fail-closed.

    R3/R4(비가역·고위험)는 자동 실행 금지 → 사람 승인 대기(자동제출금지 T3).
    judge no_go는 사람 검토. 저위험 + judge go만 auto_execute.
    """
    if risk_tier in _HIGH_RISK:
        return "await_approval"
    if not judge_passed:
        return "human_review"
    return "auto_execute"
