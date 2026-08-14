"""시간 포트.

신선도 판정이 시스템 시계에 직접 붙으면 테스트가 시간에 의존한다.
`datetime.now()` 호출은 어댑터 한 곳에만 둔다.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class ClockPort(Protocol):
    """현재 시각 제공자."""

    def now(self) -> datetime:
        """timezone-aware 현재 시각."""
        ...
