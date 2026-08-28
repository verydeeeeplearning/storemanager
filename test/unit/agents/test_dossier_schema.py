"""조사 초안 스키마가 **도메인에서 파생**되는지 (PLAN_60 P1.3).

`schemas.py`(판정 후보)와 같은 규칙이다. 여기서 더 지키는 것 하나: 모델이 채우는 필드와
**권위가 채우는 필드**의 분류가 엔티티를 빠짐없이 덮는가.
"""

from __future__ import annotations

import pytest
from src.domain.entities.grant_dossier import DossierArtifact
from src.domain.errors import InvalidValue
from src.infrastructure.agents.dossier_schema import (
    AUTHORITY_OWNED,
    DOSSIER_DRAFT_SCHEMA,
    DOSSIER_REQUIRED_FIELDS,
    EVIDENCE_PREFIXES,
    MODEL_AUTHORED,
)


def test_the_classification_covers_the_entity_exactly() -> None:
    """🔒 두 목록의 합집합이 엔티티의 필수 필드와 **정확히 같다**.

    필드를 하나 더하면 여기가 빨개지고, 그때 *"모델이 채우나 권위가 채우나"* 를 강제로
    정하게 된다. 이 단언이 없으면 새 필드는 **어느 목록에도 없이** 조용히 지나간다
    (`[[sync-list-cannot-count-itself]]`).
    """
    assert set(MODEL_AUTHORED) | set(AUTHORITY_OWNED) == set(DOSSIER_REQUIRED_FIELDS)
    assert not set(MODEL_AUTHORED) & set(AUTHORITY_OWNED), "한 필드가 두 목록에 있다"


def test_authority_fields_never_reach_the_model() -> None:
    """스키마가 권위 필드를 **묻지 않는다**.

    `policy_snapshot_ref`·`content_ref` 를 모델에게 맡기면 감사 근거가 모델 산출물이 된다.
    `content_ref` 는 애초에 저장 **후에야** 정해진다.
    """
    asked = set(DOSSIER_DRAFT_SCHEMA["properties"])
    assert asked == set(MODEL_AUTHORED)
    assert not asked & set(AUTHORITY_OWNED)
    assert DOSSIER_DRAFT_SCHEMA["additionalProperties"] is False, (
        "추가 필드를 허용하면 모델이 권위 필드를 자기 이름으로 실어 보낼 수 있다"
    )


def test_evidence_and_citations_cannot_be_empty_but_conflicts_can() -> None:
    """근거 없는 초안은 초안이 아니다 — 충돌 없음은 정상이다."""
    props = DOSSIER_DRAFT_SCHEMA["properties"]
    assert props["field_evidence_map"]["minItems"] == 1
    assert props["citations"]["minItems"] == 1
    assert "minItems" not in props["unresolved_conflicts"]


@pytest.mark.parametrize("prefix", EVIDENCE_PREFIXES)
def test_the_declared_prefixes_are_what_the_entity_actually_accepts(prefix: str) -> None:
    """🔒 **행동으로** 대조한다 — 엔티티는 접두사 목록을 읽을 수 있게 노출하지 않는다.

    문자열을 손으로 맞춰 두면 엔티티가 바뀔 때 조용히 갈라진다. 실제로 만들어 본다.
    """
    DossierArtifact(
        version=1,
        content_ref="artifact:dossier:case-1",
        schema_version="schema:mon03-dossier-draft.v1",
        field_evidence_map=(("사업자등록번호", f"{prefix}abc"),),
        citations=("https://www.bizinfo.go.kr/notice/1",),
        unresolved_conflicts=(),
        policy_snapshot_ref="policy-snapshot:hash-1",
    )


def test_an_unlisted_prefix_is_rejected_by_the_entity() -> None:
    """음성 대조 — 위 테스트가 *무엇이든* 통과시키는 것이 아님을 보인다."""
    with pytest.raises(InvalidValue):
        DossierArtifact(
            version=1,
            content_ref="artifact:dossier:case-1",
            schema_version="schema:mon03-dossier-draft.v1",
            field_evidence_map=(("사업자등록번호", "guess:abc"),),
            citations=("https://www.bizinfo.go.kr/notice/1",),
            unresolved_conflicts=(),
            policy_snapshot_ref="policy-snapshot:hash-1",
        )


def test_the_schema_is_a_stable_object() -> None:
    """모듈 상수와 빌더 결과가 같다 — 호출마다 다른 스키마가 나가지 않는다."""
    from src.infrastructure.agents.dossier_schema import build_dossier_draft_schema

    assert build_dossier_draft_schema() == DOSSIER_DRAFT_SCHEMA
    assert build_dossier_draft_schema() is not DOSSIER_DRAFT_SCHEMA, (
        "빌더가 공유 객체를 돌려준다 — 호출자가 고치면 다음 job 의 스키마가 바뀐다"
    )
