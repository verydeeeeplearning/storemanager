"""Goal progress read model: real child Case states for the store, private review for the acceptor.

Visibility follows the same rules as the existing readers, which are reused and not copied:
- Scope and role: `PostgresManagerRepositoryAccess` (current membership, store scope, app role).
- Goal title and item review: only the original acceptor, inside goal and snapshot retention.
- Recorded result: `PostgresManagerOperationalResults` (owner, role, canonical retention).
- Owner confirmation: `PostgresManagerAgentAttestations.read_in_transaction`.
Another manager receives only counts and Case states, which the Case list already exposes.
The acceptor's own view also reads the goal's latest criteria version, the latest stored verdict,
the plan head and the work the manager opened for the goal. Nothing is computed here: the verdict
is the row the database accepted, and other managers' goals are never queried for any of it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from src.domain.entities.autonomous_manager_intents import AutonomousIntentKind
from src.domain.entities.manager_agent_attestation import manager_completion_contract_hash
from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.entities.manager_goal_criteria import MetricDirection, MetricRole, OutcomeVerdict
from src.domain.entities.manager_goal_progress import (
    MAX_DERIVED_SHOWN,
    GoalDerivedWork,
    GoalItemProgress,
    GoalMetricView,
    GoalOutcomeProgress,
    GoalProgress,
    GoalProgressPage,
    GoalVerdictView,
    classify_goal_item,
)
from src.domain.entities.manager_intent_acceptance import ManagerAgentAcceptedIntentSnapshot
from src.domain.entities.manager_plan_revision import StepState
from src.domain.entities.manager_responsibility import ManagerWorkScope
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import AuthoringIdentity
from src.domain.value_objects.manager import CaseLifecycle, UserAttention
from src.infrastructure.persistence.manager_accepted_snapshots import decode_accepted_snapshot
from src.infrastructure.persistence.manager_agent_attestations import (
    PostgresManagerAgentAttestations,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_operational_results import (
    PostgresManagerOperationalResults,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now

if TYPE_CHECKING:
    from src.domain.interfaces.ports import ManagerGoalProgressReadPort

# The goal row is retained operational metadata. Its title is private to the acceptor, but the
# row policy only checks store scope, so the title is filtered here and never selected otherwise.
_GOALS = """
 SELECT g.goal_id,g.accepted_by,g.accepted_at,g.expires_at,g.item_count,
   CASE WHEN g.accepted_by::text=%s THEN g.title END AS title
 FROM manager_goals g
 WHERE g.tenant_id=%s AND g.store_id=%s AND g.expires_at>clock_timestamp()
 ORDER BY g.accepted_at DESC,g.goal_id DESC LIMIT %s
"""
# A Case belongs to a goal only when the database-enforced accepted-intent binding holds:
# `source_type='manager_intent'` Cases are tied to their exact snapshot by a constraint trigger.
# A Case that merely repeats a goal_ref text is therefore not counted.
_CASES = """
 SELECT c.case_id,c.goal_ref,c.lifecycle,c.user_attention,c.updated_at,c.version,
   c.source_ref,c.feature_id
 FROM manager_cases c
 WHERE c.tenant_id=%s AND c.store_id=%s AND c.source_type='manager_intent'
   AND starts_with(c.source_ref,'accepted-intent:') AND c.goal_ref=ANY(%s)
 ORDER BY c.created_at,c.case_id
"""
_SNAPSHOTS = """
 SELECT s.case_id,s.snapshot_id,s.goal_id,s.payload
 FROM agent_accepted_intent_snapshots s
 JOIN agent_accepted_intent_links l ON l.tenant_id=s.tenant_id AND l.snapshot_id=s.snapshot_id
   AND l.case_id=s.case_id AND l.command_receipt_id=s.command_receipt_id
   AND l.producer_run_id=s.producer_run_id
 JOIN manager_goals g ON g.tenant_id=s.tenant_id AND g.goal_id=s.goal_id
   AND g.store_id=s.store_id AND g.accepted_by=s.accepted_by
   AND g.command_receipt_id=s.command_receipt_id AND g.producer_run_id=s.producer_run_id
   AND g.expires_at>clock_timestamp()
 WHERE s.tenant_id=%s AND s.store_id=%s AND s.accepted_by=%s AND s.producer_kind='agent'
   AND s.expires_at>clock_timestamp() AND s.case_id=ANY(%s)
