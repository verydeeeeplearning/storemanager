"""Current server authority and atomic writes for autonomous Case followups."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_case import ManagerCase
    from src.domain.entities.source_event_receipt import SourceEventReceipt
    from src.domain.entities.wakeup_commitment import WakeupCommitment
    from src.domain.interfaces.ports.manager_agent_wakeups import ManagerAgentWakeupResult
    from src.domain.interfaces.ports.manager_wakeups import DueWakeup
    from src.domain.interfaces.ports.sense import RunContext


class ManagerAgentCaseToolsPort(Protocol):
    """Every mutation verifies live run/source/acting_for and exact current Case CAS.

    Writes retain Case, approved outbox and delivery authority boundaries. Input
    cannot choose actor/store/policy or manufacture completion facts/attestations.
    Successful return follows the atomic commit of Case, event and ledger changes.
    """

    def schedule_check(
        self,
        context: RunContext,
        case_id: str,
        due_at: datetime,
        tool_call_id: str,
    ) -> WakeupCommitment:
        """Only monitoring agent work; 300s..366d; Case projection + active ledger together."""
        ...

    def record_result(
        self,
        context: RunContext,
        case_id: str,
        summary: str,
        tool_call_id: str,
    ) -> ManagerCase:
        """Record privacy-processed observations without claiming business completion."""
        ...

    def complete_case(self, context: RunContext, case_id: str, tool_call_id: str) -> ManagerCase:
        """Read accepted completion contract and verified current evidence on the server."""
        ...

    def ask_owner(
        self,
        context: RunContext,
        case_id: str,
        question: str,
        tool_call_id: str,
        *,
        conflicting_instructions: bool = False,
    ) -> ManagerCase:
        """Write a private question and decision wait; conflicting work stays blocked."""
        ...

    def handover(
        self,
        context: RunContext,
        case_id: str,
        reason_code: str,
        tool_call_id: str,
    ) -> ManagerCase:
        """Use canonical control/cancellation; no active promise or subsequent agent tool."""
        ...


class ManagerAgentCaseWakeupsPort(Protocol):
    def ensure_due(
        self,
        due: DueWakeup,
        *,
        owner: str,
        salt_version: str,
    ) -> ManagerAgentWakeupResult:
        """One commitment occurrence -> one service run after current accepted owner checks.

        An inactive/human-owned Case creates no run. Admission rechecks the actual
        active promise and claim under Case lock; models never open occurrences.
        """
        ...

    def ensure_source(
        self,
        receipt: SourceEventReceipt,
        *,
        owner: str,
        salt_version: str,
    ) -> tuple[ManagerAgentWakeupResult, ...]:
        """Supported, matched receipt -> one run per exact authorized active target.

        Check source support before target lookup. Unsupported inputs are quarantined
        as unsupported_source. Reuse canonical finance-date/staff-reply target readers.
        Source mismatch, revoked owner, stopped/human-owned work create no run.
        """
        ...
