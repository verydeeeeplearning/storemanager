"""감사 R1 회귀: provider 재시도 + 폴백 회복탄력성.

- transient 실패는 재시도 후 성공하면 정상 반환.
- 재시도 소진 시 fallback provider로 전환.
- 결정적 예외(ValueError)는 재시도하지 않고 즉시 전파(버그 은폐 금지).
- 반환 타입((text, usage) 튜플)은 그대로 보존(투명 래퍼).
"""

import pytest
from src.infrastructure.model.resilient_provider import make_resilient_provider


def _no_sleep(_seconds: float) -> None:
    return None


def test_retries_then_succeeds():
    calls = {"n": 0}

    def flaky(_payload):
        calls["n"] += 1
        if calls["n"] < 3:
            raise TimeoutError("일시적")
        return (
            "ok",
            {
                "input_tokens": 1,
                "output_tokens": 1,
                "model_name": "m",
                "latency_ms": 1,
                "estimated_cost_krw": 1,
                "usage_provenance": "measured",
                "usage_estimator_version": "provider-reported",
            },
        )

    provider = make_resilient_provider(flaky, max_retries=3, sleeper=_no_sleep)
    text, usage = provider({"prompt": "x"})
    assert text == "ok"
    assert calls["n"] == 3  # 2회 실패 후 3번째 성공


def test_falls_back_when_primary_exhausted():
    def always_timeout(_payload):
        raise ConnectionError("primary down")

    def fallback(_payload):
        return "fallback-out"

    provider = make_resilient_provider(
        always_timeout, fallback=fallback, max_retries=1, sleeper=_no_sleep
    )
    assert provider({"prompt": "x"}) == "fallback-out"


def test_deterministic_error_not_retried():
    calls = {"n": 0}

    def boom(_payload):
        calls["n"] += 1
        raise ValueError("결정적 버그")

    provider = make_resilient_provider(boom, max_retries=3, sleeper=_no_sleep)
    with pytest.raises(ValueError):
        provider({"prompt": "x"})
    assert calls["n"] == 1  # 결정적 예외는 재시도하지 않음(은폐 금지)


def test_raises_last_exc_when_no_fallback():
    def always_timeout(_payload):
        raise TimeoutError("down")

    provider = make_resilient_provider(always_timeout, max_retries=2, sleeper=_no_sleep)
    with pytest.raises(TimeoutError):
        provider({"prompt": "x"})
