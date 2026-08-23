"""캠페인 발송 가능 시간대 (PLAN_54 C7 Phase 6 · PLAN_14 야간발송 금지 guardrail).

🔴 이 규칙은 두 곳에 따로 있었다 — 쓰기는 인라인 리터럴 `8`·`21` 로 막았고, 읽기는
   규칙을 아예 보지 않고 `quiet_hours_blocked=False` 를 손으로 실었다. 그래서 도메인의
   `quiet_hours_blocked` 분기는 production 에서 **한 번도 발화할 수 없었다.**
"""

from __future__ import annotations

import pytest
from src.domain.services.campaign_send_window import (
    CAMPAIGN_CANDIDATE_WINDOW,
    CAMPAIGN_SEND_END_HOUR,
    CAMPAIGN_SEND_START_HOUR,
    hour_is_quiet,
    parse_send_window,
    window_is_quiet_hours_blocked,
)


def test_the_allowed_band_is_closed_open() -> None:
    """경계가 반열림이다 — 21시 **정각은 이미 야간**이다."""

    assert hour_is_quiet(CAMPAIGN_SEND_START_HOUR - 1)
    assert not hour_is_quiet(CAMPAIGN_SEND_START_HOUR)
    assert not hour_is_quiet(CAMPAIGN_SEND_END_HOUR - 1)
    assert hour_is_quiet(CAMPAIGN_SEND_END_HOUR)


def test_midnight_and_dawn_are_quiet() -> None:
    assert all(hour_is_quiet(hour) for hour in (0, 3, 7, 21, 23))


@pytest.mark.parametrize(
    ("window", "blocked"),
    [
        ("14:00-17:00 Asia/Seoul", False),
        ("08:00-21:00 Asia/Seoul", False),
        # 🔴 **한 시각이라도 걸치면 막힌 것으로 본다.** 부분적으로 걸치는 창을 통과시키면
        #    "허용된 창" 안에서 금지된 시각의 발송안이 만들어지고, 그 위반은 점주가
        #    다 써 놓은 뒤 쓰기 검증에서야 드러난다.
        ("20:00-23:00 Asia/Seoul", True),
        ("06:00-09:00 Asia/Seoul", True),
        # 자정을 넘는 창은 반드시 야간을 지난다.
        ("22:00-02:00 Asia/Seoul", True),
    ],
)
def test_window_judgement(window: str, blocked: bool) -> None:
    assert window_is_quiet_hours_blocked(window) is blocked


def test_the_frozen_candidate_window_is_inside_the_allowed_band() -> None:
    """🔒 정책 창과 규칙이 서로 모순되지 않는지 고정한다.

    창을 야간으로 옮기면 이 단언이 먼저 빨개진다 — 그때 그것이 의도인지 실수인지를
    결정하게 만드는 것이 목적이다.
    """

    assert not window_is_quiet_hours_blocked(CAMPAIGN_CANDIDATE_WINDOW)


@pytest.mark.parametrize(
    "window",
    ["14:00-17:00", "1400-1700 Asia/Seoul", "14:00- Asia/Seoul", "aa:00-17:00 Asia/Seoul", ""],
)
def test_a_malformed_window_raises(window: str) -> None:
    """🔒 조용히 기본값으로 떨어지지 않는다.

    떨어지면 창을 잘못 적은 순간 판정이 *"막지 않음"* 으로 넘어간다 — 이 모듈이
    없애려는 바로 그 실패다.
    """

    with pytest.raises(ValueError):
        parse_send_window(window)


def test_minutes_do_not_round_the_hour_away() -> None:
    """`14:30` 은 14시대에 속한다 — 올림하면 허용 경계에서 한 시간이 사라진다."""

    assert parse_send_window("14:30-16:45 Asia/Seoul") == (14, 16, "Asia/Seoul")
