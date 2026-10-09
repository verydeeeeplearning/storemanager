"""Atomic, current-authority intake for the autonomous manager runtime."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

from src.domain.interfaces.ports.manager_conversations import (
    ManagerConversationStorePort,
    ManagerMessageProcessingPort,
)

if TYPE_CHECKING:
    from src.domain.entities.manager_agent_wakeup import ManagerAgentWakeup
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.interfaces.ports.sense import RunContext


@dataclass(frozen=True, slots=True)
class ManagerAgentWakeupResult:
    status: Literal["created", "existing", "waiting", "selection_required"]
    run_id: str | None = None
    wakeup: ManagerAgentWakeup | None = None


class ManagerAgentWakeupsPort(Protocol):
    def ensure_message(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        generation: int,
        salt_version: str,
        selected_store_id: str | None = None,
    ) -> ManagerAgentWakeupResult:
        """Recheck membership/source/claim under conversation lock; allocate atomically.

        The saved message selection is authoritative. A replay retains its original
        run independent of claim generation. Another live conversation run leaves
        this input waiting. No store choice means no run and no tool authority.
        """
        ...

    def assert_current(self, context: RunContext) -> None:
        """Before every model/tool call recheck acting_for, service and source expiry."""
        ...

    def load_input(self, context: RunContext) -> str:
        """Return the privacy-processed live source after the same current checks."""
        ...


class ManagerAgentMessagesPort(Protocol):
    def assert_run_lease(self, context: RunContext) -> None:
        """Recheck the exact live graph lease/version/stop before model or tool calls."""
        ...

    def published_answer(self, context: RunContext) -> str | None:
        """Read the prior source answer after current private-source checks."""
        ...

    def bound_run(self, message_id: str, access: ConversationAccess) -> str | None:
        """Find the live source binding without reclaiming source-worker attempts."""
        ...

    def publish_answer(self, context: RunContext, text: str, tool_call_id: str) -> str:
        """Commit one answer + receipt + sequence + audit under current run authority."""
        ...

    def request_store_selection(
        self, message_id: str, access: ConversationAccess, *, owner: str, generation: int
    ) -> str:
        """Publish a question only when the accepted multi-store source has no choice."""
        ...

    def run_state(self, run_id: str, access: ConversationAccess) -> str:
        """Current graph run status after revalidating its private source."""
        ...

    def finish_terminal(self, run_id: str, access: ConversationAccess) -> None:
        """Close an unanswered source only after verifying a terminal graph run."""
        ...

    def finish_failed(self, context: RunContext) -> None:
        """Close an unanswered source after a live, fenced agent failure."""
        ...


class ManagerAgentMessageProcessingPort(
    ManagerMessageProcessingPort, ManagerConversationStorePort, Protocol
):
    """The autonomous worker needs both receipt reads and current-claim operations."""
