"""법제처 LawDriver fetch 계약 (PLAN_32B · 데이터소스 §10.3).

LawDriver가 BaseDriver+HttpxTransport로 OC(credential_ref) 호출·조문 정규화·egress allowlist·
raw secret 거부를 처리함을 httpx.MockTransport로 검증(네트워크/라이브 키 없이).
"""

import httpx
import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
from src.infrastructure.drivers.law import LAW_HOST, LawDriver

from test.builders import make_policy

pytestmark = [pytest.mark.integration]

_LAW_BODY = {
    "법령": {
        "기본정보": {"법령ID": "001234", "법령명_한글": "근로기준법", "공포일자": "20210105"},
        "조문": {
            "조문단위": [
                {"조문번호": "1", "조문제목": "목적", "조문내용": "제1조(목적) ..."},
                {"조문번호": "2", "조문제목": "정의", "조문내용": "제2조(정의) ..."},
            ]
        },
    }
}


def _handler(request: httpx.Request) -> httpx.Response:
    assert request.url.params.get("target") == "law"
    assert request.url.params.get("ID") == "001234"
    return httpx.Response(200, json=_LAW_BODY)


def _driver() -> LawDriver:
    client = httpx.Client(transport=httpx.MockTransport(_handler))
    base = BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    return LawDriver(base=base)


def test_fetch_law_normalizes_articles_with_allowlisted_egress():
    driver = _driver()
    policy = make_policy(provider_allowlist=(LAW_HOST,))  # egress 허용
    arts = driver.fetch_law(credential_ref="cred://law/oc", law_id="001234", policy=policy)
    assert [a.article_no for a in arts] == ["1", "2"]
    assert arts[0].title == "목적"
    assert arts[0].law_id == "001234"


def test_fetch_law_egress_denied_when_host_not_allowlisted():
    driver = _driver()
    policy = make_policy()  # 기본 allowlist=anthropic(law 호스트 없음)
    with pytest.raises(DriverError):
        driver.fetch_law(credential_ref="cred://law/oc", law_id="001234", policy=policy)


def test_fetch_law_rejects_raw_oc_secret():
    driver = _driver()
    with pytest.raises(DriverError):
        driver.fetch_law(credential_ref="RAW-OC-VALUE", law_id="001234")


def test_fetch_law_requires_identifier():
    driver = _driver()
    with pytest.raises(ValueError):
        driver.fetch_law(credential_ref="cred://law/oc")


def _search_handler(request: httpx.Request) -> httpx.Response:
    assert request.url.params.get("query") == "근로기준법"
    body = {"LawSearch": {"law": [{"법령명한글": "근로기준법", "법령일련번호": "265959"}]}}
    return httpx.Response(200, json=body)


def test_search_returns_mst():
    client = httpx.Client(transport=httpx.MockTransport(_search_handler))
    base = BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    driver = LawDriver(base=base)
    rows = driver.search(
        law_name="근로기준법",
        credential_ref="cred://law/oc",
        policy=make_policy(provider_allowlist=(LAW_HOST,)),
    )
    assert rows[0]["mst"] == "265959"


def test_build_law_driver_uses_credential_injecting_transport():
    from src.infrastructure.composition import build_law_driver
    from src.infrastructure.drivers.credential_transport import CredentialInjectingTransport

    driver = build_law_driver()
    # OC키는 transport(composition)에서 주입 — 드라이버는 credential_ref만 본다.
    assert isinstance(driver.base.transport, CredentialInjectingTransport)
