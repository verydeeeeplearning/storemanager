"""Watcher 포트.

설계서 Phase 8: Watcher는 LLM을 부르지 않고, 온라인 에이전트를 직접 호출하지 않는다.
소스에서 **목록·ID만** 읽고, 신규를 **감지 큐**에만 쓴다. 소스별 성공 시각을 남겨
"3주 멈춤"과 "공고 없음"을 구별한다.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Protocol

from src.domain.agents.value_objects.detection import DetectedChange, QueueHead, WatchedItem


class WatchSourcePort(Protocol):
    """외부 소스. 목록·ID만 노출한다 — 전문은 가져오지 않는다."""

    source_id: str

    def list_items(self) -> tuple[WatchedItem, ...]: ...


class DetectionQueuePort(Protocol):
    """감지 큐. 온라인 에이전트를 부르지 않고 여기 신규만 쌓는다."""

    def known_item_ids(self, source_id: str) -> frozenset[str]: ...

    def latest_heads(self, source_id: str) -> Mapping[str, QueueHead]:
        """항목별 가장 최근 이벤트. 감지는 이것과 소스가 준 내용 지문을 비교해 개정을 알아본다."""
        ...

    def enqueue(self, change: DetectedChange) -> None: ...


class SourceHealthPort(Protocol):
    """소스별 마지막 성공 시각. SLO 위반 판정과 '멈춤 vs 없음' 구별의 근거."""

    def record_success(self, source_id: str, at: datetime) -> None: ...

    def last_success(self, source_id: str) -> datetime | None: ...
