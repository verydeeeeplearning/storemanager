"""Frozen interpretation request delivery through the canonical agent run producer."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
    from src.domain.entities.manager_interpretation import ManagerMessageContinuation


class ManagerMessageRunHandoffPort(Protocol):
    def prepare(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        now: datetime,
    ) -> ManagerIntelligenceInput:
        """Freeze on the source owner's canonical clock, not worker wall time."""
        ...

    def ensure(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        salt_version: str,
    ) -> str:
        """Freeze request, canonical idempotent allocation, current-claim run link."""
        ...

    def advance(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        salt_version: str,
    ) -> ManagerMessageContinuation:
        """Read its linked completed interpretation and request each supported task plan."""
        ...
