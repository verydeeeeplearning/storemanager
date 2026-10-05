"""Real PG proof: R3 sandbox effects exist only behind an approved outbox lease."""

from __future__ import annotations

import uuid

import pytest
from src.application.run_context import RunContextResolver
from src.domain.entities.core import Actor
from src.domain.interfaces.ports import (
    ActionRiskTier,
    RuntimeIdentity,
    SandboxLimits,
    SandboxResult,
)
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.approval_reader import (
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.authorized_dispatcher import (
    AuthorizedOutboxDispatcher,
    PostgresAuthorizedSandboxLoader,
)
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.tool_call_store import PostgresToolAuthorizationStore
from src.infrastructure.sandbox.tool_executor import (
    SandboxExecutionProfile,
    SandboxToolExecutor,
)

from test.builders import make_identity, make_policy, make_tool_call

pytestmark = pytest.mark.integration
IMAGE = "registry.example.com/storeos/runner@sha256:" + "a" * 64


class _Sandbox:
    def __init__(self) -> None:
        self.calls = []

    def execute(self, request, policy, scope):
        self.calls.append(request)
        return SandboxResult(
            request.request_id,
            True,
            0,
            None,
            None,
            (),
            "audit:sandbox:pg-1",
        )


def _artifact_resolver(
    identity: RuntimeIdentity, *, model_name: str | None = None
) -> RuntimeArtifactResolver:
    assert identity.model_name is not None
    artifact = {
        "artifact_ref": "mon03-runtime-v1",
        "capability": "mon03",
        "graph_version": identity.graph_version,
        "executable_digest": identity.executable_digest,
        "prompt_version": identity.prompt_version,
        "agent_version": identity.agent_version,
        "model_name": model_name or identity.model_name,
        "tool_registry_version": identity.tool_registry_version,
        "model_policy_version": identity.model_policy_version,
        "policy_version": identity.policy_version,
        "okf_commit_sha": identity.okf_commit_sha,
        "ruleset_version": identity.ruleset_version,
    }
    return RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(
            {
                "schema_version": 2,
                "deployment_id": "sandbox-test-sha",
                "artifacts": [artifact],
            }
        )
    )


def test_approved_sandbox_dispatch_loads_frozen_authority_once(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    tenant_id = seed_tenants["tenant_a"]
    run_id = str(uuid.uuid4())
    actor_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    identity = make_identity(
        tenant_id=tenant_id,
        store_id=seed_tenants["store_a"],
        run_id=run_id,
        actor_id=actor_id,
        actor_role="platform_service_account",
        auth_type="platform_service_account",
        caller_actor_id=None,
    )
    policy = make_policy(
        tenant_id=tenant_id,
        allowed_tools={"sandbox_execute": "R3"},
        budget_caps={
            "max_turns": 8,
            "step_budget": 40,
            "max_input_tokens": 1000,
            "max_output_tokens": 1000,
            "max_cost_krw": 1000,
            "max_no_progress_turns": 2,
            "max_repeated_tool_calls": 2,
            "sandbox_cpu_millis": 1000,
            "sandbox_memory_mb": 512,
            "sandbox_max_processes": 8,
            "sandbox_timeout_ms": 10_000,
            "sandbox_max_output_bytes": 65_536,
            "sandbox_max_artifact_bytes": 1_048_576,
        },
    )
    run_store = PostgresRunStateStore(app_conn_factory)
    run_store.create(
        identity,
        policy,
        scope_a,
        RunStatus.WAITING_APPROVAL,
        capability="mon03",
    )
    context = RunContextResolver(run_store=run_store).resolve(run_id, scope_a)
    call = make_tool_call(
        "sandbox_execute",
        category="commit",
        tier=ActionRiskTier.R3,
        identity=identity,
        tool_call_id=str(uuid.uuid4()),
        arguments={
            "profile": "python-readonly",
            "argv": ["python", "-I", "job.py"],
            "input_refs": [],
        },
        idempotency_key=f"sandbox:{run_id}",
    )
    gateway = StaticToolPolicyGateway(receipt_key=b"s" * 32)
    decision = gateway.authorize(call, policy)
    authorizations = PostgresToolAuthorizationStore(app_conn_factory)
    authorization_ref = authorizations.put(call, decision, context, scope_a)
    approval_id = PostgresApprovalStager(app_conn_factory)(
        run_id,
        scope_a,
        {
            "tool_name": "sandbox_execute",
            "category": "commit",
            "tier": "R3",
            "idempotency_key": call.idempotency_key,
            "outbox_idempotency_key": f"act:{run_id}",
            "job_type": "sandbox_execute",
            "payload_ref": authorization_ref,
            "preview_ref": decision.preview_ref,
            "requester_actor_id": actor_id,
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
            "store_id": seed_tenants["store_a"],
            "tool_call_id": call.tool_call_id,
            "required_approval_role": decision.required_approval_role,
        },
    )
    PostgresApprovalProcessor(app_conn_factory).approve(
        approval_id,
        scope_a,
        approver=Actor(id=tenant_id, role="tenant", tenant_id=tenant_id),
    )
    run_store.consume_resume_nonce(run_id, approval_id, f"resume:{run_id}", scope_a)
    pg_admin.execute(
        "UPDATE graph_runs SET status='completed' WHERE run_id=%s",
        (run_id,),
    )
    sandbox = _Sandbox()
    executor = SandboxToolExecutor(
        sandbox,
        {
            "python-readonly": SandboxExecutionProfile(
                "python-readonly",
                IMAGE,
                ("mon03",),
                (),
                (),
                SandboxLimits(1000, 512, 8, 10_000, 65_536, 1_048_576),
            )
        },
        gateway,
    )
    denied_dispatcher = AuthorizedOutboxDispatcher(
        PostgresAuthorizedSandboxLoader(
            app_conn_factory,
            RunContextResolver(run_store=run_store),
            authorizations,
            artifact_resolver=_artifact_resolver(identity, model_name="missing-model"),
        ),
        executor,
        gateway,
        lambda *_: pytest.fail("sandbox outbox must not use fallback relay"),
    )

    assert OutboxService(app_conn_factory).dispatch(scope_a, denied_dispatcher) == 0
    assert sandbox.calls == []
    denied = pg_admin.execute(
        "SELECT status FROM outbox WHERE approval_request_id=%s", (approval_id,)
    ).fetchone()
    assert denied["status"] == "dead_letter"
    pg_admin.execute(
        # Model a genuinely fresh pending row: the exactly-once guard refuses to
        # re-dispatch any row whose provider attempt already started, so the retry
        # reset must also clear dispatch_started_at (and next_attempt_at).
        "UPDATE outbox SET status='pending', attempts=0, lease_owner=NULL, "
        "lease_expires_at=NULL, dispatch_started_at=NULL, next_attempt_at=NULL "
        "WHERE approval_request_id=%s",
        (approval_id,),
    )

    dispatcher = AuthorizedOutboxDispatcher(
        PostgresAuthorizedSandboxLoader(
            app_conn_factory,
            RunContextResolver(run_store=run_store),
            authorizations,
            artifact_resolver=_artifact_resolver(identity),
        ),
        executor,
        gateway,
        lambda *_: pytest.fail("sandbox outbox must not use fallback relay"),
    )

    assert OutboxService(app_conn_factory).dispatch(scope_a, dispatcher) == 1
    assert len(sandbox.calls) == 1
    assert sum(item["event"] == "record_result" for item in gateway.audit) == 1
    row = pg_admin.execute(
        "SELECT status FROM outbox WHERE approval_request_id=%s", (approval_id,)
    ).fetchone()
    assert row["status"] == "dispatched"
