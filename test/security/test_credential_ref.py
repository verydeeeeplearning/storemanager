"""credential_ref 불변식 — raw secret 직접 유입 거부, cred:// 핸들만 허용.

PLAN: PLAN_02 Phase 1 · PLAN_31 T6-F2 (DCM-007 'credential refs, never raw secrets')
ToolCallEnvelope.arguments / driver 인자에 raw secret이 들어오면 BaseDriver/정책이 거부한다.
"""

import pytest
from src.domain.errors import DriverError
from src.domain.services.driver_policy import assert_no_raw_secret
from src.infrastructure.drivers.base import BaseDriver, DriverRequest, DriverResponse

from test.builders import make_policy

pytestmark = [pytest.mark.security]

# egress fail-closed(F-I): raw-secret 불변식을 실검증하려면 allowlist를 먼저 통과해야 한다.
_POLICY = make_policy(provider_allowlist=("bizinfo.go.kr",))


@pytest.mark.readiness
def test_credential_ref_allowed_raw_secret_denied():
    # credential_ref 핸들은 허용.
    assert_no_raw_secret({"service_key": "cred://bizinfo/serviceKey", "page": 1})
    assert_no_raw_secret({"crtfc_key": "cred://bizinfo/crtfcKey"})
    assert_no_raw_secret({"page": 1, "rows": 50})  # 민감 키 없음

    # 민감 키에 raw secret 직접 유입 → DriverError.
    with pytest.raises(DriverError):
        assert_no_raw_secret({"service_key": "AbCd1234RAWSECRETvalue=="})
    with pytest.raises(DriverError):
        assert_no_raw_secret({"authorization": "Bearer sk-live-xxxx"})


def test_base_driver_rejects_raw_secret_in_request_arguments():
    driver = BaseDriver(transport=lambda _r: DriverResponse(200, {}), sleeper=lambda _s: None)
    bad = DriverRequest(target_host="bizinfo.go.kr", arguments={"service_key": "RAW-SECRET"})
    with pytest.raises(DriverError):
        driver.call(bad, cache_key="k", idempotency_key="i", policy=_POLICY)

    # credential_ref면 통과(transport 실행).
    good = DriverRequest(
        target_host="bizinfo.go.kr", arguments={"service_key": "cred://bizinfo/serviceKey"}
    )
    res = driver.call(good, cache_key="k2", idempotency_key="i2", policy=_POLICY)
    assert res.success is True
