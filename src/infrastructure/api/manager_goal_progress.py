"""Read-only goal progress HTTP surface: counts of child work, never a goal-achieved claim."""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from psycopg import Error as DatabaseError
from pydantic import BaseModel

from src.application.use_cases.manager_goal_progress import (
    DEFAULT_GOALS_PER_PAGE,
    MAX_GOALS_PER_PAGE,
    ManagerGoalProgressService,
)
from src.domain.entities.autonomous_manager_intents import AutonomousIntentKind
from src.domain.entities.manager_goal_criteria import MetricDirection, MetricRole, OutcomeVerdict
from src.domain.entities.manager_goal_progress import (
    GoalDerivedWork,
    GoalItemProgress,
    GoalItemState,
    GoalMetricView,
    GoalOutcomeProgress,
    GoalProgress,
    GoalVerdictView,
)
from src.domain.entities.manager_plan_revision import StepState
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.api.auth import IdentityResolver, resolve_http_product_identity

_log = logging.getLogger("storeos.api.manager_goal_progress")


class GoalRoundsDTO(BaseModel):
    recorded: int
    completed: int


class GoalItemDTO(BaseModel):
    case_id: str
    state: GoalItemState
    updated_at: datetime
    kind: AutonomousIntentKind | None
    summary: str | None
    result_recorded: bool | None
    owner_confirmed: bool | None
    rounds: GoalRoundsDTO | None


class GoalCountsDTO(BaseModel):
    done: int
    in_progress: int
    awaiting_decision: int
    stopped: int
    failed: int


class GoalMetricDTO(BaseModel):
    key: str
    label: str
    role: MetricRole
    direction: MetricDirection
    reference: Decimal
    definition: str


class GoalVerdictDTO(BaseModel):
    """The stored verdict. `current` is False when the criteria changed after it was made."""

    verdict: OutcomeVerdict
    criteria_version: int
    evaluated_at: datetime
    unobserved: list[str]
    failed: list[str]
    current: bool


class GoalOutcomeDTO(BaseModel):
    criteria_version: int
    statement: str
    window_start: date
    window_end: date
    metrics: list[GoalMetricDTO]
    latest: GoalVerdictDTO | None


class GoalDerivedDTO(BaseModel):
    case_id: str
    feature_id: str
    summary: str
    state: GoalItemState
    updated_at: datetime
    plan_state: StepState | None
    generation: int | None


class GoalDTO(BaseModel):
    goal_id: str
    store_id: str
    accepted_at: datetime
    expires_at: datetime
    item_count: int
    title: str | None
    own: bool
    counts: GoalCountsDTO
    items: list[GoalItemDTO]
    outcome: GoalOutcomeDTO | None
    plan_revision: int | None
    derived: list[GoalDerivedDTO]


class GoalProgressPageDTO(BaseModel):
    goals: list[GoalDTO]
    as_of: datetime


def _private(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Vary"] = "Authorization"


def _item(item: GoalItemProgress) -> GoalItemDTO:
    return GoalItemDTO(
        case_id=item.case_id,
        state=item.state,
        updated_at=item.updated_at,
        kind=item.kind,
        summary=item.summary,
        result_recorded=item.result_recorded,
        owner_confirmed=item.owner_confirmed,
        rounds=GoalRoundsDTO(recorded=item.rounds.recorded, completed=item.rounds.completed)
        if item.rounds
        else None,
    )


def _metric(metric: GoalMetricView) -> GoalMetricDTO:
    return GoalMetricDTO(
        key=metric.key,
        label=metric.label,
        role=metric.role,
        direction=metric.direction,
        reference=metric.reference,
        definition=metric.definition,
    )


def _verdict(verdict: GoalVerdictView, *, current: bool) -> GoalVerdictDTO:
    return GoalVerdictDTO(
        verdict=verdict.verdict,
        criteria_version=verdict.criteria_version,
        evaluated_at=verdict.evaluated_at,
        unobserved=list(verdict.unobserved),
        failed=list(verdict.failed),
        current=current,
    )


def _outcome(outcome: GoalOutcomeProgress) -> GoalOutcomeDTO:
    return GoalOutcomeDTO(
        criteria_version=outcome.criteria_version,
        statement=outcome.statement,
        window_start=outcome.window_start,
        window_end=outcome.window_end,
        metrics=[_metric(metric) for metric in outcome.metrics],
        latest=None
        if outcome.latest is None
        else _verdict(outcome.latest, current=outcome.latest_is_current),
    )


def _derived(work: GoalDerivedWork) -> GoalDerivedDTO:
    return GoalDerivedDTO(
        case_id=work.case_id,
        feature_id=work.feature_id,
        summary=work.summary,
        state=work.state,
        updated_at=work.updated_at,
        plan_state=work.plan_state,
        generation=work.generation,
    )


def _goal(goal: GoalProgress) -> GoalDTO:
    counts = goal.counts
    return GoalDTO(
        goal_id=goal.goal_id,
        store_id=goal.store_id,
        accepted_at=goal.accepted_at,
        expires_at=goal.expires_at,
        item_count=goal.item_count,
        title=goal.title,
        own=goal.own,
        counts=GoalCountsDTO(**{state.value: count for state, count in counts.items()}),
        items=[_item(item) for item in goal.items],
        outcome=None if goal.outcome is None else _outcome(goal.outcome),
        plan_revision=goal.plan_revision,
        derived=[_derived(work) for work in goal.derived],
    )


def create_manager_goal_progress_router(
    *, service: ManagerGoalProgressService | None, identity_resolver: IdentityResolver | None
) -> APIRouter:
    router = APIRouter(prefix="/v1/manager/goals", dependencies=[Depends(_private)])

    @router.get("/progress", response_model=GoalProgressPageDTO)
    def progress(
        request: Request,
        store_id: Annotated[UUID, Query()],
        limit: Annotated[int, Query(ge=1, le=MAX_GOALS_PER_PAGE)] = DEFAULT_GOALS_PER_PAGE,
    ) -> GoalProgressPageDTO:
        if identity_resolver is None:
            raise HTTPException(503, detail="identity_not_configured")
        identity = resolve_http_product_identity(
            request, identity_resolver, _log, "goal progress identity unavailable"
        )
        if identity.role not in {"owner", "hq_admin", "store_manager"}:
            raise HTTPException(403, detail="forbidden")
        if service is None:
            raise HTTPException(503, detail="goal_progress_not_configured")
        if set(request.query_params) - {"store_id", "limit"}:
            raise HTTPException(422, detail="invalid_goal_progress")
        try:
            page = service.list(identity, store_id=str(store_id), limit=limit)
            return GoalProgressPageDTO(goals=[_goal(goal) for goal in page.goals], as_of=page.as_of)
        except PermissionDenied as exc:
            raise HTTPException(403, detail="forbidden") from exc
        except InvalidValue as exc:
            raise HTTPException(422, detail="invalid_goal_progress") from exc
        except DatabaseError as exc:
            raise HTTPException(503, detail="goal_progress_unavailable") from exc

    return router
