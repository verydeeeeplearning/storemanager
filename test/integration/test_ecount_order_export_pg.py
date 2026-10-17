"""P71-F034: 발주안의 이카운트 입력용 CSV 내보내기가 PostgreSQL·HTTP 경계에서 지켜지는가.

입력은 합성이다. 이카운트의 실제 양식은 확인할 수 없으므로 기본 열 이름은 추정값이다. 확인하는 것:

1. `format=ecount_csv`가 기존 내보내기와 같은 기록(`order_proposal_exports`)을 남기고, 외부 주문은
   하지 않는다(`external_order_performed=false`, 효과 범위 `PROPOSAL_ONLY`).
2. 기본 열 이름은 `assumed`, 점주가 바꾸면 `custom`이고 파일 머리글이 그대로 바뀐다.
3. 잘못된 열 설정과, 다른 형식에 붙은 열 설정은 422이며 아무것도 기록하지 않는다.
4. 기존 `csv`/`text` 내보내기는 그대로다.
5. 권한과 매장 범위는 기존 내보내기와 같다.
"""

from __future__ import annotations

import csv
import io
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.value_objects.ecount_files import DEFAULT_ORDER_HEADERS
from src.infrastructure.api.internal_operations import PostgresInternalOperationsService
from src.infrastructure.api.main import create_app

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration


@pytest.fixture
def world(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'A1'),(%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant_id),
        )
    identities = {}
    for token, tenant_id, actor_id, store_id, role in (
        ("owner", DB_TENANT_A, "ec-owner", DB_STORE_A, "owner"),
        ("manager", DB_TENANT_A, "ec-manager", DB_STORE_A, "store_manager"),
        ("staff", DB_TENANT_A, "ec-staff", DB_STORE_A, "staff"),
        ("other", DB_TENANT_B, "ec-other", DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
        identities[token] = ProductIdentity(tenant_id, actor_id, role, store_id)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            internal_operations_service=PostgresInternalOperationsService(app_conn_factory),
        )
    )
    return client, pg_admin


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _proposal(client) -> str:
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
            "idempotencyKey": "ec:policy:beans",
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
            "asOf": "2026-07-14",
            "idempotencyKey": "ec:proposal:beans",
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["item"]["proposal_id"]


def _export(client, proposal_id, token="owner", key=None, **body):
    payload = {
        "proposalVersion": 1,
        "format": "ecount_csv",
        "idempotencyKey": key or f"ec:{uuid4()}",
    }
    return client.post(
        f"/v1/order-proposals/{proposal_id}/export", headers=_headers(token), json=payload | body
    )


def _count(admin, table: str) -> int:
    return admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def test_ecount_export_uses_assumed_headers_and_records_a_proposal_only_export(world):
    client, admin = world
    proposal_id = _proposal(client)
    response = _export(client, proposal_id)
    assert response.status_code == 201, response.text
    item = response.json()["item"]
    assert item["format"] == "ecount_csv" and item["header_basis"] == "assumed"
    assert item["external_order_performed"] is False
    assert item["effect_capability"] == "PROPOSAL_ONLY"
    rows = list(csv.reader(io.StringIO(item["content"], newline="")))
    assert rows[0] == list(DEFAULT_ORDER_HEADERS.values())
    assert rows[1][2:5] == ["beans", "8", "kg"] and rows[1][1] == "supplier-a"
    assert rows[1][5] == "1000" and rows[1][6] == "8000"
    stored = admin.execute(
        "SELECT format,artifact_content,artifact_hash,external_order_performed "
        "FROM order_proposal_exports"
    ).fetchone()
    assert stored["format"] == "ecount_csv" and stored["artifact_content"] == item["content"]
    assert stored["artifact_hash"] == item["artifact_hash"]
    assert stored["external_order_performed"] is False


def test_custom_column_names_change_the_file_and_are_marked_custom(world):
    client, _ = world
    proposal_id = _proposal(client)
    columns = [
        {"field": "item_code", "header": "자재코드"},
        {"field": "quantity", "header": "주문수량"},
        {"field": "unit_price_krw", "header": "매입단가"},
    ]
    item = _export(client, proposal_id, ecountColumns=columns).json()["item"]
    assert item["header_basis"] == "custom"
    rows = list(csv.reader(io.StringIO(item["content"], newline="")))
    assert rows == [["자재코드", "주문수량", "매입단가"], ["beans", "8", "1000"]]


def test_invalid_column_settings_and_misplaced_settings_are_rejected_without_a_record(world):
    client, admin = world
    proposal_id = _proposal(client)
    bad_sets = [
        [{"field": "item_code", "header": ""}],
        [{"field": "nope", "header": "x"}],
        [{"field": "item_code", "header": "a"}, {"field": "quantity", "header": "A"}],
        [{"field": "item_code", "header": "a", "extra": "1"}],
    ]
    for columns in bad_sets:
        response = _export(client, proposal_id, ecountColumns=columns)
        assert response.status_code == 422, (columns, response.text)
    misplaced = _export(
        client, proposal_id, format="csv", ecountColumns=[{"field": "item_code", "header": "a"}]
    )
    assert misplaced.status_code == 422
    assert _count(admin, "order_proposal_exports") == 0


def test_existing_formats_are_unchanged(world):
    client, admin = world
    proposal_id = _proposal(client)
    csv_item = _export(client, proposal_id, format="csv").json()["item"]
    assert csv_item["content"].splitlines()[0] == "sku,unit,quantity,unit_cost_krw,total_krw"
    assert "header_basis" not in csv_item
    text_item = _export(client, proposal_id, format="text").json()["item"]
    assert text_item["content"] == "beans 8 kg"
    assert _count(admin, "order_proposal_exports") == 2


def test_formula_text_in_the_sku_is_neutralized_in_the_ecount_file(world):
    client, admin = world
    proposal_id = _proposal(client)
    admin.execute("ALTER TABLE order_proposal_versions DISABLE TRIGGER USER")
    admin.execute(
        "UPDATE order_proposal_versions SET item_lines = jsonb_set(item_lines, '{0,sku}', "
        "to_jsonb(%s::text))",
        ("=cmd|' /C calc'!A0",),
    )
    admin.execute("ALTER TABLE order_proposal_versions ENABLE TRIGGER USER")
    item = _export(client, proposal_id).json()["item"]
    rows = list(csv.reader(io.StringIO(item["content"], newline="")))
    assert rows[1][2].startswith("'=")


@pytest.mark.security
def test_roles_scope_and_replay_follow_the_existing_export_rules(world):
    client, admin = world
    proposal_id = _proposal(client)
    assert _export(client, proposal_id, token="staff").status_code == 403
    assert _export(client, proposal_id, token="other").status_code in {403, 404, 422}
    assert _count(admin, "order_proposal_exports") == 0
    first = _export(client, proposal_id, token="manager", key="ec:replay")
    assert first.status_code == 201
    again = _export(client, proposal_id, token="manager", key="ec:replay")
    assert again.status_code == 409
    assert _count(admin, "order_proposal_exports") == 1
