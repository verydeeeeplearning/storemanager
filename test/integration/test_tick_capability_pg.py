"""capability 그래프 크로스-tick durable HITL — 프로세스 재시작 resume (PLAN_38 F-D-4).

test_tick_durable_hitl(OODA hitl 그래프)의 capability 그래프 판. 실 PostgresSaver로:
  tick N    : propose → interrupt → WAITING_APPROVAL 주차(act 0)
  (미승인)   : 다음 tick은 재구동 0(WAITING_APPROVAL claim 제외 — durable interrupt 보존)
  (승인)     : approval_requests='approved' + WAITING_APPROVAL→RESUMING
  tick N+1  : 새 saver/conn(프로세스 재시작)이 PG durable checkpoint에서 resume → act 1회 → 완료
DB 미가용 시 graceful skip.
"""

import json
import os
import uuid

import pytest
from src.application.capability_tick import CapabilityTickService
from src.application.run_context import RunContextResolver
from src.domain.entities.core import Actor
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import Observation
from src.infrastructure.kernel.approval_reader import PostgresApprovalProcessor
from src.infrastructure.kernel.capability_sensors import CapabilitySensorRegistry
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.graph_driver import build_capability_driver
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity, make_model_usage, make_policy
from test.conftest import DB_TENANT_A
from test.fakes import FakeSensor

pytestmark = pytest.mark.integration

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


class _Provider:
    def __init__(self, snapshot_hash="h1"):
        self.snapshot_hash = snapshot_hash
        self.calls = 0

    def snapshot_for(self, identity):
        self.calls += 1
        return make_policy(
            tenant_id=identity.tenant_id,
            allowed_tools={"propose_x": "R2"},
            provider_allowlist=("openai",),
            budget_caps=_BUDGET,
            snapshot_hash=self.snapshot_hash,
        )


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


