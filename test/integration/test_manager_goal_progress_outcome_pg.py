# ruff: noqa: E501
"""목표 진행 화면이 점주의 성공 기준, 저장된 판정, 계획, 매니저가 연 업무를 실제 DB에서 읽는다 (PLAN71 R2).

## 무엇을 확인하나

- 목표를 받아들인 점주 본인의 화면만 기준, 판정, 계획 revision, 파생 업무를 받는다. 다른 관리자는 받지 않는다.
- 판정은 읽는 쪽에서 계산하지 않는다. 가장 나중에 저장된 한 행을 그대로 보여 주고, 기준이 그 뒤에
  바뀌었으면 옛 판 번호로 한 판정이라는 사실이 함께 드러난다.
- 계획 단계는 상태와 generation을 가진 채, 계획 밖에서 직접 연 파생 업무는 그것 없이 나온다.
- 파생 업무는 받아들인 항목의 개수에 들지 않는다.
- 기준 판이나 판정을 쓰는 경로는 기준·계획 시험이 이미 확인하므로, 여기서는 읽는 쪽만 시험한다.
  그래서 행은 트리거를 끈 관리자 연결로 직접 넣는다.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_derived_task import DerivedTaskRequest
from src.domain.entities.manager_goal_criteria import MetricDirection, MetricRole, OutcomeVerdict
from src.domain.entities.manager_goal_progress import GoalItemState
from src.domain.entities.manager_plan_revision import PlanChange, StepState
from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks
from src.infrastructure.persistence.manager_goal_plan import PostgresManagerGoalPlan
from src.infrastructure.persistence.manager_goal_progress import PostgresManagerGoalProgress
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation

from test.integration import test_manager_agent_followups_pg as followup_fixtures
from test.integration.test_autonomous_manager_intents_pg import propose
from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_derived_task_pg import write_policy
from test.integration.test_manager_goal_progress_pg import (
    PRIVATE_TITLE,
    identity_of,
    only_goal,
    read,
)
from test.integration.test_manager_goal_progress_pg import goal_env as goal_env

pytestmark = pytest.mark.integration

STATEMENT = "품절을 줄이고 폐기는 늘리지 마"


def metrics_json(*, reference="6", definition="재고 원장에서 재고 0이 하루 종일 이어진 날 수"):
    return json.dumps(
        [
            {
                "key": "stockout_days",
                "label": "품절 일수",
                "role": "primary",
                "origin": "owner_stated",
                "direction": "decrease_from_baseline",
                "reference": reference,
                "definition": definition,
            },
            {
                "key": "waste_cost_krw",
                "label": "폐기 비용",
                "role": "guard",
                "origin": "owner_stated",
                "direction": "not_increase_from_baseline",
                "reference": "120000",
                "definition": "폐기 기록의 원가 합계",
            },
        ],
        ensure_ascii=False,
    )


def seed_version(
    value, version, *, reference="6", definition="재고 원장에서 재고 0이 하루 종일 이어진 날 수"
):
    env = value["env"]
    admin = env["admin"]
    today = datetime.now(UTC).date()
    admin.execute("ALTER TABLE manager_goal_criteria_versions DISABLE TRIGGER USER")
    try:
        admin.execute(
            "INSERT INTO manager_goal_criteria_versions(tenant_id,goal_id,version,store_id,statement,"
            "metrics,window_start,window_end,effective_from,supersedes_version,revision_kind,proposer,"
            "acting_for_actor_id,tool_call_ref,reason,recorded_at) "
            "VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s,%s,clock_timestamp(),%s,%s,%s,%s,%s,%s,clock_timestamp())",
            (
                env["access"].tenant_id,
                value["goal_id"],
                version,
                value["store"],
                STATEMENT,
                metrics_json(reference=reference, definition=definition),
                today - timedelta(days=1),
                today + timedelta(days=29),
                None if version == 1 else version - 1,
                None if version == 1 else "measurement_definition",
                "owner" if version == 1 else "agent",
                env["access"].actor_id,
                f"seed-{version}",
                "점주가 말한 목표 기준입니다." if version == 1 else "측정 방법을 다듬었습니다.",
            ),
        )
    finally:
        admin.execute("ALTER TABLE manager_goal_criteria_versions ENABLE TRIGGER USER")


def seed_verdict(value, version, verdict, *, minutes_ago, unobserved=(), failed=()):
    env = value["env"]
    admin = env["admin"]
    admin.execute("ALTER TABLE manager_goal_outcome_evaluations DISABLE TRIGGER USER")
    try:
        admin.execute(
            "INSERT INTO manager_goal_outcome_evaluations(tenant_id,evaluation_id,goal_id,store_id,"
            "criteria_version,verdict,unobserved,failed,used_observation_ids,evaluated_by,evaluated_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'{}',%s,clock_timestamp()-make_interval(mins=>%s))",
            (
                env["access"].tenant_id,
                str(uuid4()),
                value["goal_id"],
                value["store"],
                version,
                verdict,
                list(unobserved),
                list(failed),
                "evaluator:test",
                minutes_ago,
            ),
        )
    finally:
        admin.execute("ALTER TABLE manager_goal_outcome_evaluations ENABLE TRIGGER USER")


# ── 점주의 성공 기준과 저장된 판정 ──────────────────────────────────────────────────────


def test_a_goal_without_criteria_has_no_outcome_plan_or_derived_work(goal_env):
    goal = only_goal(read(goal_env))
    assert goal.outcome is None and goal.plan_revision is None and goal.derived == ()


def test_the_acceptor_sees_the_latest_criteria_version_and_no_verdict_until_one_is_stored(goal_env):
    seed_version(goal_env, 1)
    outcome = only_goal(read(goal_env)).outcome
    assert outcome.criteria_version == 1 and outcome.statement == STATEMENT
    assert outcome.latest is None and outcome.latest_is_current is False
    assert {metric.key: metric.role for metric in outcome.metrics} == {
        "stockout_days": MetricRole.PRIMARY,
        "waste_cost_krw": MetricRole.GUARD,
    }
    primary = next(metric for metric in outcome.metrics if metric.key == "stockout_days")
    assert primary.direction is MetricDirection.DECREASE_FROM_BASELINE
    assert primary.reference == Decimal("6") and "재고 0" in primary.definition
    assert outcome.window_end - outcome.window_start == timedelta(days=30)


def test_the_newest_criteria_version_and_the_newest_verdict_are_shown_as_stored(goal_env):
    seed_version(goal_env, 1)
    seed_verdict(goal_env, 1, "not_observed", minutes_ago=30, unobserved=("stockout_days",))
    seed_verdict(goal_env, 1, "not_achieved", minutes_ago=10, failed=("waste_cost_krw",))
    outcome = only_goal(read(goal_env)).outcome
    assert outcome.latest.verdict is OutcomeVerdict.NOT_ACHIEVED
    assert outcome.latest.failed == ("waste_cost_krw",) and outcome.latest.unobserved == ()
    assert outcome.latest_is_current is True
    # The criteria then change: the same verdict is still the latest, but it judged version 1.
    seed_version(goal_env, 2, definition="재고가 0인 날을 센다")
    after = only_goal(read(goal_env)).outcome
    assert after.criteria_version == 2 and "재고가 0인" in after.metrics[0].definition
    assert after.latest.criteria_version == 1 and after.latest_is_current is False
    assert after.latest.verdict is OutcomeVerdict.NOT_ACHIEVED


def test_a_verdict_of_the_current_version_after_a_change_is_current_again(goal_env):
    seed_version(goal_env, 1)
    seed_verdict(goal_env, 1, "not_achieved", minutes_ago=30, failed=("waste_cost_krw",))
    seed_version(goal_env, 2)
    seed_verdict(goal_env, 2, "needs_owner_confirmation", minutes_ago=1)
    outcome = only_goal(read(goal_env)).outcome
    assert outcome.latest.verdict is OutcomeVerdict.NEEDS_OWNER_CONFIRMATION
    assert outcome.latest_is_current is True


def test_another_manager_never_receives_the_criteria_or_the_verdict(goal_env):
    seed_version(goal_env, 1)
    seed_verdict(goal_env, 1, "not_observed", minutes_ago=1, unobserved=("stockout_days",))
    page = read(goal_env, "other")
    goal = only_goal(page)
    assert goal.own is False and goal.outcome is None
    assert goal.plan_revision is None and goal.derived == ()
    rendered = repr(page)
    assert STATEMENT not in rendered and "stockout_days" not in rendered


def test_the_read_never_writes_a_criteria_version_or_a_verdict(goal_env):
    seed_version(goal_env, 1)
    admin = goal_env["env"]["admin"]

    def totals():
        return (
            admin.execute("SELECT count(*) n FROM manager_goal_criteria_versions").fetchone()["n"],
            admin.execute("SELECT count(*) n FROM manager_goal_outcome_evaluations").fetchone()[
                "n"
            ],
            admin.execute("SELECT count(*) n FROM manager_goal_outcome_observations").fetchone()[
                "n"
            ],
        )

    before = totals()
    read(goal_env)
    read(goal_env)
    assert totals() == before == (1, 0, 0)


# ── 계획과 파생 업무 ───────────────────────────────────────────────────────────────────


@pytest.fixture
def plan_side(wakeups, monkeypatch, request):
    """목표 아래의 실제 점검 업무와 그 run. 위임은 마진 업무만 허용한다."""
    from src.domain.services.standing_acceptance import ACCEPT_ACTION_BY_FEATURE

    def titled(value, **kwargs):
        return propose(value, **kwargs, title=PRIVATE_TITLE)

    monkeypatch.setattr(followup_fixtures, "propose", titled)
    followup = request.getfixturevalue("followup_env")
    env = followup["env"]
    goal_id = env["admin"].execute("SELECT goal_id::text AS id FROM manager_goals").fetchone()["id"]
    derived = PostgresManagerDerivedTasks(
        followup["sources"],
        wakeups._runs,
        retention_policy_ref="retention:progress-test",
        retention_seconds=14 * 86400,
        salt_version="progress-v1",
        delegation=PostgresStandingDelegation(),
    )
    write_policy(env, "F05", allowed=(ACCEPT_ACTION_BY_FEATURE["F05"],))
    store = next(iter(env["access"].authorized_store_ids))
    return SimpleNamespace(
        env=env,
        ctx=followup["context"],
        derived=derived,
        plans=PostgresManagerGoalPlan(derived),
        goal_id=goal_id,
        store=store,
        reader=PostgresManagerGoalProgress(env["app"]),
        owner=identity_of(env["access"], store),
        other=identity_of(env["other"], store),
    )


def req(summary):
    return DerivedTaskRequest("F05", summary, ("근거 확인",))


def page_of(side, who="owner"):
    return side.reader.page(getattr(side, who), side.store, now=datetime.now(UTC), limit=20)


def test_plan_steps_and_directly_opened_work_appear_under_the_goal_apart_from_its_items(plan_side):
    side = plan_side
    # 부모 run이 열 수 있는 업무는 3건이다. 직접 1건, 계획 단계 2건을 쓴다.
    direct = side.derived.open(side.ctx, req("D"), "direct-1")
    assert direct.opened
    adopted = side.plans.adopt(
        side.ctx, PlanChange(add=(req("A"), req("B"))), expected_revision=0, adoption_key="p1"
    )
    assert adopted.adopted
    a = next(step for step in adopted.plan.steps if step.work_summary == "A")
    cancelled = side.plans.adopt(
        side.ctx, PlanChange(cancel=(a.step_id,)), expected_revision=1, adoption_key="p2"
    )
    assert cancelled.adopted
    goal = only_goal(page_of(side))
    assert goal.plan_revision == 2
    by_summary = {work.summary: work for work in goal.derived}
    assert set(by_summary) == {"A", "B", "D"}
    assert (by_summary["A"].plan_state, by_summary["A"].generation) == (StepState.CANCELLED, 2)
    assert by_summary["A"].state is GoalItemState.STOPPED
    assert (by_summary["B"].plan_state, by_summary["B"].generation) == (StepState.ACTIVE, 1)
    assert by_summary["B"].state is GoalItemState.IN_PROGRESS
    assert by_summary["B"].feature_id == "F05"
    # The directly opened work belongs to no plan revision.
    assert (by_summary["D"].plan_state, by_summary["D"].generation) == (None, None)
    # The accepted items are unchanged and the derived work is not among them.
    assert len(goal.items) == goal.item_count == 1
    assert not {work.case_id for work in goal.derived} & {item.case_id for item in goal.items}
    assert sum(goal.counts.values()) == 1


def test_a_goal_whose_plan_never_started_has_no_plan_revision(plan_side):
    goal = only_goal(page_of(plan_side))
    assert goal.plan_revision is None and goal.derived == ()


def test_another_manager_never_receives_the_plan_or_the_derived_work(plan_side):
    side = plan_side
    side.plans.adopt(side.ctx, PlanChange(add=(req("A"),)), expected_revision=0, adoption_key="p1")
    page = page_of(side, "other")
    goal = only_goal(page)
    assert goal.own is False and goal.plan_revision is None and goal.derived == ()
    assert "A" not in {work.summary for work in goal.derived}


def test_derived_work_past_its_retention_is_not_shown(plan_side):
    side = plan_side
    side.plans.adopt(side.ctx, PlanChange(add=(req("A"),)), expected_revision=0, adoption_key="p1")
    assert len(only_goal(page_of(side)).derived) == 1
    admin = side.env["admin"]
    admin.execute("ALTER TABLE agent_manager_derived_tasks DISABLE TRIGGER USER")
    try:
        admin.execute(
            "UPDATE agent_manager_derived_tasks SET expires_at=created_at+interval '1 millisecond'"
        )
    finally:
        admin.execute("ALTER TABLE agent_manager_derived_tasks ENABLE TRIGGER USER")
    goal = only_goal(page_of(side))
    assert goal.derived == ()
    # The plan head is a fact of the plan itself, not of the retention of one task.
    assert goal.plan_revision == 1


def test_the_window_dates_are_calendar_dates(goal_env):
    seed_version(goal_env, 1)
    outcome = only_goal(read(goal_env)).outcome
    assert isinstance(outcome.window_start, date) and not isinstance(outcome.window_start, datetime)
