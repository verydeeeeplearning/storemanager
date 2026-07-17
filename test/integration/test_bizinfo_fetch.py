"""Bizinfo fetch integration contract.

PLAN: PLAN_02 Phase 3 · PLAN_04 MON-03
GREEN: BizinfoDriver가 BaseDriver+HttpxTransport로 crtfcKey(credential_ref) 호출·JSON·
페이지네이션·일 한도를 처리한다. httpx.MockTransport로 네트워크/라이브 키 없이 검증.
"""

import httpx
import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
from src.infrastructure.drivers.bizinfo import BizinfoDriver

from test.builders import make_policy

pytestmark = [pytest.mark.integration]

# egress fail-closed(F-I): bizinfo allowlist policy 필수.
_POLICY = make_policy(provider_allowlist=("www.bizinfo.go.kr",))


def _item(pid: str, name: str) -> dict:
    return {
        "pblancId": pid,
        "pblancNm": name,
        "polyBizSecd": "금융",
        "jrsdInsttNm": "중기부",
        "reqstBeginEndDe": "20260101 ~ 20260131",
        "pblancUrl": f"/detail/{pid}",
    }


def _handler(request: httpx.Request) -> httpx.Response:
    page = request.url.params.get("pageIndex")
    if page == "1":
        body = {"totalCount": 3, "items": [_item("P1", "사업1"), _item("P2", "사업2")]}
    else:
        body = {"totalCount": 3, "items": [_item("P3", "사업3")]}
    return httpx.Response(200, json=body)


def _driver(quota: int = 100) -> BizinfoDriver:
    client = httpx.Client(transport=httpx.MockTransport(_handler))
    base = BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    return BizinfoDriver(base=base, daily_quota=quota)


def test_bizinfo_fetch_uses_crtfc_key_pagination_and_daily_quota():
    driver = _driver()
    grants = driver.fetch_all(credential_ref="cred://bizinfo/crtfcKey", rows=2, policy=_POLICY)
    # 페이지네이션으로 전체 3건 수집.
    assert len(grants) == 3
    assert [g.external_id for g in grants] == ["P1", "P2", "P3"]
    assert all(g.tenant_id is None for g in grants)  # 전역 카탈로그
    assert grants[0].detail_url == "https://www.bizinfo.go.kr/detail/P1"
    assert driver.calls_today == 2  # 2 페이지

    # 일 한도 초과 → DriverError(운영계정 한도 보호).
    limited = _driver(quota=1)
    limited.fetch_page(credential_ref="cred://bizinfo/crtfcKey", page=1, rows=2, policy=_POLICY)
    with pytest.raises(DriverError):
        limited.fetch_page(credential_ref="cred://bizinfo/crtfcKey", page=2, rows=2, policy=_POLICY)


def test_bizinfo_fetch_rejects_raw_crtfc_key():
    # crtfcKey를 raw secret으로 넣으면 BaseDriver가 거부(credential_ref 불변식).
    driver = _driver()
    with pytest.raises(DriverError):  # allowlist 통과 후 raw crtfcKey 거부 경로 실검증
        driver.fetch_page(credential_ref="RAW-SECRET-KEY", page=1, rows=2, policy=_POLICY)
