"""구조 라벨 furniture 필터 단위 테스트 — L1a agnostic 입증 (PLAN_32A P1).

핵심: 동일 필터 정책이 형태가 다른 문서(텍스트중심·표중심·이미지중심)에서 furniture를 제거하되
콘텐츠는 모두 보존함을 입증한다(형태별 분기 0 = agnostic). 합성 fixture라 docker/ML 의존 0.
"""

from __future__ import annotations

from src.domain.services.ingest_filter import (
    FURNITURE_LABELS,
    is_furniture,
    partition_furniture,
)

# --- 합성 다형태 fixture (MinerU content_list 스키마 모사) ---------------------------------

# 형태 ①: 텍스트 중심(법령류) — 제목·본문 + page_number/header/footer 부속물.
_TEXT_HEAVY = [
    {"type": "header", "text": "산업안전보건법 시행규칙", "page_idx": 0},
    {"type": "title", "text": "제1장 총칙", "text_level": 1, "page_idx": 0},
    {"type": "text", "text": "이 규칙은 산업안전보건법을 시행하기 위하여...", "page_idx": 0},
    {"type": "page_number", "text": "- 1 -", "page_idx": 0},
    {"type": "footer", "text": "법제처", "page_idx": 0},
    {"type": "text", "text": "제2조(정의) 이 규칙에서 사용하는 용어의 뜻은...", "page_idx": 1},
    {"type": "page_number", "text": "- 2 -", "page_idx": 1},
]

# 형태 ②: 표 중심(서식/별표) — 표·캡션 + discarded/page_number 부속물.
_TABLE_HEAVY = [
    {"type": "title", "text": "[별표 1] 유해인자 목록", "text_level": 1, "page_idx": 0},
    {"type": "table", "table_body": "<table>...</table>", "table_caption": ["표1"], "page_idx": 0},
    {"type": "discarded", "text": "(노이즈 워터마크)", "page_idx": 0},
    {"type": "table", "table_body": "<table>...</table>", "page_idx": 1},
    {"type": "page_number", "text": "3", "page_idx": 1},
    {"type": "page_footnote", "text": "출처: 고용노동부", "page_idx": 1},
]

# 형태 ③: 이미지 중심(스캔/도해) — 이미지·차트·수식 + header_image/aside_text 부속물.
_IMAGE_HEAVY = [
    {"type": "header_image", "img_path": "logo.png", "page_idx": 0},
    {"type": "image", "img_path": "fig1.jpg", "img_caption": ["그림1"], "page_idx": 0},
    {"type": "chart", "img_path": "chart1.jpg", "page_idx": 1},
    {"type": "equation", "text": "$E=mc^2$", "page_idx": 1},
    {"type": "aside_text", "text": "여백 메모", "page_idx": 1},
    {"type": "image", "img_path": "fig2.jpg", "page_idx": 2},
]

_ALL_FORMS = {
    "text_heavy": _TEXT_HEAVY,
    "table_heavy": _TABLE_HEAVY,
    "image_heavy": _IMAGE_HEAVY,
}

_CONTENT_LABELS = {
    "text",
    "title",
    "table",
    "image",
    "chart",
    "equation",
    "list",
    "code",
    "caption",
}


def _labels(blocks):
    return [b.get("type") for b in blocks]


# --- agnostic 핵심: 모든 형태에서 동일 정책이 furniture만 제거 ----------------------------


def test_furniture_dropped_in_every_form():
    """3개 형태 각각에서 furniture 라벨 블록이 전부 dropped로 분리된다(분기 없이 동일 정책)."""
    for name, blocks in _ALL_FORMS.items():
        part = partition_furniture(blocks)
        assert all(lbl not in FURNITURE_LABELS for lbl in _labels(part.kept)), name
        assert all(lbl in FURNITURE_LABELS for lbl in _labels(part.dropped)), name


def test_content_preserved_in_every_form():
    """콘텐츠 블록(text/title/table/image/chart/equation 등)은 형태 불문 전부 보존(항목수 불변)."""
    for name, blocks in _ALL_FORMS.items():
        expected = [b for b in blocks if b.get("type") not in FURNITURE_LABELS]
        part = partition_furniture(blocks)
        assert list(part.kept) == expected, name
        # 보존된 라벨은 모두 콘텐츠 계열(부속물 누출 0).
        assert all(lbl in _CONTENT_LABELS for lbl in _labels(part.kept)), name


def test_order_preserved():
    """kept는 원래 등장 순서를 유지한다(청킹 맥락 보존)."""
    part = partition_furniture(_TEXT_HEAVY)
    texts = [b["text"] for b in part.kept if "text" in b]
    assert texts == [
        "제1장 총칙",
        "이 규칙은 산업안전보건법을 시행하기 위하여...",
        "제2조(정의) 이 규칙에서 사용하는 용어의 뜻은...",
    ]


def test_dropped_label_counts_accurate():
    """dropped_label_counts가 라벨별 제거 개수를 정확히 집계한다(noise 추적·은닉 금지)."""
    part = partition_furniture(_TEXT_HEAVY)
    assert part.dropped_label_counts == {"header": 1, "page_number": 2, "footer": 1}


# --- 경계/안전 ----------------------------------------------------------------------------


def test_empty_list():
    part = partition_furniture([])
    assert part.kept == () and part.dropped == () and part.dropped_label_counts == {}


def test_all_furniture():
    blocks = [{"type": "page_number", "text": "1"}, {"type": "header", "text": "h"}]
    part = partition_furniture(blocks)
    assert part.kept == ()
    assert len(part.dropped) == 2


def test_unknown_or_missing_label_kept():
    """미지/무라벨 블록은 보존한다(fail-open recall — 신호손실 방지)."""
    blocks = [
        {"type": "some_future_label", "text": "x"},  # 미지 라벨
        {"text": "no type key"},  # 무라벨
        {"type": "text", "text": "ok"},
    ]
    part = partition_furniture(blocks)
    assert list(part.kept) == blocks
    assert part.dropped == ()


def test_is_furniture_label_only():
    """is_furniture는 구조 라벨만 본다 — 텍스트 내용에 'page'가 있어도 콘텐츠면 보존."""
    assert is_furniture({"type": "page_number", "text": "1"}) is True
    assert is_furniture({"type": "text", "text": "page 1 설명"}) is False
    assert is_furniture({"text": "no type"}) is False


def test_custom_furniture_labels_override():
    """furniture_labels 주입으로 정책 교체 가능(미래 vocab 확장 — 코드 분기 아님)."""
    blocks = [{"type": "weird_furniture"}, {"type": "text", "text": "x"}]
    part = partition_furniture(blocks, furniture_labels=frozenset({"weird_furniture"}))
    assert _labels(part.dropped) == ["weird_furniture"]
    assert _labels(part.kept) == ["text"]
