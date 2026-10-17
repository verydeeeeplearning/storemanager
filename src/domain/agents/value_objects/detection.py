"""변화 감지 값 객체.

설계서 Phase 8: Watcher는 목록·ID만 대조한다. 그래서 감지 단위는 전문이 아니라
식별자(+마감)뿐이다. 마감이 임박(D-3 이내)하면 즉시 승격 대상으로 표시한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

PROMOTION_WINDOW_DAYS = 3
"""마감이 이 일수 이내(또는 이미 지남)면 다음 주기를 기다리지 않고 즉시 승격한다."""


@dataclass(frozen=True, slots=True)
class WatchedItem:
    """소스가 노출하는 항목 하나 - 식별자와 마감, 내용 지문만. 전문은 담지 않는다.

    `fingerprint` 는 항목 내용의 지문이다. 소스가 지문을 주면 감시가 같은 항목의 내용이
    바뀐 것(개정)을 알아본다. 지문을 주지 않는 소스는 예전처럼 처음 본 항목만 감지한다.
    """

    item_id: str
    deadline: date | None = None
    fingerprint: str | None = None


ChangeKind = Literal["new", "revised", "baseline"]


@dataclass(frozen=True, slots=True)
class QueueHead:
    """감지 큐에서 한 항목의 가장 최근 이벤트 - 순번과 그때의 내용 지문.

    지문이 빈 문자열이면 그 이벤트를 쌓을 때 지문을 몰랐다는 뜻이다.
    """

    sequence: int
    fingerprint: str


@dataclass(frozen=True, slots=True)
class DetectedChange:
    """감지된 항목 이벤트. 감지 큐에 쌓이고, 온라인 판정이 나중에 집어간다.

    `kind` 는 처음 본 항목(`new`), 내용이 바뀐 항목(`revised`), 지문을 몰랐던 기존 항목에 지문만
    기록하는 `baseline` 이다. `baseline` 은 개정이 아니다 - 바뀌었는지 알 수 없는 기준점이다.
    `sequence` 는 같은 항목의 이벤트 순번(처음 0)이라 같은 지문으로 돌아가는 개정도
    새 이벤트가 된다.
    """

    source_id: str
    item_id: str
    deadline: date | None
    promote: bool
    kind: ChangeKind = "new"
    fingerprint: str = ""
    sequence: int = 0


def should_promote(deadline: date | None, *, today: date) -> bool:
    """마감이 D-3 이내(또는 이미 지남)면 True. 마감이 없으면 False.

    지난 마감도 승격한다 — 놓친 것을 다음 주기까지 조용히 미루지 않는다.
    """
    if deadline is None:
        return False
    return (deadline - today).days <= PROMOTION_WINDOW_DAYS
