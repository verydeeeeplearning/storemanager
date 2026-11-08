"""PLAN_68 private conversation and fenced message-processing contracts.

Message acceptance acknowledges durable intake only. It grants no business
authority and never proves that a case, responsibility or external effect ended.
Repositories must persist message + processing receipt in one transaction and
compare the claim generation again when committing a worker result.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied


def _uuid(value: str, name: str) -> None:
    try:
        UUID(value)
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue(f"{name} must be a UUID") from exc


def _required(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidValue(f"{name} is required")


def _aware(value: datetime, name: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{name} must be timezone-aware")


def _integer(value: int, name: str, minimum: int = 0) -> None:
    if type(value) is not int or value < minimum:
        raise InvalidValue(f"{name} must be an integer >= {minimum}")


@dataclass(frozen=True, slots=True)
class ConversationAccess:
    """Current verified identity; never construct from client-supplied scope."""

    tenant_id: str
    actor_id: str
    authorized_store_ids: frozenset[str]
    role: str

    def __post_init__(self) -> None:
        _uuid(self.tenant_id, "tenant_id")
        _uuid(self.actor_id, "actor_id")
        if self.role not in {"owner", "hq_admin", "store_manager", "staff", "auditor"}:
            raise InvalidValue("role must come from the authenticated product identity")
        if not isinstance(self.authorized_store_ids, frozenset):
            raise InvalidValue("authorized_store_ids must be immutable")
        for store_id in self.authorized_store_ids:
            _uuid(store_id, "store_id")


@dataclass(frozen=True, slots=True)
class DueManagerMessage:
    """Worker discovery metadata; carries no content and grants no access by itself.

    The worker must re-resolve current access for `owner_actor_id` and claim the
    receipt through the RLS-bound repository before any processing.
    """

    tenant_id: str
    message_id: str
    owner_actor_id: str
    owner_role: str

    def __post_init__(self) -> None:
        for name in ("tenant_id", "message_id", "owner_actor_id"):
            _uuid(getattr(self, name), name)
        if self.owner_role not in {"owner", "hq_admin", "store_manager"}:
            raise InvalidValue("owner_role must be a manager-conversation role")


@dataclass(frozen=True, slots=True)
class ManagerConversation:
    conversation_id: str
    tenant_id: str
    owner_actor_id: str
    store_ids: tuple[str, ...]
    version: int
    last_sequence: int
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    retention_policy_ref: str
    status: str = "active"

    def __post_init__(self) -> None:
        for name in ("conversation_id", "tenant_id", "owner_actor_id"):
            _uuid(getattr(self, name), name)
        if not isinstance(self.store_ids, tuple) or not self.store_ids:
            raise InvalidValue("store_ids must be a nonempty immutable scope")
        if len(self.store_ids) != len(set(self.store_ids)):
            raise InvalidValue("store_ids must be unique")
        for store_id in self.store_ids:
            _uuid(store_id, "store_id")
        _integer(self.version, "version", 1)
        _integer(self.last_sequence, "last_sequence")
        for name in ("created_at", "updated_at", "expires_at"):
            _aware(getattr(self, name), name)
        if self.updated_at < self.created_at or self.expires_at <= self.created_at:
            raise InvalidValue("conversation timestamps are inconsistent")
        _required(self.retention_policy_ref, "retention_policy_ref")
        if self.status not in {"active", "archived"}:
            raise InvalidValue("unsupported conversation status")


def require_conversation_access(
    conversation: ManagerConversation,
    access: ConversationAccess,
    *,
    now: datetime,
    for_write: bool = False,
) -> None:
    _aware(now, "now")
    if (
        conversation.tenant_id != access.tenant_id
        or conversation.owner_actor_id != access.actor_id
        or not set(conversation.store_ids).issubset(access.authorized_store_ids)
        or now >= conversation.expires_at
    ):
        # Do not disclose whether the missing condition was ownership or scope.
        raise PermissionDenied("conversation is not accessible")
    if for_write and conversation.status != "active":
        raise IllegalTransition("conversation is not writable")


@dataclass(frozen=True, slots=True)
class PreparedConversationContent:
    """Reference returned after privacy processing; not a raw-text bypass."""

    body_ref: str
    content_sha256: str
    retention_policy_ref: str
    prepared_at: datetime

    def __post_init__(self) -> None:
        _required(self.body_ref, "body_ref")
        _required(self.retention_policy_ref, "retention_policy_ref")
        if not re.fullmatch(r"[0-9a-f]{64}", self.content_sha256):
            raise InvalidValue("content_sha256 must be a SHA-256 digest")
        _aware(self.prepared_at, "prepared_at")


@dataclass(frozen=True, slots=True)
class ConversationMessage:
    tenant_id: str
    conversation_id: str
    message_id: str
    client_message_id: str
    sequence: int
    role: str
    content: PreparedConversationContent
    created_at: datetime
    selected_store_id: str | None = None
    interaction_mode: str | None = None
    interaction_choice_required: bool = False
    target_case_id: str | None = None
    selected_workflow_id: str | None = None
    expected_workflow_revision: int | None = None
    workflow_run_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("tenant_id", "conversation_id", "message_id", "client_message_id"):
            _uuid(getattr(self, name), name)
        _integer(self.sequence, "sequence", 1)
        if self.role not in {"user", "assistant"}:
            raise InvalidValue("untrusted content cannot become a system message")
        if not isinstance(self.content, PreparedConversationContent):
            raise InvalidValue("content must be prepared")
        _aware(self.created_at, "created_at")
        if self.content.prepared_at > self.created_at:
            raise InvalidValue("content must be prepared before message acceptance")
        if self.selected_store_id is not None:
            _uuid(self.selected_store_id, "selected_store_id")
        if self.interaction_mode is not None:
            from src.domain.entities.manager_interaction import validate_interaction_mode

            validate_interaction_mode(self.interaction_mode)
        if type(self.interaction_choice_required) is not bool:
            raise InvalidValue("interaction choice marker must be boolean")
        from src.domain.entities.store_workflow import validate_workflow_selection

        validate_workflow_selection(
            self.selected_workflow_id,
            self.expected_workflow_revision,
            selected_store_id=self.selected_store_id,
            target_case_id=self.target_case_id,
            interaction_mode=self.interaction_mode,
            interaction_choice_required=self.interaction_choice_required,
        )
        if self.selected_workflow_id is not None and self.role != "user":
            raise InvalidValue("only a user message can select a workflow")
        if self.workflow_run_id is not None:
            _uuid(self.workflow_run_id, "workflow_run_id")
            if self.selected_workflow_id is None:
                raise InvalidValue("workflow execution requires its selected definition")
        if self.target_case_id is not None:
            _uuid(self.target_case_id, "target_case_id")
            if (
                self.role != "user"
                or self.interaction_mode is not None
                or self.interaction_choice_required
            ):
                raise InvalidValue("an existing Task message cannot declare a new Task choice")


class MessageProcessingStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class MessageProcessingReceipt:
    tenant_id: str
    conversation_id: str
    message_id: str
    status: MessageProcessingStatus
    available_at: datetime
    claim_generation: int = 0
    attempts: int = 0
    lease_owner: str | None = None
    lease_until: datetime | None = None
    result_message_id: str | None = None
    error_code: str | None = None

    def __post_init__(self) -> None:
        for name in ("tenant_id", "conversation_id", "message_id"):
            _uuid(getattr(self, name), name)
        if not isinstance(self.status, MessageProcessingStatus):
            raise InvalidValue("invalid processing status")
        _aware(self.available_at, "available_at")
        _integer(self.claim_generation, "claim_generation")
        _integer(self.attempts, "attempts")
        if self.error_code is not None and not re.fullmatch(
            r"[a-z][a-z0-9_]{0,63}", self.error_code
        ):
            raise InvalidValue("error_code must be a bounded code, not provider text")
        if self.status is MessageProcessingStatus.PROCESSING:
            if self.lease_owner is None or self.lease_until is None:
                raise InvalidValue("processing requires a lease")
            _required(self.lease_owner, "lease_owner")
            _aware(self.lease_until, "lease_until")
            if self.claim_generation < 1 or self.attempts < 1:
                raise InvalidValue("processing requires a claimed generation")
        elif self.lease_owner is not None or self.lease_until is not None:
            raise InvalidValue("only processing may hold a lease")
        if self.status is MessageProcessingStatus.COMPLETED:
            if self.result_message_id is None:
                raise InvalidValue("completed processing requires a durable result")
            _uuid(self.result_message_id, "result_message_id")
            if self.result_message_id == self.message_id or self.error_code is not None:
                raise InvalidValue("invalid completed processing result")
        elif self.result_message_id is not None:
            raise InvalidValue("unfinished processing cannot publish a result")
        if self.status is MessageProcessingStatus.FAILED and self.error_code is None:
            raise InvalidValue("failed processing requires an error code")


@dataclass(frozen=True, slots=True)
class MessageAcceptedReceipt:
    message_id: str
    client_message_id: str
    conversation_id: str
    sequence: int
    conversation_version: int
    accepted_at: datetime
    processing: MessageProcessingReceipt

    def __post_init__(self) -> None:
        for name in ("message_id", "client_message_id", "conversation_id"):
            _uuid(getattr(self, name), name)
        _integer(self.sequence, "sequence", 1)
        _integer(self.conversation_version, "conversation_version", 1)
        _aware(self.accepted_at, "accepted_at")
        if not isinstance(self.processing, MessageProcessingReceipt) or (
            self.processing.message_id != self.message_id
            or self.processing.conversation_id != self.conversation_id
        ):
            raise InvalidValue("processing receipt must belong to the accepted message")


def claim_message_processing(
    receipt: MessageProcessingReceipt,
    *,
    owner: str,
    now: datetime,
    lease_seconds: int,
    max_attempts: int = 3,
) -> MessageProcessingReceipt:
    _required(owner, "owner")
    _aware(now, "now")
    _integer(lease_seconds, "lease_seconds", 1)
    _integer(max_attempts, "max_attempts", 1)
    if lease_seconds > 300:
        raise InvalidValue("message lease cannot exceed 300 seconds")
    if receipt.status is MessageProcessingStatus.PROCESSING:
        if receipt.lease_until is None or now < receipt.lease_until:
            raise IllegalTransition("message processing is already leased")
    elif receipt.status is not MessageProcessingStatus.PENDING or now < receipt.available_at:
        raise IllegalTransition("message processing is not due")
    if receipt.attempts >= max_attempts:
        return replace(
            receipt,
            status=MessageProcessingStatus.FAILED,
            lease_owner=None,
            lease_until=None,
            error_code="attempt_limit",
        )
    return replace(
        receipt,
        status=MessageProcessingStatus.PROCESSING,
        lease_owner=owner,
        lease_until=now + timedelta(seconds=lease_seconds),
        claim_generation=receipt.claim_generation + 1,
        attempts=receipt.attempts + 1,
        error_code=None,
    )


def _require_claim(
    receipt: MessageProcessingReceipt, owner: str, generation: int, now: datetime
) -> None:
    _aware(now, "now")
    _integer(generation, "generation", 1)
    if (
        receipt.status is not MessageProcessingStatus.PROCESSING
        or receipt.lease_owner != owner
        or receipt.claim_generation != generation
        or receipt.lease_until is None
        or now >= receipt.lease_until
    ):
        raise IllegalTransition("message processing claim is stale")


def complete_message_processing(
    receipt: MessageProcessingReceipt,
    *,
    owner: str,
    generation: int,
    now: datetime,
    result_message_id: str,
) -> MessageProcessingReceipt:
    _require_claim(receipt, owner, generation, now)
    return replace(
        receipt,
        status=MessageProcessingStatus.COMPLETED,
        lease_owner=None,
        lease_until=None,
        result_message_id=result_message_id,
        error_code=None,
    )


def renew_message_processing(
    receipt: MessageProcessingReceipt,
    *,
    owner: str,
    generation: int,
    now: datetime,
    lease_seconds: int,
) -> MessageProcessingReceipt:
    """Retain current attempt ownership; renewal never revives a stale claim."""
    _require_claim(receipt, owner, generation, now)
    _integer(lease_seconds, "lease_seconds", 1)
    if lease_seconds > 300:
        raise InvalidValue("message lease cannot exceed 300 seconds")
    assert receipt.lease_until is not None
    return replace(
        receipt, lease_until=max(receipt.lease_until, now + timedelta(seconds=lease_seconds))
    )


def fail_message_processing(
    receipt: MessageProcessingReceipt,
    *,
    owner: str,
    generation: int,
    now: datetime,
    error_code: str,
    max_attempts: int,
    retry_at: datetime | None = None,
    retry_requested_at: datetime | None = None,
) -> MessageProcessingReceipt:
    """Lease freshness and the original future retry request use separate clocks."""
    _require_claim(receipt, owner, generation, now)
    _integer(max_attempts, "max_attempts", 1)
    requested_at = now if retry_requested_at is None else retry_requested_at
    _aware(requested_at, "retry_requested_at")
    if retry_at is not None:
        _aware(retry_at, "retry_at")
        if retry_at <= requested_at:
            raise InvalidValue("retry_at must follow the failed attempt")
    retry = retry_at is not None and receipt.attempts < max_attempts
    return replace(
        receipt,
        status=MessageProcessingStatus.PENDING if retry else MessageProcessingStatus.FAILED,
        available_at=retry_at if retry and retry_at is not None else receipt.available_at,
        lease_owner=None,
        lease_until=None,
        error_code=error_code,
    )


def retire_message_processing(
    receipt: MessageProcessingReceipt, *, reason: str, now: datetime
) -> MessageProcessingReceipt:
    """Apply an adapter-verified revocation/expiry without reopening private access."""
    _aware(now, "now")
    if reason not in {"access_revoked", "retention_expired"}:
        raise InvalidValue("retirement requires a verified access or retention condition")
    if receipt.status in {MessageProcessingStatus.COMPLETED, MessageProcessingStatus.FAILED}:
        return receipt
    return replace(
        receipt,
        status=MessageProcessingStatus.FAILED,
        claim_generation=receipt.claim_generation + 1,
        lease_owner=None,
        lease_until=None,
        error_code=reason,
    )
