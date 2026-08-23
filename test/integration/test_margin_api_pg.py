"""PLAN_40 F05 direct-cost margin API on real PostgreSQL/RLS."""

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

_DAY = date(2026, 7, 14)
_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)
_OWNER = "margin-owner"
_MANAGER = "margin-manager"
_STAFF = "margin-staff"
_MANAGER_B = "margin-manager-b"
_COST_A1 = "51000000-0000-0000-0000-000000000001"
_COST_A2 = "51000000-0000-0000-0000-000000000002"
_COST_B = "52000000-0000-0000-0000-000000000001"
_SALE_A1 = "53000000-0000-0000-0000-000000000001"
_SALE_A2 = "53000000-0000-0000-0000-000000000002"
_SALE_B = "54000000-0000-0000-0000-000000000001"


@pytest.fixture
def margin_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A'),(%s,%s,'B')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    memberships = (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    )
    for tenant_id, actor_id, store_id, role in memberships:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
    costs = (
        (_COST_A1, DB_TENANT_A, DB_STORE_A, "m1", "coffee", 2200, 8000),
        (_COST_A2, DB_TENANT_A, DB_STORE_A, "m2", "loss-menu", 9000, 8000),
        (_COST_B, DB_TENANT_B, DB_STORE_B, "secret-b", "tenant-b", 1, 999999),
    )
    for row_id, tenant_id, store_id, menu_id, name, cost, price in costs:
        pg_admin.execute(
            "INSERT INTO menu_costs("
            "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
            "basis_kind,source,source_ref,effective_from,created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,true,'recipe','user_input',%s,%s,%s)",
            (
                row_id,
                tenant_id,
                store_id,
                menu_id,
                name,
                cost,
                price,
                "cred://recipe-secret-never-expose",
                _DAY,
                datetime(2026, 7, 14, 10, tzinfo=UTC),
            ),
        )
    sales = (
        (_SALE_A1, DB_TENANT_A, DB_STORE_A, "m1", 10, 80000),
        (_SALE_A2, DB_TENANT_A, DB_STORE_A, "m2", 5, 40000),
        (_SALE_B, DB_TENANT_B, DB_STORE_B, "secret-b", 1, 999999),
    )
    for row_id, tenant_id, store_id, menu_id, units, amount in sales:
        pg_admin.execute(
            "INSERT INTO sales("
            "id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
            "source_row_id,business_date,raw_payload_ref,ingested_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pos',%s,%s,%s,%s)",
            (
                row_id,
                tenant_id,
                store_id,
                datetime(2026, 7, 14, 9, tzinfo=UTC),
                menu_id,
                units,
                amount,
                units,
                f"provider-secret:{row_id}",
                _DAY,
                "payload://raw-secret-never-expose",
                datetime(2026, 7, 14, 11, tzinfo=UTC),
            ),
        )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
        "forged": ProductIdentity(DB_TENANT_A, _MANAGER_B, "store_manager", DB_STORE_A),
    }
    service = PostgresFinanceService(
        app_conn_factory,
        clock=lambda: _NOW,
        stale_after=timedelta(hours=24),
    )
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            finance_service=service,
        )
    )
    return client, pg_admin


def _get(
    client: TestClient,
    token: str,
    store_id: str = DB_STORE_A,
    day: date = _DAY,
):
    return client.get(
        "/v1/finance/margins",
        headers={"Authorization": f"Bearer {token}"},
        params={"store_id": store_id, "date": day.isoformat()},
    )


def test_margin_api_uses_live_rows_and_only_direct_cost_semantics(margin_client):
    client, _ = margin_client

    response = _get(client, "manager")

    assert response.status_code == 200
    envelope = response.json()
    data = envelope["data"]
    assert data["metric_name"] == "direct_cost_margin_krw"
    assert data["metric_scope"] == "sales_minus_direct_ingredient_cost"
    assert data["calculation_status"] == "complete"
    assert data["total_sales_krw"] == 120000
    assert data["total_direct_ingredient_cost_krw"] == 67000
    assert data["total_direct_cost_margin_krw"] == 53000
    assert {line["menu_id"] for line in data["lines"]} == {"m1", "m2"}
    assert envelope["primary_capability_id"] == "mon02"
    assert envelope["data_source_mode"] == "MIXED"
    assert envelope["effect_capability"] == "READ_ONLY"
    assert data["external_effect_count"] == 0
    assert len(envelope["source_evidence"]) == 2
    assert "net_margin" not in response.text
    assert "cred://" not in response.text
    assert "payload://" not in response.text
    assert "provider-secret" not in response.text


