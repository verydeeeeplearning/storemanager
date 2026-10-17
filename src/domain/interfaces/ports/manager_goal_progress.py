"""Store-scoped goal progress reads keep current human authority and acceptor-only review."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_goal_progress import GoalProgressPage, GoalRoundSummary
    from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class ManagerGoalProgressReadPort(Protocol):
    def page(
        self, identity: AuthoringIdentity, store_id: str, *, now: datetime, limit: int
    ) -> GoalProgressPage:
        """Newest retained goals of one store with the real Cases that name them.

        Revalidate tenant, store and current operations role with the app RLS role. Any manager
        in that scope sees goal counts and Case states. The title, item review text, result and
        owner-confirmation facts return only for the original acceptor, inside retention.
        A goal has no completion contract, so no field may say that it was achieved.
        """
        ...


class ManagerGoalRoundReadPort(Protocol):
    def summaries(
        self, identity: AuthoringIdentity, store_id: str, case_ids: Sequence[str]
    ) -> Mapping[str, GoalRoundSummary]:
        """Recorded rounds per recurring Case, for the acceptor only.

        No native source records rounds yet, so composition passes none. A later round store
        implements this port; an answer for a Case that was not asked about is refused.
        """
        ...
