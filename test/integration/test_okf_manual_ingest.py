"""PLAN_61 Phase 0.3 (V3) — OKF 인입이 **매뉴얼 문서**를 통과시키는가.

지금까지 검증된 것은 **법제처 조문** 경로뿐이다. 프랜차이즈 운영 매뉴얼은 다르게 생겼다 —
표가 많고, 번호 목록이 의미를 나르고, 사진이 본문이다.

🔴 **Phase 5 의 `StandardSpan{doc_id, page_idx, excerpt_hash}` 가 여기에 걸려 있다.**
`page_idx` 가 저장까지 살아남지 않으면 *"위생매뉴얼 p.12"* 라고 인용할 수 없고, 그러면
M3(문서 근거)가 성립하지 않는다.

측정 범위: 이 파일은 **DB 없이 잴 수 있는 부분**을 잰다 — 구조 라벨 필터가 매뉴얼 형식을
보존하는가, `page_idx` 가 필터를 통과하는가, 표가 쪼개지지 않는가. AGE 저장·임베딩까지의
왕복은 kp-db 가 필요하고 `kp_okf_adapter` fixture 가 미가용 시 skip 한다.
"""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.entities.ingest_artifacts import ContentBlock
from src.domain.services.ingest_filter import partition_furniture

pytestmark = pytest.mark.integration


def _manual_pages() -> list[ContentBlock]:
    """프랜차이즈 위생 매뉴얼 2쪽의 파서 출력 모사 (MinerU content_list 형식).

    실제 매뉴얼에서 흔한 것만 넣었다: 쪽번호·머리말(furniture), 제목·본문·**표**·
    **번호 목록**·사진 캡션(content).
    """
    return [
        {"type": "page_header", "text": "○○ 프랜차이즈 위생관리 매뉴얼", "page_idx": 0},
        {"type": "text", "text": "제3장 냉장·냉동 관리", "text_level": 1, "page_idx": 0},
        {
            "type": "text",
            "text": "냉장고 온도는 5℃ 이하를 유지한다. 문을 연 직후 측정한 값은 무효이며, "
            "성에가 끼었을 때는 제상 후 재측정한다.",
            "page_idx": 0,
        },
        {
            "type": "table",
            "table_body": (
                "<table><tr><td>구분</td><td>기준</td><td>주기</td></tr>"
                "<tr><td>냉장</td><td>0~5℃</td><td>1일 2회</td></tr>"
                "<tr><td>냉동</td><td>-18℃ 이하</td><td>1일 2회</td></tr></table>"
            ),
            "table_caption": ["표 3-1 냉장·냉동 온도 기준"],
            "page_idx": 0,
        },
        {"type": "page_number", "text": "- 12 -", "page_idx": 0},
        {"type": "page_header", "text": "○○ 프랜차이즈 위생관리 매뉴얼", "page_idx": 1},
        {
            "type": "text",
            "text": "1. 온도계는 중앙 선반에 둔다\n2. 측정값을 점검표에 적는다\n"
            "3. 기준을 벗어나면 점장에게 즉시 알린다",
            "page_idx": 1,
        },
        {
            "type": "image",
            "img_caption": ["사진 3-1 온도계 설치 위치"],
            "image_path": "images/thermo.jpg",
            "page_idx": 1,
        },
        {"type": "page_footer", "text": "개정 2026-03", "page_idx": 1},
    ]


def test_manual_content_survives_the_furniture_filter() -> None:
    """제목·본문·표·번호목록·사진은 남고 쪽번호·머리말·꼬리말만 빠진다."""
    partition = partition_furniture(_manual_pages())

    kept_types = [b["type"] for b in partition.kept]
    assert kept_types == ["text", "text", "table", "text", "image"], (
        f"매뉴얼 본문이 furniture 로 잘못 분류됐다: {kept_types}"
    )
    assert set(partition.dropped_label_counts) == {"page_header", "page_number", "page_footer"}


def test_page_idx_survives_the_filter() -> None:
    """🔴 모든 보존 블록이 `page_idx` 를 들고 나온다.

    Phase 5 의 `StandardSpan.page_idx` 가 여기서 온다. 하나라도 잃으면 그 항목은
    *"p.몇"* 을 말할 수 없고 M3 로 올라가지 못한다.
    """
    partition = partition_furniture(_manual_pages())
    missing = [i for i, b in enumerate(partition.kept) if "page_idx" not in b]
    assert not missing, f"page_idx 를 잃은 보존 블록: {missing}"
    assert {b["page_idx"] for b in partition.kept} == {0, 1}, "쪽 구분이 뭉개졌다"


def test_a_table_stays_in_one_block() -> None:
    """🥇 표가 행 단위로 쪼개지지 않는다.

    쪼개지면 *"냉장 0~5℃"* 라는 한 사실이 여러 chunk 로 흩어져, 인용이 절반만 가리킨다.
    """
    partition = partition_furniture(_manual_pages())
    tables = [b for b in partition.kept if b["type"] == "table"]
    assert len(tables) == 1, f"표가 {len(tables)}개로 쪼개졌다"
    body = tables[0]["table_body"]
    assert "냉장" in body and "냉동" in body and "-18℃" in body, "표 행이 유실됐다"


