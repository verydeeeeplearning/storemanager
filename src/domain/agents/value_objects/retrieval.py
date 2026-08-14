"""조회 결과 4종.

설계서 6장 / 12장. 이 계약이 Searcher 촉발 조건이자 비용 통제선이다.

`absent`와 `unknown`을 가른 것이 핵심이다. 구분이 없으면 조회가 빌 때마다
Searcher가 돌아 비용이 터진다. 반대로 문서 검색 결과를 `absent`로 단정하면
"없다"고 잘못 판정한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.errors import IncoherentRetrievalResultError


class RetrievalStatus(StrEnum):
    """조회 결과의 네 가지 상태."""

    FOUND = "found"
    """찾았다. Analyst로 넘긴다."""

    ABSENT = "absent"
    """내부에 없음이 확정됐다. 전수 확인이 가능한 경로에서만 쓴다."""

    UNKNOWN = "unknown"
    """못 찾았지만 없다고 단정할 수 없다. 문서 검색의 기본값."""

    STALE = "stale"
    """있지만 신선도 임계를 넘겼다."""

    @property
    def triggers_search(self) -> bool:
        """외부 탐색(Searcher)을 촉발하는가."""
        return self in _SEARCH_TRIGGERING


_SEARCH_TRIGGERING = frozenset({RetrievalStatus.UNKNOWN, RetrievalStatus.STALE})

_MUST_HAVE_ITEMS = frozenset({RetrievalStatus.FOUND, RetrievalStatus.STALE})
_MUST_BE_EMPTY = frozenset({RetrievalStatus.ABSENT, RetrievalStatus.UNKNOWN})


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    """조회 한 건의 결과."""

    status: RetrievalStatus
    items: tuple[Evidence, ...] = field(default=())

    def __post_init__(self) -> None:
        if self.status in _MUST_HAVE_ITEMS and not self.items:
            msg = f"{self.status}는 근거를 동반해야 합니다. 비었다면 absent 또는 unknown입니다."
            raise IncoherentRetrievalResultError(msg)
        if self.status in _MUST_BE_EMPTY and self.items:
            msg = f"{self.status}는 근거를 가질 수 없습니다. 찾았다면 found 또는 stale입니다."
            raise IncoherentRetrievalResultError(msg)

    @property
    def triggers_search(self) -> bool:
        return self.status.triggers_search

    # --- 생성자 -----------------------------------------------------------
    @classmethod
    def found(cls, items: tuple[Evidence, ...]) -> RetrievalResult:
        return cls(status=RetrievalStatus.FOUND, items=items)

    @classmethod
    def stale(cls, items: tuple[Evidence, ...]) -> RetrievalResult:
        return cls(status=RetrievalStatus.STALE, items=items)

    @classmethod
    def absent(cls) -> RetrievalResult:
        return cls(status=RetrievalStatus.ABSENT)

    @classmethod
    def unknown(cls) -> RetrievalResult:
        return cls(status=RetrievalStatus.UNKNOWN)
