"""Driver observability contract.

PLAN: PLAN_02 Phase 1
GREEN: BaseDriver가 per_tool_timeout·attempts/retry·degraded-mode·raw/normalized ref·
trace_id/span_id를 DriverObservation으로 기록한다. HttpxTransport는 실제 httpx 경로를
httpx.MockTransport로 검증한다(네트워크 없음).
"""

import httpx
import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.base import (
    BaseDriver,
    DriverRequest,
    DriverResponse,
    HttpxTransport,
    TransportServerError,
)

from test.builders import make_policy

_REQ = DriverRequest(target_host="bizinfo.go.kr", path="/api")
# egress fail-closed(F-I): 실 driver 호출은 allowlist policy 필수.
_POLICY = make_policy(provider_allowlist=("bizinfo.go.kr", "api.odcloud.kr"))


def _no_sleep(_: float) -> None:
    return None


def test_driver_records_timeout_retry_raw_normalized_refs_and_trace_ids():
    # 성공: trace/span/raw/normalized/per_tool_timeout 기록.
    ok = BaseDriver(transport=lambda _r: DriverResponse(200, {"a": 1}), sleeper=_no_sleep)
    res = ok.call(
        _REQ,
        cache_key="k",
        idempotency_key="i",
        normalizer=lambda b: b,
        trace_id="tr1",
        span_id="sp1",
        per_tool_timeout_ms=3000,
        policy=_POLICY,
    )
    obs = res.observation
    assert (obs.trace_id, obs.span_id) == ("tr1", "sp1")
    assert obs.raw_ref == "raw:k:i"
    assert obs.normalized_ref == "norm:k"
    assert obs.per_tool_timeout_ms == 3000
    assert obs.status == "ok"
    assert obs.attempts == 1
    assert obs.degraded is False

    # degraded(stale): retry 후 캐시 fallback → degraded 기록 + attempts 누적.
    def boom(_r: DriverRequest) -> DriverResponse:
        raise TransportServerError(500)

    deg = BaseDriver(transport=boom, max_retries=1, sleeper=_no_sleep, cache={"k": {"a": 9}})
    r2 = deg.call(
        _REQ, cache_key="k", idempotency_key="i", trace_id="tr2", span_id="sp2", policy=_POLICY
    )
    assert r2.observation.status == "degraded"
    assert r2.observation.degraded is True
    assert r2.observation.attempts == 2
    assert r2.observation.backoffs_ms == (50,)


def test_httpx_transport_maps_response_and_5xx_via_mock_transport():
    # 실제 httpx 경로 — MockTransport로 네트워크 없이 검증.
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={"ok": 1}))
    )
    driver = BaseDriver(transport=HttpxTransport(client=client), sleeper=_no_sleep)
    r = driver.call(
        DriverRequest(target_host="api.odcloud.kr", path="/x"),
        cache_key="k3",
        idempotency_key="i3",
        policy=_POLICY,
    )
    assert r.success is True
    assert r.normalized == {"ok": 1}

    # 503 → TransportServerError → 재시도 소진 → DriverError(캐시 없음).
    client5 = httpx.Client(transport=httpx.MockTransport(lambda _req: httpx.Response(503)))
    d5 = BaseDriver(transport=HttpxTransport(client=client5), max_retries=1, sleeper=_no_sleep)
    with pytest.raises(DriverError):
        d5.call(
            DriverRequest(target_host="api.odcloud.kr"),
            cache_key="k5",
            idempotency_key="i5",
            policy=_POLICY,
        )
