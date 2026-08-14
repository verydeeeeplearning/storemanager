"""스키마 출력 → 도메인 엔티티 매퍼.

subagent의 `structured_response`는 JSON으로 직렬화되어 부모의 ToolMessage 내용으로
돌아온다(deepagents 실측). 그 경계를 넘는 곳이 여기다.

경계에서 형식을 확정해 두면 안쪽 계층은 방어 코드를 쓰지 않아도 된다.
"""

import json
from datetime import date

import pytest
from src.domain.agents.errors import MalformedJudgmentPayloadError
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType
from src.domain.agents.value_objects.ids import CaseId
from src.infrastructure.agents.mappers import (
    parse_judgment_payload,
    parse_judgment_response,
)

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
        [item] = parse_judgment_payload({"candidates": [RAW_CANDIDATE]})
        assert item.judgment_type is JudgmentType.ELIGIBILITY
        assert item.criterion_source is CriterionSource.STATUTORY
        assert item.claim == "영업시간 게시 의무 대상이다"
        assert item.impact_score == 0.7

    def test_maps_evidence_anchors(self) -> None:
        [item] = parse_judgment_payload({"candidates": [RAW_CANDIDATE]})
        assert item.evidence[0].anchor == "제3조 제1항"

    def test_maps_an_empty_candidate_list(self) -> None:
        assert parse_judgment_payload({"candidates": []}) == ()

    def test_maps_optional_fields(self) -> None:
        [item] = parse_judgment_payload(
            {
                "candidates": [
                    {
                        **RAW_CANDIDATE,
                        "deadline": "2026-09-01",
                        "proposed_action": "안내문 게시",
                        "case_id": "case-1",
                    }
                ]
            }
        )
        assert item.deadline == date(2026, 9, 1)
        assert item.proposed_action == "안내문 게시"
        assert item.case_id == CaseId("case-1")

    def test_null_optional_fields_become_none(self) -> None:
        [item] = parse_judgment_payload(
            {
                "candidates": [
                    {**RAW_CANDIDATE, "deadline": None, "proposed_action": None, "case_id": None}
                ]
            }
        )
        assert (item.deadline, item.proposed_action, item.case_id) == (None, None, None)


class TestEmptyEvidenceSurvivesTheBoundary:
    def test_candidate_with_no_evidence_is_mapped_not_dropped(self) -> None:
        # 여기서 버리면 ReviewGate가 no_evidence 기각을 원장에 남길 수 없다.
        [item] = parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "evidence": []}]})
        assert item.has_evidence is False

    def test_missing_evidence_key_is_treated_as_empty(self) -> None:
        raw = {k: v for k, v in RAW_CANDIDATE.items() if k != "evidence"}
        [item] = parse_judgment_payload({"candidates": [raw]})
        assert item.has_evidence is False


class TestMalformedPayloadsFailLoudly:
    def test_missing_candidates_key_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="candidates"):
            parse_judgment_payload({})

    def test_candidates_that_is_not_a_list_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="candidates"):
            parse_judgment_payload({"candidates": {"a": 1}})

    def test_unknown_judgment_type_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="judgment_type"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "judgment_type": "guess"}]})

    def test_unknown_criterion_source_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="criterion_source"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "criterion_source": "vibes"}]})

    def test_out_of_range_impact_score_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="impact_score"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "impact_score": 3}]})

    def test_non_numeric_impact_score_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="impact_score"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "impact_score": "높음"}]})

    def test_evidence_missing_an_anchor_raises(self) -> None:
        raw = {**RAW_CANDIDATE, "evidence": [{"source_uri": "x", "quote": "y"}]}
        with pytest.raises(MalformedJudgmentPayloadError, match="evidence"):
            parse_judgment_payload({"candidates": [raw]})

    def test_unparseable_deadline_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="deadline"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "deadline": "다음 달"}]})

    def test_invalid_case_id_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="case_id"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "case_id": "../other"}]})

    def test_candidate_that_is_not_an_object_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError):
            parse_judgment_payload({"candidates": ["문자열"]})

    def test_empty_claim_raises(self) -> None:
        # 도메인 불변식 위반이 경계에서 매퍼 오류로 번역된다.
        with pytest.raises(MalformedJudgmentPayloadError, match="claim"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "claim": "  "}]})

    def test_evidence_that_is_not_a_list_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="evidence"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "evidence": {"a": 1}}]})

    def test_evidence_item_that_is_not_an_object_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="evidence"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "evidence": ["근거"]}]})

    def test_boolean_impact_score_raises(self) -> None:
        # bool은 int의 하위형이라 float()로 조용히 0.0/1.0이 된다.
        with pytest.raises(MalformedJudgmentPayloadError, match="impact_score"):
            parse_judgment_payload({"candidates": [{**RAW_CANDIDATE, "impact_score": True}]})

    def test_missing_impact_score_raises(self) -> None:
        raw = {k: v for k, v in RAW_CANDIDATE.items() if k != "impact_score"}
        with pytest.raises(MalformedJudgmentPayloadError, match="impact_score"):
            parse_judgment_payload({"candidates": [raw]})


class TestParsingFromToolMessageContent:
    def test_parses_the_json_string_the_task_tool_returns(self) -> None:
        content = json.dumps({"candidates": [RAW_CANDIDATE]}, ensure_ascii=False)
        [item] = parse_judgment_response(content)
        assert item.claim == "영업시간 게시 의무 대상이다"

    def test_invalid_json_raises_rather_than_returning_nothing(self) -> None:
        # 조용히 빈 결과를 내면 "판정 후보가 없다"로 오인된다.
        with pytest.raises(MalformedJudgmentPayloadError, match="JSON"):
            parse_judgment_response("판정을 못 했습니다")

    def test_accepts_an_already_parsed_mapping(self) -> None:
        [item] = parse_judgment_response({"candidates": [RAW_CANDIDATE]})
        assert item.impact_score == 0.7

    def test_valid_json_that_is_not_an_object_raises(self) -> None:
        with pytest.raises(MalformedJudgmentPayloadError, match="객체가 아닙니다"):
            parse_judgment_response("[1, 2, 3]")
