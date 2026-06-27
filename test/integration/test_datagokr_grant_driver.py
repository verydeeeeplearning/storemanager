"""기업마당 공고 data.go.kr 라우트 드라이버 (E3 · 증분/분야 수집).

httpx.MockTransport로 pblancBsnsService 호출·envelope(response.body.items.item) 정규화·registDe
증분 필터·serviceKey credential 강제를 검증 + LIVE 스모크(실 data.go.kr, 아니면 skip).
"""

import os

import httpx
import pytest
from src.domain.errors import DriverError
from src.infrastructure.drivers.base import BaseDriver, HttpxTransport
from src.infrastructure.drivers.bizinfo import BizinfoDataGoKrDriver, _normalize_datagokr_page

from test.builders import make_policy

pytestmark = pytest.mark.integration

# egress fail-closed(F-I): data.go.kr 라우트는 apis.data.go.kr allowlist policy 필수.
_POLICY = make_policy(provider_allowlist=("apis.data.go.kr",))


def _item(pid: str, name: str) -> dict:
    return {
        "pblancId": pid,
        "pblancNm": name,
        "pldirSportRealmLclasCodeNm": "금융",
        "jrsdInsttNm": "중기부",
        "reqstBeginEndDe": "20260101 ~ 20260131",
        "pblancUrl": f"https://www.bizinfo.go.kr/detail/{pid}",
        "creatPnttm": "20260414",
    }


def _envelope(items: list[dict], total: int) -> dict:
    return {
        "response": {
            "header": {"resultCode": "00", "resultMsg": "NORMAL"},
            "body": {
                "items": {"item": items},
                "numOfRows": "2",
                "pageNo": "1",
                "totalCount": str(total),
            },
        }
    }


def test_normalize_datagokr_envelope():
    catalogs, total = _normalize_datagokr_page(_envelope([_item("PBLN_1", "사업1")], 5))
    assert total == 5
    assert catalogs[0].external_id == "PBLN_1"
    assert catalogs[0].title == "사업1"
    assert catalogs[0].tenant_id is None  # 전역
    assert catalogs[0].source_url.startswith("https://apis.data.go.kr/1421000/bizinfo")


def test_normalize_single_item_dict():
    catalogs, _ = _normalize_datagokr_page(_envelope(_item("PBLN_9", "단건"), 1))  # type: ignore[arg-type]
    assert len(catalogs) == 1 and catalogs[0].external_id == "PBLN_9"


def _handler(request: httpx.Request) -> httpx.Response:
    assert "/1421000/bizinfo/pblancBsnsService" in request.url.path
    assert request.url.params.get("dataType") == "json"
    if request.url.params.get("registDe") == "20260414":  # 증분 필터 전달 확인
        return httpx.Response(200, json=_envelope([_item("PBLN_INC", "증분")], 1))
    return httpx.Response(
        200, json=_envelope([_item("PBLN_1", "사업1"), _item("PBLN_2", "사업2")], 2)
    )


def _driver(quota: int = 100) -> BizinfoDataGoKrDriver:
    client = httpx.Client(transport=httpx.MockTransport(_handler))
    base = BaseDriver(transport=HttpxTransport(client=client), sleeper=lambda _s: None)
    return BizinfoDataGoKrDriver(base=base, daily_quota=quota)


def test_fetch_page_and_incremental_filter():
    driver = _driver()
    items, total = driver.fetch_page(
        credential_ref="cred://datagokr/serviceKey", rows=2, policy=_POLICY
    )
    assert [g.external_id for g in items] == ["PBLN_1", "PBLN_2"] and total == 2
    inc, _ = driver.fetch_page(
        credential_ref="cred://datagokr/serviceKey", regist_de="20260414", policy=_POLICY
    )
    assert [g.external_id for g in inc] == ["PBLN_INC"]  # 증분(registDe) 수집


def test_rejects_raw_service_key_and_quota():
    driver = _driver(quota=1)
    with pytest.raises(DriverError):  # raw secret 거부(allowlist 통과 후 raw-secret 경로 실검증)
        driver.fetch_page(credential_ref="RAW-KEY", policy=_POLICY)
    driver2 = _driver(quota=1)
    driver2.fetch_page(credential_ref="cred://datagokr/serviceKey", policy=_POLICY)
    with pytest.raises(DriverError):  # 일 한도 초과
        driver2.fetch_page(credential_ref="cred://datagokr/serviceKey", policy=_POLICY)


# --- LIVE ---

_LIVE = bool(os.environ.get("DATA_GO_KR_API_KEY"))


@pytest.mark.skipif(not _LIVE, reason="DATA_GO_KR_API_KEY 미설정 — 라이브 skip")
def test_datagokr_grant_live_fetch():
    from src.infrastructure.composition import build_datagokr_grant_driver

    driver = build_datagokr_grant_driver()
    items, total = driver.fetch_page(  # type: ignore[attr-defined]
        credential_ref="cred://datagokr/serviceKey", rows=3, policy=_POLICY
    )
    assert total > 0 and len(items) >= 1
    assert items[0].external_id.startswith("PBLN")  # 실 공고 ID
    assert items[0].title
    print(f"DATAGOKR_GRANT_LIVE_PASS total={total} top={items[0].external_id}")
