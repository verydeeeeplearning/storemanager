"""POS 웹훅 시험용 송신자 서명.

2026-10-07 PLAN_70 B5: 운영(`src/infrastructure/api/pos_webhooks.py`)은 서명을 **검증만** 하고
만들지 않는다. 가짜 POS 송신자 역할로 서명을 만들던 `sign_pos_webhook_envelope` 를 시험 3개
파일이 쓰므로 `test/support/` 아래로 옮겼다.

⚠️ 서명 대상 바이트는 운영 검증과 **같은** `canonical_pos_webhook_bytes` 가 만든다. 시험은 그 함수를
계속 `src` 에서 import 해야 한다. 대역이 운영 검증기와 갈라지면 서명이 맞아도 운영 검증이 거절한다.
"""

from __future__ import annotations

import hashlib
import hmac


def sign_pos_webhook_envelope(secret: str | bytes, canonical_bytes: bytes) -> str:
    """Sign canonical v2 bytes using the existing local HMAC-SHA256 boundary."""
    key = secret if isinstance(secret, bytes) else secret.encode()
    return f"sha256={hmac.new(key, canonical_bytes, hashlib.sha256).hexdigest()}"
