"""P71-F050/F051: 매출 파일 가져오기와 원천 대사가 실제 PostgreSQL·HTTP 경계에서 지켜지는가.

입력 파일은 전부 합성이다. 실제 공급자 내보내기 파일은 쓰지 않는다.
확인하는 것:

1. 미리보기는 아무것도 쓰지 않고, 확정은 원본 바이트·배치·행·`sales`를 한 번에 만든다.
2. 같은 파일을 다시 올려도, 겹치는 파일을 올려도 `sales` 행이 늘지 않는다.
3. 권한: 직원 거절, 감사 역할은 읽기만, 다른 테넌트·다른 매장 거절.
4. 같은 날짜·메뉴가 POS와 파일(또는 수기)로 모두 들어와도 마진이 한 번만 센다.
5. 대사 결과가 일치, 차이, 원천 누락을 구분한다.
"""

from __future__ import annotations

import base64
from datetime import UTC, date, datetime
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.finance import PostgresFinanceService
from src.infrastructure.api.main import create_app
from src.infrastructure.composition.sales_import import build_sales_import_service

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
_DAY = date(2026, 9, 1)
_STORE_C = "cccccccc-3333-3333-3333-333333333333"
HEADER = "business_date,menu_id,units_sold,source_row_id\n"
FILE_ONE = (HEADER + "2026-09-01,americano,3,r1\n2026-09-01,latte,2,r2\n").encode()
FILE_OVERLAP = (HEADER + "2026-09-01,americano,3,r1\n2026-09-02,mocha,4,r9\n").encode()
FILE_WITH_BAD_ROW = (HEADER + "2026-09-01,americano,3,r1\n2026-09-01,latte,zero,r2\n").encode()


@pytest.fixture
def imports(pg_admin, app_conn_factory):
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
        ("owner", DB_TENANT_A, "imp-owner", DB_STORE_A, "owner"),
        ("manager", DB_TENANT_A, "imp-manager", DB_STORE_A, "store_manager"),
        ("auditor", DB_TENANT_A, "imp-auditor", DB_STORE_A, "auditor"),
        ("staff", DB_TENANT_A, "imp-staff", DB_STORE_A, "staff"),
        ("other", DB_TENANT_B, "imp-other", DB_STORE_B, "owner"),
    )
    identities = {}
    for token, tenant_id, actor_id, store_id, role in people:
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, actor_id, store_id, role),
        )
        identities[token] = ProductIdentity(tenant_id, actor_id, role, store_id)
    service = build_sales_import_service(app_conn_factory, clock=lambda: _NOW)
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identities[token],
            finance_service=PostgresFinanceService(
                app_conn_factory, clock=lambda: datetime.now(UTC)
            ),
            sales_import_service=service,
        )
    )
    return client, pg_admin


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _body(raw: bytes, **overrides):
    body = {
        "store_id": DB_STORE_A,
        "source_label": "합성-파일",
        "file_name": "synthetic-sales.csv",
        "content_base64": base64.b64encode(raw).decode(),
    }
    return body | overrides


def _preview(client, raw, token="owner", **overrides):
    return client.post(
        "/v1/finance/sales-imports/preview", headers=_headers(token), json=_body(raw, **overrides)
    )


def _confirm(client, raw, digest=None, token="owner", **overrides):
    if digest is None:
        digest = _preview(client, raw, token, **overrides).json()["approval_digest"]
    return client.post(
        "/v1/finance/sales-imports",
        headers=_headers(token),
        json=_body(raw, approval_digest=digest, **overrides),
    )


def _count(admin, table: str) -> int:
    return admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]


