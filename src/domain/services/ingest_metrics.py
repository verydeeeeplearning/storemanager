"""인입 품질 지표 — 결정론 측정 (PLAN_32A P0 측정도구·L5.1).

agnostic 검증의 토대는 "측정이 변경보다 먼저"다(C5). 이 지표들은 content_list의 **구조 라벨에서
결정론적으로 파생**된다 — 주관 판단·LLM·문서유형 추론 0이라 형태 중립이고 회귀 게이트로 쓸 수 있다.

  · noise_ratio (L5.1): furniture 라벨 블록 / 전체 블록. 낮을수록 좋음. 필터 후 0이 목표.
  · modal_searchable_rate: 모달(표·이미지·차트·수식) 중 검색가능(텍스트/캡션 보유) 비율. ↑좋음.
  · content_block_count: furniture 제외 색인 대상 블록 수.

FURNITURE_LABELS는 ingest_filter 단일 소스에서 가져온다(중복 정의 0). 도메인 순수: 외부 의존 0.
"""

from __future__ import annotations

from collections.abc import Sequence

from src.domain.entities.ingest_artifacts import ContentBlock
from src.domain.services.ingest_filter import is_furniture

# 검색가능 여부를 따질 모달 라벨(시각 자산 — 자체 텍스트가 없으면 vision 캡션 필요).
_MODAL_LABELS = frozenset({"table", "image", "chart", "equation", "interline_equation"})
# 모달 블록이 자체적으로 검색가능(텍스트화)임을 나타내는 키 — 캡션/본문/추출 텍스트.
_SEARCHABLE_KEYS = ("text", "table_body", "img_caption", "table_caption", "caption")


def noise_ratio(content_list: Sequence[ContentBlock]) -> float:
    """furniture 라벨 블록 비율 [0,1] — L5.1 결정론 정의. 빈 입력은 0.0(안전)."""
    total = len(content_list)
    if total == 0:
        return 0.0
    furniture = sum(1 for b in content_list if is_furniture(b))
    return furniture / total


def content_block_count(content_list: Sequence[ContentBlock]) -> int:
    """furniture를 제외한 색인 대상(콘텐츠) 블록 수."""
    return sum(1 for b in content_list if not is_furniture(b))


def _modal_searchable(block: ContentBlock) -> bool:
    """모달 블록이 검색가능한가 — 캡션/본문/추출 텍스트 중 비어있지 않은 값 보유."""
    for key in _SEARCHABLE_KEYS:
        val = block.get(key)
        if isinstance(val, str) and val.strip():
            return True
        if isinstance(val, (list, tuple)) and any(str(x).strip() for x in val):
            return True
    return False


def modal_searchable_rate(content_list: Sequence[ContentBlock]) -> float:
    """모달(표·이미지·차트·수식) 중 검색가능 비율 [0,1]. 모달 없으면 1.0(해당 없음)."""
    modals = [b for b in content_list if b.get("type") in _MODAL_LABELS]
    if not modals:
        return 1.0
    return sum(1 for b in modals if _modal_searchable(b)) / len(modals)
