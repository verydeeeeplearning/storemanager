"""POS 매출 매퍼 계약 — raw → SalesSnapshot 정규화 (§5.3 · PLAN_02).

토스플레이스 raw(per-menu) → 메뉴 라인 + 통화·기간, CODEF aggregate(총매출, menu 없음) →
정규화. raw/normalized 분리, tenant 스코프. map_bizinfo_item 패턴 미러(순수함수).
"""

from src.infrastructure.drivers.pos_sales import (
    map_codef_card_sales,
    map_tossplace_sales,
)

_TENANT = "11111111-1111-1111-1111-111111111111"


def test_tossplace_per_menu_maps_lines_currency_period():
    raw = {
        "salesFrom": "20260601",
        "salesTo": "20260607",
        "currency": "KRW",
        "totalAmount": 65000,
        "items": [
            {"menuId": "m1", "menuName": "아메리카노", "quantity": 10, "amount": 45000},
            {"menuId": "m2", "menuName": "라떼", "quantity": 4, "amount": 20000},
        ],
    }
    snap = map_tossplace_sales(raw, tenant_id=_TENANT)
    assert snap.source == "tossplace"
    assert snap.tenant_id == _TENANT  # 테넌트 스코프(전역 아님)
    assert snap.period_start == "20260601"
    assert snap.period_end == "20260607"
    assert snap.currency == "KRW"
    assert snap.total_sales_krw == 65000
    assert [line.menu_id for line in snap.lines] == ["m1", "m2"]
    assert snap.lines[0].units_sold == 10
    assert snap.lines[0].amount_krw == 45000
    assert snap.source_url  # 출처 기록


def test_tossplace_total_falls_back_to_line_sum_when_absent():
    raw = {
        "startDate": "20260601",
        "endDate": "20260601",
        "salesList": [
            {"menu_id": "m1", "units": 2, "amount_krw": 8000},
            {"menu_id": "m2", "units": 1, "amount_krw": 2000},
        ],
    }
    snap = map_tossplace_sales(raw, tenant_id=_TENANT)
    assert snap.total_sales_krw == 10000  # 라인 합으로 폴백
    assert snap.currency == "KRW"  # 기본 통화
    assert len(snap.lines) == 2


def test_codef_aggregate_has_total_but_no_menu_lines():
    raw = {
        "data": {
            "resSalesStartDate": "20260601",
            "resSalesEndDate": "20260607",
            "resTotalAmount": "1,500,000",  # CODEF 문자열 금액
        }
    }
    snap = map_codef_card_sales(raw, tenant_id=_TENANT)
    assert snap.source == "codef"
    assert snap.tenant_id == _TENANT
    assert snap.total_sales_krw == 1_500_000  # 콤마 제거 정규화
    assert snap.lines == ()  # aggregate — 메뉴 라인 없음
    assert snap.period_start == "20260601"
    assert snap.period_end == "20260607"


def test_codef_handles_flat_and_missing_amount():
    snap = map_codef_card_sales({"resTotalAmount": 900000}, tenant_id=_TENANT)
    assert snap.total_sales_krw == 900000
    empty = map_codef_card_sales({}, tenant_id=_TENANT)
    assert empty.total_sales_krw == 0  # 금액 부재 → 0(fake 위장 아님)
    assert empty.lines == ()
