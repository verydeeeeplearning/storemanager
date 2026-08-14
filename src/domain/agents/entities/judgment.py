"""판정 후보.

Analyst가 만들고 ReviewGate가 처분한다.

**근거가 비어 있어도 만들어질 수 있다.** 여기서 막으면 ReviewGate가
`no_evidence` 기각을 원장에 남길 수 없고, "왜 안 알려줬냐"에 답할 근거가 사라진다.
재현율 우선 Analyst의 산출물을 그대로 표현하고, 자르는 일은 게이트에 맡긴다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.errors import InvalidJudgmentError
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType
from src.domain.agents.value_objects.ids import CaseId

MIN_IMPACT = 0.0
MAX_IMPACT = 1.0


@dataclass(frozen=True, slots=True)
class JudgmentCandidate:
    """검토 전 판정 후보 한 건."""

    judgment_type: JudgmentType
    criterion_source: CriterionSource
    claim: str
    """주장 한 문장. 근거 대조가 이 문장을 원문과 맞춰본다(설계서 7장)."""

    evidence: tuple[Evidence, ...]
    """근거. 비어 있으면 ReviewGate가 no_evidence로 기각한다."""

    impact_score: float
    """0.0~1.0. 예산 경합에서 후보끼리 비교되므로 척도가 고정되어야 한다."""

    deadline: date | None = field(default=None)
    proposed_action: str | None = field(default=None)
    case_id: CaseId | None = field(default=None)
    """기존 케이스에 귀속되면 그 ID. 새 사안이면 None."""

    def __post_init__(self) -> None:
        if not self.claim.strip():
            msg = "JudgmentCandidate.claim이 비었습니다. 주장 없는 판정은 검토할 수 없습니다."
            raise InvalidJudgmentError(msg)
        if not isinstance(self.impact_score, int | float) or isinstance(self.impact_score, bool):
            msg = f"impact_score는 수여야 합니다: {self.impact_score!r}"
            raise InvalidJudgmentError(msg)
        if not MIN_IMPACT <= self.impact_score <= MAX_IMPACT:
            msg = (
                f"impact_score는 {MIN_IMPACT}~{MAX_IMPACT} 범위여야 합니다: {self.impact_score}. "
                "예산 경합에서 후보끼리 비교되므로 척도가 고정되어야 합니다."
            )
            raise InvalidJudgmentError(msg)

    @property
    def has_evidence(self) -> bool:
        """근거 축을 통과할 수 있는가. ReviewGate의 첫 관문."""
        return bool(self.evidence)
