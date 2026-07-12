"""POS/카드사 매출 수집 어댑터 — raw → SalesSnapshot ([Phase2 실POS] §5.3 · PLAN_02).

3경로 seam: 토스플레이스 Open API(per-menu, GET)·per-POS 제휴·쿠콘 CODEF(카드 승인 aggregate,
POST). BizinfoDriver/LawDriver와 형제(BaseDriver로 조립 — 회복탄력성·캐시·관측·egress·
credential_ref 상속). access_token 등 크레덴셜은 `cred://…`(credential_ref)로만 받는다(raw 거부).

⚠️ 실 엔드포인트/응답 계약은 파트너십·API 발급 후 라이브 확정 대상(human gate). 확정 전에는
fake 매출을 위장하지 않는다 — 모든 SalesSnapshot은 실 transport 응답을 매퍼로 정규화한 결과이며,
transport 실패는 DriverError로 전파된다(fail-closed, 빈/가짜 스냅샷 반환 금지).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.domain.errors import DriverError
from src.domain.interfaces.ports import PolicySnapshot
from src.domain.value_objects.driver_data import SalesLine, SalesSnapshot
from src.infrastructure.drivers.base import BaseDriver, DriverRequest

# ⚠️DRAFT 엔드포인트 — 파트너십/API 발급 후 라이브 확정(human gate). 값 부재가 아니라 계약 미확정.
TOSSPLACE_HOST = "openapi.tossplace.com"
_TOSSPLACE_SALES_PATH = "/v1/sales"
TOSSPLACE_SALES_URL = f"https://{TOSSPLACE_HOST}{_TOSSPLACE_SALES_PATH}"

CODEF_HOST = "development.codef.io"  # dev; prod=api.codef.io (env로 교체, 라이브 확정)
_CODEF_CARD_PATH = "/v1/kr/card/na/approval/sales"
CODEF_CARD_URL = f"https://{CODEF_HOST}{_CODEF_CARD_PATH}"

_DEFAULT_POS_QUOTA = 5_000  # 매장별 일 조회 상한(운영계정 보호)


def _to_int_krw(value: Any) -> int:
    """금액 정규화 — CODEF는 문자열('1,500,000'), 토스는 int 혼재. 콤마/공백 제거."""
    if value is None:
        return 0
    if isinstance(value, bool):  # bool은 int 서브타입 — 금액 아님, 0 처리.
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).replace(",", "").replace(" ", "").strip()
    if not text:
        return 0
    try:
        return int(float(text))
    except ValueError:
        return 0


def map_tossplace_sales(
    raw: Mapping[str, Any], *, tenant_id: str, source_url: str = TOSSPLACE_SALES_URL
) -> SalesSnapshot:
    """토스플레이스 매출 raw(per-menu) → SalesSnapshot. 메뉴 라인 + 통화·기간(테넌트 소유)."""
    items = raw.get("items") or raw.get("salesList") or []
    lines: list[SalesLine] = []
    for it in items:
        if not isinstance(it, Mapping):
            continue
        lines.append(
            SalesLine(
                menu_id=str(it.get("menuId") or it.get("menu_id") or ""),
                units_sold=int(_to_int_krw(it.get("quantity") or it.get("units"))),
                amount_krw=_to_int_krw(it.get("amount") or it.get("amount_krw")),
                source_row_id=str(it.get("saleId") or it.get("id") or "") or None,
                business_date=str(it.get("businessDate") or it.get("soldAt") or "") or None,
            )
        )
    declared_total = raw.get("totalAmount") or raw.get("total_sales_krw")
    total = (
        _to_int_krw(declared_total)
        if declared_total is not None
        else sum(line.amount_krw for line in lines)
    )
    return SalesSnapshot(
        tenant_id=tenant_id,
        source="tossplace",
        period_start=str(raw.get("salesFrom") or raw.get("startDate") or ""),
        period_end=str(raw.get("salesTo") or raw.get("endDate") or ""),
        total_sales_krw=total,
        lines=tuple(lines),
        currency=str(raw.get("currency") or "KRW"),
        captured_at=str(raw.get("capturedAt") or ""),
        source_url=source_url,
        store_id=str(raw.get("storeId") or raw.get("store_id") or "") or None,
    )


def map_codef_card_sales(
    raw: Mapping[str, Any], *, tenant_id: str, source_url: str = CODEF_CARD_URL
) -> SalesSnapshot:
    """쿠콘 CODEF 카드 승인 raw(aggregate 총액) → SalesSnapshot. 메뉴 라인 없음(lines=())."""
    data = raw.get("data") if isinstance(raw.get("data"), Mapping) else raw
    data_map: Mapping[str, Any] = data if isinstance(data, Mapping) else {}
    total = _to_int_krw(
        data_map.get("resTotalAmount")
        or data_map.get("resSaleAmount")
        or data_map.get("total_sales_krw")
    )
    return SalesSnapshot(
        tenant_id=tenant_id,
        source="codef",
        period_start=str(data_map.get("resSalesStartDate") or data_map.get("startDate") or ""),
        period_end=str(data_map.get("resSalesEndDate") or data_map.get("endDate") or ""),
        total_sales_krw=total,
        lines=(),  # aggregate — 메뉴 분해 없음
        currency=str(data_map.get("currency") or "KRW"),
        captured_at=str(data_map.get("resRespDate") or ""),
        source_url=source_url,
        store_id=str(data_map.get("storeId") or data_map.get("store_id") or "") or None,
    )


@dataclass
class TossPlaceSalesDriver:
    """토스플레이스 Open API 매출 수집(per-menu, GET) — SalesSourcePort seam.

    access_token은 credential_ref(`cred://…`)로만(raw 거부). 일 조회 한도 초과 시 DriverError.
    실 응답 계약 확정 전에는 fake 위장 금지 — transport 실패는 DriverError로 전파(fail-closed).
    """

    base: BaseDriver
    daily_quota: int = _DEFAULT_POS_QUOTA
    calls_today: int = 0

    def fetch(
        self,
        *,
        tenant_id: str,
        period_start: str,
        period_end: str,
        credential_ref: str,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> SalesSnapshot:
        if self.calls_today >= self.daily_quota:
            raise DriverError(f"토스플레이스 매출 일 한도 초과 (quota={self.daily_quota})")
        self.calls_today += 1
        request = DriverRequest(
            target_host=TOSSPLACE_HOST,
            path=_TOSSPLACE_SALES_PATH,
            params={"startDate": period_start, "endDate": period_end},
            arguments={"access_token": credential_ref},  # credential_ref만(raw 거부)
            method="GET",
        )
        key = f"tossplace:{tenant_id}:{period_start}:{period_end}"
        result = self.base.call(
            request,
            cache_key=key,
            idempotency_key=key,
            normalizer=lambda body: map_tossplace_sales(body, tenant_id=tenant_id),
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )
        snapshot: SalesSnapshot = result.normalized
        return snapshot


@dataclass
class CodefCardSalesDriver:
    """쿠콘 CODEF 카드 승인 매출 수집(aggregate, POST+JSON) — SalesSourcePort seam.

    access_token은 credential_ref(`cred://…`)로만(raw 거부). 카드 승인 총액만 반환(메뉴 분해 없음).
    실 응답 계약(암호화·조직코드) 확정 전에는 fake 위장 금지 — transport 실패는 DriverError.
    """

    base: BaseDriver
    daily_quota: int = _DEFAULT_POS_QUOTA
    calls_today: int = 0

    def fetch(
        self,
        *,
        tenant_id: str,
        period_start: str,
        period_end: str,
        credential_ref: str,
        policy: PolicySnapshot | None = None,
        trace_id: str = "",
        span_id: str = "",
    ) -> SalesSnapshot:
        if self.calls_today >= self.daily_quota:
            raise DriverError(f"CODEF 카드매출 일 한도 초과 (quota={self.daily_quota})")
        self.calls_today += 1
        request = DriverRequest(
            target_host=CODEF_HOST,
            path=_CODEF_CARD_PATH,
            params={},
            arguments={"access_token": credential_ref},  # credential_ref만(raw 거부)
            method="POST",
            body={"startDate": period_start, "endDate": period_end},
        )
        key = f"codef:{tenant_id}:{period_start}:{period_end}"
        result = self.base.call(
            request,
            cache_key=key,
            idempotency_key=key,
            normalizer=lambda body: map_codef_card_sales(body, tenant_id=tenant_id),
            policy=policy,
            trace_id=trace_id,
            span_id=span_id,
        )
        snapshot: SalesSnapshot = result.normalized
        return snapshot
