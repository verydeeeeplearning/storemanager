"""Private immutable model candidates are fenced independently from work acceptance."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_intelligence import (
        ManagerIntelligenceInput,
        ManagerInterpretationItem,
    )
    from src.domain.entities.manager_interpretation import ManagerInterpretationSnapshot
    from src.domain.interfaces.ports.sense import RunContext


class ManagerInterpretationRepositoryPort(Protocol):
    def get(
        self, value: ManagerIntelligenceInput, context: RunContext, access: ConversationAccess
    ) -> ManagerInterpretationSnapshot | None:
        """Recheck current source, private owner and run claim before any cached read."""
        ...

    def for_planning(
        self, value: ManagerIntelligenceInput, context: RunContext, access: ConversationAccess
    ) -> ManagerInterpretationSnapshot | None:
        """Read a live or successfully completed producer under the current private claim.

        Does not renew/reopen the producer or admit failed/cancelled history.
        """
        ...

    def save(
        self,
        value: ManagerIntelligenceInput,
        items: tuple[ManagerInterpretationItem, ...],
        context: RunContext,
        access: ConversationAccess,
    ) -> ManagerInterpretationSnapshot:
        """Atomically fence source/run, store once and reject changed replay.

        Persisted adapters timestamp the first checkpoint with their canonical
        database clock after the current source/run locks. Replay preserves that
        timestamp, the original input digest and expiry; host drift grants no
        new source lifetime or producer authority.

        Does not settle message processing, create a Decision, accept work or dispatch.
        """
        ...
