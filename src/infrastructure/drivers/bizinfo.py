"""기업마당 지원사업 어댑터 매퍼 — bizinfoApi.do 응답 → GrantCatalog (PLAN_02 Phase 3).

raw 응답을 정규화한다(raw/normalized 분리, 매퍼 격리로 외부 스키마 변동 흡수). 전역 카탈로그라
tenant_id=None. 신청기간(`reqstBeginEndDe`="시작 ~ 종료")은 시작/종료로 분리한다.
exact facet 키(분야)는 integration(test_bizinfo_fetch, 플래그)에서 라이브 확정한다.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.errors import DriverError
from src.domain.interfaces.ports import PolicySnapshot
from src.domain.value_objects.driver_data import GrantCatalog
from src.infrastructure.drivers.base import BaseDriver, DriverRequest

_BASE = "https://www.bizinfo.go.kr"
_HOST = "www.bizinfo.go.kr"
_PATH = "/uss/rss/bizinfoApi.do"
BIZINFO_API_URL = f"{_BASE}{_PATH}"
_DEFAULT_DAILY_QUOTA = 100_000  # data.go.kr 운영계정 일 한도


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
        field=str(
            raw.get("polyBizSecd")
            or raw.get("pldirSportRealmLclasCodeNm")  # 실 API 분야 대분류(라이브 확정 2026-06-25)
            or ""
        ),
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


def _normalize_page(body: Mapping[str, Any]) -> tuple[list[GrantCatalog], int]:
    """bizinfoApi.do JSON 페이지 → (GrantCatalog 목록, 전체 건수). 봉투 키는 유연 처리."""
    items = body.get("items") or body.get("jsonArray") or []
    catalogs = [map_bizinfo_item(it) for it in items]
    total = body.get("totalCount")
    if total is None and items:
        total = items[0].get("totCnt")
    return catalogs, int(total or len(catalogs))


@dataclass
class BizinfoDriver:
    """기업마당 지원사업 수집 — BaseDriver로 조립(회복탄력성·캐시·관측 상속).

    crtfcKey는 credential_ref로만 전달(raw secret 거부). 페이지네이션으로 전체 수집하되
    일 한도(daily_quota)를 초과하면 DriverError로 차단(운영계정 한도 보호).
    """

    base: BaseDriver
    daily_quota: int = _DEFAULT_DAILY_QUOTA
    calls_today: int = 0

    def fetch_page(
        self,
        *,
        credential_ref: str,
        page: int,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> tuple[list[GrantCatalog], int]:
        if self.calls_today >= self.daily_quota:
            raise DriverError(f"bizinfo 일 한도 초과 (quota={self.daily_quota})")
        self.calls_today += 1
        request = DriverRequest(
            target_host=_HOST,
            path=_PATH,
            params={"dataType": "json", "pageUnit": str(rows), "pageIndex": str(page)},
            arguments={"crtfc_key": credential_ref},  # credential_ref만(raw secret 거부)
        )
        result = self.base.call(
            request,
            cache_key=f"bizinfo:p{page}:r{rows}",
            idempotency_key=f"bizinfo:p{page}:r{rows}",
            normalizer=_normalize_page,
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )
        items, total = result.normalized
        return items, total

    def fetch_all(
        self,
        *,
        credential_ref: str,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
        max_pages: int = 100,
    ) -> list[GrantCatalog]:
        """한도 내에서 페이지를 순회해 전체 카탈로그를 모은다(전역, tenant_id=None)."""
        collected: list[GrantCatalog] = []
        for page in range(1, max_pages + 1):
            items, total = self.fetch_page(
                credential_ref=credential_ref, page=page, rows=rows, policy=policy
            )
            collected.extend(items)
            if not items or len(collected) >= total:
                break
        return collected
