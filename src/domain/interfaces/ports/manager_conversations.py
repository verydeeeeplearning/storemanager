"""Private durable intake; atomicity and current authorization are adapter duties."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import (
        ConversationAccess,
        ConversationMessage,
        DueManagerMessage,
        ManagerConversation,
        MessageAcceptedReceipt,
        MessageProcessingReceipt,
    )
    from src.domain.entities.manager_conversation_activity import ConversationActivity
    from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity
    from src.domain.services.conversation_cursor import (
        ConversationActivityCursor,
        ConversationListCursor,
    )


class ManagerConversationRepositoryPort(Protocol):
    """No method grants authority to approve or execute business effects.

    All reads, writes and idempotency replays revalidate private ownership,
    current membership and retention. Append locks the conversation, checks a
    scope-bound request hash, then persists message, processing receipt and
    sequence/version increment in one transaction. Replaying a committed request
    is checked before stale-version rejection; a changed request is a conflict.
    No HTTP success may precede commit. Body references are privacy-processed,
    tenant/owner-bound content, not unverified references accepted from clients.
    """

    def activities(
        self,
        conversation_id: str,
        access: ConversationAccess,
        *,
        as_of: datetime,
        before: ConversationActivityCursor | None,
        limit: int,
        now: datetime,
    ) -> tuple[ConversationActivity, ...]: ...

    def message_sequence(
        self, conversation_id: str, message_id: str, access: ConversationAccess, *, now: datetime
    ) -> int | None: ...

    def create(
        self,
        conversation: ManagerConversation,
        access: ConversationAccess,
        *,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> ManagerConversation: ...

    def load(
        self, conversation_id: str, access: ConversationAccess, *, now: datetime
    ) -> ManagerConversation: ...

    def owned_conversations(
        self,
        access: ConversationAccess,
        *,
        before: ConversationListCursor | None,
        limit: int,
        now: datetime,
    ) -> tuple[ManagerConversation, ...]:
        """Unexpired conversations owned by the actor, newest `updated_at` first.

        Keyset order is (updated_at DESC, conversation_id DESC), strictly after
        `before`. Callers still revalidate each row against the current scope.
        """
        ...

    def append(
        self,
        message: ConversationMessage,
        processing: MessageProcessingReceipt,
        access: ConversationAccess,
        *,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> MessageAcceptedReceipt: ...

    def messages(
        self,
        conversation_id: str,
        access: ConversationAccess,
        *,
        after_sequence: int,
        high_watermark: int,
        limit: int,
        now: datetime,
    ) -> tuple[ConversationMessage, ...]: ...


class ManagerConversationAccessPort(Protocol):
    def resolve(self, identity: AuthoringIdentity) -> ConversationAccess:
        """Resolve current authority; owner/HQ retain canonical tenant-wide access.

        A store-bound role's selected JWT store may narrow its membership scope.
        """
        ...


class ManagerConversationStorePort(ManagerConversationRepositoryPort, Protocol):
    def processing_receipt(
        self, message_id: str, access: ConversationAccess, *, now: datetime
    ) -> MessageProcessingReceipt | None: ...

    def append_text(
        self,
        conversation_id: str,
        access: ConversationAccess,
        body: str,
        *,
        client_message_id: str,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
        selected_store_id: str | None = None,
        interaction_mode: str | None = None,
        interaction_choice_required: bool = False,
        target_case_id: str | None = None,
        selected_workflow_id: str | None = None,
        expected_workflow_revision: int | None = None,
    ) -> MessageAcceptedReceipt:
        """Privacy preparation + private content + message + receipt commit atomically."""
        ...

    def read_content(self, body_ref: str, access: ConversationAccess, *, now: datetime) -> str:
        """Revalidate private owner/scope/expiry; never accept a free storage URL."""
        ...


class ManagerMessageProcessingPort(Protocol):
    """A worker can publish only through an unexpired, matching generation.

    The adapter atomically claims/reclaims a due receipt, then rechecks current
    owner/store authority. Model calls occur outside that short transaction.
    Complete atomically appends the result and settles the processing receipt;
    it must check the lease generation and current authorization again. A stale
    worker may neither append a result nor replace a newer processing state.
    """

    def renew(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        expected_generation: int,
        now: datetime,
        lease_seconds: int,
    ) -> MessageProcessingReceipt:
        """Renew the matching live lease on the adapter's authoritative clock."""
        ...

    def claim_or_renew(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        expected_generation: int,
        now: datetime,
        lease_seconds: int,
        max_attempts: int,
    ) -> MessageProcessingReceipt | None:
        """Acquire one worker step against its observed, nonnegative generation.

        After locking, persistent adapters use DB time and current authority:
        renew a matching live same-owner lease, or claim/reclaim due work.
        A changed generation, another live owner, future retry or terminal receipt
        returns None without allocating a run. Domain/fake adapters use ``now``.
        Renew preserves generation/attempts; reclaim advances both. This is not
        an exclusive pass token: durable run/publication fences still own effects.
        The existing direct claim method continues to reject any live lease.
        """
        ...

    def claim(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        now: datetime,
        lease_seconds: int,
        max_attempts: int,
    ) -> MessageProcessingReceipt | None:
        """Claim due work using the adapter's authoritative current time.

        Domain/fake adapters use ``now`` for deterministic transitions. Persistent
        claims use DB time after locking for due/reclaim and lease calculation;
        the supplied clock remains available to domain/fake adapters.
        """
        ...

    def complete(
        self,
        message_id: str,
        access: ConversationAccess,
        result: ConversationMessage,
        *,
        owner: str,
        expected_generation: int,
        now: datetime,
    ) -> MessageProcessingReceipt: ...

    def fail(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        expected_generation: int,
        now: datetime,
        error_code: str,
        max_attempts: int,
        retry_at: datetime | None = None,
    ) -> MessageProcessingReceipt:
        """Fail only a currently live matching lease using authoritative time.

        Absolute retry requests retain their original server ``now`` future check.
        Persistent adapters independently check current lease freshness on DB
        time and preserve a future retry or minimally clamp an already-due retry.
        """
        ...

    def due_messages(self, *, tenant_id: str, limit: int) -> tuple[DueManagerMessage, ...]:
        """Trusted worker discovery of pending or claimed receipts, oldest first.

        Metadata only, via the maintenance role; the database clock decides due-ness.
        Callers must claim through the RLS-bound path, which rechecks current access.
        """
        ...

    def retire_unprocessable(
        self, *, tenant_id: str, message_id: str, now: datetime
    ) -> MessageProcessingReceipt | None:
        """Metadata-only maintenance for revoked ownership/scope or expired retention.

        The trusted worker adapter verifies the current DB condition itself;
        callers cannot select a reason or turn off a currently authorized item.
        Atomically fence outstanding claims without reading/returning content or
        granting private access to a service principal. No change returns None.
        Terminal history is preserved. This is not a client-facing mutation.
        """
        ...