def test_preview_writes_nothing_and_confirm_stores_original_batch_rows_and_sales(imports):
    client, admin = imports

    preview = _preview(client, FILE_ONE)
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["format"]["key"] == "storeos-sales-csv-v1"
    assert data["counts"] == {
        "total": 2,
        "valid": 2,
        "invalid": 0,
        "new": 2,
        "already_imported": 0,
    }
    assert data["can_confirm"] is True and data["file_errors"] == []
    assert [r["state"] for r in data["rows"]] == ["new", "new"]
    assert _count(admin, "sales") == 0 and _count(admin, "sales_file_import_batches") == 0

    confirmed = _confirm(client, FILE_ONE, data["approval_digest"])
    assert confirmed.status_code == 201, confirmed.text
    summary = confirmed.json()
    assert (summary["row_total"], summary["row_applied"], summary["row_invalid"]) == (2, 2, 0)
    assert summary["deduplicated"] is False

    sales = admin.execute(
        "SELECT menu_id,units_sold,qty,source,business_date,amount,idempotency_key,source_row_id "
        "FROM sales ORDER BY menu_id"
    ).fetchall()
    assert [(r["menu_id"], r["units_sold"], r["qty"], r["source"]) for r in sales] == [
        ("americano", 3, 3, "csv"),
        ("latte", 2, 2, "csv"),
    ]
    assert all(r["business_date"] == _DAY and r["amount"] is None for r in sales)
    assert all(r["idempotency_key"].startswith("file-import:") for r in sales)

    batch = admin.execute(
        "SELECT original_file,file_sha256,byte_size,source_label,format_key,basis,created_by "
        "FROM sales_file_import_batches"
    ).fetchone()
    assert bytes(batch["original_file"]) == FILE_ONE, "원본 바이트가 그대로 보존되어야 한다"
    assert batch["byte_size"] == len(FILE_ONE) and batch["basis"] == "sale"
    assert (batch["source_label"], batch["created_by"]) == ("합성-파일", "imp-owner")
    rows = admin.execute(
        "SELECT row_no,status,sale_id FROM sales_file_import_rows ORDER BY row_no"
    ).fetchall()
    assert [(r["row_no"], r["status"]) for r in rows] == [(2, "applied"), (3, "applied")]
    assert all(r["sale_id"] is not None for r in rows)


def test_reuploading_the_same_file_adds_no_rows_and_overlapping_files_skip_known_rows(imports):
    client, admin = imports
    assert _confirm(client, FILE_ONE).status_code == 201

    again = _preview(client, FILE_ONE).json()
    assert again["previous_batch"]["row_applied"] == 2
    assert [r["state"] for r in again["rows"]] == ["already_imported", "already_imported"]

    second = _confirm(client, FILE_ONE)
    assert second.status_code == 200 and second.json()["deduplicated"] is True
    assert _count(admin, "sales") == 2 and _count(admin, "sales_file_import_batches") == 1

    overlap = _confirm(client, FILE_OVERLAP)
    assert overlap.status_code == 201, overlap.text
    body = overlap.json()
    assert (body["row_applied"], body["row_skipped_existing"]) == (1, 1)
    assert _count(admin, "sales") == 3
    statuses = admin.execute(
        "SELECT status FROM sales_file_import_rows r JOIN sales_file_import_batches b "
        "ON b.id=r.batch_id WHERE b.file_sha256=%s ORDER BY row_no",
        (body["file_sha256"],),
    ).fetchall()
    assert [r["status"] for r in statuses] == ["skipped_existing", "applied"]


def test_invalid_rows_block_confirmation_unless_the_owner_chooses_to_skip_them(imports):
    client, admin = imports
    preview = _preview(client, FILE_WITH_BAD_ROW).json()
    assert preview["counts"]["invalid"] == 1 and preview["can_confirm"] is False
    assert preview["can_confirm_valid_rows_only"] is True
    assert preview["rows"][1]["error_codes"] == ["units_invalid"]

    blocked = _confirm(client, FILE_WITH_BAD_ROW, preview["approval_digest"])
    assert blocked.status_code == 422
    assert _count(admin, "sales") == 0 and _count(admin, "sales_file_import_batches") == 0

    accepted = _confirm(
        client, FILE_WITH_BAD_ROW, preview["approval_digest"], accept_invalid_rows=True
    )
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["accepted_invalid_rows"] is True
    assert _count(admin, "sales") == 1
    invalid = admin.execute(
        "SELECT status,error_codes,sale_id FROM sales_file_import_rows WHERE row_no=3"
    ).fetchone()
    assert (invalid["status"], invalid["error_codes"], invalid["sale_id"]) == (
        "invalid",
        ["units_invalid"],
        None,
    )


def test_confirm_with_a_digest_for_a_different_file_is_a_conflict(imports):
    client, admin = imports
    digest = _preview(client, FILE_ONE).json()["approval_digest"]
    changed = _confirm(client, FILE_OVERLAP, digest)
    assert changed.status_code == 409
    assert _count(admin, "sales") == 0


