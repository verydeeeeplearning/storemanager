"""Signed message pagination; current authorization is checked on every decode."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from src.domain.entities.manager_conversation import (
    ConversationAccess,
    ManagerConversation,
    require_conversation_access,
)
from src.domain.errors import InvalidValue


@dataclass(frozen=True, slots=True)
class MessagePageCursor:
    after_sequence: int
    high_watermark: int


def _scope_digest(access: ConversationAccess) -> str:
    value = [access.tenant_id, access.actor_id, sorted(access.authorized_store_ids)]
    return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def _epoch_microseconds(value: datetime) -> int:
    delta = value - datetime(1970, 1, 1, tzinfo=UTC)
    return delta.days * 86_400_000_000 + delta.seconds * 1_000_000 + delta.microseconds


def _bounds(after: int, watermark: int, limit: int, last_sequence: int) -> None:
    if (
        any(type(value) is not int for value in (after, watermark, limit))
        or not 0 <= after <= watermark <= last_sequence
        or not 1 <= limit <= 100
    ):
        raise InvalidValue("invalid conversation cursor bounds")


class ConversationCursorCodec:
    """The composition root supplies a stable, purpose-specific signing key."""

    def __init__(self, key: bytes) -> None:
        if not isinstance(key, bytes) or len(key) < 32:
            raise InvalidValue("conversation cursor signing key requires 32 bytes")
        self._key = key

    def encode(
        self,
        conversation: ManagerConversation,
        access: ConversationAccess,
        *,
        after_sequence: int,
        high_watermark: int,
        now: datetime,
        limit: int,
        ttl: timedelta = timedelta(minutes=15),
    ) -> str:
        require_conversation_access(conversation, access, now=now)
        _bounds(after_sequence, high_watermark, limit, conversation.last_sequence)
        if not timedelta(0) < ttl <= timedelta(hours=1):
            raise InvalidValue("conversation cursor lifetime must be within one hour")
        payload = {
            "v": 1,
            "c": conversation.conversation_id,
            "s": _scope_digest(access),
            "a": after_sequence,
            "h": high_watermark,
            "l": limit,
            "e": _epoch_microseconds(min(now + ttl, conversation.expires_at)),
        }
        encoded = base64.urlsafe_b64encode(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).rstrip(b"=")
        signature = hmac.new(self._key, encoded, hashlib.sha256).hexdigest()
        return encoded.decode("ascii") + "." + signature

    def decode(
        self,
        token: str,
        conversation: ManagerConversation,
        access: ConversationAccess,
        *,
        now: datetime,
        limit: int,
    ) -> MessagePageCursor:
        require_conversation_access(conversation, access, now=now)
        try:
            if not isinstance(token, str) or len(token) > 2048:
                raise ValueError
            encoded, signature = token.split(".")
            data = encoded.encode("ascii")
            expected = hmac.new(self._key, data, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, signature):
                raise ValueError
            raw = base64.b64decode(data + b"=" * (-len(data) % 4), altchars=b"-_", validate=True)
            payload = json.loads(raw)
            if not isinstance(payload, dict) or set(payload) != {"v", "c", "s", "a", "h", "l", "e"}:
                raise ValueError
            if (
                type(payload["v"]) is not int
                or payload["v"] != 1
                or payload["c"] != conversation.conversation_id
                or payload["s"] != _scope_digest(access)
                or type(payload["e"]) is not int
                or _epoch_microseconds(now) >= payload["e"]
                or type(limit) is not int
                or payload["l"] != limit
            ):
                raise ValueError
            _bounds(payload["a"], payload["h"], payload["l"], conversation.last_sequence)
            return MessagePageCursor(payload["a"], payload["h"])
        except (ValueError, TypeError, KeyError, UnicodeError, InvalidValue) as exc:
            raise InvalidValue("invalid conversation cursor") from exc
