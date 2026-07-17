"""KMA weather mapper contract.

PLAN: PLAN_02 Phase 4
GREEN: 기상청 단기예보 카테고리 item 목록 → WeatherData(기온·강수확률·하늘상태).
"""

from src.infrastructure.drivers.weather import map_weather_items


def test_weather_response_maps_to_weather_data():
    items = [
        {
            "baseDate": "20260619",
            "baseTime": "0500",
            "category": "TMP",
            "fcstValue": "24",
            "nx": "60",
            "ny": "127",
        },
        {"category": "POP", "fcstValue": "30"},
        {"category": "SKY", "fcstValue": "3"},
    ]
    w = map_weather_items(items)
    assert w.base_date == "20260619"
    assert w.base_time == "0500"
    assert w.nx == 60
    assert w.ny == 127
    assert w.temperature_c == 24.0
    assert w.precipitation_prob_pct == 30
    assert w.sky == "구름많음"  # SKY 코드 3


def test_weather_missing_categories_and_empty_items():
    w = map_weather_items([{"baseDate": "20260619", "baseTime": "0500", "nx": "60", "ny": "127"}])
    assert w.temperature_c is None
    assert w.precipitation_prob_pct is None
    assert w.sky is None

    empty = map_weather_items([])
    assert empty.base_date == ""
    assert empty.nx == 0
