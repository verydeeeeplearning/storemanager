"""Goal progress is a set of facts about child work; child states are never promoted to success.

An accepted goal (`manager_goals`) has no completion contract of its own. A child Case reaching a
terminal state, a recorded result and an owner confirmation are separate facts, and none of them is
promoted into 'the goal succeeded'. Private review text exists only on the acceptor's own view.

The acceptor's own view also carries the goal's success criteria and the latest verdict that was
recorded against them (PLAN71 R2). That verdict is a stored fact, never computed here: the database
refuses to store `achieved` unless the latest real observation of every deciding metric satisfies
it, and a verdict made against an older criteria version is shown as such. Work the manager opened
for the goal (derived tasks and plan steps) is listed apart from the accepted items and is not part
of their counts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from src.domain.entities.autonomous_manager_intents import AutonomousIntentKind
from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.entities.manager_goal_criteria import (
    MAX_METRICS,
    MetricDirection,
    MetricRole,
    OutcomeVerdict,
)
from src.domain.entities.manager_plan_revision import StepState
from src.domain.errors import InvalidValue
from src.domain.value_objects.manager import CaseLifecycle, UserAttention

MAX_DERIVED_SHOWN = 50


class GoalItemState(StrEnum):
    DONE = "done"
    IN_PROGRESS = "in_progress"
    AWAITING_DECISION = "awaiting_decision"
    STOPPED = "stopped"
    FAILED = "failed"


_OPEN = (GoalItemState.IN_PROGRESS, GoalItemState.AWAITING_DECISION)


def classify_goal_item(lifecycle: CaseLifecycle, attention: UserAttention) -> GoalItemState:
    """A terminal Case state wins; only a live Case can be waiting for a person's decision."""
    if lifecycle is CaseLifecycle.RESOLVED:
        return GoalItemState.DONE
    if lifecycle is CaseLifecycle.CANCELLED:
        return GoalItemState.STOPPED
    if lifecycle is CaseLifecycle.FAILED:
        return GoalItemState.FAILED
    if (
        lifecycle in {CaseLifecycle.NEEDS_TAKEOVER, CaseLifecycle.AWAITING_APPROVAL}
        or attention is UserAttention.DECISION
    ):
        return GoalItemState.AWAITING_DECISION
    return GoalItemState.IN_PROGRESS


@dataclass(frozen=True, slots=True)
class GoalRoundSummary:
    """Recorded rounds of one recurring responsibility. No native source produces this yet."""

    recorded: int
    completed: int

    def __post_init__(self) -> None:
        if (
            type(self.recorded) is not int
            or type(self.completed) is not int
            or self.recorded < 0
            or not 0 <= self.completed <= self.recorded
        ):
            raise InvalidValue("round summary needs 0 <= completed <= recorded")


@dataclass(frozen=True, slots=True)
class GoalItemProgress:
    case_id: str
    state: GoalItemState
    updated_at: datetime
    # Private review facts: all present together on the acceptor's own view, else all None.
    # `owner_confirmed` is True only while the latest current owner record is a positive one.
    kind: AutonomousIntentKind | None = None
    summary: str | None = None
    result_recorded: bool | None = None
    owner_confirmed: bool | None = None
    rounds: GoalRoundSummary | None = None

    def __post_init__(self) -> None:
        _uuid(self.case_id, "goal item case")
        _aware(self.updated_at, "goal item update time")
        if not isinstance(self.state, GoalItemState):
            raise InvalidValue("goal item needs its closed state")
        private = (self.kind, self.summary, self.result_recorded, self.owner_confirmed)
        if any(value is None for value in private) and any(value is not None for value in private):
            raise InvalidValue("private goal item facts travel together")
        if self.kind is None:
            if self.rounds is not None:
                raise InvalidValue("rounds belong to a private item view")
            return
        if (
            not isinstance(self.kind, AutonomousIntentKind)
            or not isinstance(self.summary, str)
            or not self.summary.strip()
            or type(self.result_recorded) is not bool
            or type(self.owner_confirmed) is not bool
        ):
            raise InvalidValue("private goal item facts are malformed")
        if self.rounds is not None and (
            not isinstance(self.rounds, GoalRoundSummary)
            or self.kind is not AutonomousIntentKind.RESPONSIBILITY
        ):
            raise InvalidValue("only a recurring responsibility has rounds")

    @property
    def is_private(self) -> bool:
        return self.kind is not None


