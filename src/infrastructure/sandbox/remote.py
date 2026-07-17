"""Production remote sandbox adapter; no host shell or filesystem backend exists here."""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import uuid
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
from psycopg import Connection
from psycopg.errors import CheckViolation

from src.domain.interfaces.ports import (
    PolicySnapshot,
    SandboxLimits,
    SandboxRequest,
    SandboxResult,
    TenantScope,
)
from src.infrastructure.mcp.secure_runtime import CredentialResolver
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]
_EXECUTION_NAMESPACE = uuid.UUID("ff98d869-b80b-54bb-8cd8-0e1318679cc4")
_IMAGE = re.compile(r"^[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}$")
_OPAQUE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_PROBE_PATH = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@/-]{1,255}$")
_EVIDENCE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}:[^\x00-\x1f\x7f]{1,255}$")
_MAX_ARGV_ITEMS = 256
_MAX_ARG_BYTES = 64 * 1024
_MAX_REFS = 256
_MAX_CONTROL_RESPONSE_BYTES = 256 * 1024


class SandboxContractError(ValueError):
    """The caller or remote service violated the isolation contract."""


class SandboxRetryableError(RuntimeError):
    """A transient sandbox condition that is safe to retry by request identity."""

    def __init__(
        self,
        code: str,
        *,
        retry_after: datetime | None = None,
        consume_attempt: bool = False,
    ) -> None:
        super().__init__(code)
        self.retry_after = retry_after
        self.consume_attempt = consume_attempt


@dataclass(frozen=True)
class SandboxAdmission:
    """One durable owner or an exact terminal replay for a sandbox request."""

    execution_id: str
    evidence_ref: str
    lease_owner: str | None
    recovery_required: bool
    replay_result: SandboxResult | None = None
    request_digest: str = ""
    attempt_generation: int = 1
    lease_expires_at: datetime | None = None
    execute_submitted: bool = False


@dataclass(frozen=True)
class _RemoteRecovery:
    phase: str
    workspace_id: str | None = None
    exit_code: int | None = None
    stdout_ref: str | None = None
    stderr_ref: str | None = None
    artifact_refs: tuple[str, ...] = ()
    teardown_ref: str | None = None


class SandboxAuditStore(Protocol):
    def admit(
        self,
        request: SandboxRequest,
        policy: PolicySnapshot,
        *,
        lease_owner: str,
        lease_seconds: int,
    ) -> SandboxAdmission: ...

    def mark_execute_submitted(
        self,
        admission: SandboxAdmission,
        *,
        tenant_id: str,
    ) -> None: ...

    def finish(
        self,
        admission: SandboxAdmission,
        *,
        tenant_id: str,
        status: str,
        workspace_digest: str | None,
        result: SandboxResult,
        teardown_attempted: bool,
        teardown_succeeded: bool,
        remote_teardown_ref: str | None,
    ) -> SandboxResult: ...


