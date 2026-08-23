"""DisposeJudgmentUseCase — 처분 5종 전수. LLM 호출 0회.

설계서 7장: 4축 중 3축은 결정론이므로 코드에서 처리하고, 근거 축만 별도 모델을 부른다.
Phase 4에서는 근거 축을 항상 통과하는 스텁으로 두고(Phase 5에서 연결),
결정론 축과 예산 경합만 확정한다.

**처분 5종이 전부 원장에 남는다.** 기각·강등·보류가 남아야 "왜 안 알려줬냐"에
답할 수 있고, 그 기록이 오프라인 Reviewer의 학습 입력이 된다.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from src.application.agents.use_cases.dispose_judgment import DisposeJudgmentUseCase
from src.domain.agents.entities.disposition import Disposition
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.entities.store_profile import StoreProfile
from src.domain.agents.value_objects.enums import (
    CriterionSource,
    DispositionReason,
    JudgmentType,
    Verdict,
)
from src.domain.agents.value_objects.ids import CaseId, StoreId

NOW = datetime(2026, 8, 9, 12, 0, tzinfo=UTC)
STORE = StoreId("store-001")

EVIDENCE = Evidence(
    source_uri="https://law.go.kr/x",
    anchor="제3조 제1항",
    quote="영업시간을 게시하여야 한다",
    observed_at=NOW - timedelta(hours=1),
)


def candidate(**overrides: object) -> JudgmentCandidate:
    defaults: dict[str, object] = {
        "judgment_type": JudgmentType.ELIGIBILITY,
        "criterion_source": CriterionSource.STATUTORY,
        "claim": "영업시간 게시 의무 대상이다",
        "evidence": (EVIDENCE,),
        "impact_score": 0.5,
    }
    return JudgmentCandidate(**{**defaults, **overrides})  # type: ignore[arg-type]


# --- 테스트 대역 ---------------------------------------------------------------


class FrozenClock:
    def __init__(self, now: datetime = NOW) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class RecordingLedger:
    def __init__(self) -> None:
        self.entries: list[LedgerEntry] = []

    def record(self, entry: LedgerEntry) -> None:
        self.entries.append(entry)

    def record_delivery(self, record: object) -> None:
        # 처분 유스케이스는 배송을 기록하지 않는다 — EmitSignalUseCase의 몫이다.
        raise AssertionError("DisposeJudgmentUseCase는 record_delivery를 부르지 않는다")


class StubProfiles:
    def __init__(self, profile: StoreProfile | None = None) -> None:
        self.profile = profile or StoreProfile(store_id=STORE, business_types=frozenset({"cafe"}))

    def get(self, store_id: StoreId) -> StoreProfile:
        return self.profile


class StubSimilarity:
    def __init__(self, existing: CaseId | None = None) -> None:
        self.existing = existing

    def find_recent_similar(self, store_id: StoreId, item: JudgmentCandidate) -> CaseId | None:
        return self.existing


class StubBudget:
    def __init__(self, emitted_today: int = 0) -> None:
        self.emitted_today = emitted_today

    def count_emitted(self, store_id: StoreId, on: date) -> int:
        return self.emitted_today


class AlwaysGrounded:
    """Phase 4 스텁. Phase 5에서 review 슬롯 모델로 교체된다."""

    calls: int = 0

    def __init__(self) -> None:
        self.result = True

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        type(self).calls += 1
        return self.result


class SequentialCaseIds:
    def __init__(self) -> None:
        self.issued = 0

    def next_case_id(self, store_id: StoreId) -> CaseId:
        self.issued += 1
        return CaseId(f"case-{self.issued:04d}")


class SpyGrounding:
    """근거 축에 무엇이 넘어가는지 기록한다."""

    def __init__(self, result: bool = True) -> None:
        self.result = result
        self.seen: list[tuple[str, tuple[str, ...]]] = []

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        self.seen.append((claim, quotes))
        return self.result


def build(
    *,
    profile: StoreProfile | None = None,
    existing_case: CaseId | None = None,
    emitted_today: int = 0,
    daily_budget: int = 5,
    now: datetime = NOW,
    grounded: bool = True,
    grounding: SpyGrounding | None = None,
) -> tuple[DisposeJudgmentUseCase, RecordingLedger]:
    ledger = RecordingLedger()
    use_case = DisposeJudgmentUseCase(
        ledger=ledger,
        profiles=StubProfiles(profile),
        similarity=StubSimilarity(existing_case),
        budget=StubBudget(emitted_today),
        grounding=grounding if grounding is not None else _counting_grounding(grounded),
        case_ids=SequentialCaseIds(),
        clock=FrozenClock(now),
        daily_budget=daily_budget,
    )
    return use_case, ledger


def _counting_grounding(result: bool) -> AlwaysGrounded:
    stub = AlwaysGrounded()
    stub.result = result
    return stub


def decide(use_case: DisposeJudgmentUseCase, item: JudgmentCandidate) -> Disposition:
    """처분만 꺼낸다. 케이스 귀속은 원장 기록으로 따로 확인한다."""
    return use_case.execute(STORE, item).disposition


# --- 처분 5종 -------------------------------------------------------------------


class TestPass:
    def test_clean_candidate_passes(self) -> None:
        use_case, _ = build()
        assert decide(use_case, candidate()).verdict is Verdict.PASS

    def test_pass_reason_is_recorded_explicitly(self) -> None:
        use_case, _ = build()
        assert decide(use_case, candidate()).reason is DispositionReason.PASSED

    def test_pass_allows_emission(self) -> None:
        use_case, _ = build()
        assert decide(use_case, candidate()).verdict.allows_emission is True


class TestRejectOnMissingEvidence:
    def test_candidate_without_evidence_is_rejected(self) -> None:
        # 설계서 4장: evidence가 비면 근거 축이 자동 기각된다. LLM을 부르지 않는다.
        use_case, _ = build()
        disposition = decide(use_case, candidate(evidence=()))
        assert disposition.verdict is Verdict.REJECT
        assert disposition.reason is DispositionReason.NO_EVIDENCE

    def test_no_evidence_short_circuits_before_the_grounding_model(self) -> None:
        AlwaysGrounded.calls = 0
        use_case, _ = build()
        decide(use_case, candidate(evidence=()))
        assert AlwaysGrounded.calls == 0


class TestRejectOnIneligibility:
    def test_inactive_store_rejects_everything(self) -> None:
        profile = StoreProfile(store_id=STORE, business_types=frozenset(), active=False)
        use_case, _ = build(profile=profile)
        disposition = decide(use_case, candidate())
        assert disposition.verdict is Verdict.REJECT
        assert disposition.reason is DispositionReason.NOT_ELIGIBLE

    def test_eligibility_claim_from_an_inferred_criterion_is_rejected(self) -> None:
        # 추론된 기준으로 "이 매장이 대상이다"를 단정할 수 없다.
        # 기준출처 우선순위(설계서 0장)가 여기서 값을 한다.
        use_case, _ = build()
        disposition = decide(
            use_case,
            candidate(
                judgment_type=JudgmentType.ELIGIBILITY,
                criterion_source=CriterionSource.USER_INFERRED,
            ),
        )
        assert disposition.verdict is Verdict.REJECT
        assert disposition.reason is DispositionReason.NOT_ELIGIBLE

    def test_non_eligibility_claim_from_an_inferred_criterion_is_allowed(self) -> None:
        # 주의 환기는 약한 기준으로도 낼 수 있다. 적격 단정만 막는다.
        use_case, _ = build()
        disposition = decide(
            use_case,
            candidate(
                judgment_type=JudgmentType.ATTENTION,
                criterion_source=CriterionSource.USER_INFERRED,
            ),
        )
        assert disposition.verdict is not Verdict.REJECT

    def test_expired_deadline_is_rejected_not_held(self) -> None:
        # 지난 기회를 알릴 이유가 없다. 보류가 아니라 기각이다.
        use_case, _ = build()
        disposition = decide(use_case, candidate(deadline=date(2026, 8, 1)))
        assert disposition.verdict is Verdict.REJECT
        assert disposition.reason is DispositionReason.NOT_ELIGIBLE


class TestMergeOnDuplicate:
    def test_similar_recent_case_merges(self) -> None:
        use_case, _ = build(existing_case=CaseId("case-0007"))
        disposition = decide(use_case, candidate())
        assert disposition.verdict is Verdict.MERGE
        assert disposition.reason is DispositionReason.DUPLICATE

    def test_merge_carries_the_existing_case_id(self) -> None:
        use_case, _ = build(existing_case=CaseId("case-0007"))
        assert decide(use_case, candidate()).merged_into == CaseId("case-0007")

    def test_merge_does_not_allow_emission(self) -> None:
        use_case, _ = build(existing_case=CaseId("case-0007"))
        assert decide(use_case, candidate()).verdict.allows_emission is False


class TestHoldOnTimeliness:
    def test_deadline_far_in_the_future_is_held(self) -> None:
        use_case, _ = build()
        disposition = decide(use_case, candidate(deadline=date(2026, 12, 1)))
        assert disposition.verdict is Verdict.HOLD
        assert disposition.reason is DispositionReason.NOT_TIMELY

    def test_hold_carries_the_next_review_time(self) -> None:
        use_case, _ = build()
        disposition = decide(use_case, candidate(deadline=date(2026, 12, 1)))
        assert disposition.next_review_at is not None
        assert disposition.next_review_at > NOW

    def test_deadline_inside_the_lead_window_is_timely(self) -> None:
        use_case, _ = build()
        near = (NOW + timedelta(days=3)).date()
        assert decide(use_case, candidate(deadline=near)).verdict is Verdict.PASS

    def test_candidate_without_a_deadline_is_timely(self) -> None:
        use_case, _ = build()
        assert decide(use_case, candidate(deadline=None)).verdict is Verdict.PASS


class TestRejectOnGroundingFailure:
    """근거 축 — Phase 5에서 review 슬롯 모델이 꽂히는 자리."""

    def test_ungrounded_claim_is_rejected(self) -> None:
        use_case, _ = build(grounded=False)
        disposition = decide(use_case, candidate())
        assert disposition.verdict is Verdict.REJECT
        assert disposition.reason is DispositionReason.GROUNDING_FAILED

    def test_grounding_receives_only_the_claim_and_quotes(self) -> None:
        # 설계서 7장: Analyst의 추론 과정은 넘기지 않는다.
        spy = SpyGrounding(result=True)
        use_case, _ = build(grounding=spy)
        decide(use_case, candidate())
        assert spy.seen == [("영업시간 게시 의무 대상이다", ("영업시간을 게시하여야 한다",))]

    def test_grounding_failure_is_recorded(self) -> None:
        use_case, ledger = build(grounded=False)
        decide(use_case, candidate())
        assert ledger.entries[0].disposition.reason is DispositionReason.GROUNDING_FAILED

    def test_grounding_runs_before_the_budget_axis(self) -> None:
        # 예산이 꽉 찼어도 근거가 없으면 기각이다 — 사유가 예산으로 덮이면 안 된다.
        use_case, _ = build(grounded=False, emitted_today=99, daily_budget=5)
        assert decide(use_case, candidate()).reason is DispositionReason.GROUNDING_FAILED


class TestDemoteOnBudget:
    def test_over_budget_candidate_is_demoted(self) -> None:
        use_case, _ = build(emitted_today=5, daily_budget=5)
        disposition = decide(use_case, candidate(impact_score=0.5))
        assert disposition.verdict is Verdict.DEMOTE
        assert disposition.reason is DispositionReason.BUDGET

    def test_under_budget_candidate_passes(self) -> None:
        use_case, _ = build(emitted_today=4, daily_budget=5)
        assert decide(use_case, candidate()).verdict is Verdict.PASS

    def test_very_high_impact_overrides_the_daily_budget(self) -> None:
        # 사소한 알림 5건이 먼저 나갔다고 법정 마감이 묻히면 안 된다.
        use_case, _ = build(emitted_today=99, daily_budget=5)
        assert decide(use_case, candidate(impact_score=1.0)).verdict is Verdict.PASS

    def test_budget_is_the_last_axis_so_rejects_are_not_masked_by_it(self) -> None:
        # 예산이 꽉 찼어도 기각 사유가 있으면 기각으로 남아야 학습 입력이 정확하다.
        use_case, _ = build(emitted_today=99, daily_budget=5)
        assert decide(use_case, candidate(evidence=())).reason is (DispositionReason.NO_EVIDENCE)


# --- 원장 -----------------------------------------------------------------------


class TestEveryVerdictReachesTheLedger:
    @pytest.mark.parametrize(
        ("kwargs", "expected"),
        [
            ({}, Verdict.PASS),
            ({"evidence": ()}, Verdict.REJECT),
            ({"deadline": date(2026, 12, 1)}, Verdict.HOLD),
        ],
    )
    def test_disposition_is_recorded(self, kwargs: dict[str, object], expected: Verdict) -> None:
        use_case, ledger = build()
        decide(use_case, candidate(**kwargs))
        assert [e.disposition.verdict for e in ledger.entries] == [expected]

    def test_merge_is_recorded(self) -> None:
        use_case, ledger = build(existing_case=CaseId("case-0007"))
        decide(use_case, candidate())
        assert ledger.entries[0].disposition.verdict is Verdict.MERGE

    def test_demote_is_recorded(self) -> None:
        use_case, ledger = build(emitted_today=99, daily_budget=5)
        decide(use_case, candidate(impact_score=0.1))
        assert ledger.entries[0].disposition.verdict is Verdict.DEMOTE

    def test_exactly_one_entry_per_decision(self) -> None:
        use_case, ledger = build()
        decide(use_case, candidate())
        assert len(ledger.entries) == 1

    def test_entry_carries_the_candidate_for_later_review(self) -> None:
        # Phase 9 오프라인 Reviewer가 이걸 읽는다.
        use_case, ledger = build()
        decide(use_case, candidate())
        assert ledger.entries[0].candidate.claim == "영업시간 게시 의무 대상이다"

    def test_entry_carries_the_decision_time(self) -> None:
        use_case, ledger = build()
        decide(use_case, candidate())
        assert ledger.entries[0].decided_at == NOW

    def test_entry_carries_the_store_scope(self) -> None:
        use_case, ledger = build()
        decide(use_case, candidate())
        assert ledger.entries[0].store_id == STORE


class TestCaseIdentity:
    def test_new_candidate_gets_a_fresh_case_id(self) -> None:
        use_case, ledger = build()
        decide(use_case, candidate())
        assert ledger.entries[0].case_id == CaseId("case-0001")

    def test_candidate_bound_to_a_case_keeps_it(self) -> None:
        use_case, ledger = build()
        decide(use_case, candidate(case_id=CaseId("case-0099")))
        assert ledger.entries[0].case_id == CaseId("case-0099")

    def test_merged_candidate_is_recorded_under_the_existing_case(self) -> None:
        # thread_id = case_id 이므로, 병합된 사안은 기존 대화 스레드로 이어져야 한다.
        use_case, ledger = build(existing_case=CaseId("case-0007"))
        decide(use_case, candidate())
        assert ledger.entries[0].case_id == CaseId("case-0007")


class TestAxisOrder:
    def test_evidence_axis_precedes_eligibility(self) -> None:
        profile = StoreProfile(store_id=STORE, business_types=frozenset(), active=False)
        use_case, _ = build(profile=profile)
        assert decide(use_case, candidate(evidence=())).reason is (DispositionReason.NO_EVIDENCE)

    def test_eligibility_precedes_dedup(self) -> None:
        profile = StoreProfile(store_id=STORE, business_types=frozenset(), active=False)
        use_case, _ = build(profile=profile, existing_case=CaseId("case-0007"))
        assert decide(use_case, candidate()).reason is DispositionReason.NOT_ELIGIBLE

    def test_dedup_precedes_timeliness(self) -> None:
        use_case, _ = build(existing_case=CaseId("case-0007"))
        assert decide(use_case, candidate(deadline=date(2026, 12, 1))).reason is (
            DispositionReason.DUPLICATE
        )


class TestTodayIsTheKoreanDay:
    """🔴 자격 마감과 **일일 예산**도 한국 달력으로 센다 (2026-08-23).

    `now.date()` 가 두 곳에 있었다 — `is_eligible(..., today)` 의 마감 비교와
    `count_emitted(store_id, on)` 의 예산 날짜. production 시계(`SystemClock`)는 UTC 를
    돌려주므로 **KST 00:00~09:00 에는 둘 다 하루 뒤처진다**:

    - 한국에서 어제 마감된 기회가 *"아직 안 지났다"* 로 판정돼 점주에게 나간다.
    - *"오늘 몇 건 냈는가"* 를 어제로 물어, 새벽의 발화가 어제 예산을 쓴다.

    ⚠️ 이 파일의 `NOW` 는 UTC 12:00(= KST 21:00)이라 두 시간대의 날짜가 일치한다.
       기존 테스트가 전부 그 15시간 구간 안에 있어서 이 결함을 볼 수 없었다.
    """

    #: KST 2026-08-10 00:30 — 한국은 이미 10일, UTC 는 아직 9일.
    JUST_AFTER_KOREAN_MIDNIGHT = datetime(2026, 8, 9, 15, 30, tzinfo=UTC)

    class _RecordingBudget:
        def __init__(self) -> None:
            self.asked: list[date] = []

        def count_emitted(self, store_id: StoreId, on: date) -> int:
            self.asked.append(on)
            return 0

    def _use_case(self, budget: object) -> DisposeJudgmentUseCase:
        return DisposeJudgmentUseCase(
            ledger=RecordingLedger(),
            profiles=StubProfiles(),
            similarity=StubSimilarity(None),
            budget=budget,  # type: ignore[arg-type]
            grounding=AlwaysGrounded(),
            case_ids=SequentialCaseIds(),
            clock=FrozenClock(self.JUST_AFTER_KOREAN_MIDNIGHT),
            daily_budget=5,
        )

    def test_the_daily_budget_is_asked_for_the_korean_day(self) -> None:
        budget = self._RecordingBudget()

        # ⚠️ 마감이 멀면 `is_timely` 가 **예산 앞에서** 보류로 끊는다 — 12월로 뒀다가
        #    예산이 한 번도 안 불려 이 테스트가 *엉뚱한 이유로* 빨갰다. 알림 창(D-7)
        #    안쪽이면서 아직 지나지 않은 날짜여야 예산 줄까지 도달한다.
        self._use_case(budget).execute(STORE, candidate(deadline=date(2026, 8, 10)))

        assert budget.asked == [date(2026, 8, 10)], (
            "일일 예산을 UTC 날짜로 묻고 있다 — 한국의 새벽 9시간이 어제 몫에 얹힌다."
        )

    def test_a_deadline_that_passed_in_korea_is_rejected(self) -> None:
        outcome = self._use_case(self._RecordingBudget()).execute(
            STORE, candidate(deadline=date(2026, 8, 9))
        )

        assert outcome.disposition.reason is DispositionReason.NOT_ELIGIBLE, (
            "한국에서 어제 마감된 기회가 아직 열려 있다고 판정됐다."
        )

    def test_a_deadline_still_open_in_korea_is_not_rejected(self) -> None:
        """🔒 공허 방지 — *"항상 기각"* 으로 바꿔도 위 테스트는 통과한다."""

        outcome = self._use_case(self._RecordingBudget()).execute(
            STORE, candidate(deadline=date(2026, 8, 10))
        )

        assert outcome.disposition.reason is not DispositionReason.NOT_ELIGIBLE
