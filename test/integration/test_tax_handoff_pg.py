"""P71-F027: 세무 담당자 전달 파일이 실제 PostgreSQL·HTTP 경계에서 화면과 같은 숫자를 내는가.

입력은 모두 합성이다. 확인하는 것:

1. 파일의 기간 매출·직접 재료비·변동비 합계가 같은 기간 마진 화면(`/v1/finance/margins`)의
   일별 합계의 합과 같다. 같은 날 같은 메뉴가 여러 원천(수기, 파일)으로 들어와도 화면과 같이
   한 번만 센다(P71-F051).
2. 원가 없는 메뉴, 판매 기록이 없는 날, 금액이 다른 기록은 0원으로 채워지지 않고 점검 행으로 남는다.
3. 입고 기록은 발주 제안의 단가로 매입 행이 되고, 고정비 설정은 한 줄로 담긴다.
4. 권한: 직원 거절, 감사 역할은 읽기 가능, 다른 테넌트·다른 매장 거절. 미래 날짜와 62일 초과는 거절.
5. 파일 내려받기의 해시가 미리보기의 해시와 같다. 어디에도 쓰지 않는다.
"""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.services.tax_handoff import CSV_HEADER
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app
from src.infrastructure.composition.tax_handoff import build_tax_handoff_service

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
_START = date(2026, 9, 1)
_END = date(2026, 9, 3)
_STORE_C = "cccccccc-3333-3333-3333-333333333333"


@pytest.fixture
def world(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) VALUES "
        "(%s,%s,'A','STORE_ACTIVE'),(%s,%s,'C','STORE_ACTIVE'),(%s,%s,'B','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A, _STORE_C, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant_id),
        )
    people = (
        ("owner", DB_TENANT_A, "tax-owner", DB_STORE_A, "owner"),
        ("manager", DB_TENANT_A, "tax-manager", DB_STORE_A, "store_manager"),
        ("auditor", DB_TENANT_A, "tax-auditor", DB_STORE_A, "auditor"),
        ("staff", DB_TENANT_A, "tax-staff", DB_STORE_A, "staff"),
        ("other", DB_TENANT_B, "tax-other", DB_STORE_B, "owner"),
    )
    identities = {}
    for token, tenant_id, actor_id, store_id, role in people:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
        identities[token] = ProductIdentity(tenant_id, actor_id, role, store_id)
    finance = PostgresFinanceService(app_conn_factory, clock=lambda: _NOW)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            finance_service=finance,
            internal_operations_service=PostgresInternalOperationsService(app_conn_factory),
            tax_handoff_service=build_tax_handoff_service(app_conn_factory, clock=lambda: _NOW),
        )
    )
    return client, pg_admin


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _cost(admin, menu_id: str, price: int, cost: int) -> None:
    admin.execute(
        "INSERT INTO menu_costs("
        "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
        "basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,true,'menu_cost','user_input','test',%s,%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, menu_id, menu_id, cost, price, _START, _NOW),
    )


def _variable_cost(admin, menu_id: str, packaging: int, supplies: int, other: int) -> None:
    admin.execute(
        "INSERT INTO menu_variable_costs(id,tenant_id,store_id,menu_id,packaging_krw,"
        "supplies_krw,other_krw,effective_from,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, menu_id, packaging, supplies, other, _START, _NOW),
    )


def _sale(admin, day: date, menu_id: str, units: int, source: str, amount: int | None = None):
    admin.execute(
        "INSERT INTO sales(id,tenant_id,store_id,sold_at,menu_id,qty,units_sold,amount,source,"
        "source_row_id,business_date,ingested_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _NOW,
            menu_id,
            units,
            units,
            amount,
            source,
            f"seed:{uuid4()}",
            day,
            _NOW,
        ),
    )


def _seed_period(admin) -> None:
    _cost(admin, "americano", 4500, 1000)
    _cost(admin, "latte", 5000, 1500)
    _variable_cost(admin, "latte", 100, 50, 0)
    # 1일: 같은 메뉴가 수기와 파일로 모두 들어온다(파일이 우선이므로 2잔만 센다). 원가 없는 모카.
    _sale(admin, _START, "americano", 3, "user_input")
    _sale(admin, _START, "americano", 2, "csv")
    _sale(admin, _START, "latte", 2, "user_input", amount=10_500)
    _sale(admin, _START, "mocha", 4, "user_input")
    # 2일: 금액이 없는 기록.
    _sale(admin, _START + timedelta(days=1), "americano", 1, "user_input")
    # 3일: 판매 기록 없음.
    admin.execute(
        "INSERT INTO store_fixed_costs(id,tenant_id,store_id,monthly_fixed_cost_krw,"
        "operating_days_per_month,effective_from,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, 3_000_000, 26, date(2026, 8, 1), _NOW),
    )


def _params(**overrides):
    return {
        "store_id": DB_STORE_A,
        "period_start": _START.isoformat(),
        "period_end": _END.isoformat(),
    } | overrides


