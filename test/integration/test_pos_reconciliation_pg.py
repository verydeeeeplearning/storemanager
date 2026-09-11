"""POS-04 reconciliation API over the real webhook/sales ledger."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.pos_reconciliation import (
    PostgresPosReconciliationService,
)

from test.conftest import DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 9, 10, 12, tzinfo=UTC)
_DAY = date(2026, 9, 10)
_OWNER = "pos-reconciliation-owner"
_MANAGER = "pos-reconciliation-manager"


def _event(
    admin,
    *,
    event_id: str,
    payload_ref: str,
    status: str,
    row_count: int = 1,
) -> None:
    admin.execute(
        "INSERT INTO pos_webhook_events("
        "id,tenant_id,store_id,provider,provider_event_id,signature_verified,payload_ref,"
        "quality_score,row_count,downstream_status,received_at) "
        "VALUES (%s,%s,%s,'tossplace',%s,true,%s,%s,%s,%s,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            DB_STORE_A,
            event_id,
            payload_ref,
            1.0 if status == "ready" else 0.25,
            row_count,
            status,
            _NOW,
        ),
    )


def _sale(
    admin,
    *,
    sale_id: str,
    menu_id: str,
    units: int,
    payload_ref: str,
    source: str = "tossplace",
) -> None:
    admin.execute(
        "INSERT INTO sales("
        "id,tenant_id,store_id,sold_at,menu_id,qty,units_sold,amount,source,source_row_id,"
        "business_date,raw_payload_ref,ingested_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            sale_id,
            DB_TENANT_A,
            DB_STORE_A,
            _NOW,
            menu_id,
            units,
            units,
            units * 1000,
            source,
            f"provider:{sale_id}",
            _DAY,
            payload_ref,
            _NOW,
        ),
    )


@pytest.fixture
def reconciliation_client(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'POS reconciliation')", (DB_TENANT_A,)
    )
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name,onboarding_state) "
        "VALUES (%s,%s,'POS store','STORE_ACTIVE')",
        (DB_STORE_A, DB_TENANT_A),
    )
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active'),(%s,%s,%s,%s,'store_manager','active')",
        (
            str(uuid4()),
            DB_TENANT_A,
            _OWNER,
            DB_STORE_A,
            str(uuid4()),
            DB_TENANT_A,
            _MANAGER,
            DB_STORE_A,
        ),
    )
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
    }
    service = PostgresPosReconciliationService(app_conn_factory, clock=lambda: _NOW)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        pos_reconciliation_service=service,
    )
    return TestClient(app), pg_admin


def _headers(token: str = "owner") -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _body(
    *,
    event_id: str,
    kind: str = "correction",
    key: str = "pos-reconciliation:1",
    rows: list[dict] | None = None,
) -> dict:
    body = {
        "storeId": DB_STORE_A,
        "provider": "tossplace",
        "providerEventId": event_id,
        "operationKind": kind,
        "evidenceRef": "evidence://operator/pos-1",
        "reason": "원천 자료와 대조한 보정",
        "idempotencyKey": key,
    }
    if rows is not None:
        body["rows"] = rows
    return body


def test_ready_replay_is_noop_and_is_idempotent(reconciliation_client):
    client, admin = reconciliation_client
    payload_ref = "payload://reconciliation/ready"
    sale_id = "71000000-0000-4000-8000-000000000001"
    _event(admin, event_id="ready-event", payload_ref=payload_ref, status="ready")
    _sale(admin, sale_id=sale_id, menu_id="americano", units=2, payload_ref=payload_ref)

    body = _body(
        event_id="ready-event",
        rows=[
            {
                "originalSaleId": sale_id,
                "menuId": "americano",
                "unitsSold": 2,
                "businessDate": _DAY.isoformat(),
            }
        ],
    )
    first = client.post("/v1/pos/reconciliation", headers=_headers(), json=body)
    second = client.post("/v1/pos/reconciliation", headers=_headers(), json=body)

    assert first.status_code == 201, first.text
    assert first.json()["item"]["status"] == "already_ready"
    assert first.json()["item"]["correctedSaleIds"] == []
    assert second.status_code == 200
    assert second.json()["item"]["deduplicated"] is True
    assert admin.execute("SELECT count(*) FROM sales").fetchone()["count"] == 1
    assert (
        admin.execute(
            "SELECT count(*) FROM pos_reconciliation_operations "
            "WHERE provider_event_id='ready-event'"
        ).fetchone()["count"]
        == 1
    )


def test_pending_event_is_visible_but_never_reprocessed(reconciliation_client):
    client, admin = reconciliation_client
    _event(
        admin,
        event_id="pending-event",
        payload_ref="payload://reconciliation/pending",
        status="pending",
        row_count=0,
    )

    response = client.post(
        "/v1/pos/reconciliation",
        headers=_headers(),
        json=_body(event_id="pending-event", kind="backfill"),
    )
    assert response.status_code == 201, response.text
    assert response.json()["item"]["status"] == "awaiting_review"
    assert admin.execute("SELECT count(*) FROM sales").fetchone()["count"] == 0

    with_rows = client.post(
        "/v1/pos/reconciliation",
        headers=_headers(),
        json=_body(
            event_id="pending-event",
            kind="backfill",
            key="pos-reconciliation:pending-rows",
            rows=[
                {
                    "menuId": "americano",
                    "unitsSold": 2,
                    "businessDate": _DAY.isoformat(),
                }
            ],
        ),
    )
    assert with_rows.status_code == 409
    assert with_rows.json()["detail"] == "event_still_pending"


def test_quarantined_event_appends_explicit_correction_and_preserves_source(reconciliation_client):
    client, admin = reconciliation_client
    payload_ref = "payload://reconciliation/quarantined"
    sale_id = "71000000-0000-4000-8000-000000000002"
    _event(
        admin, event_id="quarantined-event", payload_ref=payload_ref, status="user_input_required"
    )
    _sale(admin, sale_id=sale_id, menu_id="americano", units=99, payload_ref=payload_ref)

    body = _body(
        event_id="quarantined-event",
        rows=[
            {
                "originalSaleId": sale_id,
                "menuId": "americano",
                "unitsSold": 2,
                "businessDate": _DAY.isoformat(),
            }
        ],
    )
    response = client.post("/v1/pos/reconciliation", headers=_headers(), json=body)

    assert response.status_code == 201, response.text
    item = response.json()["item"]
    assert item["status"] == "applied"
    assert item["originalSaleIds"] == [sale_id]
    assert len(item["correctedSaleIds"]) == 1
    assert admin.execute("SELECT count(*) FROM sales").fetchone()["count"] == 2
    source = admin.execute("SELECT units_sold,source FROM sales WHERE id=%s", (sale_id,)).fetchone()
    corrected = admin.execute(
        "SELECT units_sold,source FROM sales WHERE id=%s",
        (item["correctedSaleIds"][0],),
    ).fetchone()
    assert source == {"units_sold": 99, "source": "tossplace"}
    assert corrected == {"units_sold": 2, "source": "manual_attestation"}
    audit = admin.execute(
        "SELECT action,diff_ref FROM audit_log WHERE target=%s", (item["operationId"],)
    ).fetchone()
    assert audit["action"] == "pos.reconciliation.applied"
    assert sale_id in audit["diff_ref"]

    duplicate_correction = client.post(
        "/v1/pos/reconciliation",
        headers=_headers(),
        json=_body(
            event_id="quarantined-event",
            key="pos-reconciliation:second-correction",
            rows=[
                {
                    "originalSaleId": sale_id,
                    "menuId": "americano",
                    "unitsSold": 3,
                    "businessDate": _DAY.isoformat(),
                }
            ],
        ),
    )
    assert duplicate_correction.status_code == 409
    assert duplicate_correction.json()["detail"] == "original_sale_already_corrected"
    assert admin.execute("SELECT count(*) FROM sales").fetchone()["count"] == 2


def test_empty_quarantined_event_can_be_backfilled_without_fabricated_original(
    reconciliation_client,
):
    client, admin = reconciliation_client
    _event(
        admin,
        event_id="empty-event",
        payload_ref="payload://reconciliation/empty",
        status="user_input_required",
        row_count=0,
    )
    response = client.post(
        "/v1/pos/reconciliation",
        headers=_headers(),
        json=_body(
            event_id="empty-event",
            kind="backfill",
            key="pos-reconciliation:empty",
            rows=[
                {
                    "menuId": "latte",
                    "unitsSold": 4,
                    "businessDate": _DAY.isoformat(),
                }
            ],
        ),
    )
    assert response.status_code == 201, response.text
    item = response.json()["item"]
    assert item["status"] == "applied"
    assert item["originalSaleIds"] == []
    assert len(item["correctedSaleIds"]) == 1


def test_reconciliation_read_model_reports_source_and_correction_counts(reconciliation_client):
    client, admin = reconciliation_client
    payload_ref = "payload://reconciliation/read"
    sale_id = "71000000-0000-4000-8000-000000000003"
    _event(admin, event_id="read-event", payload_ref=payload_ref, status="user_input_required")
    _sale(admin, sale_id=sale_id, menu_id="americano", units=10, payload_ref=payload_ref)
    submit = client.post(
        "/v1/pos/reconciliation",
        headers=_headers(),
        json=_body(
            event_id="read-event",
            key="pos-reconciliation:read",
            rows=[
                {
                    "originalSaleId": sale_id,
                    "menuId": "americano",
                    "unitsSold": 8,
                    "businessDate": _DAY.isoformat(),
                }
            ],
        ),
    )
    assert submit.status_code == 201, submit.text

    response = client.get(
        "/v1/pos/reconciliation",
        headers=_headers("manager"),
        params={"storeId": DB_STORE_A, "providerEventId": "read-event"},
    )
    assert response.status_code == 200, response.text
    item = response.json()["items"]
    assert len(item) == 1
    item = item[0]
    assert item["eventId"]
    assert item["storeId"] == DB_STORE_A
    assert item["provider"] == "tossplace"
    assert item["providerEventId"] == "read-event"
    assert item["sourceStatus"] == "user_input_required"
    assert item["qualityScore"] == 0.25
    assert item["declaredRowCount"] == 1
    assert item["normalizedRowCount"] == 1
    assert item["correctionRowCount"] == 1
    assert item["operationId"]
    assert item["operationKind"] == "correction"
    assert item["operationStatus"] == "applied"
    assert item["evidenceRef"] == "evidence://operator/pos-1"
    assert item["reason"] == "원천 자료와 대조한 보정"
    assert item["receivedAt"]
    assert item["operationCreatedAt"]


def test_store_manager_can_read_but_cannot_append_reconciliation(reconciliation_client):
    client, admin = reconciliation_client
    _event(
        admin,
        event_id="manager-event",
        payload_ref="payload://reconciliation/manager",
        status="user_input_required",
        row_count=0,
    )
    response = client.post(
        "/v1/pos/reconciliation",
        headers=_headers("manager"),
        json=_body(
            event_id="manager-event",
            kind="backfill",
            key="pos-reconciliation:manager",
            rows=[
                {
                    "menuId": "americano",
                    "unitsSold": 1,
                    "businessDate": _DAY.isoformat(),
                }
            ],
        ),
    )
    assert response.status_code == 403
    assert admin.execute("SELECT count(*) FROM sales").fetchone()["count"] == 0
