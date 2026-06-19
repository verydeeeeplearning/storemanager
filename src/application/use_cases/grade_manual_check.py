"""grader 루프 오케스트레이션 — 재투입/에스컬레이션 (PLAN_03 Phase 4 · PLAN_31 T2-F3).

`finalize_projection` 이전 grader 단계. confidence 미달이면 재투입(≤max_rounds), 한도 도달이면
L3 에스컬레이션(escalated=True + on_escalate 알림). 분기는 코드(조건부)로만 — 프롬프트 의존 0.
무한루프는 grade()의 max_rounds 불변식으로 방어한다. 포트/도메인에만 의존.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from src.domain.entities.manual_check_eval_result import ManualCheckEvalResult
from src.domain.services.grader import (
    GRADER_CONFIDENCE_THRESHOLD,
    GRADER_MAX_ROUNDS,
    GraderDecision,
    grade,
)

EvaluateRound = Callable[[int], ManualCheckEvalResult]
EscalateHook = Callable[[ManualCheckEvalResult], None]


def run_grader_loop(
    *,
    evaluate_fn: EvaluateRound,
    threshold: float = GRADER_CONFIDENCE_THRESHOLD,
    max_rounds: int = GRADER_MAX_ROUNDS,
    on_escalate: EscalateHook | None = None,
) -> ManualCheckEvalResult:
    """confidence가 임계를 넘거나 한도 도달까지 evaluate_fn(round)을 재투입한다."""
    rounds = 0
    while True:
        rounds += 1
        result = evaluate_fn(rounds)
        decision = grade(result.confidence, rounds, threshold=threshold, max_rounds=max_rounds)
        if decision is GraderDecision.RETRY:
            continue
        final = replace(
            result, grader_rounds=rounds, escalated=decision is GraderDecision.ESCALATE
        )
        if final.escalated and on_escalate is not None:
            on_escalate(final)
        return final
