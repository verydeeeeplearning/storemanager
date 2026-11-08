"""Current server authority and atomic writes for autonomous Case followups."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_agent_attestation import ManagerAgentHumanAttestation
    from src.domain.entities.manager_agent_followup import (
        ManagerAgentCaseNote,
        ManagerAgentCaseToolReceipt,
    )
    from src.domain.entities.manager_case import ManagerCase
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_question_reply import ManagerQuestionReply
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
        question_purpose: str = "facts",
        artifact_ref: str | None = None,
        expected_interaction_version: int | None = None,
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

    def terminal_receipt(self, context: RunContext) -> ManagerAgentCaseToolReceipt | None:
        """Own exact terminal mutation is END evidence, never a fresh tool grant."""
        ...

    def recover_terminal_receipt(self, context: RunContext) -> ManagerAgentCaseToolReceipt | None:
        """A new live claim may settle a committed terminal result with no tool/model calls."""
        ...

    def handover_after_limit(self, context: RunContext, reason_code: str) -> ManagerCase | None:
        """A bounded framework limit on operational work stops its Case without model input."""
        ...


class ManagerAgentHumanAttestationReaderPort(Protocol):
    def read_in_transaction(
        self,
        cur: Any,
        *,
        tenant_id: str,
        store_id: str,
        case_id: str,
        accepted_snapshot_id: str,
        contract_hash: str,
        now: datetime,
    ) -> ManagerAgentHumanAttestation | None:
        """Read typed positive human confirmation for this exact accepted contract."""
        ...


class ManagerAgentCaseNotesPort(Protocol):
    def reply(
        self,
        note_id: str,
        access: ConversationAccess,
        *,
        store_id: str,
        body: str,
        idempotency_key: str,
        conversation_id: str | None = None,
    ) -> ManagerQuestionReply:
        """Answer one current private question and schedule its existing bounded work atomically."""
        ...

    def read_note(
        self, note_id: str, access: ConversationAccess, *, store_id: str
    ) -> ManagerAgentCaseNote | None:
        """Current original owner, store, exact Case head and both retained records."""
        ...

    def pending_questions(
        self,
        access: ConversationAccess,
        *,
        store_id: str,
        limit: int = 50,
        case_id: str | None = None,
    ) -> tuple[ManagerAgentCaseNote, ...]:
        """Current private head; any exact Case filter precedes the bounded list."""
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
