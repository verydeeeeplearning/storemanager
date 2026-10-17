"""Read-only current activity; caller input never supplies source authority or display text."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.domain.entities.manager_activity import ActivityPage, ActivityPosition
from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerActivityReadPort
from src.domain.services.manager_activity_cursor import ManagerActivityCursorCodec

if TYPE_CHECKING:
    from src.domain.interfaces.ports import AuthoringIdentity


class ManagerActivityService:
    def __init__(
        self,
        repository: ManagerActivityReadPort,
        *,
        cursor_codec: ManagerActivityCursorCodec,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._repository, self._cursor = repository, cursor_codec
        self._now = now or (lambda: datetime.now(UTC))

    def list(
        self,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        cursor: str | None = None,
        limit: int = 50,
    ) -> ActivityPage:
        _uuid(store_id, "activity store")
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("activity requires a current operations role")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("activity page limit must be within 1..100")
        now = self._now()
        _aware(now, "activity current time")
        as_of, before = (
            self._cursor.decode(cursor, identity, store_id, limit=limit, now=now)
            if cursor
            else (now, None)
        )
        page = self._repository.page(
            identity, store_id, as_of=as_of, before=before, limit=limit, now=now
        )
        if len(page.items) > limit or any(
            item.store_id != store_id or item.occurred_at > as_of for item in page.items
        ):
            raise PermissionDenied(
                "activity source returned metadata outside its verified snapshot"
            )
        positions = [(item.occurred_at, item.entry_id) for item in page.items]
        if (
            len({item.entry_id for item in page.items}) != len(page.items)
            or positions != sorted(positions, reverse=True)
            or (
                before is not None
                and any(position >= (before.occurred_at, before.entry_id) for position in positions)
            )
        ):
            raise PermissionDenied("activity source returned an inconsistent keyset page")
        next_cursor = (
            self._cursor.encode(
                identity,
                store_id,
                as_of=as_of,
                before=ActivityPosition(page.items[-1].occurred_at, page.items[-1].entry_id),
                limit=limit,
            )
            if page.has_more and page.items
            else None
        )
        return ActivityPage(page.items, next_cursor, as_of)
