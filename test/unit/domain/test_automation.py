"""PLAN_33 P3 — Automation 정합 + 트리아지 라우팅 순수 도메인 테스트 (non-awaiting, GREEN).

자동 제출 금지(T3)를 라우팅 단계로 전진 배치. R3/R4 비가역은 fail-closed.
"""

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ActionRiskTier, TriggerKind
from src.domain.services.automation import (
    decide_triage_route,
    validate_automation,
    validate_trigger_spec,
)

from test.builders import make_automation, make_trigger_spec


def test_schedule_trigger_requires_cron():
    validate_trigger_spec(make_trigger_spec(kind=TriggerKind.SCHEDULE))  # cron 있음 → 통과
    with pytest.raises(InvalidValue):
        validate_trigger_spec(make_trigger_spec(kind=TriggerKind.SCHEDULE, cron_expr=None))


def test_event_trigger_requires_event_name():
    validate_trigger_spec(make_trigger_spec(kind=TriggerKind.EVENT))  # event_name 있음
    with pytest.raises(InvalidValue):
        validate_trigger_spec(make_trigger_spec(kind=TriggerKind.EVENT, event_name=None))


def test_goal_trigger_is_fail_closed_when_enabled():
    # goal 트리거는 Phase 2 — 현재 enabled면 거부(fail-closed)
    goal = make_trigger_spec(kind=TriggerKind.GOAL)
    with pytest.raises(InvalidValue):
        validate_automation(make_automation(trigger=goal, enabled=True))
    # disabled면 통과(Phase 2 대기 상태)
    validate_automation(make_automation(trigger=goal, enabled=False))


def test_schedule_automation_passes():
    validate_automation(make_automation())  # 기본 SCHEDULE + enabled


def test_high_risk_never_auto_executes():
    # R3/R4 비가역은 judge가 go여도 자동 실행 금지(자동제출금지 T3 fail-closed)
    assert decide_triage_route(risk_tier=ActionRiskTier.R3, judge_passed=True) == "await_approval"
    assert decide_triage_route(risk_tier=ActionRiskTier.R4, judge_passed=True) == "await_approval"


def test_judge_no_go_routes_to_human_review():
    assert decide_triage_route(risk_tier=ActionRiskTier.R1, judge_passed=False) == "human_review"


def test_low_risk_judge_go_auto_executes():
    assert decide_triage_route(risk_tier=ActionRiskTier.R1, judge_passed=True) == "auto_execute"
