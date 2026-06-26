"""법제처 응답 매퍼 단위 — lawService.do JSON → LawText[] (PLAN_32B).

법령 봉투/조문단위(단건·리스트·#text 혼재)를 방어적으로 정규화함을 고정. 순수(네트워크 0).
"""

from __future__ import annotations

from src.infrastructure.drivers.law import (
    _normalize_law,
    _normalize_search,
    map_law_article,
)

_LAW_JSON = {
    "법령": {
        "기본정보": {"법령ID": "001234", "법령명_한글": "근로기준법", "공포일자": "20210105"},
        "조문": {
            "조문단위": [
                {
                    "조문번호": "1",
                    "조문키": "0001000",
                    "조문제목": "목적",
                    "조문내용": "제1조(목적) 헌법에 따라...",
                },
                {
                    "조문번호": "2",
                    "조문키": "0002000",
                    "조문제목": "정의",
                    "조문내용": "제2조(정의) ① 이 법에서...",
                },
            ]
        },
    }
}


def test_normalize_extracts_articles():
    arts = _normalize_law(_LAW_JSON)
    assert [a.article_no for a in arts] == ["1", "2"]
    assert arts[0].title == "목적"
    assert arts[0].law_id == "001234"
    assert arts[0].promulgation_date == "20210105"
    assert arts[0].article_key == "0001000"  # 조문키(cid 충돌 방지)
    assert "헌법에 따라" in arts[0].body
    assert arts[0].source_url.startswith("https://www.law.go.kr/DRF/lawService.do")


def test_single_article_dict_coerced_to_list():
    """조문단위가 단건(dict)이어도 리스트로 처리."""
    body = {
        "법령": {
            "기본정보": {"법령ID": "9", "공포일자": "20200101"},
            "조문": {"조문단위": {"조문번호": "1", "조문제목": "목적", "조문내용": "본문"}},
        }
    }
    arts = _normalize_law(body)
    assert len(arts) == 1 and arts[0].article_no == "1"


def test_text_field_shapes_flattened():
    """조문내용이 {'#text':..}·list여도 평탄화."""
    art = map_law_article(
        {"조문번호": "3", "조문제목": {"#text": "휴게"}, "조문내용": ["가", "나"]},
        law_id="L",
        source_url="u",
        promulgation_date=None,
    )
    assert art is not None
    assert art.title == "휴게"
    assert art.body == "가 나"


def test_empty_article_skipped():
    assert map_law_article({}, law_id="L", source_url="u", promulgation_date=None) is None


def test_empty_envelope_returns_empty():
    assert _normalize_law({}) == []
    assert _normalize_law({"법령": {}}) == []


# --- lawSearch 정규화 (법령명 → MST) ---


def test_search_extracts_mst():
    body = {
        "LawSearch": {
            "law": [
                {"법령명한글": "근로기준법", "법령일련번호": "265959", "법령ID": "001766"},
                {"법령명한글": "근로기준법 시행령", "법령일련번호": "265960"},
            ]
        }
    }
    rows = _normalize_search(body)
    assert rows[0]["name"] == "근로기준법"
    assert rows[0]["mst"] == "265959"
    assert rows[0]["law_id"] == "001766"
    assert rows[1]["mst"] == "265960"


def test_search_single_law_dict():
    body = {"LawSearch": {"law": {"법령명한글": "최저임금법", "법령일련번호": "9"}}}
    rows = _normalize_search(body)
    assert len(rows) == 1 and rows[0]["mst"] == "9"


def test_search_empty():
    assert _normalize_search({}) == []
    assert _normalize_search({"LawSearch": {}}) == []