@dataclass(frozen=True)
class PostgresSandboxAuditStore:
    """RLS-scoped durable lifecycle evidence for every remote workspace."""

    connect: ConnFactory

    def admit(
        self,
        request: SandboxRequest,
        policy: PolicySnapshot,
        *,
        lease_owner: str,
        lease_seconds: int,
    ) -> SandboxAdmission:
        identity = request.identity
        if not (
            identity.tenant_id == policy.tenant_id == request.policy_snapshot_ref.tenant_id
            and identity.policy_version == policy.policy_version
            and identity.tool_registry_version == policy.tool_registry_version
        ):
            raise SandboxContractError("sandbox_audit_authority_mismatch")
        execution_id = str(
            uuid.uuid5(
                _EXECUTION_NAMESPACE,
                f"{identity.tenant_id}:{identity.run_id}:{request.request_id}",
            )
        )
        evidence_ref = f"audit:sandbox:{execution_id}"
        limits = _canonical_json(asdict(request.limits)).decode("utf-8")
        network = _canonical_json(list(request.network_allowlist)).decode("utf-8")
        credential_hashes = _canonical_json(
            [_digest(item) for item in request.credential_refs]
        ).decode("utf-8")
        authority_digest = _digest(request.authorization_ref)
        request_digest = _request_digest(request)
        try:
            uuid.UUID(lease_owner)
        except (ValueError, AttributeError) as exc:
            raise SandboxContractError("sandbox_lease_owner_invalid") from exc
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 3_600:
            raise SandboxContractError("sandbox_lease_duration_invalid")
        values = (
            execution_id,
            identity.tenant_id,
            identity.run_id,
            request.request_id,
            policy.snapshot_hash,
            identity.tool_registry_version,
            request.image_ref,
            authority_digest,
            network,
            credential_hashes,
            limits,
            evidence_ref,
            request_digest,
        )
        scope = GucTenantScope(
            identity.tenant_id, lease_owner, "platform_service_account"
        )
        with self.connect() as conn, conn.transaction():
            scope.apply(conn)
            try:
                row = conn.execute(
                    "SELECT inserted,claimed,execution_id::text,policy_snapshot_hash,"
                    "tool_registry_version,image_ref,authorization_digest,"
                    "network_allowlist::text,credential_ref_hashes::text,limits::text,"
                    "evidence_ref,request_digest,status,terminal_result::text,"
                    "lease_owner::text,lease_expires_at,attempt_generation,execute_submitted "
                    "FROM app.admit_sandbox_execution_v2("
                    "%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s,%s)",
                    (*values, lease_owner, lease_seconds),
                ).fetchone()
            except CheckViolation as exc:
                if "collided with different authority" in str(exc):
                    raise SandboxContractError(
                        "sandbox request id collided with different authority"
                    ) from exc
                raise
            if row is None:
                raise SandboxContractError("sandbox audit admission was not persisted")
            expected = (
                execution_id,
                policy.snapshot_hash,
                identity.tool_registry_version,
                request.image_ref,
                authority_digest,
                _normalize_json_text(network),
                _normalize_json_text(credential_hashes),
                _normalize_json_text(limits),
                evidence_ref,
                request_digest,
            )
            actual = (
                *row[2:7],
                *(_normalize_json_text(str(item)) for item in row[7:10]),
                row[10],
                row[11],
            )
            if actual != expected:
                raise SandboxContractError("sandbox request id collided with different authority")
            if row[12] != "running":
                if row[13] is None:
                    raise SandboxContractError("sandbox_terminal_result_unavailable")
                result = _sandbox_result_from_json(
                    str(row[13]), request.request_id, evidence_ref
                )
                return SandboxAdmission(
                    execution_id=execution_id,
                    evidence_ref=evidence_ref,
                    lease_owner=None,
                    recovery_required=False,
                    replay_result=result,
                    request_digest=request_digest,
                    attempt_generation=int(row[16]),
                    lease_expires_at=row[15],
                    execute_submitted=bool(row[17]),
                )
            if not row[1] or row[14] != lease_owner:
                raise SandboxRetryableError(
                    "sandbox_execution_in_progress",
                    retry_after=row[15],
                )
        return SandboxAdmission(
            execution_id=execution_id,
            evidence_ref=evidence_ref,
            lease_owner=lease_owner,
            recovery_required=True,
            request_digest=request_digest,
            attempt_generation=int(row[16]),
            lease_expires_at=row[15],
            execute_submitted=bool(row[17]),
        )

    def mark_execute_submitted(
        self,
        admission: SandboxAdmission,
        *,
        tenant_id: str,
    ) -> None:
        if admission.lease_owner is None:
            raise SandboxContractError("sandbox_execute_owner_invalid")
        scope = GucTenantScope(
            tenant_id, admission.lease_owner, "platform_service_account"
        )
        with self.connect() as conn, conn.transaction():
            scope.apply(conn)
            row = conn.execute(
                "SELECT app.mark_sandbox_execute_submitted_v2(%s,%s,%s,%s,%s)",
                (
                    tenant_id,
                    admission.execution_id,
                    admission.request_digest,
                    admission.lease_owner,
                    admission.attempt_generation,
                ),
            ).fetchone()
            if row is None or not row[0]:
                raise SandboxRetryableError(
                    "sandbox_execute_submission_not_recorded",
                    retry_after=admission.lease_expires_at,
                )

    def finish(
        self,
        admission: SandboxAdmission,
        *,
        tenant_id: str,
        status: str,
        workspace_digest: str | None,
        result: SandboxResult,
        teardown_attempted: bool,
        teardown_succeeded: bool,
        remote_teardown_ref: str | None,
    ) -> SandboxResult:
        execution_id = admission.execution_id
        if (
            admission.lease_owner is None
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", admission.request_digest)
            or result.teardown_ref != admission.evidence_ref
        ):
            raise SandboxContractError("sandbox_terminal_owner_invalid")
        if status not in {"succeeded", "failed", "timed_out"}:
            raise SandboxContractError("sandbox terminal audit status is invalid")
        expected_status = (
            "timed_out" if result.timed_out else "succeeded" if result.success else "failed"
        )
        expected_success = (
            result.exit_code == 0
            and result.error_code is None
            and teardown_succeeded
            and not result.timed_out
        )
        if status != expected_status or result.success is not expected_success:
            raise SandboxContractError("sandbox_terminal_result_inconsistent")
        if (
            not teardown_attempted
            or not teardown_succeeded
            or remote_teardown_ref is None
        ):
            raise SandboxContractError("sandbox_teardown_evidence_inconsistent")
        if any(
            not isinstance(item, str) or not item.startswith("artifact:") or len(item) > 2048
            for item in result.artifact_refs
        ):
            raise SandboxContractError("sandbox audit output refs are invalid")
        if workspace_digest is not None and not re.fullmatch(
            r"sha256:[0-9a-f]{64}", workspace_digest
        ):
            raise SandboxContractError("sandbox audit workspace digest is invalid")
        if remote_teardown_ref is not None and not remote_teardown_ref.startswith(
            "teardown:sandbox:"
        ):
            raise SandboxContractError("sandbox audit teardown ref is invalid")
        refs_json = _canonical_json(list(result.artifact_refs)).decode("utf-8")
        result_json = _sandbox_result_json(result)
        scope = GucTenantScope(
            tenant_id, admission.lease_owner, "platform_service_account"
        )
        with self.connect() as conn, conn.transaction():
            scope.apply(conn)
            teardown = conn.execute(
                "SELECT app.record_sandbox_teardown_v2(%s,%s,%s,%s,%s,%s)",
                (
                    tenant_id,
                    execution_id,
                    admission.request_digest,
                    admission.lease_owner,
                    admission.attempt_generation,
                    remote_teardown_ref,
                ),
            ).fetchone()
            if teardown is None or not teardown[0]:
                raise SandboxContractError("sandbox teardown audit is missing or conflicting")
            row = conn.execute(
                "SELECT app.finalize_sandbox_execution_v2("
                "%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb)::text",
                (
                    tenant_id,
                    execution_id,
                    admission.request_digest,
                    admission.lease_owner,
                    admission.attempt_generation,
                    status,
                    workspace_digest,
                    refs_json,
                    result.error_code,
                    result_json,
                ),
            ).fetchone()
            if row is None or row[0] is None:
                existing = conn.execute(
                    "SELECT status,workspace_digest,output_refs::text,error_code,"
                    "teardown_attempted,teardown_succeeded,remote_teardown_ref,"
                    "terminal_result::text FROM app.recover_sandbox_execution_v2("
                    "%s,%s,%s,%s,%s)",
                    (
                        tenant_id,
                        execution_id,
                        admission.request_digest,
                        admission.lease_owner,
                        admission.attempt_generation,
                    ),
                ).fetchone()
                expected = (
                    status,
                    workspace_digest,
                    _normalize_json_text(refs_json),
                    result.error_code,
                    teardown_attempted,
                    teardown_succeeded,
                    remote_teardown_ref,
                    _normalize_json_text(result_json),
                )
                if existing is None:
                    raise SandboxContractError(
                        "sandbox terminal audit is missing or conflicting"
                    )
                actual = (
                    existing[0],
                    existing[1],
                    _normalize_json_text(str(existing[2])),
                    existing[3],
                    existing[4],
                    existing[5],
                    existing[6],
                    _normalize_json_text(str(existing[7])),
                )
                if actual != expected:
                    raise SandboxContractError("sandbox terminal audit is missing or conflicting")
                return _sandbox_result_from_json(
                    str(existing[7]), result.request_id, result.teardown_ref
                )
            return _sandbox_result_from_json(str(row[0]), result.request_id, result.teardown_ref)


