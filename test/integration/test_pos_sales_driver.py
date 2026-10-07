"""POS 매출 드라이버 fetch 계약 — [Phase2 실POS] `fetch` → SalesSnapshot 계약 (§5.3 · PLAN_02).

httpx.MockTransport로 토스플레이스(GET)·CODEF(POST) 조립·정규화·egress fail-closed·raw secret
거부·일 한도를 검증 + LIVE 스모크(env 미설정 skip) + fail-closed 명세(파트너십/크레덴셜 부재 시
fake 위장 금지). test_datagokr_grant_driver.py 구조 미러.
"""

import os

import httpx
import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
from src.infrastructure.drivers.pos_sales import (
    CODEF_HOST,
    TOSSPLACE_HOST,
    CodefCardSalesDriver,
    TossPlaceSalesDriver,
)

from test.builders import make_policy

pytestmark = pytest.mark.integration

_TENANT = "11111111-1111-1111-1111-111111111111"
_TOSS_POLICY = make_policy(provider_allowlist=(TOSSPLACE_HOST,))
_CODEF_POLICY = make_policy(provider_allowlist=(CODEF_HOST,))


def _toss_handler(request: httpx.Request) -> httpx.Response:
    assert request.method == "GET"
    assert "/v1/sales" in request.url.path
    return httpx.Response(
        200,
        json={
            "salesFrom": "20260601",
            "salesTo": "20260607",
            "currency": "KRW",
            "totalAmount": 45000,
            "items": [{"menuId": "m1", "quantity": 10, "amount": 45000}],
        },
    )


def _toss_driver(quota: int = 100) -> TossPlaceSalesDriver:
    client = httpx.Client(transport=httpx.MockTransport(_toss_handler))
    base = BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    return TossPlaceSalesDriver(base=base, daily_quota=quota)


def _codef_handler(request: httpx.Request) -> httpx.Response:
    assert request.method == "POST"  # CODEF는 POST+JSON
    assert "/card/na/approval/sales" in request.url.path
    return httpx.Response(
        200, json={"data": {"resSalesStartDate": "20260601", "resTotalAmount": "1500000"}}
    )


def _codef_driver(quota: int = 100) -> CodefCardSalesDriver:
    client = httpx.Client(transport=httpx.MockTransport(_codef_handler))
    base = BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    return CodefCardSalesDriver(base=base, daily_quota=quota)


def test_tossplace_fetch_normalizes_and_scopes_tenant():
    snap = _toss_driver().fetch(
        tenant_id=_TENANT,
        period_start="20260601",
        period_end="20260607",
        credential_ref="cred://tossplace/access_token",
        policy=_TOSS_POLICY,
    )
    assert snap.source == "tossplace"
    assert snap.tenant_id == _TENANT
    assert snap.total_sales_krw == 45000
    assert snap.lines[0].menu_id == "m1"


def test_codef_fetch_post_aggregate():
    snap = _codef_driver().fetch(
        tenant_id=_TENANT,
        period_start="20260601",
        period_end="20260607",
        credential_ref="cred://codef/access_token",
        policy=_CODEF_POLICY,
    )
    assert snap.source == "codef"
    assert snap.total_sales_krw == 1_500_000
    assert snap.lines == ()


def test_egress_fail_closed_when_policy_none():
    hits = {"n": 0}

    def _spy(request: httpx.Request) -> httpx.Response:  # pragma: no cover - 미도달 검증
        hits["n"] += 1
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(_spy))
    driver = TossPlaceSalesDriver(
        base=BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    )
    with pytest.raises(DriverError):  # policy=None → transport 前 차단
        driver.fetch(
            tenant_id=_TENANT,
            period_start="20260601",
            period_end="20260607",
            credential_ref="cred://tossplace/access_token",
            policy=None,
        )
    assert hits["n"] == 0  # 네트워크 미도달


def test_rejects_raw_access_token():
    driver = _toss_driver()
    with pytest.raises(DriverError):  # credential_ref(`cred://…`) 아니면 거부
        driver.fetch(
            tenant_id=_TENANT,
            period_start="20260601",
            period_end="20260607",
            credential_ref="RAW-ACCESS-TOKEN",
            policy=_TOSS_POLICY,
        )


def test_daily_quota_enforced():
    driver = _toss_driver(quota=1)
    driver.fetch(
        tenant_id=_TENANT,
        period_start="20260601",
        period_end="20260607",
        credential_ref="cred://tossplace/access_token",
        policy=_TOSS_POLICY,
    )
    with pytest.raises(DriverError):  # 일 한도 초과
        driver.fetch(
            tenant_id=_TENANT,
            period_start="20260602",
            period_end="20260608",
            credential_ref="cred://tossplace/access_token",
            policy=_TOSS_POLICY,
        )


def test_fail_closed_transport_error_does_not_fake_snapshot():
    """파트너십/응답 부재(transport 5xx) → DriverError. 빈/가짜 SalesSnapshot 반환 금지."""

    def _err_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={})

    client = httpx.Client(transport=httpx.MockTransport(_err_handler))
    driver = TossPlaceSalesDriver(
        base=BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    )
    with pytest.raises(DriverError):  # 캐시 없음 → degrade 위장 없이 실패
        driver.fetch(
            tenant_id=_TENANT,
            period_start="20260601",
            period_end="20260607",
            credential_ref="cred://tossplace/access_token",
            policy=_TOSS_POLICY,
        )


# --- LIVE ---

_LIVE = bool(os.environ.get("TOSSPLACE_ACCESS_TOKEN") or os.environ.get("CODEF_ACCESS_TOKEN"))


@pytest.mark.skipif(
    not _LIVE, reason="TOSSPLACE_ACCESS_TOKEN/CODEF_ACCESS_TOKEN 미설정 — 라이브 skip"
)
def test_pos_sales_live_smoke():  # pragma: no cover - 라이브 전용
    from src.infrastructure.composition import build_pos_sales_driver

    driver = build_pos_sales_driver(source="tossplace")
    snap = driver.fetch(  # type: ignore[attr-defined]
        tenant_id=_TENANT,
        period_start="20260601",
        period_end="20260607",
        credential_ref="cred://tossplace/access_token",
        policy=_TOSS_POLICY,
    )
    assert snap.tenant_id == _TENANT
    print(f"POS_SALES_LIVE_PASS total={snap.total_sales_krw}")