def test_unknown_columns_need_a_mapping_and_a_mapping_makes_the_file_importable(imports):
    client, admin = imports
    raw = "날짜,상품,수량\n2026-09-01,americano,3\n".encode()
    preview = _preview(client, raw).json()
    assert preview["can_confirm"] is False and "mapping_required" in preview["file_errors"]
    assert preview["headers"] == ["날짜", "상품", "수량"]
    assert _confirm(client, raw, preview["approval_digest"]).status_code == 422

    mapping = {"business_date": "날짜", "menu_id": "상품", "units_sold": "수량"}
    mapped = _preview(client, raw, column_mapping=mapping).json()
    assert mapped["can_confirm"] is True and mapped["format"]["status"] == "custom"
    assert mapped["identity_basis"] == "content"
    done = _confirm(client, raw, mapped["approval_digest"], column_mapping=mapping)
    assert done.status_code == 201, done.text
    assert _count(admin, "sales") == 1
    stored = admin.execute("SELECT column_mapping,identity_basis FROM sales_file_import_batches")
    row = stored.fetchone()
    assert row["column_mapping"] == mapping and row["identity_basis"] == "content"


def test_history_and_detail_are_scoped_and_readable_by_auditors(imports):
    client, _ = imports
    batch_id = _confirm(client, FILE_ONE).json()["batch_id"]

    listed = client.get(
        "/v1/finance/sales-imports", headers=_headers("auditor"), params={"store_id": DB_STORE_A}
    )
    assert listed.status_code == 200
    assert [item["batch_id"] for item in listed.json()["items"]] == [batch_id]
    detail = client.get(f"/v1/finance/sales-imports/{batch_id}", headers=_headers("auditor"))
    assert detail.status_code == 200
    assert [r["status"] for r in detail.json()["rows"]] == ["applied", "applied"]
    assert "original_file" not in detail.text and "content_base64" not in detail.text

    assert (
        client.get(f"/v1/finance/sales-imports/{uuid4()}", headers=_headers("owner")).status_code
        == 404
    )
    assert (
        client.get(f"/v1/finance/sales-imports/{batch_id}", headers=_headers("other")).status_code
        == 404
    )


@pytest.mark.security
def test_only_managers_import_and_scope_is_enforced(imports):
    client, admin = imports
    for token in ("staff", "auditor"):
        assert _preview(client, FILE_ONE, token).status_code == 403
        assert _confirm(client, FILE_ONE, "0" * 64, token).status_code == 403
    assert _preview(client, FILE_ONE, "manager").status_code == 200
    # 다른 테넌트의 매장, 같은 테넌트이지만 신원 범위 밖의 매장.
    assert _preview(client, FILE_ONE, "other").status_code == 403
    assert _preview(client, FILE_ONE, "owner", store_id=DB_STORE_B).status_code == 403
    assert _preview(client, FILE_ONE, "manager", store_id=_STORE_C).status_code == 403
    assert (
        client.get(
            "/v1/finance/sales-imports", headers=_headers("staff"), params={"store_id": DB_STORE_A}
        ).status_code
        == 403
    )
    assert _count(admin, "sales") == 0 and _count(admin, "sales_file_import_batches") == 0


@pytest.mark.security
def test_rows_are_tenant_isolated_append_only_and_cascade_with_their_batch(
    imports, app_conn_factory
):
    client, admin = imports
    assert _confirm(client, FILE_ONE).status_code == 201
    with app_conn_factory() as conn:
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (DB_TENANT_B,))
        seen = conn.execute("SELECT count(*) FROM sales_file_import_batches").fetchone()[0]
        assert seen == 0, "다른 테넌트에게 배치가 보인다"
        conn.rollback()
    with pytest.raises(psycopg.Error):
        admin.execute("UPDATE sales_file_import_batches SET source_label='x'")
    with pytest.raises(psycopg.Error):
        admin.execute("UPDATE sales_file_import_rows SET menu_id='x'")
    admin.execute("DELETE FROM sales_file_import_batches")
    assert _count(admin, "sales_file_import_rows") == 0, "배치를 지우면 행도 함께 지워져야 한다"
    assert _count(admin, "sales") == 2, "배치 이력을 지워도 판매 행은 파기 절차가 따로 다룬다"


def _insert_cost(admin, menu_id: str, price: int, cost: int) -> None:
    admin.execute(
        "INSERT INTO menu_costs("
        "id,tenant_id,store_id,menu_id,name,unit_cost_krw,sell_price_krw,priced,"
        "basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,true,'menu_cost','user_input','test',%s,%s)",
        (str(uuid4()), DB_TENANT_A, DB_STORE_A, menu_id, menu_id, cost, price, _DAY, _NOW),
    )


def _insert_sale(admin, menu_id: str, units: int, source: str) -> None:
    admin.execute(
        "INSERT INTO sales(id,tenant_id,store_id,sold_at,menu_id,qty,units_sold,source,"
        "source_row_id,business_date,ingested_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            _NOW,
            menu_id,
            units,
            units,
            source,
            f"seed:{uuid4()}",
            _DAY,
            _NOW,
        ),
    )


