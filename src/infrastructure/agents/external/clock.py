"""시스템 시계 어댑터.

`datetime.now()` 호출은 이 파일에만 있다. 나머지는 전부 `ClockPort`를 받는다.
"""

from __future__ import annotations

from datetime import UTC, datetime


class SystemClock:
    """실제 시각. 항상 timezone-aware(UTC)를 돌려준다."""

    def now(self) -> datetime:
        return datetime.now(UTC)
