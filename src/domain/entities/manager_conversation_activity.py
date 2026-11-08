"""A private read projection; original notes and replies remain the records."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from src.domain.entities.manager_responsibility import _aware, _integer, _uuid
from src.domain.errors import InvalidValue
from src.domain.value_objects.manager import CaseLifecycle


@dataclass(frozen=True)
class ConversationActivity:
    activity_id: str
    kind: Literal["artifact", "question", "feedback", "reply"]
    note_id: str
    case_id: str
    store_id: str
    body: str
    created_at: datetime
    source_message_id: str | None
    case_version: int
    case_state: CaseLifecycle
    expires_at: datetime
    observed_at: datetime
    reply_idempotency_key: str | None

    def __post_init__(self) -> None:
        prefix, _, identifier = self.activity_id.partition(":")
        if prefix not in {"note", "reply"} or self.kind not in {
            "artifact",
            "question",
            "feedback",
            "reply",
        }:
            raise InvalidValue("invalid conversation activity kind")
        _uuid(identifier, "activity id")
        if (self.kind == "reply") != (prefix == "reply") or (
            prefix == "note" and identifier != self.note_id
        ):
            raise InvalidValue("activity identity differs from its original record")
        for name in ("note_id", "case_id", "store_id"):
            _uuid(getattr(self, name), name)
        if self.source_message_id is not None:
            _uuid(self.source_message_id, "source message id")
        _aware(self.created_at, "activity created_at")
        _aware(self.expires_at, "activity expires_at")
        _aware(self.observed_at, "activity observed_at")
        if self.expires_at <= self.created_at:
            raise InvalidValue("activity must have retained time")
        _integer(self.case_version, "activity Case version", minimum=1)
        if not isinstance(self.case_state, CaseLifecycle):
            raise InvalidValue("activity Case state is not canonical")
        if not self.body.strip():
            raise InvalidValue("activity must retain its original body")
        if self.kind == "reply":
            if (
                self.reply_idempotency_key is None
                or not 1 <= len(self.reply_idempotency_key) <= 200
            ):
                raise InvalidValue("a reply activity requires its original command identity")
        elif self.reply_idempotency_key is not None:
            raise InvalidValue("only replies have a reply command identity")