def _create_run(conn_factory, scope, *, snapshot_hash="h1"):
    run_id = str(uuid.uuid4())
    identity = make_identity(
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
    provider = _Provider(snapshot_hash=snapshot_hash)
    policy = provider.snapshot_for(identity)
    PostgresRunStateStore(conn_factory).create(identity, policy, scope, capability="mon03")
    return run_id, provider


def _tick(conn_factory, scope, saver, worker, *, prepared_decision_resolver=None):
    # 매 tick 새 saver/queue/store = 프로세스 재시작 모사. durability는 Postgres에만.
    service = CapabilityTickService(
        sensor=FakeSensor(Observation(capability="", summary_ref="noop", signals={})),
        model_gateway=StaticModelGateway(
            provider=lambda payload: (
                json.dumps(
                    {
                        "action": "USE_TOOL",
                        "tool_name": payload["input"]["candidate_tools"][0]["name"],
                        "arguments": {},
                        "evidence_refs": [],
                        "reason": "typed test decision",
                        "uncertainty": "low",
                    }
                ),
                make_model_usage(),
            ),
            provider_name="openai",
            model_name="claude",
        ),
        tool_policy=StaticToolPolicyGateway(),
    )
    driver = build_capability_driver(
        service=service,
        ctx_resolver=RunContextResolver(run_store=PostgresRunStateStore(conn_factory)),
        conn_factory=conn_factory,
        checkpointer=saver,
        sensor_resolver=CapabilitySensorRegistry().resolve,
        prepared_decision_resolver=prepared_decision_resolver,
    )
    return run_tick(
        queue=PostgresRunQueue(conn_factory),
        run_store=PostgresRunStateStore(conn_factory),
        outbox=OutboxService(conn_factory),
        driver=driver,
        dispatcher=lambda ref: ref,
        scope=scope,
        worker_id=worker,
    )


def _status(pg_admin, run_id) -> str:
    return pg_admin.execute(
        "SELECT status FROM graph_runs WHERE run_id = %s", (run_id,)
    ).fetchone()["status"]


def _outbox(pg_admin, run_id) -> int:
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


def test_capability_durable_resume_across_fresh_instances(
    _seed, pg_admin, app_conn_factory, scope_a
):
    run_id, _provider = _create_run(app_conn_factory, scope_a)

    # ── tick N(인스턴스 #1): interrupt → 주차 ──
    saver1 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    assert saver1.__class__.__name__ == "PostgresSaver"
    try:
        r1 = _tick(app_conn_factory, scope_a, saver1, "w1")
    finally:
        saver1.conn.close()
    assert r1.completed == ()
    assert _status(pg_admin, run_id) == "waiting_approval"
    assert _outbox(pg_admin, run_id) == 0

    # ── 미승인 동안 다음 tick 재구동 0(WAITING_APPROVAL claim 제외) ──
    saver_mid = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        r_mid = _tick(app_conn_factory, scope_a, saver_mid, "w-mid")
    finally:
        saver_mid.conn.close()
    assert r_mid.advanced == ()  # 재invoke 없음(durable interrupt 보존)
    assert _status(pg_admin, run_id) == "waiting_approval"
    assert _outbox(pg_admin, run_id) == 0

    # ── 승인: 원자적 처리(⑤) — approval='approved' + WAITING_APPROVAL→RESUMING ──
    PostgresApprovalProcessor(app_conn_factory).approve(
        _approval_id(pg_admin, run_id), scope_a, approver=_approver()
    )
    assert _status(pg_admin, run_id) == "resuming"

    # ── tick N+1(인스턴스 #2, 새 saver/conn): durable resume → act 1회 → 완료 ──
    saver2 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        r2 = _tick(app_conn_factory, scope_a, saver2, "w2")
    finally:
        saver2.conn.close()
    assert run_id in r2.completed
    assert _status(pg_admin, run_id) == "completed"
    assert _outbox(pg_admin, run_id) == 1  # act 정확히 1회(durable resume 후)


def test_prepared_decision_resolver_failure_never_reports_completed(
    _seed, pg_admin, app_conn_factory, scope_a
):
    """resolver 예외(만료된 준비 등)는 run을 조용히 'completed'로 만들지 않는다.

    기대 경로: _decide 예외 → safe_graph_node 정규화 → checkpoint 실패 task →
    DriveOutcome(termination_reason='failed') → queue.complete가 status='failed' 기록.
    side-effect(outbox)는 0이어야 한다.
    """
    run_id, _provider = _create_run(app_conn_factory, scope_a)

    def _raising_resolver(ctx, scope):
        raise InvalidValue("schedule approval preparation expired before staging")

    saver = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        _tick(
            app_conn_factory,
            scope_a,
            saver,
            "w-resolver-fail",
            prepared_decision_resolver=_raising_resolver,
        )
    finally:
        saver.conn.close()

    row = pg_admin.execute(
        "SELECT status, termination_reason FROM graph_runs WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert row["status"] == "failed", f"fail-open: run terminal state was {row!r}"
    assert row["termination_reason"] == "failed"
    assert _outbox(pg_admin, run_id) == 0


def test_capability_resume_reuses_pinned_policy(_seed, pg_admin, app_conn_factory, scope_a):
    # preview 시점 H1은 run에 고정된다. registry 객체가 H2로 바뀌어도 resume은 재조회하지 않는다.
    run_id, provider = _create_run(app_conn_factory, scope_a, snapshot_hash="H1")

    # ── tick 1: decide가 H1 pin → park ──
    saver1 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        r1 = _tick(app_conn_factory, scope_a, saver1, "d1")
    finally:
        saver1.conn.close()
    assert r1.completed == ()
    assert _status(pg_admin, run_id) == "waiting_approval"

    # ── live registry 후보가 H1→H2로 바뀌어도 frozen run은 재조회하지 않음 + 승인 ──
    provider.snapshot_hash = "H2"
    PostgresApprovalProcessor(app_conn_factory).approve(
        _approval_id(pg_admin, run_id), scope_a, approver=_approver()
    )

    # ── tick 2: 저장된 H1로 durable resume → 정상 집행 ──
    saver2 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        r2 = _tick(app_conn_factory, scope_a, saver2, "d2")
    finally:
        saver2.conn.close()
    assert run_id in r2.completed  # done(terminal)
    assert _status(pg_admin, run_id) == "completed"
    assert _outbox(pg_admin, run_id) == 1  # 승인 트랜잭션의 bound outbox 감사 행
    assert provider.calls == 1  # run 생성 시에만 조회; resume 재조회 0
