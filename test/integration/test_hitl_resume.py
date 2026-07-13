"""gate interrupt() → resume로 재개 + 프로세스 재시작 후 thread_id로 durable resume.

PLAN: PLAN_01 Phase 4 · SPEC §3.2 · 진단 A-2
GREEN: write tool은 gate에서 WAITING_APPROVAL로 중단(side-effect 0). 새 orchestrator
인스턴스(+새 커넥션 = 프로세스 재시작 모사)가 Postgres에 영속된 run을 적재해 승인 후 재개한다.
resume nonce는 정확히 한 번만 소비(중복 재개 차단). DB 미가용 시 graceful skip.
"""

import uuid

import pytest
from src.application.kernel import KernelOrchestrator
from src.domain.errors import ExecutorRequired, IllegalTransition
from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_state_store import (
    PostgresRunStateStore,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_identity, make_policy, make_tool_call

pytestmark = [pytest.mark.integration]


def test_hitl_interrupt_then_resume(seed_tenants, make_approval, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    run_id = str(uuid.uuid4())
    nonce = "nonce-hitl-1"
    identity = make_identity(tenant_id=tenant, run_id=run_id)
    policy = make_policy(tenant_id=tenant, allowed_tools={"propose_manual": "R2"})
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope)
    appr = make_approval(tenant, idem="hitl-1", run_id=run_id)
    write_call = make_tool_call(
        "propose_manual", category="propose", tier=ActionRiskTier.R2, identity=identity
    )

    # instance #1: write tool → gate에서 WAITING_APPROVAL로 중단, side-effect 0.
    k1 = KernelOrchestrator(PostgresRunStateStore(app_conn_factory), StaticToolPolicyGateway())
    out = k1.run(
        identity=identity,
        scope=scope,
        policy=policy,
        tool_call=write_call,
        approval_request_id=appr,
        resume_nonce=nonce,
        executor=lambda: "must-not-run",
    )
    assert out.status == "waiting_approval"
    assert out.interrupt is not None
    assert out.interrupt.approval_request_id == appr
    assert out.side_effects == ()

    # instance #2(프로세스 재시작 모사): fresh orchestrator + fresh conn.
    # 상태는 Postgres에서만 적재된다(메모리 공유 없음 = durable resume).
    k2 = KernelOrchestrator(PostgresRunStateStore(app_conn_factory), StaticToolPolicyGateway())
    resumed = k2.resume(
        run_id=run_id,
        scope=scope,
        approved=True,
        approval_request_id=appr,
        resume_nonce=nonce,
        executor=lambda: "sent:1",
    )
    assert resumed.status == "completed"
    assert resumed.side_effects == ("sent:1",)  # 승인 후에만 side-effect 실행

    # 완료된 run의 중복 resume은 nonce 재소비 전 terminal 상태에서 거부된다.
    with pytest.raises(IllegalTransition):
        k2.resume(
            run_id=run_id,
            scope=scope,
            approved=True,
            approval_request_id=appr,
            resume_nonce=nonce,
            executor=lambda: "sent:2",
        )


def test_hitl_reject_terminates_without_side_effect(seed_tenants, make_approval, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=tenant, run_id=run_id)
    policy = make_policy(tenant_id=tenant, allowed_tools={"propose_manual": "R2"})
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope)
    appr = make_approval(tenant, idem="hitl-rej", run_id=run_id)
    write_call = make_tool_call(
        "propose_manual", category="propose", tier=ActionRiskTier.R2, identity=identity
    )
    k = KernelOrchestrator(PostgresRunStateStore(app_conn_factory), StaticToolPolicyGateway())
    k.run(
        identity=identity,
        scope=scope,
        policy=policy,
        tool_call=write_call,
        approval_request_id=appr,
        resume_nonce="nonce-rej",
        executor=lambda: "x",
    )
    rejected = k.resume(
        run_id=run_id,
        scope=scope,
        approved=False,
        approval_request_id=appr,
        resume_nonce="nonce-rej",
    )
    assert rejected.status == "approval_rejected"
    assert rejected.side_effects == ()


def test_approved_resume_without_executor_does_not_consume_nonce(
    seed_tenants, make_approval, app_conn_factory
):
    tenant = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant)
    run_id = str(uuid.uuid4())
    nonce = "nonce-missing-exec"
    identity = make_identity(tenant_id=tenant, run_id=run_id)
    policy = make_policy(tenant_id=tenant, allowed_tools={"propose_manual": "R2"})
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope)
    appr = make_approval(tenant, idem="hitl-missing-exec", run_id=run_id)
    write_call = make_tool_call(
        "propose_manual", category="propose", tier=ActionRiskTier.R2, identity=identity
    )
    k = KernelOrchestrator(PostgresRunStateStore(app_conn_factory), StaticToolPolicyGateway())
    k.run(
        identity=identity,
        scope=scope,
        policy=policy,
        tool_call=write_call,
        approval_request_id=appr,
        resume_nonce=nonce,
        executor=lambda: "must-not-run",
    )

    with pytest.raises(ExecutorRequired):
        k.resume(
            run_id=run_id,
            scope=scope,
            approved=True,
            approval_request_id=appr,
            resume_nonce=nonce,
            executor=None,
        )

    resumed = k.resume(
        run_id=run_id,
        scope=scope,
        approved=True,
        approval_request_id=appr,
        resume_nonce=nonce,
        executor=lambda: "sent:after-validation",
    )

    assert resumed.status == "completed"
    assert resumed.side_effects == ("sent:after-validation",)
