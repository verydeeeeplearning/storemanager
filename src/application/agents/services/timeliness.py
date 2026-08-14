"""시의성 축.

마감이 한참 남은 사안을 지금 알리면 사장님은 잊어버리고, 알림 예산만 쓴다.
그렇다고 버리면 놓친다. 그래서 **보류**하고 다시 볼 시각을 기록한다.

보류가 원장에 남는 것이 중요하다. 남지 않으면 "그때 왜 안 알려줬냐"에
"보류 중이었습니다"라고 답할 수 없다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

DEFAULT_LEAD_TIME = timedelta(days=7)
"""마감 며칠 전부터 알릴 것인가.

설계서 11장의 Watcher 승격 규칙(D-3)보다 넉넉하게 잡는다. 감지에서 승격까지
한 주기가 더 걸릴 수 있으므로, 알림 창은 그보다 앞서 열려 있어야 한다.
"""


def is_timely(deadline: date | None, now: datetime, lead: timedelta = DEFAULT_LEAD_TIME) -> bool:
    """지금 알릴 시점인가.

    마감이 없으면 시점 문제가 없으므로 항상 시의적절하다.
    """
    if deadline is None:
        return True
    return now >= next_review_at(deadline, lead)


def next_review_at(deadline: date, lead: timedelta = DEFAULT_LEAD_TIME) -> datetime:
    """알림 창이 열리는 시각. 보류 처분에 기록된다."""
    deadline_start = datetime.combine(deadline, datetime.min.time(), tzinfo=UTC)
    return deadline_start - lead
