"""SEMAS region mapper contract.

PLAN: PLAN_02 Phase 4
GREEN: 소진공 상가업소 item → RegionData(업종 대/중/소 + 경위도, 좌표 누락 시 None).
"""
from src.infrastructure.drivers.region import map_region_item


def test_region_response_maps_to_region_data():
    raw = {
        "bizesNm": "행복분식",
        "indsLclsNm": "음식",
        "indsMclsNm": "한식",
        "indsSclsNm": "분식",
        "lon": "127.0276",
        "lat": "37.4979",
        "signguCd": "11680",
    }
    r = map_region_item(raw)
    assert r.store_name == "행복분식"
    assert (r.industry_large, r.industry_medium, r.industry_small) == ("음식", "한식", "분식")
    assert r.longitude == 127.0276
    assert r.latitude == 37.4979
    assert r.region_code == "11680"


def test_region_missing_coordinates_become_none():
    r = map_region_item(
        {"bizesNm": "x", "indsLclsNm": "a", "indsMclsNm": "b", "indsSclsNm": "c"}
    )
    assert r.longitude is None
    assert r.latitude is None
    assert r.region_code is None
