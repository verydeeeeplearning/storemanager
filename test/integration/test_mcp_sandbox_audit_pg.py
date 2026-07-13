from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from typing import Any

import pytest
from psycopg.errors import InsufficientPrivilege
from src.domain.interfaces.ports import (
    PolicySnapshot,
    PolicySnapshotRef,
    SandboxLimits,
    SandboxRequest,
    SandboxResult,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.sandbox import PostgresSandboxAuditStore, SandboxContractError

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
    seed_tenants: dict[str, str], app_conn_factory: Any, pg_admin: Any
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

    first_owner = str(uuid.uuid4())
    admission = store.admit(request, policy, lease_owner=first_owner, lease_seconds=60)
    execution_id = admission.execution_id
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(
            tenant_a, first_owner, "platform_service_account"
        ).apply(conn)
        with pytest.raises(InsufficientPrivilege):
            conn.execute(
                "UPDATE sandbox_executions SET teardown_attempted=true, "
                "teardown_succeeded=true, remote_teardown_ref='teardown:sandbox:forged' "
                "WHERE execution_id=%s",
                (execution_id,),
            )
    with pytest.raises(SandboxContractError, match="sandbox_execution_in_progress"):
        store.admit(request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60)
    pg_admin.execute(
        "UPDATE sandbox_executions SET lease_expires_at=statement_timestamp()-interval '1 second' "
        "WHERE execution_id=%s",
        (execution_id,),
    )
    admission = store.admit(
        request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
    )
    assert admission.recovery_required is True
    result = SandboxResult(
        request_id=request.request_id,
        success=True,
        exit_code=0,
        stdout_ref=f"artifact:sandbox:{tenant_a}/agent-runs/{run_id}/stdout",
        stderr_ref=None,
        artifact_refs=(f"artifact:sandbox:{tenant_a}/agent-runs/{run_id}/result",),
        teardown_ref=admission.evidence_ref,
    )
    persisted = store.finish(
        admission,
        tenant_id=tenant_a,
        status="succeeded",
        workspace_digest="sha256:" + "c" * 64,
        result=result,
        teardown_attempted=True,
        teardown_succeeded=True,
        remote_teardown_ref="teardown:sandbox:ws-1",
    )
    assert persisted == result
    replay = store.admit(
        request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
    )
    assert replay.replay_result == result
    with pytest.raises(SandboxContractError, match="collided with different authority"):
        store.admit(
            replace(request, argv=("python", "-I", "other.py")),
            policy,
            lease_owner=str(uuid.uuid4()),
            lease_seconds=60,
        )

    visible = _visible(app_conn_factory, tenant_a, execution_id)
    assert visible is not None
    assert visible[0] == "succeeded" and visible[3] is True
    assert "cred://" not in visible[1]
    assert _visible(app_conn_factory, tenant_b, execution_id) is None


@pytest.mark.security
def test_sandbox_pg_admission_race_has_one_remote_effect_owner(
    seed_tenants: dict[str, str], app_conn_factory: Any
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=tenant_id, run_id=run_id)
    policy = make_policy(
        tenant_id=tenant_id,
        snapshot_hash="sha256:" + "d" * 64,
        allowed_tools={"sandbox_execute": "R3"},
    )
    scope = GucTenantScope(tenant_id)
    PostgresRunStateStore(app_conn_factory).create(
        identity, policy, scope, capability="mon03"
    )
    request = SandboxRequest(
        request_id="sandbox-race-1",
        identity=identity,
        policy_snapshot_ref=_ref(policy),
        authorization_ref="tool-auth:v1:signed",
        image_ref="registry.example.com/runner@sha256:" + "a" * 64,
        argv=("python", "-I", "job.py"),
        input_refs=(),
        network_allowlist=(),
        credential_refs=(),
        limits=SandboxLimits(1000, 512, 16, 10_000, 32_768, 1_048_576),
    )
    barrier = Barrier(2)

    def claim() -> str:
        barrier.wait()
        try:
            PostgresSandboxAuditStore(app_conn_factory).admit(
                request,
                policy,
                lease_owner=str(uuid.uuid4()),
                lease_seconds=60,
            )
        except SandboxContractError as exc:
            return str(exc)
        return "owner"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: claim(), range(2)))

    assert sorted(outcomes) == ["owner", "sandbox_execution_in_progress"]
