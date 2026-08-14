"""기준 갱신 제안 값 객체.

설계서 Phase 9: 원장 복기의 학습 산출물. 반복된 기각·강등·보류를 (주장, 사유)로 묶어
"이 기준을 손봐야 하지 않나"라는 제안을 만든다. 제안일 뿐 자동 적용하지 않는다 —
기준 확정은 사람·전문가 경계다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.agents.value_objects.enums import DispositionReason


@dataclass(frozen=True, slots=True)
class CriteriaProposal:
    """기준 갱신 제안 하나. 같은 주장·사유가 몇 번 걸렸는지(occurrences)가 우선순위다."""

    claim: str
    reason: DispositionReason
    occurrences: int
