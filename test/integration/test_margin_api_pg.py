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
#: 🔒 같은 **테넌트 A** 의 두 번째 매장. `DB_STORE_B` 는 테넌트 B 라 RLS 가 먼저 막는다 —
#: 다점포 분리를 확인하려면 RLS 가 통과시키는 매장이 둘 있어야 한다.
_STORE_A2 = "aaaaaaaa-8888-4888-8888-888888888888"


@pytest.fixture
def margin_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')",
        (DB_TENANT_A, DB_TENANT_B),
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
        # 매장 전환기가 두 번째 매장을 고른 **같은** 점주. `_require_access` 가
        # identity 의 매장으로 요청을 고정하므로 토큰이 따로 있어야 한다.
        "owner-a2": ProductIdentity(DB_TENANT_A, _OWNER, "owner", _STORE_A2),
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


class TestTwoStoresOfOneTenantStayApart:
    """🔴 다점포 점주의 두 매장이 서로 섞이지 않는가 (2026-08-24).

    **RLS 는 테넌트로만 자른다** — `CREATE POLICY … USING (tenant_id = app.current_tenant_id())`
    가 전부이고 매장 단위 정책은 없다. 그리고 `owner` 는 tenant-wide 라
    (`authz.TENANT_WIDE_ROLES_DEFAULT`) 자기 테넌트의 **모든** 매장에 닿는다.
    그러니 한 테넌트의 두 매장을 갈라 놓는 것은 질의의 `AND store_id=%s` **하나뿐**이다.

    🔒 그런데 이 파일의 두 번째 매장은 `DB_STORE_B` = **테넌트 B** 였다. 교차테넌트는
    RLS 가 이미 막으므로, 이 파일의 기존 다섯 테스트는 매장 절이 빠져도 전부 초록이다.

    ⚠️ **비어 있었다는 뜻은 아니다** — 두 절을 각각 무력화해 재 봤더니 `또래 표준`
       스위트(`test_margin_peer_baseline_pg.py`)가 잡았다(단가 절 2건 · 매출 절 2건).
       그쪽은 같은 테넌트에 매장을 셋 심기 때문이다. 즉 이 화면의 성질을 지키고 있던 것은
       **이웃 기능의 테스트**였고, 그 기능이 옮겨가거나 씨앗이 바뀌면 이 성질은 증인을
       잃는다. 여기 있는 것이 이 화면의 **직접** 증인이다.

    ⚠️ 화면으로 옮기면: 점주가 `StoreSwitcher` 로 매장을 바꿨는데 마진 숫자에 **다른
       매장의 매출**이 얹힌다. 화면은 정상으로 렌더되고 숫자만 조용히 커진다.

    🔴 **재는 방법에 함정이 있다.** 매장 절을 `%s IS NOT NULL` 로 바꾸면 매장 id 가
       파이썬 `str` 이라 psycopg 가 타입 없이 보내고 Postgres 가 질의를 **거절**한다.
       그러면 이 파일의 여섯 테스트가 전부 빨개져 *"다들 잡고 있다"* 로 읽힌다 —
       실제로 한 번 그렇게 오독했다. `(store_id=%s OR TRUE)` 로 비교를 남겨야 한다.

    두 절이 각각 다른 일을 한다 — 그래서 둘 다 어긋나게 심는다:

    * `sales … AND store_id=%s` — 매출 행
    * `menu_costs … AND (store_id=%s OR store_id IS NULL)` — 매장별 단가(전역 단가 fallback).
      **같은 `menu_id`** 를 두 매장에 다른 단가로 두어야 이 절이 답을 가른다.
    """

    #: 매장 A2 의 커피 단가는 A 의 2,200원이 아니라 500원이다.
    A2_UNIT_COST = 500
    A2_UNITS = 4
    A2_SALES_KRW = 40_000

    def _seed_second_store(self, admin) -> None:
        admin.execute(
            "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
            "VALUES (%s,%s,'A2','STORE_ACTIVE')",
            (_STORE_A2, DB_TENANT_A),
        )
        admin.execute(
            "INSERT INTO menu_costs("
            "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
            "basis_kind,source,source_ref,effective_from,created_at) "
            "VALUES (%s,%s,%s,'m1','coffee-a2',%s,10000,true,'recipe','user_input',"
            "'cred://a2-recipe',%s,%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                _STORE_A2,
                self.A2_UNIT_COST,
                _DAY,
                # A 의 단가행(10:00)보다 **늦게** 만든다. 매장 절이 빠지면 DISTINCT ON 의
                # `created_at DESC` 타이브레이크로 이 행이 이겨 A 의 마진이 바뀐다 —
                # 뮤테이션이 우연이 아니라 결정적으로 발화하도록.
                datetime(2026, 7, 14, 11, tzinfo=UTC),
            ),
        )
        admin.execute(
            "INSERT INTO sales("
            "id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
            "source_row_id,business_date,raw_payload_ref,ingested_at) "
            "VALUES (%s,%s,%s,%s,'m1',%s,%s,%s,'pos',%s,%s,'payload://a2',%s)",
            (
                str(uuid4()),
                DB_TENANT_A,
                _STORE_A2,
                datetime(2026, 7, 14, 9, tzinfo=UTC),
                self.A2_UNITS,
                self.A2_SALES_KRW,
                self.A2_UNITS,
                "provider-secret:a2",
                _DAY,
                datetime(2026, 7, 14, 11, tzinfo=UTC),
            ),
        )

    def test_each_store_reports_only_its_own_sales_and_its_own_unit_cost(self, margin_client):
        client, admin = margin_client
        self._seed_second_store(admin)

        first = _get(client, "owner")
        second = _get(client, "owner-a2", store_id=_STORE_A2)

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        a = first.json()["data"]
        a2 = second.json()["data"]

        # 매장 A — 두 번째 매장이 생기기 전과 **한 숫자도 달라지지 않아야** 한다.
        assert a["total_sales_krw"] == 120_000, (
            "다른 매장의 매출이 이 매장의 마진에 얹혔다 — `sales` 의 매장 절이 무시되고 있다."
        )
        assert a["total_direct_ingredient_cost_krw"] == 67_000, (
            "다른 매장의 단가가 이 매장의 원가로 쓰였다 — `menu_costs` 의 매장 절이 무시되고 있다."
        )
        assert a["total_direct_cost_margin_krw"] == 53_000
        assert {line["menu_id"] for line in a["lines"]} == {"m1", "m2"}

        # 🔒 반대 방향도 본다. 한쪽만 보면 *"항상 A 만 돌려준다"* 는 구현도 통과한다.
        assert a2["total_sales_krw"] == self.A2_SALES_KRW
        assert a2["total_direct_ingredient_cost_krw"] == self.A2_UNIT_COST * self.A2_UNITS
        assert a2["total_direct_cost_margin_krw"] == 38_000
        assert {line["menu_id"] for line in a2["lines"]} == {"m1"}
        assert a2["calculation_status"] == "complete"
