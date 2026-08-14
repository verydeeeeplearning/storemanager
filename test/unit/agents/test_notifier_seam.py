"""도너 발신이 외부 채널로 직접 나가지 못한다 — C1 접합 센서.

PLAN: PLAN_45 Phase 2 / C1 · PLAN_38 9A(sec-notify)

인앱(`web`·`app`·`magiclink`)은 서버소유 알림이라 직접 전달하고, 외부 채널은
**반드시 outbox**를 거친다. 거부된 알림을 조용히 버리지도 않는다 — 유실은 실패다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.agents.notifier_seam import (
    OUTBOX_JOB_TYPE,
    ChannelBoundNotifier,
)

from test.builders import make_run_context


@dataclass
class _Result:
    status: str


class _InApp:
    """`InAppNotifyDriver` 자리 — 실 드라이버의 allowlist 판정을 흉내낸다."""

    _ALLOWED = frozenset({"web", "app", "magiclink"})

    def __init__(self, *, status: str | None = None) -> None:
        self.calls: list[tuple[Any, Any, str]] = []
        self._forced = status

    def send(self, target: Any, message: Any, channel: str) -> _Result:
        self.calls.append((target, message, channel))
        if self._forced is not None:
            return _Result(self._forced)
        return _Result("delivered" if channel in self._ALLOWED else "rejected_channel")


class _Outbox:
    def __init__(self, *, duplicate: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self._duplicate = duplicate

    def enqueue(self, **kw: Any) -> str | None:
        self.calls.append(kw)
        return None if self._duplicate else f"outbox-{len(self.calls)}"


def _notifier(inapp: _InApp, outbox: _Outbox, *, channel: str = "app") -> ChannelBoundNotifier:
    return ChannelBoundNotifier(
        ctx=make_run_context(),
        scope=object(),
        outbox=outbox,
        inapp=inapp,
        render=lambda c: ("제목", str(c)),
        channel=channel,
    )


@pytest.mark.parametrize("channel", ["web", "app", "magiclink"])
def test_inapp_channels_are_delivered_directly(channel: str) -> None:
    """서버소유 인앱 알림은 점주에게 *알리는* 것이지 대신 *행동*하는 게 아니다."""
    inapp, outbox = _InApp(), _Outbox()

    result = _notifier(inapp, outbox, channel=channel).dispatch(case_id="case-1", candidate="내용")

    assert result == "inapp:delivered"
    assert len(inapp.calls) == 1
    assert outbox.calls == []  # 인앱은 outbox를 거치지 않는다


@pytest.mark.security
@pytest.mark.parametrize("channel", ["kakao", "sms", "email", "telegram", "webhook", ""])
def test_external_channels_never_reach_the_inapp_driver(channel: str) -> None:
    """🔒 외부 발신은 되돌릴 수 없다 — 직접 발신 경로가 아예 없어야 한다."""
    inapp, outbox = _InApp(), _Outbox()

    result = _notifier(inapp, outbox, channel=channel).dispatch(case_id="case-1", candidate="내용")

    assert result.startswith("outbox:")
    assert inapp.calls == []  # 드라이버에 닿지도 않는다
    assert len(outbox.calls) == 1
    assert outbox.calls[0]["job_type"] == OUTBOX_JOB_TYPE


def test_rejected_inapp_notification_falls_through_to_outbox_not_the_floor() -> None:
    """거부가 곧 유실이면 알림이 조용히 사라진다 — durable 경로로 흘린다."""
    inapp, outbox = _InApp(status="rejected_channel"), _Outbox()

    result = _notifier(inapp, outbox).dispatch(case_id="case-1", candidate="내용")

    assert result.startswith("outbox:")
    assert len(outbox.calls) == 1


def test_failed_inapp_delivery_also_falls_through() -> None:
    inapp, outbox = _InApp(status="failed"), _Outbox()

    assert _notifier(inapp, outbox).dispatch(case_id="c", candidate="x").startswith("outbox:")
    assert len(outbox.calls) == 1


def test_donor_supplied_store_id_is_discarded() -> None:
    inapp, outbox = _InApp(), _Outbox()
    ctx = make_run_context()

    _notifier(inapp, outbox).send("attacker-store", "case-1", "내용")

    target, _message, _channel = inapp.calls[0]
    assert target == {"id": ctx.identity.actor_id}
    assert "attacker-store" not in str(inapp.calls)


def test_outbox_payload_is_bound_to_content_and_idempotent() -> None:
    """같은 내용은 같은 키 — 중복 enqueue가 두 번째 발신을 만들지 않는다."""
    inapp, outbox = _InApp(), _Outbox()
    notifier = _notifier(inapp, outbox, channel="kakao")

    notifier.dispatch(case_id="case-1", candidate="내용")
    notifier.dispatch(case_id="case-1", candidate="내용")
    notifier.dispatch(case_id="case-1", candidate="다른 내용")

    first, second, third = outbox.calls
    assert first["idempotency_key"] == second["idempotency_key"]
    assert first["payload_ref"] == second["payload_ref"]
    assert third["idempotency_key"] != first["idempotency_key"]


def test_duplicate_enqueue_is_a_normal_path_not_an_error() -> None:
    """`enqueue`는 중복 시 None을 돌려준다(부작용 0) — 그것도 정상이다."""
    inapp, outbox = _InApp(), _Outbox(duplicate=True)

    assert (
        _notifier(inapp, outbox, channel="kakao").dispatch(case_id="c", candidate="x")
        == "outbox:duplicate"
    )


@pytest.mark.parametrize(
    "rendered",
    [("", "본문"), ("제목", ""), ("   ", "본문"), (None, "본문"), ("제" * 300, "본문")],
    ids=["empty_title", "empty_body", "blank", "none", "long_title"],
)
def test_malformed_render_fails_closed_before_any_dispatch(rendered: tuple) -> None:
    inapp, outbox = _InApp(), _Outbox()
    notifier = ChannelBoundNotifier(
        ctx=make_run_context(),
        scope=object(),
        outbox=outbox,
        inapp=inapp,
        render=lambda _c: rendered,  # type: ignore[arg-type,return-value]
    )

    with pytest.raises(InvalidValue):
        notifier.dispatch(case_id="c", candidate="x")

    assert inapp.calls == [] and outbox.calls == []
