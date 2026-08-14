"""변화 감지 값 객체.

설계서 Phase 8: Watcher는 목록·ID만 대조한다. 그래서 감지 단위는 전문이 아니라
식별자(+마감)뿐이다. 마감이 임박(D-3 이내)하면 즉시 승격 대상으로 표시한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

PROMOTION_WINDOW_DAYS = 3
"""마감이 이 일수 이내(또는 이미 지남)면 다음 주기를 기다리지 않고 즉시 승격한다."""


@dataclass(frozen=True, slots=True)
class WatchedItem:
    """소스가 노출하는 항목 하나 — 식별자와 마감만. 전문은 담지 않는다."""

    item_id: str
    deadline: date | None = None


@dataclass(frozen=True, slots=True)
class DetectedChange:
    """감지된 신규 항목. 감지 큐에 쌓이고, 온라인 판정이 나중에 집어간다."""

    source_id: str
    item_id: str
    deadline: date | None
    promote: bool


def should_promote(deadline: date | None, *, today: date) -> bool:
    """마감이 D-3 이내(또는 이미 지남)면 True. 마감이 없으면 False.

    지난 마감도 승격한다 — 놓친 것을 다음 주기까지 조용히 미루지 않는다.
    """
    if deadline is None:
        return False
    return (deadline - today).days <= PROMOTION_WINDOW_DAYS
