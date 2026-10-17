"""PLAN_70 wake identity: authority is verified by ports, never by the model."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import NAMESPACE_URL, uuid5

from src.domain.entities.manager_conversation import ConversationAccess, _aware, _uuid
from src.domain.errors import InvalidValue, PermissionDenied


class ManagerAgentWakeupKind(StrEnum):
    MESSAGE = "message"
    SCHEDULED = "scheduled"
    SOURCE_RECEIPT = "source_receipt"
    RESPONSIBILITY_ROUND = "responsibility_round"
    MORNING_CHECK = "morning_check"
    DERIVED_TASK = "derived_task"


@dataclass(frozen=True, slots=True)
class ManagerAgentWakeup:
    tenant_id: str
    kind: ManagerAgentWakeupKind
    source_id: str
    acting_for_actor_id: str
    acting_for_role: str
    store_id: str
    source_sha256: str
    prepared_at: datetime
    expires_at: datetime
    conversation_id: str | None = None
    subject_id: str | None = None
    occurrence_key: str | None = None

    def __post_init__(self) -> None:
        for name in ("tenant_id", "source_id", "acting_for_actor_id", "store_id"):
            _uuid(getattr(self, name), name)
        if not isinstance(self.kind, ManagerAgentWakeupKind):
            raise InvalidValue("wakeup kind is outside the manager vocabulary")
        if self.acting_for_role not in {"owner", "hq_admin", "store_manager"}:
            raise InvalidValue("manager wakeup requires an operations role")
        if not isinstance(self.source_sha256, str) or not re.fullmatch(
            r"[0-9a-f]{64}", self.source_sha256
        ):
            raise InvalidValue("wakeup source requires its canonical content hash")
        for name in ("prepared_at", "expires_at"):
            _aware(getattr(self, name), name)
        if self.prepared_at >= self.expires_at:
            raise InvalidValue("wakeup source has no live retention interval")
        if self.kind is ManagerAgentWakeupKind.MESSAGE:
            if self.conversation_id is None:
                raise InvalidValue("message wakeups require a private conversation")
            _uuid(self.conversation_id, "conversation_id")
            if self.subject_id is not None or self.occurrence_key is not None:
                raise InvalidValue("a message wakeup is bound only to its message")
        else:
            if self.subject_id is None:
                raise InvalidValue("scheduled or event wakeups require their target subject")
            _uuid(self.subject_id, "subject_id")
            if self.conversation_id is not None:
                _uuid(self.conversation_id, "conversation_id")
        if self.kind in {
            ManagerAgentWakeupKind.SCHEDULED,
            ManagerAgentWakeupKind.RESPONSIBILITY_ROUND,
            ManagerAgentWakeupKind.MORNING_CHECK,
            ManagerAgentWakeupKind.DERIVED_TASK,
        }:
            if not isinstance(self.occurrence_key, str) or not re.fullmatch(
                r"[A-Za-z0-9:+_.-]{1,100}", self.occurrence_key
            ):
                raise InvalidValue("scheduled wakeups require a bounded occurrence key")
        elif self.occurrence_key is not None:
            raise InvalidValue("an unscheduled wakeup cannot acquire a new occurrence")

    @property
    def idempotency_key(self) -> str:
        key = f"manager-agent:{self.kind.value}:{self.source_id}"
        if self.subject_id is not None:
            key += f":{self.subject_id}"
        if self.occurrence_key is not None:
            key += f":{self.occurrence_key}"
        return key

    @property
    def run_id(self) -> str:
        return str(uuid5(NAMESPACE_URL, f"store-os:run:{self.tenant_id}:{self.idempotency_key}"))


def select_manager_wakeup_store(
    store_ids: tuple[str, ...],
    access: ConversationAccess,
    *,
    selected_store_id: str | None = None,
) -> str | None:
    """A missing multi-store selection permits a question and no agent run."""
    if not store_ids or not set(store_ids).issubset(access.authorized_store_ids):
        raise PermissionDenied("manager wakeup scope is unavailable")
    if selected_store_id is not None:
        if selected_store_id not in store_ids:
            raise PermissionDenied("selected store is outside this conversation")
        return selected_store_id
    return store_ids[0] if len(store_ids) == 1 else None