@dataclass
class RemoteSandboxAdapter:
    """HTTP adapter with a DB lease and a durable remote request ledger.

    The pinned ``sandbox.v1`` service must serialize create/execute/teardown by
    ``(tenant_id, run_id, request_id, request_digest)`` and retain the status
    record (including a teardown tombstone) longer than Store OS retry
    retention.  Recovery reads that record before any mutation.  An expired DB
    lease alone never authorizes replaying a remote effect.
    """

    endpoint: str
    api_version: str
    control_credential_ref: str
    credential_resolver: CredentialResolver
    audit_store: SandboxAuditStore
    max_limits: SandboxLimits
    allowed_network_hosts: frozenset[str]
    allowed_secret_refs: frozenset[str]
    client: Any

    def __post_init__(self) -> None:
        parsed = urlsplit(self.endpoint)
        if parsed.scheme != "https" or not parsed.hostname or parsed.query or parsed.fragment:
            raise SandboxContractError("remote sandbox endpoint must be a pinned HTTPS origin")
        if parsed.path not in {"", "/"} or parsed.username or parsed.password:
            raise SandboxContractError("remote sandbox endpoint cannot contain path or userinfo")
        if not self.api_version or any(ch.isspace() for ch in self.api_version):
            raise SandboxContractError("remote sandbox API version must be pinned")
        _validate_credential_ref(self.control_credential_ref)
        for credential_ref in self.allowed_secret_refs:
            _validate_credential_ref(credential_ref)
        normalized_hosts = frozenset(_network_host(item) for item in self.allowed_network_hosts)
        if normalized_hosts != self.allowed_network_hosts:
            raise SandboxContractError("sandbox network allowlist must contain canonical hostnames")
        _validate_limits(self.max_limits, None)
        self.endpoint = self.endpoint.rstrip("/")

    def readiness_probe(
        self,
        *,
        tenant_id: str,
        timeout_ms: int,
        health_path: str,
        execution_path: str,
        profile: str,
        health_evidence_ref: str,
        execution_evidence_ref: str,
    ) -> None:
        """Run the control-plane health and isolated no-side-effect execution contract."""

        if (
            not _OPAQUE_ID.fullmatch(tenant_id)
            or not _OPAQUE_ID.fullmatch(profile)
            or type(timeout_ms) is not int
            or not 100 <= timeout_ms <= 5_000
            or not _probe_path(health_path)
            or not _probe_path(execution_path)
            or health_path == execution_path
            or not _EVIDENCE.fullmatch(health_evidence_ref)
            or not _EVIDENCE.fullmatch(execution_evidence_ref)
        ):
            raise SandboxContractError("sandbox_readiness_contract_invalid")
        headers = self._headers(tenant_id)
        per_request_timeout = timeout_ms / 2_000
        health_probe_id = f"readiness-{secrets.token_hex(16)}"
        health = self._request_json(
            "POST",
            health_path,
            body={
                "api_version": self.api_version,
                "tenant_id": tenant_id,
                "probe": "health",
                "probe_id": health_probe_id,
            },
            headers={**headers, "Idempotency-Key": health_probe_id},
            timeout_seconds=per_request_timeout,
        )
        if health != {
            "api_version": self.api_version,
            "tenant_id": tenant_id,
            "probe": "health",
            "probe_id": health_probe_id,
            "status": "ok",
            "evidence_ref": health_evidence_ref,
        }:
            raise SandboxContractError("sandbox_health_evidence_invalid")
        execution_probe_id = f"readiness-{secrets.token_hex(16)}"
        execution = self._request_json(
            "POST",
            execution_path,
            body={
                "api_version": self.api_version,
                "tenant_id": tenant_id,
                "probe": "no_side_effect_execution",
                "probe_id": execution_probe_id,
                "profile": profile,
                "side_effects": "none",
            },
            headers={**headers, "Idempotency-Key": execution_probe_id},
            timeout_seconds=per_request_timeout,
        )
        if execution != {
            "api_version": self.api_version,
            "tenant_id": tenant_id,
            "probe": "no_side_effect_execution",
            "probe_id": execution_probe_id,
            "profile": profile,
            "side_effects": False,
            "executed": True,
            "status": "ok",
            "evidence_ref": execution_evidence_ref,
        }:
            raise SandboxContractError("sandbox_execution_evidence_invalid")
        recovery_probe_id = f"readiness-{secrets.token_hex(16)}"
        recovery_digest = _digest(f"{tenant_id}:readiness:{recovery_probe_id}")
        recovery = self._request_json(
            "GET",
            f"/v1/executions/by-request/{recovery_probe_id}",
            body=None,
            headers={
                **headers,
                "X-StoreOS-Tenant-ID": tenant_id,
                "X-StoreOS-Run-ID": "readiness",
                "X-StoreOS-Request-Digest": recovery_digest,
            },
            timeout_seconds=per_request_timeout,
        )
        if recovery != {
            "api_version": self.api_version,
            "tenant_id": tenant_id,
            "run_id": "readiness",
            "request_id": recovery_probe_id,
            "request_digest": recovery_digest,
            "phase": "not_found",
        }:
            raise SandboxContractError("sandbox_recovery_evidence_invalid")

    def execute(
        self,
        request: SandboxRequest,
        policy: PolicySnapshot,
        scope: TenantScope,
    ) -> SandboxResult:
        self._validate_request(request, policy, scope)
        lease_owner = str(uuid.uuid4())
        lease_seconds = math.ceil(
            (
                min(request.limits.timeout_ms, 30_000)
                + request.limits.timeout_ms
                + 10_000
            )
            / 1_000
        ) + 30
        admission = self.audit_store.admit(
            request,
            policy,
            lease_owner=lease_owner,
            lease_seconds=lease_seconds,
        )
        if admission.replay_result is not None:
            return admission.replay_result
        identity = request.identity
        workspace_id: str | None = None
        workspace_digest: str | None = None
        remote_teardown_ref: str | None = None
        teardown_attempted = False
        teardown_succeeded = False
        create_attempted = False
        output_refs: tuple[str, ...] = ()
        stdout_ref: str | None = None
        stderr_ref: str | None = None
        exit_code: int | None = None
        error_code: str | None = None
        timed_out = False
        deferred_error: SandboxRetryableError | None = None
        execute_submitted = admission.execute_submitted
        retry_after = admission.lease_expires_at or (
            datetime.now(UTC) + timedelta(seconds=lease_seconds)
        )
        try:
            headers = self._headers(identity.tenant_id)
        except Exception as exc:
            error_code = (
                str(exc)
                if isinstance(exc, SandboxContractError)
                else "sandbox_control_credential_unavailable"
            )
            teardown_attempted = True
            teardown_succeeded = True
            remote_teardown_ref = _absence_teardown_ref(request, "local-preflight")
            result = SandboxResult(
                request_id=request.request_id,
                success=False,
                exit_code=None,
                stdout_ref=None,
                stderr_ref=None,
                artifact_refs=(),
                teardown_ref=admission.evidence_ref,
                error_code=error_code,
            )
            return self.audit_store.finish(
                admission,
                tenant_id=identity.tenant_id,
                status="failed",
                workspace_digest=None,
                result=result,
                teardown_attempted=teardown_attempted,
                teardown_succeeded=teardown_succeeded,
                remote_teardown_ref=remote_teardown_ref,
            )
        try:
            recovery = self._recover(request, headers)
        except SandboxRetryableError as exc:
            raise SandboxRetryableError(
                str(exc),
                retry_after=retry_after,
            ) from exc
        if recovery.phase == "executing":
            if not execute_submitted:
                self.audit_store.mark_execute_submitted(
                    admission,
                    tenant_id=identity.tenant_id,
                )
            raise SandboxRetryableError(
                "sandbox_recovery_in_progress",
                retry_after=retry_after,
            )
        workspace_id = recovery.workspace_id
        if workspace_id is not None:
            workspace_digest = _digest(workspace_id)
            create_attempted = True
        if recovery.phase in {"executed", "torn_down"}:
            if not execute_submitted:
                self.audit_store.mark_execute_submitted(
                    admission,
                    tenant_id=identity.tenant_id,
                )
                execute_submitted = True
            exit_code = recovery.exit_code
            stdout_ref = recovery.stdout_ref
            stderr_ref = recovery.stderr_ref
            output_refs = recovery.artifact_refs
            error_code = None if exit_code == 0 else "sandbox_process_failed"
        if recovery.phase == "torn_down":
            remote_teardown_ref = recovery.teardown_ref
            teardown_attempted = True
            teardown_succeeded = True
        try:
            if recovery.phase == "not_found" and not execute_submitted:
                create_attempted = True
                try:
                    created = self._post(
                        "/v1/workspaces",
                        self._create_payload(request, policy),
                        headers,
                        timeout_ms=min(request.limits.timeout_ms, 30_000),
                    )
                    workspace_id = self._workspace(created, request)
                    workspace_digest = _digest(workspace_id)
                    recovery = _RemoteRecovery("created", workspace_id=workspace_id)
                except (TimeoutError, httpx.TransportError):
                    try:
                        recovery = self._recover(request, headers)
                    except SandboxRetryableError:
                        deferred_error = SandboxRetryableError(
                            "sandbox_create_reconciliation_pending",
                            retry_after=retry_after,
                        )
                    else:
                        workspace_id = recovery.workspace_id
                        workspace_digest = (
                            _digest(workspace_id) if workspace_id is not None else None
                        )
                        if recovery.phase == "not_found":
                            error_code = "sandbox_pre_execution_transient"
                            teardown_attempted = True
                            teardown_succeeded = True
                            remote_teardown_ref = _absence_teardown_ref(
                                request, "remote-ledger-not-found"
                            )
                        elif recovery.phase == "executing":
                            if not execute_submitted:
                                self.audit_store.mark_execute_submitted(
                                    admission,
                                    tenant_id=identity.tenant_id,
                                )
                                execute_submitted = True
                            deferred_error = SandboxRetryableError(
                                "sandbox_recovery_in_progress",
                                retry_after=retry_after,
                            )
                        elif recovery.phase in {"executed", "torn_down"}:
                            if not execute_submitted:
                                self.audit_store.mark_execute_submitted(
                                    admission,
                                    tenant_id=identity.tenant_id,
                                )
                                execute_submitted = True
                            exit_code = recovery.exit_code
                            stdout_ref = recovery.stdout_ref
                            stderr_ref = recovery.stderr_ref
                            output_refs = recovery.artifact_refs
                            error_code = (
                                None if exit_code == 0 else "sandbox_process_failed"
                            )
                            if recovery.phase == "torn_down":
                                remote_teardown_ref = recovery.teardown_ref
                                teardown_attempted = True
                                teardown_succeeded = True
            if (
                recovery.phase in {"not_found", "created"}
                and error_code is None
                and deferred_error is None
                and execute_submitted
            ):
                error_code = "sandbox_execute_outcome_unknown"
                create_attempted = True
            if (
                recovery.phase in {"not_found", "created"}
                and error_code is None
                and deferred_error is None
                and not execute_submitted
            ):
                if workspace_id is None:
                    raise SandboxContractError("sandbox_recovery_workspace_missing")
                self.audit_store.mark_execute_submitted(
                    admission,
                    tenant_id=identity.tenant_id,
                )
                execute_submitted = True
                try:
                    executed = self._post(
                        f"/v1/workspaces/{workspace_id}/execute",
                        {
                            "api_version": self.api_version,
                            "tenant_id": identity.tenant_id,
                            "run_id": identity.run_id,
                            "request_id": request.request_id,
                            "request_digest": _request_digest(request),
                            "argv": list(request.argv),
                            "shell": False,
                            "max_output_bytes": request.limits.max_output_bytes,
                            "max_artifact_bytes": request.limits.max_artifact_bytes,
                        },
                        headers,
                        timeout_ms=request.limits.timeout_ms,
                    )
                    exit_code, stdout_ref, stderr_ref, output_refs = self._execution(
                        executed, request, workspace_id
                    )
                    error_code = None if exit_code == 0 else "sandbox_process_failed"
                except (TimeoutError, httpx.TransportError):
                    try:
                        reconciled = self._recover(request, headers)
                    except SandboxRetryableError:
                        error_code = "sandbox_execute_outcome_unknown"
                    else:
                        if reconciled.phase == "executing":
                            deferred_error = SandboxRetryableError(
                                "sandbox_recovery_in_progress",
                                retry_after=retry_after,
                            )
                        elif reconciled.phase in {"executed", "torn_down"}:
                            workspace_id = reconciled.workspace_id
                            workspace_digest = (
                                _digest(workspace_id) if workspace_id is not None else None
                            )
                            exit_code = reconciled.exit_code
                            stdout_ref = reconciled.stdout_ref
                            stderr_ref = reconciled.stderr_ref
                            output_refs = reconciled.artifact_refs
                            error_code = (
                                None if exit_code == 0 else "sandbox_process_failed"
                            )
                            if reconciled.phase == "torn_down":
                                remote_teardown_ref = reconciled.teardown_ref
                                teardown_attempted = True
                                teardown_succeeded = True
                        else:
                            error_code = "sandbox_execute_outcome_unknown"
        except SandboxRetryableError as exc:
            deferred_error = SandboxRetryableError(
                str(exc),
                retry_after=exc.retry_after or retry_after,
                consume_attempt=exc.consume_attempt,
            )
        except Exception as exc:
            error_code = (
                str(exc) if isinstance(exc, SandboxContractError) else "sandbox_remote_error"
            )
        finally:
            if deferred_error is not None:
                raise deferred_error
            teardown_failure: Exception | None = None
            if create_attempted and not teardown_succeeded:
                teardown_attempted = True
                try:
                    teardown_path = (
                        f"/v1/workspaces/{workspace_id}"
                        if workspace_id is not None
                        else f"/v1/workspaces/by-request/{request.request_id}"
                    )
                    teardown_payload = self._request_json(
                        "DELETE",
                        teardown_path,
                        body={
                            "api_version": self.api_version,
                            "tenant_id": identity.tenant_id,
                            "run_id": identity.run_id,
                            "request_id": request.request_id,
                            "request_digest": _request_digest(request),
                            "workspace_id": workspace_id,
                            "destroy": True,
                        },
                        headers={
                            **headers,
                            "Idempotency-Key": f"{request.request_id}:teardown",
                        },
                        timeout_seconds=10,
                    )
                    remote_teardown_ref = self._teardown(
                        teardown_payload, request, workspace_id
                    )
                    teardown_succeeded = True
                except Exception as exc:
                    teardown_failure = exc
                    teardown_succeeded = False
                    if error_code is None:
                        error_code = (
                            str(exc)
                            if isinstance(exc, SandboxContractError)
                            else "sandbox_teardown_failed"
                        )
            if create_attempted and not teardown_succeeded:
                if isinstance(teardown_failure, SandboxContractError):
                    raise teardown_failure
                if isinstance(
                    teardown_failure,
                    (TimeoutError, httpx.TransportError),
                ):
                    raise SandboxRetryableError(
                        "sandbox_teardown_incomplete",
                        retry_after=retry_after,
                    ) from teardown_failure
                raise SandboxContractError("sandbox_teardown_incomplete") from teardown_failure
            terminal_status = (
                "timed_out" if timed_out else "succeeded" if error_code is None else "failed"
            )
            result = SandboxResult(
                request_id=request.request_id,
                success=error_code is None and exit_code == 0 and teardown_succeeded,
                exit_code=exit_code,
                stdout_ref=stdout_ref,
                stderr_ref=stderr_ref,
                artifact_refs=output_refs,
                teardown_ref=admission.evidence_ref,
                timed_out=timed_out,
                error_code=error_code,
            )
            persisted = self.audit_store.finish(
                admission,
                tenant_id=identity.tenant_id,
                status=terminal_status,
                workspace_digest=workspace_digest,
                result=result,
                teardown_attempted=teardown_attempted,
                teardown_succeeded=teardown_succeeded,
                remote_teardown_ref=remote_teardown_ref,
            )
        return persisted

    def _validate_request(
        self, request: SandboxRequest, policy: PolicySnapshot, scope: TenantScope
    ) -> None:
        identity = request.identity
        if not request.request_id or not _OPAQUE_ID.fullmatch(request.request_id):
            raise SandboxContractError("sandbox_request_id_invalid")
        if not (
            identity.tenant_id
            == policy.tenant_id
            == request.policy_snapshot_ref.tenant_id
            == scope.tenant_id
        ):
            raise SandboxContractError("sandbox_tenant_mismatch")
        ref = request.policy_snapshot_ref
        frozen = (
            ref.snapshot_hash,
            ref.policy_version,
            ref.tool_registry_version,
            ref.model_policy_version,
            ref.tool_policy_version,
            ref.budget_policy_version,
            ref.approval_policy_version,
            ref.data_classification_policy_ref,
            ref.redaction_policy_ref,
            ref.trace_policy_ref,
            ref.delegation_policy_ref,
            ref.delegation_policy_version,
            ref.delegation_policy_hash,
            ref.compiled_authorization_digest,
            ref.revocation_epoch,
        )
        current = (
            policy.snapshot_hash,
            policy.policy_version,
            policy.tool_registry_version,
            policy.model_policy_version,
            policy.tool_policy_version,
            policy.budget_policy_version,
            policy.approval_policy_version,
            policy.data_classification_policy_ref,
            policy.redaction_policy_ref,
            policy.trace_policy_ref,
            policy.delegation_policy_ref,
            policy.delegation_policy_version,
            policy.delegation_policy_hash,
            policy.compiled_authorization_digest,
            policy.revocation_epoch,
        )
        if frozen != current:
            raise SandboxContractError("sandbox_policy_snapshot_mismatch")
        if not (
            identity.policy_version == policy.policy_version
            and identity.tool_registry_version == policy.tool_registry_version
            and identity.model_policy_version == policy.model_policy_version
        ):
            raise SandboxContractError("sandbox_runtime_version_mismatch")
        if policy.allowed_tools.get("sandbox_execute") != "R3":
            raise SandboxContractError("sandbox_not_in_policy_allowlist")
        if not request.authorization_ref.startswith("tool-auth:v1:"):
            raise SandboxContractError("sandbox_authorization_receipt_missing")
        if not _IMAGE.fullmatch(request.image_ref):
            raise SandboxContractError("sandbox_image_must_be_digest_pinned")
        if not request.argv or len(request.argv) > _MAX_ARGV_ITEMS:
            raise SandboxContractError("sandbox_argv_invalid")
        if any(not isinstance(item, str) or "\x00" in item for item in request.argv):
            raise SandboxContractError("sandbox_argv_invalid")
        if sum(len(item.encode("utf-8")) for item in request.argv) > _MAX_ARG_BYTES:
            raise SandboxContractError("sandbox_argv_too_large")
        if len(request.input_refs) > _MAX_REFS or any(
            not _artifact_ref(item, identity.tenant_id, identity.run_id)
            for item in request.input_refs
        ):
            raise SandboxContractError("sandbox_input_ref_invalid")
        requested_hosts = frozenset(_network_host(item) for item in request.network_allowlist)
        if requested_hosts != frozenset(request.network_allowlist):
            raise SandboxContractError("sandbox_network_host_invalid")
        if not requested_hosts.issubset(self.allowed_network_hosts):
            raise SandboxContractError("sandbox_network_not_allowlisted")
        if len(request.credential_refs) > _MAX_REFS:
            raise SandboxContractError("sandbox_secret_allowlist_exceeded")
        for credential_ref in request.credential_refs:
            _validate_credential_ref(credential_ref)
            if credential_ref not in self.allowed_secret_refs:
                raise SandboxContractError("sandbox_secret_not_allowlisted")
        _validate_limits(request.limits, self.max_limits)
        _validate_policy_limits(request.limits, policy)

    def _headers(self, tenant_id: str) -> dict[str, str]:
        secret = self.credential_resolver.resolve(self.control_credential_ref, tenant_id)
        if not isinstance(secret, str) or not secret or secret.startswith("cred://"):
            raise SandboxContractError("sandbox_control_credential_unavailable")
        return {
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "X-StoreOS-Sandbox-Version": self.api_version,
        }

    def _create_payload(
        self, request: SandboxRequest, policy: PolicySnapshot
    ) -> dict[str, Any]:
        identity = request.identity
        return {
            "api_version": self.api_version,
            "tenant_id": identity.tenant_id,
            "run_id": identity.run_id,
            "request_id": request.request_id,
            "request_digest": _request_digest(request),
            "policy_snapshot_hash": policy.snapshot_hash,
            "tool_registry_version": identity.tool_registry_version,
            "image_ref": request.image_ref,
            "workspace": {
                "ephemeral": True,
                "root_filesystem": "ephemeral",
                "host_mounts": [],
                "mounts": [],
            },
            "network": {
                "mode": "allowlist" if request.network_allowlist else "deny",
                "allowlist": list(request.network_allowlist),
            },
            "credential_refs": list(request.credential_refs),
            "input_refs": list(request.input_refs),
            "limits": asdict(request.limits),
        }

    def _recover(
        self, request: SandboxRequest, headers: Mapping[str, str]
    ) -> _RemoteRecovery:
        """Read the remote durable request ledger before replaying any effect."""

        request_digest = _request_digest(request)
        try:
            payload = self._request_json(
                "GET",
                f"/v1/executions/by-request/{request.request_id}",
                body=None,
                headers={
                    **headers,
                    "X-StoreOS-Tenant-ID": request.identity.tenant_id,
                    "X-StoreOS-Run-ID": request.identity.run_id,
                    "X-StoreOS-Request-Digest": request_digest,
                },
                timeout_seconds=min(request.limits.timeout_ms / 1_000, 10),
            )
        except SandboxContractError:
            raise
        except Exception as exc:
            raise SandboxRetryableError("sandbox_recovery_status_unavailable") from exc
        if not isinstance(payload, Mapping):
            raise SandboxContractError("sandbox_recovery_status_invalid")
        expected = {
            "api_version": self.api_version,
            "tenant_id": request.identity.tenant_id,
            "run_id": request.identity.run_id,
            "request_id": request.request_id,
            "request_digest": request_digest,
        }
        if any(payload.get(key) != value for key, value in expected.items()):
            raise SandboxContractError("sandbox_recovery_authority_mismatch")
        phase = payload.get("phase")
        if phase not in {"not_found", "created", "executing", "executed", "torn_down"}:
            raise SandboxContractError("sandbox_recovery_phase_invalid")
        if phase == "not_found":
            return _RemoteRecovery(phase)
        workspace_id = self._workspace(payload, request)
        if phase in {"created", "executing"}:
            return _RemoteRecovery(phase, workspace_id=workspace_id)
        exit_code, stdout_ref, stderr_ref, artifact_refs = self._execution(
            payload, request, workspace_id
        )
        teardown_ref = (
            self._teardown(payload, request, workspace_id)
            if phase == "torn_down"
            else None
        )
        return _RemoteRecovery(
            phase,
            workspace_id,
            exit_code,
            stdout_ref,
            stderr_ref,
            artifact_refs,
            teardown_ref,
        )

    def _post(
        self, path: str, body: Mapping[str, Any], headers: Mapping[str, str], *, timeout_ms: int
    ) -> Mapping[str, Any]:
        request_id = body.get("request_id")
        if not isinstance(request_id, str) or not _OPAQUE_ID.fullmatch(request_id):
            raise SandboxContractError("sandbox_request_id_invalid")
        operation = "create" if path == "/v1/workspaces" else "execute"
        payload = self._request_json(
            "POST",
            path,
            body=body,
            headers={**headers, "Idempotency-Key": f"{request_id}:{operation}"},
            timeout_seconds=timeout_ms / 1000,
        )
        if not isinstance(payload, Mapping):
            raise SandboxContractError("sandbox_response_invalid")
        return payload

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        body: Mapping[str, Any] | None,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> Any:
        """Read one control-plane response with a hard streaming byte ceiling."""

        url = f"{self.endpoint}{path}"
        stream = getattr(self.client, "stream", None)
        if callable(stream):
            kwargs: dict[str, Any] = {
                "headers": dict(headers),
                "timeout": timeout_seconds,
            }
            if body is not None:
                kwargs["json"] = dict(body)
            with stream(method, url, **kwargs) as response:
                response.raise_for_status()
                encoded = self._bounded_response_bytes(response)
        else:  # deterministic injected test clients
            request = getattr(self.client, method.lower())
            kwargs = {"headers": dict(headers), "timeout": timeout_seconds}
            if body is not None:
                kwargs["json"] = dict(body)
            response = request(url, **kwargs)
            response.raise_for_status()
            encoded = self._bounded_response_bytes(response)
        try:
            return json.loads(encoded)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SandboxContractError("sandbox_response_invalid") from exc

    @staticmethod
    def _bounded_response_bytes(response: Any) -> bytes:
        headers = getattr(response, "headers", {})
        content_length = headers.get("Content-Length") if isinstance(headers, Mapping) else None
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except ValueError as exc:
                raise SandboxContractError("sandbox_response_invalid") from exc
            if declared_length < 0:
                raise SandboxContractError("sandbox_response_invalid")
            if declared_length > _MAX_CONTROL_RESPONSE_BYTES:
                raise SandboxContractError("sandbox_response_too_large")
        iterator = getattr(response, "iter_bytes", None)
        if callable(iterator):
            chunks: list[bytes] = []
            total = 0
            for chunk in iterator():
                total += len(chunk)
                if total > _MAX_CONTROL_RESPONSE_BYTES:
                    raise SandboxContractError("sandbox_response_too_large")
                chunks.append(chunk)
            return b"".join(chunks)
        encoded = bytes(response.content)
        if len(encoded) > _MAX_CONTROL_RESPONSE_BYTES:
            raise SandboxContractError("sandbox_response_too_large")
        return encoded

    def _workspace(self, payload: Mapping[str, Any], request: SandboxRequest) -> str:
        if payload.get("api_version") != self.api_version:
            raise SandboxContractError("sandbox_api_version_drift")
        if payload.get("tenant_id") != request.identity.tenant_id:
            raise SandboxContractError("sandbox_workspace_tenant_mismatch")
        if payload.get("run_id") != request.identity.run_id:
            raise SandboxContractError("sandbox_workspace_run_mismatch")
        if payload.get("request_id") != request.request_id:
            raise SandboxContractError("sandbox_workspace_request_mismatch")
        if payload.get("request_digest") != _request_digest(request):
            raise SandboxContractError("sandbox_workspace_digest_mismatch")
        workspace_id = payload.get("workspace_id")
        if not isinstance(workspace_id, str) or not _OPAQUE_ID.fullmatch(workspace_id):
            raise SandboxContractError("sandbox_workspace_id_invalid")
        return workspace_id

    def _execution(
        self,
        payload: Mapping[str, Any],
        request: SandboxRequest,
        workspace_id: str,
    ) -> tuple[int, str | None, str | None, tuple[str, ...]]:
        if any(key in payload for key in ("stdout", "stderr", "output", "content")):
            raise SandboxContractError("sandbox_inline_output_forbidden")
        if payload.get("api_version") != self.api_version:
            raise SandboxContractError("sandbox_api_version_drift")
        if payload.get("tenant_id") != request.identity.tenant_id:
            raise SandboxContractError("sandbox_output_tenant_mismatch")
        if payload.get("run_id") != request.identity.run_id:
            raise SandboxContractError("sandbox_output_run_mismatch")
        if payload.get("request_id") != request.request_id:
            raise SandboxContractError("sandbox_output_request_mismatch")
        if payload.get("request_digest") != _request_digest(request):
            raise SandboxContractError("sandbox_output_digest_mismatch")
        if payload.get("workspace_id") != workspace_id:
            raise SandboxContractError("sandbox_output_workspace_mismatch")
        exit_code = payload.get("exit_code")
        if not isinstance(exit_code, int) or isinstance(exit_code, bool):
            raise SandboxContractError("sandbox_exit_code_invalid")
        stdout_ref = _optional_artifact(payload.get("stdout_ref"), request)
        stderr_ref = _optional_artifact(payload.get("stderr_ref"), request)
        artifacts = payload.get("artifact_refs", [])
        if not isinstance(artifacts, list) or len(artifacts) > _MAX_REFS:
            raise SandboxContractError("sandbox_artifact_refs_invalid")
        refs = tuple(artifacts)
        if any(
            not isinstance(item, str)
            or not _artifact_ref(item, request.identity.tenant_id, request.identity.run_id)
            for item in refs
        ):
            raise SandboxContractError("sandbox_artifact_ref_invalid")
        all_refs = tuple(item for item in (stdout_ref, stderr_ref, *refs) if item is not None)
        if len(set(all_refs)) != len(all_refs):
            raise SandboxContractError("sandbox_artifact_ref_duplicate")
        return exit_code, stdout_ref, stderr_ref, refs

    def _teardown(
        self, payload: Any, request: SandboxRequest, workspace_id: str | None
    ) -> str:
        if not isinstance(payload, Mapping) or payload.get("api_version") != self.api_version:
            raise SandboxContractError("sandbox_teardown_evidence_invalid")
        if payload.get("tenant_id") != request.identity.tenant_id:
            raise SandboxContractError("sandbox_teardown_tenant_mismatch")
        if payload.get("run_id") != request.identity.run_id:
            raise SandboxContractError("sandbox_teardown_run_mismatch")
        if payload.get("request_id") != request.request_id:
            raise SandboxContractError("sandbox_teardown_request_mismatch")
        if payload.get("request_digest") != _request_digest(request):
            raise SandboxContractError("sandbox_teardown_digest_mismatch")
        actual_workspace = payload.get("workspace_id")
        if not isinstance(actual_workspace, str) or not _OPAQUE_ID.fullmatch(actual_workspace):
            raise SandboxContractError("sandbox_teardown_workspace_invalid")
        if workspace_id is not None and actual_workspace != workspace_id:
            raise SandboxContractError("sandbox_teardown_workspace_mismatch")
        teardown_ref = payload.get("teardown_ref")
        if not isinstance(teardown_ref, str) or not teardown_ref.startswith("teardown:sandbox:"):
            raise SandboxContractError("sandbox_teardown_ref_invalid")
        return teardown_ref


