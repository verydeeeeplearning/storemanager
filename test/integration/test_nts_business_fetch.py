"""국세청 사업자등록 진위/상태 fetch 계약 — [Phase2 실POS] (§9-11 · odcloud 15081808).

serviceKey(credential_ref) POST·JSON·egress allowlist(api.odcloud.kr)·raw serviceKey 거부·
일100건 상한. validate 성공응답 no-cache(PII). httpx.MockTransport. test_bizinfo_fetch.py 패턴.
"""

import httpx
import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
from src.infrastructure.drivers.nts_business import NTS_HOST, NtsBusinessDriver

from test.builders import make_policy

pytestmark = [pytest.mark.integration]

_TENANT = "11111111-1111-1111-1111-111111111111"
_POLICY = make_policy(provider_allowlist=(NTS_HOST,))  # egress fail-closed: api.odcloud.kr


def _handler(request: httpx.Request) -> httpx.Response:
    assert request.method == "POST"  # odcloud NTS는 POST+JSON
    assert request.url.host == NTS_HOST
    if request.url.path.endswith("/validate"):
        return httpx.Response(
            200,
            json={"data": [{"b_no": "1234567890", "valid": "01", "status": {"b_stt_cd": "01"}}]},
        )
    return httpx.Response(
        200, json={"data": [{"b_no": "1234567890", "b_stt": "계속사업자", "b_stt_cd": "01"}]}
    )


def _driver(quota: int = 100) -> NtsBusinessDriver:
    client = httpx.Client(transport=httpx.MockTransport(_handler))
    base = BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    return NtsBusinessDriver(base=base, daily_quota=quota)


def test_validate_posts_json_with_allowlisted_egress():
    driver = _driver()
    check = driver.validate(
        b_no="123-45-67890",
        start_dt="20200101",
        p_nm="홍길동",
        credential_ref="cred://nts/serviceKey",
        policy=_POLICY,
        tenant_id=_TENANT,
    )
    assert check.valid is True
    assert check.business_status == "active"
    assert check.b_no == "1234567890"


def test_validate_response_not_cached_pii():
    """진위 성공응답은 PII → 캐시에 잔존하지 않는다(no_cache)."""
    driver = _driver()
    driver.validate(
        b_no="1234567890",
        start_dt="20200101",
        p_nm="홍길동",
        credential_ref="cred://nts/serviceKey",
        policy=_POLICY,
    )
    assert driver.base.cache == {}  # PII 응답 미보관


def test_status_query_returns_state():
    driver = _driver()
    check = driver.status(b_no="1234567890", credential_ref="cred://nts/serviceKey", policy=_POLICY)
    assert check.business_status == "active"
    assert check.valid is None  # 상태조회는 진위 미확인


def test_egress_denied_when_host_not_allowlisted():
    driver = _driver()
    with pytest.raises(DriverError):  # 기본 allowlist=anthropic(odcloud 없음)
        driver.status(b_no="1234567890", credential_ref="cred://nts/serviceKey")


def test_rejects_raw_service_key():
    driver = _driver()
    with pytest.raises(DriverError):  # credential_ref(`cred://…`) 아니면 거부
        driver.status(b_no="1234567890", credential_ref="RAW-SERVICE-KEY", policy=_POLICY)


def test_daily_quota_enforced():
    driver = _driver(quota=1)
    driver.status(b_no="1234567890", credential_ref="cred://nts/serviceKey", policy=_POLICY)
    with pytest.raises(DriverError):  # 일 100건(여기선 1) 초과
        driver.status(b_no="1234567890", credential_ref="cred://nts/serviceKey", policy=_POLICY)
