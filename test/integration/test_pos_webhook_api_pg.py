"""PLAN_10 signed local POS webhook persistence and security on real PostgreSQL."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.main import create_app
from src.infrastructure.api.pos_webhooks import (
    POS_WEBHOOK_CONTRACT_VERSION,
    PostgresPosWebhookService,
    canonical_pos_webhook_bytes,
)

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.support.pos_webhook import sign_pos_webhook_envelope

pytestmark = pytest.mark.integration

_CONNECTION_ID = "cccccccc-1111-1111-1111-111111111111"
_OWNER = "pos-owner"
_MANAGER = "pos-manager"
_STAFF = "pos-staff"
_AUDITOR = "pos-auditor"
_MANAGER_B = "pos-manager-b"
_ACCESS_REF = "cred://pos/store-a/access"
_WEBHOOK_REF = "cred://pos/store-a/webhook"
_ACCESS_SECRET = "merchant-access-present"
_WEBHOOK_SECRET = "webhook-secret-value"
_NOW = datetime(2026, 7, 13, 12, 0, 5, tzinfo=UTC)


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A1'), (%s,%s,'B1')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, user_id, store_id, role in (
        (DB_TENANT_A, _OWNER, DB_STORE_A, "owner"),
        (DB_TENANT_A, _MANAGER, DB_STORE_A, "store_manager"),
        (DB_TENANT_A, _STAFF, DB_STORE_A, "staff"),
        (DB_TENANT_A, _AUDITOR, DB_STORE_A, "auditor"),
        (DB_TENANT_B, _MANAGER_B, DB_STORE_B, "store_manager"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )
    pg_admin.execute(
        "INSERT INTO pos_connections("
        "id, tenant_id, store_id, provider, merchant_ref, credential_ref, "
        "webhook_secret_ref, consent_version, status, contract_version, contract_migration_state) "
        "VALUES (%s,%s,%s,'tossplace','merchant-a',%s,%s,'consent-v1','active','v2','active')",
        (_CONNECTION_ID, DB_TENANT_A, DB_STORE_A, _ACCESS_REF, _WEBHOOK_REF),
    )


@pytest.fixture
def client_context(_seed, app_conn_factory):
    identities = {
        "owner": ProductIdentity(DB_TENANT_A, _OWNER, "owner", DB_STORE_A),
        "manager": ProductIdentity(DB_TENANT_A, _MANAGER, "store_manager", DB_STORE_A),
        "staff": ProductIdentity(DB_TENANT_A, _STAFF, "staff", DB_STORE_A),
        "auditor": ProductIdentity(DB_TENANT_A, _AUDITOR, "auditor", DB_STORE_A),
        "tenant-b": ProductIdentity(DB_TENANT_B, _MANAGER_B, "store_manager", DB_STORE_B),
    }
    secrets = {_ACCESS_REF: _ACCESS_SECRET, _WEBHOOK_REF: _WEBHOOK_SECRET}

    def make_client(secret_resolver=lambda ref: secrets.get(ref)):
        return TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda token: identities[token],
                pos_webhook_service=PostgresPosWebhookService(
                    app_conn_factory,
                    secret_resolver=secret_resolver,
                    now=lambda: _NOW,
                ),
            )
        )

    return make_client(), make_client


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _signature(raw_body: bytes, secret: str = _WEBHOOK_SECRET) -> str:
    digest = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _headers(event_id: str, raw_body: bytes, *, occurred_at: str = "2026-07-13T12:00:00Z"):
    parsed = json.loads(raw_body, parse_float=Decimal)
    items = parsed.get("items", []) if isinstance(parsed, dict) else []
    source_row_ids = tuple(
        str(item["saleId"])
        for item in items
        if isinstance(item, dict) and "saleId" in item and item["saleId"] is not None
    )
    canonical = canonical_pos_webhook_bytes(
        contract_version=POS_WEBHOOK_CONTRACT_VERSION,
        tenant_id=DB_TENANT_A,
        connection_id=_CONNECTION_ID,
        store_id=DB_STORE_A,
        provider="tossplace",
        event_id=event_id,
        occurred_at=occurred_at,
        source_row_ids=source_row_ids,
        payload=parsed,
    )
    return {
        "Content-Type": "application/json",
        "X-POS-Envelope-Version": POS_WEBHOOK_CONTRACT_VERSION,
        "X-POS-Event-Id": event_id,
        "X-POS-Occurred-At": occurred_at,
        "X-POS-Signature": sign_pos_webhook_envelope(_WEBHOOK_SECRET, canonical),
    }


def _webhook_url(tenant_id: str = DB_TENANT_A, connection_id: str = _CONNECTION_ID):
    return f"/v1/pos/webhooks/{tenant_id}/{connection_id}"


def test_signed_webhook_is_normalized_idempotent_and_marks_local_downstream(
    client_context, pg_admin
):
    client, _ = client_context

    status = client.get(
        "/v1/pos/connections",
        headers=_auth("owner"),
        params={"storeId": DB_STORE_A},
    )
    assert status.status_code == 200
    assert status.json()["items"][0]["credential_configured"] is True
    assert status.json()["items"][0]["webhook_secret_configured"] is True
    assert "credential_ref" not in status.text
    assert _WEBHOOK_SECRET not in status.text

    raw = (
        b'{"items":[{"saleId":"row-1","businessDate":"2026-07-13",'
        b'"menuId":"americano","quantity":2,"amount":9000}]}'
    )
    accepted = client.post(_webhook_url(), content=raw, headers=_headers("event-1", raw))
    assert accepted.status_code == 202
    assert accepted.json() == {
        "status": "accepted",
        "row_count": 1,
        "quality_score": 1.0,
        "downstream_status": "ready",
        "external_effect": False,
    }
    duplicate = client.post(_webhook_url(), content=raw, headers=_headers("event-1", raw))
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "duplicate"
    changed_raw = raw.replace(b"row-1", b"row-x")
    changed_replay = client.post(
        _webhook_url(),
        content=changed_raw,
        headers=_headers("event-1", changed_raw),
    )
    assert changed_replay.status_code == 409

    low_raw = b'{"items":[{"saleId":"row-2","quantity":1,"amount":100}]}'
    low = client.post(_webhook_url(), content=low_raw, headers=_headers("event-2", low_raw))
    assert low.status_code == 202
    assert low.json()["quality_score"] < 0.8
    assert low.json()["downstream_status"] == "user_input_required"

    markers = client.get(
        "/v1/pos/events",
        headers=_auth("auditor"),
        params={"storeId": DB_STORE_A},
    )
    assert markers.status_code == 200
    by_event = {item["provider_event_id"]: item for item in markers.json()["items"]}
    assert by_event["event-1"]["downstream_status"] == "ready"
    assert by_event["event-2"]["downstream_status"] == "user_input_required"
    assert all(item["signature_verified"] for item in by_event.values())
    assert '"signature":' not in markers.text

    events = pg_admin.execute(
        "SELECT provider_event_id, downstream_status FROM pos_webhook_events"
    ).fetchall()
    assert {row["provider_event_id"] for row in events} == {"event-1", "event-2"}
    sales = pg_admin.execute(
        "SELECT store_id::text, source, source_row_id, business_date, menu_id, qty, "
        "amount, raw_payload_ref, idempotency_key FROM sales ORDER BY source_row_id"
    ).fetchall()
    assert len(sales) == 2
    complete = next(row for row in sales if row["source_row_id"] == "row-1")
    assert complete["store_id"] == DB_STORE_A
    assert complete["source"] == "tossplace"
    assert complete["menu_id"] == "americano"
    assert complete["qty"] == 2
    assert int(complete["amount"]) == 9000
    assert complete["raw_payload_ref"].startswith("payload://pos/tossplace/")
    assert complete["idempotency_key"].endswith(":row-1")


@pytest.mark.security
def test_webhook_and_connection_status_fail_closed(client_context, pg_admin):
    client, make_client = client_context
    body = b'{"items":[]}'

    bad_signature_headers = _headers("bad-signature", body)
    bad_signature_headers["X-POS-Signature"] = "sha256=" + "0" * 64
    assert (
        client.post(_webhook_url(), content=body, headers=bad_signature_headers).status_code == 403
    )

    stale = client.post(
        _webhook_url(),
        content=body,
        headers=_headers("stale", body, occurred_at="2026-07-13T11:00:00Z"),
    )
    assert stale.status_code == 422

    secret_body = b'{"access_token":"must-not-persist"}'
    assert (
        client.post(
            _webhook_url(),
            content=secret_body,
            headers=_headers("raw-secret", secret_body),
        ).status_code
        == 422
    )

    assert (
        client.post(
            _webhook_url(DB_TENANT_B),
            content=body,
            headers=_headers("wrong-tenant", body),
        ).status_code
        == 404
    )

    unconfigured = make_client(None)
    assert (
        unconfigured.post(
            _webhook_url(), content=body, headers=_headers("no-resolver", body)
        ).status_code
        == 503
    )
    missing_merchant = make_client(lambda ref: _WEBHOOK_SECRET if ref == _WEBHOOK_REF else None)
    assert (
        missing_merchant.post(
            _webhook_url(), content=body, headers=_headers("no-merchant", body)
        ).status_code
        == 503
    )

    assert (
        client.get(
            "/v1/pos/connections",
            headers=_auth("staff"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/pos/events",
            headers=_auth("tenant-b"),
            params={"storeId": DB_STORE_A},
        ).status_code
        == 403
    )

    pg_admin.execute("UPDATE pos_connections SET status='inactive' WHERE id=%s", (_CONNECTION_ID,))
    inactive = client.post(_webhook_url(), content=body, headers=_headers("inactive", body))
    assert inactive.status_code == 403
    assert pg_admin.execute("SELECT count(*) FROM pos_webhook_events").fetchone()["count"] == 0
    assert pg_admin.execute("SELECT count(*) FROM sales").fetchone()["count"] == 0


@pytest.mark.parametrize(
    "raw",
    [
        b'{"items":[{"saleId":"invalid-1","quantity":1,"amount":"private-invalid-value"}]}',
        b'{"items":[{"saleId":"invalid-1","quantity":1,"amount":null}]}',
        b'{"items":[{"saleId":"invalid-1","quantity":1,"amount":true}]}',
        b'{"items":[{"saleId":"invalid-1","quantity":1,"amount":"Infinity"}]}',
        b'{"items":[{"saleId":"invalid-1","quantity":1,"amount":1.5}]}',
        b'{"items":[{"saleId":"invalid-1","quantity":1,"amount":1000000000000000.01}]}',
        b'{"items":[{"saleId":"invalid-1","quantity":1.0000000000000000001,"amount":0}]}',
        b'{"items":[{"saleId":"invalid-1","quantity":2147483648,"amount":0}]}',
        b'{"items":[{"saleId":"invalid-1","quantity":1,"amount":1000},null]}',
        b'{"items":[{"saleId":"invalid-1","quantity":1,"amount":1000}],"totalAmount":0}',
        b'{"items":[{"saleId":"invalid-1","quantity":1,"amount":1000}],"rowCount":2}',
    ],
)
def test_invalid_sales_payload_is_422_and_leaves_no_event_or_sale(client_context, pg_admin, raw):
    client, _ = client_context
    response = client.post(_webhook_url(), content=raw, headers=_headers("invalid-sale", raw))
    assert response.status_code == 422
    expected_detail = "invalid_pos_envelope" if b",null" in raw else "invalid_pos_sales"
    assert response.json() == {"detail": expected_detail}
    assert "private-invalid-value" not in response.text
    assert pg_admin.execute("SELECT count(*) FROM pos_webhook_events").fetchone()["count"] == 0
    assert pg_admin.execute("SELECT count(*) FROM sales").fetchone()["count"] == 0