def test_numbered_list_stays_in_one_block() -> None:
    """번호 목록이 한 덩어리로 남는다 — 순서가 의미를 나른다."""
    partition = partition_furniture(_manual_pages())
    steps = [b for b in partition.kept if b["type"] == "text" and "온도계는" in b.get("text", "")]
    assert len(steps) == 1
    assert steps[0]["text"].count("\n") == 2, "번호 목록이 쪼개졌다"


def test_photo_caption_is_content_not_furniture() -> None:
    """사진 캡션은 본문이다 — 매뉴얼에서 사진은 기준의 일부다."""
    partition = partition_furniture(_manual_pages())
    images = [b for b in partition.kept if b["type"] == "image"]
    assert images and images[0]["img_caption"] == ["사진 3-1 온도계 설치 위치"]


_TENANT = "11111111-1111-1111-1111-111111111111"


def test_manual_document_reaches_the_graph(kp_okf_adapter: Any) -> None:
    """kp-db 왕복 — 매뉴얼 개념이 실제로 적재되고 검색된다.

    ⚠️ kp-db 미가용이면 skip 된다(`conftest._kp_available`). 그 경우 위 다섯 단언이
    이 Phase 의 측정 전부이며, 그 사실을 `§10 Notes` 에 남긴다 — **skip 을 통과로 세지 않는다.**
    """
    from test.fakes import FakeTenantScope

    scope = FakeTenantScope(_TENANT)
    partition = partition_furniture(_manual_pages())
    body = "\n".join(str(b.get("text", "")) for b in partition.kept if b.get("text"))
    assert body, "본문이 비었다"

    kp_okf_adapter.upsert(
        {
            "concept_id": "manual:hygiene:ch3",
            "title": "제3장 냉장·냉동 관리",
            "body": body,
            "source_type": "manual",
        },
        scope,
    )
    hits = kp_okf_adapter.search("냉장고 온도", None, None, scope)
    assert [h.concept_id for h in hits] == ["manual:hygiene:ch3"], (
        "적재한 매뉴얼 개념이 검색되지 않는다"
    )


def test_arbitrary_fields_are_dropped_by_the_concept_schema(kp_okf_adapter: Any) -> None:
    """🔴 **개념 스키마는 고정이다** — `page_idx`·`doc_id` 를 그냥 넣으면 조용히 버려진다.

    2026-08-31 실측. 되읽히는 필드는 다음뿐이다:
      body · cid · citation_ref · injection_policy · public_cid · review_status ·
      sensitivity · source_url · tenant · title · trust_level · ttl_days · type · workspace

    🥇 **버려지는 것이 오류가 아니라 조용한 손실**이라 특히 위험하다. `upsert` 는 성공하고
    `view` 도 성공하는데 필드만 없다 — 인용이 나중에 *"쪽을 모른다"* 로 나타난다.
    """
    from test.fakes import FakeTenantScope

    scope = FakeTenantScope(_TENANT)
    kp_okf_adapter.upsert(
        {
            "concept_id": "manual:probe:dropped",
            "title": "임의 필드 탐침",
            "body": "본문",
            "source_type": "manual",
            "page_idx": 12,
            "doc_id": "manual:hygiene",
        },
        scope,
    )
    view = kp_okf_adapter.view("manual:probe:dropped", scope)
    payload = view if isinstance(view, dict) else getattr(view, "__dict__", {})

    assert payload, "개념을 되읽지 못했다"
    assert "page_idx" not in payload and "doc_id" not in payload, (
        "임의 필드가 살아남는다 — 이 측정이 낡았다. §10 Notes 를 갱신하라."
    )
    assert "citation_ref" in payload, "인용 참조 자리가 사라졌다 — Phase 5 설계의 전제다"


def test_page_reference_survives_inside_citation_ref(kp_okf_adapter: Any) -> None:
    """🥇 **쪽 번호는 `citation_ref` 에 실어 나른다** — Phase 5 의 `StandardSpan` 설계.

    `citation_ref` 는 불투명 문자열이다(법령 경로는 `source_url` 을 넣는다 —
    `law_concept.py:42`). 매뉴얼은 `doc_id#p{page_idx}` 를 넣으면 쪽까지 인용할 수 있다.
    개념 스키마를 넓히지 않고 되므로 **인입 파이프라인을 안 건드린다.**
    """
    from test.fakes import FakeTenantScope

    scope = FakeTenantScope(_TENANT)
    block = next(b for b in partition_furniture(_manual_pages()).kept if b["type"] == "table")
    citation = f"manual:hygiene#p{block['page_idx']}"

    kp_okf_adapter.upsert(
        {
            "concept_id": "manual:hygiene:ch3:t1",
            "title": "표 3-1 냉장·냉동 온도 기준",
            "body": block["table_body"],
            "source_type": "manual",
            "citation_ref": citation,
        },
        scope,
    )
    view = kp_okf_adapter.view("manual:hygiene:ch3:t1", scope)
    payload = view if isinstance(view, dict) else getattr(view, "__dict__", {})

    assert payload.get("citation_ref") == citation, (
        f"쪽 참조가 왕복에서 바뀌었다: {payload.get('citation_ref')!r}"
    )
    doc_id, _, page = str(payload["citation_ref"]).partition("#p")
    assert doc_id == "manual:hygiene" and page == "0", "참조를 다시 쪼갤 수 없다"
