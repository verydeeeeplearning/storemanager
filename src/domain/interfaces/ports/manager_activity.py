"""Store-scoped activity reads retain current human authority and private acceptor visibility."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_activity import ActivityPosition, ActivityReadPage
    from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class ManagerActivityReadPort(Protocol):
    def page(
        self,
        identity: AuthoringIdentity,
        store_id: str,
        *,
        as_of: datetime,
        before: ActivityPosition | None,
        limit: int,
        now: datetime,
    ) -> ActivityReadPage:
        """Read actual metadata only; never return private text, actors or trace payloads.

        Revalidate tenant/store/current role with the app RLS role. Questions and
        source-private audit branches retain original owner and current TTL.
        Appointments come from active ledger rows and never imply completion.
        Current approvals reuse the existing authorized review queue.
        """
        ...
