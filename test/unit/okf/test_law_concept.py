"""LawText → OKF concept 매퍼 단위 (PLAN_32B US-002).

결정론 concept_id(멱등)·title 포맷·law_ref 거버넌스 값을 고정. 순수.
"""

from __future__ import annotations

from src.domain.value_objects.driver_data import LawText
from src.infrastructure.okf.law_concept import law_text_to_concept

_URL = "https://www.law.go.kr/DRF/lawService.do?...ID=001766"


def _lt(no: str, title: str, body: str, key: str = "") -> LawText:
    return LawText(
        law_id="001766", article_no=no, title=title, body=body, source_url=_URL, article_key=key
    )


def test_concept_id_deterministic():
    c1 = law_text_to_concept(_lt("50", "근로시간", "본문"), law_name="근로기준법")
    c2 = law_text_to_concept(_lt("50", "근로시간", "다른본문"), law_name="근로기준법")
    assert c1["concept_id"] == c2["concept_id"] == "law:001766:50"  # 멱등 키(키 없으면 번호)


def test_concept_id_uses_article_key_to_avoid_collision():
    """조문번호가 같아도(가지조문) 조문키가 다르면 cid가 분리 — 데이터 유실 방지."""
    a = law_text_to_concept(_lt("50", "근로시간", "본문", key="0050000"), law_name="근로기준법")
    b = law_text_to_concept(_lt("50", "근로시간의2", "본문", key="0050001"), law_name="근로기준법")
    assert a["concept_id"] == "law:001766:0050000"
    assert b["concept_id"] == "law:001766:0050001"
    assert a["concept_id"] != b["concept_id"]  # 충돌 0
    assert a["title"] == "근로기준법 제50조(근로시간)"  # 표시 번호는 조문번호 유지


def test_title_format_with_article_title():
    c = law_text_to_concept(_lt("50", "근로시간", "본문"), law_name="근로기준법")
    assert c["title"] == "근로기준법 제50조(근로시간)"


def test_title_without_article_title():
    c = law_text_to_concept(_lt("1", "", "본문"), law_name="근로기준법")
    assert c["title"] == "근로기준법 제1조"


def test_law_ref_governance_values():
    c = law_text_to_concept(_lt("2", "정의", "본문"), law_name="근로기준법")
    assert c["source_type"] == "law_ref"  # 근거(계산 아님, §10.3)
    assert c["trust_level"] == "official"
    assert c["review_status"] == "approved"  # 공식 출처 기본 reviewed
    assert c["sensitivity"] == "public"  # 공개 법령
    assert c["injection_policy"] == "sanitize"
    assert c["citation_ref"] == _URL
    assert c["body"] == "본문"


def test_unreviewed_corpus_defaults_to_quarantine():
    # 9B sec-okf-corpus: 사람 미검증 corpus는 review_required/quarantine — 검색 게이트가 제외.
    c = law_text_to_concept(_lt("2", "정의", "본문"), law_name="근로기준법", reviewed=False)
    assert c["review_status"] == "review_required"
    assert c["injection_policy"] == "quarantine"