"""

# The acceptor's own view only. `ANY(%s::uuid[])` receives the goals the actor accepted.
_CRITERIA = """
 SELECT DISTINCT ON (c.goal_id) c.goal_id,c.version,c.statement,c.metrics,c.window_start,
   c.window_end
 FROM manager_goal_criteria_versions c
 WHERE c.tenant_id=%s AND c.store_id=%s AND c.goal_id=ANY(%s::uuid[])
 ORDER BY c.goal_id,c.version DESC
"""
_VERDICTS = """
 SELECT DISTINCT ON (e.goal_id) e.goal_id,e.criteria_version,e.verdict,e.unobserved,e.failed,
   e.evaluated_at
 FROM manager_goal_outcome_evaluations e
 WHERE e.tenant_id=%s AND e.store_id=%s AND e.goal_id=ANY(%s::uuid[])
 ORDER BY e.goal_id,e.evaluated_at DESC,e.evaluation_id DESC
"""
_PLAN_HEADS = """
 SELECT h.goal_id,h.head_revision FROM manager_goal_plan_heads h
 WHERE h.tenant_id=%s AND h.store_id=%s AND h.goal_id=ANY(%s::uuid[])
"""
# Derived work is the Case a derived task opened, found by the exact source type the database
# binds to a derived-task witness. A plan step adds its state and generation when it has one.
_DERIVED = """
 SELECT t.feature_id,t.work_summary,c.case_id,c.goal_ref,c.lifecycle,c.user_attention,
   c.updated_at,s.state AS plan_state,s.generation
 FROM agent_manager_derived_tasks t
 JOIN manager_cases c ON c.tenant_id=t.tenant_id AND c.case_id=t.child_case_id
 LEFT JOIN manager_goal_plan_steps s ON s.tenant_id=t.tenant_id AND s.task_id=t.task_id
 WHERE t.tenant_id=%s AND t.store_id=%s AND t.expires_at>clock_timestamp()
   AND c.source_type='manager_derived_task' AND c.goal_ref=ANY(%s)
 ORDER BY t.created_at DESC,t.task_id