def build_remote_sandbox_adapter(
    *,
    endpoint: str,
    api_version: str,
    control_credential_ref: str,
    credential_resolver: CredentialResolver,
    audit_store: SandboxAuditStore,
    max_limits: SandboxLimits,
    allowed_network_hosts: frozenset[str] = frozenset(),
    allowed_secret_refs: frozenset[str] = frozenset(),
    client: Any | None = None,
) -> RemoteSandboxAdapter:
    """Composition API for the only production execution backend: remote isolation."""

    return RemoteSandboxAdapter(
        endpoint=endpoint,
        api_version=api_version,
        control_credential_ref=control_credential_ref,
        credential_resolver=credential_resolver,
        audit_store=audit_store,
        max_limits=max_limits,
        allowed_network_hosts=allowed_network_hosts,
        allowed_secret_refs=allowed_secret_refs,
        client=client or httpx.Client(),
    )


def _validate_limits(requested: SandboxLimits, maximum: SandboxLimits | None) -> None:
    values = asdict(requested)
    if any(
        not isinstance(value, int) or isinstance(value, bool) or value <= 0
        for value in values.values()
    ):
        raise SandboxContractError("sandbox_limits_must_be_positive")
    if maximum is not None:
        maximum_values = asdict(maximum)
        if any(values[key] > maximum_values[key] for key in values):
            raise SandboxContractError("sandbox_limits_exceed_server_maximum")


