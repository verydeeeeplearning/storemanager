# ruff: noqa: E501
"""PLAN71 R2 (RM-02): 운영 run이 현재 위임 안에서 여는 파생 업무, 실제 PG와 실제 RLS.

## 무엇을 확인하나

- 점주가 그 기능의 접수를 위임했으면, 운영 run이 업무 하나를 열고 증인, 자식 Case, wake, 바인딩,
  run이 한 트랜잭션에서 함께 확정된다. 사람이 접수했다는 기록(접수 snapshot, 명령 영수증)은 생기지
  않는다.
- 위임이 없거나 금지되었으면 아무것도 쓰지 않고 이유를 돌려준다.
- 같은 도구 호출의 재전송은 같은 업무를 가리키고, 같은 호출 번호로 요청이 달라지면 계약 충돌이다.
- 한 run이 3건, 한 매장이 하루 10건을 넘지 못하고 파생 업무는 다른 파생 업무를 열 수 없다. 이 한도는
  애플리케이션 판단이 틀려도 데이터베이스가 다시 거부한다.
- 업무를 연 뒤 위임이 철회되면 그 업무의 run은 더 이상 현재가 아니다.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import psycopg.errors
import pytest
from psycopg.rows import dict_row
from src.domain.entities.manager_derived_task import (
    MAX_TASKS_PER_RUN,
    MAX_TASKS_PER_STORE_DAY,
    DerivedTaskDecision,
    DerivedTaskRefusal,
    DerivedTaskRequest,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import PermissionDenied
from src.domain.services.delegation_policy import (
    DelegationScope,
    create_delegation_policy_version,
    delegation_policy_stream_id,
)
from src.domain.services.korea_time import kst_date
from src.domain.services.standing_acceptance import ACCEPT_ACTION_BY_FEATURE
from src.infrastructure.persistence import manager_derived_tasks as derived_module
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.manager_agent_messages import PostgresManagerAgentMessages
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_derived_tasks import PostgresManagerDerivedTasks
from src.infrastructure.persistence.manager_morning_days import PostgresManagerMorningDays
from src.infrastructure.persistence.manager_morning_settings import (
    PostgresManagerMorningSettings,
)
from src.infrastructure.persistence.standing_delegation import PostgresStandingDelegation
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_agent_followups_pg import claimed_context
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.integration.test_manager_morning_check_pg import turn_on
from test.integration.test_manager_native_responsibilities_pg import rows

pytestmark = pytest.mark.integration

SALT = "derived-v1"
MARGIN = ACCEPT_ACTION_BY_FEATURE["F05"]
GRANT = ACCEPT_ACTION_BY_FEATURE["F06"]
SCHEDULE = ACCEPT_ACTION_BY_FEATURE["F03"]
#: 철회가 확정되기를 기다리는 쪽이 아직 멈춰 있는지 확인하는 시간이다. 이 안에 끝나면 잠금이 없는 것이다.
BLOCKED_FOR = 1.5
WAIT = 10.0
WITNESS_TABLES = (
    "agent_manager_derived_tasks",
    "manager_cases",
    "agent_manager_wakeups",
    "agent_manager_case_run_bindings",
    "graph_runs",
)
HUMAN_ACCEPTANCE_TABLES = ("agent_accepted_intent_snapshots", "agent_intent_commands")


def request(feature="F05", summary="원두 마진 점검", conditions=("원가표 확인",)):
    return DerivedTaskRequest(feature, summary, tuple(conditions))


def counts(env, tables=WITNESS_TABLES):
    return {
        table: env["admin"].execute(f"SELECT count(*) n FROM {table}").fetchone()["n"]
        for table in tables
    }


def write_policy(env, feature, *, version=1, allowed=(), forbidden=()):
    tenant, store = env["access"].tenant_id, env["conversation"].store_ids[0]
    policy = create_delegation_policy_version(
        policy_id=delegation_policy_stream_id(
            tenant, DelegationScope.STORE_FEATURE, store, feature
        ),
        tenant_id=tenant,
        scope_kind=DelegationScope.STORE_FEATURE,
        store_id=store,
        feature_id=feature,
        version=version,
        goal="파생 업무 위임",
        thresholds=None,
        digest_schedule=(),
        escalation_chain=("owner",),
        allowed_a0_actions=tuple(allowed),
        a1_bundle_limits=None,
        forbidden_actions=tuple(forbidden),
        retention_days=None,
        effective_from=datetime.now(UTC) - timedelta(minutes=1),
        expires_at=None,
        created_by=env["access"].actor_id,
        approved_by=env["access"].actor_id,
        supersedes_version=version - 1 or None,
    )
    PostgresDelegationPolicyRepository(env["app"]).create_version(
        policy,
        expected_version=version - 1,
        idempotency_key=f"derived-{feature}-{version}-{uuid4()}",
        request_hash="a" * 64,
        scope=GucTenantScope(tenant),
    )


def owner_scope(env):
    access = env["access"]
    return GucTenantScope(access.tenant_id, access.actor_id, access.role)


@pytest.fixture
def parent(wakeups, env):
    """오늘의 아침 점검 run이 점주 한 명을 위해 열려 있고, 그 run을 이어받은 문맥이다."""
    env["admin"].execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (env["other"].actor_id,)
    )
    sources = PostgresManagerAgentOperationalSources(
        env["app"], access_resolver=PostgresManagerConversationAccess(env["app"])
    )
    store = env["conversation"].store_ids[0]
    turn_on(env, PostgresManagerMorningSettings(env["app"]), store)
    days = PostgresManagerMorningDays(
        sources,
        wakeups._runs,
        retention_policy_ref="retention:morning-check-test",
        retention_seconds=14 * 86400,
    )
    [opened] = days.open_due(env["access"].tenant_id, salt_version=SALT)
    ctx = claimed_context(env, opened.run_id, owner_scope(env))
    tasks = PostgresManagerDerivedTasks(
        sources,
        wakeups._runs,
        retention_policy_ref="retention:derived-task-test",
        retention_seconds=14 * 86400,
        salt_version=SALT,
        delegation=PostgresStandingDelegation(),
    )
    return SimpleNamespace(
        env=env,
        sources=sources,
        tasks=tasks,
        ctx=ctx,
        store=store,
        opened=opened,
        parent_case_id=opened.child_case_id,
        run_id=opened.run_id,
    )


@pytest.fixture
def delegated(parent):
    write_policy(parent.env, "F05", allowed=(MARGIN,))
    return parent


def child_context(item, result):
    return claimed_context(item.env, result.run_id, owner_scope(item.env))


# ── 위임 안에서 업무를 연다 ───────────────────────────────────────────────────────────


def test_a_delegated_task_opens_one_witness_one_child_case_and_one_service_run(delegated):
    item = delegated
    env = item.env
    before_acceptance = counts(env, HUMAN_ACCEPTANCE_TABLES)
    result = item.tasks.open(item.ctx, request(), "call-1")

    assert result.opened and result.refusal is None and not result.replayed
    assert result.feature_id == "F05" and result.run_id is not None
    [task] = rows(env, "SELECT * FROM agent_manager_derived_tasks")
    assert str(task["task_id"]) == result.task_id
    assert str(task["child_case_id"]) == result.child_case_id
    assert str(task["parent_case_id"]) == item.parent_case_id
    assert str(task["parent_run_id"]) == item.run_id
    assert (task["ordinal"], task["feature_id"], task["delegation_action"]) == (1, "F05", MARGIN)
    assert task["delegation_policy_refs"][0].startswith("delegation-policy:")
    assert task["delegation_compiled_digest"].startswith("sha256:")
    assert str(task["acting_for_actor_id"]) == env["access"].actor_id
    assert task["acting_for_role"] == "owner"
    assert task["business_date"] == kst_date(datetime.now(UTC))
    assert task["work_summary"] == "원두 마진 점검" and task["completion_conditions"] == [
        "원가표 확인"
    ]

    [parent_case] = rows(env, "SELECT * FROM manager_cases WHERE case_id=%s", item.parent_case_id)
    [child] = rows(env, "SELECT * FROM manager_cases WHERE case_id=%s", result.child_case_id)
    assert (child["source_type"], child["source_ref"]) == (
        "manager_derived_task",
        f"derived-task:{result.task_id}",
    )
    assert (child["owner_kind"], child["effect_capability"], child["lifecycle"]) == (
        "agent",
        "READ_ONLY",
        "detected",
    )
    assert child["feature_id"] == "F05"
    assert child["goal_ref"] == parent_case["goal_ref"], "부모 목표를 이어받는다"

    [wake] = rows(env, "SELECT * FROM agent_manager_wakeups WHERE kind='derived_task'")
    assert str(wake["run_id"]) == result.run_id and str(wake["source_id"]) == result.task_id
    assert str(wake["subject_id"]) == result.child_case_id and wake["occurrence_key"] == "once"
    [binding] = rows(
        env, "SELECT * FROM agent_manager_case_run_bindings WHERE derived_task_id IS NOT NULL"
    )
    assert str(binding["run_id"]) == result.run_id
    assert binding["accepted_snapshot_id"] is None and binding["morning_day_id"] is None
    assert counts(env, HUMAN_ACCEPTANCE_TABLES) == before_acceptance, (
        "파생 업무는 사람이 접수했다는 기록을 만들지 않는다"
    )


def test_the_child_run_reads_its_task_as_its_operational_input_and_is_current(delegated):
    item = delegated
    result = item.tasks.open(item.ctx, request(), "call-1")
    child = child_context(item, result)

    authority = child.identity.authority_context
    assert child.identity.actor_role == "platform_service_account"
    assert child.identity.caller_actor_id == item.env["access"].actor_id
    assert authority["manager_wakeup_kind"] == "derived_task"
    assert authority["manager_source_id"] == result.task_id
    assert authority["manager_case_id"] == result.child_case_id
    view = item.sources.load_input(child)
    assert '"input_kind": "derived_task"' in view and "원두 마진 점검" in view
    assert "원가표 확인" in view
    assert item.sources.assert_current(child) is None


def test_an_undelegated_feature_opens_nothing_and_writes_nothing(parent):
    before = counts(parent.env)
    result = parent.tasks.open(parent.ctx, request("F05"), "call-1")
    assert not result.opened and result.refusal is DerivedTaskRefusal.NOT_DELEGATED
    assert counts(parent.env) == before


def test_inventory_assessment_uses_its_own_current_delegation_and_native_child(parent):
    action = ACCEPT_ACTION_BY_FEATURE["F07"]
    write_policy(parent.env, "F07", allowed=(action,))
    result = parent.tasks.open(
        parent.ctx, request("F07", "재고·입고 대조", ("현재 가용 재고 확인",)), "inventory-open-1"
    )
    assert result.opened and result.feature_id == "F07"
    [task] = rows(parent.env, "SELECT * FROM agent_manager_derived_tasks")
    assert task["delegation_action"] == "accept_inventory_work"
    assert task["feature_id"] == "F07"
    [case] = rows(
        parent.env, "SELECT feature_id FROM manager_cases WHERE case_id=%s", result.child_case_id
    )
    assert case["feature_id"] == "F07"


def test_a_delegation_for_another_feature_does_not_cover_this_one(parent):
    write_policy(parent.env, "F06", allowed=(GRANT,))
    before = counts(parent.env)
    result = parent.tasks.open(parent.ctx, request("F05"), "call-1")
    assert result.refusal is DerivedTaskRefusal.NOT_DELEGATED
    assert counts(parent.env) == before


def test_a_prohibition_wins_over_an_allowance(parent):
    write_policy(parent.env, "F05", allowed=(MARGIN,), forbidden=(MARGIN,))
    before = counts(parent.env)
    result = parent.tasks.open(parent.ctx, request("F05"), "call-1")
    assert result.refusal is DerivedTaskRefusal.PROHIBITED
    assert counts(parent.env) == before


def test_an_unsupported_feature_is_refused_before_any_delegation_is_read(delegated):
    before = counts(delegated.env)
    result = delegated.tasks.open(delegated.ctx, request("F01"), "call-1")
    assert result.refusal is DerivedTaskRefusal.UNSUPPORTED_FEATURE
    assert counts(delegated.env) == before


# ── 같은 호출은 같은 업무다 ────────────────────────────────────────────────────────────


def test_resending_the_same_call_returns_the_same_task_and_writes_nothing_more(delegated):
    first = delegated.tasks.open(delegated.ctx, request(), "call-1")
    after_first = counts(delegated.env)
    second = delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert second.opened and second.replayed
    assert (second.task_id, second.child_case_id, second.run_id) == (
        first.task_id,
        first.child_case_id,
        first.run_id,
    )
    assert counts(delegated.env) == after_first


@pytest.mark.parametrize(
    "changed",
    [
        request(summary="다른 업무"),
        request(feature="F06"),
        request(conditions=("다른 조건",)),
        request(conditions=()),
    ],
    ids=["summary", "feature", "conditions", "no_conditions"],
)
def test_the_same_call_with_a_changed_request_is_a_contract_conflict(delegated, changed):
    write_policy(delegated.env, "F06", allowed=(GRANT,))
    delegated.tasks.open(delegated.ctx, request(), "call-1")
    after_first = counts(delegated.env)
    with pytest.raises(ManagerContractConflict):
        delegated.tasks.open(delegated.ctx, changed, "call-1")
    assert counts(delegated.env) == after_first


def test_a_replay_still_answers_after_the_delegation_was_withdrawn(delegated):
    """이미 열린 업무의 재전송은 새 효과가 아니다. 철회는 새 업무만 막는다."""
    first = delegated.tasks.open(delegated.ctx, request(), "call-1")
    write_policy(delegated.env, "F05", version=2, allowed=(), forbidden=(MARGIN,))
    again = delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert again.replayed and again.task_id == first.task_id


# ── 상한과 연쇄 ───────────────────────────────────────────────────────────────────────


def test_a_run_opens_at_most_three_tasks_and_the_fourth_is_refused(delegated):
    opened = [
        delegated.tasks.open(delegated.ctx, request(summary=f"업무 {i}"), f"call-{i}")
        for i in range(MAX_TASKS_PER_RUN)
    ]
    assert all(item.opened for item in opened)
    assert sorted(
        r["ordinal"] for r in rows(delegated.env, "SELECT ordinal FROM agent_manager_derived_tasks")
    ) == [1, 2, 3]
    before = counts(delegated.env)
    refused = delegated.tasks.open(delegated.ctx, request(summary="넷째"), "call-4")
    assert refused.refusal is DerivedTaskRefusal.RUN_LIMIT
    assert counts(delegated.env) == before


def test_competing_calls_in_one_run_cannot_pass_the_run_limit(delegated):
    barrier = threading.Barrier(5)

    def race(index):
        barrier.wait()
        return delegated.tasks.open(
            delegated.ctx, request(summary=f"경쟁 {index}"), f"race-{index}"
        )

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(race, range(5)))
    assert sum(r.opened for r in results) == MAX_TASKS_PER_RUN
    assert [r.refusal for r in results if not r.opened] == [DerivedTaskRefusal.RUN_LIMIT] * 2
    assert (
        counts(delegated.env, ("agent_manager_derived_tasks",))["agent_manager_derived_tasks"]
        == MAX_TASKS_PER_RUN
    )


def seed_store_day(item, how_many):
    """오늘 이 매장에서 이미 열린 업무를 증인 행으로 채운다. 한도 시험만을 위한 준비이다."""
    env = item.env
    env["admin"].execute("SET session_replication_role = replica")
    try:
        for index in range(how_many):
            env["admin"].execute(
                "INSERT INTO agent_manager_derived_tasks(tenant_id,task_id,store_id,parent_case_id,"
                "parent_run_id,ordinal,tool_call_ref,feature_id,work_summary,completion_conditions,"
                "delegation_action,delegation_policy_refs,delegation_compiled_digest,child_case_id,"
                "acting_for_actor_id,acting_for_role,business_date,created_at,expires_at,"
                "retention_policy_ref) SELECT %s,%s,%s,%s,%s,1,%s,'F05','채움','[]'::jsonb,%s,"
                "ARRAY['delegation-policy:'||%s||':v1'],%s,%s,%s,'owner',"
                "(timezone('Asia/Seoul',now()))::date,now(),now()+interval '1 day','retention:seed'",
                (
                    env["access"].tenant_id,
                    str(uuid4()),
                    item.store,
                    item.parent_case_id,
                    str(uuid4()),
                    f"seed-{index}",
                    MARGIN,
                    str(uuid4()),
                    "sha256:" + "0" * 64,
                    str(uuid4()),
                    env["access"].actor_id,
                ),
            )
    finally:
        env["admin"].execute("SET session_replication_role = DEFAULT")


def test_a_store_opens_at_most_ten_tasks_a_day(delegated):
    seed_store_day(delegated, MAX_TASKS_PER_STORE_DAY)
    before = counts(delegated.env)
    result = delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert result.refusal is DerivedTaskRefusal.STORE_DAY_LIMIT
    assert counts(delegated.env) == before


def test_the_database_refuses_the_eleventh_task_even_if_the_application_would_allow_it(
    delegated, monkeypatch
):
    seed_store_day(delegated, MAX_TASKS_PER_STORE_DAY)
    monkeypatch.setattr(derived_module, "decide_derived_task", allow_everything)
    before = counts(delegated.env)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


def allow_everything(req, **kwargs):
    delegation = kwargs["delegation"]
    return DerivedTaskDecision(True, None, ACCEPT_ACTION_BY_FEATURE[req.feature_id], delegation)


def test_a_derived_task_cannot_open_another_derived_task(delegated):
    first = delegated.tasks.open(delegated.ctx, request(), "call-1")
    child = child_context(delegated, first)
    before = counts(delegated.env)
    nested = delegated.tasks.open(child, request(summary="연쇄"), "call-1")
    assert nested.refusal is DerivedTaskRefusal.NESTED
    assert counts(delegated.env) == before


def test_the_database_refuses_nesting_even_if_the_application_would_allow_it(
    delegated, monkeypatch
):
    first = delegated.tasks.open(delegated.ctx, request(), "call-1")
    child = child_context(delegated, first)
    monkeypatch.setattr(derived_module, "decide_derived_task", allow_everything)
    before = counts(delegated.env)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="not itself derived"):
        delegated.tasks.open(child, request(summary="연쇄"), "call-1")
    assert counts(delegated.env) == before, "거부된 연쇄는 자식 Case도 남기지 않는다"


# ── 데이터베이스가 위임을 다시 확인한다 ─────────────────────────────────────────────────


def test_the_database_refuses_a_task_without_a_granting_policy_version(parent, monkeypatch):
    """응용 판단이 위임이 있다고 틀리게 말해도, 정책 판이 그 행동을 허용하지 않으면 증인이 남지 않는다."""
    write_policy(parent.env, "F05", allowed=())
    fake = SimpleNamespace(
        feature_id="F05",
        allowed=(MARGIN,),
        forbidden=(),
        policy_refs=(
            f"delegation-policy:{delegation_policy_stream_id(parent.env['access'].tenant_id, DelegationScope.STORE_FEATURE, parent.store, 'F05')}:v1",
        ),
        compiled_digest="sha256:" + "1" * 64,
    )
    monkeypatch.setattr(PostgresStandingDelegation, "read", lambda *a, **k: {"F05": fake})
    before = counts(parent.env)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        parent.tasks.open(parent.ctx, request(), "call-1")
    assert counts(parent.env) == before


def test_a_delegation_withdrawn_after_opening_makes_the_child_run_not_current(delegated):
    result = delegated.tasks.open(delegated.ctx, request(), "call-1")
    child = child_context(delegated, result)
    assert delegated.sources.assert_current(child) is None
    write_policy(delegated.env, "F05", version=2, allowed=(), forbidden=(MARGIN,))
    with pytest.raises(PermissionDenied):
        delegated.sources.assert_current(child)
    [task] = rows(delegated.env, "SELECT * FROM agent_manager_derived_tasks")
    assert str(task["task_id"]) == result.task_id, "철회는 이미 쓴 증인을 지우지 않는다"


def test_a_withdrawal_in_progress_makes_the_opening_wait_and_then_refuse(delegated):
    """SEC-01: 철회가 확정되기 전에 업무를 열면 철회 뒤에 효과가 생긴다. 열기는 철회를 기다린다."""
    env = delegated.env
    started, release, failure = threading.Event(), threading.Event(), []
    tenant = env["access"].tenant_id

    def withdraw():
        try:
            with env["app"]() as conn, conn.transaction():
                GucTenantScope(tenant).apply(conn)
                with conn.cursor(row_factory=dict_row) as cur:
                    policy = create_delegation_policy_version(
                        policy_id=delegation_policy_stream_id(
                            tenant, DelegationScope.STORE_FEATURE, delegated.store, "F05"
                        ),
                        tenant_id=tenant,
                        scope_kind=DelegationScope.STORE_FEATURE,
                        store_id=delegated.store,
                        feature_id="F05",
                        version=2,
                        goal="철회",
                        thresholds=None,
                        digest_schedule=(),
                        escalation_chain=("owner",),
                        allowed_a0_actions=(),
                        a1_bundle_limits=None,
                        forbidden_actions=(MARGIN,),
                        retention_days=None,
                        effective_from=datetime.now(UTC) - timedelta(minutes=1),
                        expires_at=None,
                        created_by=env["access"].actor_id,
                        approved_by=env["access"].actor_id,
                        supersedes_version=1,
                    )
                    PostgresDelegationPolicyRepository.create_version_in_cursor(
                        cur,
                        policy,
                        expected_version=1,
                        idempotency_key=f"withdraw-{uuid4()}",
                        request_hash="e" * 64,
                    )
                    started.set()
                    release.wait(WAIT)
        except Exception as exc:  # noqa: BLE001 - 시험이 결과를 표로 읽는다
            failure.append(exc)

    outcome, opener_done = {}, threading.Event()

    def opener():
        try:
            outcome["result"] = delegated.tasks.open(delegated.ctx, request(), "call-1")
        except Exception as exc:  # noqa: BLE001
            outcome["error"] = exc
        finally:
            opener_done.set()

    withdrawer = threading.Thread(target=withdraw, daemon=True)
    withdrawer.start()
    assert started.wait(WAIT), failure
    threading.Thread(target=opener, daemon=True).start()
    assert not opener_done.wait(BLOCKED_FOR), "열기가 철회를 기다리지 않고 끝났다"
    release.set()
    withdrawer.join(WAIT)
    assert opener_done.wait(WAIT)
    assert not failure and "error" not in outcome, (failure, outcome)
    assert outcome["result"].refusal is DerivedTaskRefusal.PROHIBITED
    assert counts(env, ("agent_manager_derived_tasks",))["agent_manager_derived_tasks"] == 0


# ── 한 트랜잭션에서 함께 확정된다 ───────────────────────────────────────────────────────


def test_a_failure_while_opening_the_run_leaves_no_witness_case_or_wake(delegated, monkeypatch):
    before = counts(delegated.env)

    def broken(*args, **kwargs):
        raise RuntimeError("run creation failed")

    monkeypatch.setattr(delegated.tasks._runs, "_create_live_from_cursor", broken)
    with pytest.raises(RuntimeError):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


def test_a_wake_without_its_binding_is_refused_at_commit(delegated, monkeypatch):
    """증인, wake, 바인딩은 함께 있어야 한다. 바인딩 없이 wake만 남기려 하면 확정되지 않는다."""
    before = counts(delegated.env)
    monkeypatch.setattr(delegated.tasks, "_insert_binding", lambda *a, **k: None)
    with pytest.raises(psycopg.errors.ForeignKeyViolation, match="atomic witness and binding"):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


def test_a_binding_with_a_forged_source_hash_is_refused(delegated, monkeypatch):
    before = counts(delegated.env)
    monkeypatch.setattr(derived_module, "derived_origin_hash", lambda *a, **k: "f" * 64)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


# ── 부모 run이 현재일 때만 연다 ─────────────────────────────────────────────────────────


def test_a_parent_run_without_a_live_lease_cannot_open_a_task(delegated):
    delegated.env["admin"].execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 minute' WHERE run_id=%s",
        (delegated.run_id,),
    )
    before = counts(delegated.env)
    with pytest.raises(Exception) as error:
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert type(error.value).__name__ in {"VersionUnavailable", "PermissionDenied"}
    assert counts(delegated.env) == before


def test_a_stopped_parent_run_cannot_open_a_task(delegated):
    delegated.env["admin"].execute(
        "UPDATE graph_runs SET stop_requested_at=now(),stop_reason='owner_stop',"
        "stop_requested_by='owner',stop_requested_run_version=0 WHERE run_id=%s",
        (delegated.run_id,),
    )
    before = counts(delegated.env)
    with pytest.raises(Exception) as error:
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert type(error.value).__name__ in {"RunStopRequested", "PermissionDenied"}
    assert counts(delegated.env) == before


def test_a_witness_cannot_be_changed_or_deleted_after_it_is_written(delegated):
    delegated.tasks.open(delegated.ctx, request(), "call-1")
    admin = delegated.env["admin"]
    with pytest.raises(psycopg.errors.Error):
        admin.execute("UPDATE agent_manager_derived_tasks SET work_summary='바꿈'")
    with pytest.raises(psycopg.errors.Error):
        admin.execute("DELETE FROM agent_manager_derived_tasks")


# ── 응용 판단이 빠져도 데이터베이스가 부모 run과 정확한 자식 Case를 다시 확인한다 ─────────────


def skip_the_lease_check(monkeypatch):
    """응용 쪽의 임대 확인을 걷어 낸다. 남는 것은 데이터베이스 trigger뿐이다."""
    monkeypatch.setattr(
        PostgresManagerAgentMessages, "_require_lease", staticmethod(lambda *args: None)
    )


def test_the_database_refuses_a_parent_run_without_a_live_lease_even_if_the_application_skips_it(
    delegated, monkeypatch
):
    skip_the_lease_check(monkeypatch)
    delegated.env["admin"].execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 minute' WHERE run_id=%s",
        (delegated.run_id,),
    )
    before = counts(delegated.env)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


def test_the_database_refuses_a_stopped_parent_run_even_if_the_application_skips_it(
    delegated, monkeypatch
):
    skip_the_lease_check(monkeypatch)
    delegated.env["admin"].execute(
        "UPDATE graph_runs SET stop_requested_at=now(),stop_reason='owner_stop',"
        "stop_requested_by='owner',stop_requested_run_version=0 WHERE run_id=%s",
        (delegated.run_id,),
    )
    before = counts(delegated.env)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


def test_the_database_refuses_a_witness_whose_child_case_is_not_the_exact_derived_case(
    delegated, monkeypatch
):
    monkeypatch.setattr(
        derived_module, "derived_source_ref", lambda _task_id: f"derived-task:{uuid4()}"
    )
    before = counts(delegated.env)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="exact agent-owned child Case"):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


# ── wake, 바인딩, 증인의 열을 속이면 데이터베이스가 거부한다 ───────────────────────────────


def forging(monkeypatch, tasks, method, **changes):
    """실제 삽입 함수를 부르되 지정한 인자 하나만 속인다."""
    original = getattr(tasks, method)

    def forged(*args, **kwargs):
        return original(*changes_applied(method, args, kwargs, changes))

    monkeypatch.setattr(tasks, method, forged)


def changes_applied(method, args, kwargs, changes):
    names = {
        "_insert_wake": ("cur", "access", "wake", "child_case_id", "store_id", "digest"),
        "_insert_binding": (
            "cur",
            "access",
            "wake",
            "child",
            "task_id",
            "store_id",
            "business_date",
            "origin_hash",
        ),
    }[method]
    values = dict(zip(names, args, strict=False))
    values.update(kwargs)
    values.update(changes)
    return tuple(values[name] for name in names)


@pytest.mark.parametrize(
    "forgery",
    [
        {"digest": "e" * 64},
        {"store_id": str(uuid4())},
    ],
)
def test_the_database_refuses_a_forged_wake(delegated, monkeypatch, forgery):
    forging(monkeypatch, delegated.tasks, "_insert_wake", **forgery)
    before = counts(delegated.env)
    with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ForeignKeyViolation)):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


def test_the_database_refuses_a_wake_for_another_case(delegated, monkeypatch):
    forging(monkeypatch, delegated.tasks, "_insert_wake", child_case_id=delegated.parent_case_id)
    before = counts(delegated.env)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


def test_the_database_refuses_a_binding_with_another_business_date(delegated, monkeypatch):
    forging(
        monkeypatch,
        delegated.tasks,
        "_insert_binding",
        business_date=kst_date(datetime.now(UTC)) - timedelta(days=1),
    )
    before = counts(delegated.env)
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="exact witness and Case"):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


def test_the_database_refuses_a_binding_frozen_at_another_case_version(delegated, monkeypatch):
    original = delegated.tasks._insert_binding

    def forged(cur, access, wake, child, *rest):
        return original(
            cur,
            access,
            wake,
            SimpleNamespace(case_id=child.case_id, version=child.version + 1),
            *rest,
        )

    monkeypatch.setattr(delegated.tasks, "_insert_binding", forged)
    before = counts(delegated.env)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before


def test_the_database_refuses_a_witness_recorded_for_another_owner(delegated, monkeypatch):
    original = delegated.tasks._insert_witness

    def forged(cur, *, access, **kwargs):
        other = SimpleNamespace(tenant_id=access.tenant_id, actor_id=str(uuid4()), role=access.role)
        return original(cur, access=other, **kwargs)

    monkeypatch.setattr(delegated.tasks, "_insert_witness", forged)
    before = counts(delegated.env)
    with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.ForeignKeyViolation)):
        delegated.tasks.open(delegated.ctx, request(), "call-1")
    assert counts(delegated.env) == before
