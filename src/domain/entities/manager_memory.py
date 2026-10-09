"""Store-scoped, untrusted facts/preferences and approval-bound behavior memory."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.domain.errors import InvalidValue
from src.domain.services.approval_proposal_identity import AGENT_PROPOSER_ACTOR_ID

MAX_MEMORY_BYTES = 4000


class MemoryCategory(StrEnum):
    STORE_FACT = "store_fact"
    OWNER_PREFERENCE = "owner_preference"
    BEHAVIOR_RULE = "behavior_rule"


class MemoryStatus(StrEnum):
    ACTIVE = "active"
    PENDING_APPROVAL = "pending_approval"
    FORGOTTEN = "forgotten"


class MemoryReviewStatus(StrEnum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    STALE = "stale"


def memory_uuid(value: str, name: str) -> str:
    try:
        normalized = str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue(f"{name} must be a UUID") from exc
    if normalized != value:
        raise InvalidValue(f"{name} must be a canonical UUID")
    return value


def memory_key(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 200
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise InvalidValue("memory idempotency key must be bounded printable text")
    return value


def memory_digest(value: dict[str, object]) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


@dataclass(frozen=True, slots=True)
class ManagerMemory:
    memory_id: str
    tenant_id: str
    store_id: str
    category: MemoryCategory
    text: str
    version: int
    status: MemoryStatus
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    retention_policy_ref: str
    acting_for_actor_id: str
    approval_id: str | None = None
    preview_hash: str | None = None
    review_status: MemoryReviewStatus = MemoryReviewStatus.NOT_REQUIRED

    def __post_init__(self) -> None:
        from src.domain.services.checkpoint_safety import mask_identity_in_model_text

        for name in ("memory_id", "tenant_id", "store_id", "acting_for_actor_id"):
            memory_uuid(getattr(self, name), name)
        if not isinstance(self.category, MemoryCategory) or not isinstance(
            self.status, MemoryStatus
        ):
            raise InvalidValue("memory category and status must be typed values")
        if not isinstance(self.review_status, MemoryReviewStatus):
            raise InvalidValue("memory review status must be a typed value")
        if type(self.version) is not int or self.version < 1:
            raise InvalidValue("memory version must be a positive integer")
        for name in ("created_at", "updated_at", "expires_at"):
            value = getattr(self, name)
            if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
                raise InvalidValue("memory timestamps must be timezone-aware")
        if self.updated_at < self.created_at or self.expires_at <= self.created_at:
            raise InvalidValue("memory timestamps are inconsistent")
        if not self.retention_policy_ref.strip() or len(self.retention_policy_ref) > 512:
            raise InvalidValue("memory requires an explicit retention policy")
        if (
            not isinstance(self.text, str)
            or len(self.text.encode()) > MAX_MEMORY_BYTES
            or mask_identity_in_model_text(self.text) != self.text
        ):
            raise InvalidValue("memory text must be bounded and privacy-prepared")
        if self.status is MemoryStatus.FORGOTTEN:
            if self.text or self.approval_id is not None or self.preview_hash is not None:
                raise InvalidValue("forgotten memory cannot retain content or approval payload")
        elif not self.text.strip():
            raise InvalidValue("memory text cannot be blank")
        if self.category is not MemoryCategory.BEHAVIOR_RULE and (
            self.status is MemoryStatus.PENDING_APPROVAL or self.approval_id is not None
        ):
            raise InvalidValue("only behavior memory may carry an approval")
        if self.approval_id is not None:
            memory_uuid(self.approval_id, "approval_id")
        if (self.approval_id is None) != (self.preview_hash is None):
            raise InvalidValue("approval identity and preview hash must travel together")
        if self.preview_hash is not None and self.preview_hash != memory_digest(
            memory_preview(self)
        ):
            raise InvalidValue("memory approval preview does not match its content")


def memory_preview(memory: ManagerMemory) -> dict[str, object]:
    """Freeze exactly what the owner reviews; a model-supplied flag grants nothing."""
    return {
        "schema": "manager_memory.v1",
        "tenant_id": memory.tenant_id,
        "store_id": memory.store_id,
        "memory_id": memory.memory_id,
        "version": memory.version,
        "category": memory.category.value,
        "text": memory.text,
        "action": f"매장 행동 규칙 기억: {memory.text}",
        "expires_at": memory.expires_at.isoformat(),
        "retention_policy_ref": memory.retention_policy_ref,
        "proposer_actor_id": AGENT_PROPOSER_ACTOR_ID,
        "acting_for_actor_id": memory.acting_for_actor_id,
    }
