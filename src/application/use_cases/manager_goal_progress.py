"""Read-only goal progress; the caller supplies a store, never authority or display text."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.domain.entities.autonomous_manager_intents import AutonomousIntentKind
from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.entities.manager_goal_progress import GoalProgress, GoalProgressPage
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerGoalProgressReadPort, ManagerGoalRoundReadPort

if TYPE_CHECKING:
    from src.domain.interfaces.ports import AuthoringIdentity

MAX_GOALS_PER_PAGE = 50
DEFAULT_GOALS_PER_PAGE = 20


class ManagerGoalProgressService:
    def __init__(
        self,
        repository: ManagerGoalProgressReadPort,
        *,
        rounds: ManagerGoalRoundReadPort | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._repository, self._rounds = repository, rounds
        self._now = now or (lambda: datetime.now(UTC))

    def list(
        self, identity: AuthoringIdentity, *, store_id: str, limit: int = DEFAULT_GOALS_PER_PAGE
    ) -> GoalProgressPage:
        _uuid(store_id, "goal progress store")
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("goal progress requires a current operations role")
        if type(limit) is not int or not 1 <= limit <= MAX_GOALS_PER_PAGE:
            raise InvalidValue("goal progress page limit must be within 1..50")
        now = self._now()
        _aware(now, "goal progress current time")
        page = self._repository.page(identity, store_id, now=now, limit=limit)
        if len(page.goals) > limit or any(goal.store_id != store_id for goal in page.goals):
            raise PermissionDenied("goal progress source returned goals outside its store scope")
        if self._rounds is None:
            return page
        return GoalProgressPage(
            tuple(self._with_rounds(identity, store_id, goal) for goal in page.goals), page.as_of
        )

    def _with_rounds(
        self, identity: AuthoringIdentity, store_id: str, goal: GoalProgress
    ) -> GoalProgress:
        assert self._rounds is not None
        # Only the acceptor's own recurring items can carry rounds. Nothing is asked otherwise.
        asked = tuple(
            item.case_id for item in goal.items if item.kind is AutonomousIntentKind.RESPONSIBILITY
        )
        if not goal.own or not asked:
            return goal
        answer = self._rounds.summaries(identity, store_id, asked)
        if not set(answer) <= set(asked):
            raise PermissionDenied("round source answered for a Case it was not asked about")
        return replace(
            goal,
            items=tuple(
                replace(item, rounds=answer[item.case_id]) if item.case_id in answer else item
                for item in goal.items
            ),
        )
