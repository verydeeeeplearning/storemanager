"""Settle a complete private message result; plan requests alone confer no completion."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import (
        ConversationAccess,
        MessageProcessingReceipt,
    )


class ManagerMessageSettlementPort(Protocol):
    def settle(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        planning_runs: tuple[tuple[int, str], ...],
        pending_items: tuple[int, ...],
        now: datetime,
    ) -> MessageProcessingReceipt | None:
        """None waits for a complete result; terminal receipts require durable commit."""
        ...
