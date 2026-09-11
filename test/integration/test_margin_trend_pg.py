"""마진·매출의 **추이와 기간 비교** (PLAN_54 C2 Phase 5).

🔴 이 화면을 "매출 분석" 이라 부르기 어려웠다 (2026-08-21 진단). 매출 금액도, 기간
   비교도, 추이도 없는 **단일 시점 마진표**였다. 금액은 Phase 1 에서 붙였고, 여기서
   나머지 둘을 붙인다.

🔒 **같은 계산을 쓴다.** 추이가 오늘 화면과 다른 규칙으로 계산되면 어제와 오늘이 서로를
   반박한다 — 이 레포가 이미 세 번 겪은 결함이다(`briefing-scope` 도 같은 이유로 생겼다).
   그래서 하루치 계산은 `_read_inputs` → `_normalize_*` → `_priced_menus` 를 그대로 탄다.

🔒 **자료가 없는 날을 0 으로 그리지 않는다.** 휴무일과 "매출이 0원인 날" 은 다르다.
   0 으로 채우면 추이 그래프가 바닥을 찍고, 점주는 없었던 폭락을 본다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_TODAY = date(2026, 7, 14)
_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_OWNER = "trend-owner"
_STAFF = "trend-staff"
_OTHER = "trend-other"


def _seed_day(admin, *, day: date, units: int, store_id: str = DB_STORE_A, tenant=DB_TENANT_A):
    admin.execute(
        "INSERT INTO sales("
        "id,tenant_id,store_id,sold_at,menu_id,qty,units_sold,source,business_date,ingested_at) "
        "VALUES (%s,%s,%s,%s,'m1',%s,%s,'pos',%s,%s)",
        (
            str(uuid4()),
            tenant,
            store_id,
            datetime(day.year, day.month, day.day, 9, tzinfo=UTC),
            units,
            units,
            day,
            datetime(day.year, day.month, day.day, 11, tzinfo=UTC),
        ),
    )


@pytest.fixture
def trend_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
        "VALUES (%s,%s,'A','STORE_ACTIVE'),(%s,%s,'B','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant_id),
        )
    for tenant_id, actor_id, store_id, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_B, _OTHER, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
    # 판매가 10,000 · 원가 3,000 → 마진율 70%.
    pg_admin.execute(
        "INSERT INTO menu_costs("
        "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
        "basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (%s,%s,%s,'m1','coffee',3000,10000,true,'recipe','user_input','ref',%s,%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, date(2026, 7, 1), datetime(2026, 7, 1, tzinfo=UTC)),
    )
    # 오늘 10개 · 어제 8개 · 그제는 **자료 없음**(휴무).
    _seed_day(pg_admin, day=_TODAY, units=10)
    _seed_day(pg_admin, day=_TODAY - timedelta(days=1), units=8)

    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "other": ProductIdentity(DB_TENANT_B, _OTHER, "store_manager", DB_STORE_B),
    }
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            finance_service=PostgresFinanceService(
                app_conn_factory, clock=lambda: _NOW, stale_after=timedelta(hours=24)
            ),
        )
    )
    return client, pg_admin


def _trend(client: TestClient, token: str, *, days: int = 3, store_id: str = DB_STORE_A):
    return client.get(
        "/v1/finance/margin-trend",
        headers={"Authorization": f"Bearer {token}"},
        params={"store_id": store_id, "date": _TODAY.isoformat(), "days": days},
    )


def test_trend_returns_one_point_per_day_newest_last(trend_client):
    client, _ = trend_client

    data = _trend(client, "owner").json()["data"]

    assert [point["business_date"] for point in data["points"]] == [
        (_TODAY - timedelta(days=2)).isoformat(),
        (_TODAY - timedelta(days=1)).isoformat(),
        _TODAY.isoformat(),
    ]
    assert data["store_id"] == DB_STORE_A


def test_days_without_input_are_not_drawn_as_zero(trend_client):
    """🔴 휴무일과 "매출 0원인 날" 은 다르다. 0 으로 채우면 없었던 폭락을 보여준다."""
    client, _ = trend_client

    points = {
        point["business_date"]: point for point in _trend(client, "owner").json()["data"]["points"]
    }

    quiet = points[(_TODAY - timedelta(days=2)).isoformat()]
    assert quiet["calculation_status"] == "blocked"
    assert quiet["total_sales_krw"] is None
    assert quiet["direct_cost_margin_rate"] is None


def test_each_point_uses_the_same_calculation_as_the_day_screen(trend_client):
    """🔒 추이가 다른 규칙으로 계산되면 어제와 오늘이 서로를 반박한다."""
    client, _ = trend_client

    trend = _trend(client, "owner").json()["data"]
    today_point = next(p for p in trend["points"] if p["business_date"] == _TODAY.isoformat())

    day_screen = client.get(
        "/v1/finance/margins",
        headers={"Authorization": "Bearer owner"},
        params={"store_id": DB_STORE_A, "date": _TODAY.isoformat()},
    ).json()["data"]

    assert today_point["total_sales_krw"] == day_screen["total_sales_krw"]
    assert today_point["total_direct_cost_margin_krw"] == day_screen["total_direct_cost_margin_krw"]
    assert today_point["direct_cost_margin_rate"] == day_screen["direct_cost_margin_rate"]


def test_the_comparison_says_how_much_it_moved(trend_client):
    """🔒 **기간 비교**가 이 Phase 의 요점이다 — 숫자 나열만으로는 "늘었나" 에 못 답한다."""
    client, _ = trend_client

    comparison = _trend(client, "owner").json()["data"]["comparison"]

    # 오늘 10개(100,000원) vs 어제 8개(80,000원).
    assert comparison is not None
    assert comparison["previous_business_date"] == (_TODAY - timedelta(days=1)).isoformat()
    assert comparison["sales_delta_krw"] == 20000
    # 마진율은 둘 다 70% — 수량만 늘었다.
    assert comparison["margin_rate_delta_pp"] == pytest.approx(0.0, abs=1e-6)


def test_comparison_is_absent_when_the_previous_day_has_no_calculation(trend_client):
    """🔒 비교할 것이 없으면 `null` 이다. 0 을 그리면 "변화 없음" 이라는 거짓 주장이 된다."""
    client, admin = trend_client
    admin.execute("DELETE FROM sales WHERE business_date=%s", (_TODAY - timedelta(days=1),))

    data = _trend(client, "owner").json()["data"]

    assert data["comparison"] is None
    # 공허한 통과 방지 — 오늘은 여전히 계산된다.
    today = next(p for p in data["points"] if p["business_date"] == _TODAY.isoformat())
    assert today["calculation_status"] == "complete"


def test_the_window_is_bounded(trend_client):
    """⚠️ 하루당 조회 두 번이다. 상한 없이 두면 한 번의 요청이 임의로 길어진다."""
    client, _ = trend_client

    assert _trend(client, "owner", days=0).status_code == 422
    assert _trend(client, "owner", days=100).status_code == 422
    assert _trend(client, "owner", days=31).status_code == 422
    assert _trend(client, "owner", days=30).status_code == 200


@pytest.mark.security
def test_trend_enforces_the_same_scope_as_the_day_screen(trend_client):
    client, _ = trend_client

    assert _trend(client, "staff").status_code == 403
    assert _trend(client, "owner", store_id=DB_STORE_B).status_code == 403
    assert _trend(client, "other", store_id=DB_STORE_A).status_code == 403
