"""Authenticated HTTPS relay for production outbox delivery.

The outbox contains opaque payload references, not provider payloads.  This adapter
forwards that reference to a reviewed internal delivery service while binding the
tenant and provider idempotency key to an HMAC signature.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from src.infrastructure.outbox.worker import (
    PermanentDispatchError,
    RetryableDispatchError,
)

_OPAQUE_REF = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}:[^\x00-\x1f\x7f]{1,1980}$")
_IDEMPOTENCY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_TENANT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_PROBE_PATH = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@/-]{1,255}$")
_EVIDENCE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}:[^\x00-\x1f\x7f]{1,255}$")
_MAX_RESPONSE_BYTES = 16_384


def _canonical(payload: dict[str, str]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


@dataclass
class HttpOutboxDispatcher:
    """Send one opaque outbox reference to a private, authenticated relay."""

    endpoint: str
    signing_key: bytes
    client: Any
    timeout_ms: int = 10_000

    def __post_init__(self) -> None:
        parsed = urlsplit(self.endpoint)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("outbox relay endpoint must be an absolute HTTPS URL")
        if len(self.signing_key) < 32:
            raise ValueError("outbox relay signing key must contain at least 32 bytes")
        if not 100 <= self.timeout_ms <= 120_000:
            raise ValueError("outbox relay timeout must be between 100 and 120000 ms")
        self.endpoint = self.endpoint.rstrip("/")

    def __call__(
        self,
        payload_ref: str,
        idempotency_key: str,
        tenant_id: str,
    ) -> str:
        if not _OPAQUE_REF.fullmatch(payload_ref):
            raise PermanentDispatchError("outbox_payload_ref_invalid")
        if not _IDEMPOTENCY.fullmatch(idempotency_key):
            raise PermanentDispatchError("outbox_idempotency_key_invalid")
        if not _TENANT.fullmatch(tenant_id):
            raise PermanentDispatchError("outbox_tenant_invalid")
        body = {
            "tenant_id": tenant_id,
            "payload_ref": payload_ref,
            "idempotency_key": idempotency_key,
        }
        encoded = _canonical(body)
        signature = hmac.new(self.signing_key, encoded, hashlib.sha256).hexdigest()
        try:
            response = self.client.post(
                f"{self.endpoint}/v1/deliveries",
                content=encoded,
                headers={
                    "Content-Type": "application/json",
                    "Idempotency-Key": idempotency_key,
                    "X-StoreOS-Tenant-ID": tenant_id,
                    "X-StoreOS-Signature": f"sha256={signature}",
                },
                timeout=self.timeout_ms / 1000,
            )
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            raise RetryableDispatchError("outbox_relay_unavailable") from exc
        if response.status_code in {408, 425, 429} or response.status_code >= 500:
            raise RetryableDispatchError("outbox_relay_retryable")
        if response.status_code < 200 or response.status_code >= 300:
            raise PermanentDispatchError("outbox_relay_rejected")
        content_length = response.headers.get("Content-Length")
        if content_length is not None:
            try:
                if int(content_length) > _MAX_RESPONSE_BYTES:
                    raise PermanentDispatchError("outbox_relay_response_too_large")
            except ValueError as exc:
                raise PermanentDispatchError("outbox_relay_response_invalid") from exc
        encoded_response = bytes(response.content)
        if len(encoded_response) > _MAX_RESPONSE_BYTES:
            raise PermanentDispatchError("outbox_relay_response_too_large")
        try:
            payload = json.loads(encoded_response)
        except Exception as exc:  # noqa: BLE001 -- malformed provider output is permanent
            raise PermanentDispatchError("outbox_relay_response_invalid") from exc
        if not isinstance(payload, dict) or set(payload) != {
            "result_ref",
            "tenant_id",
            "idempotency_key",
        }:
            raise PermanentDispatchError("outbox_relay_response_invalid")
        if (
            payload.get("tenant_id") != tenant_id
            or payload.get("idempotency_key") != idempotency_key
        ):
            raise PermanentDispatchError("outbox_relay_response_binding_mismatch")
        signature = response.headers.get("X-StoreOS-Signature", "")
        expected = hmac.new(
            self.signing_key, _canonical(payload), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, f"sha256={expected}"):
            raise PermanentDispatchError("outbox_relay_response_signature_invalid")
        result_ref = payload.get("result_ref")
        if not isinstance(result_ref, str) or not _OPAQUE_REF.fullmatch(result_ref):
            raise PermanentDispatchError("outbox_relay_result_ref_invalid")
        return result_ref

    def readiness_probe(
        self,
        *,
        path: str,
        expected_evidence_ref: str,
        timeout_ms: int,
    ) -> None:
        """Verify the relay's authenticated, no-delivery readiness evidence."""

        if (
            not _probe_path(path)
            or not _EVIDENCE.fullmatch(expected_evidence_ref)
            or type(timeout_ms) is not int
            or not 100 <= timeout_ms <= 5_000
        ):
            raise ValueError("outbox_readiness_contract_invalid")
        nonce = secrets.token_hex(16)
        body = {"probe": "health", "nonce": nonce}
        encoded = _canonical(body)
        signature = hmac.new(self.signing_key, encoded, hashlib.sha256).hexdigest()
        response = self.client.post(
            f"{self.endpoint}{path}",
            content=encoded,
            headers={
                "Content-Type": "application/json",
                "Idempotency-Key": f"storeos-readiness:{nonce}",
                "X-StoreOS-Signature": f"sha256={signature}",
            },
            timeout=timeout_ms / 1_000,
        )
        if response.status_code != 200:
            raise RuntimeError("outbox_readiness_unavailable")
        content_length = response.headers.get("Content-Length")
        try:
            if content_length is not None and int(content_length) > _MAX_RESPONSE_BYTES:
                raise RuntimeError("outbox_readiness_response_too_large")
        except ValueError as exc:
            raise RuntimeError("outbox_readiness_response_invalid") from exc
        response_bytes = bytes(response.content)
        if len(response_bytes) > _MAX_RESPONSE_BYTES:
            raise RuntimeError("outbox_readiness_response_too_large")
        try:
            payload = json.loads(response_bytes)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("outbox_readiness_response_invalid") from exc
        expected = {
            "probe": "health",
            "nonce": nonce,
            "status": "ok",
            "evidence_ref": expected_evidence_ref,
        }
        if payload != expected:
            raise RuntimeError("outbox_readiness_evidence_invalid")
        actual_signature = response.headers.get("X-StoreOS-Signature", "")
        expected_signature = hmac.new(
            self.signing_key, _canonical(expected), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(actual_signature, f"sha256={expected_signature}"):
            raise RuntimeError("outbox_readiness_signature_invalid")


def build_http_outbox_dispatcher(
    *,
    endpoint: str,
    signing_key: bytes,
    timeout_ms: int = 10_000,
    client: Any | None = None,
) -> HttpOutboxDispatcher:
    """Composition helper with a bounded connection pool and no ambient auth."""

    return HttpOutboxDispatcher(
        endpoint=endpoint,
        signing_key=signing_key,
        timeout_ms=timeout_ms,
        client=client or httpx.Client(follow_redirects=False),
    )


def _probe_path(value: str) -> bool:
    return bool(
        isinstance(value, str)
        and _PROBE_PATH.fullmatch(value)
        and "//" not in value
        and all(part not in {".", ".."} for part in value.split("/"))
    )
