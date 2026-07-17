from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from typing import Any

import pytest
from psycopg.errors import InsufficientPrivilege, ObjectNotInPrerequisiteState
from src.domain.interfaces.ports import (
    PolicySnapshot,
    PolicySnapshotRef,
    SandboxLimits,
    SandboxRequest,
    SandboxResult,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.sandbox import (
    PostgresSandboxAuditStore,
    SandboxContractError,
    SandboxRetryableError,
)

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
        delegation_policy_ref=policy.delegation_policy_ref,
        delegation_policy_version=policy.delegation_policy_version,
        delegation_policy_hash=policy.delegation_policy_hash,
        compiled_authorization_digest=policy.compiled_authorization_digest,
        revocation_epoch=policy.revocation_epoch,
    )


def _visible(app_conn_factory: Any, tenant_id: str, execution_id: str) -> Any:
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_id).apply(conn)
        return conn.execute(
            "SELECT status,credential_ref_hashes::text,evidence_ref,teardown_succeeded "
            "FROM sandbox_executions WHERE execution_id=%s",
            (execution_id,),
        ).fetchone()


def _visible_attempts(
    app_conn_factory: Any, tenant_id: str, execution_id: str
) -> list[Any]:
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(tenant_id).apply(conn)
        return conn.execute(
            "SELECT attempt_generation FROM sandbox_execution_attempts "
            "WHERE execution_id=%s ORDER BY attempt_generation",
            (execution_id,),
        ).fetchall()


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
    with pytest.raises(
        SandboxRetryableError, match="sandbox_execution_in_progress"
    ) as busy:
        store.admit(request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60)
    assert busy.value.retry_after is not None
    assert busy.value.consume_attempt is False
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
    store.mark_execute_submitted(admission, tenant_id=tenant_a)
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
    assert [row[0] for row in _visible_attempts(app_conn_factory, tenant_a, execution_id)] == [
        1
    ]
    assert _visible_attempts(app_conn_factory, tenant_b, execution_id) == []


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
        except (SandboxContractError, SandboxRetryableError) as exc:
            return str(exc)
        return "owner"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: claim(), range(2)))

    assert sorted(outcomes) == ["owner", "sandbox_execution_in_progress"]


def test_transient_terminal_retry_has_one_generation_owner_and_exact_success_replay(
    seed_tenants: dict[str, str], app_conn_factory: Any, pg_admin: Any
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=tenant_id, run_id=run_id)
    policy = make_policy(
        tenant_id=tenant_id,
        snapshot_hash="sha256:" + "e" * 64,
        allowed_tools={"sandbox_execute": "R3"},
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity, policy, GucTenantScope(tenant_id), capability="mon03"
    )
    request = SandboxRequest(
        request_id="sandbox-retry-race-1",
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
    store = PostgresSandboxAuditStore(app_conn_factory)
    first = store.admit(
        request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
    )
    transient = SandboxResult(
        request.request_id,
        False,
        None,
        None,
        None,
        (),
        first.evidence_ref,
        error_code="sandbox_pre_execution_transient",
    )
    store.finish(
        first,
        tenant_id=tenant_id,
        status="failed",
        workspace_digest=None,
        result=transient,
        teardown_attempted=True,
        teardown_succeeded=True,
        remote_teardown_ref="teardown:sandbox:retry-1",
    )
    barrier = Barrier(2)

    def claim_retry() -> tuple[str, Any]:
        barrier.wait()
        try:
            return (
                "owner",
                PostgresSandboxAuditStore(app_conn_factory).admit(
                    request,
                    policy,
                    lease_owner=str(uuid.uuid4()),
                    lease_seconds=60,
                ),
            )
        except SandboxRetryableError as exc:
            return (str(exc), None)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: claim_retry(), range(2)))

    owners = [value for outcome, value in outcomes if outcome == "owner"]
    assert len(owners) == 1
    assert owners[0].attempt_generation == 2
    assert [outcome for outcome, _ in outcomes].count("sandbox_execution_in_progress") == 1
    with pytest.raises(SandboxContractError, match="teardown audit is missing"):
        store.finish(
            first,
            tenant_id=tenant_id,
            status="failed",
            workspace_digest=None,
            result=transient,
            teardown_attempted=True,
            teardown_succeeded=True,
            remote_teardown_ref="teardown:sandbox:retry-1",
        )

    second = owners[0]
    assert second.lease_owner is not None
    authority = pg_admin.execute(
        "SELECT * FROM sandbox_executions WHERE execution_id=%s",
        (second.execution_id,),
    ).fetchone()
    pg_admin.execute(
        "UPDATE sandbox_executions "
        "SET lease_expires_at=statement_timestamp()-interval '1 second' "
        "WHERE execution_id=%s",
        (second.execution_id,),
    )
    old_owner = str(uuid.uuid4())
    with pytest.raises(
        ObjectNotInPrerequisiteState,
        match="sandbox v1 worker cannot claim retry generation",
    ):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(
                tenant_id, old_owner, "platform_service_account"
            ).apply(conn)
            conn.execute(
                "SELECT claimed FROM app.admit_sandbox_execution("
                "%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,"
                "%s,%s,%s,%s)",
                (
                    second.execution_id,
                    tenant_id,
                    run_id,
                    request.request_id,
                    authority["policy_snapshot_hash"],
                    authority["tool_registry_version"],
                    authority["image_ref"],
                    authority["authorization_digest"],
                    json.dumps(authority["network_allowlist"]),
                    json.dumps(authority["credential_ref_hashes"]),
                    json.dumps(authority["limits"]),
                    second.evidence_ref,
                    authority["request_digest"],
                    old_owner,
                    60,
                ),
            ).fetchone()
    fenced = pg_admin.execute(
        "SELECT attempt_generation,lease_owner::text "
        "FROM sandbox_executions WHERE execution_id=%s",
        (second.execution_id,),
    ).fetchone()
    assert fenced["attempt_generation"] == 2
    assert fenced["lease_owner"] == second.lease_owner
    second = store.admit(
        request, policy, lease_owner=second.lease_owner, lease_seconds=60
    )
    success = SandboxResult(
        request.request_id,
        True,
        0,
        None,
        None,
        (),
        second.evidence_ref,
    )
    store.mark_execute_submitted(second, tenant_id=tenant_id)
    assert (
        store.finish(
            second,
            tenant_id=tenant_id,
            status="succeeded",
            workspace_digest="sha256:" + "f" * 64,
            result=success,
            teardown_attempted=True,
            teardown_succeeded=True,
            remote_teardown_ref="teardown:sandbox:retry-2",
        )
        == success
    )
    replay = store.admit(
        request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
    )
    assert replay.replay_result == success
    assert replay.attempt_generation == 2


