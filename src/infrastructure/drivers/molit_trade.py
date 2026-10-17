"""국토부 상업업무용 부동산 매매 신고 어댑터 - 응답 → CommercialTrade (연동 백로그 L6 / F042).

국토교통부 상업업무용 부동산 매매 신고 자료(data.go.kr, 서비스 `RTMSDataSvcNrgTrade`)를
`BaseDriver` 위에 올린다. 지역(법정동 앞 5자리)과 계약 연월로 조회한다.

## 확인한 것과 추정한 것

- 제3자 설명으로 확인: 신청 즉시 자동 승인, 일 10,000건, 항목은 지역코드, 법정동, 지번(일부
  비공개), 용도지역, 건물주용도, 건축년도, 유형, 계약 년월일, 층, 대지면적, 건물면적, 거래금액
  (만원), 해제 여부, 거래 유형, 중개사 소재지, 매도자와 매수자 구분이다.
- 추정: 엔드포인트 경로, 요청 파라미터(`LAWD_CD`, `DEAL_YMD`, `pageNo`, `numOfRows`), JSON 지원
  여부(`_type=json`), 영문 응답 태그 이름(`sggCd`, `umdNm`, `dealYear`, `dealAmount`,
  `buildingAr` 등). 이 API 는 XML 만 줄 수 있어 JSON 과 XML 을 모두 판독한다. 라이브 시험이
  확정한다.

## 최소 수집

매도자와 매수자 구분(개인, 법인)은 상권 분석에 필요하지 않으므로 담지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import PolicySnapshot
from src.domain.interfaces.ports.open_data import CommercialTradeSourcePort
from src.domain.value_objects.open_data import CommercialTrade, OpenDataPage
from src.infrastructure.drivers.data_go_kr import (
    DataGoKrDriverBase,
    clean_text,
    find_items,
    find_total,
    require_positive,
    rows_from,
    to_float,
    to_int,
)

MOLIT_TRADE_PATH = "/1613000/RTMSDataSvcNrgTrade/getRTMSDataSvcNrgTrade"
_CANCELED = "O"


def _deal_date(raw: Mapping[str, Any]) -> str | None:
    year, month, day = (to_int(raw.get(k)) for k in ("dealYear", "dealMonth", "dealDay"))
    if year is None or month is None or day is None:
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def map_trade_item(raw: Mapping[str, Any]) -> CommercialTrade:
    """매매 신고 1건 → CommercialTrade. 읽지 못한 값은 `None` 이고 행은 남긴다."""
    return CommercialTrade(
        lawd_code=clean_text(raw.get("sggCd")),
        legal_dong=clean_text(raw.get("umdNm")),
        jibun=clean_text(raw.get("jibun")),
        land_use=clean_text(raw.get("landUse")),
        building_use=clean_text(raw.get("buildingUse")),
        building_type=clean_text(raw.get("buildingType")),
        build_year=to_int(raw.get("buildYear")),
        deal_date=_deal_date(raw),
        floor=to_int(raw.get("floor")),
        land_area_m2=to_float(raw.get("plottageAr")),
        building_area_m2=to_float(raw.get("buildingAr")),
        deal_amount_man_won=to_int(raw.get("dealAmount")),
        canceled=(clean_text(raw.get("cdealType")) or "").upper() == _CANCELED,
    )


def _normalizer(page: int, rows: int) -> Any:
    def normalize(body: Any) -> OpenDataPage[CommercialTrade]:
        raw_rows = rows_from(find_items(body))
        items = tuple(map_trade_item(r) for r in raw_rows if isinstance(r, Mapping))
        total = find_total(body)
        return OpenDataPage(
            items=items,
            total_count=len(raw_rows) if total is None else total,
            page_no=page,
            num_of_rows=rows,
            unreadable_rows=len(raw_rows) - len(items),
        )

    return normalize


def _require_lawd(code: str) -> str:
    if not re.fullmatch(r"\d{5}", code):
        raise InvalidValue("lawd_code must be 5 digits")
    return code


def _require_deal_ym(value: str) -> str:
    if not re.fullmatch(r"\d{4}(0[1-9]|1[0-2])", value):
        raise InvalidValue("deal_ym must be YYYYMM")
    return value


@dataclass
class MolitTradeDriver(DataGoKrDriverBase, CommercialTradeSourcePort):
    """상업업무용 매매 실거래 수집. 서비스 키는 credential_ref 로만 받는다."""

    def fetch_page(
        self,
        *,
        credential_ref: str,
        lawd_code: str,
        deal_ym: str,
        page: int,
        rows: int = 100,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> OpenDataPage[CommercialTrade]:
        _require_lawd(lawd_code)
        _require_deal_ym(deal_ym)
        require_positive("page", page)
        require_positive("rows", rows)
        request = self._request(
            MOLIT_TRADE_PATH,
            {
                "LAWD_CD": lawd_code,
                "DEAL_YMD": deal_ym,
                "pageNo": str(page),
                "numOfRows": str(rows),
                "_type": "json",
            },
            credential_ref,
        )
        result = self._call(
            request,
            cache_key=f"molit:trade:{lawd_code}:{deal_ym}:p{page}:r{rows}",
            normalizer=_normalizer(page, rows),
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )
        out: OpenDataPage[CommercialTrade] = result.normalized
        return replace(out, degraded=result.degraded)

    def fetch_all(
        self,
        *,
        credential_ref: str,
        lawd_code: str,
        deal_ym: str,
        rows: int = 100,
        max_pages: int = 100,
        policy: PolicySnapshot | None = None,
    ) -> OpenDataPage[CommercialTrade]:
        return self._collect_pages(
            lambda page: self.fetch_page(
                credential_ref=credential_ref,
                lawd_code=lawd_code,
                deal_ym=deal_ym,
                page=page,
                rows=rows,
                policy=policy,
            ),
            rows=rows,
            max_pages=max_pages,
        )
