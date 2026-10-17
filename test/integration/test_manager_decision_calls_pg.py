# ruff: noqa: E501
"""PLAN71 R2 (DEC-16): 매니저의 동적 Decision 호출 기록, 실제 PG와 실제 RLS.

## 무엇을 확인하나

- 호출 전에 요청이 기록되고, 응답이 오면 같은 행에 결과가 채워진다. 근거 발췌 원문은 저장되지 않고
  해시만 저장된다.
- 같은 호출 ID의 재전송은 저장된 결과를 돌려주고, 같은 호출 ID로 요청이 달라지면 계약 충돌이다.
- 같은 run이 같은 요청을 다른 호출 ID로 반복해도 상한을 쓰지 않는다. 쓸 수 없다고 끝난 요청은 다시
  보내지 않는다.
- run 5건, 목표 하루 20건, 매장 하루 60건의 상한은 애플리케이션 판단이 틀려도 데이터베이스가 다시
  거부한다. 문구나 호출 ID를 바꿔도 상한은 초기화되지 않는다.
- 응답 전에 멈춘 호출은 같은 ID로 한 번만 다시 시도하고, 그 뒤에는 쓸 수 없음으로 닫힌다.
- 기록은 한 번 쓴 뒤 요청 내용이 바뀌지 않고, 결과는 한 번만 채워지며, 지울 수 없다.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import psycopg.errors
import pytest
from psycopg.rows import dict_row
from src.domain.entities.manager_decision_request import (
    RESERVED_CHOICE,
    AnswerState,
    DecisionFact,
    DecisionOptionSpec,
    DecisionOutcome,
    DecisionQuestionSpec,
    DecisionRequestSpec,
    DecisionUse,
    QuestionResult,
    decision_call_id,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.interfaces.ports.manager_decision_calls import (
    MAX_ATTEMPTS,
    MAX_CALLS_PER_GOAL_DAY,
    MAX_CALLS_PER_RUN,
    MAX_CALLS_PER_STORE_DAY,
    DecisionCallRefusal,
    DecisionCallStatus,
)
from src.infrastructure.persistence.manager_decision_calls import (
    PostgresManagerDecisionCalls,
    spec_record,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_derived_task_pg import (
    env as env,
)
from test.integration.test_manager_derived_task_pg import (
    parent as parent,
)
from test.integration.test_manager_derived_task_pg import (
    wakeups as wakeups,
)
from test.integration.test_manager_native_responsibilities_pg import rows

pytestmark = pytest.mark.integration
MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "src/infrastructure/persistence/migrations/0313_p71_manager_decision_calls.sql"
)
EXCERPT = "토요일 오전 근무자 한 명이 결근 통보"


def spec(point="토요일 오전 결원을 어떻게 메울지", question="staff_needed"):
    return DecisionRequestSpec(
        decision_point=point,
        use=DecisionUse.NEXT_STEP,
        facts=(DecisionFact("tool:call-1", EXCERPT),),
        assumptions=("대체 인력이 있을 것이다",),
        questions=(
            DecisionQuestionSpec(question, "predicate", "대체 인력이 필요한가"),
            DecisionQuestionSpec(
                "next_action",
                "choice",
                "무엇을 먼저 하나",
                (DecisionOptionSpec("ask", "연락"), DecisionOptionSpec("cut", "단축")),
            ),
        ),
    )


OUTCOME = DecisionOutcome(
    (
        QuestionResult("staff_needed", "predicate", AnswerState.ANSWERED, probability=0.8),
        QuestionResult(
            "next_action",
            "choice",
            AnswerState.ANSWERED,
            choice="ask",
            probabilities=(("ask", 0.7), ("cut", 0.2), (RESERVED_CHOICE, 0.1)),
        ),
    )
)


@pytest.fixture
def calls(parent):
    return PostgresManagerDecisionCalls(
        parent.env["app"],
        parent.sources.resolve_access,
        parent.sources._metadata,
        retention_policy_ref="retention:decision-test",
        retention_seconds=14 * 86400,
    )


def call_id(parent, tool_call="tc-1"):
    ctx = parent.ctx
    return decision_call_id(ctx.identity.tenant_id, ctx.identity.run_id, tool_call)


def table(parent):
    return rows(parent.env, "SELECT * FROM agent_manager_decision_calls ORDER BY ordinal")


def count(parent):
    return len(table(parent))


def seed(parent, how_many, *, goal_id=None):
    """오늘 이 매장에서 이미 부른 호출을 행으로 채운다. 상한 시험만을 위한 준비이다."""
    env = parent.env
    env["admin"].execute("SET session_replication_role = replica")
    try:
        for index in range(how_many):
            env["admin"].execute(
                "INSERT INTO agent_manager_decision_calls(tenant_id,call_id,store_id,run_id,"
                "tool_call_ref,ordinal,case_id,goal_id,acting_for_actor_id,use,spec,request_digest,"
                "shown,status,attempts,reason,completed_at,business_date,created_at,expires_at,"
                "retention_policy_ref) VALUES (%s,%s,%s,%s,%s,1,%s,%s,%s,'next_step','{}'::jsonb,%s,"
                "true,'unavailable',1,'failed',now(),(timezone('Asia/Seoul',now()))::date,now(),"
                "now()+interval '1 day','retention:seed')",
                (
                    env["access"].tenant_id,
                    str(uuid4()),
                    parent.store,
                    str(uuid4()),
                    f"seed-{index}",
                    parent.parent_case_id if goal_id else None,
                    goal_id,
                    env["access"].actor_id,
                    "a" * 64,
                ),
            )
    finally:
        env["admin"].execute("SET session_replication_role = DEFAULT")


# ── 호출 전에 기록하고 응답을 채운다 ──────────────────────────────────────────────────


def test_a_call_is_recorded_before_the_answer_and_completed_in_the_same_row(parent, calls):
    began = calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    assert began.refusal is None and not began.existing
    [row] = table(parent)
    assert row["status"] == "requested" and row["attempts"] == 1 and row["outcome"] is None
    assert row["ordinal"] == 1 and row["shown"] is True
    assert str(row["acting_for_actor_id"]) == parent.env["access"].actor_id

    stored = calls.complete(parent.ctx, call_id(parent), OUTCOME)
    assert stored.status is DecisionCallStatus.ANSWERED and stored.outcome == OUTCOME
    [row] = table(parent)
    assert row["status"] == "answered" and row["completed_at"] is not None
    assert count(parent) == 1


def test_the_record_keeps_the_questions_but_only_a_hash_of_each_excerpt(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    [row] = table(parent)
    text = str(row["spec"])
    assert EXCERPT not in text and "대체 인력이 있을 것이다" not in text
    assert (
        row["spec"]["facts"][0]["excerpt_sha256"]
        == spec_record(spec())["facts"][0]["excerpt_sha256"]
    )
    assert row["spec"]["assumption_count"] == 1
    assert [q["name"] for q in row["spec"]["questions"]] == ["staff_needed", "next_action"]
    assert row["request_digest"] == spec().digest


def test_a_failure_is_recorded_with_its_code_only(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    stored = calls.fail(parent.ctx, call_id(parent), "failed")
    assert stored.status is DecisionCallStatus.UNAVAILABLE and stored.reason == "failed"
    [row] = table(parent)
    assert row["outcome"] is None and row["reason"] == "failed"


def test_a_shadow_record_remembers_that_it_was_not_shown(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent), shown=False)
    stored = calls.complete(parent.ctx, call_id(parent), OUTCOME)
    assert stored.shown is False and table(parent)[0]["shown"] is False


# ── 같은 호출과 같은 요청 ────────────────────────────────────────────────────────────


def test_resending_the_same_call_returns_the_stored_result_and_writes_nothing(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    calls.complete(parent.ctx, call_id(parent), OUTCOME)
    again = calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    assert again.existing and again.call.status is DecisionCallStatus.ANSWERED
    assert again.call.outcome == OUTCOME and count(parent) == 1


def test_the_same_call_with_a_changed_request_is_a_contract_conflict(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    with pytest.raises(ManagerContractConflict):
        calls.begin(parent.ctx, spec(point="다른 판단 지점"), call_id(parent), shown=True)
    assert count(parent) == 1


def test_the_same_request_under_another_call_id_reuses_the_answer_without_a_new_row(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent, "tc-1"), shown=True)
    calls.complete(parent.ctx, call_id(parent, "tc-1"), OUTCOME)
    again = calls.begin(parent.ctx, spec(), call_id(parent, "tc-2"), shown=True)
    assert again.existing and again.call.outcome == OUTCOME and again.repeat_of is None
    assert count(parent) == 1


def test_a_request_that_ended_unavailable_is_marked_as_a_repeat_under_another_call_id(
    parent, calls
):
    calls.begin(parent.ctx, spec(), call_id(parent, "tc-1"), shown=True)
    calls.fail(parent.ctx, call_id(parent, "tc-1"), "blocked")
    again = calls.begin(parent.ctx, spec(), call_id(parent, "tc-2"), shown=True)
    assert again.repeat_of is not None and again.repeat_of.reason == "blocked"
    assert count(parent) == 1


def test_a_reworded_request_is_a_new_call_that_uses_the_run_limit(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent, "tc-1"), shown=True)
    calls.fail(parent.ctx, call_id(parent, "tc-1"), "failed")
    again = calls.begin(
        parent.ctx, spec(point="같은 질문을 다시 쓴 문장"), call_id(parent, "tc-2"), shown=True
    )
    assert again.refusal is None and not again.existing and count(parent) == 2


# ── 상한 ────────────────────────────────────────────────────────────────────────────


def fill_run(parent, calls, how_many):
    for index in range(how_many):
        calls.begin(
            parent.ctx, spec(point=f"판단 {index}"), call_id(parent, f"tc-{index}"), shown=True
        )
        calls.fail(parent.ctx, call_id(parent, f"tc-{index}"), "failed")


def test_a_run_calls_at_most_five_times_and_the_sixth_is_refused(parent, calls):
    fill_run(parent, calls, MAX_CALLS_PER_RUN)
    refused = calls.begin(parent.ctx, spec(point="여섯째"), call_id(parent, "tc-six"), shown=True)
    assert refused.refusal is DecisionCallRefusal.RUN_LIMIT and refused.call is None
    assert count(parent) == MAX_CALLS_PER_RUN
    assert [r["ordinal"] for r in table(parent)] == [1, 2, 3, 4, 5]


def test_a_new_call_id_or_wording_does_not_reset_the_run_limit(parent, calls):
    fill_run(parent, calls, MAX_CALLS_PER_RUN)
    for index in range(3):
        refused = calls.begin(
            parent.ctx,
            spec(point=f"새 문구 {index}"),
            call_id(parent, f"fresh-{index}"),
            shown=True,
        )
        assert refused.refusal is DecisionCallRefusal.RUN_LIMIT
    assert count(parent) == MAX_CALLS_PER_RUN


def test_the_database_refuses_the_sixth_call_even_if_the_application_would_allow_it(
    parent, calls, monkeypatch
):
    fill_run(parent, calls, MAX_CALLS_PER_RUN)
    monkeypatch.setattr(
        PostgresManagerDecisionCalls,
        "_limit",
        staticmethod(lambda *a, **k: (MAX_CALLS_PER_RUN - 1, None)),
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        calls.begin(parent.ctx, spec(point="여섯째"), call_id(parent, "tc-six"), shown=True)
    assert count(parent) == MAX_CALLS_PER_RUN


def with_goal(parent, goal_id):
    env = parent.env
    env["admin"].execute("SET session_replication_role = replica")
    try:
        env["admin"].execute(
            "UPDATE manager_cases SET goal_ref=%s WHERE case_id=%s",
            (f"manager-goal:{goal_id}", parent.parent_case_id),
        )
    finally:
        env["admin"].execute("SET session_replication_role = DEFAULT")


def test_a_goal_calls_at_most_twenty_times_a_day_across_runs(parent, calls):
    goal_id = str(uuid4())
    with_goal(parent, goal_id)
    seed(parent, MAX_CALLS_PER_GOAL_DAY, goal_id=goal_id)
    refused = calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    assert refused.refusal is DecisionCallRefusal.GOAL_DAY_LIMIT


def test_the_database_refuses_the_goal_limit_even_if_the_application_would_allow_it(
    parent, calls, monkeypatch
):
    goal_id = str(uuid4())
    with_goal(parent, goal_id)
    seed(parent, MAX_CALLS_PER_GOAL_DAY, goal_id=goal_id)
    monkeypatch.setattr(
        PostgresManagerDecisionCalls, "_limit", staticmethod(lambda *a, **k: (0, None))
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        calls.begin(parent.ctx, spec(), call_id(parent), shown=True)


def test_a_store_calls_at_most_sixty_times_a_day(parent, calls):
    seed(parent, MAX_CALLS_PER_STORE_DAY)
    refused = calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    assert refused.refusal is DecisionCallRefusal.STORE_DAY_LIMIT


def test_the_database_refuses_the_store_limit_even_if_the_application_would_allow_it(
    parent, calls, monkeypatch
):
    seed(parent, MAX_CALLS_PER_STORE_DAY)
    monkeypatch.setattr(
        PostgresManagerDecisionCalls, "_limit", staticmethod(lambda *a, **k: (0, None))
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        calls.begin(parent.ctx, spec(), call_id(parent), shown=True)


def test_the_numbers_in_the_migration_are_the_numbers_the_domain_uses():
    sql = MIGRATION.read_text(encoding="utf-8")
    assert f"BETWEEN 1 AND {MAX_CALLS_PER_RUN}" in sql
    assert f"goal_today>={MAX_CALLS_PER_GOAL_DAY}" in sql
    assert f"store_today>={MAX_CALLS_PER_STORE_DAY}" in sql
    assert f"BETWEEN 1 AND {MAX_ATTEMPTS}" in sql


# ── 응답 전에 멈춘 호출 ──────────────────────────────────────────────────────────────


def test_a_call_that_never_got_its_answer_is_retried_once_with_the_same_id_and_then_closed(
    parent, calls
):
    calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    second = calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    assert second.existing and second.call.attempts == 2 and second.refusal is None
    third = calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    assert third.refusal is DecisionCallRefusal.ATTEMPTS_EXHAUSTED
    [row] = table(parent)
    assert row["status"] == "unavailable" and row["reason"] == "attempts_exhausted"
    again = calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    assert again.call.status is DecisionCallStatus.UNAVAILABLE
    assert again.call.reason == "attempts_exhausted" and count(parent) == 1


def test_completing_a_call_twice_returns_the_first_result(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    calls.complete(parent.ctx, call_id(parent), OUTCOME)
    other = DecisionOutcome((QuestionResult("staff_needed", "predicate", AnswerState.REFUSED),))
    stored = calls.complete(parent.ctx, call_id(parent), other)
    assert stored.outcome == OUTCOME


# ── 기록은 바뀌지 않는다 ─────────────────────────────────────────────────────────────


def test_a_written_request_cannot_be_rewritten_deleted_or_completed_twice(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    admin = parent.env["admin"]
    for statement in (
        "UPDATE agent_manager_decision_calls SET request_digest=repeat('b',64)",
        "UPDATE agent_manager_decision_calls SET spec='{}'::jsonb",
        "UPDATE agent_manager_decision_calls SET shown=NOT shown",
        "UPDATE agent_manager_decision_calls SET attempts=attempts+2",
        "DELETE FROM agent_manager_decision_calls",
    ):
        with pytest.raises(psycopg.errors.Error):
            admin.execute(statement)
    calls.complete(parent.ctx, call_id(parent), OUTCOME)
    with pytest.raises(psycopg.errors.Error):
        admin.execute("UPDATE agent_manager_decision_calls SET status='unavailable',reason='x'")


# ── 지금 유효한 run만 기록한다 ───────────────────────────────────────────────────────


def test_the_database_refuses_a_call_from_a_run_without_a_live_lease(parent, calls):
    parent.env["admin"].execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 minute' WHERE run_id=%s",
        (parent.run_id,),
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    assert count(parent) == 0


def test_the_database_refuses_a_call_from_a_stopped_run(parent, calls):
    parent.env["admin"].execute(
        "UPDATE graph_runs SET stop_requested_at=now(),stop_reason='owner_stop',"
        "stop_requested_by='owner',stop_requested_run_version=0 WHERE run_id=%s",
        (parent.run_id,),
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    assert count(parent) == 0


def test_the_database_refuses_a_goal_that_is_not_the_goal_of_the_runs_case(
    parent, calls, monkeypatch
):
    monkeypatch.setattr(
        PostgresManagerDecisionCalls, "_goal_of", staticmethod(lambda *a, **k: str(uuid4()))
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        calls.begin(parent.ctx, spec(), call_id(parent), shown=True)


def test_the_database_refuses_a_call_recorded_for_another_case_than_the_runs(parent, calls):
    identity = parent.ctx.identity
    forged = replace(
        parent.ctx,
        identity=replace(
            identity,
            authority_context={**identity.authority_context, "manager_case_id": str(uuid4())},
        ),
    )
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="own store, owner and Case"):
        calls.begin(forged, spec(), call_id(parent), shown=True)
    assert count(parent) == 0


# ── 읽기 범위 ───────────────────────────────────────────────────────────────────────


def test_a_session_of_another_tenant_reads_no_records(parent, calls):
    calls.begin(parent.ctx, spec(), call_id(parent), shown=True)
    with parent.env["app"]() as conn, conn.transaction():
        GucTenantScope(str(uuid4())).apply(conn)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT count(*) AS n FROM agent_manager_decision_calls")
            assert cur.fetchone()["n"] == 0


def test_the_record_pattern_for_reasons_accepts_only_codes():
    sql = MIGRATION.read_text(encoding="utf-8")
    assert re.search(r"reason ~ '\^\[a-z_\]\{1,40\}\$'", sql)
