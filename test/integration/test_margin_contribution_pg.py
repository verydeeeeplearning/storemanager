"""공헌이익·손익분기가 **실 Postgres 를 관통**하는가 (PLAN_56 Phase 3).

🔴 계약에 필드를 더하고 계산 함수를 GREEN 으로 만드는 것으로는 부족하다. 이 레포는
   *"배선이 있다 ≠ 배선이 돈다"* 를 이미 겪었다(`[[wiring-exists-vs-wiring-runs]]`) —
   BFF 60경로가 전부 실재하고 유닛 342가 초록인데 그 코드는 **0회 실행**이었다.

🥇 그래서 증거는 grep 이 아니라 **제품이 쓰는 엔드포인트로 넣고 제품이 쓰는 엔드포인트로
   되읽는 것**이다. 시드가 아니라 `POST /v1/finance/menu-variable-costs` 로 쓴다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_DAY = date(2026, 8, 25)
_NOW = datetime(2026, 8, 25, 12, tzinfo=UTC)
_OWNER = "contrib-owner"


def _advancing_clock():
    """부를 때마다 1초씩 흐르는 시계.

    🔴 **고정 시계는 이력 순서를 동전 던지기로 만든다** (실측 2026-08-25). `menu_costs` 는
       `effective_from DESC, created_at DESC, id DESC` 로 최신 한 행을 집는데, 같은 날짜에
       같은 시각으로 두 행을 쓰면 앞의 둘이 비기고 **`id DESC` — 즉 랜덤 UUID** 가
       승자를 정한다.

    ⚠️ 이 파일은 그 함정에 **한 번 빠졌다.** 단독 실행은 통과했고 전체 스위트에서 졌다 —
       단독 초록은 코드가 아니라 **주사위**에 대한 진술이었다. 같은 경고가
       `test_margin_manual_entry_pg.py` 픽스처에 이미 적혀 있었다.

    🔒 `_NOW` 근처에 머문다 — 신선도(24h) 판정을 흔들지 않으면서 순서만 가른다.
    """
    ticks = iter(range(10_000))

    def _now() -> datetime:
        return _NOW + timedelta(seconds=next(ticks))

    return _now


#: 아메리카노 40잔 · 라떼 20잔. 라떼는 **변동비를 안 넣는다** — 그 빈칸이 이 파일의 요점이다.
_MENUS = (
    ("m1", "아메리카노", 1_200, 4_500, 40),
    ("m2", "카페라떼", 1_900, 5_000, 20),
)


@pytest.fixture
def client(pg_admin, app_conn_factory):
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'A')", (DB_TENANT_A,))
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES (%s,%s,'A','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
        (str(uuid4()), DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), DB_TENANT_A, _OWNER, DB_STORE_A),
    )
    for menu_id, name, unit_cost, sell_price, units in _MENUS:
        pg_admin.execute(
            "INSERT INTO menu_costs("
            "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
            "basis_kind,source,source_ref,effective_from,created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,true,'menu_cost','user_input','seed',%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                menu_id,
                name,
                unit_cost,
                sell_price,
                _DAY,
                _NOW,
            ),
        )
        pg_admin.execute(
            "INSERT INTO sales("
            "id,tenant_id,store_id,menu_id,units_sold,amount,source,source_row_id,"
            "business_date,sold_at,ingested_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,'user_input',%s,%s,%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                DB_STORE_A,
                menu_id,
                units,
                sell_price * units,
                f"contrib:{menu_id}",
                _DAY,
                _NOW,
                _NOW,
            ),
        )

    identity = ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A)
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _token: identity,
            # ⚠️ **시계가 흘러야 한다** — 위 `_advancing_clock` 주석 참조.
            finance_service=PostgresFinanceService(
                app_conn_factory, clock=_advancing_clock(), stale_after=timedelta(hours=24)
            ),
        )
    )


def _headers() -> dict[str, str]:
    return {"Authorization": "Bearer owner"}


def _margins(client: TestClient) -> dict:
    response = client.get(
        "/v1/finance/margins",
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
        headers=_headers(),
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _line(data: dict, menu_id: str) -> dict:
    return next(item for item in data["lines"] if item["menu_id"] == menu_id)


def test_no_variable_cost_means_no_contribution_block_at_all(client) -> None:
    """🔴 **0원 합계를 내지 않는다.** 아무도 안 넣었으면 구획 자체가 없다."""
    data = _margins(client)
    assert data["contribution"] is None
    assert _line(data, "m1")["contribution_margin_krw"] is None
    assert _line(data, "m1")["variable_cost_breakdown"] is None


def test_entering_a_variable_cost_fills_only_that_line(client) -> None:
    """🔴 **미입력 줄은 계속 비어 있다.** 한 메뉴를 넣었다고 나머지가 0이 되면 거짓이다."""
    assert (
        client.post(
            "/v1/finance/menu-variable-costs",
            headers=_headers(),
            json={
                "store_id": DB_STORE_A,
                "menu_id": "m1",
                "packaging_krw": 300,
                "supplies_krw": 120,
                "other_krw": 0,
                "effective_from": _DAY.isoformat(),
            },
        ).status_code
        == 201
    )

    data = _margins(client)
    filled, empty = _line(data, "m1"), _line(data, "m2")

    assert filled["variable_cost_krw"] == 420
    assert filled["variable_cost_breakdown"] == {
        "packaging_krw": 300,
        "supplies_krw": 120,
        "other_krw": 0,
    }
    # 공헌이익 = (4,500 − 1,200 − 420) × 40
    assert filled["contribution_margin_krw"] == 115_200
    assert empty["variable_cost_krw"] is None
    assert empty["contribution_margin_krw"] is None

    contribution = data["contribution"]
    assert contribution["totals_scope"] == "included_lines_only"
    assert (contribution["covered_menu_count"], contribution["total_menu_count"]) == (1, 2)
    assert contribution["total_contribution_margin_krw"] == 115_200
    # 🔒 재료비는 여기 안 들어간다 — 그것은 `total_direct_ingredient_cost_krw` 의 몫이다.
    assert contribution["total_variable_cost_krw"] == 420 * 40
    assert contribution["break_even"] is None


def test_break_even_appears_only_after_the_fixed_cost_is_declared(client) -> None:
    """🔒 **고정비 없이는 구획을 안 낸다** — 0원으로 그리면 *"이미 흑자"* 라는 거짓이다."""
    for menu_id, packaging in (("m1", 300), ("m2", 350)):
        client.post(
            "/v1/finance/menu-variable-costs",
            headers=_headers(),
            json={
                "store_id": DB_STORE_A,
                "menu_id": menu_id,
                "packaging_krw": packaging,
                "supplies_krw": 100,
                "other_krw": 0,
                "effective_from": _DAY.isoformat(),
            },
        )
    assert _margins(client)["contribution"]["break_even"] is None

    assert (
        client.post(
            "/v1/finance/store-fixed-costs",
            headers=_headers(),
            json={
                "store_id": DB_STORE_A,
                "monthly_fixed_cost_krw": 6_000_000,
                "operating_days_per_month": 25,
                "effective_from": _DAY.isoformat(),
            },
        ).status_code
        == 201
    )

    contribution = _margins(client)["contribution"]
    estimate = contribution["break_even"]
    assert estimate is not None
    assert estimate["basis"] == "declared_fixed_costs"
    assert estimate["monthly_break_even_sales_krw"] == round(
        6_000_000 / contribution["contribution_margin_rate"]
    )
    assert estimate["daily_break_even_sales_krw"] == round(
        estimate["monthly_break_even_sales_krw"] / 25
    )
    assert contribution["totals_scope"] == "all_priced_sales"


def test_a_later_ingredient_cost_entry_does_not_erase_the_variable_cost(client) -> None:
    """🔴 **이 표를 따로 둔 이유가 이것이다.**

    두 사실을 같은 이력 행에 두면, 재료비만 새로 적는 순간 그 행의 변동비가 `NULL` 인 채로
    최신이 되어 **앞서 넣은 값이 조용히 사라진다.** 화면은 계속 렌더되므로 아무도 못 알아챈다.
    """
    client.post(
        "/v1/finance/menu-variable-costs",
        headers=_headers(),
        json={
            "store_id": DB_STORE_A,
            "menu_id": "m1",
            "packaging_krw": 300,
            "supplies_krw": 120,
            "other_krw": 0,
            "effective_from": _DAY.isoformat(),
        },
    )
    assert (
        client.post(
            "/v1/finance/menu-costs",
            headers=_headers(),
            json={
                "store_id": DB_STORE_A,
                "menu_id": "m1",
                "name": "아메리카노",
                "unit_cost_krw": 1_400,
                "sell_price_krw": 4_500,
                "effective_from": _DAY.isoformat(),
            },
        ).status_code
        == 201
    )

    line = _line(_margins(client), "m1")
    assert line["direct_ingredient_cost_per_unit_krw"] == 1_400
    assert line["variable_cost_krw"] == 420
    assert line["contribution_margin_krw"] == (4_500 - 1_400 - 420) * 40


def test_a_digit_slip_is_surfaced_instead_of_silently_dropped(client) -> None:
    """⚠️ 위생 검사에 걸린 줄은 계산을 접되 **왜 비었는지**를 경고로 남긴다.

    조용히 버리면 점주는 자기가 넣은 값이 왜 화면에 없는지 알 수 없다.
    """
    # 판매가 4,500원인 메뉴에 포장비 45,000원 — 원↔천원 실수의 전형이다.
    assert (
        client.post(
            "/v1/finance/menu-variable-costs",
            headers=_headers(),
            json={
                "store_id": DB_STORE_A,
                "menu_id": "m1",
                "packaging_krw": 45_000,
                "supplies_krw": 0,
                "other_krw": 0,
                "effective_from": _DAY.isoformat(),
            },
        ).status_code
        == 201
    )

    data = _margins(client)
    assert _line(data, "m1")["contribution_margin_krw"] is None
    assert "variable_cost_exceeds_sell_price:m1" in data["accuracy_warnings"]


def test_the_claim_boundary_travels_with_the_numbers(client) -> None:
    """🔒 D3b — `operating_profit` 금지는 살아 있고 손익분기는 **명시 허용**이다."""
    data = _margins(client)
    assert "operating_profit" in data["forbidden_claims"]
    assert "break_even_estimate_from_declared_fixed_costs" in data["allowed_claims"]
    assert not set(data["allowed_claims"]) & set(data["forbidden_claims"])
