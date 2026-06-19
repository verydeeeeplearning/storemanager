"""egress allowlist 강제 — provider_allowlist 외 목적지 DENY → DriverError.

PLAN: PLAN_02 Phase 1 · PLAN_31 T6-F5
정책 레이어에서 코드로 강제(HTTP_PROXY 환경변수 의존 금지). 예: MON-03 allowlist는
bizinfo.go.kr·k-startup.or.kr만 — 그 외 host는 거부.
"""
import pytest
from src.domain.errors import DriverError
from src.domain.services.driver_policy import assert_egress_allowed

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
