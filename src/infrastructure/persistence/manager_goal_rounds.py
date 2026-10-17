"""Round facts of a goal's recurring items (PLAN_70 7.10), read for the acceptor only.

The answer is per recurring item and has two parts, both counted from stored witnesses:
- `recorded`: the native round witnesses of the item's responsibility. A round exists only
  after the tick opened it, so an item that has not been due yet answers `0`, which is a real
  count and is different from 'not connected' (no answer at all).
- `completed`: those rounds whose child Case is resolved. Cancelled or still open rounds are
  not completed.

An item without a native responsibility (for example a task) is left out of the answer. The
responsibility must belong to the acceptor, because the round metadata is private to them.
Stopped responsibilities keep the rounds they already made.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import TYPE_CHECKING, Any

from src.domain.entities.manager_conversation import _uuid
from src.domain.entities.manager_goal_progress import GoalRoundSummary
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.interfaces.ports import AuthoringIdentity
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess

_MAX_ASKED = 200

_ITEMS = """
 SELECT n.origin_case_id::text AS case_id,
   count(r.round_id) AS recorded,
   count(r.round_id) FILTER (WHERE c.lifecycle='resolved') AS completed
 FROM agent_manager_native_responsibilities n
 LEFT JOIN agent_manager_native_rounds r ON r.tenant_id=n.tenant_id
   AND r.responsibility_id=n.responsibility_id AND r.store_id=n.store_id
 LEFT JOIN manager_cases c ON c.tenant_id=r.tenant_id AND c.case_id=r.child_case_id
   AND c.store_id=r.store_id
 WHERE n.tenant_id=%s AND n.store_id=%s AND n.accepted_by=%s
   AND n.origin_case_id::text=ANY(%s) AND n.expires_at>clock_timestamp()
 GROUP BY n.origin_case_id
"""


class PostgresManagerGoalRounds:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._access = PostgresManagerRepositoryAccess(conn_factory)

    def summaries(
        self, identity: AuthoringIdentity, store_id: str, case_ids: Sequence[str]
    ) -> Mapping[str, GoalRoundSummary]:
        _uuid(store_id, "goal round store")
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        # Resolving even for an empty question keeps role and store scope refusals uniform.
        actor = self._access.resolve_human(identity, scope=scope)
        for case_id in case_ids:
            _uuid(case_id, "goal round case")
        asked = tuple(dict.fromkeys(case_ids))[:_MAX_ASKED]
        if not asked:
            return {}
        with self._access.session(scope, actor) as cur:
            cur.execute(_ITEMS, (scope.tenant_id, store_id, identity.actor_id, list(asked)))
            return {
                row["case_id"]: GoalRoundSummary(int(row["recorded"]), int(row["completed"]))
                for row in cur.fetchall()
            }


if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerGoalRoundReadPort

    def _goal_rounds_satisfy_the_port(
        adapter: PostgresManagerGoalRounds,
    ) -> ManagerGoalRoundReadPort:
        return adapter
