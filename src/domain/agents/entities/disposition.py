"""검토 처분.

설계서 7장의 4축 + 예산 경합이 내리는 결론 한 건.

처분마다 딸려야 할 정보가 다르다 — 병합은 어느 케이스로 합쳤는지, 보류는 언제 다시
볼지가 없으면 기록으로서 쓸모가 없다. 그래서 생성 시점에 강제한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.domain.agents.errors import IncoherentDispositionError
from src.domain.agents.value_objects.enums import DispositionReason, Verdict
from src.domain.agents.value_objects.ids import CaseId


@dataclass(frozen=True, slots=True)
class Disposition:
    """판정 후보 한 건에 대한 처분."""

    verdict: Verdict
    reason: DispositionReason

    merged_into: CaseId | None = None
    """`MERGE`일 때 합쳐진 대상 케이스."""

    next_review_at: datetime | None = None
    """`HOLD`일 때 다시 볼 시각."""

    def __post_init__(self) -> None:
        if self.verdict is Verdict.MERGE and self.merged_into is None:
            msg = "MERGE 처분에는 병합 대상 case_id가 있어야 합니다. 없으면 추적이 끊깁니다."
            raise IncoherentDispositionError(msg)
        if self.verdict is Verdict.HOLD and self.next_review_at is None:
            msg = "HOLD 처분에는 next_review_at이 있어야 합니다. 없으면 영원히 보류됩니다."
            raise IncoherentDispositionError(msg)
        if self.verdict is Verdict.PASS and self.reason is not DispositionReason.PASSED:
            msg = f"PASS 처분의 사유는 PASSED여야 합니다: {self.reason}"
            raise IncoherentDispositionError(msg)
        if self.verdict is not Verdict.PASS and self.reason is DispositionReason.PASSED:
            msg = f"PASSED 사유는 PASS 처분에만 쓸 수 있습니다: {self.verdict}"
            raise IncoherentDispositionError(msg)

    @property
    def allows_emission(self) -> bool:
        return self.verdict.allows_emission

    # --- 생성자 -----------------------------------------------------------
    @classmethod
    def passed(cls) -> Disposition:
        return cls(verdict=Verdict.PASS, reason=DispositionReason.PASSED)

    @classmethod
    def rejected(cls, reason: DispositionReason) -> Disposition:
        return cls(verdict=Verdict.REJECT, reason=reason)

    @classmethod
    def merged(cls, into: CaseId) -> Disposition:
        return cls(verdict=Verdict.MERGE, reason=DispositionReason.DUPLICATE, merged_into=into)

    @classmethod
    def held(cls, until: datetime) -> Disposition:
        return cls(verdict=Verdict.HOLD, reason=DispositionReason.NOT_TIMELY, next_review_at=until)

    @classmethod
    def demoted(cls) -> Disposition:
        return cls(verdict=Verdict.DEMOTE, reason=DispositionReason.BUDGET)
