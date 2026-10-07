"""스키마 출력 → 도메인 엔티티 매퍼.

알림 툴 인자(`emit_signal`)는 `parse_candidate_args` 를 거쳐 판정 후보가 된다. 이 경계에서
형식을 확정해 두면 안쪽 계층은 방어 코드를 쓰지 않아도 된다.

2026-10-07 PLAN_70 B3: `{"candidates": [...]}` 봉투를 읽던 `parse_judgment_response`,
`parse_judgment_payload` 는 호출처가 시험뿐이라 지웠다. 후보 한 건의 검증(`_to_candidate` 와
필드 검증기)은 운영 경로인 `parse_candidate_args` 가 그대로 쓰므로 이 시험이 계속 고정한다.
"""

from datetime import date

import pytest
from src.domain.agents.errors import MalformedJudgmentPayloadError
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType
from src.domain.agents.value_objects.ids import CaseId
from src.infrastructure.agents.mappers import parse_candidate_args

RAW_EVIDENCE = {
    "source_uri": "https://law.go.kr/x",
    "anchor": "제3조 제1항",
    "quote": "영업시간을 게시하여야 한다",
}

RAW_CANDIDATE = {
    "judgment_type": "eligibility",
    "criterion_source": "statutory",
    "claim": "영업시간 게시 의무 대상이다",
    "evidence": [RAW_EVIDENCE],
    "impact_score": 0.7,
}


class TestHappyPath:
    def test_maps_a_single_candidate(self) -> None:
        item = parse_candidate_args(RAW_CANDIDATE)
        assert item.judgment_type is JudgmentType.ELIGIBILITY
        assert item.criterion_source is CriterionSource.STATUTORY
        assert item.claim == "영업시간 게시 의무 대상이다"
        assert item.impact_score == 0.7

    def test_maps_evidence_anchors(self) -> None:
        item = parse_candidate_args(RAW_CANDIDATE)
        assert item.evidence[0].anchor == "제3조 제1항"

    def test_maps_optional_fields(self) -> None:
        item = parse_candidate_args(
            {
                **RAW_CANDIDATE,
                "deadline": "2026-09-01",
                "proposed_action": "안내문 게시",
                "case_id": "case-1",
            }
        )
        assert item.deadline == date(2026, 9, 1)
        assert item.proposed_action == "안내문 게시"
        assert item.case_id == CaseId("case-1")

    def test_null_optional_fields_become_none(self) -> None:
        item = parse_candidate_args(
            {**RAW_CANDIDATE, "deadline": None, "proposed_action": None, "case_id": None}
        )
        assert (item.deadline, item.proposed_action, item.case_id) == (None, None, None)


class TestEmptyEvidenceSurvivesTheBoundary:
    def test_candidate_with_no_evidence_is_mapped_not_dropped(self) -> None:
        # 여기서 버리면 ReviewGate가 no_evidence 기각을 원장에 남길 수 없다.
        item = parse_candidate_args({**RAW_CANDIDATE, "evidence": []})
        assert item.has_evidence is False

    def test_missing_evidence_key_is_treated_as_empty(self) -> None:
        raw = {k: v for k, v in RAW_CANDIDATE.items() if k != "evidence"}
        item = parse_candidate_args(raw)
        assert item.has_evidence is False


class TestMalformedPayloadsFailLoudly:
    def test_unknown_judgment_type_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="judgment_type"):
            parse_candidate_args({**RAW_CANDIDATE, "judgment_type": "guess"})

    def test_unknown_criterion_source_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="criterion_source"):
            parse_candidate_args({**RAW_CANDIDATE, "criterion_source": "vibes"})

    def test_out_of_range_impact_score_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="impact_score"):
            parse_candidate_args({**RAW_CANDIDATE, "impact_score": 3})

    def test_non_numeric_impact_score_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="impact_score"):
            parse_candidate_args({**RAW_CANDIDATE, "impact_score": "높음"})

    def test_evidence_missing_an_anchor_raises(self) -> None:
        raw = {**RAW_CANDIDATE, "evidence": [{"source_uri": "x", "quote": "y"}]}
        with pytest.raises(MalformedJudgmentPayloadError, match="evidence"):
            parse_candidate_args(raw)

    def test_unparseable_deadline_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="deadline"):
            parse_candidate_args({**RAW_CANDIDATE, "deadline": "다음 달"})

    def test_invalid_case_id_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="case_id"):
            parse_candidate_args({**RAW_CANDIDATE, "case_id": "../other"})

    def test_candidate_that_is_not_an_object_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError):
            parse_candidate_args("문자열")  # type: ignore[arg-type]

    def test_empty_claim_raises(self) -> None:
        # 도메인 불변식 위반이 경계에서 매퍼 오류로 번역된다.
        with pytest.raises(MalformedJudgmentPayloadError, match="claim"):
            parse_candidate_args({**RAW_CANDIDATE, "claim": "  "})

    def test_evidence_that_is_not_a_list_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="evidence"):
            parse_candidate_args({**RAW_CANDIDATE, "evidence": {"a": 1}})

    def test_evidence_item_that_is_not_an_object_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="evidence"):
            parse_candidate_args({**RAW_CANDIDATE, "evidence": ["근거"]})

    def test_boolean_impact_score_raises(self) -> None:
        # bool은 int의 하위형이라 float()로 조용히 0.0/1.0이 된다.
        with pytest.raises(MalformedJudgmentPayloadError, match="impact_score"):
            parse_candidate_args({**RAW_CANDIDATE, "impact_score": True})

    def test_missing_impact_score_raises(self) -> None:
        raw = {k: v for k, v in RAW_CANDIDATE.items() if k != "impact_score"}
        with pytest.raises(MalformedJudgmentPayloadError, match="impact_score"):
            parse_candidate_args(raw)
