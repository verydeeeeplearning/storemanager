"""구조 라벨 furniture 필터 — L1a (PLAN_32A §2·L1a, agnostic 핵심).

문제: RAGAnything/MinerU 인입에서 page_number·header·footer 등 **편집 부속물**이 멀티모달로
과처리돼 검색 노이즈가 된다(실 법령 PDF: 25/29 노이즈). 해법은 문서 *종류*를 추론하지 않고,
파서가 부여한 **구조 라벨**에만 반응해 page-furniture를 제거하는 것이다.

agnostic 불변(C1): 결정은 오직 block의 구조 라벨(`type`)이다 — 문서 유형 추론·콘텐츠 텍스트
휴리스틱·doc-type 분기 0. 미지/무라벨 블록은 **보존(fail-open recall)**한다(신호손실 < 노이즈,
PLAN_32A L1a "보존 우선"). running-header 빈도 휴리스틱(L1b)은 본 모듈 범위 밖(격리·기본 OFF).

FURNITURE_LABELS 출처: MinerU `enum_class`(BlockType·ContentTypeV2)의 page-furniture vocabulary
실측 grounding(추측 0). 도메인 순수: 외부 의존 0.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from src.domain.entities.ingest_artifacts import ContentBlock, FurniturePartition

# MinerU page-furniture 구조 라벨(BlockType + ContentTypeV2 표기 동시 수용).
# 페이지 머리말/꼬리말/쪽번호/여백주석 등 콘텐츠가 아닌 편집 부속물만 — 보수적(보존 우선).
# 주의: footnote/index/ref_text는 본문일 수 있어 **포함하지 않는다**(over-filter 방지).
FURNITURE_LABELS = frozenset(
    {
        # BlockType (MinerU content_list 기본 표기)
        "discarded",
        "header",
        "footer",
        "page_number",
        "aside_text",
        "page_footnote",
        "header_image",
        "footer_image",
        # ContentTypeV2 표기(출력 모드에 따라 등장)
        "page_header",
        "page_footer",
        "page_aside_text",
    }
)


def is_furniture(
    block: ContentBlock, *, furniture_labels: frozenset[str] = FURNITURE_LABELS
) -> bool:
    """블록이 page-furniture인가 — 구조 라벨(`type`)만 본다. 무라벨/미지 라벨 → False(보존)."""
    label = block.get("type")
    return isinstance(label, str) and label in furniture_labels


def partition_furniture(
    content_list: Sequence[ContentBlock],
    *,
    furniture_labels: frozenset[str] = FURNITURE_LABELS,
) -> FurniturePartition:
    """content_list를 색인 대상(kept)과 furniture(dropped)로 분할(순서 보존).

    구조 라벨만으로 결정한다(agnostic). 콘텐츠 라벨·미지 라벨·무라벨은 보존한다.
    """
    kept: list[ContentBlock] = []
    dropped: list[ContentBlock] = []
    counts: Counter[str] = Counter()
    for block in content_list:
        if is_furniture(block, furniture_labels=furniture_labels):
            dropped.append(block)
            counts[str(block.get("type"))] += 1
        else:
            kept.append(block)
    return FurniturePartition(
        kept=tuple(kept),
        dropped=tuple(dropped),
        dropped_label_counts=dict(counts),
    )
