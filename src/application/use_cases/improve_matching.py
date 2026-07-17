"""Learn 루프 — 매칭 정확도 telemetry → 업종별 개선 제안 (PLAN_04 Phase 5 · SPEC §6.3).

`GrantOutcomeEvent`(수령 성공/실패)를 업종(biz_type)별로 집계해 매칭 정확도(matched 중 awarded
비율)를 산출한다. 표본이 충분하고 정확도가 임계 미만인 업종은 직접 쓰기 대신 **매칭 규칙 개선을
제안**한다(propose→admin 승인, 진단 §E-6). 자율 개선이 아니라 사람 승인 경로. 포트/도메인 의존.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from src.domain.events.grant_outcome import GrantOutcomeEvent

# 개선 제안 staging seam — 제안 dict → PendingWriteId (직접 쓰기 금지).
ProposeSkill = Callable[[dict[str, Any]], str]

# 정확도 임계(이하면 개선 제안) + 최소 표본(노이즈 방지).
MATCH_ACCURACY_THRESHOLD = 0.5
MIN_SAMPLES = 3


@dataclass(frozen=True)
class BizTypeAccuracy:
    """업종별 매칭 정확도 — matched 중 awarded 비율."""

    biz_type: str
    matched: int
    awarded: int

    @property
    def accuracy(self) -> float:
        return self.awarded / self.matched if self.matched else 0.0


def summarize_accuracy(
    events: Sequence[GrantOutcomeEvent],
) -> dict[str, BizTypeAccuracy]:
    """업종별 (matched, awarded) 집계 → 정확도 요약."""
    matched: dict[str, int] = {}
    awarded: dict[str, int] = {}
    for ev in events:
        if not ev.matched:
            continue
        matched[ev.biz_type] = matched.get(ev.biz_type, 0) + 1
        if ev.awarded:
            awarded[ev.biz_type] = awarded.get(ev.biz_type, 0) + 1
    return {
        biz: BizTypeAccuracy(biz_type=biz, matched=m, awarded=awarded.get(biz, 0))
        for biz, m in matched.items()
    }


def improve_matching(
    *,
    events: Sequence[GrantOutcomeEvent],
    propose: ProposeSkill,
    threshold: float = MATCH_ACCURACY_THRESHOLD,
    min_samples: int = MIN_SAMPLES,
) -> list[str]:
    """저정확도 업종마다 매칭 규칙 개선을 제안(staging). 제안한 PendingWriteId 목록 반환."""
    proposals: list[str] = []
    for biz, acc in sorted(summarize_accuracy(events).items()):
        if acc.matched < min_samples or acc.accuracy >= threshold:
            continue
        proposals.append(
            propose(
                {
                    "kind": "matching_rule_improvement",
                    "biz_type": biz,
                    "accuracy": acc.accuracy,
                    "matched": acc.matched,
                    "awarded": acc.awarded,
                    "suggestion": f"{biz} 업종 매칭 조건 정교화(자격요건 필터 강화)",
                }
            )
        )
    return proposals
