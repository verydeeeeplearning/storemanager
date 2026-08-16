"""유예기간 — KST 일자 기준 (PLAN_47 1.6 · `31` §C1·C2 · `23` [L4]).

순수 도메인. I/O 없음, **시계도 없다** — `now` 를 받는다.

## 🔒 왜 "일자 기준"이 중요한가

`14 * 24h` 가 아니라 **KST 달력 일자**다 [C1]. 23:50 에 가입한 사람과 00:10 에 가입한
사람이 같은 날 만료되어야 한다. 시각으로 세면 20분 차이로 만료일이 하루 갈린다.

그리고 서버가 UTC 로 돈다는 점이 여기서 조용히 문다: **KST 00:00~09:00 사이에는 UTC
날짜가 하루 뒤처진다.** `now.date()` 를 쓰면 그 9시간 동안 만료가 하루 밀리고 D-13·D-1
알림이 엉뚱한 날 나간다. 그래서 이 모듈은 **모든 날짜 계산 전에 KST 로 옮긴다.**

## 🔒 클라이언트 시계를 믿지 않는다

`23` [L4] 가 lazy 평가를 명시하며 *"클라이언트 시계 불신"* 을 못박았다. 이 모듈은
`now` 를 인자로 받지만, 그 인자를 채우는 것은 **서버**여야 한다. tz 없는 시각을
거부하는 이유도 같다 — naive 를 UTC 로 가정하든 로컬로 가정하든 절반은 틀린다.

## 미결 [R2] 을 어떻게 다뤘나

`D-13` 이 **ⓐ 가입 익일**(표준 D-N 표기)인지 **ⓑ 13일차**(만료 1일 전)인지 확정 전이다.
`03` §R2 가 *"표기 관례를 우선해 ⓐ 기본값 + D-1 최종 안내 1회 추가"* 를 권고했으므로 그
값을 기본값으로 둔다(`71` §C.4). 🔒 **수치는 전부 `GracePolicy` 필드다** — 확정이 ⓑ로
나도 설정 교체이지 코드 수정이 아니다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Final

from src.domain.errors import InvalidValue

KST: Final = timezone(timedelta(hours=9))
"""`31` [C1] — 유예기간의 기준 시간대. 서버가 어디서 돌든 판정은 여기서 한다."""

DEFAULT_GRACE_DAYS: Final = 14
DEFAULT_NOTICE_DAYS_REMAINING: Final = (13, 1)
"""[R2] 권고 기본값 — 13 = 가입 익일(표기 관례 ⓐ), 1 = 만료 하루 전(추가 권고)."""


@dataclass(frozen=True)
class GracePolicy:
    """유예 정책. 🔒 수치는 전부 여기 있다 — 판정 로직에 숫자를 박지 않는다."""

    days: int = DEFAULT_GRACE_DAYS
    notice_days_remaining: tuple[int, ...] = field(default=DEFAULT_NOTICE_DAYS_REMAINING)

    def __post_init__(self) -> None:
        if self.days < 1:
            raise InvalidValue("grace days must be at least 1")
        for remaining in self.notice_days_remaining:
            if not 1 <= remaining <= self.days:
                raise InvalidValue(
                    f"notice at D-{remaining} falls outside a {self.days}-day grace period"
                )


def _kst_date(moment: datetime) -> date:
    """🔒 tz 없는 시각은 거부한다 — UTC 로 가정하든 로컬로 가정하든 절반은 틀린다."""
    if moment.tzinfo is None:
        raise InvalidValue("grace period needs a timezone-aware moment")
    return moment.astimezone(KST).date()


def dday(signed_up_at: datetime, policy: GracePolicy | None = None) -> date:
    """잠금이 걸리는 **KST 날짜**. 이 날이 되면 유예가 끝난다."""
    return _kst_date(signed_up_at) + timedelta(days=(policy or GracePolicy()).days)


def days_remaining(now: datetime, signed_up_at: datetime, policy: GracePolicy | None = None) -> int:
    """남은 일수. 가입 당일 = `policy.days`, 가입 익일 = `policy.days - 1`.

    만료 후에는 음수로 계속 내려간다 — 0 에서 멈추면 "오늘 만료"와 "3일째 만료"를
    구분할 수 없고, 그 구분이 안내 문구를 가른다.
    """
    return (dday(signed_up_at, policy) - _kst_date(now)).days


def grace_expired(now: datetime, signed_up_at: datetime, policy: GracePolicy | None = None) -> bool:
    """D-day 에 도달했는가. `23` [L4] lazy 평가가 이 술어를 쓴다."""
    return days_remaining(now, signed_up_at, policy) <= 0


def notice_due(
    now: datetime, signed_up_at: datetime, policy: GracePolicy | None = None
) -> int | None:
    """오늘 보낼 안내가 있으면 그 `D-N` 의 N, 없으면 `None`.

    🔒 **날짜가 정확히 일치할 때만** 발화한다("N일 이하"가 아니다). 이하로 하면 D-1
    안내가 만료까지 매일 나가고, 그건 안내가 아니라 소음이다 — 그리고 소음은 무시된다.
    """
    remaining = days_remaining(now, signed_up_at, policy)
    settings = policy or GracePolicy()
    return remaining if remaining in settings.notice_days_remaining else None
