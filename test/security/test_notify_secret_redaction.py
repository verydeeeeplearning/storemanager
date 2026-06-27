"""Notify driver failure paths must not leak secrets or raw message payloads."""

import pytest
from src.infrastructure.drivers.notify import InAppNotifyDriver, _redact_error

pytestmark = [pytest.mark.security]


def test_redact_error_masks_secrets():
    exc = Exception(
        "auth failed Bearer sk-abcdef0123456789ABCDEF at https://user:pass@host/x "
        "token=ABCDEF0123456789ABCDEF0123456789"
    )
    out = _redact_error(exc)
    assert "Bearer sk-" not in out
    assert "user:pass@" not in out
    assert "ABCDEF0123456789ABCDEF0123456789" not in out
    assert "[REDACTED]" in out


def test_redact_error_masks_jwt_and_base64url():
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1MSJ9.abc-_DEF1234567890ghIJ"
    b64url = "abc-_DEF1234567890ghIJ_KLmnopQRSTUVWXyz"
    out = _redact_error(Exception(f"auth failed token={jwt} key={b64url}"))
    assert jwt not in out
    assert b64url not in out
    assert "[REDACTED]" in out


def test_failed_delivery_has_no_ephemeral_fallback_payload_and_redacts_detail():
    def boom(_target, _message, _channel):
        raise Exception("delivery down token=ABCDEF0123456789ABCDEF0123456789")

    driver = InAppNotifyDriver(deliver=boom)
    pii_msg = {"text": "RRN 900101-1234567", "phone": "010-1234-5678"}
    result = driver.send({"id": "u1"}, pii_msg, "app")

    assert result.status == "failed"
    assert not hasattr(driver, "fallback_queue")
    assert "ABCDEF0123456789ABCDEF0123456789" not in (result.detail or "")
