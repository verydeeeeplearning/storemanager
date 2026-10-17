"""Decision 회로 차단기 - 연속 실패가 이어지면 일정 시간 Decision 호출을 건너뛴다 (P71-DMW).

Decision은 기존 경로가 뒤에 남아 있는 앞단 최적화입니다. 장애 중에 모든 요청이 시간 제한만큼
기다린 뒤 기존 경로로 가면, 최적화가 지연만 늘립니다. 차단기는 그 지연을 연속 실패 횟수로 묶습니다.
시계는 주입하므로 실제 시간을 기다리지 않습니다.
"""

from __future__ import annotations

import pytest
from src.infrastructure.model.decision_circuit_breaker import DecisionCircuitBreaker


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _breaker(
    clock: _Clock, *, threshold: int = 3, cooldown: float = 30.0
) -> DecisionCircuitBreaker:
    return DecisionCircuitBreaker(failure_threshold=threshold, cooldown_s=cooldown, clock=clock)


def test_a_new_breaker_lets_calls_through() -> None:
    breaker = _breaker(_Clock())

    assert breaker.allow() is True
    assert breaker.state == "closed"


def test_failures_below_the_threshold_keep_it_closed() -> None:
    breaker = _breaker(_Clock(), threshold=3)

    breaker.record_failure()
    breaker.record_failure()

    assert breaker.allow() is True
    assert breaker.state == "closed"


def test_consecutive_failures_at_the_threshold_open_it() -> None:
    breaker = _breaker(_Clock(), threshold=3)

    for _ in range(3):
        breaker.record_failure()

    assert breaker.state == "open"
    assert breaker.allow() is False


def test_a_success_resets_the_consecutive_count() -> None:
    breaker = _breaker(_Clock(), threshold=3)

    breaker.record_failure()
    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()
    breaker.record_failure()

    assert breaker.state == "closed", "연속이 아닌 실패는 차단 사유가 아니다"


def test_it_stays_open_until_the_cooldown_has_passed() -> None:
    clock = _Clock()
    breaker = _breaker(clock, threshold=1, cooldown=30.0)
    breaker.record_failure()

    clock.now += 29.9

    assert breaker.allow() is False


def test_after_the_cooldown_exactly_one_probe_is_allowed() -> None:
    clock = _Clock()
    breaker = _breaker(clock, threshold=1, cooldown=30.0)
    breaker.record_failure()
    clock.now += 30.0

    assert breaker.allow() is True, "쿨다운 뒤 첫 호출은 탐침이다"
    assert breaker.state == "half_open"
    assert breaker.allow() is False, "탐침 결과가 나오기 전에는 다른 호출을 보내지 않는다"


def test_a_successful_probe_closes_it() -> None:
    clock = _Clock()
    breaker = _breaker(clock, threshold=1, cooldown=30.0)
    breaker.record_failure()
    clock.now += 30.0
    assert breaker.allow() is True

    breaker.record_success()

    assert breaker.state == "closed"
    assert breaker.allow() is True


def test_a_failed_probe_reopens_it_with_a_fresh_cooldown() -> None:
    clock = _Clock()
    breaker = _breaker(clock, threshold=1, cooldown=30.0)
    breaker.record_failure()
    clock.now += 30.0
    assert breaker.allow() is True

    breaker.record_failure()

    assert breaker.state == "open"
    clock.now += 29.0
    assert breaker.allow() is False, "실패한 탐침 뒤에는 쿨다운을 처음부터 다시 센다"
    clock.now += 1.0
    assert breaker.allow() is True


def test_releasing_an_unresolved_probe_lets_the_next_call_probe_again() -> None:
    """탐침이 provider 에 닿기 전에 막히면 결과가 없다. 그대로 두면 half_open 에서 영원히 멈춘다."""
    clock = _Clock()
    breaker = _breaker(clock, threshold=1, cooldown=30.0)
    breaker.record_failure()
    clock.now += 30.0
    assert breaker.allow() is True

    breaker.release()

    assert breaker.state == "open"
    assert breaker.allow() is True


@pytest.mark.parametrize(
    ("threshold", "cooldown"),
    [(0, 30.0), (-1, 30.0), (3, 0.0), (3, -5.0), (3, float("nan")), (3, float("inf"))],
)
def test_invalid_settings_are_rejected_at_construction(threshold: int, cooldown: float) -> None:
    with pytest.raises(ValueError):
        DecisionCircuitBreaker(failure_threshold=threshold, cooldown_s=cooldown)
