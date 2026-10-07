"""POS/카드사 매출 수집 어댑터 — raw → SalesSnapshot ([Phase2 실POS] §5.3 · PLAN_02).

3경로 seam: 토스플레이스 Open API(per-menu, GET)·per-POS 제휴·쿠콘 CODEF(카드 승인 aggregate,
POST). BizinfoDriver/LawDriver와 형제(BaseDriver로 조립 — 회복탄력성·캐시·관측·egress·
credential_ref 상속). access_token 등 크레덴셜은 `cred://…`(credential_ref)로만 받는다(raw 거부).

⚠️ 실 엔드포인트/응답 계약은 파트너십·API 발급 후 라이브 확정 대상(human gate). 확정 전에는
fake 매출을 위장하지 않는다 — 모든 SalesSnapshot은 실 transport 응답을 매퍼로 정규화한 결과이며,
transport 실패는 DriverError로 전파된다(fail-closed, 빈/가짜 스냅샷 반환 금지).
"""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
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
_MISSING = object()
# Technical integer-to-JSON conversion bound, not a merchant sales limit. Keep exact
# int/string amounts above float's safe range; sales.amount itself is SQL numeric.
_MAX_INTEGER_DIGITS = sys.int_info.default_max_str_digits
_MAX_INTEGER = 10**_MAX_INTEGER_DIGITS - 1
_MAX_EXACT_FLOAT_INTEGER = 2**53 - 1
_INTEGER_KRW = re.compile(
    r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,3}(?: [0-9]{3})+)(?:\.0+)?"
)


class PosSalesNormalizationError(DriverError):
    """Reject a whole unrepresentable batch; field/reason contain no raw payload values."""

    def __init__(self, field: str, reason: str) -> None:
        self.field = field
        self.reason = reason
        super().__init__(f"invalid POS sales input: {field} ({reason})")


def _first_present(raw: Mapping[str, Any], *keys: str) -> Any:
    # Null/false/zero/empty primary fields must not be replaced by a secondary alias.
    return next((raw[key] for key in keys if key in raw), _MISSING)


def _to_int_krw(value: Any, *, field: str) -> int:
    """Exact local integer contract: optional grouping/zero decimals, no exponent syntax.

    Signed integers retain their source meaning; refund eligibility needs a vendor
    contract. Fractional values are never rounded. Missing and invalid values reject
    the batch because SalesLine cannot represent them without inventing a valid zero.
    """
    if value is _MISSING or value is None:
        raise PosSalesNormalizationError(field, "missing")
    if isinstance(value, bool):
        raise PosSalesNormalizationError(field, "invalid_type")
    if isinstance(value, int):
        result = value
    elif isinstance(value, Decimal):
        if not value.is_finite():
            raise PosSalesNormalizationError(field, "nonfinite")
        # Compare before int(): a compact exponent must not allocate a giant integer.
        if value.copy_abs() > _MAX_INTEGER:
            raise PosSalesNormalizationError(field, "integer_conversion_range")
        if value != value.to_integral_value():
            raise PosSalesNormalizationError(field, "fractional")
        result = int(value)
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise PosSalesNormalizationError(field, "nonfinite")
        if not value.is_integer():
            raise PosSalesNormalizationError(field, "fractional")
        if abs(value) > _MAX_EXACT_FLOAT_INTEGER:
            raise PosSalesNormalizationError(field, "unsafe_float_range")
        result = int(value)
    elif isinstance(value, str):
        text = value.strip()
        if not _INTEGER_KRW.fullmatch(text):
            raise PosSalesNormalizationError(field, "invalid_format")
        integer = text.partition(".")[0].replace(",", "").replace(" ", "")
        if len(integer.lstrip("+-")) > _MAX_INTEGER_DIGITS:
            raise PosSalesNormalizationError(field, "integer_conversion_range")
        try:
            result = int(integer)
        except ValueError:
            raise PosSalesNormalizationError(field, "integer_conversion_range") from None
    else:
        raise PosSalesNormalizationError(field, "invalid_type")
    if abs(result) > _MAX_INTEGER:
        raise PosSalesNormalizationError(field, "integer_conversion_range")
    return result


def map_tossplace_sales(
    raw: Mapping[str, Any], *, tenant_id: str, source_url: str = TOSSPLACE_SALES_URL
) -> SalesSnapshot:
    """Local per-menu contract: explicit rows, exact totals, no silently discarded rows.

    rowCount/row_count are optional local batch assertions, not confirmed vendor
    fields. Every supplied count/total must reconcile exactly (integer KRW has no
    rounding tolerance). Explicit [] is an empty batch; absent/null items are errors.
    """
    if not isinstance(raw, Mapping):
        raise PosSalesNormalizationError("payload", "invalid_type")
    items = _first_present(raw, "items", "salesList")
    if items is _MISSING:
        raise PosSalesNormalizationError("items", "missing")
    if not isinstance(items, (list, tuple)):
        raise PosSalesNormalizationError("items", "invalid_type")
    for field in ("rowCount", "row_count"):
        if field in raw and _to_int_krw(raw[field], field=field) != len(items):
            raise PosSalesNormalizationError(field, "row_count_mismatch")
    lines: list[SalesLine] = []
    for it in items:
        if not isinstance(it, Mapping):
            raise PosSalesNormalizationError("items.row", "invalid_type")
        quantity = _to_int_krw(_first_present(it, "quantity", "units"), field="quantity")
        source_row = _first_present(it, "source_row_id", "sourceRowId", "saleId", "id")
        source_row_id = (
            None
            if source_row is _MISSING or source_row is None
            else str(source_row).strip() or None
        )
        # sales.qty and sales.units_sold are PostgreSQL int (0001/0006 migrations).
        if not -(2**31) <= quantity < 2**31:
            raise PosSalesNormalizationError("quantity", "storage_range")
        lines.append(
            SalesLine(
                menu_id=str(it.get("menuId") or it.get("menu_id") or ""),
                units_sold=quantity,
                amount_krw=_to_int_krw(_first_present(it, "amount", "amount_krw"), field="amount"),
                source_row_id=source_row_id,
                business_date=str(it.get("businessDate") or it.get("soldAt") or "") or None,
            )
        )
    total = _to_int_krw(sum(line.amount_krw for line in lines), field="total_sales_krw")
    for field in ("totalAmount", "total_sales_krw"):
        if field in raw and _to_int_krw(raw[field], field=field) != total:
            raise PosSalesNormalizationError(field, "total_mismatch")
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
    if not isinstance(raw, Mapping):
        raise PosSalesNormalizationError("payload", "invalid_type")
    data = raw["data"] if "data" in raw else raw
    if not isinstance(data, Mapping):
        raise PosSalesNormalizationError("data", "invalid_type")
    data_map: Mapping[str, Any] = data
    total = _to_int_krw(
        _first_present(data_map, "resTotalAmount", "resSaleAmount", "total_sales_krw"),
        field="total_sales_krw",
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
    """토스플레이스 Open API 매출 수집(per-menu, GET) — `fetch` 가 SalesSnapshot 을 돌려준다.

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
            exact_json_numbers=True,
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
    """쿠콘 CODEF 카드 승인 매출 수집(aggregate, POST+JSON) — `fetch` 가 SalesSnapshot 을 돌려준다.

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
            exact_json_numbers=True,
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
