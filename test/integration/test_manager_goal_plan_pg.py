# ruff: noqa: E501
"""목표의 계획 수정은 head CAS로 하나만 채택되고 취소된 단계는 실행되지 않는다 (PLAN71 R2, RT-01, REV-03/04).

## 무엇을 확인하나

- 첫 채택은 revision, 단계, 파생 업무 전체(자식 Case, wake, run)와 head를 함께 만든다.
- 취소는 단계의 generation을 올리고 Case를 취소한다. 건드리지 않은 단계는 그대로 이어진다.
- 같은 부모 revision에서 나온 두 수정 중 하나만 채택되고, 진 쪽은 지금 계획을 받는다.
- 채택 도중 실패하면 revision도, 취소도, 새 업무도 남지 않는다. 응답만 유실되면 같은 호출로 기존 결과를 읽는다.
- 취소된 단계의 run은 더 이상 현재가 아니어서 늦은 결과를 쓰지 못하고, 유지된 단계의 run은 계속된다.
- 응용 판단을 우회해도 데이터베이스가 같은 부모의 두 번째 수정과 어긋난 단계를 거절한다.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import psycopg.errors
import pytest
from psycopg.rows import dict_row
from src.application.run_context import RunContextResolver
from src.domain.entities.manager_derived_task import DerivedTaskRefusal, DerivedTaskRequest
from src.domain.entities.manager_plan_revision import PlanChange, PlanRefusal
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.domain.services.standing_acceptance import ACCEPT_ACTION_BY_FEATURE
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.manager_agent_operational_sources import (
    bind_operational_actor,
)
from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks
from src.infrastructure.persistence.manager_goal_plan import PostgresManagerGoalPlan
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration import test_manager_agent_followups_pg as followup_fixtures
from test.integration.test_autonomous_manager_intents_pg import propose
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_derived_task_pg import write_policy

pytestmark = pytest.mark.integration

MARGIN = ACCEPT_ACTION_BY_FEATURE["F05"]
GRANT = ACCEPT_ACTION_BY_FEATURE["F06"]
PLAN_TABLES = (
    "manager_goal_plan_heads",
    "manager_goal_plan_revisions",
    "manager_goal_plan_steps",
    "agent_manager_derived_tasks",
    "agent_manager_wakeups",
    "graph_runs",
)


def req(summary, feature="F05"):
    return DerivedTaskRequest(feature, summary, ("근거 확인",))


@pytest.fixture
def plan_side(wakeups, monkeypatch, request):
    """목표 아래의 실제 점검 업무와 그 run. 위임은 마진 업무만 허용한다."""

    def titled(value, **kwargs):
        return propose(value, **kwargs, title="매출 목표: 마진이 낮은 메뉴 정리")

    monkeypatch.setattr(followup_fixtures, "propose", titled)
    followup = request.getfixturevalue("followup_env")
    env = followup["env"]
    goal_id = env["admin"].execute("SELECT goal_id::text AS id FROM manager_goals").fetchone()["id"]
    derived = PostgresManagerDerivedTasks(
        followup["sources"],
        wakeups._runs,
        retention_policy_ref="retention:plan-test",
        retention_seconds=14 * 86400,
        salt_version="plan-v1",
        delegation=PostgresStandingDelegation(),
    )
    write_policy(env, "F05", allowed=(MARGIN,))
    return SimpleNamespace(
        env=env,
        followup=followup,
        ctx=followup["context"],
        sources=followup["sources"],
        derived=derived,
        plans=PostgresManagerGoalPlan(derived),
        goal_id=goal_id,
        store=next(iter(env["access"].authorized_store_ids)),
    )


def adopt(side, change, expected, key):
    return side.plans.adopt(side.ctx, change, expected_revision=expected, adoption_key=key)


def counts(side):
    admin = side.env["admin"]
    return {
        table: admin.execute(f"SELECT count(*) n FROM {table}").fetchone()["n"]
        for table in PLAN_TABLES
    } | {
        "derived_cases": admin.execute(
            "SELECT count(*) n FROM manager_cases WHERE source_type='manager_derived_task'"
        ).fetchone()["n"],
        "cancelled_cases": admin.execute(
            "SELECT count(*) n FROM manager_cases WHERE lifecycle='cancelled'"
        ).fetchone()["n"],
    }


def steps(side):
    return (
        side.env["admin"]
        .execute(
            "SELECT s.step_id::text AS step_id, s.state, s.generation, s.added_in_revision, "
            "s.cancelled_in_revision, s.child_case_id::text AS child_case_id, t.work_summary "
            "FROM manager_goal_plan_steps s JOIN agent_manager_derived_tasks t "
            "ON t.tenant_id=s.tenant_id AND t.task_id=s.task_id ORDER BY t.work_summary"
        )
        .fetchall()
    )


def step_of(side, summary):
    return next(row for row in steps(side) if row["work_summary"] == summary)


def head(side):
    row = side.env["admin"].execute("SELECT head_revision FROM manager_goal_plan_heads").fetchone()
    return None if row is None else row["head_revision"]


def case_lifecycle(side, case_id):
    return (
        side.env["admin"]
        .execute("SELECT lifecycle FROM manager_cases WHERE case_id=%s", (case_id,))
        .fetchone()["lifecycle"]
    )


# ── 채택 ───────────────────────────────────────────────────────────────────────────────


def test_the_first_adoption_creates_the_revision_the_steps_their_tasks_and_the_head_together(
    plan_side,
):
    side = plan_side
    before = counts(side)
    result = adopt(side, PlanChange(add=(req("A"), req("B"))), 0, "call-1")
    assert result.adopted and not result.replayed and result.plan.revision == 1
    assert {step.work_summary for step in result.plan.steps} == {"A", "B"}
    after = counts(side)
    assert after["manager_goal_plan_revisions"] == 1 and after["manager_goal_plan_steps"] == 2
    assert after["agent_manager_derived_tasks"] == 2 and after["derived_cases"] == 2
    assert after["graph_runs"] - before["graph_runs"] == 2 and head(side) == 1
    assert {row["generation"] for row in steps(side)} == {1}
    assert {row["state"] for row in steps(side)} == {"active"}
    assert side.plans.read(side.ctx).revision == 1


def test_a_second_adoption_cancels_one_step_adds_another_and_keeps_the_rest(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"), req("B"))), 0, "call-1")
    a, b = step_of(side, "A"), step_of(side, "B")
    result = adopt(side, PlanChange(cancel=(a["step_id"],), add=(req("C"),)), 1, "call-2")
    assert result.adopted and result.plan.revision == 2
    assert {step.work_summary for step in result.plan.steps} == {"B", "C"}
    cancelled = step_of(side, "A")
    assert (cancelled["state"], cancelled["generation"], cancelled["cancelled_in_revision"]) == (
        "cancelled",
        2,
        2,
    )
    assert case_lifecycle(side, a["child_case_id"]) == "cancelled"
    kept = step_of(side, "B")
    assert (kept["state"], kept["generation"], kept["step_id"]) == ("active", 1, b["step_id"])
    assert case_lifecycle(side, b["child_case_id"]) == "detected"
    assert head(side) == 2


def test_a_change_based_on_an_old_revision_is_refused_with_the_current_plan_and_writes_nothing(
    plan_side,
):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    before = counts(side)
    result = adopt(side, PlanChange(add=(req("C"),)), 0, "call-2")
    assert not result.adopted and result.refusal is PlanRefusal.STALE_PLAN
    assert result.plan.revision == 1 and [s.work_summary for s in result.plan.steps] == ["A"]
    assert counts(side) == before


def test_competing_adoptions_from_the_same_revision_leave_exactly_one_plan(plan_side):
    side = plan_side
    barrier = threading.Barrier(2)

    def attempt(label):
        barrier.wait()
        return adopt(side, PlanChange(add=(req(label), req(label + "2"))), 0, f"call-{label}")

    with ThreadPoolExecutor(2) as pool:
        results = [
            f.result(timeout=60) for f in [pool.submit(attempt, "X"), pool.submit(attempt, "Y")]
        ]
    winners = [r for r in results if r.adopted]
    losers = [r for r in results if not r.adopted]
    assert len(winners) == 1 and len(losers) == 1
    assert losers[0].refusal is PlanRefusal.STALE_PLAN
    counted = counts(side)
    assert counted["manager_goal_plan_revisions"] == 1 and counted["manager_goal_plan_steps"] == 2
    assert counted["agent_manager_derived_tasks"] == 2 and counted["derived_cases"] == 2
    assert {s.work_summary for s in losers[0].plan.steps} == {
        s.work_summary for s in winners[0].plan.steps
    }
    assert head(side) == 1


# ── 중도 실패와 응답 유실 ──────────────────────────────────────────────────────────────


def test_a_crash_after_part_of_the_adoption_leaves_no_revision_cancellation_or_task(
    plan_side, monkeypatch
):
    side = plan_side
    # 부모 run이 열 수 있는 업무는 3건이다. 첫 채택이 1건을 쓰고, 중도 실패한 수정이 2건을 더 쓰려 한다.
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    a = step_of(side, "A")
    before, steps_before = counts(side), steps(side)
    original = PostgresManagerGoalPlan._add
    seen = {"calls": 0}

    def crashing(self, *args, **kwargs):
        seen["calls"] += 1
        if seen["calls"] == 2:
            raise RuntimeError("the process died after the first new step was written")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(PostgresManagerGoalPlan, "_add", crashing)
    with pytest.raises(RuntimeError, match="process died"):
        adopt(side, PlanChange(cancel=(a["step_id"],), add=(req("C"), req("D"))), 1, "call-2")
    assert seen["calls"] == 2
    assert counts(side) == before and steps(side) == steps_before
    assert case_lifecycle(side, a["child_case_id"]) == "detected" and head(side) == 1
    monkeypatch.undo()
    again = adopt(side, PlanChange(cancel=(a["step_id"],), add=(req("C"), req("D"))), 1, "call-2")
    assert again.adopted and again.plan.revision == 2


def test_a_lost_response_is_answered_from_the_stored_adoption_by_the_same_call(plan_side):
    side = plan_side
    first = adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    before = counts(side)
    again = adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    assert again.adopted and again.replayed and again.plan == first.plan
    assert counts(side) == before


def test_the_same_call_with_another_change_is_a_conflict(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    before = counts(side)
    with pytest.raises(ManagerContractConflict):
        adopt(side, PlanChange(add=(req("OTHER"),)), 0, "call-1")
    assert counts(side) == before


# ── 거절은 아무것도 바꾸지 않는다 ─────────────────────────────────────────────────────


def test_an_undelegated_new_step_refuses_the_whole_change_including_the_cancellation(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    a = step_of(side, "A")
    before = counts(side)
    result = adopt(
        side, PlanChange(cancel=(a["step_id"],), add=(req("지원사업 확인", "F06"),)), 1, "call-2"
    )
    assert not result.adopted and result.opening_refusal is DerivedTaskRefusal.NOT_DELEGATED
    assert result.plan.revision == 1 and [s.work_summary for s in result.plan.steps] == ["A"]
    assert counts(side) == before and case_lifecycle(side, a["child_case_id"]) == "detected"


def test_a_step_whose_case_already_progressed_cannot_be_cancelled_and_the_change_is_undone(
    plan_side,
):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"), req("B"))), 0, "call-1")
    a, b = step_of(side, "A"), step_of(side, "B")
    admin = side.env["admin"]
    admin.execute("ALTER TABLE manager_cases DISABLE TRIGGER restrict_manager_case_update")
    try:
        admin.execute(
            "UPDATE manager_cases SET lifecycle='executing',version=version+1 WHERE case_id=%s",
            (a["child_case_id"],),
        )
    finally:
        admin.execute("ALTER TABLE manager_cases ENABLE TRIGGER restrict_manager_case_update")
    before = counts(side)
    result = adopt(side, PlanChange(cancel=(b["step_id"], a["step_id"])), 1, "call-2")
    assert not result.adopted and result.refusal is PlanRefusal.STEP_NOT_CANCELLABLE
    assert counts(side) == before and case_lifecycle(side, b["child_case_id"]) == "detected"
    assert head(side) == 1


def test_duplicate_meaning_unknown_step_and_empty_change_are_refused_by_the_rules(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    before = counts(side)
    assert (
        adopt(side, PlanChange(add=(req("A"),)), 1, "call-2").refusal is PlanRefusal.DUPLICATE_STEP
    )
    assert (
        adopt(side, PlanChange(cancel=(str(uuid4()),)), 1, "call-3").refusal
        is PlanRefusal.UNKNOWN_STEP
    )
    assert adopt(side, PlanChange(), 1, "call-4").refusal is PlanRefusal.NO_CHANGE
    assert counts(side) == before


# ── 취소된 단계는 실행되지 않고 유지된 단계는 계속된다 (REV-04) ────────────────────────────


def claim_children(side):
    """채택이 연 자식 run들을 큐가 하는 그대로 모두 claim하고 Case별 문맥으로 돌려준다."""
    env = side.env
    scope = side.followup["scope"]
    runs = PostgresRunQueue(env["app"], lease_seconds=900).claim_due("plan-worker", scope)
    resolver = RunContextResolver(
        run_store=PostgresRunStateStore(env["app"]), staged_admission=frozenset({"mgr01"})
    )
    contexts = {}
    for run in runs:
        env["admin"].execute(
            "UPDATE graph_runs SET status='running' WHERE run_id=%s", (run.run_id,)
        )
        context = resolver.resolve(
            run.run_id, scope, lease_owner=run.lease_owner, run_version=run.run_version
        )
        case_id = context.identity.authority_context.get("manager_case_id")
        if context.identity.authority_context.get("manager_wakeup_kind") == "derived_task":
            contexts[case_id] = context
    return contexts


def test_a_cancelled_steps_run_is_no_longer_current_while_a_kept_steps_run_continues(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"), req("B"))), 0, "call-1")
    a, b = step_of(side, "A"), step_of(side, "B")
    contexts = claim_children(side)
    assert set(contexts) == {a["child_case_id"], b["child_case_id"]}
    side.sources.assert_current(contexts[a["child_case_id"]])
    side.sources.assert_current(contexts[b["child_case_id"]])

    result = adopt(side, PlanChange(cancel=(a["step_id"],)), 1, "call-2")
    assert result.adopted and [s.work_summary for s in result.plan.steps] == ["B"]
    with pytest.raises(PermissionDenied):
        side.sources.assert_current(contexts[a["child_case_id"]])
    with pytest.raises(PermissionDenied):
        side.followup["tools"].record_result(
            contexts[a["child_case_id"]], a["child_case_id"], "취소 뒤에 도착한 결과", "late-result"
        )
    side.sources.assert_current(contexts[b["child_case_id"]])
    side.followup["tools"].record_result(
        contexts[b["child_case_id"]], b["child_case_id"], "유지된 단계의 결과", "kept-result"
    )


def test_a_late_judgement_is_usable_only_for_the_current_step_generation_and_digest(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"), req("B"))), 0, "call-1")
    plan = side.plans.read(side.ctx)
    a = next(s for s in plan.steps if s.work_summary == "A")
    b = next(s for s in plan.steps if s.work_summary == "B")
    adopt(side, PlanChange(cancel=(a.step_id,)), 1, "call-2")

    def usable(step, **changes):
        values = dict(step_id=step.step_id, generation=step.generation, digest=step.digest)
        return side.plans.step_current(side.ctx, **(values | changes))

    assert usable(b) is True
    assert usable(a) is False and usable(a, generation=2) is False
    assert usable(b, generation=2) is False and usable(b, digest="0" * 64) is False
    assert usable(b, step_id=str(uuid4())) is False


# ── 응용 판단을 우회해도 데이터베이스가 지킨다 ───────────────────────────────────────────


def insert_revision(execute, side, *, revision, parent, key):
    access = side.sources.resolve_access(side.ctx)
    run_id = side.ctx.identity.run_id
    execute(
        "INSERT INTO manager_goal_plan_revisions(tenant_id,goal_id,revision,parent_revision,"
        "store_id,adoption_key,change_digest,adopted_run_id,added,cancelled,acting_for_actor_id,"
        "created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,1,0,%s,now())",
        (
            access.tenant_id,
            side.plans.read(side.ctx).goal_id,
            revision,
            parent,
            str(side.ctx.identity.store_id),
            key,
            "d" * 32,
            run_id,
            access.actor_id,
        ),
    )


@pytest.mark.security
def test_the_database_refuses_a_second_revision_from_the_same_parent(plan_side):
    """CAS의 마지막 방어선이다. 트리거를 꺼도 같은 부모 revision의 두 번째 수정은 고유 제약이 막는다."""
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    before = counts(side)
    admin = side.env["admin"]
    admin.execute("SET session_replication_role = replica")
    try:
        with pytest.raises(psycopg.errors.UniqueViolation):
            insert_revision(admin.execute, side, revision=1, parent=0, key="forged-parent-0")
    finally:
        admin.execute("SET session_replication_role = DEFAULT")
    assert counts(side) == before and head(side) == 1


@pytest.mark.security
def test_the_database_refuses_a_revision_that_does_not_follow_the_current_head(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    before = counts(side)
    access = side.sources.resolve_access(side.ctx)
    with pytest.raises(psycopg.errors.CheckViolation, match="current head"):
        with side.env["app"]() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                bind_operational_actor(
                    cur, access, str(side.ctx.identity.store_id), side.sources._metadata
                )
                insert_revision(cur.execute, side, revision=3, parent=2, key="skips-ahead")
    assert counts(side) == before and head(side) == 1


@pytest.mark.security
def test_the_database_refuses_a_step_that_is_not_a_task_of_the_adopting_run(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    a = step_of(side, "A")
    admin_task = (
        side.env["admin"]
        .execute("SELECT task_id::text AS task_id FROM agent_manager_derived_tasks")
        .fetchone()["task_id"]
    )
    with pytest.raises(psycopg.errors.Error):
        with side.env["app"]() as conn, conn.transaction():
            access = side.env["access"]
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "INSERT INTO manager_goal_plan_steps(tenant_id,goal_id,step_id,task_id,"
                    "child_case_id,store_id,feature_id,digest,generation,state,added_in_revision) "
                    "VALUES (%s,%s,%s,%s,%s,%s,'F05',%s,1,'active',1)",
                    (
                        access.tenant_id,
                        side.goal_id,
                        str(uuid4()),
                        admin_task,
                        str(uuid4()),
                        side.store,
                        "f" * 64,
                    ),
                )
    assert a["state"] == "active" and counts(side)["manager_goal_plan_steps"] == 1


@pytest.mark.security
def test_plan_records_cannot_be_deleted_and_revisions_cannot_be_changed(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    admin = side.env["admin"]
    for statement in (
        "DELETE FROM manager_goal_plan_heads",
        "DELETE FROM manager_goal_plan_steps",
        "DELETE FROM manager_goal_plan_revisions",
        "UPDATE manager_goal_plan_revisions SET adoption_key='바꿈'",
        "UPDATE manager_goal_plan_steps SET digest='바꿈'",
        "UPDATE manager_goal_plan_heads SET head_revision=5",
    ):
        with pytest.raises(psycopg.errors.Error):
            admin.execute(statement)
    assert head(side) == 1 and counts(side)["manager_goal_plan_steps"] == 1


@pytest.mark.security
def test_a_step_cannot_be_marked_cancelled_while_its_case_is_still_open(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    a = step_of(side, "A")
    access = side.env["access"]
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with side.env["app"]() as conn, conn.transaction():
            GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "UPDATE manager_goal_plan_steps SET state='cancelled',generation=2,"
                    "cancelled_in_revision=1 WHERE step_id=%s",
                    (a["step_id"],),
                )
    assert step_of(side, "A")["state"] == "active"
