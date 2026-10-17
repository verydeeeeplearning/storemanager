# ruff: noqa: E501
"""목표 계획의 DB 방어선을 응용 계층 없이 하나씩 확인한다 (PLAN71 R2, RT-01, REV-03/04).

변이 점검에서 살아남은 SQL 규칙마다 시험을 둔다. 먼저 정상 채택으로 계획을 만든 뒤, 응용 어댑터를 거치지
않고 점주 세션으로 표에 직접 쓴다. 한 번에 한 조건만 깨고, 그 조건이 아닌 다른 이유로 거절되지 않도록
정상 입력 하나를 대조군으로 둔다.

## 무엇을 확인하나

- 수정은 목표를 받아들인 점주의 지금 유효한 운영 run, 그 run의 wake와 Case에서만 채택된다.
- head는 채택된 revision으로만 한 칸 오르고, 새 head는 0에서 시작한다.
- 새 단계는 방금 채택한 revision이 연 파생 업무이고, 바뀌는 것은 취소뿐이다.
- 커밋 시점에 추가 수, 취소 수, 활성 단계 상한이 한 계획으로 일치한다.
- 같은 의미의 활성 단계, 같은 채택 키, 건너뛴 부모 revision은 고유 제약과 CHECK가 막는다.

## 중복으로 확인한 규칙

- 같은 부모 revision의 두 번째 수정은 `PRIMARY KEY(revision)`과 `CHECK(parent=revision-1)`이 이미 막는다.
- head가 한 칸만 오른다는 조건은 '그 revision의 부모가 이전 head'라는 조건과 같은 뜻이다.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from uuid import uuid4

import psycopg.errors
import pytest
from psycopg.rows import dict_row
from src.domain.entities.manager_plan_revision import PlanChange, PlanRefusal
from src.infrastructure.persistence import manager_goal_plan as plan_module
from src.infrastructure.persistence.manager_agent_operational_sources import (
    bind_operational_actor,
)
from src.infrastructure.persistence.manager_goal_plan import PostgresManagerGoalPlan
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration import test_manager_goal_plan_pg as plan_fixtures
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import (
    PostgresManagerAgentCaseWakeups,
    PostgresManagerWakeupClaims,
    claimed_context,
)
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_goal_plan_pg import (
    adopt,
    counts,
    head,
    insert_revision,
    req,
    step_of,
    steps,
)
from test.integration.test_manager_goal_plan_pg import plan_side as plan_side

pytestmark = [pytest.mark.integration, pytest.mark.security]

REVISION_GUARD = "requires its current owner session"
GOAL_GUARD = "belongs to an active goal its acceptor owns"
RUN_GUARD = "needs the live operational run of a Case of this goal"
BUNDLE_GUARD = "commits with its head"
STEP_GUARD = "derived task opened by its adopting revision"
CANCEL_GUARD = "only changes by being cancelled with its Case"


@pytest.fixture
def two_case_plan_side(monkeypatch, request):
    """같은 목표로 함께 접수한 두 CHECK를 각각 실제 큐에서 깨운다."""
    original = plan_fixtures.propose

    def two_checks(value, **kwargs):
        [item] = kwargs["items"]
        kwargs["items"] = (item, replace(item, work_summary="같은 목표의 다른 점검"))
        return original(value, **kwargs)

    monkeypatch.setattr(plan_fixtures, "propose", two_checks)
    side = request.getfixturevalue("plan_side")
    peer = (
        side.env["admin"]
        .execute(
            "SELECT snapshot_id::text FROM agent_accepted_intent_snapshots WHERE case_id<>%s",
            (side.followup["case_id"],),
        )
        .fetchone()
    )
    with owner_cursor(side) as cur:
        side.followup["tools"].activate_accepted_check_in_transaction(
            cur, snapshot_id=peer["snapshot_id"], access=side.env["access"]
        )
    [claim] = PostgresManagerWakeupClaims(
        side.env["app"], purpose=plan_fixtures.followup_fixtures.CASE_AGENT_FOLLOWUP
    ).claim_due(
        side.env["access"].tenant_id,
        owner="peer-worker",
        lease_seconds=120,
        limit=1,
        max_attempts=3,
    )
    allocated = PostgresManagerAgentCaseWakeups(
        side.sources, side.followup["repository"]._wakeups._runs
    ).ensure_due(claim, owner="peer-worker", salt_version="manager-routing-v1")
    side.peer_ctx = claimed_context(side.env, allocated.run_id, side.followup["scope"])
    assert side.peer_ctx.identity.run_id != side.ctx.identity.run_id
    assert side.peer_ctx.identity.authority_context["manager_case_id"] != side.followup["case_id"]
    return side


@contextmanager
def owner_cursor(side):
    """응용 어댑터를 거치지 않고 점주 세션으로 쓰는 커서. 닫히면 커밋하고, 지연 검사도 그때 일어난다."""
    access = side.sources.resolve_access(side.ctx)
    with side.env["app"]() as conn, conn.transaction():
        GucTenantScope(access.tenant_id, access.actor_id, access.role).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            bind_operational_actor(
                cur, access, str(side.ctx.identity.store_id), side.sources._metadata
            )
            yield cur


@contextmanager
def without_triggers(side):
    """검사 대상이 아닌 규칙(trigger, 외래 키)을 끄고 표를 직접 고치는 관리자 세션."""
    admin = side.env["admin"]
    admin.execute("SET session_replication_role = replica")
    try:
        yield admin
    finally:
        admin.execute("SET session_replication_role = DEFAULT")


def tamper(side, sql, *params):
    with without_triggers(side) as admin:
        admin.execute(sql, params)


def forge_revision(  # noqa: PLR0913
    cur, side, *, revision=2, parent=1, key="forged-revision", added=1, cancelled=0, acting=None
):
    access = side.sources.resolve_access(side.ctx)
    cur.execute(
        "INSERT INTO manager_goal_plan_revisions(tenant_id,goal_id,revision,parent_revision,"
        "store_id,adoption_key,change_digest,adopted_run_id,added,cancelled,acting_for_actor_id,"
        "created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now())",
        (
            access.tenant_id,
            side.goal_id,
            revision,
            parent,
            side.store,
            key,
            "d" * 32,
            side.ctx.identity.run_id,
            added,
            cancelled,
            acting or access.actor_id,
        ),
    )


def adopted_one(side):
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    assert head(side) == 1


def case_of(side):
    return side.ctx.identity.authority_context["manager_case_id"]


def run_id_of(side):
    return side.ctx.identity.run_id


# ── 수정을 채택할 수 있는 자리 ─────────────────────────────────────────────────────────


def test_a_well_formed_revision_passes_the_revision_guard_and_only_the_bundle_check_remains(
    plan_side,
):
    adopted_one(plan_side)
    with pytest.raises(psycopg.errors.CheckViolation, match=BUNDLE_GUARD):
        with owner_cursor(plan_side) as cur:
            forge_revision(cur, plan_side)
    assert head(plan_side) == 1 and counts(plan_side)["manager_goal_plan_revisions"] == 1


def break_goal_expired(side):
    tamper(
        side,
        "UPDATE manager_goals SET accepted_at=now()-interval '2 hours',"
        "expires_at=now()-interval '1 second' WHERE goal_id=%s",
        side.goal_id,
    )


def break_goal_other_acceptor(side):
    tamper(
        side,
        "UPDATE manager_goals SET accepted_by=%s WHERE goal_id=%s",
        side.env["other"].actor_id,
        side.goal_id,
    )


def break_run_finished(side):
    tamper(side, "UPDATE graph_runs SET status='completed' WHERE run_id=%s", run_id_of(side))


def break_lease_expired(side):
    tamper(
        side,
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 minute' WHERE run_id=%s",
        run_id_of(side),
    )


def break_stop_requested(side):
    tamper(
        side,
        "UPDATE graph_runs SET stop_requested_at=now(),stop_reason='owner_stop',"
        "stop_requested_by='owner',stop_requested_run_version=0 WHERE run_id=%s",
        run_id_of(side),
    )


def break_identity(path, value):
    def apply(side):
        tamper(
            side,
            "UPDATE graph_runs SET runtime_identity=jsonb_set(runtime_identity,%s::text[],%s::jsonb) "
            "WHERE run_id=%s",
            path,
            value,
            run_id_of(side),
        )

    return apply


def break_wake_kind(side):
    tamper(
        side,
        "UPDATE agent_manager_wakeups SET kind='derived_task',"
        "occurrence_key=COALESCE(occurrence_key,'tamper:1') WHERE run_id=%s",
        run_id_of(side),
    )


def break_wake_expired(side):
    tamper(
        side,
        "UPDATE agent_manager_wakeups SET expires_at=prepared_at+interval '1 millisecond' "
        "WHERE run_id=%s",
        run_id_of(side),
    )


def break_case(column_sql):
    def apply(side):
        tamper(side, f"UPDATE manager_cases SET {column_sql} WHERE case_id=%s", case_of(side))

    return apply


BREAKS = {
    "목표가 만료됨": (break_goal_expired, GOAL_GUARD),
    "목표를 받아들인 점주가 아님": (break_goal_other_acceptor, GOAL_GUARD),
    "run이 끝남": (break_run_finished, RUN_GUARD),
    "run 임대가 끝남": (break_lease_expired, RUN_GUARD),
    "run 정지 요청": (break_stop_requested, RUN_GUARD),
    "run이 운영 단계가 아님": (
        break_identity("{authority_context,manager_stage}", '"owner"'),
        RUN_GUARD,
    ),
    "run이 다른 Case를 묶음": (
        break_identity("{authority_context,manager_case_id}", f'"{uuid4()}"'),
        RUN_GUARD,
    ),
    "run이 다른 점주를 위해 일함": (
        break_identity("{authority_context,acting_for_actor_id}", f'"{uuid4()}"'),
        RUN_GUARD,
    ),
    "wake 종류가 운영용이 아님": (break_wake_kind, RUN_GUARD),
    "wake가 만료됨": (break_wake_expired, RUN_GUARD),
    "Case가 다른 목표 소속": (
        break_case("goal_ref='manager-goal:'||gen_random_uuid()::text"),
        RUN_GUARD,
    ),
    "Case 소유 주체가 에이전트가 아님": (break_case("owner_kind='owner'"), RUN_GUARD),
    "Case가 이미 끝남": (break_case("lifecycle='failed'"), RUN_GUARD),
}


@pytest.mark.parametrize("broken", list(BREAKS))
def test_a_revision_is_refused_when_one_of_its_required_conditions_is_broken(plan_side, broken):
    adopted_one(plan_side)
    apply, message = BREAKS[broken]
    apply(plan_side)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=message):
        with owner_cursor(plan_side) as cur:
            forge_revision(cur, plan_side)
    assert head(plan_side) == 1 and counts(plan_side)["manager_goal_plan_revisions"] == 1


def test_a_revision_written_for_another_actor_is_refused_by_the_session_check(plan_side):
    adopted_one(plan_side)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=REVISION_GUARD):
        with owner_cursor(plan_side) as cur:
            forge_revision(cur, plan_side, acting=plan_side.env["other"].actor_id)
    assert counts(plan_side)["manager_goal_plan_revisions"] == 1


# ── head ───────────────────────────────────────────────────────────────────────────────


def test_the_plan_head_moves_only_to_a_revision_that_was_adopted(plan_side):
    adopted_one(plan_side)
    with pytest.raises(psycopg.errors.CheckViolation, match="adopted revision"):
        with owner_cursor(plan_side) as cur:
            cur.execute(
                "UPDATE manager_goal_plan_heads SET head_revision=2 WHERE goal_id=%s",
                (plan_side.goal_id,),
            )
    assert head(plan_side) == 1


def test_a_new_plan_head_starts_at_revision_zero(plan_side):
    side = plan_side
    with without_triggers(side) as admin:
        admin.execute(
            "INSERT INTO manager_goals SELECT tenant_id,gen_random_uuid(),store_id,accepted_by,"
            "'두 번째 목표',command_receipt_id,producer_run_id,item_count,accepted_at,expires_at "
            "FROM manager_goals"
        )
        other_goal = admin.execute(
            "SELECT goal_id::text AS id FROM manager_goals WHERE goal_id<>%s", (side.goal_id,)
        ).fetchone()["id"]
    access = side.sources.resolve_access(side.ctx)

    def insert_head(cur, revision):
        cur.execute(
            "INSERT INTO manager_goal_plan_heads(tenant_id,goal_id,store_id,head_revision,"
            "updated_at) VALUES (%s,%s,%s,%s,now())",
            (access.tenant_id, other_goal, side.store, revision),
        )

    with pytest.raises(psycopg.errors.CheckViolation, match="starts at revision 0"):
        with owner_cursor(side) as cur:
            insert_head(cur, 3)
    assert (
        side.env["admin"]
        .execute("SELECT count(*) n FROM manager_goal_plan_heads WHERE goal_id=%s", (other_goal,))
        .fetchone()["n"]
        == 0
    )
    with owner_cursor(side) as cur:
        insert_head(cur, 0)
    assert (
        side.env["admin"]
        .execute(
            "SELECT head_revision FROM manager_goal_plan_heads WHERE goal_id=%s", (other_goal,)
        )
        .fetchone()["head_revision"]
        == 0
    )


# ── 단계 ───────────────────────────────────────────────────────────────────────────────


def orphan_step(side):
    """채택으로 생긴 단계 행만 지운다(파생 업무와 revision은 남는다). 지운 행을 돌려준다."""
    [step] = side.env["admin"].execute("SELECT * FROM manager_goal_plan_steps").fetchall()
    tamper(side, "DELETE FROM manager_goal_plan_steps WHERE step_id=%s", step["step_id"])
    return step


def reinsert(cur, step, **changes):
    cur.execute(
        "INSERT INTO manager_goal_plan_steps(tenant_id,goal_id,step_id,task_id,child_case_id,"
        "store_id,feature_id,digest,generation,state,added_in_revision,cancelled_in_revision) "
        "VALUES (%(tenant_id)s,%(goal_id)s,%(step_id)s,%(task_id)s,%(child_case_id)s,%(store_id)s,"
        "%(feature_id)s,%(digest)s,%(generation)s,%(state)s,%(added_in_revision)s,"
        "%(cancelled_in_revision)s)",
        step | changes,
    )


def test_a_step_is_accepted_again_only_as_the_first_generation_of_its_own_task(plan_side):
    adopted_one(plan_side)
    step = orphan_step(plan_side)
    with owner_cursor(plan_side) as cur:
        reinsert(cur, step)
    assert [row["state"] for row in steps(plan_side)] == ["active"]


def test_a_new_step_must_start_at_generation_one(plan_side):
    adopted_one(plan_side)
    step = orphan_step(plan_side)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=STEP_GUARD):
        with owner_cursor(plan_side) as cur:
            reinsert(cur, step, generation=2)
    assert steps(plan_side) == []


def test_a_new_step_must_be_a_task_of_the_run_that_adopted_the_revision(plan_side):
    adopted_one(plan_side)
    step = orphan_step(plan_side)
    tamper(
        plan_side,
        "UPDATE agent_manager_derived_tasks SET parent_run_id=gen_random_uuid() WHERE task_id=%s",
        step["task_id"],
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=STEP_GUARD):
        with owner_cursor(plan_side) as cur:
            reinsert(cur, step)
    assert steps(plan_side) == []


@pytest.fixture
def two_steps_one_cancelled(plan_side):
    """A와 B를 연 뒤 A를 취소한 계획. B의 Case도 취소해 두어 B의 취소를 직접 시도할 수 있다."""
    side = plan_side
    adopt(side, PlanChange(add=(req("A"), req("B"))), 0, "call-1")
    a, b = step_of(side, "A"), step_of(side, "B")
    adopt(side, PlanChange(cancel=(a["step_id"],)), 1, "call-2")
    tamper(
        side, "UPDATE manager_cases SET lifecycle='cancelled' WHERE case_id=%s", b["child_case_id"]
    )
    return side, a, b


def cancel_directly(cur, step_id, *, generation, digest=None, revision=2):
    cur.execute(
        "UPDATE manager_goal_plan_steps SET state='cancelled',generation=%s,cancelled_in_revision=%s,"
        "digest=COALESCE(%s,digest) WHERE step_id=%s",
        (generation, revision, digest, step_id),
    )


def test_a_cancellation_that_raises_the_generation_by_one_and_keeps_the_meaning_is_accepted(
    two_steps_one_cancelled,
):
    side, _a, b = two_steps_one_cancelled
    with owner_cursor(side) as cur:
        cancel_directly(cur, b["step_id"], generation=2)
    assert step_of(side, "B")["state"] == "cancelled" and step_of(side, "B")["generation"] == 2


def test_a_cancellation_must_raise_the_generation_by_exactly_one(two_steps_one_cancelled):
    side, _a, b = two_steps_one_cancelled
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=CANCEL_GUARD):
        with owner_cursor(side) as cur:
            cancel_directly(cur, b["step_id"], generation=4)
    assert step_of(side, "B")["state"] == "active"


def test_a_cancellation_cannot_change_what_the_step_means(two_steps_one_cancelled):
    side, _a, b = two_steps_one_cancelled
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=CANCEL_GUARD):
        with owner_cursor(side) as cur:
            cancel_directly(cur, b["step_id"], generation=2, digest="e" * 64)
    assert step_of(side, "B")["state"] == "active"


def test_an_already_cancelled_step_cannot_be_changed_again(two_steps_one_cancelled):
    side, a, _b = two_steps_one_cancelled
    before = step_of(side, "A")
    assert before["state"] == "cancelled" and before["generation"] == 2
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=CANCEL_GUARD):
        with owner_cursor(side) as cur:
            cur.execute(
                "UPDATE manager_goal_plan_steps SET generation=generation+1 WHERE step_id=%s",
                (a["step_id"],),
            )
    assert step_of(side, "A")["generation"] == 2


# ── 커밋 시점의 일치 ───────────────────────────────────────────────────────────────────


def test_a_revision_that_claims_a_cancellation_nothing_made_is_not_committed(plan_side):
    adopted_one(plan_side)
    with pytest.raises(psycopg.errors.CheckViolation, match=BUNDLE_GUARD):
        with owner_cursor(plan_side) as cur:
            forge_revision(cur, plan_side, added=0, cancelled=1, key="claims-a-cancellation")
            cur.execute(
                "UPDATE manager_goal_plan_heads SET head_revision=2 WHERE goal_id=%s",
                (plan_side.goal_id,),
            )
    assert head(plan_side) == 1 and counts(plan_side)["manager_goal_plan_revisions"] == 1


def fake_active_steps(side, count):
    """다른 목표 단계처럼 보이는 활성 행을 채워 활성 단계 수만 늘린다(검사 대상이 아닌 규칙은 끈다)."""
    access = side.sources.resolve_access(side.ctx)
    with without_triggers(side) as admin:
        for _ in range(count):
            admin.execute(
                "INSERT INTO manager_goal_plan_steps(tenant_id,goal_id,step_id,task_id,"
                "child_case_id,store_id,feature_id,digest,generation,state,added_in_revision) "
                "VALUES (%s,%s,%s,%s,%s,%s,'F05',%s,1,'active',1)",
                (
                    access.tenant_id,
                    side.goal_id,
                    str(uuid4()),
                    str(uuid4()),
                    str(uuid4()),
                    side.store,
                    uuid4().hex + uuid4().hex,
                ),
            )


def adopt_one_more_directly(side, step, *, claimed_added=1, move_head=True, reinsert_step=True):
    with owner_cursor(side) as cur:
        forge_revision(cur, side, added=claimed_added, cancelled=0, key="adds-one-step")
        if reinsert_step:
            reinsert(cur, step, added_in_revision=2)
        if move_head:
            cur.execute(
                "UPDATE manager_goal_plan_heads SET head_revision=2 WHERE goal_id=%s",
                (side.goal_id,),
            )


def test_eight_active_steps_are_the_most_a_goal_can_commit(plan_side):
    adopted_one(plan_side)
    step = orphan_step(plan_side)
    fake_active_steps(plan_side, 7)
    adopt_one_more_directly(plan_side, step)
    assert head(plan_side) == 2


def test_a_ninth_active_step_is_not_committed(plan_side):
    adopted_one(plan_side)
    step = orphan_step(plan_side)
    fake_active_steps(plan_side, 8)
    with pytest.raises(psycopg.errors.CheckViolation, match=BUNDLE_GUARD):
        adopt_one_more_directly(plan_side, step)
    assert head(plan_side) == 1 and counts(plan_side)["manager_goal_plan_revisions"] == 1


# ── 고유 제약과 CHECK ─────────────────────────────────────────────────────────────────


def test_two_active_steps_cannot_share_one_meaning_but_a_cancelled_one_may(plan_side):
    adopted_one(plan_side)
    full = plan_side.env["admin"].execute("SELECT * FROM manager_goal_plan_steps").fetchone()

    def twin(state, cancelled_in):
        return full | {
            "step_id": str(uuid4()),
            "task_id": str(uuid4()),
            "child_case_id": str(uuid4()),
            "state": state,
            "cancelled_in_revision": cancelled_in,
            "generation": 1 if state == "active" else 2,
        }

    with without_triggers(plan_side) as admin:
        with pytest.raises(psycopg.errors.UniqueViolation):
            reinsert(admin, twin("active", None))
        reinsert(admin, twin("cancelled", 2))
    assert counts(plan_side)["manager_goal_plan_steps"] == 2


def test_one_adoption_key_cannot_belong_to_two_revisions(plan_side):
    adopted_one(plan_side)
    with without_triggers(plan_side) as admin:
        with pytest.raises(psycopg.errors.UniqueViolation):
            insert_revision(admin.execute, plan_side, revision=2, parent=1, key="call-1")
    assert counts(plan_side)["manager_goal_plan_revisions"] == 1


def test_a_revision_must_follow_its_parent_directly(plan_side):
    adopted_one(plan_side)
    with without_triggers(plan_side) as admin:
        with pytest.raises(psycopg.errors.CheckViolation):
            insert_revision(admin.execute, plan_side, revision=5, parent=1, key="skips-ahead")
    assert counts(plan_side)["manager_goal_plan_revisions"] == 1


def test_a_revision_whose_head_never_moved_is_not_committed(plan_side):
    adopted_one(plan_side)
    step = orphan_step(plan_side)
    with pytest.raises(psycopg.errors.CheckViolation, match=BUNDLE_GUARD):
        adopt_one_more_directly(plan_side, step, move_head=False)
    assert head(plan_side) == 1 and counts(plan_side)["manager_goal_plan_revisions"] == 1


def test_a_revision_that_claims_a_step_nothing_added_is_not_committed(plan_side):
    adopted_one(plan_side)
    with pytest.raises(psycopg.errors.CheckViolation, match=BUNDLE_GUARD):
        adopt_one_more_directly(plan_side, None, reinsert_step=False)
    assert head(plan_side) == 1 and counts(plan_side)["manager_goal_plan_revisions"] == 1


def test_a_step_belongs_to_the_latest_revision_only(plan_side):
    side = plan_side
    adopt(side, PlanChange(add=(req("A"),)), 0, "call-1")
    adopt(side, PlanChange(add=(req("B"),)), 1, "call-2")
    [step] = (
        side.env["admin"]
        .execute(
            "SELECT s.* FROM manager_goal_plan_steps s JOIN agent_manager_derived_tasks t "
            "ON t.tenant_id=s.tenant_id AND t.task_id=s.task_id WHERE t.work_summary='A'"
        )
        .fetchall()
    )
    tamper(side, "DELETE FROM manager_goal_plan_steps WHERE step_id=%s", step["step_id"])
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=STEP_GUARD):
        with owner_cursor(side) as cur:
            reinsert(cur, step)
    assert [row["work_summary"] for row in steps(side)] == ["B"]


def test_a_new_step_must_carry_the_feature_of_its_task(plan_side):
    adopted_one(plan_side)
    step = orphan_step(plan_side)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=STEP_GUARD):
        with owner_cursor(plan_side) as cur:
            reinsert(cur, step, feature_id="F06")
    assert steps(plan_side) == []


def test_a_cancellation_must_name_the_latest_revision(two_steps_one_cancelled):
    side, _a, b = two_steps_one_cancelled
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match=CANCEL_GUARD):
        with owner_cursor(side) as cur:
            cancel_directly(cur, b["step_id"], generation=2, revision=3)
    assert step_of(side, "B")["state"] == "active"


# ── 어댑터가 깨끗한 거절로 바꾸는 자리 ────────────────────────────────────────────────


def test_a_loser_of_competing_adoptions_from_an_existing_head_is_refused_cleanly(
    plan_side, monkeypatch
):
    """판단과 쓰기 사이에 틈을 벌려 둘이 같은 head를 읽게 한다. head 잠금이 있으면 진 쪽은 새로 읽는다."""
    side = plan_side
    adopted_one(side)
    real = plan_module.decide_plan_adoption

    def slow(state, change, *, expected_revision):
        decision = real(state, change, expected_revision=expected_revision)
        time.sleep(0.8)
        return decision

    monkeypatch.setattr(plan_module, "decide_plan_adoption", slow)
    barrier = threading.Barrier(2)

    def attempt(label):
        barrier.wait()
        return adopt(side, PlanChange(add=(req(label),)), 1, f"call-{label}")

    with ThreadPoolExecutor(2) as pool:
        results = [
            f.result(timeout=90) for f in [pool.submit(attempt, "X"), pool.submit(attempt, "Y")]
        ]
    assert sorted(r.adopted for r in results) == [False, True]
    assert [r.refusal for r in results if not r.adopted] == [PlanRefusal.STALE_PLAN]
    assert head(side) == 2 and counts(side)["manager_goal_plan_revisions"] == 2


def test_distinct_runs_competing_for_one_goal_return_a_stale_plan_without_partial_writes(
    two_case_plan_side, monkeypatch
):
    """서로 다른 Case와 run이 경합해야 run 잠금이 head 잠금의 부재를 숨기지 않는다."""
    side = two_case_plan_side
    assert adopt(side, PlanChange(add=(req("A"), req("B"), req("C"))), 0, "first").adopted
    a = step_of(side, "A")
    contenders = (side.ctx, side.peer_ctx)
    assert contenders[0].identity.run_id != contenders[1].identity.run_id
    before = counts(side)
    real = plan_module.decide_plan_adoption
    other_decided = threading.Event()
    seen = []

    def hold_first_decision(state, change, *, expected_revision):
        decision = real(state, change, expected_revision=expected_revision)
        seen.append(state.head_revision)
        if len(seen) == 1:
            # head 잠금이 없으면 두 번째 판단도 이전 head를 읽는다. 잠금이 있으면 기다린다.
            other_decided.wait(timeout=1)
        else:
            other_decided.set()
        return decision

    monkeypatch.setattr(plan_module, "decide_plan_adoption", hold_first_decision)
    barrier = threading.Barrier(2)

    def attempt(index):
        barrier.wait(timeout=10)
        return side.plans.adopt(
            contenders[index],
            PlanChange(cancel=(a["step_id"],)),
            expected_revision=1,
            adoption_key=f"competing-run-{index}",
        )

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(attempt, index) for index in range(2)]
        results = [future.result(timeout=90) for future in futures]
    assert seen == [1, 2]
    assert sorted(result.adopted for result in results) == [False, True]
    assert [result.refusal for result in results if not result.adopted] == [PlanRefusal.STALE_PLAN]
    assert head(side) == 2
    after = counts(side)
    assert after == before | {
        "manager_goal_plan_revisions": before["manager_goal_plan_revisions"] + 1,
        "cancelled_cases": before["cancelled_cases"] + 1,
    }
    assert step_of(side, "A")["generation"] == 2
    assert {step.work_summary for result in results for step in result.plan.steps} == {"B", "C"}


def test_a_step_that_changed_under_the_cancelling_run_refuses_the_whole_change(
    plan_side, monkeypatch
):
    """읽은 generation과 실제 행이 다르면 취소가 한 행도 바꾸지 못한다. 어댑터가 그 자리에서 거절하고 되돌린다."""
    side = plan_side
    adopted_one(side)
    a = step_of(side, "A")
    real = PostgresManagerGoalPlan._state

    def stale(self, cur, tenant_id, goal_id, head):
        state = real(self, cur, tenant_id, goal_id, head)
        return replace(
            state,
            steps=tuple(replace(step, generation=step.generation + 1) for step in state.steps),
        )

    monkeypatch.setattr(PostgresManagerGoalPlan, "_state", stale)
    before = counts(side)
    result = adopt(side, PlanChange(cancel=(a["step_id"],)), 1, "call-2")
    assert not result.adopted and result.refusal is PlanRefusal.STEP_NOT_ACTIVE
    assert counts(side) == before and head(side) == 1
    assert step_of(side, "A")["state"] == "active"
