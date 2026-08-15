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
BIZINFO_HOST = "www.bizinfo.go.kr"
"""egress allowlist에 넣을 호스트. `LAW_HOST`와 같은 결로 **공개**한다 —
조립 쪽이 정책을 만들려면 호스트를 알아야 하는데, private이면 조립이 문자열을 다시
적게 되고 그 순간 드라이버와 정책이 갈라진다."""
_PATH = "/uss/rss/bizinfoApi.do"
BIZINFO_API_URL = f"{_BASE}{_PATH}"
_DEFAULT_DAILY_QUOTA = 100_000  # data.go.kr 운영계정 일 한도

# data.go.kr 라우트(중기부 1421000) — 동일 공고 데이터, registDe 증분·searchLclasId 분야 필터.
_DATAGOKR_HOST = "apis.data.go.kr"
_DATAGOKR_PATH = "/1421000/bizinfo/pblancBsnsService"
DATAGOKR_BIZINFO_URL = f"https://{_DATAGOKR_HOST}{_DATAGOKR_PATH}"
_DATAGOKR_DAILY_QUOTA = 10_000  # data.go.kr 개발계정 일 한도


def _split_period(value: str | None) -> tuple[str | None, str | None]:
    """`"2026-08-01 ~ 2026-08-28"` → ("2026-08-01","2026-08-28"). 없으면 (None, None).

    ⚠️ 값은 **그대로 통과**시킨다(정규화하지 않는다). 상류 실 데이터는 하이픈 형식이며
    (실측 2026-08-16), 예전 docstring은 `20260101` 형식만 예시로 들어 파싱하는 쪽이
    그 가정을 그대로 믿었다 — `bizinfo_source._DEADLINE_FORMATS` 참조.
    """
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
            target_host=BIZINFO_HOST,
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


def _normalize_datagokr_page(body: Mapping[str, Any]) -> tuple[list[GrantCatalog], int]:
    """data.go.kr pblancBsnsService JSON(response.body.items.item) → (GrantCatalog, 전체건수)."""
    resp = body.get("response") if isinstance(body.get("response"), Mapping) else body
    inner = resp.get("body", {}) if isinstance(resp, Mapping) else {}
    items = inner.get("items", {}) if isinstance(inner, Mapping) else {}
    item = items.get("item") if isinstance(items, Mapping) else items
    if isinstance(item, Mapping):  # 단건이면 dict
        item = [item]
    catalogs = [map_bizinfo_item(it, source_url=DATAGOKR_BIZINFO_URL) for it in (item or [])]
    total = inner.get("totalCount") if isinstance(inner, Mapping) else None
    return catalogs, int(total or len(catalogs))


@dataclass
class BizinfoDataGoKrDriver:
    """기업마당 공고 data.go.kr 라우트(중기부 1421000) — 동일 데이터, 증분/분야 필터 (E3).

    BizinfoDriver(직접 API)와 같은 GrantCatalog를 내되 registDe(등록일) 증분·searchLclasId(분야)
    필터를 지원해 2차/증분 수집에 적합. serviceKey는 credential_ref(`cred://…`)로만(raw 거부).
    """

    base: BaseDriver
    daily_quota: int = _DATAGOKR_DAILY_QUOTA
    calls_today: int = 0

    def fetch_page(
        self,
        *,
        credential_ref: str,
        page: int = 1,
        rows: int = 100,
        search_lclas_id: str | None = None,
        regist_de: str | None = None,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> tuple[list[GrantCatalog], int]:
        """공고 1페이지 수집. regist_de(YYYYMMDD) 지정 시 그 등록일자만(증분)."""
        if self.calls_today >= self.daily_quota:
            raise DriverError(f"data.go.kr bizinfo 일 한도 초과 (quota={self.daily_quota})")
        self.calls_today += 1
        params: dict[str, str] = {
            "dataType": "json",
            "pageNo": str(page),
            "numOfRows": str(rows),
        }
        if search_lclas_id:
            params["searchLclasId"] = search_lclas_id
        if regist_de:
            params["registDe"] = regist_de
        key = f"datagokr:bizinfo:p{page}:r{rows}:{search_lclas_id or ''}:{regist_de or ''}"
        request = DriverRequest(
            target_host=_DATAGOKR_HOST,
            path=_DATAGOKR_PATH,
            params=params,
            arguments={"serviceKey": credential_ref},  # credential_ref만(raw 거부)
        )
        result = self.base.call(
            request,
            cache_key=key,
            idempotency_key=key,
            normalizer=_normalize_datagokr_page,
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
        search_lclas_id: str | None = None,
        regist_de: str | None = None,
        policy: PolicySnapshot | None = None,
        max_pages: int = 100,
    ) -> list[GrantCatalog]:
        """한도 내 페이지 순회 수집(전역). regist_de로 증분 수집 가능."""
        collected: list[GrantCatalog] = []
        for page in range(1, max_pages + 1):
            items, total = self.fetch_page(
                credential_ref=credential_ref,
                page=page,
                rows=rows,
                search_lclas_id=search_lclas_id,
                regist_de=regist_de,
                policy=policy,
            )
            collected.extend(items)
            if not items or len(collected) >= total:
                break
        return collected