def test_transient_sandbox_retry_is_capped_at_three_durable_attempts(
    seed_tenants: dict[str, str], app_conn_factory: Any, pg_admin: Any
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=tenant_id, run_id=run_id)
    policy = make_policy(
        tenant_id=tenant_id,
        snapshot_hash="sha256:" + "9" * 64,
        allowed_tools={"sandbox_execute": "R3"},
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity, policy, GucTenantScope(tenant_id), capability="mon03"
    )
    request = SandboxRequest(
        request_id="sandbox-retry-cap-1",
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
    store = PostgresSandboxAuditStore(app_conn_factory)
    admission = store.admit(
        request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
    )
    last_result: SandboxResult | None = None

    for generation in range(1, 4):
        assert admission.attempt_generation == generation
        last_result = SandboxResult(
            request.request_id,
            False,
            None,
            None,
            None,
            (),
            admission.evidence_ref,
            error_code="sandbox_pre_execution_transient",
        )
        store.finish(
            admission,
            tenant_id=tenant_id,
            status="failed",
            workspace_digest=None,
            result=last_result,
            teardown_attempted=True,
            teardown_succeeded=True,
            remote_teardown_ref=f"teardown:sandbox:cap-{generation}",
        )
        admission = store.admit(
            request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
        )

    assert last_result is not None
    assert admission.replay_result == last_result
    assert admission.attempt_generation == 3
    attempts = pg_admin.execute(
        "SELECT attempt_generation FROM sandbox_execution_attempts "
        "WHERE execution_id=%s ORDER BY attempt_generation",
        (admission.execution_id,),
    ).fetchall()
    assert [row["attempt_generation"] for row in attempts] == [1, 2, 3]


def test_submitted_execute_unknown_is_exact_permanent_replay(
    seed_tenants: dict[str, str], app_conn_factory: Any, pg_admin: Any
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=tenant_id, run_id=run_id)
    policy = make_policy(
        tenant_id=tenant_id,
        snapshot_hash="sha256:" + "8" * 64,
        allowed_tools={"sandbox_execute": "R3"},
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity, policy, GucTenantScope(tenant_id), capability="mon03"
    )
    request = SandboxRequest(
        request_id="sandbox-execute-unknown-1",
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
    store = PostgresSandboxAuditStore(app_conn_factory)
    admission = store.admit(
        request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
    )
    store.mark_execute_submitted(admission, tenant_id=tenant_id)
    unknown = SandboxResult(
        request.request_id,
        False,
        None,
        None,
        None,
        (),
        admission.evidence_ref,
        error_code="sandbox_execute_outcome_unknown",
    )
    store.finish(
        admission,
        tenant_id=tenant_id,
        status="failed",
        workspace_digest="sha256:" + "9" * 64,
        result=unknown,
        teardown_attempted=True,
        teardown_succeeded=True,
        remote_teardown_ref="teardown:sandbox:execute-unknown-1",
    )

    replay = store.admit(
        request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
    )
    attempt = pg_admin.execute(
        "SELECT attempt_generation,execute_submitted "
        "FROM sandbox_execution_attempts WHERE execution_id=%s",
        (admission.execution_id,),
    ).fetchone()

    assert replay.replay_result == unknown
    assert replay.attempt_generation == 1
    assert attempt["attempt_generation"] == 1
    assert attempt["execute_submitted"] is True


def test_rolling_old_function_terminal_is_audited_and_cannot_enter_v2_retry(
    seed_tenants: dict[str, str], app_conn_factory: Any, pg_admin: Any
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=tenant_id, run_id=run_id)
    policy = make_policy(
        tenant_id=tenant_id,
        snapshot_hash="sha256:" + "7" * 64,
        allowed_tools={"sandbox_execute": "R3"},
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity, policy, GucTenantScope(tenant_id), capability="mon03"
    )
    request = SandboxRequest(
        request_id="sandbox-rolling-old-1",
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
    store = PostgresSandboxAuditStore(app_conn_factory)
    initial = store.admit(
        request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
    )
    authority = pg_admin.execute(
        "SELECT * FROM sandbox_executions WHERE execution_id=%s",
        (initial.execution_id,),
    ).fetchone()
    pg_admin.execute(
        "UPDATE sandbox_executions "
        "SET lease_expires_at=statement_timestamp()-interval '1 second' "
        "WHERE execution_id=%s",
        (initial.execution_id,),
    )
    old_owner = str(uuid.uuid4())
    terminal = SandboxResult(
        request.request_id,
        False,
        None,
        None,
        None,
        (),
        initial.evidence_ref,
        timed_out=True,
        error_code="sandbox_timeout",
    )
    terminal_json = json.dumps(
        {
            "request_id": terminal.request_id,
            "success": terminal.success,
            "exit_code": terminal.exit_code,
            "stdout_ref": terminal.stdout_ref,
            "stderr_ref": terminal.stderr_ref,
            "artifact_refs": list(terminal.artifact_refs),
            "teardown_ref": terminal.teardown_ref,
            "timed_out": terminal.timed_out,
            "error_code": terminal.error_code,
        },
        separators=(",", ":"),
        sort_keys=True,
    )
    with app_conn_factory() as conn, conn.transaction():
        GucTenantScope(
            tenant_id, old_owner, "platform_service_account"
        ).apply(conn)
        claimed = conn.execute(
            "SELECT claimed FROM app.admit_sandbox_execution("
            "%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s,%s)",
            (
                initial.execution_id,
                tenant_id,
                run_id,
                request.request_id,
                authority["policy_snapshot_hash"],
                authority["tool_registry_version"],
                authority["image_ref"],
                authority["authorization_digest"],
                json.dumps(authority["network_allowlist"]),
                json.dumps(authority["credential_ref_hashes"]),
                json.dumps(authority["limits"]),
                initial.evidence_ref,
                authority["request_digest"],
                old_owner,
                60,
            ),
        ).fetchone()
        assert claimed is not None and claimed[0] is True
        assert conn.execute(
            "SELECT app.record_sandbox_teardown(%s,%s,%s,%s,%s)",
            (
                tenant_id,
                initial.execution_id,
                authority["request_digest"],
                old_owner,
                "teardown:sandbox:rolling-old",
            ),
        ).fetchone()[0]
        finished = conn.execute(
            "SELECT app.finalize_sandbox_execution("
            "%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb)::text",
            (
                tenant_id,
                initial.execution_id,
                authority["request_digest"],
                old_owner,
                "timed_out",
                None,
                "[]",
                terminal.error_code,
                terminal_json,
            ),
        ).fetchone()
        assert finished is not None and finished[0] is not None

    replay = store.admit(
        request, policy, lease_owner=str(uuid.uuid4()), lease_seconds=60
    )
    attempt = pg_admin.execute(
        "SELECT attempt_generation,execute_submitted "
        "FROM sandbox_execution_attempts WHERE execution_id=%s",
        (initial.execution_id,),
    ).fetchone()

    assert replay.replay_result == terminal
    assert replay.attempt_generation == 1
    assert attempt["attempt_generation"] == 1
    assert attempt["execute_submitted"] is False
