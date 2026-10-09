"""User-approved KST 22:00–08:00 hold; calculating a time grants no send authority."""

from datetime import datetime, timedelta

from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST
from src.domain.services.manager_contact_delivery import utc


def manager_contact_dispatch_at(
    now: datetime, *, not_before: datetime, execute_before: datetime
) -> datetime | None:
    """Return the earliest allowed UTC attempt, or None when its reviewed window expires."""
    current, start, end = utc(now), utc(not_before), utc(execute_before)
    if start >= end:
        raise InvalidValue("contact dispatch requires a nonempty reviewed window")
    candidate = max(current, start)
    local = candidate.astimezone(KST)
    if local.hour >= 22:
        local += timedelta(days=1)
    if local.hour < 8 or local.hour >= 22:
        candidate = utc(local.replace(hour=8, minute=0, second=0, microsecond=0))
    return candidate if candidate < end else None
