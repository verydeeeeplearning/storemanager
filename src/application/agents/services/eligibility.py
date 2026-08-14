"""적격 축.

설계서 13장이 **오적격률을 가장 치명적인 지표**로 표시했다. 해당 없는 매장에
알림이 가는 것은 무시로 끝나지 않고 신뢰를 깎는다.

규칙은 좁고 명시적으로 둔다. 넓은 추론 규칙을 여기 넣으면 왜 기각됐는지 설명할 수
없게 되고, 원장 기록의 학습 가치가 떨어진다.
"""

from __future__ import annotations

from datetime import date

from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.store_profile import StoreProfile
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType

MIN_ELIGIBILITY_CRITERION_PRIORITY = CriterionSource.BENCHMARK.priority
"""적격을 단정하려면 최소 이 강도의 기준이 필요하다.

추론된 기준(`USER_INFERRED`)만으로 "이 매장이 대상이다"라고 말할 수 없다.
주의 환기는 약한 기준으로도 낼 수 있다 — 막는 것은 적격 단정뿐이다.
"""


def is_eligible(candidate: JudgmentCandidate, profile: StoreProfile, today: date) -> bool:
    """이 판정이 이 매장에 적용 가능한가."""
    if not profile.active:
        # 폐업·휴업 매장에는 어떤 판정도 해당하지 않는다.
        return False

    if _claims_eligibility_on_a_weak_criterion(candidate):
        return False

    return not _deadline_has_passed(candidate, today)


def _claims_eligibility_on_a_weak_criterion(candidate: JudgmentCandidate) -> bool:
    return (
        candidate.judgment_type is JudgmentType.ELIGIBILITY
        and candidate.criterion_source.priority < MIN_ELIGIBILITY_CRITERION_PRIORITY
    )


def _deadline_has_passed(candidate: JudgmentCandidate, today: date) -> bool:
    # 지난 기회를 알릴 이유가 없다. 보류가 아니라 기각이다 — 다시 볼 시점이 없다.
    return candidate.deadline is not None and candidate.deadline < today