@dataclass(frozen=True, slots=True)
class GoalMetricView:
    """One metric of the success criteria, as the owner stated it or the agent described it."""

    key: str
    label: str
    role: MetricRole
    direction: MetricDirection
    reference: Decimal
    definition: str

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value.strip()
            for value in (self.key, self.label, self.definition)
        ):
            raise InvalidValue("a goal metric view needs its key, label and definition")
        if not isinstance(self.role, MetricRole) or not isinstance(self.direction, MetricDirection):
            raise InvalidValue("a goal metric view needs its closed role and direction")
        if not isinstance(self.reference, Decimal) or not self.reference.is_finite():
            raise InvalidValue("a goal metric view needs a finite reference")


@dataclass(frozen=True, slots=True)
class GoalVerdictView:
    """The latest stored verdict. The same shape rules as the table's own CHECK constraints."""

    verdict: OutcomeVerdict
    criteria_version: int
    evaluated_at: datetime
    unobserved: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _aware(self.evaluated_at, "goal verdict time")
        if not isinstance(self.verdict, OutcomeVerdict):
            raise InvalidValue("a goal verdict names its closed verdict")
        if type(self.criteria_version) is not int or self.criteria_version < 1:
            raise InvalidValue("a goal verdict names the criteria version it judged")
        if not isinstance(self.unobserved, tuple) or not isinstance(self.failed, tuple):
            raise InvalidValue("a goal verdict carries immutable metric key lists")
        if (self.verdict is OutcomeVerdict.NOT_OBSERVED) != bool(self.unobserved) or (
            self.verdict is OutcomeVerdict.NOT_ACHIEVED
        ) != bool(self.failed):
            raise InvalidValue("a verdict lists the metrics that explain it, and only then")


@dataclass(frozen=True, slots=True)
class GoalOutcomeProgress:
    """The acceptor's success criteria and the verdict recorded against them, if any."""

    criteria_version: int
    statement: str
    window_start: date
    window_end: date
    metrics: tuple[GoalMetricView, ...]
    latest: GoalVerdictView | None = None

    def __post_init__(self) -> None:
        if type(self.criteria_version) is not int or self.criteria_version < 1:
            raise InvalidValue("goal outcome names its criteria version")
        if not isinstance(self.statement, str) or not self.statement.strip():
            raise InvalidValue("goal outcome carries the owner's statement")
        if (
            not isinstance(self.window_start, date)
            or isinstance(self.window_start, datetime)
            or not isinstance(self.window_end, date)
            or isinstance(self.window_end, datetime)
            or self.window_end < self.window_start
        ):
            raise InvalidValue("goal outcome needs an ordered observation window")
        if not isinstance(self.metrics, tuple) or not 1 <= len(self.metrics) <= MAX_METRICS:
            raise InvalidValue("goal outcome carries one to eight metrics")
        keys = [metric.key for metric in self.metrics]
        if len(set(keys)) != len(keys) or not any(
            metric.role is MetricRole.PRIMARY for metric in self.metrics
        ):
            raise InvalidValue("goal outcome carries unique metrics with a primary one")
        if self.latest is not None and (
            not isinstance(self.latest, GoalVerdictView)
            or self.latest.criteria_version > self.criteria_version
        ):
            raise InvalidValue("a verdict cannot judge a criteria version that does not exist yet")

    @property
    def latest_is_current(self) -> bool:
        """False when the criteria changed after the verdict, so it judged an older version."""
        return self.latest is not None and self.latest.criteria_version == self.criteria_version


