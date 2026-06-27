"""egress allowlist 강제 — provider_allowlist 외 목적지 DENY → DriverError.

PLAN: PLAN_02 Phase 1 · PLAN_31 T6-F5
정책 레이어에서 코드로 강제(HTTP_PROXY 환경변수 의존 금지). 예: MON-03 allowlist는
bizinfo.go.kr·k-startup.or.kr만 — 그 외 host는 거부.
"""
import pytest
from src.domain.errors import DriverError
from src.domain.services.driver_policy import assert_egress_allowed
from src.infrastructure.drivers.base import BaseDriver, DriverRequest, DriverResponse

from test.builders import make_policy

pytestmark = [pytest.mark.security]


def test_allowed_host_passes_disallowed_denied():
    policy = make_policy(provider_allowlist=("bizinfo.go.kr", "k-startup.or.kr"))
    # 허용 host는 통과.
    assert_egress_allowed("bizinfo.go.kr", policy)
    assert_egress_allowed("k-startup.or.kr", policy)
    # allowlist 외 host는 DriverError(차단).
    with pytest.raises(DriverError):
        assert_egress_allowed("evil.example.com", policy)


def test_empty_allowlist_denies_everything():
    policy = make_policy(provider_allowlist=())
    with pytest.raises(DriverError):
        assert_egress_allowed("bizinfo.go.kr", policy)


# ── F-I: BaseDriver egress fail-closed (policy 미지정 우회 차단, PLAN_38) ──

_REQ = DriverRequest(target_host="www.law.go.kr", path="/")


def test_base_driver_call_without_policy_blocks_egress_before_transport():
    """policy=None → transport 前 DriverError(빈 allowlist=전 egress 차단, fail-closed)."""
    hits = {"n": 0}

    def _spy(_req: DriverRequest) -> DriverResponse:
        hits["n"] += 1
        return DriverResponse(200, {})

    driver = BaseDriver(transport=_spy, sleeper=lambda _f: None)
    with pytest.raises(DriverError):
        driver.call(_REQ, cache_key="k", idempotency_key="i", policy=None)
    assert hits["n"] == 0  # 네트워크 미도달(egress가 먼저 차단)


def test_base_driver_call_with_allowlisted_policy_passes():
    driver = BaseDriver(
        transport=lambda _r: DriverResponse(200, {"v": 1}), sleeper=lambda _f: None
    )
    policy = make_policy(provider_allowlist=("www.law.go.kr",))
    res = driver.call(_REQ, cache_key="k", idempotency_key="i", policy=policy)
    assert res.success is True
