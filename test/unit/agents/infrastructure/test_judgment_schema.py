"""JUDGMENT_SCHEMA — 도메인에서 파생된다.

설계서 4장: 판정 후보 스키마가 ReviewGate의 절반을 LLM 없이 해결한다.
`evidence`가 비면 근거 축이 자동 기각된다.

스키마를 손으로 적으면 도메인이 바뀔 때 조용히 어긋난다. enum 멤버와 필수 앵커는
도메인에서 뽑아낸다 — 그래야 판정 종류를 하나 추가한 날 스키마가 따라온다.
"""

import dataclasses
from typing import Any

from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType
from src.infrastructure.agents.schemas import (
    EVIDENCE_ANCHOR_FIELDS,
    JUDGMENT_SCHEMA,
    build_judgment_schema,
)


def candidate_schema() -> dict[str, Any]:
    schema: dict[str, Any] = JUDGMENT_SCHEMA["properties"]["candidates"]["items"]
    return schema


def evidence_schema() -> dict[str, Any]:
    schema: dict[str, Any] = candidate_schema()["properties"]["evidence"]["items"]
    return schema


class TestDerivedFromDomain:
    def test_judgment_type_enum_comes_from_the_domain_enum(self) -> None:
        assert set(candidate_schema()["properties"]["judgment_type"]["enum"]) == {
            t.value for t in JudgmentType
        }

    def test_criterion_source_enum_comes_from_the_domain_enum(self) -> None:
        assert set(candidate_schema()["properties"]["criterion_source"]["enum"]) == {
            s.value for s in CriterionSource
        }

    def test_evidence_required_fields_come_from_the_evidence_entity(self) -> None:
        # 출처 앵커 3종은 Evidence의 필수 필드와 같아야 한다(설계서 12장).
        entity_required = {
            f.name
            for f in dataclasses.fields(Evidence)
            if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
        }
        assert set(evidence_schema()["required"]) == entity_required
        assert set(EVIDENCE_ANCHOR_FIELDS) == entity_required

    def test_schema_is_rebuilt_deterministically(self) -> None:
        assert build_judgment_schema() == JUDGMENT_SCHEMA


class TestEvidenceAnchors:
    def test_all_three_anchors_are_required(self) -> None:
        assert set(evidence_schema()["required"]) == {"source_uri", "anchor", "quote"}

    def test_each_anchor_is_a_string(self) -> None:
        for field in ("source_uri", "anchor", "quote"):
            assert evidence_schema()["properties"][field]["type"] == "string"


class TestCandidateShape:
    def test_required_fields_match_the_design_contract(self) -> None:
        assert set(candidate_schema()["required"]) == {
            "judgment_type",
            "criterion_source",
            "claim",
            "evidence",
            "impact_score",
        }

    def test_evidence_is_required_but_may_be_an_empty_array(self) -> None:
        # 빈 배열이 표현 가능해야 ReviewGate가 no_evidence로 기각하고 원장에 남긴다.
        assert "evidence" in candidate_schema()["required"]
        assert "minItems" not in candidate_schema()["properties"]["evidence"]

    def test_impact_score_is_bounded_to_the_domain_range(self) -> None:
        impact = candidate_schema()["properties"]["impact_score"]
        assert impact["minimum"] == 0.0
        assert impact["maximum"] == 1.0

    def test_optional_fields_are_nullable(self) -> None:
        for field in ("deadline", "proposed_action", "case_id"):
            assert "null" in candidate_schema()["properties"][field]["type"]

    def test_top_level_requires_candidates(self) -> None:
        assert JUDGMENT_SCHEMA["required"] == ["candidates"]
        assert JUDGMENT_SCHEMA["properties"]["candidates"]["type"] == "array"