def _margin(client, day: date) -> dict:
    response = client.get(
        "/v1/finance/margins",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A, "date": day.isoformat()},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _csv_rows(client, **params):
    response = client.get("/v1/finance/tax-handoff/file", headers=_headers("owner"), params=params)
    assert response.status_code == 200, response.text
    text = response.content.decode("utf-8-sig")
    return response, list(csv.reader(io.StringIO(text, newline="")))


def _count(admin, table: str) -> int:
    return admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def test_period_totals_equal_the_sum_of_the_daily_margin_screens(world):
    client, admin = world
    _seed_period(admin)

    days = [_margin(client, _START + timedelta(days=offset)) for offset in range(3)]
    screen_sales = sum(day["total_sales_krw"] or 0 for day in days)
    screen_cost = sum(day["total_direct_ingredient_cost_krw"] or 0 for day in days)
    screen_variable = sum(
        (day["contribution"] or {}).get("total_variable_cost_krw", 0) for day in days
    )
    assert screen_sales == 4500 * 2 + 5000 * 2 + 4500 * 1, "화면 값이 예상과 다르면 시드가 틀렸다"

    response = client.get("/v1/finance/tax-handoff", headers=_headers("owner"), params=_params())
    assert response.status_code == 200, response.text
    body = response.json()
    totals = body["totals"]
    assert totals["sales_krw"] == screen_sales
    assert totals["direct_ingredient_cost_krw"] == screen_cost
    assert totals["variable_cost_krw"] == screen_variable == 150 * 2
    assert totals["day_count"] == 3 and totals["days_with_sales"] == 2
    assert body["professional_review_done"] is False and body["external_effect_count"] == 0


def test_csv_rows_carry_the_same_amounts_and_flag_what_is_missing(world):
    client, admin = world
    _seed_period(admin)
    _, rows = _csv_rows(client, **_params())

    assert tuple(rows[0]) == CSV_HEADER
    section, amount = CSV_HEADER.index("구분"), CSV_HEADER.index("금액_원")
    sales = [int(row[amount]) for row in rows[1:] if row[section] == "매출"]
    assert sum(sales) == 4500 * 2 + 5000 * 2 + 4500 * 1
    check_text = " ".join(" ".join(row) for row in rows[1:] if row[section] == "점검")
    assert "mocha" in check_text, "원가 없는 메뉴가 점검 행에 없다"
    assert "2026-09-03" in check_text and "매출 기록 없음" in check_text
    assert "기록된 결제 금액 합계" in check_text
    assert "입고 기록 없음" in check_text
    assert any(row[section] == "안내" for row in rows[1:])
    # 점검 행은 금액 열을 비워 두므로 합계 열이 섞이지 않는다.
    assert all(row[amount] == "" for row in rows[1:] if row[section] in {"점검", "안내"})


def test_download_hash_matches_the_preview_hash_and_file_is_excel_friendly(world):
    client, admin = world
    _seed_period(admin)
    preview = client.get("/v1/finance/tax-handoff", headers=_headers("owner"), params=_params())
    response = client.get(
        "/v1/finance/tax-handoff/file", headers=_headers("owner"), params=_params()
    )
    assert response.status_code == 200
    assert response.content.startswith(b"\xef\xbb\xbf")
    digest = hashlib.sha256(response.content).hexdigest()
    assert digest == preview.json()["content_sha256"] == response.headers["X-Content-SHA256"]
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"


def test_arrivals_become_purchase_rows_with_the_proposal_unit_cost(world):
    client, admin = world
    _seed_period(admin)
    policy = client.put(
        "/v1/inventory/policies/beans",
        headers=_headers("owner"),
        json={
            "storeId": DB_STORE_A,
            "expectedVersion": 0,
            "unit": "kg",
            "targetCoverDays": 3,
            "safetyStockUnits": 1,
            "leadTimeDays": 2,
            "packSize": 4,
            "minOrderQty": 6,
            "supplierId": "supplier-a",
            "idempotencyKey": "tax:policy:beans",
        },
    )
    assert policy.status_code == 200, policy.text
    created = client.post(
        "/v1/ops/order-recommendations",
        headers=_headers("manager"),
        json={
            "storeId": DB_STORE_A,
            "sku": "beans",
            "name": "원두",
            "onHandUnits": 4,
            "dailyUsageUnits": 2,
            "unitCostKrw": 1000,
            "leadTimeDays": 2,
            "targetCoverDays": 3,
            "asOf": "2026-09-01",
            "idempotencyKey": "tax:proposal:beans",
        },
    )
    assert created.status_code == 201, created.text
    proposal_id = created.json()["item"]["proposal_id"]
    attestation = client.post(
        f"/v1/order-proposals/{proposal_id}/manual-order-attestations",
        headers=_headers("owner"),
        json={
            "proposalVersion": 1,
            "orderedAt": "2026-09-01T10:00:00+09:00",
            "reference": "phone-order-1",
            "editedLines": [],
            "idempotencyKey": "tax:attest:1",
        },
    )
    assert attestation.status_code == 201, attestation.text
    arrival = client.post(
        f"/v1/order-proposals/{proposal_id}/arrival-events",
        headers=_headers("manager"),
        json={
            "proposalVersion": 1,
            "arrivedAt": "2026-09-02T09:00:00+09:00",
            "eventType": "received",
            "evidenceRef": "manual:delivery-note:1",
            "receivedLines": [{"sku": "beans", "unit": "kg", "quantity": 8}],
            "idempotencyKey": "tax:arrival:1",
        },
    )
    assert arrival.status_code == 201, arrival.text

    body = client.get("/v1/finance/tax-handoff", headers=_headers("owner"), params=_params()).json()
    assert body["totals"]["purchase_krw"] == 8 * 1000
    assert body["totals"]["purchase_line_count"] == 1
    assert "no_purchase_records" not in {gap["code"] for gap in body["gaps"]}
    _, rows = _csv_rows(client, **_params())
    purchase = [row for row in rows[1:] if row[CSV_HEADER.index("구분")] == "매입"]
    assert len(purchase) == 1
    assert purchase[0][0] == "2026-09-02" and purchase[0][CSV_HEADER.index("금액_원")] == "8000"
    assert "manual:delivery-note:1" in purchase[0][CSV_HEADER.index("근거")]
    assert "공급자 청구서" in purchase[0][CSV_HEADER.index("산정_기준")]


