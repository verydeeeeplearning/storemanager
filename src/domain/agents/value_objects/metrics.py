"""평가 지표 값 객체.

설계서 Phase 9 / §13: 원장 복기의 산출물. 처분 분포·오적격률·기각 후 사후 후회건수.
집계 단위는 원장 전체 복원이 아니라 판정 몇 개(처분·주장·시각)뿐이다 — 지표는 그것만
있으면 계산된다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.domain.agents.value_objects.enums import DispositionReason, Verdict


@dataclass(frozen=True, slots=True)
class AuditRecord:
    """복기용 처분 한 건. 원장에서 지표·학습에 필요한 필드만 뽑은 것."""

    verdict: Verdict
    claim: str
    decided_at: datetime
    reason: DispositionReason = DispositionReason.PASSED


@dataclass(frozen=True, slots=True)
class ReviewMetrics:
    """원장 복기 지표.

    - disposition_distribution: 처분 종류별 건수.
    - rejection_rate: 전체 대비 기각 비율(오적격률의 대리 지표).
    - post_rejection_regret: 기각 후 같은 주장이 나중에 통과된 건수(잘못된 기각).
    """

    disposition_distribution: dict[str, int]
    rejection_rate: float
    post_rejection_regret: int
