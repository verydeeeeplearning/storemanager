"""Port of the native staff contact preparation tool (PLAN_70 7.4)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from datetime import datetime

    from src.domain.entities.manager_staff_contact import PreparedStaffContact, StaffContactRequest
    from src.domain.entities.wakeup_commitment import WakeupCommitment
    from src.domain.interfaces.ports.sense import RunContext


class ManagerStaffContactPort(Protocol):
    """One reviewed contact per run, prepared and staged for approval; never sent here.

    Every call verifies the live run, the bound Case, the accepting human and the exact
    current schedule source in its own transaction. A replay of the same tool call returns
    the same preparation; a second contact in the same run is refused.
    """

    def prepare(
        self,
        context: RunContext,
        request: StaffContactRequest,
        tool_call_id: str,
    ) -> PreparedStaffContact: ...


class ManagerContactFollowupSettlementPort(Protocol):
    """Settles the due follow-up promise a run was opened for, once its contact is prepared.

    A scheduled check run has to apply its promise or the next due pass hands the Case to a human,
    and that handover cancels the approval the run just staged. The settlement replaces the
    promise with one that waits for the approval (due when the contact window ends), in its own
    transaction with the Case change and a non-terminal receipt. It returns None and changes
    nothing when the run has no active promise or none can be scheduled.
    """

    def settle_followup_for_pending_contact(
        self,
        context: RunContext,
        case_id: str,
        *,
        wait_until: datetime,
        tool_call_id: str,
    ) -> WakeupCommitment | None: ...
