"""The service checks role and the repository's scope claims, and adds rounds only when wired."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.manager_goal_progress import ManagerGoalProgressService
from src.domain.entities.autonomous_manager_intents import AutonomousIntentKind
from src.domain.entities.manager_goal_criteria import MetricDirection, MetricRole, OutcomeVerdict
from src.domain.entities.manager_goal_progress import (
    GoalDerivedWork,
    GoalItemProgress,
    GoalItemState,
    GoalMetricView,
    GoalOutcomeProgress,
    GoalProgress,
    GoalProgressPage,
    GoalRoundSummary,
    GoalVerdictView,
)
from src.domain.errors import InvalidValue, PermissionDenied

NOW = datetime(2026, 10, 10, tzinfo=UTC)
STORE = str(uuid4())
IDENTITY = SimpleNamespace(tenant_id=str(uuid4()), actor_id=str(uuid4()), role="owner")


def recurring_item():
    return GoalItemProgress(
        case_id=str(uuid4()),
        state=GoalItemState.IN_PROGRESS,
        updated_at=NOW,
        kind=AutonomousIntentKind.RESPONSIBILITY,
        summary="매일 확인합니다",
        result_recorded=False,
        owner_confirmed=False,
    )


def one_goal(*items, store=STORE, own=True):
    return GoalProgress(
        goal_id=str(uuid4()),
        store_id=store,
        accepted_at=NOW - timedelta(hours=1),
        expires_at=NOW + timedelta(days=1),
        item_count=max(len(items), 1),
        title="마감 정리" if own else None,
        own=own,
        items=tuple(items),
    )


class Repository:
    def __init__(self, *goals):
        self.goals, self.calls = goals, []

    def page(self, identity, store_id, *, now, limit):
        self.calls.append((identity, store_id, now, limit))
        return GoalProgressPage(self.goals, NOW)


class Rounds:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def summaries(self, identity, store_id, case_ids):
        self.calls.append((identity, store_id, tuple(case_ids)))
        return self.answer(case_ids)


def service(repository, rounds=None):
    return ManagerGoalProgressService(repository, rounds=rounds, now=lambda: NOW)


def test_reads_the_requested_store_with_the_clock_and_page_limit():
    repository = Repository(one_goal(recurring_item()))
    page = service(repository).list(IDENTITY, store_id=STORE, limit=7)
    assert repository.calls == [(IDENTITY, STORE, NOW, 7)]
    assert len(page.goals) == 1


@pytest.mark.parametrize("role", ["staff", "customer", ""])
def test_a_role_without_operations_authority_never_reaches_the_repository(role):
    repository = Repository()
    with pytest.raises(PermissionDenied):
        service(repository).list(
            SimpleNamespace(**{**vars(IDENTITY), "role": role}), store_id=STORE
        )
    assert repository.calls == []


@pytest.mark.parametrize("store", ["", "not-a-uuid"])
def test_a_store_must_be_an_actual_uuid(store):
    with pytest.raises(InvalidValue):
        service(Repository()).list(IDENTITY, store_id=store)


@pytest.mark.parametrize("limit", [0, 51, True, "5"])
def test_page_limit_is_bounded(limit):
    with pytest.raises(InvalidValue):
        service(Repository()).list(IDENTITY, store_id=STORE, limit=limit)


def test_a_goal_from_another_store_is_refused_even_if_the_repository_returned_it():
    other = one_goal(recurring_item(), store=str(uuid4()))
    with pytest.raises(PermissionDenied):
        service(Repository(other)).list(IDENTITY, store_id=STORE)


def test_no_round_source_means_no_round_claim_at_all():
    page = service(Repository(one_goal(recurring_item()))).list(IDENTITY, store_id=STORE)
    assert page.goals[0].items[0].rounds is None


def test_a_wired_round_source_is_asked_only_for_recurring_items_of_own_goals():
    recurring = recurring_item()
    plain = GoalItemProgress(
        case_id=str(uuid4()),
        state=GoalItemState.DONE,
        updated_at=NOW,
        kind=AutonomousIntentKind.TASK,
        summary="업무",
        result_recorded=True,
        owner_confirmed=False,
    )
    others = GoalItemProgress(case_id=str(uuid4()), state=GoalItemState.DONE, updated_at=NOW)
    mine = one_goal(recurring, plain)
    theirs = one_goal(others, own=False)
    rounds = Rounds(lambda ids: {recurring.case_id: GoalRoundSummary(recorded=2, completed=1)})
    page = service(Repository(mine, theirs), rounds).list(IDENTITY, store_id=STORE)
    assert rounds.calls == [(IDENTITY, STORE, (recurring.case_id,))]
    assert page.goals[0].items[0].rounds == GoalRoundSummary(2, 1)
    assert page.goals[0].items[1].rounds is None
    assert page.goals[1].items[0].rounds is None


def test_adding_rounds_keeps_the_criteria_the_plan_and_the_derived_work_of_the_goal():
    recurring = recurring_item()
    outcome = GoalOutcomeProgress(
        criteria_version=1,
        statement="품절을 줄이고 싶어요",
        window_start=date(2026, 10, 1),
        window_end=date(2026, 10, 31),
        metrics=(
            GoalMetricView(
                "stockout_days",
                "품절 일수",
                MetricRole.PRIMARY,
                MetricDirection.DECREASE_FROM_BASELINE,
                Decimal("4"),
                "재고가 0이던 날의 수",
            ),
        ),
        latest=GoalVerdictView(OutcomeVerdict.NOT_OBSERVED, 1, NOW, unobserved=("stockout_days",)),
    )
    derived = (GoalDerivedWork(str(uuid4()), "F05", "마진 점검", GoalItemState.IN_PROGRESS, NOW),)
    mine = replace(one_goal(recurring), outcome=outcome, plan_revision=2, derived=derived)
    rounds = Rounds(lambda ids: {recurring.case_id: GoalRoundSummary(recorded=1, completed=1)})
    page = service(Repository(mine), rounds).list(IDENTITY, store_id=STORE)
    goal = page.goals[0]
    assert goal.items[0].rounds == GoalRoundSummary(1, 1)
    assert goal.outcome == outcome and goal.plan_revision == 2 and goal.derived == derived


def test_a_round_source_may_not_answer_for_a_case_it_was_not_asked_about():
    rounds = Rounds(lambda ids: {str(uuid4()): GoalRoundSummary(1, 1)})
    with pytest.raises(PermissionDenied):
        service(Repository(one_goal(recurring_item())), rounds).list(IDENTITY, store_id=STORE)


def test_the_round_source_is_not_called_when_there_is_nothing_recurring():
    rounds = Rounds(lambda ids: {})
    plain = GoalItemProgress(case_id=str(uuid4()), state=GoalItemState.DONE, updated_at=NOW)
    service(Repository(one_goal(plain, own=False)), rounds).list(IDENTITY, store_id=STORE)
    assert rounds.calls == []
