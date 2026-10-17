"""국토부 상업업무용 부동산 매매 실거래가 드라이버 계약 (연동 백로그 L6 / F042).

응답 태그 이름은 제3자 설명과 공개 관행에서 가져온 추정이다. 이 API 가 JSON 을 주는지도
확인하지 못해서 JSON 과 XML 두 형식을 모두 판독한다. 라이브 시험이 확정한다.
"""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.drivers.molit_trade import (
    MOLIT_TRADE_PATH,
    MolitTradeDriver,
    map_trade_item,
)

from test.support.data_go_kr_fakes import (
    CRED,
    POLICY,
    Recorder,
    envelope_json,
    json_response,
    make_base,
    xml_response,
)

_TRADE = {
    "sggCd": "11680",
    "umdNm": "역삼동",
    "jibun": "123-4",
    "landUse": "제3종일반주거지역",
    "buildingUse": "제2종근린생활",
    "buildingType": "일반",
    "buildYear": "2001",
    "dealYear": "2026",
    "dealMonth": "9",
    "dealDay": "15",
    "floor": "3",
    "plottageAr": "100.5",
    "buildingAr": "250.25",
    "dealAmount": "120,000",
    "cdealType": "",
    "cdealDay": "",
    "slerGbn": "개인",
    "buyerGbn": "법인",
}


def _xml(items: list[dict], total: int) -> str:
    rows = "".join(
        "<item>" + "".join(f"<{k}> {v} </{k}>" for k, v in item.items()) + "</item>"
        for item in items
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><response><header><resultCode>000</resultCode>'
        "<resultMsg>OK</resultMsg></header><body><items>"
        f"{rows}</items><numOfRows>10</numOfRows><pageNo>1</pageNo>"
        f"<totalCount>{total}</totalCount></body></response>"
    )


def _driver(handler, rec: Recorder | None = None) -> MolitTradeDriver:
    return MolitTradeDriver(base=make_base(handler, rec or Recorder()))


def _fetch(driver: MolitTradeDriver, **kw):
    args = {"lawd_code": "11680", "deal_ym": "202609", "page": 1, "rows": 10}
    args.update(kw)
    return driver.fetch_page(credential_ref=CRED, policy=POLICY, **args)


def test_trade_maps_amounts_dates_and_areas() -> None:
    trade = map_trade_item(_TRADE)
    assert trade.lawd_code == "11680"
    assert trade.legal_dong == "역삼동"
    assert trade.deal_date == "2026-09-15"
    assert trade.deal_amount_man_won == 120_000
    assert trade.deal_amount_krw == 1_200_000_000
    assert trade.building_area_m2 == pytest.approx(250.25)
    assert trade.land_area_m2 == pytest.approx(100.5)
    assert trade.floor == 3
    assert trade.build_year == 2001
    assert trade.canceled is False
    assert trade.needs_review == ()


def test_trade_does_not_carry_the_counterparty_categories() -> None:
    fields = set(map_trade_item(_TRADE).__dataclass_fields__)
    assert not {"seller_type", "buyer_type", "slerGbn", "buyerGbn"} & fields


def test_canceled_trades_are_kept_and_flagged() -> None:
    trade = map_trade_item({**_TRADE, "cdealType": "O", "cdealDay": "26.09.20"})
    assert trade.canceled is True


@pytest.mark.parametrize("amount", ["", " ", "n/a", None, "-"])
def test_unreadable_amount_is_none_with_review(amount: object) -> None:
    trade = map_trade_item({**_TRADE, "dealAmount": amount})
    assert trade.deal_amount_man_won is None
    assert "deal_amount_man_won" in trade.needs_review
    assert trade.legal_dong == "역삼동"


def test_impossible_date_is_none_with_review() -> None:
    trade = map_trade_item({**_TRADE, "dealMonth": "13"})
    assert trade.deal_date is None
    assert "deal_date" in trade.needs_review


def test_json_envelope_page() -> None:
    driver = _driver(lambda _r: json_response(envelope_json({"item": [_TRADE]}, total=1)))
    page = _fetch(driver)
    assert len(page.items) == 1
    assert page.total_count == 1


def test_xml_body_with_padding_whitespace_is_accepted() -> None:
    driver = _driver(lambda _r: xml_response(_xml([_TRADE, {**_TRADE, "jibun": "9"}], total=2)))
    page = _fetch(driver)
    assert [t.jibun for t in page.items] == ["123-4", "9"]
    assert page.items[0].deal_amount_man_won == 120_000  # 공백으로 둘러싸여도 읽는다


def test_xml_single_item_is_not_a_list() -> None:
    driver = _driver(lambda _r: xml_response(_xml([_TRADE], total=1)))
    assert len(_fetch(driver).items) == 1


def test_xml_empty_result() -> None:
    driver = _driver(lambda _r: xml_response(_xml([], total=0)))
    page = _fetch(driver)
    assert page.items == ()
    assert page.total_count == 0


def test_request_shape() -> None:
    rec = Recorder()
    driver = _driver(lambda _r: json_response(envelope_json([_TRADE], total=1)), rec)
    _fetch(driver, page=2, rows=30)
    assert rec.requests[0].url.path == MOLIT_TRADE_PATH
    assert rec.params() == {
        "LAWD_CD": "11680",
        "DEAL_YMD": "202609",
        "pageNo": "2",
        "numOfRows": "30",
        "_type": "json",
    }


@pytest.mark.parametrize(
    "kw",
    [
        {"lawd_code": "1168"},
        {"lawd_code": "서울"},
        {"deal_ym": "2026-09"},
        {"deal_ym": "202613"},
        {"page": 0},
        {"rows": 0},
    ],
)
def test_invalid_arguments_are_rejected_before_the_network(kw: dict) -> None:
    rec = Recorder()
    driver = _driver(lambda _r: json_response(envelope_json([], total=0)), rec)
    with pytest.raises(InvalidValue):
        _fetch(driver, **kw)
    assert rec.calls == 0


def test_fetch_all_walks_pages() -> None:
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["pageNo"])
        rows = [_TRADE, _TRADE] if page == 1 else [_TRADE]
        return json_response(envelope_json(rows, total=3, page=page, rows=2))

    rec = Recorder()
    result = _driver(handler, rec).fetch_all(
        credential_ref=CRED, lawd_code="11680", deal_ym="202609", rows=2, policy=POLICY
    )
    assert len(result.items) == 3
    assert rec.calls == 2
