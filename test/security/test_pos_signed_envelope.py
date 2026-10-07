"""POS-02 local envelope contract: metadata and source rows are authenticated together."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.domain.errors import CrossTenantAccess
from src.infrastructure.api.pos_webhooks import (
    POS_WEBHOOK_CONTRACT_VERSION,
    PostgresPosWebhookService,
    PosWebhookEnvelopeError,
    _verify_signed_envelope,
    canonical_pos_webhook_bytes,
    create_pos_webhook_router,
    parse_pos_signed_envelope,
)

from test.support.pos_webhook import sign_pos_webhook_envelope

_TENANT = "11111111-1111-1111-1111-111111111111"
_CONNECTION = "cccccccc-1111-1111-1111-111111111111"
_STORE = "22222222-2222-2222-2222-222222222222"
_PROVIDER = "tossplace"
_SECRET = "pos-02-local-secret"
_OCCURRED = "2026-09-09T00:00:00Z"

pytestmark = pytest.mark.security


def _payload() -> dict[str, object]:
    return {
        "items": [
            {
                "saleId": "source-row-1",
                "businessDate": "2026-09-08",
                "menuId": "americano",
                "quantity": 1,
                "amount": 4500,
            }
        ]
    }


def _canonical(**overrides: object) -> bytes:
    values: dict[str, object] = {
        "contract_version": POS_WEBHOOK_CONTRACT_VERSION,
        "tenant_id": _TENANT,
        "connection_id": _CONNECTION,
        "store_id": _STORE,
        "provider": _PROVIDER,
        "event_id": "event-1",
        "occurred_at": _OCCURRED,
        "source_row_ids": ("source-row-1",),
        "payload": _payload(),
    }
    values.update(overrides)
    return canonical_pos_webhook_bytes(**values)  # type: ignore[arg-type]


def _headers(signature: str, **overrides: str) -> dict[str, str]:
    headers = {
        "X-POS-Envelope-Version": POS_WEBHOOK_CONTRACT_VERSION,
        "X-POS-Event-Id": "event-1",
        "X-POS-Occurred-At": _OCCURRED,
        "X-POS-Signature": signature,
    }
    headers.update(overrides)
    return headers


def test_canonical_material_binds_all_security_metadata_and_source_rows() -> None:
    original = _canonical()
    for changed in (
        {"event_id": "event-2"},
        {"occurred_at": "2026-09-09T00:00:01Z"},
        {"tenant_id": "other-tenant"},
        {"connection_id": "other-connection"},
        {"store_id": "other-store"},
        {"source_row_ids": ("source-row-2",)},
    ):
        assert _canonical(**changed) != original


def test_canonical_material_keeps_decimal_tokens_numeric_and_exact() -> None:
    payload = {
        "items": [
            {
                "saleId": "source-row-1",
                "quantity": Decimal("1.0"),
                "amount": Decimal("9007199254740993.0"),
            }
        ]
    }
    canonical = canonical_pos_webhook_bytes(
        contract_version="v2",
        tenant_id=_TENANT,
        connection_id=_CONNECTION,
        store_id=_STORE,
        provider=_PROVIDER,
        event_id="event-1",
        occurred_at=_OCCURRED,
        source_row_ids=("source-row-1",),
        payload=payload,
    )
    assert b'"amount":9007199254740993.0' in canonical
    assert b'"amount":"9007199254740993.0"' not in canonical


def test_header_v2_envelope_is_parsed_and_hmac_covers_its_metadata() -> None:
    canonical = _canonical()
    parsed = parse_pos_signed_envelope(
        payload=_payload(),
        headers=_headers(sign_pos_webhook_envelope(_SECRET, canonical)),
        tenant_id=_TENANT,
        connection_id=_CONNECTION,
        store_id=_STORE,
        provider=_PROVIDER,
    )
    assert parsed.event_id == "event-1"
    assert parsed.occurred_at == datetime(2026, 9, 9, tzinfo=UTC)
    assert parsed.source_row_ids == ("source-row-1",)
    assert _verify_signed_envelope(
        _SECRET,
        parsed.canonical_bytes,
        parsed.alternate_canonical_bytes,
        sign_pos_webhook_envelope(_SECRET, canonical),
    )
    assert not _verify_signed_envelope(
        _SECRET,
        parsed.canonical_bytes,
        parsed.alternate_canonical_bytes,
        sign_pos_webhook_envelope(_SECRET, _canonical(event_id="event-2")),
    )


def test_full_body_envelope_binds_route_scope_and_supports_nested_payload() -> None:
    body = {
        "version": 2,
        "tenant_id": _TENANT,
        "connection_id": _CONNECTION,
        "store_id": _STORE,
        "provider": _PROVIDER,
        "event_id": "event-1",
        "occurred_at": _OCCURRED,
        "source_row_ids": ["source-row-1"],
        "payload": _payload(),
    }
    parsed = parse_pos_signed_envelope(
        payload=body,
        headers={"X-POS-Signature": "sha256=" + "0" * 64},
        tenant_id=_TENANT,
        connection_id=_CONNECTION,
        store_id=_STORE,
        provider=_PROVIDER,
    )
    assert parsed.payload == _payload()
    assert parsed.source_row_ids == ("source-row-1",)


def test_old_contract_without_explicit_version_is_rejected() -> None:
    with pytest.raises(PosWebhookEnvelopeError, match="contract_version"):
        parse_pos_signed_envelope(
            payload=_payload(),
            headers={"X-POS-Event-Id": "event-1", "X-POS-Occurred-At": _OCCURRED},
            tenant_id=_TENANT,
            connection_id=_CONNECTION,
            store_id=_STORE,
            provider=_PROVIDER,
        )


def test_source_row_id_absence_is_a_contract_error_before_quality_scoring() -> None:
    payload = {"items": [{"quantity": 1, "amount": 4500}]}
    with pytest.raises(PosWebhookEnvelopeError, match="source_row_id"):
        parse_pos_signed_envelope(
            payload=payload,
            headers=_headers(sign_pos_webhook_envelope(_SECRET, _canonical(payload=payload))),
            tenant_id=_TENANT,
            connection_id=_CONNECTION,
            store_id=_STORE,
            provider=_PROVIDER,
        )


def test_envelope_scope_mismatch_is_rejected_before_signature_or_write() -> None:
    payload = {**_payload(), "tenant_id": "attacker-tenant"}
    with pytest.raises(CrossTenantAccess):
        parse_pos_signed_envelope(
            payload=payload,
            headers=_headers(sign_pos_webhook_envelope(_SECRET, _canonical(payload=_payload()))),
            tenant_id=_TENANT,
            connection_id=_CONNECTION,
            store_id=_STORE,
            provider=_PROVIDER,
        )


class _WebhookCursor:
    def __init__(self) -> None:
        self.connection = {
            "store_id": _STORE,
            "provider": _PROVIDER,
            "credential_ref": "cred://pos/access",
            "webhook_secret_ref": "cred://pos/webhook",
            "consent_version": "v1",
            "status": "active",
            "contract_version": "v2",
            "contract_migration_state": "active",
        }
        self.event: dict[str, object] | None = None
        self.execute_calls: list[tuple[object, ...]] = []

    def execute(self, query: str, params: tuple[object, ...] = ()) -> None:
        self.execute_calls.append((query, *params))

    def fetchone(self) -> dict[str, object] | None:
        query = str(self.execute_calls[-1][0])
        if query.startswith("SELECT * FROM pos_connections"):
            return self.connection
        if query.startswith("INSERT INTO pos_webhook_events"):
            if self.event is not None:
                return None
            params = self.execute_calls[-1][1:]
            self.event = {
                "store_id": _STORE,
                "connection_id": _CONNECTION,
                "payload_ref": params[6],
                "contract_version": params[10],
                "occurred_at": params[11],
                "envelope_hash": params[12],
            }
            return {"id": "event-row"}
        if query.startswith("SELECT store_id, connection_id, payload_ref"):
            return self.event
        return None


def _service_client() -> tuple[TestClient, _WebhookCursor]:
    cursor = _WebhookCursor()
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor
    service = PostgresPosWebhookService(
        lambda: conn,
        secret_resolver=lambda _: _SECRET,
        now=lambda: datetime(2026, 9, 9, 0, 0, 5, tzinfo=UTC),
    )
    app = FastAPI()
    app.include_router(create_pos_webhook_router(identity_resolver=None, service=service))
    return TestClient(app), cursor


def test_same_v2_envelope_is_idempotent_and_changed_metadata_conflicts_without_sales() -> None:
    client, cursor = _service_client()
    payload = _payload()
    canonical = _canonical()
    headers = _headers(sign_pos_webhook_envelope(_SECRET, canonical))
    raw = json.dumps(payload, separators=(",", ":")).encode()
    first = client.post(
        f"/v1/pos/webhooks/{_TENANT}/{_CONNECTION}",
        content=raw,
        headers=headers,
    )
    assert first.status_code == 202
    duplicate = client.post(
        f"/v1/pos/webhooks/{_TENANT}/{_CONNECTION}",
        content=raw,
        headers=headers,
    )
    assert duplicate.status_code == 200
    assert duplicate.json() == {"status": "duplicate"}
    changed_headers = _headers(
        sign_pos_webhook_envelope(_SECRET, _canonical(occurred_at="2026-09-09T00:00:01Z")),
        **{"X-POS-Occurred-At": "2026-09-09T00:00:01Z"},
    )
    changed = client.post(
        f"/v1/pos/webhooks/{_TENANT}/{_CONNECTION}",
        content=raw,
        headers=changed_headers,
    )
    assert changed.status_code == 409
    assert sum("INSERT INTO sales(" in str(call[0]) for call in cursor.execute_calls) == 1
