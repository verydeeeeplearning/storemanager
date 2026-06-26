"""인입 품질 지표 단위 테스트 — 결정론·필터 후 노이즈 0 불변 (PLAN_32A P0·L5.1).

지표가 구조 라벨에서 결정론적으로 파생됨을 고정한다(같은 입력 → 같은 값). docker/ML 의존 0.
"""

from __future__ import annotations

from src.domain.services.ingest_filter import partition_furniture
from src.domain.services.ingest_metrics import (
    content_block_count,
    modal_searchable_rate,
    noise_ratio,
)

# 콘텐츠 5 + furniture 3 = 8블록(노이즈 3/8).
_MIXED = [
    {"type": "title", "text": "제목"},
    {"type": "text", "text": "본문1"},
    {"type": "page_number", "text": "1"},
    {"type": "table", "table_body": "<table>x</table>"},
    {"type": "header", "text": "머리말"},
    {"type": "image", "img_path": "a.jpg", "img_caption": ["그림"]},
    {"type": "footer", "text": "꼬리말"},
    {"type": "text", "text": "본문2"},
]


def test_noise_ratio_deterministic():
    """noise_ratio = furniture(3) / total(8) = 0.375, 호출마다 동일."""
    assert noise_ratio(_MIXED) == 0.375
    assert noise_ratio(_MIXED) == 0.375  # 결정론(부수효과 0)


def test_noise_ratio_empty_safe():
    assert noise_ratio([]) == 0.0  # ZeroDivision 없음


def test_noise_zero_after_partition():
    """필터(partition_furniture) 후 kept의 noise_ratio는 항상 0(L1a↔L5.1 정합 불변)."""
    kept = partition_furniture(_MIXED).kept
    assert noise_ratio(kept) == 0.0


def test_content_block_count():
    assert content_block_count(_MIXED) == 5  # furniture 3 제외
    assert content_block_count([]) == 0


def test_modal_searchable_rate():
    """모달 2개(table 본문有·image 캡션有) 모두 검색가능 → 1.0."""
    assert modal_searchable_rate(_MIXED) == 1.0


def test_modal_searchable_rate_partial():
    """캡션/본문 없는 모달은 비검색 → 비율 하락(vision 필요 신호)."""
    blocks = [
        {"type": "image", "img_path": "x.jpg"},  # 캡션/텍스트 없음 → 비검색
        {"type": "table", "table_body": "<table>y</table>"},  # 본문 있음 → 검색가능
    ]
    assert modal_searchable_rate(blocks) == 0.5


def test_modal_searchable_rate_no_modal():
    """모달 없으면 1.0(해당 없음 — 텍스트 문서에서 인위적 페널티 금지)."""
    assert modal_searchable_rate([{"type": "text", "text": "x"}]) == 1.0


def test_empty_caption_list_not_searchable():
    """빈 캡션 리스트는 검색가능으로 치지 않는다(은닉된 빈 모달 검출)."""
    assert modal_searchable_rate([{"type": "image", "img_caption": []}]) == 0.0
