"""Signed message pagination; current authorization is checked on every decode."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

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


@dataclass(frozen=True, slots=True)
class ConversationListCursor:
    """Keyset position: the last listed conversation, newest-first order."""

    before_updated_at: datetime
    before_conversation_id: str


@dataclass(frozen=True, slots=True)
class ConversationActivityCursor:
    as_of: datetime
    before_created_at: datetime
    before_key: str


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_LIST_KEY_PURPOSE = b"storeos.manager.conversation-list.v1"


def _scope_digest(access: ConversationAccess) -> str:
    value = [access.tenant_id, access.actor_id, access.role, sorted(access.authorized_store_ids)]
    return hashlib.sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def _epoch_microseconds(value: datetime) -> int:
    delta = value - _EPOCH
    return delta.days * 86_400_000_000 + delta.seconds * 1_000_000 + delta.microseconds


def _sign(key: bytes, payload: dict[str, object]) -> str:
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).rstrip(b"=")
    return encoded.decode("ascii") + "." + hmac.new(key, encoded, hashlib.sha256).hexdigest()


def _verified_payload(key: bytes, token: str, keys: set[str]) -> dict[str, Any]:
    """Raise ValueError/TypeError unless the token is ours, untampered and has exactly `keys`."""
    if not isinstance(token, str) or len(token) > 2048:
        raise ValueError
    encoded, signature = token.split(".")
    data = encoded.encode("ascii")
    expected = hmac.new(key, data, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise ValueError
    raw = base64.b64decode(data + b"=" * (-len(data) % 4), altchars=b"-_", validate=True)
    payload = json.loads(raw)
    if not isinstance(payload, dict) or set(payload) != keys:
        raise ValueError
    return payload


def _lifetime(ttl: timedelta) -> None:
    if not timedelta(0) < ttl <= timedelta(hours=1):
        raise InvalidValue("conversation cursor lifetime must be within one hour")


def _limit(limit: int) -> None:
    if type(limit) is not int or not 1 <= limit <= 100:
        raise InvalidValue("invalid conversation cursor bounds")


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
        # The list cursor gets its own derived key so the two cursor kinds never share a MAC.
        self._list_key = hmac.new(key, _LIST_KEY_PURPOSE, hashlib.sha256).digest()
        self._activity_key = hmac.new(
            key, b"storeos.manager.conversation-activity.v1", hashlib.sha256
        ).digest()

    def encode_activity(
        self,
        conversation: ManagerConversation,
        access: ConversationAccess,
        *,
        before: ConversationActivityCursor,
        limit: int,
        now: datetime,
    ) -> str:
        require_conversation_access(conversation, access, now=now)
        _limit(limit)
        return _sign(
            self._activity_key,
            {
                "v": 1,
                "c": conversation.conversation_id,
                "s": _scope_digest(access),
                "a": _epoch_microseconds(before.as_of),
                "t": _epoch_microseconds(before.before_created_at),
                "i": before.before_key,
                "l": limit,
                "e": _epoch_microseconds(min(conversation.expires_at, now + timedelta(minutes=10))),
            },
        )

    def decode_activity(
        self,
        token: str,
        conversation: ManagerConversation,
        access: ConversationAccess,
        *,
        limit: int,
        now: datetime,
    ) -> ConversationActivityCursor:
        require_conversation_access(conversation, access, now=now)
        try:
            _limit(limit)
            value = _verified_payload(
                self._activity_key, token, {"v", "c", "s", "a", "t", "i", "l", "e"}
            )
            if (
                value["v"] != 1
                or value["c"] != conversation.conversation_id
                or value["s"] != _scope_digest(access)
                or value["l"] != limit
                or any(type(value[key]) is not int for key in ("v", "a", "t", "l", "e"))
                or _epoch_microseconds(now) >= value["e"]
                or not isinstance(value["i"], str)
                or re.fullmatch(r"(?:note|reply):[0-9a-f-]{36}", value["i"]) is None
                or value["t"] > value["a"]
                or value["a"] > _epoch_microseconds(now)
            ):
                raise ValueError
            UUID(value["i"].partition(":")[2])
            return ConversationActivityCursor(
                _EPOCH + timedelta(microseconds=value["a"]),
                _EPOCH + timedelta(microseconds=value["t"]),
                value["i"],
            )
        except (ValueError, TypeError, KeyError, OverflowError, UnicodeError, InvalidValue) as exc:
            raise InvalidValue("invalid conversation activity cursor") from exc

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
        _lifetime(ttl)
        payload: dict[str, object] = {
            "v": 1,
            "c": conversation.conversation_id,
            "s": _scope_digest(access),
            "a": after_sequence,
            "h": high_watermark,
            "l": limit,
            "e": _epoch_microseconds(min(now + ttl, conversation.expires_at)),
        }
        return _sign(self._key, payload)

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
            payload = _verified_payload(self._key, token, {"v", "c", "s", "a", "h", "l", "e"})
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

    def encode_list(
        self,
        access: ConversationAccess,
        *,
        before: ConversationListCursor,
        now: datetime,
        limit: int,
        ttl: timedelta = timedelta(minutes=15),
    ) -> str:
        _limit(limit)
        _lifetime(ttl)
        payload: dict[str, object] = {
            "v": 1,
            "s": _scope_digest(access),
            "u": _epoch_microseconds(before.before_updated_at),
            "i": before.before_conversation_id,
            "l": limit,
            "e": _epoch_microseconds(now + ttl),
        }
        return _sign(self._list_key, payload)

    def decode_list(
        self, token: str, access: ConversationAccess, *, now: datetime, limit: int
    ) -> ConversationListCursor:
        """A changed actor or store scope invalidates the cursor instead of widening it."""
        try:
            _limit(limit)
            payload = _verified_payload(self._list_key, token, {"v", "s", "u", "i", "l", "e"})
            position, conversation_id = payload["u"], payload["i"]
            if (
                type(payload["v"]) is not int
                or payload["v"] != 1
                or payload["s"] != _scope_digest(access)
                or type(payload["e"]) is not int
                or _epoch_microseconds(now) >= payload["e"]
                or type(position) is not int
                or not isinstance(conversation_id, str)
                or payload["l"] != limit
            ):
                raise ValueError
            return ConversationListCursor(
                _EPOCH + timedelta(microseconds=position), str(UUID(conversation_id))
            )
        except (ValueError, TypeError, KeyError, UnicodeError, InvalidValue) as exc:
            raise InvalidValue("invalid conversation cursor") from exc
