"""sec-notify(PLAN_38 9A): 인앱 드라이버 채널 allowlist fail-closed.

인앱 드라이버는 web/app/magiclink만 직접 전달하고, 외부 채널(kakao/sms 등)은 거부한다 —
외부 채널 발송은 gateway/outbox(승인·감사·재시도 경계)를 거쳐야 한다. deliver 미호출로 직접발송 0.
"""

import pytest
from src.infrastructure.drivers.notify import InAppNotifyDriver

pytestmark = [pytest.mark.security]


def _driver():
    sent: list[str] = []
    return InAppNotifyDriver(deliver=lambda _t, _m, c: sent.append(c)), sent


@pytest.mark.parametrize("ch", ["web", "app", "magiclink"])
def test_inapp_channels_allowed(ch):
    driver, sent = _driver()
    r = driver.send({"id": "u1"}, {"text": "x"}, ch)
    assert r.status == "delivered"
    assert sent == [ch]


@pytest.mark.parametrize("ch", ["kakao", "sms", "email", "telegram", "webhook", ""])
def test_external_channels_rejected_fail_closed(ch):
    driver, sent = _driver()
    r = driver.send({"id": "u1"}, {"text": "x"}, ch)
    assert r.status == "rejected_channel"
    assert sent == []  # deliver 미호출 — 직접발송 0(gateway/outbox 경유 강제)
