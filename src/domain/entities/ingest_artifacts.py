"""인입 파싱 산출물 DTO — 구조 라벨 필터 결과 (PLAN_32A L1a).

parse 산출 content_list(블록 dict 리스트)를 furniture/content로 분할한 결과를 담는다.
도메인 순수: 외부 의존 0. 블록은 파서 형식(plain dict)을 그대로 운반하는 경계 DTO다
(프레임워크 객체가 아니라 데이터). 필터 정책은 ingest_filter, 지표는 ingest_metrics.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

# content_list의 단일 블록 — 파서가 만든 구조 라벨 dict(type·text·page_idx 등).
ContentBlock = dict[str, Any]


@dataclass(frozen=True)
class FurniturePartition:
    """furniture 필터 결과 — 검색 색인 대상(kept)과 제거된 편집 부속물(dropped) 분리.

    kept: 색인할 콘텐츠 블록(순서 보존). dropped: 제거된 furniture 블록.
    dropped_label_counts: 제거된 라벨별 개수(관측·noise 추적용, 은닉 금지).
    """

    kept: tuple[ContentBlock, ...]
    dropped: tuple[ContentBlock, ...]
    dropped_label_counts: Mapping[str, int] = field(default_factory=dict)
