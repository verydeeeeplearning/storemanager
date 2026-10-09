"""Private current-authority execution metadata; no source text or run identity is returned."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess


class ManagerMessageRunReadPort(Protocol):
    def running_message_ids(
        self,
        conversation_id: str,
        access: ConversationAccess,
        *,
        message_ids: tuple[str, ...],
        now: datetime,
    ) -> frozenset[str]:
        """Return only source IDs bound to a current authorized nonterminal agent run.

        Recheck private owner, current store membership and source retention in
        the RLS transaction. No stored binding/source is the legacy empty result.
        Preserve the independently completed message-processing receipt.
        """
        ...
