"""PLAN_70 7.10: round results of a goal's recurring responsibilities join the goal progress.

Real native acceptance (propose -> confirm), the adoption hook, real due claims and the real
round owner open the rounds. The round source answers per recurring item for the acceptor only;
an item that has no round yet is a connected, empty answer, never an invented zero and never the
'not connected' state.
"""

from datetime import UTC, datetime, timedelta
from time import monotonic, sleep

import pytest
from src.application.use_cases.manager_goal_progress import ManagerGoalProgressService
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_goal_progress import GoalRoundSummary
from src.domain.entities.manager_recurring_intent import (
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_goal_progress import PostgresManagerGoalProgress
from src.infrastructure.persistence.manager_goal_rounds import PostgresManagerGoalRounds
from src.infrastructure.persistence.manager_wakeup_claims import PostgresManagerWakeupClaims

from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_native_responsibilities_pg import rows
from test.integration.test_manager_native_rounds_pg import SALT, adapters

pytestmark = pytest.mark.integration

PAST_DAILY = "past"
FUTURE = "future"


def identity_of(access, store):
    return ProductIdentity(access.tenant_id, access.actor_id, access.role, store)


def schedule(start):
    now = datetime.now(UTC)
    return ManagerResponsibilitySchedule(
        now + start, now + timedelta(days=7), 86400, ResponsibilityRestartMode.LATEST_ONLY
    )


@pytest.fixture
def rounds_env(proposed_env):
    """One goal: a task, four recurring items due now, one recurring item that starts later."""
    repository, _, env, _, _ = proposed_env
    _, _, round_owner = adapters(proposed_env)  # also installs the acceptance adoption hook
    names = ("매일 공고 확인 가", "매일 공고 확인 나", "매일 공고 확인 다", "매일 공고 확인 라")
    items = [
        AutonomousIntentDeclaration(AutonomousIntentKind.TASK, "F06", "공고 서류를 확인합니다"),
        *(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.RESPONSIBILITY,
                "F06",
                name,
                schedule=schedule(timedelta(minutes=-5)),
            )
            for name in names
        ),
        AutonomousIntentDeclaration(
            AutonomousIntentKind.RESPONSIBILITY,
            "F06",
            "다음 주부터 확인",
            schedule=schedule(timedelta(hours=2)),
        ),
    ]
    proposal = propose(proposed_env, title="공고 점검 목표", items=tuple(items))
    receipt = repository.confirm(reviews(proposal), env["access"], idempotency_key="goal-rounds")
    store = env["conversation"].store_ids[0]
    cases = [outcome.case_id for outcome in receipt.outcomes]
    reader = PostgresManagerGoalProgress(env["app"])
    source = PostgresManagerGoalRounds(env["app"])
    return dict(
        env=env,
        store=store,
        owner=identity_of(env["access"], store),
        other=identity_of(env["other"], store),
        task=cases[0],
        due=cases[1:5],
        later=cases[5],
        source=source,
        service=ManagerGoalProgressService(reader, rounds=source),
        plain_service=ManagerGoalProgressService(reader),
        round_owner=round_owner,
    )


def open_all_due_rounds(value, expected):
    env = value["env"]
    claims = PostgresManagerWakeupClaims(env["app"], purpose="responsibility_round")
    opened, deadline = 0, monotonic() + 20
    while opened < expected and monotonic() < deadline:
        dues = claims.claim_due(
            env["access"].tenant_id, owner="goal-round", lease_seconds=60, limit=10, max_attempts=3
        )
        for due in dues:
            assert value["round_owner"].ensure_due(due, owner="goal-round", salt_version=SALT)
            opened += 1
        if opened < expected:
            sleep(0.2)
    assert opened == expected
    return opened


def children_of(value, origin_case_id):
    return rows(
        value["env"],
        "SELECT r.child_case_id::text AS child FROM agent_manager_native_rounds r "
        "JOIN agent_manager_native_responsibilities n ON n.tenant_id=r.tenant_id "
        "AND n.responsibility_id=r.responsibility_id WHERE n.origin_case_id=%s",
        origin_case_id,
    )


def set_case(value, case_id, lifecycle, attention="none"):
    admin = value["env"]["admin"]
    admin.execute("ALTER TABLE manager_cases DISABLE TRIGGER restrict_manager_case_update")
    try:
        admin.execute(
            "UPDATE manager_cases SET lifecycle=%s,user_attention=%s,version=version+1,"
            "updated_at=clock_timestamp(),"
            "resolved_at=CASE WHEN %s='resolved' THEN clock_timestamp() END WHERE case_id=%s",
            (lifecycle, attention, lifecycle, case_id),
        )
    finally:
        admin.execute("ALTER TABLE manager_cases ENABLE TRIGGER restrict_manager_case_update")


