"""Goal progress is a count of real child work; it never claims that the goal was achieved."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.autonomous_manager_intents import AutonomousIntentKind
from src.domain.entities.manager_goal_progress import (
    GoalItemProgress,
    GoalItemState,
    GoalProgress,
    GoalRoundSummary,
    classify_goal_item,
)
from src.domain.errors import InvalidValue
from src.domain.value_objects.manager import CaseLifecycle, UserAttention

NOW = datetime(2026, 10, 10, tzinfo=UTC)


def item(state=GoalItemState.IN_PROGRESS, **changes):
    return GoalItemProgress(
        **dict(case_id=str(uuid4()), state=state, updated_at=NOW) | changes,
    )


def goal(items, **changes):
    values = dict(
        goal_id=str(uuid4()),
        store_id=str(uuid4()),
        accepted_at=NOW - timedelta(hours=1),
        expires_at=NOW + timedelta(days=1),
        item_count=max(len(items), 1),
        title=None,
        own=False,
        items=tuple(items),
    )
    return GoalProgress(**(values | changes))


@pytest.mark.parametrize(
    ("lifecycle", "attention", "expected"),
    [
        (CaseLifecycle.RESOLVED, UserAttention.NONE, GoalItemState.DONE),
        (CaseLifecycle.CANCELLED, UserAttention.NONE, GoalItemState.STOPPED),
        (CaseLifecycle.FAILED, UserAttention.IMMEDIATE, GoalItemState.FAILED),
        (CaseLifecycle.NEEDS_TAKEOVER, UserAttention.NONE, GoalItemState.AWAITING_DECISION),
        (CaseLifecycle.AWAITING_APPROVAL, UserAttention.NONE, GoalItemState.AWAITING_DECISION),
        (CaseLifecycle.MONITORING, UserAttention.DECISION, GoalItemState.AWAITING_DECISION),
        (CaseLifecycle.EXECUTING, UserAttention.DIGEST, GoalItemState.IN_PROGRESS),
        (CaseLifecycle.MONITORING, UserAttention.NONE, GoalItemState.IN_PROGRESS),
        (CaseLifecycle.DETECTED, UserAttention.IMMEDIATE, GoalItemState.IN_PROGRESS),
    ],
)
def test_case_state_maps_to_one_fact_state(lifecycle, attention, expected):
    assert classify_goal_item(lifecycle, attention) is expected


def test_terminal_case_state_wins_over_a_stale_attention_flag():
    assert classify_goal_item(CaseLifecycle.RESOLVED, UserAttention.DECISION) is GoalItemState.DONE


def test_counts_and_open_items_are_facts_over_visible_children_only():
    items = [
        item(GoalItemState.DONE),
        item(GoalItemState.DONE),
        item(GoalItemState.IN_PROGRESS),
        item(GoalItemState.AWAITING_DECISION),
        item(GoalItemState.STOPPED),
        item(GoalItemState.FAILED),
    ]
    value = goal(items, item_count=7)
    assert value.counts == {
        GoalItemState.DONE: 2,
        GoalItemState.IN_PROGRESS: 1,
        GoalItemState.AWAITING_DECISION: 1,
        GoalItemState.STOPPED: 1,
        GoalItemState.FAILED: 1,
    }
    assert [x.state for x in value.open_items] == [
        GoalItemState.IN_PROGRESS,
        GoalItemState.AWAITING_DECISION,
    ]
    assert value.item_count == 7


def test_the_goal_has_no_achievement_attribute_even_when_every_child_is_done():
    value = goal([item(GoalItemState.DONE), item(GoalItemState.DONE)])
    assert value.open_items == ()
    names = set(GoalProgress.__dataclass_fields__) | {
        n for n in dir(value) if not n.startswith("_")
    }
    assert not {n for n in names if "achiev" in n or "complete" in n or "success" in n}


def test_private_fields_must_travel_together_and_only_with_an_own_goal():
    private = item(
        kind=AutonomousIntentKind.TASK,
        summary="가게 마감 점검을 확인합니다",
        result_recorded=False,
        owner_confirmed=False,
    )
    goal([private], own=True, title="마감 정리")
    with pytest.raises(InvalidValue):
        goal([private], own=False)
    with pytest.raises(InvalidValue):
        item(kind=AutonomousIntentKind.TASK)
    with pytest.raises(InvalidValue):
        goal([item()], own=True, title=None)
    with pytest.raises(InvalidValue):
        goal([item()], own=False, title="남의 제목")


def test_rounds_are_only_for_a_recurring_item_and_never_exceed_what_was_recorded():
    recurring = item(
        kind=AutonomousIntentKind.RESPONSIBILITY,
        summary="매일 확인합니다",
        result_recorded=False,
        owner_confirmed=False,
        rounds=GoalRoundSummary(recorded=3, completed=2),
    )
    goal([recurring], own=True, title="반복")
    with pytest.raises(InvalidValue):
        item(
            kind=AutonomousIntentKind.TASK,
            summary="업무",
            result_recorded=False,
            owner_confirmed=False,
            rounds=GoalRoundSummary(recorded=1, completed=1),
        )
    with pytest.raises(InvalidValue):
        GoalRoundSummary(recorded=1, completed=2)
    with pytest.raises(InvalidValue):
        GoalRoundSummary(recorded=-1, completed=0)


def test_owner_confirmation_is_a_record_not_a_state_of_the_goal():
    value = item(
        GoalItemState.IN_PROGRESS,
        kind=AutonomousIntentKind.TASK,
        summary="업무",
        result_recorded=True,
        owner_confirmed=True,
    )
    assert value.state is GoalItemState.IN_PROGRESS


def test_shape_is_validated():
    same = str(uuid4())
    with pytest.raises(InvalidValue):
        goal([item(case_id=same), item(case_id=same)], item_count=2)
    with pytest.raises(InvalidValue):
        item(case_id="not-a-uuid")
    with pytest.raises(InvalidValue):
        goal([item(), item()], item_count=1)
    with pytest.raises(InvalidValue):
        goal([item()], accepted_at=NOW, expires_at=NOW)
    with pytest.raises(InvalidValue):
        goal([item()], item_count=0)
    with pytest.raises(InvalidValue):
        item(updated_at=datetime(2026, 10, 10))
