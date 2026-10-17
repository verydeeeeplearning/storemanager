"""Current guarded staff contact preparation; transactional evidence stays repository owned."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from src.domain.interfaces.ports import RunContext

if TYPE_CHECKING:
    from src.domain.entities.manager_staff_contact import PreparedStaffContact, StaffContactRequest
    from src.domain.interfaces.ports.manager_staff_contact import (
        ManagerContactFollowupSettlementPort,
        ManagerStaffContactPort,
    )


class ManagerStaffContacts:
    def __init__(
        self,
        repository: ManagerStaffContactPort,
        *,
        assert_current: Callable[[RunContext], None],
        followup_settlement: ManagerContactFollowupSettlementPort | None = None,
    ) -> None:
        self._repository, self._assert_current = repository, assert_current
        self._followup_settlement = followup_settlement

    def prepare(
        self,
        context: RunContext,
        request: StaffContactRequest,
        tool_call_id: str,
    ) -> PreparedStaffContact:
        self._assert_current(context)
        prepared = self._repository.prepare(context, request, tool_call_id)
        if self._followup_settlement is not None:
            # Only a fully prepared contact (frozen and its approval staged) settles the run's
            # promise. A refused preparation raised above and left the promise untouched.
            self._followup_settlement.settle_followup_for_pending_contact(
                context,
                prepared.case_id,
                wait_until=prepared.window_end,
                tool_call_id=tool_call_id,
            )
        return prepared