def _validate_policy_limits(limits: SandboxLimits, policy: PolicySnapshot) -> None:
    pairs = {
        "sandbox_cpu_millis": limits.cpu_millis,
        "sandbox_memory_mb": limits.memory_mb,
        "sandbox_max_processes": limits.max_processes,
        "sandbox_timeout_ms": limits.timeout_ms,
        "sandbox_max_output_bytes": limits.max_output_bytes,
        "sandbox_max_artifact_bytes": limits.max_artifact_bytes,
    }
    for key, requested in pairs.items():
        cap = policy.budget_caps.get(key, 0)
        if cap < 0 or (cap and requested > cap):
            raise SandboxContractError("sandbox_policy_limit_exceeded")


def _optional_artifact(value: Any, request: SandboxRequest) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _artifact_ref(
        value, request.identity.tenant_id, request.identity.run_id
    ):
        raise SandboxContractError("sandbox_stream_ref_invalid")
    return value


def _artifact_ref(value: str, tenant_id: str, run_id: str) -> bool:
    prefixes = (
        f"artifact:mcp:{tenant_id}/agent-runs/{run_id}/",
        f"artifact:sandbox:{tenant_id}/agent-runs/{run_id}/",
        f"artifact://{tenant_id}/{run_id}/",
    )
    if (
        len(value) > 2048
        or any(char in value for char in ("\\", "?", "#", "%"))
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        return False
    prefix = next((item for item in prefixes if value.startswith(item)), None)
    if prefix is None:
        return False
    tail = value.removeprefix(prefix)
    return bool(tail) and all(part not in {"", ".", ".."} for part in tail.split("/"))


def _network_host(value: str) -> str:
    if not isinstance(value, str) or not value or value != value.lower():
        raise SandboxContractError("sandbox_network_host_invalid")
    parsed = urlsplit(f"//{value}")
    if (
        not parsed.hostname
        or parsed.path
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
        or parsed.hostname != value
    ):
        raise SandboxContractError("sandbox_network_host_invalid")
    return value


def _probe_path(value: str) -> bool:
    return bool(
        _PROBE_PATH.fullmatch(value)
        and "//" not in value
        and all(part not in {".", ".."} for part in value.split("/"))
    )


def _validate_credential_ref(value: str) -> None:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "cred"
        or not parsed.netloc
        or parsed.path in {"", "/"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise SandboxContractError("sandbox_credentials_must_be_refs")


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _request_digest(request: SandboxRequest) -> str:
    return f"sha256:{hashlib.sha256(_canonical_json(asdict(request))).hexdigest()}"


def _absence_teardown_ref(request: SandboxRequest, reason: str) -> str:
    """Reference a verified no-workspace/no-remote-effect cleanup condition."""

    digest = hashlib.sha256(
        f"{_request_digest(request)}:{reason}".encode()
    ).hexdigest()[:48]
    return f"teardown:sandbox:absence-{digest}"


def _sandbox_result_json(result: SandboxResult) -> str:
    return _canonical_json(asdict(result)).decode("utf-8")


def _sandbox_result_from_json(
    value: str, request_id: str, evidence_ref: str
) -> SandboxResult:
    try:
        payload = json.loads(value)
    except (TypeError, json.JSONDecodeError) as exc:
        raise SandboxContractError("sandbox_terminal_result_invalid") from exc
    keys = {
        "request_id",
        "success",
        "exit_code",
        "stdout_ref",
        "stderr_ref",
        "artifact_refs",
        "teardown_ref",
        "timed_out",
        "error_code",
    }
    if not isinstance(payload, dict) or set(payload) != keys:
        raise SandboxContractError("sandbox_terminal_result_invalid")
    exit_code = payload["exit_code"]
    refs = payload["artifact_refs"]
    streams = (payload["stdout_ref"], payload["stderr_ref"])
    if (
        payload["request_id"] != request_id
        or payload["teardown_ref"] != evidence_ref
        or type(payload["success"]) is not bool
        or type(payload["timed_out"]) is not bool
        or (exit_code is not None and (type(exit_code) is not int))
        or not isinstance(refs, list)
        or any(not isinstance(item, str) or not item.startswith("artifact:") for item in refs)
        or any(
            item is not None
            and (not isinstance(item, str) or not item.startswith("artifact:"))
            for item in streams
        )
        or (
            payload["error_code"] is not None
            and not isinstance(payload["error_code"], str)
        )
    ):
        raise SandboxContractError("sandbox_terminal_result_invalid")
    return SandboxResult(
        request_id=request_id,
        success=payload["success"],
        exit_code=exit_code,
        stdout_ref=payload["stdout_ref"],
        stderr_ref=payload["stderr_ref"],
        artifact_refs=tuple(refs),
        teardown_ref=evidence_ref,
        timed_out=payload["timed_out"],
        error_code=payload["error_code"],
    )


def _normalize_json_text(value: str) -> str:
    return _canonical_json(json.loads(value)).decode("utf-8")


def _digest(value: str) -> str:
    return f"sha256:{hashlib.sha256(value.encode('utf-8')).hexdigest()}"
