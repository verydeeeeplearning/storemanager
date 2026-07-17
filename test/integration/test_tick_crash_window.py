"""INV-1 크래시창 멱등 — invoke commit 후 queue.complete 전 사망→재tick (PLAN_38 F-D-4).

graph.invoke가 체크포인트를 커밋한 뒤 queue.complete 전에 죽으면, lease 만료 후 다음 tick이
그 run을 재claim한다. INV-1 수정 전 drive()는 `get_state().next`만 봐서 completed run(next==())을
never-run으로 오인해 **재invoke**했다(중복 유료 모델콜·act 재시도).

이 테스트는 실 PostgresSaver durable 체크포인트로 크래시창을 재현해, 재claim된 completed run이
재invoke되지 않음을 단언한다: 모델콜 count==1(중복 0)·outbox 1행(멱등). PG 미가용 시 skip.
"""

import json
import os
import uuid

import pytest
from src.application.capability_tick import CapabilityTickService
from src.application.run_context import RunContextResolver
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.graph_driver import build_capability_driver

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
# 실제 server registry의 PEO-02 R2 인앱 알림 도구. 모델은 factual observation을 보고
# typed decision을 만들며 category/risk/schema는 registry가 복원한다.
_TOOL_NAME = "notify_attendance"
_OBS_SIGNALS = {"source": "state:attendance", "row_count": "1"}


class _Provider:
    """allowed_tools를 채운 PolicyProvider(StaticPolicyProvider는 deny-all)."""

    def __init__(self, allowed_tools):
        self._allowed = allowed_tools

    def snapshot_for(self, identity):
        return make_policy(
            tenant_id=identity.tenant_id,
            allowed_tools=self._allowed,
            provider_allowlist=("openai",),
            budget_caps=_BUDGET,
        )


def _service(model_counter):
    def provider(_payload):
        model_counter["n"] += 1
        return json.dumps(
            {
                "action": "USE_TOOL",
                "tool_name": _TOOL_NAME,
                "arguments": {"session_id": "session-1"},
                "evidence_refs": [],
                "reason": "attendance notification is due",
                "uncertainty": "low",
            }
        )

    return CapabilityTickService(
        sensor=FakeSensor(_obs()),
        model_gateway=StaticModelGateway(
            provider=lambda payload: (provider(payload), make_model_usage()),
            provider_name="openai",
            model_name="claude",
        ),
        tool_policy=StaticToolPolicyGateway(),
    )


def _obs():
    from src.domain.interfaces.ports import Observation

    return Observation(
        capability="peo02",
        summary_ref="state:peo02-attendance",
        signals=_OBS_SIGNALS,
    )


def _driver(service, conn_factory, saver):
    ctx_resolver = RunContextResolver(run_store=PostgresRunStateStore(conn_factory))
    return build_capability_driver(
        service=service, ctx_resolver=ctx_resolver, conn_factory=conn_factory, checkpointer=saver
    )


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


def test_crash_after_invoke_before_complete_no_duplicate_on_retick(
    _seed, pg_admin, app_conn_factory, scope_a
):
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        actor_id=str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"storeos:platform-service-account:{DB_TENANT_A}",
            )
        ),
        auth_type="platform_service_account",
    )
    policy = _Provider({_TOOL_NAME: "R2"}).snapshot_for(identity)
    PostgresRunStateStore(app_conn_factory).create(
        identity, policy, scope_a, status=RunStatus.RUNNING, capability="peo02"
    )
    counter = {"n": 0}
    service = _service(counter)
    queue = PostgresRunQueue(app_conn_factory)

    # ── tick 1(인스턴스 #1): claim → drive(graph invoke = COMPLETED 체크포인트 영속) → 크래시 ──
    saver1 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    assert saver1.__class__.__name__ == "PostgresSaver"  # 실 durable 경로
    try:
        claimed1 = queue.claim_due("w1", scope_a)
        assert len(claimed1) == 1
        driver1 = _driver(service, app_conn_factory, saver1)
        out1 = driver1(claimed1[0], scope_a)
        assert out1.done is True  # graph 완료(COMPLETED 체크포인트 커밋)
        assert out1.termination_reason == "completed", out1
        # ★ 크래시 시뮬: queue.complete 미호출(프로세스 사망). status는 'running' 유지(claim 가능).
    finally:
        saver1.conn.close()
    assert counter["n"] == 1  # 모델콜 1회
    _outbox = pg_admin.execute(
        "SELECT count(*) AS c FROM outbox WHERE idempotency_key = %s", (f"act:{run_id}",)
    ).fetchone()["c"]
    assert _outbox == 1  # act side-effect 1행

    # lease 만료 → 다음 tick이 재claim 가능
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at = now() - interval '1 min' WHERE run_id = %s",
        (run_id,),
    )

    # ── tick 2(인스턴스 #2, 새 saver/conn = 프로세스 재시작): 재claim → drive ──
    saver2 = build_graph_checkpointer(_ADMIN_DSN, run_setup=True)
    try:
        claimed2 = queue.claim_due("w2", scope_a)
        assert len(claimed2) == 1  # 크래시창 — lease 만료로 재claim
        out2 = _driver(service, app_conn_factory, saver2)(claimed2[0], scope_a)
        assert out2.done is True  # INV-1: 멱등 done(재invoke 없음)
    finally:
        saver2.conn.close()

    # ★ INV-1 핵심: completed run 재claim 시 재invoke 0 → 중복 유료 모델콜 0
    assert counter["n"] == 1
    _outbox2 = pg_admin.execute(
        "SELECT count(*) AS c FROM outbox WHERE idempotency_key = %s", (f"act:{run_id}",)
    ).fetchone()["c"]
    assert _outbox2 == 1  # side-effect 여전히 1행(멱등)
