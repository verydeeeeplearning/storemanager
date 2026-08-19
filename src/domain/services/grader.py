"""Verification Loop grader — confidence 기반 품질 게이트 (PLAN_03 Phase 4 · PLAN_31 T2-F3).

"프롬프트로 품질 보장" 대신 "코드/조건부 분기로 품질 보장". confidence 임계 이상이면 PASS,
미만이고 재투입 여력이 있으면 RETRY, 한도(GRADER_MAX_ROUNDS) 도달이면 ESCALATE(사람 L3).
순수 도메인 결정 함수 — 무한루프는 max_rounds로 구조적으로 방어한다.
"""

from __future__ import annotations

from enum import StrEnum

GRADER_CONFIDENCE_THRESHOLD = 0.75
# 사용자 결정 2026-08-19(비용 상한 해제)로 3 → 20. 라운드 수는 품질 대 비용의 교환이고,
# 비용 쪽 제약을 걷어냈으므로 품질 쪽으로 민다. 무한루프 방어라는 역할은 그대로다.
GRADER_MAX_ROUNDS = 20


class GraderDecision(StrEnum):
    PASS = "PASS"
    RETRY = "RETRY"
    ESCALATE = "ESCALATE"


def grade(
    confidence: float,
    rounds: int,
    *,
    threshold: float = GRADER_CONFIDENCE_THRESHOLD,
    max_rounds: int = GRADER_MAX_ROUNDS,
) -> GraderDecision:
    """confidence/재투입 횟수로 PASS/RETRY/ESCALATE 결정. rounds≥max_rounds면 RETRY 불가."""
    if confidence >= threshold:
        return GraderDecision.PASS
    if rounds >= max_rounds:
        return GraderDecision.ESCALATE
    return GraderDecision.RETRY
