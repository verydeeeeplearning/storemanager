"""유예기간이 **KST 일자**로 세어지는가 (PLAN_47 1.6 · `31` [C1·C2] · [R2]).

## 🔒 이 파일이 지키는 것

- **서버 시간대가 만료일을 바꾸지 않는다** — UTC 서버에서 KST 00:00~09:00 은 UTC 날짜가
  하루 뒤처진다. `now.date()` 를 쓰면 그 9시간 동안 만료가 하루 밀리고 알림이 엉뚱한 날
  나간다. 같은 순간을 여러 시간대로 표현해 **같은 답**이 나오는지 잰다.
- **가입 시각(23:50 vs 00:10)이 만료일을 하루 가르지 않는다** — 일자 기준의 핵심이다.
- **tz 없는 시각은 거부한다** — 가정하면 절반은 틀린다.
- **안내는 정확히 그 날만 나간다** — "N일 이하"면 매일 나가고, 그건 소음이라 무시된다.
- **수치가 코드에 박혀 있지 않다** — [R2] 가 ⓑ로 확정돼도 설정 교체여야 한다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.grace_period import (
    DEFAULT_GRACE_DAYS,
    GracePolicy,
    days_remaining,
    dday,
    grace_expired,
    notice_due,
)
from src.domain.services.korea_time import KST

_UTC = UTC


def _kst(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=KST)


_SIGNUP = _kst(2026, 8, 16, 10, 0)


class TestCalendarDaysNotHours:
    def test_the_deadline_is_fourteen_calendar_days_after_signup(self) -> None:
        assert dday(_SIGNUP) == date(2026, 8, 30)

    def test_signing_up_late_at_night_does_not_cost_a_day(self) -> None:
        """🔒 23:50 가입과 00:10 가입이 20분 차이로 만료일이 갈리면 안 된다."""
        late = _kst(2026, 8, 16, 23, 50)
        early = _kst(2026, 8, 16, 0, 10)
        assert dday(late) == dday(early) == date(2026, 8, 30)

    def test_the_day_after_signup_is_exactly_d_minus_13(self) -> None:
        """[R2] ⓐ 표기 관례 — `D-13` 은 **가입 익일**이다."""
        assert days_remaining(_kst(2026, 8, 17), _SIGNUP) == 13

    def test_the_signup_day_itself_has_the_full_period_left(self) -> None:
        assert days_remaining(_kst(2026, 8, 16, 23, 59), _SIGNUP) == DEFAULT_GRACE_DAYS


class TestServerTimezoneDoesNotMoveTheDeadline:
    def test_the_same_instant_in_utc_gives_the_same_answer(self) -> None:
        moment = _kst(2026, 8, 17, 2, 0)
        assert days_remaining(moment, _SIGNUP) == days_remaining(moment.astimezone(_UTC), _SIGNUP)

    def test_the_dangerous_nine_hour_window_is_counted_in_kst(self) -> None:
        """🔒 KST 08:00 은 UTC 로 아직 전날 23:00 이다.

        `now.date()` 로 세면 이 순간이 **하루 전**으로 잡혀 유예가 하루 늘고 D-13·D-1 이
        엉뚱한 날 나간다. KST 8/30 08:00 = 만료일이므로 이미 만료여야 한다.
        """
        expiry_morning = _kst(2026, 8, 30, 8, 0)
        assert expiry_morning.astimezone(_UTC).date() == date(2026, 8, 29)
        assert grace_expired(expiry_morning, _SIGNUP) is True

    def test_a_signup_recorded_in_utc_lands_on_the_right_kst_day(self) -> None:
        # KST 8/17 01:00 = UTC 8/16 16:00 — 가입일은 **17일**이어야 한다.
        signup_utc = datetime(2026, 8, 16, 16, 0, tzinfo=_UTC)
        assert dday(signup_utc) == date(2026, 8, 31)

    @pytest.mark.parametrize("offset_hours", [-8, 0, 5, 9, 14])
    def test_any_server_offset_produces_the_same_deadline(self, offset_hours: int) -> None:
        """공허한 통과 방지 — 한 시간대만 보면 변환이 있는지조차 알 수 없다."""
        shifted = _SIGNUP.astimezone(timezone(timedelta(hours=offset_hours)))
        assert dday(shifted) == date(2026, 8, 30)


class TestExpiry:
    def test_it_is_not_expired_on_the_last_free_day(self) -> None:
        assert grace_expired(_kst(2026, 8, 29, 23, 59), _SIGNUP) is False

    def test_it_is_expired_on_the_dday_itself(self) -> None:
        assert grace_expired(_kst(2026, 8, 30, 0, 1), _SIGNUP) is True

    def test_remaining_keeps_counting_down_after_expiry(self) -> None:
        """0 에서 멈추면 "오늘 만료"와 "3일째 만료"를 구분할 수 없다."""
        assert days_remaining(_kst(2026, 9, 2), _SIGNUP) == -3


class TestNotices:
    def test_the_two_recommended_notices_fire(self) -> None:
        assert notice_due(_kst(2026, 8, 17), _SIGNUP) == 13
        assert notice_due(_kst(2026, 8, 29), _SIGNUP) == 1

    def test_nothing_fires_on_a_quiet_day(self) -> None:
        assert notice_due(_kst(2026, 8, 20), _SIGNUP) is None

    def test_a_notice_fires_on_its_day_only_not_every_day_after(self) -> None:
        """🔒 "N일 이하"로 구현하면 D-1 안내가 만료까지 매일 나간다 — 소음은 무시된다."""
        fired = [
            offset
            for offset in range(0, DEFAULT_GRACE_DAYS + 1)
            if notice_due(_kst(2026, 8, 16) + timedelta(days=offset), _SIGNUP) is not None
        ]
        assert fired == [1, 13]  # 가입 익일, 만료 하루 전

    def test_nothing_fires_after_expiry(self) -> None:
        assert notice_due(_kst(2026, 8, 30), _SIGNUP) is None
        assert notice_due(_kst(2026, 9, 5), _SIGNUP) is None


class TestPolicyIsExternalised:
    def test_the_period_length_is_a_setting_not_a_constant(self) -> None:
        short = GracePolicy(days=3, notice_days_remaining=(1,))
        assert dday(_SIGNUP, short) == date(2026, 8, 19)
        assert grace_expired(_kst(2026, 8, 19), _SIGNUP, short) is True

    def test_the_other_reading_of_r2_is_a_config_change_not_a_code_change(self) -> None:
        """[R2] ⓑ("13일차" = 만료 1일 전)로 확정돼도 값만 바꾸면 된다."""
        reading_b = GracePolicy(days=14, notice_days_remaining=(1,))
        assert notice_due(_kst(2026, 8, 17), _SIGNUP, reading_b) is None
        assert notice_due(_kst(2026, 8, 29), _SIGNUP, reading_b) == 1

    def test_a_notice_outside_the_period_is_refused(self) -> None:
        # 유예 14일인데 D-20 안내를 걸면 영원히 발화하지 않는다 — 조용히 죽는 설정이다.
        with pytest.raises(InvalidValue):
            GracePolicy(days=14, notice_days_remaining=(20,))
        with pytest.raises(InvalidValue):
            GracePolicy(days=14, notice_days_remaining=(0,))

    def test_a_zero_day_period_is_refused(self) -> None:
        with pytest.raises(InvalidValue):
            GracePolicy(days=0, notice_days_remaining=())

    def test_the_defaults_match_the_documented_recommendation(self) -> None:
        # 공허한 통과 방지 — 기본값이 바뀌면 위 테스트 다수가 의미를 잃는다.
        assert GracePolicy().days == 14
        assert GracePolicy().notice_days_remaining == (13, 1)


class TestNaiveTimeIsRefused:
    def test_a_naive_signup_is_refused(self) -> None:
        with pytest.raises(InvalidValue):
            dday(datetime(2026, 8, 16, 10, 0))

    def test_a_naive_now_is_refused(self) -> None:
        with pytest.raises(InvalidValue):
            days_remaining(datetime(2026, 8, 17), _SIGNUP)
