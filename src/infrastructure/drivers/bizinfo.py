"""기업마당 지원사업 어댑터 매퍼 — bizinfoApi.do 응답 → GrantCatalog (PLAN_02 Phase 3).

raw 응답을 정규화한다(raw/normalized 분리, 매퍼 격리로 외부 스키마 변동 흡수). 전역 카탈로그라
tenant_id=None. 신청기간(`reqstBeginEndDe`="시작 ~ 종료")은 시작/종료로 분리한다.
exact facet 키(분야)는 integration(test_bizinfo_fetch, 플래그)에서 라이브 확정한다.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.domain.value_objects.driver_data import GrantCatalog

_BASE = "https://www.bizinfo.go.kr"
BIZINFO_API_URL = f"{_BASE}/uss/rss/bizinfoApi.do"


def _split_period(value: str | None) -> tuple[str | None, str | None]:
    """`"20260101 ~ 20260215"` → ("20260101","20260215"). 없으면 (None, None)."""
    if not value:
        return None, None
    if "~" in value:
        start, _, end = value.partition("~")
        return start.strip() or None, end.strip() or None
    return value.strip() or None, None


def _absolutize(detail: str | None) -> str | None:
    if not detail:
        return None
    return f"{_BASE}{detail}" if detail.startswith("/") else detail


def map_bizinfo_item(raw: Mapping[str, Any], *, source_url: str = BIZINFO_API_URL) -> GrantCatalog:
    """bizinfoApi.do item 1건 → GrantCatalog(전역, tenant_id=None)."""
    start, end = _split_period(raw.get("reqstBeginEndDe"))
    return GrantCatalog(
        external_id=str(raw.get("pblancId", "")),
        title=str(raw.get("pblancNm", "")),
        field=str(raw.get("polyBizSecd") or raw.get("flpthNm") or ""),
        apply_start=start,
        apply_end=end,
        supervising_inst=raw.get("jrsdInsttNm"),
        operating_inst=raw.get("excInsttNm"),
        receiving_inst=raw.get("rceptInstNm"),
        registered_at=raw.get("creatPnttm"),
        detail_url=_absolutize(raw.get("pblancUrl")),
        source_url=source_url,
        tenant_id=None,
    )
