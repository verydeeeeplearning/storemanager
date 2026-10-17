"""Ports of the goal success criteria owner (PLAN71 R2, DEC-R03)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from datetime import date

    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.manager_goal_criteria import (
        GoalCriteria,
        OutcomeEvaluation,
        OutcomeMetric,
        OutcomeObservation,
        RevisionKind,
        RevisionRefusal,
    )
    from src.domain.interfaces.ports.sense import RunContext


@dataclass(frozen=True, slots=True)
class GoalChoice:
    """점주가 받아들인 목표 중 하나. 어느 목표의 기준인지 모델이 고르게 할 때 쓴다."""

    goal_id: str
    title: str
    criteria_version: int | None


@dataclass(frozen=True, slots=True)
class CriteriaChange:
    """기준을 적용했으면 새 판을, 거절했으면 이유를, 목표가 여럿이면 선택지를 담는다.

    같은 도구 호출의 재전송은 replayed다.
    """

    applied: bool
    criteria: GoalCriteria | None = None
    refusal: RevisionRefusal | None = None
    replayed: bool = False
    choices: tuple[GoalChoice, ...] = ()


class ManagerGoalCriteriaPort(Protocol):
    """Each call verifies its run and source in its own transaction, then writes one version."""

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
        """The owner's own words in this run's message define the first version or correct it.

        Without a goal id the owner's only active goal in the store is used; several goals
        return the choices instead of guessing.
        """
        ...

    def refine_by_agent(
        self,
        context: RunContext,
        *,
        kind: RevisionKind,
        build: Callable[[GoalCriteria], GoalCriteria],
        reason: str,
        tool_call_id: str,
    ) -> CriteriaChange:
        """An operational run refines how the goal is measured, never what was asked."""
        ...


class ManagerGoalOutcomePort(Protocol):
    """Verifiers record real observations; the evaluator derives and records the verdict."""

    def record_observation(
        self,
        tenant_id: str,
        store_id: str,
        goal_id: str,
        observation: OutcomeObservation,
        *,
        recorded_by: str,
    ) -> bool:
        """True when this observation is new, False when the same source already recorded it."""
        ...

    def evaluate(
        self, tenant_id: str, store_id: str, goal_id: str, *, evaluated_by: str
    ) -> OutcomeEvaluation:
        """Evaluate the current criteria against the real observations and record the verdict.

        The owner's confirmation of a changed measurement needs the owner's own session and has
        no path here, so a verdict never rests on a confirmation this port did not witness.
        """
        ...
