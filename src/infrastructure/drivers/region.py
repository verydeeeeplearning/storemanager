"""소진공 상가(상권)정보 어댑터 매퍼 — SEMAS 15012005 → RegionData (PLAN_02 Phase 4).

raw item을 업종 대/중/소 + 좌표로 정규화한다. 좌표 누락/파싱 실패는 None(graph 비중단).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.domain.value_objects.driver_data import RegionData


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def map_region_item(raw: Mapping[str, Any]) -> RegionData:
    """SEMAS 상가업소 item 1건 → RegionData(업종 대/중/소 + 경위도)."""
    return RegionData(
        store_name=str(raw.get("bizesNm", "")),
        industry_large=str(raw.get("indsLclsNm", "")),
        industry_medium=str(raw.get("indsMclsNm", "")),
        industry_small=str(raw.get("indsSclsNm", "")),
        longitude=_to_float(raw.get("lon")),
        latitude=_to_float(raw.get("lat")),
        region_code=raw.get("signguCd") or raw.get("adongCd"),
    )
