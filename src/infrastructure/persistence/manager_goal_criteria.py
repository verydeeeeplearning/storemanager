"""Goal success criteria: versions, real observations, verdicts (PLAN71 R2, DEC-R03).

Three immutable tables hold the owner's criteria, the measured values and the verdicts. The owner
path (first definition or a clear correction) needs the owner's own words in the run's message. The
agent path (a measurement wording, an auxiliary metric) works from an operational run and the
goal of its bound Case. Both write one version in their own transaction. The database repeats the
rule that matters: an agent can never change what the owner asked for, and `achieved` is never
written unless the latest real observation of every deciding metric satisfies its criterion.

The owner's confirmation of a changed measurement needs the owner's own session. This adapter has
no such path yet, so it never records a confirmed verdict.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_goal_criteria import (
    CriteriaRevisionProposal,
    CriterionOrigin,
    GoalCriteria,
    MetricDirection,
    MetricRole,
    ObservationWindow,
    OutcomeEvaluation,
    OutcomeMetric,
    OutcomeObservation,
    OutcomeVerdict,
    Proposer,
    RevisionKind,
    decide_criteria_revision,
    evaluate_outcome,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.entities.operating_instruction import QuoteNotInSource, quote_in_source
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerRepositoryActor, RunContext
from src.domain.interfaces.ports.manager_goal_criteria import CriteriaChange, GoalChoice
from src.infrastructure.api.authz import require_store_in_scope
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_agent_operational_sources import bind_operational_actor
from src.infrastructure.persistence.manager_agent_wakeups import PostgresManagerAgentWakeups
from src.infrastructure.persistence.manager_wakeup_claims import tenant_transaction
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.persistence.wakeup_claim_repository import db_now
from src.infrastructure.runtime.automation_worker import (
    resolve_platform_service_principal_from_cursor,
)

if TYPE_CHECKING:
    from src.domain.interfaces.ports.manager_goal_criteria import (
        ManagerGoalCriteriaPort,
        ManagerGoalOutcomePort,
    )
    from src.infrastructure.persistence.manager_agent_operational_sources import (
        PostgresManagerAgentOperationalSources,
    )

GOAL_REF_PREFIX = "manager-goal:"
_INTERNAL_POLICY_REF = "manager-internal-v1"
_FIRST_REASON = "점주가 말한 목표 기준입니다."
_CORRECTION_REASON = "점주가 목표 기준을 정정했습니다."
_VERSION_COLUMNS = (
    "tenant_id,goal_id,version,store_id,statement,metrics,window_start,window_end,effective_from,"
    "supersedes_version,revision_kind,proposer,acting_for_actor_id,tool_call_ref,reason,recorded_at"
)
_SELECT_VERSION = f"SELECT {_VERSION_COLUMNS} FROM manager_goal_criteria_versions WHERE "


def metric_to_json(metric: OutcomeMetric) -> dict[str, str]:
    return {
        "key": metric.key,
        "label": metric.label,
        "role": metric.role.value,
        "origin": metric.origin.value,
        "direction": metric.direction.value,
        "reference": format(metric.reference, "f"),
        "definition": metric.definition,
    }


def metric_from_json(value: Mapping[str, Any]) -> OutcomeMetric:
    return OutcomeMetric(
        key=value["key"],
        label=value["label"],
        role=MetricRole(value["role"]),
        origin=CriterionOrigin(value["origin"]),
        direction=MetricDirection(value["direction"]),
        reference=Decimal(value["reference"]),
        definition=value["definition"],
    )


def criteria_from_row(row: Mapping[str, Any]) -> GoalCriteria:
    return GoalCriteria(
        goal_id=str(row["goal_id"]),
        version=row["version"],
        statement=row["statement"],
        metrics=tuple(metric_from_json(item) for item in row["metrics"]),
        window=ObservationWindow(row["window_start"], row["window_end"]),
        effective_from=row["effective_from"],
        supersedes_version=row["supersedes_version"],
        revision_kind=None if row["revision_kind"] is None else RevisionKind(row["revision_kind"]),
        reason=row["reason"],
    )


def goal_id_of(goal_ref: str) -> str | None:
    """The goal a Case belongs to, from the `manager-goal:<id>` reference the server wrote."""

    if not goal_ref.startswith(GOAL_REF_PREFIX):
        return None
    return goal_ref.removeprefix(GOAL_REF_PREFIX)


def owner_message_body(cur: Any, context: RunContext, access: ConversationAccess) -> str:
    """The owner's own message this run processes. An expired message is no source."""

    cur.execute(
        "SELECT c.body, c.expires_at FROM agent_conversation_messages m "
        "JOIN agent_conversation_contents c ON c.tenant_id=m.tenant_id "
        "AND c.content_id=m.content_id WHERE m.tenant_id=%s AND m.message_id=%s "
        "AND m.role='user' AND c.owner_actor_id=%s",
        (
            access.tenant_id,
            context.identity.authority_context["manager_message_id"],
            access.actor_id,
        ),
    )
    row = cur.fetchone()
    if row is None or row["expires_at"] <= db_now(cur):
        raise PermissionDenied("the owner's message is unavailable")
    return str(row["body"])


