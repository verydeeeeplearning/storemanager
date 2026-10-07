"""PLAN_66 POS-01: real HTTP/service/ingest/mapper path, with only PostgreSQL replaced."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.infrastructure.api.pos_webhooks import (
    POS_WEBHOOK_CONTRACT_VERSION,
    PostgresPosWebhookService,
    canonical_pos_webhook_bytes,
    create_pos_webhook_router,
)
from test.support.pos_webhook import sign_pos_webhook_envelope

_TENANT = "11111111-1111-1111-1111-111111111111"
_CONNECTION = "cccccccc-1111-1111-1111-111111111111"
_NOW = datetime(2026, 9, 9, 1, 0, tzinfo=UTC)
_SECRET = "local-test-webhook-key"


def _post(payload, *, provider="tossplace"):
    cursor = MagicMock()
    cursor.fetchone.side_effect = [
        {
            "store_id": "store-1",
            "provider": provider,
            "credential_ref": "cred://pos/access",
            "webhook_secret_ref": "cred://pos/webhook",
            "consent_version": "v1",
            "status": "active",
            "contract_version": "v2",
            "contract_migration_state": "active",
        },
        {"id": "persisted-event"},
    ]
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor
    service = PostgresPosWebhookService(
        lambda: conn, secret_resolver=lambda _: _SECRET, now=lambda: _NOW
    )
    app = FastAPI()
    app.include_router(create_pos_webhook_router(identity_resolver=None, service=service))
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    try:
        parsed = json.loads(raw, parse_float=Decimal)
    except (json.JSONDecodeError, InvalidOperation):
        parsed = {}
    items = parsed.get("items", []) if isinstance(parsed, dict) else []
    if not isinstance(items, (list, tuple)):
        items = []
    source_row_ids = (
        ("local-event-1",)
        if provider == "codef"
        else tuple(
            str(item["saleId"])
            for item in items
            if isinstance(item, dict) and "saleId" in item and item["saleId"] is not None
        )
    )
    canonical = canonical_pos_webhook_bytes(
        contract_version=POS_WEBHOOK_CONTRACT_VERSION,
        tenant_id=_TENANT,
        connection_id=_CONNECTION,
        store_id="store-1",
        provider=provider,
        event_id="local-event-1",
        occurred_at=_NOW,
        source_row_ids=source_row_ids,
        payload=parsed,
    )
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            f"/v1/pos/webhooks/{_TENANT}/{_CONNECTION}",
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-POS-Envelope-Version": POS_WEBHOOK_CONTRACT_VERSION,
                "X-POS-Event-Id": "local-event-1",
                "X-POS-Occurred-At": _NOW.isoformat(),
                "X-POS-Signature": sign_pos_webhook_envelope(_SECRET, canonical),
            },
        )
    writes = [
        call.args
        for call in cursor.execute.call_args_list
        if call.args[0].startswith(("INSERT", "UPDATE"))
    ]
    return response, writes


@pytest.mark.parametrize(
    "payload",
    [
        {"items": [{"saleId": "invalid-1", "quantity": 1, "amount": "private-invalid-value"}]},
        {"items": [{"saleId": "invalid-1", "quantity": 1, "amount": None}]},
        {"items": [{"saleId": "invalid-1", "quantity": 1, "amount": True}]},
        {"items": [{"saleId": "invalid-1", "quantity": 1, "amount": "Infinity"}]},
        {"items": [{"saleId": "invalid-1", "quantity": 1, "amount": "1.5"}]},
        {"items": [{"saleId": "invalid-1", "quantity": 2**31, "amount": 0}]},
        {"items": [{"saleId": "invalid-1", "quantity": 1, "amount": 0}, None]},
        {"items": None},
        {"items": [{"saleId": "invalid-1", "quantity": 1}]},
        {"items": [{"saleId": "invalid-1", "quantity": 1, "amount": 1000}], "totalAmount": 0},
        {"items": [{"saleId": "invalid-1", "quantity": 1, "amount": 1000}], "rowCount": 2},
        {"data": None, "items": []},
    ],
)
def test_invalid_payload_is_classified_422_before_any_write(payload):
    response, writes = _post(payload)
    assert response.status_code == 422
    structural = payload.get("items") is None or any(
        item is None for item in payload.get("items") or []
    )
    if payload.get("data") is None and "data" in payload:
        structural = True
    assert response.json() == {
        "detail": "invalid_pos_envelope" if structural else "invalid_pos_sales"
    }
    assert "private-invalid-value" not in response.text
    assert writes == []


@pytest.mark.parametrize("payload", [{}, {"data": {"resTotalAmount": None}}])
def test_codef_missing_aggregate_cannot_be_persisted_as_zero(payload):
    response, writes = _post(payload, provider="codef")
    assert response.status_code == 422
    assert response.json() == {"detail": "invalid_pos_sales"}
    assert writes == []


@pytest.mark.parametrize(
    "raw",
    [
        b'{"items":[{"saleId":"numeric-1","quantity":1,"amount":1000000000000000.01}]}',
        b'{"items":[{"saleId":"numeric-1","quantity":1.0000000000000000001,"amount":0}]}',
        b'{"items":[{"saleId":"numeric-1","quantity":1,"amount":1e5000}]}',
        b'{"items":[{"saleId":"numeric-1","quantity":1,"amount":1e999999999999999999999999}]}',
    ],
)
def test_json_numeric_precision_and_exponent_overflow_fail_closed(raw):
    response, writes = _post(raw)
    assert response.status_code == 422
    assert response.json() == {"detail": "invalid_pos_sales"}
    assert writes == []


def test_exact_json_decimal_integer_is_not_rounded_via_float():
    response, writes = _post(
        b'{"items":[{"saleId":"exact-1","quantity":1.0,"amount":9007199254740993.0}]}'
    )
    assert response.status_code == 202
    sale_params = next(args[1] for args in writes if args[0].startswith("INSERT INTO sales("))
    assert sale_params[5:8] == (1, 1, 9007199254740993)


def test_true_zero_sale_remains_ready_and_preserves_received_row_count():
    payload = {
        "items": [
            {
                "saleId": "row-1",
                "businessDate": "2026-09-09",
                "menuId": "coffee",
                "quantity": 0,
                "units": 4,
                "amount": 0,
                "amount_krw": 9000,
            },
        ],
        "totalAmount": 0,
        "rowCount": 1,
    }
    response, writes = _post(payload)
    assert response.status_code == 202
    assert response.json()["row_count"] == len(payload["items"]) == 1
    assert response.json()["quality_score"] == 1.0
    assert response.json()["downstream_status"] == "ready"
    sale_params = next(args[1] for args in writes if args[0].startswith("INSERT INTO sales("))
    assert sale_params[5:8] == (0, 0, 0)


def test_explicit_empty_batch_remains_user_input_required_with_no_sales_insert():
    response, writes = _post({"items": [], "totalAmount": 0, "rowCount": 0})
    assert response.status_code == 202
    assert response.json()["row_count"] == 0
    assert response.json()["downstream_status"] == "user_input_required"
    assert not any(args[0].startswith("INSERT INTO sales(") for args in writes)
    assert any(args[0].startswith("INSERT INTO pos_webhook_events(") for args in writes)
