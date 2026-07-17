from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.interfaces.ports import ActionRiskTier, SandboxLimits, SandboxResult
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.outbox.authorized_dispatcher import (
    AuthorizedOutboxDispatcher,
    AuthorizedSandboxCall,
)
from src.infrastructure.outbox.worker import (
    DeferredDispatchError,
    PermanentDispatchError,
    RetryableDispatchError,
)
from src.infrastructure.sandbox.remote import SandboxRetryableError
from src.infrastructure.sandbox.tool_executor import (
    SandboxExecutionProfile,
    SandboxToolExecutor,
)
from test.builders import make_run_context, make_tool_call
from test.fakes import FakeTenantScope

IMAGE = "registry.example.com/storeos/runner@sha256:" + "a" * 64


class _Sandbox:
    def __init__(
        self,
        *,
        success: bool = True,
        error_code: str = "sandbox_process_failed",
        retryable_error: str | None = None,
    ) -> None:
        self.success = success
        self.error_code = error_code
        self.retryable_error = retryable_error
        self.calls = []

    def execute(self, request, policy, scope):
        self.calls.append((request, policy, scope))
        if self.retryable_error is not None:
            raise SandboxRetryableError(self.retryable_error)
        return SandboxResult(
            request_id=request.request_id,
            success=self.success,
            exit_code=0 if self.success else 1,
            stdout_ref=None,
            stderr_ref=None,
            artifact_refs=(),
            teardown_ref="audit:sandbox:execution-1",
            error_code=None if self.success else self.error_code,
        )


def _authorized(
    *,
    sandbox_success: bool = True,
    sandbox_error: str = "sandbox_process_failed",
    retryable_error: str | None = None,
):
    context = make_run_context(allowed_tools={"sandbox_execute": "R3"})
    call = make_tool_call(
        "sandbox_execute",
        category="commit",
        tier=ActionRiskTier.R3,
        identity=context.identity,
        arguments={
            "profile": "python-readonly",
            "argv": ["python", "-I", "job.py"],
            "input_refs": [],
        },
        idempotency_key="sandbox:tool:1",
    )
    gateway = StaticToolPolicyGateway(receipt_key=b"s" * 32)
    decision = gateway.authorize(call, context.policy)
    sandbox = _Sandbox(
        success=sandbox_success,
        error_code=sandbox_error,
        retryable_error=retryable_error,
    )
    executor = SandboxToolExecutor(
        sandbox,
        {
            "python-readonly": SandboxExecutionProfile(
                name="python-readonly",
                image_ref=IMAGE,
                allowed_capabilities=("mon03",),
                network_allowlist=(),
                credential_refs=(),
                limits=SandboxLimits(1000, 512, 8, 10_000, 65_536, 1_048_576),
            )
        },
        gateway,
    )
    return context, call, decision, gateway, sandbox, executor


def test_sandbox_dispatch_defers_terminal_result_until_worker_finalizes() -> None:
    context, call, decision, gateway, sandbox, executor = _authorized()
    scope = FakeTenantScope(context.identity.tenant_id)
    loaded = AuthorizedSandboxCall(call, decision, context, scope)
    fallback_calls = []
    dispatcher = AuthorizedOutboxDispatcher(
        loader=lambda *_: loaded,
        sandbox_executor=executor,
        gateway=gateway,
        fallback=lambda *args: fallback_calls.append(args) or "delivery:fallback",
    )

    assert dispatcher("tool-authorization:sha256:abc", "act:1", scope.tenant_id) == (
        "audit:sandbox:execution-1"
    )
    assert len(sandbox.calls) == 1
    assert fallback_calls == []
    assert sum(entry["event"] == "record_result" for entry in gateway.audit) == 0

    dispatcher.record_final_result(
        {
            "payload_ref": "tool-authorization:sha256:abc",
            "idempotency_key": "act:1",
            "tenant_id": scope.tenant_id,
        },
        "dispatched",
        "audit:sandbox:execution-1",
        None,
    )
    assert sum(entry["event"] == "record_result" for entry in gateway.audit) == 1


