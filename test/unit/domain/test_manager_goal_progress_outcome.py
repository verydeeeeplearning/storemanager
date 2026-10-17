"""Goal progress shows the owner's criteria, the stored verdict and the work the manager opened.

None of these are computed on the read path. A verdict is shown only as stored, an older verdict is
marked as judging an older criteria version, and another manager's view never carries any of it.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from src.domain.entities.manager_goal_criteria import MetricDirection, MetricRole, OutcomeVerdict
from src.domain.entities.manager_goal_progress import (
    MAX_DERIVED_SHOWN,
    GoalDerivedWork,
    GoalItemProgress,
    GoalItemState,
    GoalMetricView,
    GoalOutcomeProgress,
    GoalProgress,
    GoalVerdictView,
)
from src.domain.entities.manager_plan_revision import StepState
from src.domain.errors import InvalidValue

NOW = datetime(2026, 10, 15, tzinfo=UTC)


def metric(key="stockout_days", role=MetricRole.PRIMARY, **changes):
    values = dict(
        key=key,
        label="품절 일수",
        role=role,
        direction=MetricDirection.DECREASE_FROM_BASELINE,
        reference=Decimal("4"),
        definition="재고가 0이던 날의 수",
    )
    return GoalMetricView(**(values | changes))


def verdict(kind=OutcomeVerdict.NOT_OBSERVED, version=1, **changes):
    values = dict(verdict=kind, criteria_version=version, evaluated_at=NOW)
    if kind is OutcomeVerdict.NOT_OBSERVED:
        values["unobserved"] = ("stockout_days",)
    if kind is OutcomeVerdict.NOT_ACHIEVED:
        values["failed"] = ("stockout_days",)
    return GoalVerdictView(**(values | changes))


def outcome(**changes):
    values = dict(
        criteria_version=1,
        statement="품절을 줄이고 싶어요",
        window_start=date(2026, 10, 1),
        window_end=date(2026, 10, 31),
        metrics=(metric(),),
    )
    return GoalOutcomeProgress(**(values | changes))


def work(**changes):
    values = dict(
        case_id=str(uuid4()),
        feature_id="F06",
        summary="원두 마진을 점검합니다",
        state=GoalItemState.IN_PROGRESS,
        updated_at=NOW,
    )
    return GoalDerivedWork(**(values | changes))


def progress(**changes):
    values = dict(
        goal_id=str(uuid4()),
        store_id=str(uuid4()),
        accepted_at=NOW - timedelta(hours=1),
        expires_at=NOW + timedelta(days=1),
        item_count=1,
        title="품절 줄이기",
        own=True,
        items=(),
    )
    return GoalProgress(**(values | changes))


def test_the_acceptors_view_carries_criteria_plan_and_derived_work():
    value = progress(outcome=outcome(), plan_revision=2, derived=(work(),))
    assert value.outcome is not None and value.plan_revision == 2 and len(value.derived) == 1
    assert progress().outcome is None and progress().plan_revision is None
    assert progress().derived == ()


def test_another_managers_view_never_carries_criteria_plan_or_derived_work():
    for extra in (
        {"outcome": outcome()},
        {"plan_revision": 0},
        {"derived": (work(),)},
    ):
        with pytest.raises(InvalidValue, match="another manager never receives"):
            progress(own=False, title=None, **extra)
    progress(own=False, title=None)


def test_derived_work_does_not_count_toward_the_accepted_items():
    accepted = GoalItemProgress(case_id=str(uuid4()), state=GoalItemState.DONE, updated_at=NOW)
    value = progress(items=(accepted,), derived=(work(), work()))
    assert value.item_count == 1 and sum(value.counts.values()) == 1
    assert [item.case_id for item in value.open_items] == []


def test_a_case_appears_once_either_as_an_accepted_item_or_as_derived_work():
    same = str(uuid4())
    accepted = GoalItemProgress(case_id=same, state=GoalItemState.DONE, updated_at=NOW)
    with pytest.raises(InvalidValue, match="appears once"):
        progress(items=(accepted,), derived=(work(case_id=same),))
    with pytest.raises(InvalidValue, match="appears once"):
        progress(derived=(work(case_id=same), work(case_id=same)))


def test_the_derived_list_is_bounded():
    progress(derived=tuple(work() for _ in range(MAX_DERIVED_SHOWN)))
    with pytest.raises(InvalidValue, match="at most"):
        progress(derived=tuple(work() for _ in range(MAX_DERIVED_SHOWN + 1)))


def test_a_plan_step_names_its_plan_state_and_generation_together():
    step = work(plan_state=StepState.ACTIVE, generation=1)
    assert step.plan_state is StepState.ACTIVE and step.generation == 1
    cancelled = work(plan_state=StepState.CANCELLED, generation=2)
    assert cancelled.generation == 2
    for changes in (
        {"plan_state": StepState.ACTIVE},
        {"generation": 1},
        {"plan_state": StepState.ACTIVE, "generation": 0},
        {"plan_state": "active", "generation": 1},
    ):
        with pytest.raises(InvalidValue):
            work(**changes)


def test_derived_work_needs_its_kind_summary_and_state():
    for changes in ({"feature_id": " "}, {"summary": ""}, {"state": "done"}, {"case_id": "x"}):
        with pytest.raises(InvalidValue):
            work(**changes)
    with pytest.raises(InvalidValue):
        work(updated_at=datetime(2026, 10, 15))


def test_a_negative_plan_revision_is_refused():
    progress(plan_revision=0)
    with pytest.raises(InvalidValue, match="starts at 0"):
        progress(plan_revision=-1)


# ── 판정은 저장된 사실이다 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("kind", "extra"),
    [
        (OutcomeVerdict.NOT_OBSERVED, {"unobserved": ()}),
        (OutcomeVerdict.NOT_ACHIEVED, {"failed": ()}),
        (OutcomeVerdict.ACHIEVED, {"unobserved": ("stockout_days",)}),
        (OutcomeVerdict.ACHIEVED, {"failed": ("stockout_days",)}),
        (OutcomeVerdict.NEEDS_OWNER_CONFIRMATION, {"failed": ("stockout_days",)}),
    ],
)
def test_a_verdict_lists_the_metrics_that_explain_it_and_only_then(kind, extra):
    with pytest.raises(InvalidValue, match="explain it"):
        verdict(kind, **extra)


def test_every_stored_verdict_shape_is_accepted():
    for kind in OutcomeVerdict:
        assert verdict(kind).verdict is kind


def test_a_verdict_needs_a_closed_verdict_a_version_and_a_time():
    with pytest.raises(InvalidValue):
        verdict(version=0)
    with pytest.raises(InvalidValue):
        GoalVerdictView(verdict="achieved", criteria_version=1, evaluated_at=NOW)
    with pytest.raises(InvalidValue):
        verdict(evaluated_at=datetime(2026, 10, 15))
    with pytest.raises(InvalidValue):
        verdict(unobserved=["stockout_days"])


def test_a_verdict_of_an_older_criteria_version_is_marked_as_not_current():
    assert outcome(criteria_version=2, latest=verdict(version=2)).latest_is_current is True
    assert outcome(criteria_version=2, latest=verdict(version=1)).latest_is_current is False
    assert outcome(criteria_version=1).latest_is_current is False


def test_a_verdict_cannot_judge_a_version_that_does_not_exist_yet():
    with pytest.raises(InvalidValue, match="does not exist yet"):
        outcome(criteria_version=1, latest=verdict(version=2))


def test_an_outcome_needs_a_primary_unique_bounded_metric_list():
    with pytest.raises(InvalidValue, match="primary"):
        outcome(metrics=(metric(role=MetricRole.GUARD),))
    with pytest.raises(InvalidValue, match="primary"):
        outcome(metrics=(metric(), metric()))
    with pytest.raises(InvalidValue, match="one to eight"):
        outcome(metrics=())
    many = tuple(metric(key=f"m{i}", role=MetricRole.AUXILIARY) for i in range(8))
    with pytest.raises(InvalidValue, match="one to eight"):
        outcome(metrics=(metric(), *many))
    outcome(metrics=(metric(), metric(key="waste", role=MetricRole.GUARD)))


def test_an_outcome_needs_its_statement_version_and_ordered_window():
    for changes in (
        {"statement": " "},
        {"criteria_version": 0},
        {"window_end": date(2026, 9, 30)},
        {"window_start": datetime(2026, 10, 1)},
    ):
        with pytest.raises(InvalidValue):
            outcome(**changes)


def test_a_metric_view_needs_its_text_enums_and_a_finite_reference():
    for changes in (
        {"key": " "},
        {"label": ""},
        {"definition": " "},
        {"role": "primary"},
        {"direction": "at_least"},
        {"reference": Decimal("NaN")},
        {"reference": 4},
    ):
        with pytest.raises(InvalidValue):
            metric(**changes)
