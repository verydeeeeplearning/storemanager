"""기상청 단기예보 어댑터 매퍼 — KMA 15084084 → WeatherData (PLAN_02 Phase 4).

getVilageFcst 응답의 카테고리 item 목록(TMP/POP/SKY …)을 단일 WeatherData로 정규화한다.
한 fcstTime 기준 카테고리별 첫 값을 취한다. 누락/파싱 실패는 None(graph 비중단).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from src.domain.value_objects.driver_data import WeatherData

# SKY 코드 → 한글 (KMA 코드값 정의).
_SKY = {"1": "맑음", "3": "구름많음", "4": "흐림"}


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first(items: Sequence[Mapping[str, Any]], category: str) -> Any:
    for it in items:
        if it.get("category") == category:
            return it.get("fcstValue")
    return None


def map_weather_items(items: Sequence[Mapping[str, Any]]) -> WeatherData:
    """KMA 카테고리 item 목록 → WeatherData(기온·강수확률·하늘상태)."""
    head: Mapping[str, Any] = items[0] if items else {}
    sky_code = _first(items, "SKY")
    return WeatherData(
        base_date=str(head.get("baseDate", "")),
        base_time=str(head.get("baseTime", "")),
        nx=_to_int(head.get("nx")) or 0,
        ny=_to_int(head.get("ny")) or 0,
        temperature_c=_to_float(_first(items, "TMP")),
        precipitation_prob_pct=_to_int(_first(items, "POP")),
        sky=_SKY.get(str(sky_code)) if sky_code is not None else None,
    )