def test_sandbox_failure_defers_terminal_result_until_worker_dead_letters() -> None:
    context, call, decision, gateway, sandbox, executor = _authorized(
        sandbox_success=False
    )
    loaded = AuthorizedSandboxCall(
        call, decision, context, FakeTenantScope(context.identity.tenant_id)
    )
    dispatcher = AuthorizedOutboxDispatcher(
        loader=lambda *_: loaded,
        sandbox_executor=executor,
        gateway=gateway,
        fallback=lambda *_: pytest.fail("sandbox must not use the HTTP relay"),
    )

    with pytest.raises(PermanentDispatchError, match="sandbox_process_failed"):
        dispatcher("tool-authorization:sha256:abc", "act:1", context.identity.tenant_id)
    assert len(sandbox.calls) == 1
    assert sum(entry["event"] == "record_result" for entry in gateway.audit) == 0

    dispatcher.record_final_result(
        {
            "payload_ref": "tool-authorization:sha256:abc",
            "idempotency_key": "act:1",
            "tenant_id": context.identity.tenant_id,
        },
        "dead_letter",
        None,
        "permanent_dispatch_error",
    )
    assert sum(entry["event"] == "record_result" for entry in gateway.audit) == 1


@pytest.mark.parametrize(
    "sandbox_success,sandbox_error,retryable_error,expected",
    [
        (
            False,
            "sandbox_pre_execution_transient",
            None,
            "pre_execution_transient",
        ),
    ],
)
def test_transient_sandbox_failure_remains_retryable_for_outbox(
    sandbox_success: bool,
    sandbox_error: str,
    retryable_error: str | None,
    expected: str,
) -> None:
    context, call, decision, gateway, sandbox, executor = _authorized(
        sandbox_success=sandbox_success,
        sandbox_error=sandbox_error,
        retryable_error=retryable_error,
    )
    loaded = AuthorizedSandboxCall(
        call, decision, context, FakeTenantScope(context.identity.tenant_id)
    )
    dispatcher = AuthorizedOutboxDispatcher(
        loader=lambda *_: loaded,
        sandbox_executor=executor,
        gateway=gateway,
        fallback=lambda *_: pytest.fail("sandbox must not use the HTTP relay"),
    )

    with pytest.raises(RetryableDispatchError, match=expected):
        dispatcher("tool-authorization:sha256:abc", "act:1", context.identity.tenant_id)
    assert len(sandbox.calls) == 1
    assert sum(entry["event"] == "record_result" for entry in gateway.audit) == 0


@pytest.mark.parametrize(
    "retryable_error",
    ["sandbox_recovery_in_progress", "sandbox_recovery_status_unavailable"],
)
def test_sandbox_reconciliation_wait_is_deferred_without_attempt_charge(
    retryable_error: str,
) -> None:
    context, call, decision, gateway, sandbox, executor = _authorized(
        retryable_error=retryable_error,
    )
    loaded = AuthorizedSandboxCall(
        call, decision, context, FakeTenantScope(context.identity.tenant_id)
    )
    dispatcher = AuthorizedOutboxDispatcher(
        loader=lambda *_: loaded,
        sandbox_executor=executor,
        gateway=gateway,
        fallback=lambda *_: pytest.fail("sandbox must not use the HTTP relay"),
    )

    with pytest.raises(DeferredDispatchError, match=retryable_error) as exc_info:
        dispatcher("tool-authorization:sha256:abc", "act:1", context.identity.tenant_id)

    assert exc_info.value.retry_after.tzinfo is not None
    assert len(sandbox.calls) == 1
    assert sum(entry["event"] == "record_result" for entry in gateway.audit) == 0


def test_non_sandbox_outbox_job_uses_existing_http_dispatcher() -> None:
    context, _call, _decision, gateway, sandbox, executor = _authorized()
    calls = []
    dispatcher = AuthorizedOutboxDispatcher(
        loader=lambda *_: None,
        sandbox_executor=executor,
        gateway=gateway,
        fallback=lambda payload, idem, tenant: calls.append((payload, idem, tenant))
        or "delivery:ok",
    )

    assert dispatcher("artifact:notification/1", "notify:1", context.identity.tenant_id) == (
        "delivery:ok"
    )
    assert calls == [
        ("artifact:notification/1", "notify:1", context.identity.tenant_id)
    ]
    assert sandbox.calls == []


def test_tampered_stored_receipt_stops_before_remote() -> None:
    context, call, decision, gateway, sandbox, executor = _authorized()
    loaded = AuthorizedSandboxCall(
        call,
        replace(decision, audit_ref=f"{decision.audit_ref}0"),
        context,
        FakeTenantScope(context.identity.tenant_id),
    )
    dispatcher = AuthorizedOutboxDispatcher(
        loader=lambda *_: loaded,
        sandbox_executor=executor,
        gateway=gateway,
        fallback=lambda *_: pytest.fail("tampered sandbox must not relay"),
    )

    with pytest.raises(PermanentDispatchError, match="receipt_invalid"):
        dispatcher("tool-authorization:sha256:abc", "act:1", context.identity.tenant_id)
    assert sandbox.calls == []
