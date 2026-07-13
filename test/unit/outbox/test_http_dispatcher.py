from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import pytest
from src.infrastructure.outbox.http_dispatcher import HttpOutboxDispatcher
from src.infrastructure.outbox.worker import (
    PermanentDispatchError,
    RetryableDispatchError,
    _call_dispatcher,
)


class _Response:
    def __init__(
        self,
        status_code: int,
        payload: object,
        *,
        signing_key: bytes | None = None,
    ) -> None:
        self.status_code = status_code
        self.content = json.dumps(
            payload, separators=(",", ":"), sort_keys=True
        ).encode()
        self.headers = {"Content-Length": str(len(self.content))}
        if signing_key is not None:
            signature = hmac.new(signing_key, self.content, hashlib.sha256).hexdigest()
            self.headers["X-StoreOS-Signature"] = f"sha256={signature}"


class _Client:
    def __init__(self, response: object) -> None:
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def _dispatcher(response: object = None) -> HttpOutboxDispatcher:
    default = _Response(
        200,
        {
            "result_ref": "delivery:msg-1",
            "tenant_id": "tenant-a",
            "idempotency_key": "idem:1",
        },
        signing_key=b"s" * 32,
    )
    return HttpOutboxDispatcher(
        endpoint="https://delivery.internal.example",
        signing_key=b"s" * 32,
        client=_Client(response or default),
    )


def test_dispatcher_binds_tenant_idempotency_and_payload_to_hmac() -> None:
    dispatcher = _dispatcher()

    assert dispatcher("artifact:outbox/job-1", "idem:1", "tenant-a") == "delivery:msg-1"

    url, request = dispatcher.client.calls[0]
    assert url == "https://delivery.internal.example/v1/deliveries"
    body = json.loads(request["content"])
    assert body == {
        "idempotency_key": "idem:1",
        "payload_ref": "artifact:outbox/job-1",
        "tenant_id": "tenant-a",
    }
    expected = hmac.new(b"s" * 32, request["content"], hashlib.sha256).hexdigest()
    assert request["headers"]["X-StoreOS-Signature"] == f"sha256={expected}"
    assert request["headers"]["Idempotency-Key"] == "idem:1"


@pytest.mark.parametrize("status", [408, 425, 429, 500, 503])
def test_retryable_statuses_are_classified_for_outbox_retry(status: int) -> None:
    with pytest.raises(RetryableDispatchError):
        _dispatcher(_Response(status, {}))("artifact:a", "idem", "tenant-a")


def test_permanent_rejections_and_untrusted_response_are_fail_closed() -> None:
    with pytest.raises(PermanentDispatchError):
        _dispatcher(_Response(400, {}))("artifact:a", "idem", "tenant-a")
    with pytest.raises(PermanentDispatchError):
        _dispatcher(
            _Response(
                200,
                {
                    "result_ref": "inline secret",
                    "tenant_id": "tenant-a",
                    "idempotency_key": "idem",
                },
                signing_key=b"s" * 32,
            )
        )(
            "artifact:a", "idem", "tenant-a"
        )
    with pytest.raises(PermanentDispatchError, match="signature"):
        _dispatcher(
            _Response(
                200,
                {
                    "result_ref": "delivery:msg-1",
                    "tenant_id": "tenant-a",
                    "idempotency_key": "idem",
                },
            )
        )("artifact:a", "idem", "tenant-a")
    with pytest.raises(PermanentDispatchError):
        _dispatcher()("raw payload", "idem", "tenant-a")


def test_network_error_is_retryable_and_https_configuration_is_required() -> None:
    dispatcher = _dispatcher(httpx.ConnectError("offline"))
    with pytest.raises(RetryableDispatchError):
        dispatcher("artifact:a", "idem", "tenant-a")
    with pytest.raises(ValueError, match="HTTPS"):
        HttpOutboxDispatcher("http://relay", b"s" * 32, _Client(None))


def test_dispatcher_compatibility_passes_tenant_only_when_supported() -> None:
    received = []

    def modern(payload_ref: str, idempotency_key: str, tenant_id: str) -> str:
        received.append((payload_ref, idempotency_key, tenant_id))
        return "delivery:ok"

    assert _call_dispatcher(modern, "artifact:a", "idem", "tenant-a") == "delivery:ok"
    assert received == [("artifact:a", "idem", "tenant-a")]
    assert _call_dispatcher(lambda ref: f"delivery:{ref}", "artifact:a", "idem", "t")


def test_live_readiness_is_hmac_authenticated_and_requires_exact_evidence() -> None:
    class _ReadinessClient(_Client):
        def __init__(self) -> None:
            super().__init__(None)

        def post(self, url, **kwargs):
            self.calls.append((url, kwargs))
            body = json.loads(kwargs["content"])
            return _Response(
                200,
                {
                    **body,
                    "status": "ok",
                    "evidence_ref": "readiness:outbox-v1",
                },
                signing_key=b"s" * 32,
            )

    dispatcher = HttpOutboxDispatcher(
        endpoint="https://delivery.internal.example",
        signing_key=b"s" * 32,
        client=_ReadinessClient(),
    )

    dispatcher.readiness_probe(
        path="/v1/readiness",
        expected_evidence_ref="readiness:outbox-v1",
        timeout_ms=1_000,
    )

    url, request = dispatcher.client.calls[0]
    assert url == "https://delivery.internal.example/v1/readiness"
    body = json.loads(request["content"])
    assert body["probe"] == "health"
    assert len(body["nonce"]) == 32
    assert request["headers"]["Idempotency-Key"] == (
        f"storeos-readiness:{body['nonce']}"
    )
    assert request["headers"]["X-StoreOS-Signature"].startswith("sha256=")
    assert b"s" * 32 not in request["content"]

    with pytest.raises(RuntimeError, match="evidence_invalid"):
        dispatcher.readiness_probe(
            path="/v1/readiness",
            expected_evidence_ref="readiness:wrong",
            timeout_ms=1_000,
        )
