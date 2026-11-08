"""Current private Task settings, CAS and durable command replay."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_interaction import InteractionDefault, TaskInteraction


class ManagerInteractionPort(Protocol):
    def get_default(
        self, access: ConversationAccess, *, store_id: str
    ) -> InteractionDefault | None: ...

    def change_default(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        mode: str,
        expected_version: int,
        idempotency_key: str,
    ) -> InteractionDefault: ...

    def get(
        self, access: ConversationAccess, *, store_id: str, case_id: str
    ) -> TaskInteraction | None: ...

    def change(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        case_id: str,
        mode: str,
        expected_version: int,
        idempotency_key: str,
    ) -> TaskInteraction:
        """Recheck current actor, membership, expiry on writes and replay.

        expected_version=0 creates the first explicit setting of a legacy Task.
        Commit setting, command receipt and audit atomically. Changing mode
        grants no effect authority and never satisfies a facts/approval wait.
        """
        ...