def test_fixed_cost_is_one_row_and_a_missing_setting_is_reported(world):
    client, admin = world
    _seed_period(admin)
    body = client.get("/v1/finance/tax-handoff", headers=_headers("owner"), params=_params()).json()
    assert "fixed_cost_not_set" not in {gap["code"] for gap in body["gaps"]}
    _, rows = _csv_rows(client, **_params())
    fixed = [row for row in rows[1:] if row[CSV_HEADER.index("항목")] == "월 고정비 설정값"]
    assert len(fixed) == 1 and fixed[0][CSV_HEADER.index("금액_원")] == "3000000"

    admin.execute("DELETE FROM store_fixed_costs")
    body = client.get("/v1/finance/tax-handoff", headers=_headers("owner"), params=_params()).json()
    assert "fixed_cost_not_set" in {gap["code"] for gap in body["gaps"]}


def test_recorded_amount_that_differs_from_the_price_basis_is_reported_not_merged(world):
    client, admin = world
    _seed_period(admin)
    body = client.get("/v1/finance/tax-handoff", headers=_headers("owner"), params=_params()).json()
    codes = {gap["code"] for gap in body["gaps"]}
    # 1일: 라떼 기록 금액 10,500원, 판매가 기준 매출은 9,000(아메리카노 2잔) + 10,000원이다.
    assert "sales_amount_differs:2026-09-01" in codes
    assert "menu_not_priced:mocha" in codes
    assert "no_sales_day:2026-09-03" in codes
    assert body["totals"]["observed_amount_krw"] == 10_500
    assert body["totals"]["sales_krw"] != body["totals"]["observed_amount_krw"]


@pytest.mark.security
def test_roles_scope_and_period_rules(world):
    client, admin = world
    _seed_period(admin)
    for token in ("staff", "other"):
        for path in ("/v1/finance/tax-handoff", "/v1/finance/tax-handoff/file"):
            assert client.get(path, headers=_headers(token), params=_params()).status_code == 403
    for token in ("owner", "manager", "auditor"):
        assert (
            client.get(
                "/v1/finance/tax-handoff", headers=_headers(token), params=_params()
            ).status_code
            == 200
        )
    # 신원 범위 밖의 매장과 다른 테넌트의 매장.
    for store in (_STORE_C, DB_STORE_B):
        assert (
            client.get(
                "/v1/finance/tax-handoff",
                headers=_headers("manager"),
                params=_params(store_id=store),
            ).status_code
            == 403
        )
    assert client.get("/v1/finance/tax-handoff", params=_params()).status_code in {401, 403}
    # 기간 규칙: 거꾸로, 미래, 63일.
    reversed_period = _params(period_start="2026-09-03", period_end="2026-09-01")
    future = _params(period_start="2026-10-09", period_end="2026-10-12")
    long_period = _params(period_start="2026-08-01", period_end="2026-10-02")
    for bad in (reversed_period, future, long_period):
        response = client.get("/v1/finance/tax-handoff", headers=_headers("owner"), params=bad)
        assert response.status_code == 422, (bad, response.text)


def test_building_the_file_writes_nothing(world):
    client, admin = world
    _seed_period(admin)
    tables = ("sales", "menu_costs", "order_proposal_exports", "manager_cases")
    before = {table: _count(admin, table) for table in tables}
    assert (
        client.get(
            "/v1/finance/tax-handoff/file", headers=_headers("owner"), params=_params()
        ).status_code
        == 200
    )
    assert {table: _count(admin, table) for table in tables} == before


def test_user_text_is_neutralized_in_the_downloaded_file(world):
    client, admin = world
    _cost(admin, '=cmd|"/c calc"!A1', 4000, 1000)
    admin.execute("UPDATE menu_costs SET name=%s", ('=HYPERLINK("http://example.invalid","x")',))
    _sale(admin, _START, '=cmd|"/c calc"!A1', 1, "user_input")
    _, rows = _csv_rows(client, **_params())
    for row in rows:
        for cell in row:
            assert not cell.startswith(("=", "+", "-", "@", "\t")), cell