def test_margin_api_marks_stale_and_missing_inputs_as_partial(margin_client):
    client, admin = margin_client
    old = datetime(2026, 7, 10, tzinfo=UTC)
    admin.execute("UPDATE menu_costs SET created_at=%s WHERE tenant_id=%s", (old, DB_TENANT_A))
    admin.execute("UPDATE sales SET ingested_at=%s WHERE tenant_id=%s", (old, DB_TENANT_A))
    admin.execute(
        "INSERT INTO sales("
        "id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
        "business_date,ingested_at) VALUES (%s,%s,%s,%s,'missing-recipe',1,7000,1,"
        "'csv',%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            old,
            _DAY,
            old,
        ),
    )

    response = _get(client, "owner")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["calculation_status"] == "partial"
    assert data["totals_scope"] == "included_lines_only"
    assert data["total_direct_cost_margin_krw"] == 53000
    assert data["excluded_menu_ids"] == ["missing-recipe"]
    assert "recipe_or_menu_cost:missing-recipe" in data["missing_fields"]
    assert "stale_sales_input" in data["accuracy_warnings"]
    assert "stale_menu_costs_input" in data["accuracy_warnings"]
    assert all(item["freshness"]["is_stale"] for item in response.json()["source_evidence"])
    assert data["external_effect_count"] == 0


def test_margin_api_blocks_totals_when_sales_are_absent(margin_client):
    client, admin = margin_client
    admin.execute("DELETE FROM sales WHERE tenant_id=%s", (DB_TENANT_A,))

    response = _get(client, "manager")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["calculation_status"] == "blocked"
    assert data["totals_scope"] == "unavailable"
    assert data["total_sales_krw"] is None
    assert data["total_direct_cost_margin_krw"] is None
    assert data["missing_fields"] == ["sales"]
    assert data["external_effect_count"] == 0


@pytest.mark.security
def test_margin_api_enforces_role_membership_and_tenant_scope(margin_client):
    client, _ = margin_client

    assert _get(client, "staff").status_code == 403
    assert _get(client, "forged").status_code == 403
    assert _get(client, "manager", DB_STORE_B).status_code == 403

    tenant_b = _get(client, "tenant-b", DB_STORE_B)
    assert tenant_b.status_code == 200
    assert tenant_b.json()["data"]["total_direct_cost_margin_krw"] == 999998
    assert "m1" not in tenant_b.text
    assert "m2" not in tenant_b.text


def test_the_business_date_actually_selects_the_day(margin_client):
    """🔴 **M1 Exit ③** — 같은 API 를 오늘·내일로 두 번 불러 답이 갈리는가.

    이 파일의 네 테스트가 전부 `date=_DAY` 하나로만 물었다. 그러면 `business_date` 가
    질의에서 통째로 빠져도 **넷 다 초록**이다 — 매장 하나·날짜 하나짜리 씨앗에서는
    "그 날의 매출" 과 "그 매장의 전체 매출" 이 같은 값이기 때문이다.

    🔒 이 레포의 KST 경계 결함 여덟 자리(`TESTING.md` §3 ⑥)가 전부 *"어느 날짜를 묻는가"*
       의 문제였다. 그 수리들이 의미를 가지려면 **날짜를 묻는 것이 실제로 답을 가른다는
       사실**이 먼저 고정돼 있어야 한다. 그 자리가 비어 있었다.

    증거 방식은 등재된 것을 따른다 — grep 이 아니라 **같은 API 를 두 번 부르기**.
    """

    client, _ = margin_client

    today = _get(client, "manager").json()["data"]
    tomorrow = _get(client, "manager", day=_DAY + timedelta(days=1)).json()["data"]

    assert today["calculation_status"] == "complete"
    assert tomorrow["calculation_status"] == "blocked", (
        "내일을 물었는데 오늘과 같은 답이 왔다 — `business_date` 가 질의에서 무시되고 "
        "있다. 그러면 날짜를 고친 수리 여덟 건이 전부 무의미해진다."
    )
    assert "sales" in tomorrow["missing_fields"]
    assert tomorrow["lines"] == [], "판정을 거부하면서 줄은 그렸다 — 화면이 0 원을 그리게 된다."
