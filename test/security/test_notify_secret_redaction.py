"""sec-notify(PLAN_38 9A): 에러 시크릿 마스킹 + fallback 큐에 원문 PII/message 미저장.

전달 실패 시 예외 문자열에 들어온 토큰/시크릿이 결과 detail·로그로 새지 않고, fallback 큐는
원문 message(PII 포함 가능)를 저장하지 않고 참조 해시만 남긴다.
"""

import pytest
from src.infrastructure.drivers.notify import InAppNotifyDriver, _redact_error

pytestmark = [pytest.mark.security]


def test_redact_error_masks_secrets():
    exc = Exception(
        "auth failed Bearer sk-abcdef0123456789ABCDEF at https://user:pass@host/x "
        "token=ABCDEF0123456789ABCDEF0123456789"
    )
    out = _redact_error(exc)
    assert "Bearer sk-" not in out  # bearer 토큰 마스킹
    assert "user:pass@" not in out  # URL userinfo 마스킹
    assert "ABCDEF0123456789ABCDEF0123456789" not in out  # 긴 시크릿 마스킹
    assert "[REDACTED]" in out


def test_redact_error_masks_jwt_and_base64url():
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1MSJ9.abc-_DEF1234567890ghIJ"
    b64url = "abc-_DEF1234567890ghIJ_KLmnopQRSTUVWXyz"  # 39자 base64url 토큰(≥32)
    out = _redact_error(Exception(f"auth failed token={jwt} key={b64url}"))
    assert jwt not in out  # JWT 마스킹
    assert b64url not in out  # base64url 긴 토큰 마스킹
    assert "[REDACTED]" in out


def test_fallback_queue_omits_raw_message_and_redacts_detail():
    def boom(_t, _m, _c):
        raise Exception("delivery down token=ABCDEF0123456789ABCDEF0123456789")

    driver = InAppNotifyDriver(deliver=boom)
    pii_msg = {"text": "주민번호 900101-1234567", "phone": "010-1234-5678"}
    r = driver.send({"id": "u1"}, pii_msg, "app")

    assert r.status == "queued"
    entry = driver.fallback_queue[0]
    assert "message" not in entry  # 원문 message 미저장
    assert entry["message_ref"]  # 참조 해시만
    assert "900101-1234567" not in repr(entry)  # 큐 어디에도 원문 PII 0
    assert "010-1234-5678" not in repr(entry)
    assert "ABCDEF0123456789ABCDEF0123456789" not in (r.detail or "")  # detail 시크릿 마스킹
