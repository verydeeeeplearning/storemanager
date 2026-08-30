"""검토 처분 유스케이스.

설계서 7장. ReviewGate 미들웨어가 얇은 어댑터로 이 유스케이스를 부른다.
분리의 실익: 여기는 deepagents를 모르므로 처분 5종 전수 테스트가 LLM 호출 0회로 돈다.

축 순서가 곧 사유의 정확도다. 예산을 먼저 보면 기각 사유가 예산으로 덮이고,
오프라인 Reviewer는 "왜 안 나갔나"를 잘못 배운다. 그래서 값싸고 확정적인 축부터
보고, 모델을 부르는 근거 축은 뒤로 미룬다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.application.agents.services.budget import within_daily_budget
from src.application.agents.services.eligibility import is_eligible
from src.application.agents.services.timeliness import is_timely, next_review_at
from src.domain.agents.entities.disposition import Disposition
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.interfaces.clock import ClockPort
from src.domain.agents.interfaces.grounding import GroundingPort
from src.domain.agents.interfaces.ledger import CaseIdFactory, LedgerPort
from src.domain.agents.interfaces.review import (
    CaseSimilarityPort,
    SignalBudgetPort,
    StoreProfilePort,
)
from src.domain.agents.value_objects.enums import DispositionReason
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.services.korea_time import kst_date


@dataclass(frozen=True, slots=True)
class ReviewOutcome:
    """처분과 그 처분이 귀속된 케이스.

    `case_id`를 함께 돌려주는 이유: 알림이 나갈 때 그 케이스에 귀속되어야 하고
    (설계서 3-3), `thread_id = case_id`이므로 승인 대화가 같은 스레드로 이어진다.
    게이트가 이 값을 알림 툴에 주입한다.
    """

    case_id: CaseId
    disposition: Disposition

    @property
    def allows_emission(self) -> bool:
        return self.disposition.allows_emission


class DisposeJudgmentUseCase:
    """판정 후보 한 건을 처분하고 원장에 남긴다."""

    def __init__(
        self,
        *,
        ledger: LedgerPort,
        profiles: StoreProfilePort,
        similarity: CaseSimilarityPort,
        budget: SignalBudgetPort,
        grounding: GroundingPort,
        case_ids: CaseIdFactory,
        clock: ClockPort,
        daily_budget: int,
    ) -> None:
        self._ledger = ledger
        self._profiles = profiles
        self._similarity = similarity
        self._budget = budget
        self._grounding = grounding
        self._case_ids = case_ids
        self._clock = clock
        self._daily_budget = daily_budget

    def execute(self, store_id: StoreId, candidate: JudgmentCandidate) -> ReviewOutcome:
        """처분을 결정하고 **반드시** 원장에 기록한다."""
        disposition = self._decide(store_id, candidate)
        case_id = self._resolve_case_id(store_id, candidate, disposition)
        self._record(store_id, case_id, candidate, disposition)
        return ReviewOutcome(case_id=case_id, disposition=disposition)

    def _decide(self, store_id: StoreId, candidate: JudgmentCandidate) -> Disposition:
        # --- 결정론 3축 ------------------------------------------------
        if not candidate.has_evidence:
            # 스키마가 이미 절반을 걸렀다(설계서 4장). 모델을 부를 필요가 없다.
            return Disposition.rejected(DispositionReason.NO_EVIDENCE)

        now = self._clock.now()
        if not is_eligible(candidate, self._profiles.get(store_id), kst_date(now)):
            return Disposition.rejected(DispositionReason.NOT_ELIGIBLE)

        if (existing := self._similarity.find_recent_similar(store_id, candidate)) is not None:
            return Disposition.merged(into=existing)

        if not is_timely(candidate.deadline, now):
            assert candidate.deadline is not None  # is_timely가 None을 통과시킨다
            return Disposition.held(until=next_review_at(candidate.deadline))

        # --- LLM 1축: 근거 대조 -----------------------------------------
        # Analyst의 추론 과정은 넘기지 않는다. claim + 원문 발췌만(설계서 7장).
        quotes = tuple(item.quote for item in candidate.evidence)
        if not self._grounding.is_grounded(claim=candidate.claim, quotes=quotes):
            return Disposition.rejected(DispositionReason.GROUNDING_FAILED)

        # --- 예산 경합 --------------------------------------------------
        # 🔒 하루 예산의 "하루" 는 **점주의 하루**다 — UTC 로 세면 한국의 새벽 9시간이
        #    어제 몫에 얹힌다.
        emitted = self._budget.count_emitted(store_id, kst_date(now))
        if not within_daily_budget(emitted, self._daily_budget, candidate.impact_score):
            return Disposition.demoted()

        return Disposition.passed()

    def _record(
        self,
        store_id: StoreId,
        case_id: CaseId,
        candidate: JudgmentCandidate,
        disposition: Disposition,
    ) -> None:
        self._ledger.record(
            LedgerEntry(
                store_id=store_id,
                case_id=case_id,
                candidate=candidate,
                disposition=disposition,
                decided_at=self._clock.now(),
            )
        )

    def _resolve_case_id(
        self, store_id: StoreId, candidate: JudgmentCandidate, disposition: Disposition
    ) -> CaseId:
        # 병합은 기존 케이스로 이어진다 — thread_id = case_id 이므로 대화도 이어진다.
        if disposition.merged_into is not None:
            return disposition.merged_into
        if candidate.case_id is not None:
            return candidate.case_id
        return self._case_ids.next_case_id(store_id)
