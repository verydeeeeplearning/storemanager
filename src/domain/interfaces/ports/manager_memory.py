"""Manager memory transactions revalidate current authority, including replay."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_memory import ManagerMemory


class ManagerMemoryRepositoryPort(Protocol):
    def save(
        self,
        memory: ManagerMemory,
        access: ConversationAccess,
        *,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> ManagerMemory:
        """Persist content/proposal/audit/receipt atomically, with current owner scope."""
        ...

    def list(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        for_context: bool,
        now: datetime,
    ) -> tuple[ManagerMemory, ...]:
        """Context includes only rules with an exact, current durable owner approval."""
        ...

    def forget(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        memory_id: str,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        now: datetime,
    ) -> ManagerMemory:
        """Remove content and associated proposal payloads; retain only audit/receipt."""
        ...

    def purge_expired(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        now: datetime,
    ) -> int: ...
