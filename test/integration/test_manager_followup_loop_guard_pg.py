"""P71 loop: 같은 Case 의 후속 확인이 진척 없이 스스로를 다시 예약하는 고리를 끊는다.

## 결함

매니저 후속 run 은 `schedule_check` 로 다음 확인을 예약하고, 그 약속이 되면 새 run 이 열린다.
이 고리의 상한은 보존 기간(최대 1년)과 최소 간격(300초)뿐이었다. 기존의 같은 행동 반복 규칙은
'연속 3번 같은 서명'만 보므로, 후속 run 이 매번 `읽기 -> 대기` 두 행동을 하면 서명이
번갈아 나와서 영원히 잡히지 않는다.

## 이 파일이 재는 것

- 같은 Case 에서 서명 순서가 똑같은 후속 run 이 24시간 안에 3번 이어지면 세 번째 `schedule_check` 는
  예약을 만들지 않고 사람 인계(`NEEDS_TAKEOVER`)로 끝난다. 매 run 이 두 행동으로 번갈아도 잡힌다.
- 입력이 달라졌거나(서명이 다름), 간격이 24시간을 넘으면(하루 1번 확인) 막지 않는다.
- 서명이 달라도 24시간 안에 후속 확인이 48번에 닿으면 사람 인계로 끝난다.
- 인계 이유는 영수증과 감사 기록에 남는다.

과거 run 의 이력은 관리자 연결로 직접 심는다. 후속 run 을 실제로 열려면 약속 시각을
300초 이상 기다려야 하기 때문이다. 심는 동안만 해당 표의 사용자 트리거(결속 검사)를 끈다.
현재 run 의 선택은 실제 `choose()` 가 남긴 행이고, 과거 run 은 그 행을 복사한 것이다.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from src.application.run_context import RunContextResolver
from src.application.use_cases.manager_agent_action_choices import ManagerAgentActionChoices
from src.application.use_cases.manager_agent_followups import ManagerAgentFollowups
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import DomainError
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.manager_operational_runner import ManagerAgentOperationalGraphRunner
from src.infrastructure.agents.middleware.manager_operational_terminal import (
    OperationalTerminalMiddleware,
)
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.tools.manager_case_followups import build_manager_case_tools
from src.infrastructure.composition.manager_agent import _record_loop_guard_block
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import ClaimedRun
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
from src.infrastructure.kernel.tool_quota import PostgresToolQuotaEnforcer
from src.infrastructure.persistence.manager_agent_action_choices import (
    PostgresManagerAgentActionChoices,
)
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import count
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups
from test.support.models import ScriptedChatModel, final_message

pytestmark = [pytest.mark.integration, pytest.mark.security]

READ = "manager_grant_context"
WAIT = "schedule_check"
CHOICES = "agent_manager_action_choices"
RECEIPTS = "agent_manager_case_tool_receipts"


def _due() -> datetime:
    return datetime.now(UTC) + timedelta(hours=2)


@contextmanager
def _seeding(value):
    """과거 이력을 심는 동안만 결속 트리거를 끈다. 끝나면 반드시 되돌린다."""
    admin = value["env"]["admin"]
    for table in (CHOICES, RECEIPTS):
        admin.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
    try:
        yield
    finally:
        for table in (CHOICES, RECEIPTS):
            admin.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")


def _completed_run(value) -> str:
    run_id = str(uuid4())
    value["env"]["admin"].execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) "
        "VALUES (%s,%s,0,'completed')",
        (run_id, value["context"].identity.tenant_id),
    )
    return run_id


def _choose(value, number: int, tool: str, **arguments):
    repository = PostgresManagerAgentActionChoices(value["env"]["app"], followups=value["tools"])
    return repository.choose(
        value["context"],
        tool_name=tool,
        selection_id=f"loop-sel-{number}",
        tool_call_id=f"loop-call-{number}",
        arguments=arguments,
    )


def _copy_current_run(value, *, hours_ago: float, different_input: bool = False) -> str:
    """현재 run 의 선택 행을 과거 run 으로 복사한다. `different_input` 이면 첫 서명을 바꾼다."""
    admin, ctx = value["env"]["admin"], value["context"]
    rows = admin.execute(
        f"SELECT * FROM {CHOICES} WHERE run_id=%s ORDER BY sequence", (ctx.identity.run_id,)
    ).fetchall()
    assert rows, "the current run must have made real choices first"
    run_id = _completed_run(value)
    started = datetime.now(UTC) - timedelta(hours=hours_ago)
    for index, row in enumerate(rows):
        signature_hash = row["signature_hash"]
        if different_input and index == 0:
            signature_hash = sha256(uuid4().bytes).hexdigest()
        admin.execute(
            f"INSERT INTO {CHOICES}(tenant_id,choice_id,store_id,case_id,run_id,selection_id,"
            "tool_call_id,tool_name,acting_for_actor_id,acting_for_role,case_version,signature,"
            "signature_hash,request_hash,handed_over,producer_run_version,producer_lease_owner,"
            "created_at,expires_at,retention_policy_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,false,0,'seed',%s,%s,%s)",
            (
                row["tenant_id"],
                str(uuid4()),
                row["store_id"],
                row["case_id"],
                run_id,
                row["selection_id"],
                row["tool_call_id"],
                row["tool_name"],
                row["acting_for_actor_id"],
                row["acting_for_role"],
                row["case_version"],
                _as_json(row["signature"]),
                signature_hash,
                sha256(f"{run_id}:{index}".encode()).hexdigest(),
                started + timedelta(seconds=index),
                row["expires_at"],
                row["retention_policy_ref"],
            ),
        )
    return run_id


def _as_json(value):
    from psycopg.types.json import Jsonb

    return Jsonb(value)


def _seed_schedule_checks(value, how_many: int, *, within_hours: float = 20) -> None:
    """24시간 안에 실행된 `schedule_check` 영수증 `how_many` 개."""
    admin, ctx = value["env"]["admin"], value["context"]
    case = value["cases"].load(value["case_id"], value["scope"], store_id=ctx.identity.store_id)
    for index in range(how_many):
        run_id = _completed_run(value)
        created = datetime.now(UTC) - timedelta(hours=within_hours) + timedelta(minutes=index * 10)
        admin.execute(
            f"INSERT INTO {RECEIPTS}(tenant_id,receipt_id,run_id,tool_call_id,case_id,store_id,"
            "acting_for_actor_id,acting_for_role,before_version,after_version,action,args_sha256,"
            "result_ref,terminal,producer_run_version,producer_lease_owner,result_case,"
            "created_at,expires_at,retention_policy_ref) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'schedule_check',%s,%s,false,0,'seed',"
            "'{}'::jsonb,%s,%s,'retention:seed')",
            (
                ctx.identity.tenant_id,
                str(uuid4()),
                run_id,
                f"seed-wait-{index}",
                value["case_id"],
                ctx.identity.store_id,
                ctx.identity.caller_actor_id,
                ctx.identity.authority_context["acting_for_role"],
                case.version + 1000 + index,
                case.version + 1001 + index,
                sha256(f"seed-{index}".encode()).hexdigest(),
                f"wakeup:{uuid4()}",
                created,
                datetime.now(UTC) + timedelta(days=30),
            ),
        )


def _wait_choices(value) -> None:
    """현재 run 이 실제로 `읽기 -> 대기` 를 고른다. 이 두 행이 현재 run 의 서명 순서열이다."""
    assert not _choose(value, 1, READ).handed_over
    assert not _choose(value, 2, WAIT, due_at=_due().isoformat()).handed_over


def _schedule(value):
    return value["tools"].schedule_check(value["context"], value["case_id"], _due(), "loop-call-2")


def test_three_identical_followup_runs_in_a_day_end_in_a_human_handover(followup_env):
    value, ctx = followup_env, followup_env["context"]
    _wait_choices(value)
    with _seeding(value):
        _copy_current_run(value, hours_ago=9)
        _copy_current_run(value, hours_ago=4)

    with pytest.raises(DomainError) as stopped:
        _schedule(value)

    assert getattr(stopped.value, "reason_code", None) == "repeated_followup"
    receipt = value["tools"].terminal_receipt(ctx)
    assert receipt.action == "handover" and receipt.own_run_stop
    assert receipt.tool_call_id.startswith("repeated-followup:")
    case = value["cases"].load(value["case_id"], value["scope"], store_id=ctx.identity.store_id)
    assert case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
    assert count(value, "agent_wakeup_commitments", "status='active'") == 0
    assert count(value, RECEIPTS, "action='schedule_check' AND tool_call_id='loop-call-2'") == 0
    audit = (
        value["env"]["admin"]
        .execute("SELECT diff_ref FROM audit_log WHERE action='manager.agent.handover'")
        .fetchall()
    )
    assert any("repeated_followup" in str(row["diff_ref"]) for row in audit)


def test_followups_whose_input_changed_are_not_a_loop(followup_env):
    value = followup_env
    _wait_choices(value)
    with _seeding(value):
        _copy_current_run(value, hours_ago=9, different_input=True)
        _copy_current_run(value, hours_ago=4)

    commitment = _schedule(value)

    assert commitment.due_at is not None
    assert count(value, "agent_wakeup_commitments", "status='active'") == 1
    assert count(value, RECEIPTS, "action='handover'") == 0


def test_a_daily_cadence_is_not_a_loop(followup_env):
    value = followup_env
    _wait_choices(value)
    with _seeding(value):
        _copy_current_run(value, hours_ago=50)
        _copy_current_run(value, hours_ago=26)

    assert _schedule(value).due_at is not None
    assert count(value, RECEIPTS, "action='handover'") == 0


def test_48_followup_checks_in_a_day_end_in_a_human_handover(followup_env):
    value, ctx = followup_env, followup_env["context"]
    with _seeding(value):
        _seed_schedule_checks(value, 48)

    with pytest.raises(DomainError) as stopped:
        _schedule(value)

    assert getattr(stopped.value, "reason_code", None) == "followup_rate"
    receipt = value["tools"].terminal_receipt(ctx)
    assert receipt.tool_call_id.startswith("followup-rate:") and receipt.own_run_stop


def test_the_48th_followup_check_in_a_day_is_still_allowed(followup_env):
    value = followup_env
    with _seeding(value):
        _seed_schedule_checks(value, 47)

    assert _schedule(value).due_at is not None
    assert count(value, RECEIPTS, "action='handover'") == 0


def test_followup_checks_older_than_a_day_do_not_count(followup_env):
    value = followup_env
    with _seeding(value):
        _seed_schedule_checks(value, 60, within_hours=70)

    assert _schedule(value).due_at is not None


def test_a_looping_followup_ends_the_whole_run_through_the_real_graph(followup_env):
    """모델이 `schedule_check` 를 부르면 고리 판정 -> 인계 -> 그래프 END 까지 한 줄로 이어진다."""
    value, context = followup_env, followup_env["context"]
    scope, admin, app = value["scope"], value["env"]["admin"], value["env"]["app"]
    with _seeding(value):
        _seed_schedule_checks(value, 48)
    resolver = RunContextResolver(
        run_store=PostgresRunStateStore(app), staged_admission=frozenset({"mgr01"})
    )
    choices = ManagerAgentActionChoices(
        PostgresManagerAgentActionChoices(app, followups=value["tools"])
    )
    setup = build_graph_checkpointer(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
        ),
        require_durable=True,
        run_setup=True,
    )
    setup.conn.close()
    savers: list = []
    model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                id="saved-loop-choice",
                tool_calls=[
                    {
                        "name": "schedule_check",
                        "args": {"due_at": _due().isoformat()},
                        "id": "loop-graph-call",
                    }
                ],
            ),
            final_message("추가 provider 호출 금지"),
        ]
    )

    def resolve(claim, current_scope):
        return resolver.resolve(
            claim.run_id,
            current_scope,
            lease_owner=claim.lease_owner,
            run_version=claim.run_version,
        )

    def active(ctx):
        assert (
            resolve(
                ClaimedRun(ctx.identity.run_id, ctx.run_version, "running", ctx.lease_owner), scope
            )
            == ctx
        )

    def factory(ctx, guard, probe):
        saver = build_graph_checkpointer(
            os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos"),
            tenant_id=scope.tenant_id,
            require_durable=True,
            run_setup=False,
        )
        savers.append(saver)
        service = ManagerAgentFollowups(
            value["tools"], assert_current=value["sources"].assert_current
        )
        tools = build_manager_case_tools(service, context=ctx)

        def choose(name, arguments, selection_id, call_id):
            outcome = choices.choose(
                ctx,
                tool_name=name,
                arguments=arguments,
                selection_id=selection_id,
                tool_call_id=call_id,
            )
            return (
                {"status": "needs_takeover", "result_ref": outcome.result_ref}
                if outcome.handed_over
                else None
            )

        policy = StaticToolPolicyGateway(
            quota=PostgresToolQuotaEnforcer(app),
            audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app)),
        )
        return create_agent(
            model=model,
            tools=[tool for tool in tools if tool.name == "schedule_check"],
            context_schema=StoreOsContext,
            middleware=[
                OperationalTerminalMiddleware(probe),
                RunAuthorityMiddleware(assert_runnable=guard),
                ManagerServiceToolMiddleware(ctx=ctx, gateway=policy, authorized_choice=choose),
            ],
            checkpointer=saver,
        )

    runner = ManagerAgentOperationalGraphRunner(
        graph_factory=factory,
        resolve_context=resolve,
        runtime_context_for=lambda ctx: StoreOsContext(StoreId(ctx.identity.store_id)),
        operational_sources=value["sources"],
        followups=value["tools"],
        output=SimpleNamespace(
            prior_output=lambda _: None,
            publish_final=lambda *_: pytest.fail("handover output republished"),
        ),
        assert_run_lease=active,
        deadline_monotonic=lambda: 900,
        now_monotonic=lambda: 0,
    )
    claim = ClaimedRun(context.identity.run_id, context.run_version, "running", context.lease_owner)
    try:
        result = runner(claim, scope)
        assert result.done and result.termination_reason == "cancelled"
        assert len(model.calls) == 1
        receipt = value["tools"].terminal_receipt(context)
        assert receipt and receipt.action == "handover" and receipt.own_run_stop
        assert receipt.tool_call_id.startswith("followup-rate:")
        recorded: list = []
        tracer = SimpleNamespace(
            record_guarded=lambda ctx, name, key, **kw: recorded.append((name, key, kw))
        )
        _record_loop_guard_block(
            tracer, SimpleNamespace(followups=value["tools"]), context, "run-x"
        )
        assert recorded == [
            (
                "guardrail.block",
                "agent:run:run-x:loop-guard",
                {
                    "payload_ref": "loop-guard:followup_rate",
                    "termination_reason": "budget_exhausted",
                },
            )
        ], "한도로 멈춘 이유가 trace 의 guardrail.block 으로 보여야 한다"
        waits = "action='schedule_check' AND tool_call_id='loop-graph-call'"
        assert count(value, RECEIPTS, waits) == 0
        assert count(value, "agent_wakeup_commitments", "status='active'") == 0
        case = value["cases"].load(
            value["case_id"], value["scope"], store_id=context.identity.store_id
        )
        assert case.lifecycle is CaseLifecycle.NEEDS_TAKEOVER
        audited = admin.execute(
            "SELECT count(*) AS n FROM audit_log WHERE action='manager.agent.handover' "
            "AND diff_ref LIKE '%followup_rate%'"
        ).fetchone()["n"]
        assert audited == 1
    finally:
        for saver in savers:
            if not saver.conn.closed:
                saver.conn.close()
