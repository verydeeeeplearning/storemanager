"""지원사업 마감일은 **한국 달력 날짜**인가 (PLAN_54 후속 · 2026-08-23).

## 무엇이 틀려 있었나 (실측)

`PostgresGrantService` 의 기본 시계는 `datetime.now(UTC)` 였고(`grants.py:611`),
production 조립(`composition.py:607`)은 시계를 **넘기지 않는다**. 그런데 그 `now` 의
`.date()` 가 세 곳에서 **공고 마감일과 직접 비교**됐다:

    expired = deadline is not None and deadline < now.date()      # 단건 조회
    today = now.date()                                            # 매칭 목록
    ... or deadline_date < now.date()                             # 🔴 준비실 개설 게이트

공고의 `apply_end` 는 중소벤처기업부가 **한국 달력**으로 적은 날짜다. KST = UTC+9 이므로
**KST 00:00~09:00 에는 UTC 날짜가 하루 뒤처진다.** 그 9시간 동안:

- 어제(KST) 마감된 공고가 `expired = False` 로 보고된다 → 화면에 **아직 열린 것**으로 뜬다
- 그리고 준비실 개설 게이트를 **통과한다** → 점주가 이미 닫힌 공고의 서류를 준비한다

🔒 **하루 중 9시간만 틀리고 15시간은 맞다.** 낮에 확인하면 영원히 정상으로 보인다.
   같은 병을 이 레포는 이미 세 번 앓았다 — 시연 시드(2026-08-21, `NOW.date()` 3곳),
   초대 수락 폼(`invitations.py:178`, 2026-08-23 07:23 KST 실측), 그리고 `grace_period`
   가 애초에 존재하는 이유. `grace_period.py` 머리말이 이 문제를 정확히 서술하고 있다.

⚠️ **테스트가 이것을 못 봤던 이유**: 세 스위트 전부 시계를 주입하는데
   (`_NOW = datetime(2026, 7, 14, 12, tzinfo=UTC)` · `datetime(2026, 8, 23, 3, ...)`),
   둘 다 **UTC 와 KST 날짜가 일치하는 15시간 구간**에 있다. 기본 시계는 production 만
   쓰고 테스트는 한 번도 쓰지 않는다 — 이음매만 무검증인 형태다.

## 두 번째 결함 — 마감 **순간**도 9시간 늦다

`_deadline_at()` 은 한국 날짜를 `datetime.combine(value, time.max, tzinfo=UTC)` 로
바꿔 준비실 `deadline` 에 심었다. `2026-08-22` 의 한국 하루는 `2026-08-22 14:59:59Z` 에
끝나는데 그 식은 `2026-08-22 23:59:59Z`(= **KST 익일 08:59:59**)를 만든다.
`DossierCase.create` 가 `deadline <= now` 를 거부하므로, 이 9시간이 **이미 닫힌 공고의
준비실 생성을 허용하는 창**이 된다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from src.infrastructure.api.grants import PostgresGrantService, _deadline_at

_KOREA = timedelta(hours=9)


def _never_connect() -> Any:
    """🔒 이 테스트는 DB 를 열지 않는다 — 열면 그것이 곧 실패다."""

    raise AssertionError("이 테스트는 연결을 열면 안 된다 — 시계 계약만 본다")


class TestTheServiceKnowsWhatDayItIsInKorea:
    def test_the_default_clock_production_actually_uses_is_korean(self) -> None:
        """`composition.py` 는 시계를 넘기지 않는다 — 그래서 **기본값이 곧 동작**이다."""

        service = PostgresGrantService(_never_connect)
        assert service._clock_now().utcoffset() == _KOREA, (
            "기본 시계가 한국 시간대가 아니다. production 은 시계를 주입하지 않으므로 "
            "이 기본값이 그대로 마감일 판정에 쓰인다."
        )

    def test_an_injected_utc_clock_is_normalized_too(self) -> None:
        """주입된 UTC 시계도 정규화한다 — 안 그러면 테스트만 다른 날을 본다."""

        # KST 2026-08-23 00:30 — 한국은 이미 23일인데 UTC 는 아직 22일이다.
        service = PostgresGrantService(
            _never_connect, clock=lambda: datetime(2026, 8, 22, 15, 30, tzinfo=UTC)
        )
        assert service._clock_now().date() == date(2026, 8, 23), (
            "KST 00:00~09:00 에 UTC 날짜(8/22)를 쓰면 8/22 마감 공고가 아직 열려 있다고 "
            "보고된다 — 하루 중 9시간만 틀리므로 낮에는 절대 드러나지 않는다."
        )

    def test_the_fifteen_hours_where_both_agree_still_work(self) -> None:
        """🔒 양성 대조 — 정규화가 *일치하는 구간*까지 밀어 버리면 그건 다른 결함이다."""

        service = PostgresGrantService(
            _never_connect, clock=lambda: datetime(2026, 8, 22, 3, 0, tzinfo=UTC)
        )
        assert service._clock_now().date() == date(2026, 8, 22)

    def test_a_naive_clock_is_refused_rather_than_guessed(self) -> None:
        """시간대 없는 시계를 조용히 UTC 로 가정하면 같은 결함이 뒷문으로 돌아온다."""

        service = PostgresGrantService(_never_connect, clock=lambda: datetime(2026, 8, 22, 15, 30))
        with pytest.raises(Exception, match="timezone-aware|aware"):
            service._clock_now()


class TestTheKoreanDayEndsAtKoreanMidnight:
    def test_the_deadline_instant_ends_the_korean_day_not_the_utc_day(self) -> None:
        moment = _deadline_at(date(2026, 8, 22))
        assert moment.utcoffset() == _KOREA
        # 한국의 8/22 는 UTC 8/22 14:59:59.999999 에 끝난다.
        assert moment.astimezone(UTC) == datetime(2026, 8, 22, 14, 59, 59, 999999, tzinfo=UTC), (
            "마감 순간이 UTC 자정 기준이면 한국 기준보다 **9시간 늦다**. "
            "`DossierCase.create` 는 `deadline <= now` 를 거부하므로, 그 9시간이 "
            "이미 닫힌 공고의 준비실을 열어 주는 창이 된다."
        )

    def test_it_is_the_last_instant_of_that_day_not_the_first(self) -> None:
        """🔒 `time.min` 으로 바뀌면 마감일 **당일 하루가 통째로** 사라진다."""

        moment = _deadline_at(date(2026, 8, 22))
        assert moment.hour == 23
        assert moment.date() == date(2026, 8, 22)