"""

CaseRows = dict[str, list[Mapping[str, Any]]]


@dataclass(frozen=True, slots=True)
class _OwnReview:
    """Acceptor-only facts of one verified item, before the result lookup."""

    kind: AutonomousIntentKind
    summary: str
    owner_confirmed: bool


@dataclass(frozen=True, slots=True)
class _OwnWork:
    """Acceptor-only facts of one goal besides its accepted items."""

    outcome: GoalOutcomeProgress | None = None
    plan_revision: int | None = None
    derived: tuple[GoalDerivedWork, ...] = ()


def _metric_view(item: Mapping[str, Any]) -> GoalMetricView:
    return GoalMetricView(
        key=item["key"],
        label=item["label"],
        role=MetricRole(item["role"]),
        direction=MetricDirection(item["direction"]),
        reference=Decimal(item["reference"]),
        definition=item["definition"],
    )


class PostgresManagerGoalProgress:
    def __init__(self, conn_factory: Callable[[], Any]) -> None:
        self._access = PostgresManagerRepositoryAccess(conn_factory)
        self._attestations = PostgresManagerAgentAttestations(conn_factory)
        self._results = PostgresManagerOperationalResults(conn_factory)
        self._cases = PostgresManagerCaseRepository(conn_factory)

    def page(
        self, identity: AuthoringIdentity, store_id: str, *, now: datetime, limit: int
    ) -> GoalProgressPage:
        _uuid(store_id, "goal progress store")
        _aware(now, "goal progress current time")
        if type(limit) is not int or not 1 <= limit <= 50:
            raise InvalidValue("goal progress page limit must be within 1..50")
        scope = ManagerWorkScope(identity.tenant_id, store_id)
        actor = self._access.resolve_human(identity, scope=scope)
        with self._access.session(scope, actor) as cur:
            as_of = db_now(cur)
            cur.execute(_GOALS, (identity.actor_id, scope.tenant_id, store_id, limit))
            goals = cur.fetchall()
            cases = self._case_rows(cur, scope, goals)
            own_ids = {
                str(g["goal_id"]) for g in goals if str(g["accepted_by"]) == identity.actor_id
            }
            reviews = self._reviews(cur, identity, scope, own_ids, cases, max(now, as_of))
            own_work = self._own_work(cur, scope, own_ids)
        # Result retention is read by its own canonical reader, after this session has ended.
        recorded = {case_id: self._result_recorded(identity, scope, case_id) for case_id in reviews}
        return GoalProgressPage(
            tuple(
                self._goal(g, store_id, identity, cases, reviews, recorded, own_work) for g in goals
            ),
            as_of,
        )

    @staticmethod
    def _case_rows(cur: Any, scope: ManagerWorkScope, goals: list[Mapping[str, Any]]) -> CaseRows:
        by_goal: CaseRows = {str(g["goal_id"]): [] for g in goals}
        if not goals:
            return by_goal
        refs = [f"manager-goal:{goal_id}" for goal_id in by_goal]
        cur.execute(_CASES, (scope.tenant_id, scope.store_id, refs))
        for row in cur.fetchall():
            by_goal[row["goal_ref"].removeprefix("manager-goal:")].append(row)
        return by_goal

    def _reviews(
        self,
        cur: Any,
        identity: AuthoringIdentity,
        scope: ManagerWorkScope,
        own_ids: set[str],
        cases: CaseRows,
        now: datetime,
    ) -> dict[str, _OwnReview]:
        own_cases = {
            str(row["case_id"]): (goal_id, row)
            for goal_id in own_ids
            for row in cases.get(goal_id, ())
        }
        if not own_cases:
            return {}
        cur.execute(
            _SNAPSHOTS, (scope.tenant_id, scope.store_id, identity.actor_id, list(own_cases))
        )
        reviews: dict[str, _OwnReview] = {}
        for row in cur.fetchall():
            case_id = str(row["case_id"])
            goal_id, case = own_cases[case_id]
            snapshot = decode_accepted_snapshot(row["payload"])
            # The same exact binding the single-Case reader requires: this snapshot, this
            # acceptor, this goal and this Case. Anything else shows no private review.
            if (
                not isinstance(snapshot, ManagerAgentAcceptedIntentSnapshot)
                or snapshot.case_id != case_id
                or snapshot.scope != scope
                or snapshot.accepted_by != identity.actor_id
                or snapshot.goal_id != goal_id
                or str(row["goal_id"]) != goal_id
                or case["source_ref"] != f"accepted-intent:{snapshot.snapshot_id}"
                or snapshot.reviewed_payload.feature_id != case["feature_id"]
            ):
                continue
            declaration = (snapshot.reviewed_payload.tool_arguments or {}).get(
                "autonomous_declaration", {}
            )
            try:
                kind = AutonomousIntentKind(declaration.get("kind"))
            except ValueError:
                continue
            proof = self._attestations.read_in_transaction(
                cur,
                tenant_id=scope.tenant_id,
                store_id=scope.store_id or "",
                case_id=case_id,
                accepted_snapshot_id=snapshot.snapshot_id,
                contract_hash=manager_completion_contract_hash(snapshot),
                now=now,
            )
            reviews[case_id] = _OwnReview(
                kind, snapshot.reviewed_payload.work_summary, proof is not None
            )
        return reviews

    @staticmethod
    def _own_work(cur: Any, scope: ManagerWorkScope, own_ids: set[str]) -> dict[str, _OwnWork]:
        """Criteria, latest verdict, plan head and derived work of the actor's own goals."""

        if not own_ids:
            return {}
        ids = sorted(own_ids)
        cur.execute(_CRITERIA, (scope.tenant_id, scope.store_id, ids))
        criteria = {str(row["goal_id"]): row for row in cur.fetchall()}
        cur.execute(_VERDICTS, (scope.tenant_id, scope.store_id, ids))
        verdicts = {str(row["goal_id"]): row for row in cur.fetchall()}
        cur.execute(_PLAN_HEADS, (scope.tenant_id, scope.store_id, ids))
        heads = {str(row["goal_id"]): int(row["head_revision"]) for row in cur.fetchall()}
        cur.execute(
            _DERIVED, (scope.tenant_id, scope.store_id, [f"manager-goal:{goal}" for goal in ids])
        )
        derived: dict[str, list[GoalDerivedWork]] = {goal: [] for goal in ids}
        for row in cur.fetchall():
            shown = derived[row["goal_ref"].removeprefix("manager-goal:")]
            if len(shown) >= MAX_DERIVED_SHOWN:
                continue
            shown.append(
                GoalDerivedWork(
                    case_id=str(row["case_id"]),
                    feature_id=row["feature_id"],
                    summary=row["work_summary"],
                    state=classify_goal_item(
                        CaseLifecycle(row["lifecycle"]), UserAttention(row["user_attention"])
                    ),
                    updated_at=row["updated_at"],
                    plan_state=None if row["plan_state"] is None else StepState(row["plan_state"]),
                    generation=row["generation"],
                )
            )
        work: dict[str, _OwnWork] = {}
        for goal in ids:
            row, latest = criteria.get(goal), verdicts.get(goal)
            outcome = None
            if row is not None:
                outcome = GoalOutcomeProgress(
                    criteria_version=row["version"],
                    statement=row["statement"],
                    window_start=row["window_start"],
                    window_end=row["window_end"],
                    metrics=tuple(_metric_view(item) for item in row["metrics"]),
                    latest=None
                    if latest is None
                    else GoalVerdictView(
                        verdict=OutcomeVerdict(latest["verdict"]),
                        criteria_version=latest["criteria_version"],
                        evaluated_at=latest["evaluated_at"],
                        unobserved=tuple(latest["unobserved"]),
                        failed=tuple(latest["failed"]),
                    ),
                )
            work[goal] = _OwnWork(outcome, heads.get(goal), tuple(derived[goal]))
        return work

    def _result_recorded(
        self, identity: AuthoringIdentity, scope: ManagerWorkScope, case_id: str
    ) -> bool:
        case = self._cases.load(case_id, GucTenantScope(scope.tenant_id), store_id=scope.store_id)
        return self._results.read(identity, case) is not None

    @staticmethod
    def _goal(
        row: Mapping[str, Any],
        store_id: str,
        identity: AuthoringIdentity,
        cases: CaseRows,
        reviews: dict[str, _OwnReview],
        recorded: dict[str, bool],
        own_work: dict[str, _OwnWork],
    ) -> GoalProgress:
        goal_id = str(row["goal_id"])
        own = str(row["accepted_by"]) == identity.actor_id
        if not own and row["title"] is not None:
            raise PermissionDenied("another manager's goal title reached the read model")
        items = []
        for case in cases.get(goal_id, ()):
            case_id = str(case["case_id"])
            review = reviews.get(case_id)
            items.append(
                GoalItemProgress(
                    case_id=case_id,
                    state=classify_goal_item(
                        CaseLifecycle(case["lifecycle"]), UserAttention(case["user_attention"])
                    ),
                    updated_at=case["updated_at"],
                    kind=review.kind if review else None,
                    summary=review.summary if review else None,
                    result_recorded=recorded[case_id] if review else None,
                    owner_confirmed=review.owner_confirmed if review else None,
                )
            )
        extra = own_work.get(goal_id) if own else None
        return GoalProgress(
            goal_id=goal_id,
            store_id=store_id,
            accepted_at=row["accepted_at"],
            expires_at=row["expires_at"],
            item_count=row["item_count"],
            title=row["title"] if own else None,
            own=own,
            items=tuple(items),
            outcome=extra.outcome if extra else None,
            plan_revision=extra.plan_revision if extra else None,
            derived=extra.derived if extra else (),
        )


if TYPE_CHECKING:

    def _goal_progress_satisfies_the_port(
        adapter: PostgresManagerGoalProgress,
    ) -> ManagerGoalProgressReadPort:
        return adapter
