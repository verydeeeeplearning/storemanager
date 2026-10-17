"""Goal progress over real native acceptance: facts about child work, never goal achievement."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from src.application.use_cases.manager_goal_progress import ManagerGoalProgressService
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.autonomous_manager_intents import (
    AutonomousIntentDeclaration,
    AutonomousIntentKind,
)
from src.domain.entities.manager_goal_progress import GoalItemState
from src.domain.entities.manager_recurring_intent import (
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.errors import PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_agent_attestations import (
    PostgresManagerAgentAttestations,
)
from src.infrastructure.persistence.manager_case_repository import PostgresManagerCaseRepository
from src.infrastructure.persistence.manager_goal_progress import PostgresManagerGoalProgress
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration import test_manager_agent_followups_pg as followup_fixtures
from test.integration.test_autonomous_manager_intents_pg import propose, reviews
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration
PRIVATE_TITLE = "private 목표 제목: 가족 대출 정리"
PRIVATE_SUMMARY = "private 업무 설명: 가족 관계 서류를 확인합니다"
PRIVATE_TASK_CONDITION = "private 완료 조건: 점주가 직접 확인"
SECRETS = (PRIVATE_TITLE, PRIVATE_SUMMARY, PRIVATE_TASK_CONDITION)


def identity_of(access, store):
    return ProductIdentity(access.tenant_id, access.actor_id, access.role, store)


@pytest.fixture
def goal_env(proposed_env):
    repository, _, env, _, cases = proposed_env
    now = datetime.now(UTC) + timedelta(hours=1)
    schedule = ManagerResponsibilitySchedule(
        now, now + timedelta(days=7), 86400, ResponsibilityRestartMode.LATEST_ONLY
    )
    proposal = propose(
        proposed_env,
        title=PRIVATE_TITLE,
        items=(
            AutonomousIntentDeclaration(
                AutonomousIntentKind.TASK,
                "F06",
                PRIVATE_SUMMARY,
                completion_conditions=(PRIVATE_TASK_CONDITION,),
            ),
            AutonomousIntentDeclaration(
                AutonomousIntentKind.RESPONSIBILITY,
                "F06",
                "매일 공고를 확인합니다",
                schedule=schedule,
            ),
            AutonomousIntentDeclaration(
                AutonomousIntentKind.CHECK, "F06", "신청 응답을 확인합니다", due_at=now
            ),
        ),
    )
    receipt = repository.confirm(reviews(proposal), env["access"], idempotency_key="goal-accept")
    store = env["conversation"].store_ids[0]
    reader = PostgresManagerGoalProgress(env["app"])
    return dict(
        env=env,
        reader=reader,
        service=ManagerGoalProgressService(reader),
        store=store,
        owner=identity_of(env["access"], store),
        other=identity_of(env["other"], store),
        goal_id=proposal.goal_id,
        cases={
            kind: outcome.case_id
            for kind, outcome in zip(
                ("task", "responsibility", "check"), receipt.outcomes, strict=True
            )
        },
        cases_repo=cases,
    )


def read(value, who="owner", **changes):
    args = dict(now=datetime.now(UTC), limit=20) | changes
    return value["reader"].page(value[who], value["store"], **args)


def set_case(value, kind, lifecycle, attention="none"):
    """Reach a terminal Case state directly. Transition rules belong to the Case tests."""
    admin = value["env"]["admin"]
    admin.execute("ALTER TABLE manager_cases DISABLE TRIGGER restrict_manager_case_update")
    try:
        admin.execute(
            "UPDATE manager_cases SET lifecycle=%s,user_attention=%s,version=version+1,"
            "updated_at=clock_timestamp(),"
            "resolved_at=CASE WHEN %s='resolved' THEN clock_timestamp() END WHERE case_id=%s",
            (lifecycle, attention, lifecycle, value["cases"][kind]),
        )
    finally:
        admin.execute("ALTER TABLE manager_cases ENABLE TRIGGER restrict_manager_case_update")


def only_goal(page):
    assert len(page.goals) == 1
    return page.goals[0]


def test_acceptor_sees_real_child_work_grouped_under_the_goal_with_nothing_invented(goal_env):
    goal = only_goal(read(goal_env))
    stored = (
        goal_env["env"]["admin"]
        .execute("SELECT title,item_count FROM manager_goals WHERE goal_id=%s", (goal.goal_id,))
        .fetchone()
    )
    assert goal.goal_id == goal_env["goal_id"] and goal.own is True
    assert goal.title == stored["title"] and "가족 대출" in goal.title
    assert goal.item_count == stored["item_count"] == 3
    by_case = {item.case_id: item for item in goal.items}
    assert set(by_case) == set(goal_env["cases"].values())
    assert {item.kind for item in goal.items} == {
        AutonomousIntentKind.TASK,
        AutonomousIntentKind.RESPONSIBILITY,
        AutonomousIntentKind.CHECK,
    }
    task = by_case[goal_env["cases"]["task"]]
    assert task.summary and "가족 관계 서류" in task.summary
    assert all(item.state is GoalItemState.IN_PROGRESS for item in goal.items)
    assert all(item.result_recorded is False for item in goal.items)
    assert all(item.owner_confirmed is False for item in goal.items)
    # No recurring-round source exists on the native path, so no round fact is invented.
    assert all(item.rounds is None for item in goal.items)
    assert goal.counts[GoalItemState.DONE] == 0 and len(goal.open_items) == 3


def test_real_case_states_become_fact_counts_and_the_goal_row_never_changes(goal_env):
    admin = goal_env["env"]["admin"]
    before = admin.execute("SELECT * FROM manager_goals").fetchall()
    set_case(goal_env, "task", "resolved")
    set_case(goal_env, "responsibility", "needs_takeover", "decision")
    set_case(goal_env, "check", "cancelled")
    goal = only_goal(read(goal_env))
    assert goal.counts == {
        GoalItemState.DONE: 1,
        GoalItemState.IN_PROGRESS: 0,
        GoalItemState.AWAITING_DECISION: 1,
        GoalItemState.STOPPED: 1,
        GoalItemState.FAILED: 0,
    }
    assert [item.case_id for item in goal.open_items] == [goal_env["cases"]["responsibility"]]
    set_case(goal_env, "responsibility", "resolved")
    set_case(goal_env, "check", "failed")
    done = only_goal(read(goal_env))
    assert done.counts[GoalItemState.DONE] == 2 and done.counts[GoalItemState.FAILED] == 1
    # The stored goal has no completion contract, and finishing children does not add one.
    assert admin.execute("SELECT * FROM manager_goals").fetchall() == before
    columns = {
        row["column_name"]
        for row in admin.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='manager_goals'"
        ).fetchall()
    }
    assert not {
        name for name in columns if "complet" in name or "achiev" in name or "status" in name
    }


def test_another_manager_sees_only_general_metadata_and_no_private_review(goal_env):
    set_case(goal_env, "task", "resolved")
    page = read(goal_env, "other")
    goal = only_goal(page)
    assert goal.own is False and goal.title is None
    assert goal.item_count == 3 and len(goal.items) == 3
    assert goal.counts[GoalItemState.DONE] == 1
    for item in goal.items:
        assert (item.kind, item.summary, item.result_recorded, item.owner_confirmed) == (
            None,
            None,
            None,
            None,
        )
        assert item.rounds is None
    rendered = repr(page)
    assert all(secret not in rendered for secret in SECRETS)
    assert goal_env["env"]["access"].actor_id not in rendered


@pytest.mark.security
def test_acceptor_loses_private_review_when_a_membership_or_role_no_longer_applies(goal_env):
    env = goal_env["env"]
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s",
        (env["access"].actor_id,),
    )
    with pytest.raises(PermissionDenied):
        read(goal_env)
    # The other current manager still sees only the general facts.
    assert only_goal(read(goal_env, "other")).title is None


@pytest.mark.security
def test_a_non_operations_role_is_refused(goal_env):
    env = goal_env["env"]
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='staff' WHERE user_id=%s", (env["other"].actor_id,)
    )
    with pytest.raises(PermissionDenied):
        read(goal_env, "other")


@pytest.mark.security
def test_store_manager_of_another_store_cannot_read_this_stores_goals(goal_env):
    env = goal_env["env"]
    other_store = str(uuid4())
    tenant = env["access"].tenant_id
    env["admin"].execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'2호점')", (other_store, tenant)
    )
    env["admin"].execute(
        "UPDATE tenant_memberships SET role='store_manager',store_id=%s "
        "WHERE tenant_id=%s AND user_id=%s",
        (other_store, tenant, env["other"].actor_id),
    )
    identity = ProductIdentity(tenant, env["other"].actor_id, "store_manager", other_store)
    with pytest.raises(PermissionDenied):
        goal_env["reader"].page(identity, goal_env["store"], now=datetime.now(UTC), limit=20)
    # Reading its own store is allowed and shows none of this store's goals.
    assert (
        goal_env["reader"].page(identity, other_store, now=datetime.now(UTC), limit=20).goals == ()
    )


@pytest.mark.security
def test_another_tenants_identity_is_refused(goal_env, seed_tenants):
    identity = ProductIdentity(
        seed_tenants["tenant_b"], str(uuid4()), "owner", seed_tenants["store_b"]
    )
    with pytest.raises(PermissionDenied):
        goal_env["reader"].page(identity, goal_env["store"], now=datetime.now(UTC), limit=20)


@pytest.mark.security
def test_privileged_connection_cannot_read_goal_progress(goal_env, admin_conn_factory):
    reader = PostgresManagerGoalProgress(admin_conn_factory)
    with pytest.raises(PermissionDenied, match="app database role"):
        reader.page(goal_env["owner"], goal_env["store"], now=datetime.now(UTC), limit=20)


@pytest.mark.security
def test_retention_expiry_removes_the_goal_and_its_private_review(goal_env):
    admin = goal_env["env"]["admin"]
    admin.execute("ALTER TABLE manager_goals DISABLE TRIGGER accepted_manager_goal_immutable")
    try:
        admin.execute(
            "UPDATE manager_goals SET accepted_at=now()-interval '2 hours',"
            "expires_at=now()-interval '1 second'"
        )
    finally:
        admin.execute("ALTER TABLE manager_goals ENABLE TRIGGER accepted_manager_goal_immutable")
    assert read(goal_env).goals == () and read(goal_env, "other").goals == ()


def test_expired_acceptance_snapshot_hides_item_review_but_not_the_visible_state(goal_env):
    admin = goal_env["env"]["admin"]
    stamp = "to_jsonb(to_char(({0}) AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS.US\"+00:00\"'))"
    admin.execute("ALTER TABLE agent_accepted_intent_snapshots DISABLE TRIGGER USER")
    try:
        admin.execute(
            "UPDATE agent_accepted_intent_snapshots SET "
            "accepted_at=now()-interval '3 days',expires_at=now()-interval '1 second',"
            "payload=jsonb_set(jsonb_set(payload,'{accepted_at}',"
            + stamp.format("now()-interval '3 days'")
            + "),'{expires_at}',"
            + stamp.format("now()-interval '1 second'")
            + ") WHERE case_id=%s",
            (goal_env["cases"]["task"],),
        )
    finally:
        admin.execute("ALTER TABLE agent_accepted_intent_snapshots ENABLE TRIGGER USER")
    goal = only_goal(read(goal_env))
    task = next(item for item in goal.items if item.case_id == goal_env["cases"]["task"])
    assert task.summary is None and task.kind is None and task.result_recorded is None
    assert task.state is GoalItemState.IN_PROGRESS
    others = [item for item in goal.items if item.case_id != task.case_id]
    assert all(item.summary for item in others)


def test_a_case_that_merely_claims_the_goal_ref_is_not_counted(goal_env):
    env = goal_env["env"]
    tenant = env["access"].tenant_id
    change = make_case_change(tenant, goal_env["store"], source_ref="forged:1")
    forged = replace(
        change,
        case=replace(
            change.case,
            goal_ref=f"manager-goal:{goal_env['goal_id']}",
            lifecycle=CaseLifecycle.RESOLVED,
            resolved_at=change.case.opened_at,
        ),
    )
    PostgresManagerCaseRepository(env["app"]).create(
        forged, GucTenantScope(tenant), store_id=goal_env["store"]
    )
    goal = only_goal(read(goal_env))
    assert len(goal.items) == 3 and goal.counts[GoalItemState.DONE] == 0


def test_goals_are_scoped_to_the_requested_store_and_newest_first(goal_env):
    assert [g.store_id for g in read(goal_env).goals] == [goal_env["store"]]
    assert read(goal_env, limit=1).goals[0].goal_id == goal_env["goal_id"]


@pytest.fixture
def goal_followup_env(monkeypatch, request):
    """The real check -> claimed run -> recorded result path, but under a titled goal."""

    def titled(value, **kwargs):
        return propose(value, **kwargs, title=PRIVATE_TITLE)

    monkeypatch.setattr(followup_fixtures, "propose", titled)
    return request.getfixturevalue("followup_env")


def test_a_real_recorded_result_and_owner_confirmation_show_only_to_the_acceptor(
    goal_followup_env,
):
    from src.infrastructure.persistence.manager_agent_operational_output import (
        PostgresManagerAgentOperationalOutput,
    )

    value = goal_followup_env
    env = value["env"]
    store = next(iter(env["access"].authorized_store_ids))
    reader = PostgresManagerGoalProgress(env["app"])
    owner = identity_of(env["access"], store)
    other = identity_of(env["other"], store)

    def goal_of(who):
        return only_goal(reader.page(who, store, now=datetime.now(UTC), limit=20))

    before = goal_of(owner).items[0]
    assert before.result_recorded is False and before.owner_confirmed is False
    PostgresManagerAgentOperationalOutput(env["app"], sources=value["sources"]).publish_final(
        value["context"], "지원사업 확인 결과입니다.", "goal-progress-result"
    )
    recorded = goal_of(owner).items[0]
    assert recorded.result_recorded is True
    assert goal_of(other).items[0].result_recorded is None
    # A recorded result is not a completion fact; the Case is still not resolved.
    assert recorded.state is not GoalItemState.DONE
    attestations = PostgresManagerAgentAttestations(env["app"])
    view = attestations.review(owner, store_id=store, case_id=value["case_id"])
    attestations.confirm(
        owner,
        store_id=store,
        case_id=value["case_id"],
        accepted_snapshot_id=view.accepted_snapshot_id,
        contract_hash=view.contract_hash,
        expected_case_version=view.case_version,
        confirmed=True,
        idempotency_key="goal-progress-confirm",
    )
    confirmed = goal_of(owner).items[0]
    assert confirmed.owner_confirmed is True
    assert confirmed.state is not GoalItemState.DONE
    assert goal_of(other).items[0].owner_confirmed is None
