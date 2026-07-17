"""Verification Loop grader — 재투입/에스컬레이션 (코드 강제).

PLAN: PLAN_03 Phase 4 · PLAN_31 T2-F3
GREEN: confidence≥임계→PASS, 미만&여력→RETRY, 한도 도달→ESCALATE(escalated=True+notify).
무한루프는 GRADER_MAX_ROUNDS로 방어(재투입이 N 초과 안 함). 프롬프트 변경 0.
"""

import pytest
from src.application.use_cases.grade_manual_check import run_grader_loop
from src.domain.entities.manual_check_eval_result import ManualCheckEvalResult
from src.domain.services.grader import GRADER_MAX_ROUNDS

pytestmark = [pytest.mark.integration]


def _result(confidence: float) -> ManualCheckEvalResult:
    status = "PASS" if confidence >= 0.75 else "FAIL"
    return ManualCheckEvalResult(
        check_id="c1",
        status=status,
        confidence=confidence,
        checklist_results=(),
    )


def test_grader_pass_on_high_confidence_first_round():
    calls: list[int] = []

    def ev(r: int) -> ManualCheckEvalResult:
        calls.append(r)
        return _result(0.9)

    res = run_grader_loop(evaluate_fn=ev)
    assert res.escalated is False
    assert res.grader_rounds == 1
    assert len(calls) == 1  # 임계 통과 → 재투입 없음


def test_grader_retry_then_pass():
    confs = {1: 0.5, 2: 0.92}
    res = run_grader_loop(evaluate_fn=lambda r: _result(confs[r]))
    assert res.grader_rounds == 2  # 1회 재투입 후 통과
    assert res.escalated is False


def test_grader_escalates_at_max_rounds_without_infinite_loop():
    calls: list[int] = []
    escalations: list[ManualCheckEvalResult] = []

    def ev(r: int) -> ManualCheckEvalResult:
        calls.append(r)
        return _result(0.3)  # 항상 임계 미달

    res = run_grader_loop(evaluate_fn=ev, on_escalate=escalations.append)
    assert res.escalated is True  # 한도 도달 → L3 에스컬레이션
    assert res.grader_rounds == GRADER_MAX_ROUNDS
    assert len(calls) == GRADER_MAX_ROUNDS  # N 초과하지 않음(무한루프 방어)
    assert len(escalations) == 1  # L3 notify 1회