@dataclass(frozen=True, slots=True)
class GoalDerivedWork:
    """Work the manager opened for this goal. `plan_state` is None outside any plan revision."""

    case_id: str
    feature_id: str
    summary: str
    state: GoalItemState
    updated_at: datetime
    plan_state: StepState | None = None
    generation: int | None = None

    def __post_init__(self) -> None:
        _uuid(self.case_id, "derived work case")
        _aware(self.updated_at, "derived work update time")
        if not isinstance(self.feature_id, str) or not self.feature_id.strip():
            raise InvalidValue("derived work names its kind")
        if not isinstance(self.summary, str) or not self.summary.strip():
            raise InvalidValue("derived work carries its summary")
        if not isinstance(self.state, GoalItemState):
            raise InvalidValue("derived work needs its closed state")
        if (self.plan_state is None) != (self.generation is None):
            raise InvalidValue("a plan step names both its plan state and its generation")
        if self.plan_state is not None and (
            not isinstance(self.plan_state, StepState)
            or type(self.generation) is not int
            or self.generation < 1
        ):
            raise InvalidValue("a plan step names a closed plan state and a generation from 1")


@dataclass(frozen=True, slots=True)
class GoalProgress:
    goal_id: str
    store_id: str
    accepted_at: datetime
    expires_at: datetime
    item_count: int
    title: str | None
    own: bool
    items: tuple[GoalItemProgress, ...]
    outcome: GoalOutcomeProgress | None = None
    plan_revision: int | None = None
    derived: tuple[GoalDerivedWork, ...] = ()

    def __post_init__(self) -> None:
        _uuid(self.goal_id, "goal")
        _uuid(self.store_id, "goal store")
        _aware(self.accepted_at, "goal acceptance time")
        _aware(self.expires_at, "goal retention time")
        if (
            self.expires_at <= self.accepted_at
            or type(self.item_count) is not int
            or not 1 <= self.item_count <= 20
        ):
            raise InvalidValue("goal needs a retained window and one to twenty accepted items")
        if not isinstance(self.items, tuple) or len(self.items) > self.item_count:
            raise InvalidValue("a goal cannot show more child work than it accepted")
        if len({item.case_id for item in self.items}) != len(self.items):
            raise InvalidValue("a child Case appears once under its goal")
        if self.own != (self.title is not None) or (
            self.title is not None and not self.title.strip()
        ):
            raise InvalidValue("only the acceptor's own goal carries its title")
        if not self.own and any(item.is_private for item in self.items):
            raise InvalidValue("another manager never receives private item facts")
        if not self.own and (
            self.outcome is not None or self.plan_revision is not None or self.derived
        ):
            raise InvalidValue("another manager never receives criteria, plan or derived work")
        if self.plan_revision is not None and (
            type(self.plan_revision) is not int or self.plan_revision < 0
        ):
            raise InvalidValue("a plan revision starts at 0")
        if not isinstance(self.derived, tuple) or len(self.derived) > MAX_DERIVED_SHOWN:
            raise InvalidValue(f"a goal shows at most {MAX_DERIVED_SHOWN} derived works")
        shown = [work.case_id for work in self.derived] + [item.case_id for item in self.items]
        if len(set(shown)) != len(shown):
            raise InvalidValue("a Case appears once under its goal, as an item or as derived work")

    @property
    def counts(self) -> dict[GoalItemState, int]:
        return {state: sum(item.state is state for item in self.items) for state in GoalItemState}

    @property
    def open_items(self) -> tuple[GoalItemProgress, ...]:
        return tuple(item for item in self.items if item.state in _OPEN)


@dataclass(frozen=True, slots=True)
class GoalProgressPage:
    goals: tuple[GoalProgress, ...]
    as_of: datetime

    def __post_init__(self) -> None:
        _aware(self.as_of, "goal progress snapshot time")
        if not isinstance(self.goals, tuple):
            raise InvalidValue("goal progress page needs a goal tuple")
