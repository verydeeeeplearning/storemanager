"""판정 후보 JSON 스키마 — 도메인에서 파생한다.

설계서 4장: 이 스키마가 ReviewGate의 절반을 LLM 없이 해결한다.
`evidence`의 앵커 3종이 필수이므로, 비면 근거 축이 자동 기각된다.

스키마를 손으로 적으면 도메인이 바뀔 때 조용히 어긋난다. 판정 종류를 하나 추가하고
스키마를 안 고치면 모델은 그 종류를 낼 수 없고, 아무도 모른다. 그래서 드리프트가
생길 수 있는 부분 — enum 멤버, 필수 필드, 점수 범위 — 은 전부 도메인에서 뽑는다.
"""

from __future__ import annotations

from dataclasses import MISSING, fields
from typing import Any

from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import MAX_IMPACT, MIN_IMPACT, JudgmentCandidate
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType


def _required_field_names(entity: type) -> tuple[str, ...]:
    """기본값이 없는 필드 = 필수 필드."""
    return tuple(
        f.name for f in fields(entity) if f.default is MISSING and f.default_factory is MISSING
    )


EVIDENCE_ANCHOR_FIELDS: tuple[str, ...] = _required_field_names(Evidence)
"""출처 앵커 3종. Evidence 엔티티의 필수 필드에서 파생된다(설계서 12장)."""

CANDIDATE_REQUIRED_FIELDS: tuple[str, ...] = _required_field_names(JudgmentCandidate)

_ANCHOR_DESCRIPTIONS = {
    "source_uri": "근거가 나온 곳. 법령/공고 URL 또는 내부 저장소 URI.",
    "anchor": "출처 안에서의 위치. 조·항 번호 또는 공고 항목번호.",
    "quote": "원문 발췌. 요약하지 말고 그대로 옮긴다.",
}


def build_judgment_schema() -> dict[str, Any]:
    """Analyst의 `response_format`에 붙일 JSON 스키마."""
    evidence_properties = {
        name: {
            "type": "string",
            "description": _ANCHOR_DESCRIPTIONS.get(name, name),
        }
        for name in EVIDENCE_ANCHOR_FIELDS
    }

    candidate_properties: dict[str, Any] = {
        "judgment_type": {
            "type": "string",
            "enum": [t.value for t in JudgmentType],
            "description": "판정 종류.",
        },
        "criterion_source": {
            "type": "string",
            "enum": [s.value for s in CriterionSource],
            "description": (
                "이 판정이 딛고 선 기준의 출처. "
                "법정·계약 > 사용자 명시 > 업종 벤치마크 > 사용자 추론 순으로 강하다."
            ),
        },
        "claim": {
            "type": "string",
            "description": "주장 한 문장. 근거 발췌와 대조되므로 원문에서 따라올 수 있는 내용만.",
        },
        "evidence": {
            "type": "array",
            "description": (
                "근거 목록. 앵커 3종이 모두 있어야 한다. "
                "근거를 못 찾았으면 지어내지 말고 빈 배열로 둔다."
            ),
            "items": {
                "type": "object",
                "properties": evidence_properties,
                "required": list(EVIDENCE_ANCHOR_FIELDS),
                "additionalProperties": False,
            },
        },
        "impact_score": {
            "type": "number",
            "minimum": MIN_IMPACT,
            "maximum": MAX_IMPACT,
            "description": f"{MIN_IMPACT}~{MAX_IMPACT}. 후보끼리 비교되므로 척도를 지킨다.",
        },
        "deadline": {
            "type": ["string", "null"],
            "description": "마감일이 있으면 YYYY-MM-DD. 없으면 null.",
        },
        "proposed_action": {
            "type": ["string", "null"],
            "description": "사장님이 취할 행동 제안. 없으면 null.",
        },
        "case_id": {
            "type": ["string", "null"],
            "description": "기존 케이스에 이어지는 사안이면 그 ID. 새 사안이면 null.",
        },
    }

    return {
        "type": "object",
        "properties": {
            "candidates": {
                "type": "array",
                "description": "판정 후보 목록. 없으면 빈 배열.",
                "items": {
                    "type": "object",
                    "properties": candidate_properties,
                    "required": list(CANDIDATE_REQUIRED_FIELDS),
                    "additionalProperties": False,
                },
            }
        },
        "required": ["candidates"],
        "additionalProperties": False,
    }


JUDGMENT_SCHEMA: dict[str, Any] = build_judgment_schema()


def build_search_result_schema() -> dict[str, Any]:
    """Searcher의 `response_format`. 확인됨/미확인 + 근거 목록(앵커 3종).

    evidence 앵커는 판정 스키마와 같은 출처에서 파생한다 — 검색이 낸 근거도
    Analyst가 낸 근거와 같은 자격(앵커 3종)을 갖춰야 검토를 통과한다.
    """
    evidence_properties = {
        name: {"type": "string", "description": _ANCHOR_DESCRIPTIONS.get(name, name)}
        for name in EVIDENCE_ANCHOR_FIELDS
    }
    return {
        "type": "object",
        "properties": {
            "status": {
                "type": "string",
                "enum": ["confirmed", "unconfirmed"],
                "description": (
                    "confirmed: 신뢰할 만한 출처(1·2차)로 뒷받침됨. "
                    "unconfirmed: 근거 부족·상한 도달·약한 출처뿐. "
                    "억지로 confirmed로 올리지 않는다."
                ),
            },
            "evidence": {
                "type": "array",
                "description": "근거 목록. 앵커 3종이 모두 있어야 한다. 없으면 빈 배열.",
                "items": {
                    "type": "object",
                    "properties": evidence_properties,
                    "required": list(EVIDENCE_ANCHOR_FIELDS),
                    "additionalProperties": False,
                },
            },
        },
        "required": ["status", "evidence"],
        "additionalProperties": False,
    }


SEARCH_RESULT_SCHEMA: dict[str, Any] = build_search_result_schema()
