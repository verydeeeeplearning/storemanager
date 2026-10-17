"""목표의 성공 기준과 그 개정 규칙 (PLAN71 R2, DEC-R03).

점주가 맡긴 목표는 "품절을 줄이고 폐기는 늘리지 마"처럼 이루려는 것(주 지표)과 해치지 말아야 할
것(방어 지표)을 함께 말한다. 이 기준을 에이전트가 실패 뒤에 지표를 빼거나, 기간을 늘리거나, 보조
지표로 바꾸면 진짜 원천을 읽는 검증기도 원래 목표와 다른 성공을 판정한다. 그래서 이 모듈은 다음을
고정한다.

1. 주 지표와 방어 지표는 점주가 말한 것이다. 에이전트가 만드는 것은 측정 방법의 서술과 보조
   지표뿐이다.
2. 에이전트가 고칠 수 있는 것은 측정 방법 서술과 보조 지표 추가다. 지표 삭제, 기준값 완화, 방향
   변경, 기간 변경, 보조 지표로 대체는 실패 전후와 관계없이 거절한다.
3. 점주의 명확한 목표 정정은 바로 적용한다. 새 효력 시점을 갖고, 이전 판과 이전 결과는 지우지
   않는다.
4. 판정은 실제 관측으로만 한다. 주 지표나 방어 지표에 관측이 없으면 달성이 아니다.
5. 실패한 뒤 에이전트가 측정 방법을 바꿨다면 점주가 확인하기 전에는 달성으로 표시하지 않는다.

이 모듈은 시계와 저장소를 갖지 않는다. 지금 시각과 읽어 온 관측은 호출자가 넘긴다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from src.domain.entities.manager_conversation import _aware, _uuid
from src.domain.errors import InvalidValue

MAX_METRICS = 8
MAX_WINDOW_DAYS = 366
STATEMENT_MAX_LENGTH = 300
REASON_MAX_LENGTH = 200
LABEL_MAX_LENGTH = 80
DEFINITION_MAX_LENGTH = 200
_KEY = re.compile(r"[a-z][a-z0-9_]{0,63}")


class MetricRole(StrEnum):
    PRIMARY = "primary"  # 점주가 이루라고 한 것
    GUARD = "guard"  # 점주가 해치지 말라고 한 것
    AUXILIARY = "auxiliary"  # 에이전트가 돕기 위해 만든 것. 성공을 정하지 못한다.


class CriterionOrigin(StrEnum):
    OWNER_STATED = "owner_stated"
    AGENT_DEFINED = "agent_defined"


class MetricDirection(StrEnum):
    DECREASE_FROM_BASELINE = "decrease_from_baseline"  # 기준선보다 작아야 한다
    NOT_INCREASE_FROM_BASELINE = "not_increase_from_baseline"  # 기준선보다 커지면 안 된다
    AT_LEAST = "at_least"  # 기준값 이상이어야 한다
    AT_MOST = "at_most"  # 기준값 이하여야 한다


class RevisionKind(StrEnum):
    OWNER_GOAL_CORRECTION = "owner_goal_correction"
    MEASUREMENT_DEFINITION = "measurement_definition"
    AUXILIARY_GOAL = "auxiliary_goal"


class Proposer(StrEnum):
    OWNER = "owner"
    AGENT = "agent"


class RevisionRefusal(StrEnum):
    STALE_VERSION = "stale_version"
    NOT_A_REVISION = "not_a_revision"
    AGENT_MAY_NOT_CHANGE_GOAL = "agent_may_not_change_goal"
    WEAKENS_GOAL = "weakens_goal"
    CHANGE_DOES_NOT_MATCH_KIND = "change_does_not_match_kind"


class OutcomeVerdict(StrEnum):
    ACHIEVED = "achieved"
    NOT_ACHIEVED = "not_achieved"
    NOT_OBSERVED = "not_observed"
    NEEDS_OWNER_CONFIRMATION = "needs_owner_confirmation"


def _text(value: object, what: str, limit: int) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise InvalidValue(f"{what} must be nonblank text of at most {limit} characters")


@dataclass(frozen=True, slots=True)
class OutcomeMetric:
    key: str
    label: str
    role: MetricRole
    origin: CriterionOrigin
    direction: MetricDirection
    reference: Decimal
    definition: str

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or _KEY.fullmatch(self.key) is None:
            raise InvalidValue("metric key must be a short lowercase identifier")
        _text(self.label, "metric label", LABEL_MAX_LENGTH)
        _text(self.definition, "metric definition", DEFINITION_MAX_LENGTH)
        if (
            not isinstance(self.role, MetricRole)
            or not isinstance(self.origin, CriterionOrigin)
            or not isinstance(self.direction, MetricDirection)
        ):
            raise InvalidValue("metric needs its closed role, origin and direction")
        if not isinstance(self.reference, Decimal) or not self.reference.is_finite():
            raise InvalidValue("metric reference must be a finite decimal")
        expected = (
            CriterionOrigin.AGENT_DEFINED
            if self.role is MetricRole.AUXILIARY
            else CriterionOrigin.OWNER_STATED
        )
        if self.origin is not expected:
            raise InvalidValue(
                "primary and guard metrics come from the owner, auxiliary metrics from the agent"
            )


@dataclass(frozen=True, slots=True)
class ObservationWindow:
    start: date
    end: date

    def __post_init__(self) -> None:
        if (
            not isinstance(self.start, date)
            or isinstance(self.start, datetime)
            or not isinstance(self.end, date)
            or isinstance(self.end, datetime)
        ):
            raise InvalidValue("observation window needs calendar dates")
        if self.end < self.start or (self.end - self.start).days + 1 > MAX_WINDOW_DAYS:
            raise InvalidValue(
                f"observation window is ordered and at most {MAX_WINDOW_DAYS} days long"
            )

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


@dataclass(frozen=True, slots=True)
class GoalCriteria:
    goal_id: str
    version: int
    statement: str
    metrics: tuple[OutcomeMetric, ...]
    window: ObservationWindow
    effective_from: datetime
    supersedes_version: int | None
    revision_kind: RevisionKind | None
    reason: str

    def __post_init__(self) -> None:
        _uuid(self.goal_id, "goal criteria goal")
        _text(self.statement, "goal statement", STATEMENT_MAX_LENGTH)
        _text(self.reason, "criteria reason", REASON_MAX_LENGTH)
        _aware(self.effective_from, "criteria effective time")
        if type(self.version) is not int or self.version < 1:
            raise InvalidValue("criteria version starts at 1")
        if self.version == 1:
            if self.supersedes_version is not None or self.revision_kind is not None:
                raise InvalidValue("the first criteria version has no predecessor")
        elif self.supersedes_version != self.version - 1 or not isinstance(
            self.revision_kind, RevisionKind
        ):
            raise InvalidValue("a later criteria version names its predecessor and its kind")
        if (
            not isinstance(self.metrics, tuple)
            or not 1 <= len(self.metrics) <= MAX_METRICS
            or any(not isinstance(metric, OutcomeMetric) for metric in self.metrics)
        ):
            raise InvalidValue(f"criteria carry one to {MAX_METRICS} metrics")
        if len({metric.key for metric in self.metrics}) != len(self.metrics):
            raise InvalidValue("metric keys are unique within one criteria version")
        if not any(metric.role is MetricRole.PRIMARY for metric in self.metrics):
            raise InvalidValue("a goal needs at least one primary metric the owner stated")
        if not isinstance(self.window, ObservationWindow):
            raise InvalidValue("criteria need their observation window")

    def metric(self, key: str) -> OutcomeMetric | None:
        return next((m for m in self.metrics if m.key == key), None)

    @property
    def deciding(self) -> tuple[OutcomeMetric, ...]:
        """성공을 정하는 지표. 보조 지표는 여기에 들지 않는다."""
        return tuple(m for m in self.metrics if m.role is not MetricRole.AUXILIARY)


@dataclass(frozen=True, slots=True)
class CriteriaRevisionProposal:
    kind: RevisionKind
    proposed: GoalCriteria

    def __post_init__(self) -> None:
        if not isinstance(self.kind, RevisionKind) or not isinstance(self.proposed, GoalCriteria):
            raise InvalidValue("a revision names its kind and the criteria it proposes")


@dataclass(frozen=True, slots=True)
class RevisionDecision:
    applied: bool
    refusal: RevisionRefusal | None = None
    criteria: GoalCriteria | None = None
    preserved_version: int | None = None


def _refuse(refusal: RevisionRefusal) -> RevisionDecision:
    return RevisionDecision(False, refusal)


def _differences(current: GoalCriteria, proposed: GoalCriteria) -> tuple[bool, set[str], set[str]]:
    """(statement/window이 달라졌는가, 달라진 지표 키, 추가·삭제된 지표 키)."""
    before = {m.key: m for m in current.metrics}
    after = {m.key: m for m in proposed.metrics}
    added_or_removed = set(before) ^ set(after)
    altered = {key for key in before.keys() & after.keys() if before[key] != after[key]}
    frame = proposed.statement != current.statement or proposed.window != current.window
    return frame, altered, added_or_removed


def decide_criteria_revision(
    current: GoalCriteria,
    proposal: CriteriaRevisionProposal,
    *,
    proposer: Proposer,
    now: datetime,
) -> RevisionDecision:
    """기준 개정을 받아들일지 정한다. 실패 전후와 관계없이 같은 규칙이다."""
    _aware(now, "criteria revision time")
    proposed = proposal.proposed
    if proposed.goal_id != current.goal_id or proposed.version != current.version + 1:
        return _refuse(RevisionRefusal.STALE_VERSION)
    if proposer is Proposer.AGENT and proposal.kind is RevisionKind.OWNER_GOAL_CORRECTION:
        return _refuse(RevisionRefusal.AGENT_MAY_NOT_CHANGE_GOAL)
    frame, altered, edge = _differences(current, proposed)
    if not (frame or altered or edge):
        return _refuse(RevisionRefusal.NOT_A_REVISION)
    if proposer is Proposer.OWNER:
        applied = replace(proposed, effective_from=now, revision_kind=proposal.kind)
        return RevisionDecision(True, None, applied, current.version)
    return _decide_agent_revision(current, proposal, frame, altered, edge)


def _decide_agent_revision(
    current: GoalCriteria,
    proposal: CriteriaRevisionProposal,
    frame: bool,
    altered: set[str],
    edge: set[str],
) -> RevisionDecision:
    proposed = proposal.proposed
    kept = {m.key: m for m in current.metrics}
    after = {m.key: m for m in proposed.metrics}
    deciding_touched = any(
        kept[key].role is not MetricRole.AUXILIARY for key in altered | (edge & kept.keys())
    )
    if frame or deciding_touched:
        # 목표의 문장, 기간, 주 지표와 방어 지표는 에이전트가 건드릴 수 없다. 이름을 무엇으로
        # 붙였는지는 중요하지 않다.
        only_definition_text = (
            not frame
            and not edge
            and all(
                _same_but_definition(kept[key], after[key])
                for key in altered
                if kept[key].role is not MetricRole.AUXILIARY
            )
        )
        if not (proposal.kind is RevisionKind.MEASUREMENT_DEFINITION and only_definition_text):
            return _refuse(RevisionRefusal.WEAKENS_GOAL)
    if proposal.kind is RevisionKind.MEASUREMENT_DEFINITION:
        wrong = bool(edge) or any(not _same_but_definition(kept[k], after[k]) for k in altered)
    else:
        added = edge & after.keys()
        wrong = (
            bool(altered)
            or bool(edge - added)
            or any(after[key].role is not MetricRole.AUXILIARY for key in added)
        )
    if wrong:
        return _refuse(RevisionRefusal.CHANGE_DOES_NOT_MATCH_KIND)
    return RevisionDecision(True, None, proposed, current.version)


def _same_but_definition(before: OutcomeMetric, after: OutcomeMetric) -> bool:
    return replace(before, definition=after.definition, label=after.label) == after


@dataclass(frozen=True, slots=True)
class OutcomeObservation:
    """주 지표나 방어 지표의 실제 측정값 하나. 출처 없는 값은 존재할 수 없다."""

    metric_key: str
    value: Decimal
    observed_on: date
    recorded_at: datetime
    source_ref: str

    def __post_init__(self) -> None:
        if not isinstance(self.metric_key, str) or _KEY.fullmatch(self.metric_key) is None:
            raise InvalidValue("observation names a metric key")
        if not isinstance(self.value, Decimal) or not self.value.is_finite():
            raise InvalidValue("observation value must be a finite decimal")
        if not isinstance(self.observed_on, date) or isinstance(self.observed_on, datetime):
            raise InvalidValue("observation needs the calendar date it covers")
        _aware(self.recorded_at, "observation record time")
        _text(self.source_ref, "observation source", 512)


@dataclass(frozen=True, slots=True)
class OutcomeEvaluation:
    verdict: OutcomeVerdict
    unobserved: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    used: Mapping[str, OutcomeObservation] = field(default_factory=lambda: MappingProxyType({}))


def _satisfied(metric: OutcomeMetric, value: Decimal) -> bool:
    reference = metric.reference
    return {
        MetricDirection.DECREASE_FROM_BASELINE: value < reference,
        MetricDirection.NOT_INCREASE_FROM_BASELINE: value <= reference,
        MetricDirection.AT_LEAST: value >= reference,
        MetricDirection.AT_MOST: value <= reference,
    }[metric.direction]


def evaluate_outcome(
    criteria: GoalCriteria,
    observations: Iterable[OutcomeObservation],
    *,
    earlier_verdicts: Sequence[OutcomeVerdict] = (),
    revision_kinds_since_failure: Sequence[RevisionKind | None] | None = None,
    owner_confirmed_measurement: bool = False,
) -> OutcomeEvaluation:
    """실제 관측으로만 판정한다. 같은 지표에 늦은 정정이 있으면 가장 나중에 기록한 값을 쓴다."""
    used: dict[str, OutcomeObservation] = {}
    for item in observations:
        metric = criteria.metric(item.metric_key)
        if metric is None or not criteria.window.contains(item.observed_on):
            continue
        held = used.get(item.metric_key)
        if held is None or item.recorded_at > held.recorded_at:
            used[item.metric_key] = item
    deciding = criteria.deciding
    unobserved = tuple(m.key for m in deciding if m.key not in used)
    frozen_used = MappingProxyType(dict(used))
    if unobserved:
        return OutcomeEvaluation(OutcomeVerdict.NOT_OBSERVED, unobserved, (), frozen_used)
    failed = tuple(m.key for m in deciding if not _satisfied(m, used[m.key].value))
    if failed:
        return OutcomeEvaluation(OutcomeVerdict.NOT_ACHIEVED, (), failed, frozen_used)
    kinds = (
        tuple(revision_kinds_since_failure)
        if revision_kinds_since_failure is not None
        else (criteria.revision_kind,)
    )
    if (
        OutcomeVerdict.NOT_ACHIEVED in earlier_verdicts
        and RevisionKind.MEASUREMENT_DEFINITION in kinds
        and not owner_confirmed_measurement
    ):
        return OutcomeEvaluation(OutcomeVerdict.NEEDS_OWNER_CONFIRMATION, (), (), frozen_used)
    return OutcomeEvaluation(OutcomeVerdict.ACHIEVED, (), (), frozen_used)


__all__ = [
    "CriteriaRevisionProposal",
    "CriterionOrigin",
    "GoalCriteria",
    "MetricDirection",
    "MetricRole",
    "ObservationWindow",
    "OutcomeEvaluation",
    "OutcomeMetric",
    "OutcomeObservation",
    "OutcomeVerdict",
    "Proposer",
    "RevisionDecision",
    "RevisionKind",
    "RevisionRefusal",
    "decide_criteria_revision",
    "evaluate_outcome",
]