def _margin_sales(client, token="owner") -> dict:
    response = client.get(
        "/v1/finance/margins",
        headers=_headers(token),
        params={"store_id": DB_STORE_A, "date": _DAY.isoformat()},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_the_same_menu_from_pos_and_a_file_is_counted_once_in_the_margin(imports):
    client, admin = imports
    _insert_cost(admin, "americano", price=1000, cost=400)
    _insert_cost(admin, "latte", price=2000, cost=800)
    _insert_sale(admin, "americano", 5, "tossplace")
    raw = (HEADER + "2026-09-01,americano,5,r1\n2026-09-01,latte,2,r2\n").encode()
    assert _confirm(client, raw).status_code == 201

    data = _margin_sales(client)
    by_menu = {line["menu_id"]: line["units_sold"] for line in data["lines"]}
    # americano 는 POS 5개만, latte 는 POS가 없으므로 파일의 2개. 이중 집계면 americano 가 10개다.
    assert by_menu == {"americano": 5, "latte": 2}
    assert data["total_sales_krw"] == 5 * 1000 + 2 * 2000
    # 가져온 행은 지워지지 않고 대사에 남는다.
    assert _count(admin, "sales") == 3


def test_a_file_outranks_manual_entry_for_the_same_menu_and_day(imports):
    client, admin = imports
    _insert_cost(admin, "americano", price=1000, cost=400)
    _insert_sale(admin, "americano", 9, "user_input")
    assert _confirm(client, (HEADER + "2026-09-01,americano,4,r1\n").encode()).status_code == 201
    lines = _margin_sales(client)["lines"]
    assert [(line["menu_id"], line["units_sold"]) for line in lines] == [("americano", 4)]


def test_reconciliation_reports_match_difference_and_missing_source(imports):
    client, admin = imports
    _insert_sale(admin, "americano", 5, "tossplace")
    _insert_sale(admin, "latte", 2, "tossplace")
    _insert_sale(admin, "tea", 1, "tossplace")
    raw = (HEADER + "2026-09-01,americano,5,r1\n2026-09-01,latte,3,r2\n").encode()
    assert _confirm(client, raw).status_code == 201

    response = client.get(
        "/v1/finance/sales-reconciliation",
        headers=_headers("owner"),
        params={"store_id": DB_STORE_A, "date_from": "2026-09-01", "date_to": "2026-09-02"},
    )
    assert response.status_code == 200, response.text
    (day,) = response.json()["days"]
    assert day["business_date"] == "2026-09-01" and day["status"] == "difference"
    assert day["kinds_present"] == ["pos", "file_import"]
    by_menu = {menu["menu_id"]: menu for menu in day["menus"]}
    assert by_menu["americano"]["status"] == "match"
    assert by_menu["latte"]["status"] == "difference" and by_menu["latte"]["units_spread"] == 1
    assert by_menu["tea"]["status"] == "missing_in_source"
    assert by_menu["tea"]["missing_kinds"] == ["file_import"]
    assert day["counted_units_total"] == 5 + 2 + 1, (
        "POS가 우선이므로 파일의 3개는 집계에 들지 않는다"
    )
    assert response.json()["semantics"]["pos"]["rank"] == 1
    assert response.json()["semantics"]["file_import"]["basis"] == "sale"


@pytest.mark.security
def test_reconciliation_enforces_role_scope_and_range(imports):
    client, _ = imports
    params = {"store_id": DB_STORE_A, "date_from": "2026-09-01", "date_to": "2026-09-02"}
    assert (
        client.get(
            "/v1/finance/sales-reconciliation", headers=_headers("auditor"), params=params
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/v1/finance/sales-reconciliation", headers=_headers("staff"), params=params
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/finance/sales-reconciliation", headers=_headers("other"), params=params
        ).status_code
        == 403
    )
    too_long = params | {"date_from": "2026-01-01"}
    assert (
        client.get(
            "/v1/finance/sales-reconciliation", headers=_headers("owner"), params=too_long
        ).status_code
        == 422
    )


def test_format_list_is_honest_about_unverified_and_unsupported_formats(imports):
    client, _ = imports
    response = client.get("/v1/finance/sales-imports/formats", headers=_headers("owner"))
    assert response.status_code == 200
    by_key = {item["key"]: item for item in response.json()["formats"]}
    assert by_key["storeos-sales-csv-v1"]["status"] == "verified"
    assert by_key["tossplace-local-contract-draft-v1"]["status"] == "draft"
    assert by_key["smartstore-payout-export"]["supported"] is False
    assert by_key["smartstore-payout-export"]["status"] == "needs_sample"
