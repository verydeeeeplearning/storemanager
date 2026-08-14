"""판정 후보와 기준출처.

설계서 0장: 판정 종류 4종, 기준출처 4종.
기준출처에는 우선순위가 있다 — 법정·계약 > 사용자 명시 > 업종 벤치마크 > 사용자 추론.

Analyst는 **재현율 우선**이다. 근거가 없는 후보도 만들어질 수 있어야 하고,
그것을 기각하고 원장에 남기는 일은 ReviewGate가 한다(설계서 7장).
"""

from datetime import UTC, date, datetime

import pytest
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.errors import InvalidJudgmentError
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType
from src.domain.agents.value_objects.ids import CaseId

EVIDENCE = Evidence(
    source_uri="https://law.go.kr/x",
    anchor="제3조 제1항",
    quote="영업시간을 게시하여야 한다",
    observed_at=datetime(2026, 8, 8, tzinfo=UTC),
)


def candidate(**overrides: object) -> JudgmentCandidate:
    defaults: dict[str, object] = {
        "judgment_type": JudgmentType.ELIGIBILITY,
        "criterion_source": CriterionSource.STATUTORY,
        "claim": "영업시간 게시 의무 대상이다",
        "evidence": (EVIDENCE,),
        "impact_score": 0.7,
    }
    return JudgmentCandidate(**{**defaults, **overrides})  # type: ignore[arg-type]


class TestEnumsMatchTheDesign:
    def test_judgment_types_are_the_four_from_the_design(self) -> None:
        assert {t.value for t in JudgmentType} == {"fact", "eligibility", "impact", "attention"}

    def test_criterion_sources_are_the_four_from_the_design(self) -> None:
        assert {s.value for s in CriterionSource} == {
            "statutory",
            "user_explicit",
            "benchmark",
            "user_inferred",
        }


class TestCriterionSourcePriority:
    def test_statutory_outranks_everything(self) -> None:
        # 법정·계약 > 사용자 명시 > 업종 벤치마크 > 사용자 추론
        assert CriterionSource.STATUTORY.priority > CriterionSource.USER_EXPLICIT.priority
        assert CriterionSource.USER_EXPLICIT.priority > CriterionSource.BENCHMARK.priority
        assert CriterionSource.BENCHMARK.priority > CriterionSource.USER_INFERRED.priority

    def test_priorities_are_unique(self) -> None:
        priorities = [s.priority for s in CriterionSource]
        assert len(set(priorities)) == len(priorities)

    def test_sorting_by_priority_puts_statutory_first(self) -> None:
        ordered = sorted(CriterionSource, key=lambda s: s.priority, reverse=True)
        assert ordered[0] is CriterionSource.STATUTORY
        assert ordered[-1] is CriterionSource.USER_INFERRED


class TestEvidenceIsAllowedToBeEmpty:
    def test_candidate_without_evidence_is_representable(self) -> None:
        # 여기서 막으면 ReviewGate가 no_evidence 기각을 **원장에 남길 수 없다**.
        # 재현율 우선 Analyst가 낸 빈 근거 후보도 표현 가능해야 한다.
        assert candidate(evidence=()).evidence == ()

    def test_empty_evidence_is_reported_by_the_candidate_itself(self) -> None:
        assert candidate(evidence=()).has_evidence is False
        assert candidate().has_evidence is True


class TestInvariants:
    def test_claim_must_not_be_empty(self) -> None:
        with pytest.raises(InvalidJudgmentError, match="claim"):
            candidate(claim="   ")

    @pytest.mark.parametrize("score", [-0.01, 1.01, 2.0])
    def test_impact_score_must_be_between_zero_and_one(self, score: float) -> None:
        # 예산 경합에서 후보끼리 비교되므로 척도가 고정되어야 한다(Phase 4).
        with pytest.raises(InvalidJudgmentError, match="impact_score"):
            candidate(impact_score=score)

    @pytest.mark.parametrize("score", [0.0, 0.5, 1.0])
    def test_impact_score_boundaries_are_allowed(self, score: float) -> None:
        assert candidate(impact_score=score).impact_score == score

    @pytest.mark.parametrize("score", ["높음", None, True])
    def test_impact_score_must_be_a_real_number(self, score: object) -> None:
        # bool은 int의 하위형이라 비교 연산이 조용히 통과한다. 명시적으로 막는다.
        with pytest.raises(InvalidJudgmentError, match="impact_score"):
            candidate(impact_score=score)

    def test_is_immutable(self) -> None:
        item = candidate()
        with pytest.raises(AttributeError):
            item.claim = "다른 주장"  # type: ignore[misc]


class TestOptionalFields:
    def test_deadline_defaults_to_none(self) -> None:
        assert candidate().deadline is None

    def test_deadline_accepts_a_date(self) -> None:
        assert candidate(deadline=date(2026, 9, 1)).deadline == date(2026, 9, 1)

    def test_case_id_defaults_to_none_for_a_new_case(self) -> None:
        assert candidate().case_id is None

    def test_case_id_binds_the_candidate_to_an_existing_case(self) -> None:
        assert candidate(case_id=CaseId("case-1")).case_id == CaseId("case-1")

    def test_proposed_action_defaults_to_none(self) -> None:
        assert candidate().proposed_action is None
