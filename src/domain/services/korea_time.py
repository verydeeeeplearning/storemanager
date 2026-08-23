"""매장의 시간대 — 이 레포에서 **"한국의 오늘"을 정하는 유일한 자리**.

## 🔴 왜 한 곳인가 (실측 2026-08-23)

서버는 UTC 로 돌고 매장은 서울에 있다. KST = UTC+9 이므로 **KST 00:00~09:00 에는 UTC
날짜가 하루 뒤처진다.** 🔒 틀려도 예외가 나지 않는다 — 완벽히 정상인 날짜가 나오고,
하루 중 9시간만 틀리며 15시간은 맞다. 낮에 확인하면 영원히 정상으로 보인다.

이 레포는 같은 병을 **다섯 번** 앓았다:

1. 시연 시드가 `NOW.date()`(UTC)로 심어 마진 화면이 `blocked` (2026-08-21, **3곳**이었다)
2. 초대 수락 폼의 `_business_today` 가 `datetime.now(UTC).date()` (2026-08-23 07:23 실측)
3. `web/` 에서 서울 날짜를 만드는 자리가 **아홉 군데**, 이름은 넷 (2026-08-23)
4. 지원사업 마감을 UTC 날짜로 판정 — 어제 마감된 공고가 **준비실 게이트를 통과**했다
5. 같은 초대 파일의 만 나이 판정 — 오늘 열아홉이 된 사람이 9시간 동안 미성년

그때마다 고친 자리는 **자기만의 상수**를 만들었다. 통합 직전 `src/` 에는 이 개념이
**여섯 군데, 네 이름**(`KST`·`_SEOUL`·`_STORE_TIMEZONE`·`_KOREA_TIMEZONE`)으로 있었고
타입도 `timezone(timedelta(hours=9))` 와 `ZoneInfo("Asia/Seoul")` 로 갈려 있었다.

## 왜 `ZoneInfo` 인가

고정 오프셋 `timezone(timedelta(hours=9))` 는 1988년 이전(한국에도 서머타임이 있었다)을
틀리게 읽는다. 2026년의 영업일에는 둘이 같지만, **"매장의 시간대"** 를 뜻하는 이름이
오프셋 숫자를 들고 있으면 그 이름이 무엇을 뜻하는지 다음 사람이 다시 판단해야 한다.
통합 시점에 여섯 중 넷이 이미 `ZoneInfo` 였다.

## 🔒 이 모듈은 시계를 갖지 않는다

`datetime.now()` 를 부르지 않는다 — `moment` 를 받는다. 도메인이 시계를 쥐면 테스트가
시간을 통제할 수 없고, 그러면 **경계를 재는 테스트를 쓸 수 없다**. 경계를 못 재면 위
다섯 건이 다시 일어난다.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

from src.domain.errors import InvalidValue

KST: Final = ZoneInfo("Asia/Seoul")
"""매장이 있는 곳의 시간대. 서버가 어디서 돌든 **영업일 판정은 여기서** 한다."""


def kst_date(moment: datetime) -> date:
    """그 순간의 **한국 달력 날짜**.

    🔒 tz 없는 시각은 거부한다 — UTC 로 가정하든 로컬로 가정하든 절반은 틀린다.
       조용히 가정하면 이 모듈이 막으려는 결함이 뒷문으로 돌아온다.
    """

    if moment.tzinfo is None or moment.utcoffset() is None:
        raise InvalidValue("korean business day needs a timezone-aware moment")
    return moment.astimezone(KST).date()
