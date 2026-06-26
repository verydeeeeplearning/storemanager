"""LawText → OKF concept 매퍼 단위 (PLAN_32B US-002).

결정론 concept_id(멱등)·title 포맷·law_ref 거버넌스 값을 고정. 순수.
"""

from __future__ import annotations

from src.domain.value_objects.driver_data import LawText
from src.infrastructure.okf.law_concept import law_text_to_concept

_URL = "https://www.law.go.kr/DRF/lawService.do?...ID=001766"


def _lt(no: str, title: str, body: str) -> LawText:
    return LawText(law_id="001766", article_no=no, title=title, body=body, source_url=_URL)


def test_concept_id_deterministic():
    c1 = law_text_to_concept(_lt("50", "근로시간", "본문"), law_name="근로기준법")
    c2 = law_text_to_concept(_lt("50", "근로시간", "다른본문"), law_name="근로기준법")
    assert c1["concept_id"] == c2["concept_id"] == "law:001766:50"  # 멱등 키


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
    assert c["review_status"] == "approved"
    assert c["sensitivity"] == "public"  # 공개 법령
    assert c["injection_policy"] == "sanitize"
    assert c["citation_ref"] == _URL
    assert c["body"] == "본문"
