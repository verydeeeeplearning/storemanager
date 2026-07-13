from __future__ import annotations

import uuid
from typing import Any

import pytest
from src.domain.interfaces.ports import (
    PolicySnapshot,
    PolicySnapshotRef,
    SandboxLimits,
    SandboxRequest,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.sandbox import PostgresSandboxAuditStore

from test.builders import make_identity, make_policy

pytestmark = pytest.mark.integration


def _ref(policy: PolicySnapshot) -> PolicySnapshotRef:
    return PolicySnapshotRef(
        tenant_id=policy.tenant_id,
        snapshot_hash=policy.snapshot_hash,
        policy_version=policy.policy_version,
        tool_registry_version=policy.tool_registry_version,
        model_policy_version=policy.model_policy_version,
        tool_policy_version=policy.tool_policy_version,
        budget_policy_version=policy.budget_policy_version,
        approval_policy_version=policy.approval_policy_version,
        data_classification_policy_ref=policy.data_classification_policy_ref,
        redaction_policy_ref=policy.redaction_policy_ref,
        trace_policy_ref=policy.trace_policy_ref,
    )


def _visible(app_conn_factory: Any, tenant_id: str, execution_id: str) -> Any:
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_id).apply(conn)
        return conn.execute(
            "SELECT status,credential_ref_hashes::text,evidence_ref,teardown_succeeded "
            "FROM sandbox_executions WHERE execution_id=%s",
            (execution_id,),
        ).fetchone()


def test_sandbox_audit_is_terminal_idempotent_and_tenant_isolated(
    seed_tenants: dict[str, str], app_conn_factory: Any
) -> None:
    tenant_a, tenant_b = seed_tenants["tenant_a"], seed_tenants["tenant_b"]
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=tenant_a, run_id=run_id)
    policy = make_policy(
        tenant_id=tenant_a,
        snapshot_hash="sha256:" + "b" * 64,
        allowed_tools={"sandbox_execute": "R3"},
    )
    scope = GucTenantScope(tenant_a)
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope, capability="mon03")
    request = SandboxRequest(
        request_id="sandbox-audit-1",
        identity=identity,
        policy_snapshot_ref=_ref(policy),
        authorization_ref="tool-auth:v1:signed",
        image_ref="registry.example.com/runner@sha256:" + "a" * 64,
        argv=("python", "-I", "job.py"),
        input_refs=(),
        network_allowlist=(),
        credential_refs=("cred://sandbox/job-token",),
        limits=SandboxLimits(1000, 512, 16, 10_000, 32_768, 1_048_576),
    )
    store = PostgresSandboxAuditStore(app_conn_factory)

    execution_id = store.begin(request, policy)
    assert store.begin(request, policy) == execution_id
    evidence_ref = store.finish(
        execution_id,
        tenant_id=tenant_a,
        status="succeeded",
        workspace_digest="sha256:" + "c" * 64,
        output_refs=(f"artifact:sandbox:{tenant_a}/agent-runs/{run_id}/result",),
        error_code=None,
        teardown_attempted=True,
        teardown_succeeded=True,
        remote_teardown_ref="teardown:sandbox:ws-1",
    )
    assert evidence_ref == f"audit:sandbox:{execution_id}"
    assert (
        store.finish(
            execution_id,
            tenant_id=tenant_a,
            status="succeeded",
            workspace_digest="sha256:" + "c" * 64,
            output_refs=(f"artifact:sandbox:{tenant_a}/agent-runs/{run_id}/result",),
            error_code=None,
            teardown_attempted=True,
            teardown_succeeded=True,
            remote_teardown_ref="teardown:sandbox:ws-1",
        )
        == evidence_ref
    )

    visible = _visible(app_conn_factory, tenant_a, execution_id)
    assert visible is not None
    assert visible[0] == "succeeded" and visible[3] is True
    assert "cred://" not in visible[1]
    assert _visible(app_conn_factory, tenant_b, execution_id) is None
