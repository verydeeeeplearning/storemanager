"""/tick capability 전체 루프 e2e — Agent Kernel GREEN 게이트 (PLAN_38 F-D-4).

실 PG(graph_runs·approval_requests·graph_resumes·outbox) + 실 LangGraph(PostgresSaver durable) +
capability sensor 레지스트리 + ModelGateway(degraded provider) + 정책 게이트로 한 tick을 통과시킨다:
  (a) read tick   : EXECUTE_SYNC → 완료(park 0)·모델콜·authorize 발생
  (b) write tick  : propose → interrupt park(outbox 0) → 승인 → resume → outbox 정확히 1회
  (c) budget cap  : max_turns=1 → BUDGET_EXHAUSTED·act 0(거짓 completed 아님)
  (d) 회귀         : 기본 driver(레지스트리+게이트웨이)가 capability 그래프로 모델콜 발생(OODA 아님)
degraded provider라 토큰 실측이 아니라 "게이트·budget·모델콜이 실제 호출됨"을 단언한다(거짓 GREEN).
DB 미가용 시 graceful skip.
"""

import json
import os
import uuid
from dataclasses import replace

import pytest
from src.application.capability_tick import CapabilityTickService
from src.application.run_context import RunContextResolver
from src.domain.entities.core import Actor
from src.domain.interfaces.ports import Observation, ToolResult
from src.infrastructure.kernel.approval_reader import PostgresApprovalProcessor
from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.graph_driver import build_capability_driver
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity, make_model_usage, make_policy
from test.conftest import DB_TENANT_A
from test.fakes import FakeSensor

pytestmark = [pytest.mark.e2e_loop]

_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
)
_BUDGET = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 200_000,
    "max_output_tokens": 40_000,
    "max_cost_krw": 5_000,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}
_FALLBACK = FakeSensor(Observation(capability="", summary_ref="noop", signals={}))


class _Execution:
    supported_tools = ("check_manual_submission",)

    def execute(self, call, scope, *, context=None, decision=None):
        return ToolResult(call.tool_call_id, True, payload_ref="state:manual_checks:test")


class _Provider:
    """allowed_tools를 채운 PolicyProvider(StaticPolicyProvider는 deny-all이라 park 불가)."""

    def __init__(self, allowed_tools, budget_caps=None):
        self._allowed = allowed_tools
        self._budget = budget_caps or _BUDGET

    def snapshot_for(self, identity):
        return make_policy(
            tenant_id=identity.tenant_id,
            allowed_tools=self._allowed,
            provider_allowlist=("openai",),
            budget_caps=self._budget,
        )


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


def _seed_run(conn_factory, scope, capability: str, provider) -> str:
    run_id = str(uuid.uuid4())
    draft_identity = make_identity(
        tenant_id=scope.tenant_id,
        run_id=run_id,
        actor_id=str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"storeos:platform-service-account:{scope.tenant_id}",
            )
        ),
        auth_type="platform_service_account",
    )
    policy = provider.snapshot_for(draft_identity)
    identity = replace(
        draft_identity,
        model_name=policy.allowed_models[0],
        policy_version=policy.policy_version,
        tool_registry_version=policy.tool_registry_version,
        model_policy_version=policy.model_policy_version,
    )
    PostgresRunStateStore(conn_factory).create(identity, policy, scope, capability=capability)
    return run_id


def _driver(conn_factory, saver, model_counter, tool_policy):
    def provider_fn(payload):
        model_counter["n"] += 1
        candidates = payload["input"]["candidate_tools"]
        name = candidates[0]["name"] if candidates else "propose_x"
        arguments = {"check_id": "test"} if name == "check_manual_submission" else {}
        return json.dumps(
            {
                "action": "USE_TOOL",
                "tool_name": name,
                "arguments": arguments,
                "evidence_refs": [],
                "reason": "typed e2e decision",
                "uncertainty": "low",
            }
        )

    service = CapabilityTickService(
        sensor=_FALLBACK,
        model_gateway=StaticModelGateway(
            provider=lambda payload: (provider_fn(payload), make_model_usage()),
            provider_name="openai",
            model_name="claude",
        ),
        tool_policy=tool_policy,
    )
    ctx_resolver = RunContextResolver(run_store=PostgresRunStateStore(conn_factory))
    return build_capability_driver(
        service=service,
        ctx_resolver=ctx_resolver,
        conn_factory=conn_factory,
        checkpointer=saver,
        sensor_resolver=CapabilitySensorRegistry().resolve,
        tool_execution_registry=_Execution(),
    )


def _tick(driver, conn_factory, scope, worker):
    return run_tick(
        queue=PostgresRunQueue(conn_factory),
        run_store=PostgresRunStateStore(conn_factory),
        outbox=OutboxService(conn_factory),
        driver=driver,
        dispatcher=lambda ref: ref,
        scope=scope,
        worker_id=worker,
    )


def _status(pg_admin, run_id) -> str | None:
    # 행 부재 시 None — TypeError 대신 읽을 수 있는 assert diff를 남긴다(플레이크 포렌식).
    row = pg_admin.execute("SELECT status FROM graph_runs WHERE run_id = %s", (run_id,)).fetchone()
    return row["status"] if row else None


def _termination(pg_admin, run_id) -> str | None:
    row = pg_admin.execute(
        "SELECT termination_reason FROM graph_runs WHERE run_id = %s", (run_id,)
    ).fetchone()
    return row["termination_reason"] if row else None