def own_items(value, who="owner", service="service"):
    page = value[service].list(value[who], store_id=value["store"])
    [goal] = page.goals
    return goal, {item.case_id: item for item in goal.items}


def test_without_the_round_source_every_item_stays_unconnected(rounds_env):
    _, items = own_items(rounds_env, service="plain_service")
    assert all(item.rounds is None for item in items.values())


def test_an_item_with_no_round_yet_is_a_connected_empty_answer_not_a_missing_one(rounds_env):
    _, items = own_items(rounds_env)
    assert items[rounds_env["later"]].rounds == GoalRoundSummary(0, 0)
    for origin in rounds_env["due"]:
        assert items[origin].rounds == GoalRoundSummary(0, 0), "accepted, but no round has opened"
    assert items[rounds_env["task"]].rounds is None, "only a recurring item can have rounds"


def test_opened_rounds_are_counted_per_item_and_a_resolved_round_counts_as_completed(rounds_env):
    open_all_due_rounds(rounds_env, 4)
    first, second, third, fourth = rounds_env["due"]
    [child] = children_of(rounds_env, first)
    set_case(rounds_env, child["child"], "resolved")
    [awaiting] = children_of(rounds_env, second)
    set_case(rounds_env, awaiting["child"], "needs_takeover", "decision")
    [stopped] = children_of(rounds_env, third)
    set_case(rounds_env, stopped["child"], "cancelled")
    _, items = own_items(rounds_env)
    assert items[first].rounds == GoalRoundSummary(recorded=1, completed=1)
    assert items[second].rounds == GoalRoundSummary(recorded=1, completed=0)
    assert items[third].rounds == GoalRoundSummary(recorded=1, completed=0)
    assert items[fourth].rounds == GoalRoundSummary(recorded=1, completed=0)
    assert items[rounds_env["later"]].rounds == GoalRoundSummary(0, 0)


def test_round_children_never_inflate_the_goal_items_or_its_counts(rounds_env):
    before, _ = own_items(rounds_env)
    open_all_due_rounds(rounds_env, 4)
    after, items = own_items(rounds_env)
    assert after.item_count == before.item_count == 6
    assert len(after.items) == 6 and set(items) == {item.case_id for item in before.items}
    assert sum(after.counts.values()) == 6, "rounds are a nested fact, not extra goal items"


def test_a_stopped_responsibility_keeps_the_rounds_it_already_made(rounds_env):
    open_all_due_rounds(rounds_env, 4)
    env = rounds_env["env"]
    env["admin"].execute("ALTER TABLE agent_manager_native_responsibilities DISABLE TRIGGER USER")
    env["admin"].execute(
        "UPDATE agent_manager_native_responsibilities SET state='stopped',version=version+1,"
        "stop_epoch=stop_epoch+1,stopped_at=now(),stopped_by=accepted_by,"
        "stop_idempotency_key='k' WHERE origin_case_id=%s",
        (rounds_env["due"][0],),
    )
    env["admin"].execute("ALTER TABLE agent_manager_native_responsibilities ENABLE TRIGGER USER")
    _, items = own_items(rounds_env)
    assert items[rounds_env["due"][0]].rounds == GoalRoundSummary(1, 0)


def test_another_manager_sees_the_goal_but_never_the_rounds_of_the_acceptors_items(rounds_env):
    open_all_due_rounds(rounds_env, 4)
    goal, items = own_items(rounds_env, who="other")
    assert goal.own is False
    assert all(item.rounds is None for item in items.values())


def test_the_source_answers_only_for_the_acceptors_own_recurring_cases(rounds_env):
    open_all_due_rounds(rounds_env, 4)
    source, store = rounds_env["source"], rounds_env["store"]
    asked = (rounds_env["due"][0], rounds_env["task"])
    answer = source.summaries(rounds_env["owner"], store, asked)
    assert set(answer) == {rounds_env["due"][0]}, "a task Case is not a recurring item"
    assert source.summaries(rounds_env["other"], store, asked) == {}, "not the acceptor's own"
    assert source.summaries(rounds_env["owner"], store, ()) == {}


def test_a_role_or_store_outside_the_scope_cannot_read_round_facts(rounds_env):
    source = rounds_env["source"]
    outsider = ProductIdentity(
        rounds_env["owner"].tenant_id, rounds_env["owner"].actor_id, "staff", rounds_env["store"]
    )
    with pytest.raises(PermissionDenied):
        source.summaries(outsider, rounds_env["store"], (rounds_env["due"][0],))
    other_store = "00000000-0000-4000-8000-00000000abcd"
    with pytest.raises(PermissionDenied):
        source.summaries(rounds_env["owner"], other_store, (rounds_env["due"][0],))
