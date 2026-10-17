"""Decision 회로 차단기 - 연속 실패가 이어지면 일정 시간 Decision 호출을 건너뛴다 (P71-DMW).

Decision은 기존 경로가 뒤에 남아 있는 앞단 최적화입니다. Decisions API가 느려지거나 멈추면
요청마다 시간 제한만큼 기다린 뒤에야 기존 경로로 내려가므로, 최적화가 지연만 늘립니다. 이 차단기는
그 낭비를 연속 실패 횟수로 묶습니다.

| 상태 | 뜻 | `allow()` |
|---|---|---|
| closed | 정상. 연속 실패가 한도 미만 | 참 |
| open | 연속 실패가 한도에 닿음. 쿨다운 동안 Decision을 건너뜀 | 거짓 |
| half_open | 쿨다운이 끝나 탐침 한 건을 보낸 상태. 결과를 기다림 | 거짓 |

탐침이 성공하면 closed로, 실패하면 쿨다운을 처음부터 다시 세며 open으로 돌아갑니다. 같은 요청이
탐침 결과를 기다리는 동안 다른 요청이 몰려 나가지 않도록 half_open에서는 추가 호출을 막습니다.

이 클래스는 무엇이 실패인지 정하지 않습니다. 호출자가 provider 장애(전송 오류, 계약 위반 응답)만
`record_failure`로 알립니다. 정책, privacy, 예산 차단은 호출 전에 끝나므로 실패가 아닙니다.
시계는 주입할 수 있어 시험이 실제 시간을 기다리지 않습니다.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from typing import Literal

BreakerState = Literal["closed", "open", "half_open"]


class DecisionCircuitBreaker:
    """연속 실패 횟수 기반 차단기. 스레드에서 공유해도 안전하다."""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        cooldown_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if type(failure_threshold) is not int or failure_threshold < 1:
            raise ValueError("failure_threshold must be an integer >= 1")
        if (
            isinstance(cooldown_s, bool)
            or not isinstance(cooldown_s, int | float)
            or not math.isfinite(cooldown_s)
            or cooldown_s <= 0
        ):
            raise ValueError("cooldown_s must be a positive finite number of seconds")
        self.failure_threshold = failure_threshold
        self.cooldown_s = float(cooldown_s)
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_at: float | None = None
        self._probing = False

    @property
    def state(self) -> BreakerState:
        with self._lock:
            return self._state_locked()

    def allow(self) -> bool:
        """지금 Decision을 불러도 되는가. 쿨다운이 끝난 뒤의 첫 호출은 탐침으로 허용한다."""
        with self._lock:
            if self._opened_at is None:
                return True
            if self._probing:
                return False
            if self._clock() - self._opened_at < self.cooldown_s:
                return False
            self._probing = True
            return True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._probing = False

    def release(self) -> None:
        """탐침을 보냈지만 provider에 닿지 않았다(호출 전 차단). 다음 호출이 다시 탐침이 된다.

        결과를 알리지 않으면 half_open에서 영원히 멈추므로, 호출자는 탐침마다 성공, 실패,
        이 메서드 중 하나를 반드시 부른다.
        """
        with self._lock:
            self._probing = False

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._probing or self._failures >= self.failure_threshold:
                self._opened_at = self._clock()
                self._probing = False

    def _state_locked(self) -> BreakerState:
        if self._opened_at is None:
            return "closed"
        return "half_open" if self._probing else "open"
