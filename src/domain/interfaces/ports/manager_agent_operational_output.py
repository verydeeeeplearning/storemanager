"""Private operational results use retained accepted/source authority, never a fake message."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.interfaces.ports.sense import RunContext


class ManagerAgentOperationalOutputPort(Protocol):
    def publish_final(self, context: RunContext, text: str, tool_call_id: str) -> str:
        """One masked private result; atomic exact source/run lease and operational TTL."""
        ...

    def prior_output(self, context: RunContext) -> str | None:
        """Opaque prior result ref after current source/actor/Case/retention checks."""
        ...

    def finished_waiting_output(self, context: RunContext) -> str | None:
        """Current output only when a typed unfulfilled goal has its recorded future check."""
        ...
