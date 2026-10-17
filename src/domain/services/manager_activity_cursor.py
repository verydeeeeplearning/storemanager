"""Purpose-separated HMAC cursor binds the exact actor/role/store and keyset snapshot."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from src.domain.entities.manager_activity import ActivityPosition
from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.errors import InvalidValue
from src.domain.services.conversation_cursor import _sign, _verified_payload

if TYPE_CHECKING:
    from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class ManagerActivityCursorCodec:
    def __init__(self, key: bytes) -> None:
        if not isinstance(key, bytes) or len(key) < 32:
            raise InvalidValue("activity cursor requires a stable 32-byte server secret")
        self._key = hmac.new(key, b"storeos.manager.activity.v1", hashlib.sha256).digest()

    @staticmethod
    def _scope(identity: AuthoringIdentity, store_id: str, limit: int) -> str:
        for value in (identity.tenant_id, identity.actor_id, store_id):
            _uuid(value, "activity cursor scope")
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise InvalidValue("activity cursor requires a current operations role")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise InvalidValue("activity cursor page limit must be within 1..100")
        scope = [identity.tenant_id, identity.actor_id, identity.role, store_id, limit]
        return hashlib.sha256(json.dumps(scope, separators=(",", ":")).encode()).hexdigest()

    def encode(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        *,
        as_of: datetime,
        before: ActivityPosition,
        limit: int,
    ) -> str:
        _aware(as_of, "activity snapshot")
        return _sign(
            self._key,
            {
                "s": self._scope(identity, store_id, limit),
                "v": 1,
                "o": "desc",
                "h": as_of.astimezone(UTC).isoformat(),
                "b": before.occurred_at.astimezone(UTC).isoformat(),
                "i": before.entry_id,
                "e": (as_of + timedelta(minutes=15)).astimezone(UTC).isoformat(),
            },
        )

    def decode(
        self, token: str, identity: AuthoringIdentity, store_id: str, *, limit: int, now: datetime
    ) -> tuple[datetime, ActivityPosition]:
        _aware(now, "activity current time")
        try:
            payload = _verified_payload(self._key, token, {"s", "v", "o", "h", "b", "i", "e"})
            if not hmac.compare_digest(payload["s"], self._scope(identity, store_id, limit)):
                raise ValueError
            as_of, before, expiry = (
                datetime.fromisoformat(payload[name]) for name in ("h", "b", "e")
            )
            for value in (as_of, before, expiry):
                _aware(value, "activity cursor time")
            if payload["v"] != 1 or payload["o"] != "desc" or not before <= as_of <= now < expiry:
                raise ValueError
            return as_of, ActivityPosition(before, payload["i"])
        except (ValueError, TypeError, KeyError, UnicodeError) as exc:
            raise InvalidValue(
                "activity cursor is invalid, expired or outside current scope"
            ) from exc
