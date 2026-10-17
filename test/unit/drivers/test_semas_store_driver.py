"""소진공 상가(상권)정보 드라이버 계약 (연동 백로그 L6 / F042).

필드 이름은 삭제된 옛 매퍼(`drivers/region.py`, PLAN_70 B7h)와 제3자 클라이언트 코드에서
가져왔다. 공식 명세(활용가이드 zip)는 읽지 못했으므로 모두 추정이며 라이브 시험이 확정한다.
"""

from __future__ import annotations

import httpx
import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.drivers.semas_stores import (
    SEMAS_RADIUS_PATH,
    SemasStoreDriver,
    map_store_item,
)

from test.support.data_go_kr_fakes import (
    CRED,
    POLICY,
    Recorder,
    envelope_json,
    gateway_error_xml,
    json_response,
    make_base,
    xml_response,
)

_STORE = {
    "bizesId": "MA010120220800000001",
    "bizesNm": "역삼 한식당",
    "brchNm": "본점",
    "indsLclsNm": "음식",
    "indsMclsNm": "한식",
    "indsSclsNm": "백반/한정식",
    "signguCd": "11680",
    "adongCd": "1168064000",
    "rdnmAdr": "서울특별시 강남구 테헤란로 1",
    "lon": "127.0276",
    "lat": "37.4979",
}


def _driver(handler, rec: Recorder | None = None) -> SemasStoreDriver:
    return SemasStoreDriver(base=make_base(handler, rec or Recorder()))


def _radius(driver: SemasStoreDriver, **kw):
    args = {"cx": 127.0276, "cy": 37.4979, "radius_m": 500, "page": 1, "rows": 10}
    args.update(kw)
    return driver.fetch_in_radius(credential_ref=CRED, policy=POLICY, **args)


def test_full_item_maps_with_float_coordinates() -> None:
    store = map_store_item(_STORE)
    assert store.business_id == "MA010120220800000001"
    assert store.name == "역삼 한식당"
    assert (store.industry_large, store.industry_medium, store.industry_small) == (
        "음식",
        "한식",
        "백반/한정식",
    )
    assert store.longitude == pytest.approx(127.0276)
    assert store.latitude == pytest.approx(37.4979)
    assert store.sigungu_code == "11680"
    assert store.needs_review == ()


@pytest.mark.parametrize("bad", ["", "  ", "abc", None, "0", "999"])
def test_unusable_coordinates_become_none_and_flag_review(bad: object) -> None:
    store = map_store_item({**_STORE, "lon": bad, "lat": bad})
    assert store.longitude is None
    assert store.latitude is None
    assert {"longitude", "latitude"} <= set(store.needs_review)
    assert store.name == "역삼 한식당"  # 행은 남는다


def test_missing_industry_and_id_are_flagged() -> None:
    store = map_store_item({"bizesNm": "이름만", "lon": "127.0", "lat": "37.5"})
    assert set(store.needs_review) == {"business_id", "industry_large"}


@pytest.mark.parametrize(
    "items",
    [
        [_STORE],  # 목록
        {"item": [_STORE]},  # item 목록
        {"item": _STORE},  # 단건은 객체로 온다
    ],
)
def test_item_container_shapes_are_all_accepted(items: object) -> None:
    driver = _driver(lambda _r: json_response(envelope_json(items, total=1)))
    page = _radius(driver)
    assert [s.name for s in page.items] == ["역삼 한식당"]
    assert page.total_count == 1


@pytest.mark.parametrize("empty", ["", None, [], {}])
def test_empty_items_are_an_empty_page(empty: object) -> None:
    driver = _driver(lambda _r: json_response(envelope_json(empty, total=0)))
    page = _radius(driver)
    assert page.items == ()
    assert page.total_count == 0


def test_no_data_result_code_is_empty_not_an_error() -> None:
    body = {"response": {"header": {"resultCode": "03", "resultMsg": "NODATA_ERROR"}}}
    page = _radius(_driver(lambda _r: json_response(body)))
    assert page.items == ()
    assert page.total_count == 0


def test_radius_request_shape_and_coordinate_rounding() -> None:
    rec = Recorder()
    driver = _driver(lambda _r: json_response(envelope_json([_STORE], total=1)), rec)
    _radius(driver, cx=127.027612345, cy=37.497912345, radius_m=300, page=2, rows=50)
    assert rec.requests[0].url.path == SEMAS_RADIUS_PATH
    # 매장 위치가 상류에 정밀하게 나가지 않도록 소수 셋째 자리(약 100m)로 줄인다.
    assert rec.params() == {
        "cx": "127.028",
        "cy": "37.498",
        "radius": "300",
        "pageNo": "2",
        "numOfRows": "50",
        "type": "json",
    }


@pytest.mark.parametrize(
    "kw",
    [
        {"radius_m": 0},
        {"radius_m": -5},
        {"cx": 200.0},
        {"cy": 95.0},
        {"page": 0},
        {"rows": 0},
    ],
)
def test_invalid_arguments_are_rejected_before_the_network(kw: dict) -> None:
    rec = Recorder()
    driver = _driver(lambda _r: json_response(envelope_json([], total=0)), rec)
    with pytest.raises(InvalidValue):
        _radius(driver, **kw)
    assert rec.calls == 0


def test_dong_request_uses_the_division_parameters() -> None:
    rec = Recorder()
    driver = _driver(lambda _r: json_response(envelope_json([_STORE], total=1)), rec)
    driver.fetch_in_dong(
        credential_ref=CRED, dong_code="1168064000", page=1, rows=10, policy=POLICY
    )
    params = rec.params()
    assert params["divId"] == "adongCd"
    assert params["key"] == "1168064000"
    assert rec.requests[0].url.path.endswith("/storeListInDong")


def test_fetch_all_in_radius_walks_pages() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["pageNo"])
        rows = [{**_STORE, "bizesId": f"S{page}-{i}"} for i in range(2 if page < 3 else 1)]
        return json_response(envelope_json(rows, total=5, page=page, rows=2))

    rec = Recorder()
    driver = _driver(handler, rec)
    result = driver.fetch_all_in_radius(
        credential_ref=CRED, cx=127.0, cy=37.5, radius_m=500, rows=2, policy=POLICY
    )
    assert len(result.items) == 5
    assert rec.calls == 3


def test_service_key_errors_use_the_shared_classification() -> None:
    from src.domain.errors.open_data import OpenDataBlockedError

    driver = _driver(
        lambda _r: xml_response(gateway_error_xml("30", "SERVICE_KEY_IS_NOT_REGISTERED_ERROR"))
    )
    with pytest.raises(OpenDataBlockedError):
        _radius(driver)
