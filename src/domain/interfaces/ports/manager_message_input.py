"""Current private message/claim input reads; no model call or publication authority."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_intelligence import ManagerIntelligenceInput
    from src.domain.entities.manager_message_input import ManagerMessageInputSnapshot


class ManagerMessageInputSourcePort(Protocol):
    def load_claimed(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        processor_owner: str,
        generation: int,
        now: datetime,
    ) -> ManagerMessageInputSnapshot:
        """Read with current authority and the source owner's canonical clock.

        ``now`` supplies the domain/fake clock. Persistent sources use their
        database clock after locking for loaded_at, claim and input expiry.
        """
        ...

    def validate_interpretation(
        self,
        value: ManagerIntelligenceInput,
        access: ConversationAccess,
        *,
        processor_owner: str,
        now: datetime,
    ) -> datetime:
        """Recheck current source, membership, names and live processing generation.

        This validates canonical message interpretation inputs only. Planning
        inputs additionally require their real workload/source owners.
        Return the aware source-owner clock after validation and lock waits.
        Persistent sources evaluate timing on their current database clock;
        model freshness must use that same clock, without rebinding the input.
        """
        ...
