"""frontmatter parseable + type 비어있지 않음(conformance), 미지 type/필드/broken link permissive.

PLAN: PLAN_01 Phase 7 · SPEC §6.5 · 진단 B
GREEN: validate_concept — type 누락만 거부, 그 외는 permissive 소비.
"""

from src.infrastructure.okf.validate import parse_frontmatter, validate_concept


def test_okf_validate_conformance_permissive():
    # 정상: type 존재 → ok, type/링크 추출.
    valid = "---\ntype: manual\ntitle: 환불\n---\n본문 [[other]] 참조"
    c = validate_concept(valid)
    assert c.ok is True
    assert c.type == "manual"
    assert "other" in c.links

    # type 비어있음 → conformance 위반(ok=False).
    notype = "---\ntitle: 제목만\n---\n본문"
    assert validate_concept(notype).ok is False

    # frontmatter 없음 → type 없음 → 거부.
    assert validate_concept("그냥 본문").ok is False

    # 미지 type/필드/broken link → permissive(거부 안 함).
    weird = "---\ntype: future_kind\nmystery_field: 1\n---\n[[broken_link]]"
    cw = validate_concept(weird)
    assert cw.ok is True
    assert cw.type == "future_kind"
    assert "broken_link" in cw.links  # broken link도 거부하지 않음


def test_parse_frontmatter_separates_body():
    fm, body = parse_frontmatter("---\ntype: manual\nk: v\n---\nbody line")
    assert fm == {"type": "manual", "k": "v"}
    assert body == "body line"
