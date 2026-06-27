"""Driver base resilience contract.

PLAN: PLAN_02 Phase 1
GREEN: BaseDriver가 timeout/5xx를 DriverError로 격리(graph 비중단)하고, 재시도(백오프) 후
stale 캐시로 degrade하며, 정상 응답은 캐시 갱신 + 정규화한다.
"""
import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.base import (
    BaseDriver,
    DriverRequest,
    DriverResponse,
    TransportServerError,
)

from test.builders import make_policy

_REQ = DriverRequest(target_host="bizinfo.go.kr", path="/api", params={"page": 1})
# egress fail-closed(F-I): 모든 실 driver 호출은 allowlist policy를 통과해야 한다.
_POLICY = make_policy(provider_allowlist=("bizinfo.go.kr",))


def _no_sleep(_: float) -> None:
    return None


def test_driver_timeout_or_5xx_returns_driver_error_without_breaking_graph():
    # (a) 항상 5xx + 캐시 없음 → 재시도 소진 후 DriverError(raw 예외가 아니라 격리된 도메인 에러).
    calls = {"n": 0}

    def boom(_req: DriverRequest) -> DriverResponse:
        calls["n"] += 1
        raise TransportServerError(503)

    driver = BaseDriver(transport=boom, max_retries=2, sleeper=_no_sleep)
    with pytest.raises(DriverError):
        driver.call(_REQ, cache_key="k", idempotency_key="i", policy=_POLICY)
    assert calls["n"] == 3  # 1 + 2회 재시도(백오프)
    assert driver.observations[-1].status == "error"
    assert driver.observations[-1].backoffs_ms == (50, 100)  # 지수 백오프

    # (b) stale 캐시가 있으면 DriverError 대신 degrade 결과 반환(graph 비중단).
    cached = BaseDriver(
        transport=boom, max_retries=1, sleeper=_no_sleep, cache={"k": {"old": 1}}
    )
    res = cached.call(
        _REQ, cache_key="k", idempotency_key="i", normalizer=lambda b: b["old"], policy=_POLICY
    )
    assert res.degraded is True
    assert res.from_cache is True
    assert res.success is False
    assert res.normalized == 1

    # (c) 정상 응답 → 캐시 갱신 + raw/normalized.
    ok = BaseDriver(transport=lambda _r: DriverResponse(200, {"v": 7}), sleeper=_no_sleep)
    good = ok.call(
        _REQ, cache_key="k2", idempotency_key="i2", normalizer=lambda b: b["v"], policy=_POLICY
    )
    assert good.success is True
    assert good.normalized == 7
    assert good.raw_ref == "raw:k2:i2"
    assert ok.cache["k2"] == {"v": 7}  # 캐시 갱신


def test_driver_retries_then_succeeds_records_attempts():
    seq = {"n": 0}

    def flaky(_req: DriverRequest) -> DriverResponse:
        seq["n"] += 1
        if seq["n"] < 2:
            raise TransportServerError(502)
        return DriverResponse(200, {"ok": True})

    driver = BaseDriver(transport=flaky, max_retries=3, sleeper=_no_sleep)
    res = driver.call(_REQ, cache_key="k", idempotency_key="i", policy=_POLICY)
    assert res.success is True
    assert res.attempts == 2  # 1 실패 + 1 성공


def test_driver_non_2xx_client_error_fails_without_cache_update():
    driver = BaseDriver(
        transport=lambda _r: DriverResponse(404, {"error": "not found"}), sleeper=_no_sleep
    )
    with pytest.raises(DriverError):
        driver.call(_REQ, cache_key="k404", idempotency_key="i404", policy=_POLICY)
    assert "k404" not in driver.cache
    assert driver.observations[-1].status == "error"


def test_driver_retries_429_then_succeeds():
    seq = {"n": 0}

    def rate_limited(_req: DriverRequest) -> DriverResponse:
        seq["n"] += 1
        if seq["n"] == 1:
            return DriverResponse(429, {"retry": True})
        return DriverResponse(200, {"ok": True})

    driver = BaseDriver(transport=rate_limited, max_retries=2, sleeper=_no_sleep)
    res = driver.call(_REQ, cache_key="k429", idempotency_key="i429", policy=_POLICY)
    assert res.success is True
    assert res.attempts == 2