def _same_content(held: GoalCriteria, statement: str, metrics: Any, window: Any) -> bool:
    return (held.statement, held.metrics, held.window) == (statement, metrics, window)


class PostgresManagerGoalCriteria:
    def __init__(
        self,
        wakeups: PostgresManagerAgentWakeups,
        operational_sources: PostgresManagerAgentOperationalSources,
    ) -> None:
        self._wakeups, self._processing = wakeups, wakeups._inputs._processing
        self._sources = operational_sources
        self._connect = operational_sources._connect
        self._metadata = operational_sources._metadata

    # --- the owner's own words ---------------------------------------------------------------

    def set_by_owner(  # noqa: PLR0913
        self,
        context: RunContext,
        access: ConversationAccess,
        *,
        goal_id: str | None,
        statement_quote: str,
        metrics: tuple[OutcomeMetric, ...],
        window_start: date,
        window_end: date,
        expected_version: int | None,
        tool_call_id: str,
    ) -> CriteriaChange:
        if access.role not in {"owner", "hq_admin"}:
            raise PermissionDenied("only an owner or hq_admin states a goal's criteria")
        store_id = context.identity.store_id
        if not store_id or store_id not in access.authorized_store_ids:
            raise PermissionDenied("the speaker cannot state criteria for this store")
        if any(metric.origin is not CriterionOrigin.OWNER_STATED for metric in metrics):
            raise InvalidValue("the owner states primary and guard metrics only")
        statement, window = statement_quote.strip(), ObservationWindow(window_start, window_end)
        with self._processing._session(access) as cur:
            bind_operational_actor(cur, access, store_id, self._metadata)
            self._bound_conversation(cur, context, access)
            if not quote_in_source(statement_quote, owner_message_body(cur, context, access)):
                raise QuoteNotInSource("statement_quote is not in the owner's message")
            now = db_now(cur)
            chosen = self._choose_goal(cur, access, store_id, goal_id)
            if not isinstance(chosen, str):
                return CriteriaChange(False, choices=chosen)
            goal_id = chosen
            held = self._by_call(cur, access.tenant_id, goal_id, tool_call_id)
            if held is not None:
                return self._replay(held, _same_content(held, statement, metrics, window))
            current = self._version(cur, access.tenant_id, goal_id)
            if (current is None) != (expected_version is None) or (
                current is not None and expected_version != current.version
            ):
                raise ManagerContractConflict(
                    "the goal criteria version differs from the one this statement was based on"
                )
            requested = GoalCriteria(
                goal_id=goal_id,
                version=1 if current is None else current.version + 1,
                statement=statement,
                metrics=metrics,
                window=window,
                effective_from=now,
                supersedes_version=None if current is None else current.version,
                revision_kind=None if current is None else RevisionKind.OWNER_GOAL_CORRECTION,
                reason=_FIRST_REASON if current is None else _CORRECTION_REASON,
            )
            criteria = requested
            if current is not None:
                decision = decide_criteria_revision(
                    current,
                    CriteriaRevisionProposal(RevisionKind.OWNER_GOAL_CORRECTION, requested),
                    proposer=Proposer.OWNER,
                    now=now,
                )
                if not decision.applied or decision.criteria is None:
                    return CriteriaChange(False, refusal=decision.refusal)
                criteria = decision.criteria
            self._insert(cur, access, store_id, criteria, Proposer.OWNER, tool_call_id, now)
            return CriteriaChange(True, criteria)

    def _choose_goal(
        self, cur: Any, access: ConversationAccess, store_id: str, goal_id: str | None
    ) -> str | tuple[GoalChoice, ...]:
        """The named goal, or the owner's only active goal here, or the choices when several."""

        cur.execute(
            "SELECT g.goal_id::text AS goal_id, g.title, "
            "(SELECT max(version) FROM manager_goal_criteria_versions c "
            "WHERE c.tenant_id=g.tenant_id AND c.goal_id=g.goal_id) AS version "
            "FROM manager_goals g WHERE g.tenant_id=%s AND g.store_id=%s AND g.accepted_by=%s "
            "AND g.expires_at>clock_timestamp() ORDER BY g.accepted_at DESC, g.goal_id LIMIT 6",
            (access.tenant_id, store_id, access.actor_id),
        )
        rows = cur.fetchall()
        if goal_id is not None:
            if all(row["goal_id"] != goal_id for row in rows):
                raise PermissionDenied("this is not an active goal the speaker accepted here")
            return goal_id
        if not rows:
            raise PermissionDenied("the speaker has no active goal in this store")
        if len(rows) > 1:
            return tuple(GoalChoice(row["goal_id"], row["title"], row["version"]) for row in rows)
        return str(rows[0]["goal_id"])

    # --- an operational run refining the measurement -----------------------------------------

    def refine_by_agent(  # noqa: PLR0913
        self,
        context: RunContext,
        *,
        kind: RevisionKind,
        build: Callable[[GoalCriteria], GoalCriteria],
        reason: str,
        tool_call_id: str,
    ) -> CriteriaChange:
        case_id = context.identity.authority_context.get("manager_case_id")
        store_id = context.identity.store_id
        if not isinstance(case_id, str) or not store_id:
            raise PermissionDenied("goal refinement requires its server-bound Case")
        access = self._sources.resolve_access(context)
        with self._sources._connect() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                require_store_in_scope(cur, access, store_id)
                bind_operational_actor(cur, access, store_id, self._metadata)
                source = self._sources.validate_in_transaction(
                    cur, access, context, case_id=case_id, lock=True
                )
                row = PostgresManagerAgentMessages._run(
                    cur, context.identity.run_id, access.tenant_id, lock=True
                )
                if row["runtime_identity"] != asdict(context.identity):
                    raise PermissionDenied("goal refinement context differs from its service run")
                PostgresManagerAgentMessages._require_lease(cur, row, context)
                goal_id = goal_id_of(source.current_case.goal_ref)
                if goal_id is None:
                    raise PermissionDenied("this work belongs to no accepted goal")
                held = self._by_call(cur, access.tenant_id, goal_id, tool_call_id)
                if held is not None:
                    before = self._version(cur, access.tenant_id, goal_id, held.supersedes_version)
                    if before is None:
                        raise ManagerContractConflict("the refined version has no earlier version")
                    wanted = build(before)
                    return self._replay(
                        held, _same_content(held, wanted.statement, wanted.metrics, wanted.window)
                    )
                current = self._version(cur, access.tenant_id, goal_id)
                if current is None:
                    raise PermissionDenied("the owner has not stated this goal's criteria yet")
                now = db_now(cur)
                proposed = replace(
                    build(current),
                    version=current.version + 1,
                    supersedes_version=current.version,
                    revision_kind=kind,
                    effective_from=now,
                    reason=reason,
                )
                decision = decide_criteria_revision(
                    current,
                    CriteriaRevisionProposal(kind, proposed),
                    proposer=Proposer.AGENT,
                    now=now,
                )
                if not decision.applied or decision.criteria is None:
                    return CriteriaChange(False, refusal=decision.refusal)
                self._insert(
                    cur, access, store_id, decision.criteria, Proposer.AGENT, tool_call_id, now
                )
                return CriteriaChange(True, decision.criteria)

    # --- rows --------------------------------------------------------------------------------

    @staticmethod
    def _version(
        cur: Any, tenant_id: str, goal_id: str, version: int | None = None
    ) -> GoalCriteria | None:
        """The newest version, or the numbered one."""

        cur.execute(
            _SELECT_VERSION + "tenant_id=%s AND goal_id=%s AND (%s::int IS NULL OR version=%s) "
            "ORDER BY version DESC LIMIT 1",
            (tenant_id, goal_id, version, version),
        )
        row = cur.fetchone()
        return None if row is None else criteria_from_row(row)

    @staticmethod
    def _by_call(cur: Any, tenant_id: str, goal_id: str, tool_call_id: str) -> GoalCriteria | None:
        cur.execute(
            _SELECT_VERSION + "tenant_id=%s AND goal_id=%s AND tool_call_ref=%s",
            (tenant_id, goal_id, tool_call_id),
        )
        row = cur.fetchone()
        return None if row is None else criteria_from_row(row)

    @staticmethod
    def _replay(held: GoalCriteria, same: bool) -> CriteriaChange:
        if not same:
            raise ManagerContractConflict(
                "this tool call already recorded different criteria; a change needs a new call"
            )
        return CriteriaChange(True, held, replayed=True)

    @staticmethod
    def _insert(  # noqa: PLR0913
        cur: Any,
        access: ConversationAccess,
        store_id: str,
        criteria: GoalCriteria,
        proposer: Proposer,
        tool_call_id: str,
        now: datetime,
    ) -> None:
        cur.execute(
            f"INSERT INTO manager_goal_criteria_versions({_VERSION_COLUMNS}) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                access.tenant_id,
                criteria.goal_id,
                criteria.version,
                store_id,
                criteria.statement,
                Jsonb([metric_to_json(metric) for metric in criteria.metrics]),
                criteria.window.start,
                criteria.window.end,
                criteria.effective_from,
                criteria.supersedes_version,
                None if criteria.revision_kind is None else criteria.revision_kind.value,
                proposer.value,
                access.actor_id,
                tool_call_id,
                criteria.reason,
                now,
            ),
        )

    def _bound_conversation(
        self, cur: Any, context: RunContext, access: ConversationAccess
    ) -> None:
        self._wakeups.validate_in_transaction(cur, access, context, lock=True)
        row = PostgresManagerAgentMessages._run(
            cur, context.identity.run_id, access.tenant_id, lock=True
        )
        PostgresManagerAgentMessages._require_lease(cur, row, context)
        if context.policy.delegation_policy_ref != _INTERNAL_POLICY_REF:
            raise PermissionDenied("goal criteria require their actual internal policy")

    # --- real observations and verdicts ------------------------------------------------------

    @contextmanager
    def _service_session(self, tenant_id: str, store_id: str) -> Iterator[Any]:
        with tenant_transaction(self._connect, tenant_id) as cur:
            principal = resolve_platform_service_principal_from_cursor(cur, tenant_id)
            actor = ManagerRepositoryActor(
                tenant_id,
                principal.principal_id,
                "service",
                f"proactive-credential:{principal.credential_version}",
                db_now(cur),
                principal.revocation_epoch,
            )
            self._metadata.bind_in_transaction(cur, ManagerWorkScope(tenant_id, store_id), actor)
            yield cur

    def record_observation(
        self,
        tenant_id: str,
        store_id: str,
        goal_id: str,
        observation: OutcomeObservation,
        *,
        recorded_by: str,
    ) -> bool:
        observation_id = str(
            uuid5(
                NAMESPACE_URL,
                f"store-os:goal-observation:{tenant_id}:{goal_id}:{observation.metric_key}:"
                f"{observation.observed_on.isoformat()}:{observation.source_ref}",
            )
        )
        with self._service_session(tenant_id, store_id) as cur:
            cur.execute(
                "SELECT value FROM manager_goal_outcome_observations "
                "WHERE tenant_id=%s AND observation_id=%s",
                (tenant_id, observation_id),
            )
            held = cur.fetchone()
            if held is not None:
                if held["value"] != observation.value:
                    raise ManagerContractConflict(
                        "this source already recorded another value for the same period; "
                        "a correction needs its own source reference"
                    )
                return False
            cur.execute(
                "INSERT INTO manager_goal_outcome_observations(tenant_id,observation_id,goal_id,"
                "store_id,metric_key,value,observed_on,source_ref,recorded_by,recorded_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    tenant_id,
                    observation_id,
                    goal_id,
                    store_id,
                    observation.metric_key,
                    observation.value,
                    observation.observed_on,
                    observation.source_ref,
                    recorded_by,
                    db_now(cur),
                ),
            )
            return True

    def evaluate(
        self, tenant_id: str, store_id: str, goal_id: str, *, evaluated_by: str
    ) -> OutcomeEvaluation:
        with self._service_session(tenant_id, store_id) as cur:
            criteria = self._version(cur, tenant_id, goal_id)
            if criteria is None:
                raise PermissionDenied("the owner has not stated this goal's criteria yet")
            observations, ids = self._observations(cur, tenant_id, goal_id)
            earlier, kinds = self._history(cur, tenant_id, goal_id)
            result = evaluate_outcome(
                criteria,
                observations,
                earlier_verdicts=earlier,
                revision_kinds_since_failure=kinds,
            )
            cur.execute(
                "INSERT INTO manager_goal_outcome_evaluations(tenant_id,evaluation_id,goal_id,"
                "store_id,criteria_version,verdict,unobserved,failed,used_observation_ids,"
                "owner_confirmed_measurement,evaluated_by,evaluated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,false,%s,%s)",
                (
                    tenant_id,
                    str(uuid4()),
                    goal_id,
                    store_id,
                    criteria.version,
                    result.verdict.value,
                    list(result.unobserved),
                    list(result.failed),
                    [
                        ids[(o.metric_key, o.source_ref, o.observed_on)]
                        for o in result.used.values()
                    ],
                    evaluated_by,
                    db_now(cur),
                ),
            )
            return result

    @staticmethod
    def _observations(
        cur: Any, tenant_id: str, goal_id: str
    ) -> tuple[list[OutcomeObservation], dict[tuple[str, str, date], str]]:
        cur.execute(
            "SELECT observation_id,metric_key,value,observed_on,source_ref,recorded_at "
            "FROM manager_goal_outcome_observations WHERE tenant_id=%s AND goal_id=%s",
            (tenant_id, goal_id),
        )
        observations: list[OutcomeObservation] = []
        ids: dict[tuple[str, str, date], str] = {}
        for row in cur.fetchall():
            item = OutcomeObservation(
                row["metric_key"],
                row["value"],
                row["observed_on"],
                row["recorded_at"],
                row["source_ref"],
            )
            observations.append(item)
            ids[(item.metric_key, item.source_ref, item.observed_on)] = str(row["observation_id"])
        return observations, ids

    @staticmethod
    def _history(
        cur: Any, tenant_id: str, goal_id: str
    ) -> tuple[list[OutcomeVerdict], list[RevisionKind | None]]:
        """Earlier verdicts, and the kinds of revision made after the latest failure."""

        cur.execute(
            "SELECT verdict,evaluated_at FROM manager_goal_outcome_evaluations "
            "WHERE tenant_id=%s AND goal_id=%s ORDER BY evaluated_at",
            (tenant_id, goal_id),
        )
        rows = cur.fetchall()
        verdicts = [OutcomeVerdict(row["verdict"]) for row in rows]
        failures = [row["evaluated_at"] for row in rows if row["verdict"] == "not_achieved"]
        if not failures:
            return verdicts, []
        cur.execute(
            "SELECT revision_kind FROM manager_goal_criteria_versions "
            "WHERE tenant_id=%s AND goal_id=%s AND recorded_at>%s ORDER BY version",
            (tenant_id, goal_id, max(failures)),
        )
        kinds = [
            None if item["revision_kind"] is None else RevisionKind(item["revision_kind"])
            for item in cur.fetchall()
        ]
        return verdicts, kinds


if TYPE_CHECKING:

    def _criteria_conformance(adapter: PostgresManagerGoalCriteria) -> ManagerGoalCriteriaPort:
        return adapter

    def _outcome_conformance(adapter: PostgresManagerGoalCriteria) -> ManagerGoalOutcomePort:
        return adapter