def _outbox_count(pg_admin, run_id) -> int:
    return pg_admin.execute(
        "SELECT count(*) AS c FROM outbox WHERE idempotency_key = %s", (f"act:{run_id}",)
    ).fetchone()["c"]


def _approval_id(pg_admin, run_id) -> str:
    return str(
        pg_admin.execute(
            "SELECT id FROM approval_requests WHERE run_id = %s", (run_id,)
        ).fetchone()["id"]
    )


def _approver() -> Actor:
    return Actor(id=str(uuid.uuid4()), role="tenant", tenant_id=DB_TENANT_A)


def test_a_read_tick_completes_no_park(_seed, pg_admin, app_conn_factory, scope_a):
    counter = {"n": 0}
    tp = StaticToolPolicyGateway()
    provider = _Provider({"check_manual_submission": "R1"})
    run_id = _seed_run(app_conn_factory, scope_a, "exe01", provider)
    saver = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    assert saver.__class__.__name__ == "PostgresSaver"
    try:
        report = _tick(
            _driver(app_conn_factory, saver, counter, tp), app_conn_factory, scope_a, "w-read"
        )
    finally:
        saver.conn.close()
    assert run_id in report.completed  # 완료(park 0)
    assert _status(pg_admin, run_id) == "completed"
    assert counter["n"] >= 1  # 게이트 구동 모델콜 발생
    assert any(e["event"] == "authorize" for e in tp.audit)  # 정책 게이트 호출
    assert _outbox_count(pg_admin, run_id) == 0  # ③: read는 즉시 sync(외부 dispatch 0)


def test_b_write_tick_parks_then_resume_acts_once(_seed, pg_admin, app_conn_factory, scope_a):
    counter = {"n": 0}
    tp = StaticToolPolicyGateway()
    provider = _Provider({"propose_x": "R2"})
    run_id = _seed_run(app_conn_factory, scope_a, "mon03", provider)

    # ── tick 1: interrupt → WAITING_APPROVAL 주차(act 0) ──
    saver1 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        r1 = _tick(_driver(app_conn_factory, saver1, counter, tp), app_conn_factory, scope_a, "w1")
    finally:
        saver1.conn.close()
    # 미완료(gate). 실패 시 terminal 사유까지 남긴다 — completed 튜플만으론 진단 불가.
    assert r1.completed == (), (
        f"tick1은 park여야 하는데 terminal 전이됨: report={r1} "
        f"status={_status(pg_admin, run_id)} termination={_termination(pg_admin, run_id)}"
    )
    assert _status(pg_admin, run_id) == "waiting_approval"
    assert _outbox_count(pg_admin, run_id) == 0  # 승인 전 side-effect 0

    # ── 승인: 원자적 처리(⑤) — approval_requests='approved' + WAITING_APPROVAL→RESUMING ──
    PostgresApprovalProcessor(app_conn_factory).approve(
        _approval_id(pg_admin, run_id), scope_a, approver=_approver()
    )
    assert _status(pg_admin, run_id) == "resuming"

    # ── tick 2(새 saver/conn = 프로세스 재시작): durable resume → act 1회 → 완료 ──
    saver2 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        r2 = _tick(_driver(app_conn_factory, saver2, counter, tp), app_conn_factory, scope_a, "w2")
    finally:
        saver2.conn.close()
    assert run_id in r2.completed
    assert _status(pg_admin, run_id) == "completed"
    assert _outbox_count(pg_admin, run_id) == 1  # act 정확히 1회(멱등)


def test_c_budget_exhausted_tick_no_act(_seed, pg_admin, app_conn_factory, scope_a):
    counter = {"n": 0}
    tp = StaticToolPolicyGateway()
    provider = _Provider({"propose_x": "R2"}, budget_caps={**_BUDGET, "max_turns": 1})
    run_id = _seed_run(app_conn_factory, scope_a, "mon03", provider)
    saver = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        report = _tick(
            _driver(app_conn_factory, saver, counter, tp), app_conn_factory, scope_a, "w-budget"
        )
    finally:
        saver.conn.close()
    assert run_id in report.completed  # 종료(done)
    assert _outbox_count(pg_admin, run_id) == 0  # act 0(승인/실행 미도달)
    assert _termination(pg_admin, run_id) == "budget_exhausted"  # 거짓 completed 아님
    assert _status(pg_admin, run_id) == "budget_exhausted"  # status도 정합(거짓 completed 방지)


def test_d_default_driver_runs_capability_graph_with_model_call(
    _seed, pg_admin, app_conn_factory, scope_a
):
    # 기본 driver 모사(레지스트리 + StaticPolicyProvider deny-all). mon03 run이 capability 그래프로
    # 모델콜을 발생시키고(no-op OODA 아님), deny-all이라 DENY→act 0으로 완료된다.
    counter = {"n": 0}
    provider = StaticPolicyProvider(provider_allowlist=("openai",))
    run_id = _seed_run(app_conn_factory, scope_a, "mon03", provider)
    saver = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        driver = _driver(app_conn_factory, saver, counter, StaticToolPolicyGateway())
        report = _tick(driver, app_conn_factory, scope_a, "w-default")
    finally:
        saver.conn.close()
    assert counter["n"] >= 1  # capability 그래프 모델콜 발생(OODA placeholder 아님)
    assert run_id in report.completed  # deny-all → DENY → act 0 → terminal
    assert _termination(pg_admin, run_id) == "policy_denied"
    assert _status(pg_admin, run_id) == "policy_denied"
    assert _outbox_count(pg_admin, run_id) == 0  # DENY → side-effect 0
