"""Current accepted/source authority for non-message manager executions."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_agent_operational_input import ManagerAgentOperationalSource
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.interfaces.ports.manager_wakeups import DueWakeup
    from src.domain.interfaces.ports.sense import RunContext


class ManagerAgentOperationalSourcesPort(Protocol):
    def resolve_access(self, context: RunContext) -> ConversationAccess: ...
    def assert_current(self, context: RunContext) -> None: ...
    def load_input(self, context: RunContext) -> str: ...
    def validate_in_transaction(
        self,
        cur: Any,
        access: ConversationAccess,
        context: RunContext,
        *,
        case_id: str,
        lock: bool = False,
    ) -> ManagerAgentOperationalSource: ...
    def terminal_finalize_source(self, context: RunContext) -> ManagerAgentOperationalSource:
        """Only this run's exact terminal mutation permits END bookkeeping."""
        ...

    def validate_for_finalize_in_transaction(
        self,
        cur: Any,
        access: ConversationAccess,
        context: RunContext,
        *,
        case_id: str,
        lock: bool = False,
    ) -> ManagerAgentOperationalSource: ...


class ManagerAgentDueAttentionPort(Protocol):
    def handover_due(self, due: DueWakeup, *, reason_code: str) -> None:
        """Current accepted Case + bounded exhausted claim CAS before canonical control."""
        ...
