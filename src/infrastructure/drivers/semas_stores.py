"""소진공 상가(상권)정보 어댑터 - storeListInRadius/InDong 응답 → CommercialStore.

연동 백로그 L6 / F042.

소상공인시장진흥공단 상가(상권)정보 OpenAPI(data.go.kr 15012005)를 `BaseDriver` 위에 올린다.
PLAN_70 B7h 에서 지운 옛 매퍼(`drivers/region.py`)의 필드 이름을 기준으로 새로 만들었다.

## 확인한 것과 추정한 것

- 확인: 데이터셋 15012005, REST, JSON+XML, 응답 항목에 상가업소번호, 상호명, 상권업종, 경도, 위도가
  있다(공식 페이지). 서비스 경로 `https://apis.data.go.kr/B553077/api/open/sdsc2`, 응답 봉투
  `header.resultCode == "00"` 이 성공, 필드 `bizesNm`, `indsLclsNm`(제3자 클라이언트 코드).
- 추정: 반경 조회의 파라미터 이름(`cx`, `cy`, `radius`), 행정동 조회의 `divId`/`key`, 업종 중분류와
  소분류, 시군구 코드, 도로명 주소 필드 이름, 서비스 키 파라미터의 대소문자. 활용가이드 zip 을 읽지
  못했다. 라이브 시험이 확정한다.

## 개인 위치 정보

반경 조회의 중심 좌표는 소비자가 매장 위치에서 가져올 수 있다. 매장 위치는 테넌트 프로필(DCM-001)이
므로 외부로 정밀하게 내보내지 않는다. 좌표를 소수 셋째 자리(약 100m)로 줄여 보낸다. 상권 분석에는
이 정밀도로 충분하고, 응답은 공공 데이터라 매장과 연결되지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import PolicySnapshot
from src.domain.interfaces.ports.open_data import CommercialStoreSourcePort
from src.domain.value_objects.open_data import CommercialStore, OpenDataPage
from src.infrastructure.drivers.data_go_kr import (
    DataGoKrDriverBase,
    clean_text,
    find_items,
    find_total,
    require_positive,
    rows_from,
    to_float,
)

SEMAS_BASE_PATH = "/B553077/api/open/sdsc2"
SEMAS_RADIUS_PATH = f"{SEMAS_BASE_PATH}/storeListInRadius"
SEMAS_DONG_PATH = f"{SEMAS_BASE_PATH}/storeListInDong"

_LON_RANGE = (124.0, 132.0)
_LAT_RANGE = (33.0, 39.0)
"""한반도와 부속 도서가 들어가는 범위. 밖의 값(0, 999 등)은 좌표 오류로 보고 읽지 않는다."""


def _coordinate(value: Any, bounds: tuple[float, float]) -> float | None:
    number = to_float(value)
    if number is None or not bounds[0] <= number <= bounds[1]:
        return None
    return number


def map_store_item(raw: Mapping[str, Any]) -> CommercialStore:
    """상가업소 1건 → CommercialStore. 좌표를 읽지 못하면 `None` 이고 확인 필요로 표시된다."""
    return CommercialStore(
        business_id=clean_text(raw.get("bizesId")),
        name=clean_text(raw.get("bizesNm")),
        industry_large=clean_text(raw.get("indsLclsNm")),
        industry_medium=clean_text(raw.get("indsMclsNm")),
        industry_small=clean_text(raw.get("indsSclsNm")),
        longitude=_coordinate(raw.get("lon"), _LON_RANGE),
        latitude=_coordinate(raw.get("lat"), _LAT_RANGE),
        sigungu_code=clean_text(raw.get("signguCd")),
        road_address=clean_text(raw.get("rdnmAdr")),
    )


def _normalizer(page: int, rows: int) -> Any:
    def normalize(body: Any) -> OpenDataPage[CommercialStore]:
        raw_rows = rows_from(find_items(body))
        items = tuple(map_store_item(r) for r in raw_rows if isinstance(r, Mapping))
        total = find_total(body)
        return OpenDataPage(
            items=items,
            total_count=len(raw_rows) if total is None else total,
            page_no=page,
            num_of_rows=rows,
            unreadable_rows=len(raw_rows) - len(items),
        )

    return normalize


def _reduce(coordinate: float, limit: float, name: str) -> str:
    if isinstance(coordinate, bool) or not -limit <= coordinate <= limit:
        raise InvalidValue(f"{name} is out of range")
    return f"{coordinate:.3f}"


@dataclass
class SemasStoreDriver(DataGoKrDriverBase, CommercialStoreSourcePort):
    """소진공 상가정보 수집. 서비스 키는 credential_ref 로만 받는다."""

    def fetch_in_radius(
        self,
        *,
        credential_ref: str,
        cx: float,
        cy: float,
        radius_m: int,
        page: int,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> OpenDataPage[CommercialStore]:
        """(cx=경도, cy=위도) 중심 반경 `radius_m` 미터 안의 상가업소."""
        require_positive("radius_m", radius_m)
        require_positive("page", page)
        require_positive("rows", rows)
        lon = _reduce(cx, 180.0, "cx")
        lat = _reduce(cy, 90.0, "cy")
        return self._fetch(
            SEMAS_RADIUS_PATH,
            {"radius": str(radius_m), "cx": lon, "cy": lat},
            cache_prefix=f"semas:radius:{lon}:{lat}:{radius_m}",
            credential_ref=credential_ref,
            page=page,
            rows=rows,
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )

    def fetch_in_dong(
        self,
        *,
        credential_ref: str,
        dong_code: str,
        page: int,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> OpenDataPage[CommercialStore]:
        """행정동 코드(`adongCd`) 안의 상가업소."""
        if not dong_code.isdigit():
            raise InvalidValue("dong_code must be digits")
        require_positive("page", page)
        require_positive("rows", rows)
        return self._fetch(
            SEMAS_DONG_PATH,
            {"divId": "adongCd", "key": dong_code},
            cache_prefix=f"semas:dong:{dong_code}",
            credential_ref=credential_ref,
            page=page,
            rows=rows,
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )

    def fetch_all_in_radius(
        self,
        *,
        credential_ref: str,
        cx: float,
        cy: float,
        radius_m: int,
        rows: int = 100,
        max_pages: int = 100,
        policy: PolicySnapshot | None = None,
    ) -> OpenDataPage[CommercialStore]:
        return self._collect_pages(
            lambda page: self.fetch_in_radius(
                credential_ref=credential_ref,
                cx=cx,
                cy=cy,
                radius_m=radius_m,
                page=page,
                rows=rows,
                policy=policy,
            ),
            rows=rows,
            max_pages=max_pages,
        )

    def _fetch(
        self,
        path: str,
        params: dict[str, str],
        *,
        cache_prefix: str,
        credential_ref: str,
        page: int,
        rows: int,
        policy: PolicySnapshot | None,
        trace_id: str,
        span_id: str,
    ) -> OpenDataPage[CommercialStore]:
        request = self._request(
            path,
            {**params, "pageNo": str(page), "numOfRows": str(rows), "type": "json"},
            credential_ref,
        )
        result = self._call(
            request,
            cache_key=f"{cache_prefix}:p{page}:r{rows}",
            normalizer=_normalizer(page, rows),
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )
        out: OpenDataPage[CommercialStore] = result.normalized
        return replace(out, degraded=result.degraded)
