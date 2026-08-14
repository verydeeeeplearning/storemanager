from __future__ import annotations

from dataclasses import replace

from src.domain.interfaces.ports import (
    ActionRiskTier,
    SandboxLimits,
    SandboxResult,
    ToolCallEnvelope,
    ToolDecision,
)
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway, StaticToolRegistry
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry
from src.infrastructure.sandbox.tool_executor import (
    SandboxExecutionProfile,
    SandboxToolExecutor,
)
from test.builders import make_run_context
from test.fakes import FakeTenantScope, InMemoryStateRepository

IMAGE = "registry.example.com/storeos/runner@sha256:" + "a" * 64


class _Sandbox:
    def __init__(self) -> None:
        self.calls = []

    def execute(self, request, policy, scope):
        self.calls.append((request, policy, scope))
        return SandboxResult(
            request_id=request.request_id,
            success=True,
            exit_code=0,
            stdout_ref="artifact:sandbox/stdout",
            stderr_ref=None,
            artifact_refs=("artifact:sandbox/result",),
            teardown_ref="audit:sandbox:1",
        )


def _profile() -> SandboxExecutionProfile:
    return SandboxExecutionProfile(
        name="python-readonly",
        image_ref=IMAGE,
        allowed_capabilities=("mon03",),
        network_allowlist=(),
        credential_refs=(),
        limits=SandboxLimits(1000, 512, 8, 10_000, 65_536, 1_048_576),
    )


def _call(context) -> ToolCallEnvelope:
    spec = StaticToolRegistry().resolve("sandbox_execute", context.capability)
    assert spec is not None
    return ToolCallEnvelope(
        tool_call_id="sandbox-call-1",
        identity=context.identity,
        tool_name="sandbox_execute",
        category="commit",
        action_risk_tier=ActionRiskTier.R3,
        args_schema_ref="schema:sandbox_execute",
        arguments={
            "profile": "python-readonly",
            "argv": ["python", "-I", "job.py"],
            "input_refs": [],
        },
        idempotency_key="sandbox:1",
        policy_version=context.policy.policy_version,
        input_schema_hash=spec.input_schema_hash,
    )


def _authorized(context):
    gateway = StaticToolPolicyGateway(receipt_key=b"s" * 32)
    call = _call(context)
    return gateway, call, gateway.authorize(call, context.policy)


def test_registry_executes_sandbox_only_with_outer_approval_receipt() -> None:
    context = make_run_context(allowed_tools={"sandbox_execute": "R3"})
    sandbox = _Sandbox()
    gateway, call, decision = _authorized(context)
    executor = SandboxToolExecutor(sandbox, {"python-readonly": _profile()}, gateway)
    registry = ToolExecutionRegistry(InMemoryStateRepository(), sandbox_executor=executor)

    result = registry.execute(
        call,
        FakeTenantScope(context.identity.tenant_id),
        context=context,
        decision=decision,
    )

    assert result.success is True
    assert result.payload_ref == "audit:sandbox:1"
    request = sandbox.calls[0][0]
    assert request.authorization_ref == decision.audit_ref
    assert request.image_ref == IMAGE
    assert request.network_allowlist == ()
    assert request.credential_refs == ()


def test_model_cannot_override_image_network_credentials_or_limits() -> None:
    context = make_run_context(allowed_tools={"sandbox_execute": "R3"})
    sandbox = _Sandbox()
    gateway, call, decision = _authorized(context)
    executor = SandboxToolExecutor(sandbox, {"python-readonly": _profile()}, gateway)
    registry = ToolExecutionRegistry(InMemoryStateRepository(), sandbox_executor=executor)
    call = replace(call, arguments={**call.arguments, "image_ref": "evil:latest"})

    result = registry.execute(
        call,
        FakeTenantScope(context.identity.tenant_id),
        context=context,
        decision=decision,
    )

    assert result.error == "sandbox_authorization_invalid"
    assert sandbox.calls == []


def test_missing_receipt_or_context_fails_before_remote() -> None:
    """결정 부재는 executor 이전에, receipt를 든 결정은 executor가 잡는다.

    PLAN_44 Phase 3.2a로 `ToolExecutionRegistry`에 인가 게이트가 생겼다. sandbox는
    **승인 후 집행**이라 `ENQUEUE_OUTBOX_AFTER_APPROVAL` + 서명 receipt로 게이트를
    통과하며(위조는 HMAC 검증이 막는다), 그 뒤 executor가 context·receipt를 검증한다.
    결정 자체가 없는 호출은 게이트에서 끝난다.
    """
    context = make_run_context(allowed_tools={"sandbox_execute": "R3"})
    sandbox = _Sandbox()
    gateway = StaticToolPolicyGateway(receipt_key=b"s" * 32)
    registry = ToolExecutionRegistry(
        InMemoryStateRepository(),
        sandbox_executor=SandboxToolExecutor(sandbox, {"python-readonly": _profile()}, gateway),
    )
    scope = FakeTenantScope(context.identity.tenant_id)

    # 결정 자체가 없으면 executor에 닿기 전에 막힌다.
    assert registry.execute(_call(context), scope, context=context).error == (
        "execution_not_authorized"
    )
    # receipt를 든 승인 후 결정은 게이트를 통과하고, executor가 context 부재를 잡는다.
    assert (
        registry.execute(
            _call(context),
            scope,
            decision=ToolDecision(
                "ENQUEUE_OUTBOX_AFTER_APPROVAL", "approved", audit_ref="tool-auth:v1:signed"
            ),
        ).error
        == "sandbox_context_required"
    )
    assert sandbox.calls == []


def test_tampered_receipt_and_wrong_capability_fail_before_remote() -> None:
    context = make_run_context(allowed_tools={"sandbox_execute": "R3"})
    sandbox = _Sandbox()
    gateway, call, decision = _authorized(context)
    executor = SandboxToolExecutor(sandbox, {"python-readonly": _profile()}, gateway)

    tampered = replace(decision, audit_ref=f"{decision.audit_ref}0")
    assert (
        executor.execute(call, tampered, context, FakeTenantScope(context.identity.tenant_id)).error
        == "sandbox_authorization_invalid"
    )
    other = replace(context, capability="exe01")
    assert (
        executor.execute(call, decision, other, FakeTenantScope(context.identity.tenant_id)).error
        == "sandbox_capability_not_allowlisted"
    )
    assert sandbox.calls == []
