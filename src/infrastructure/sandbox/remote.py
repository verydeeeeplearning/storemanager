"""Production remote sandbox adapter; no host shell or filesystem backend exists here."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
from psycopg import Connection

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
_MAX_ARGV_ITEMS = 256
_MAX_ARG_BYTES = 64 * 1024
_MAX_REFS = 256
_MAX_CONTROL_RESPONSE_BYTES = 256 * 1024


class SandboxContractError(ValueError):
    """The caller or remote service violated the isolation contract."""


class SandboxAuditStore(Protocol):
    def begin(self, request: SandboxRequest, policy: PolicySnapshot) -> str: ...

    def finish(
        self,
        execution_id: str,
        *,
        tenant_id: str,
        status: str,
        workspace_digest: str | None,
        output_refs: tuple[str, ...],
        error_code: str | None,
        teardown_attempted: bool,
        teardown_succeeded: bool,
        remote_teardown_ref: str | None,
    ) -> str: ...


@dataclass(frozen=True)
class PostgresSandboxAuditStore:
    """RLS-scoped durable lifecycle evidence for every remote workspace."""

    connect: ConnFactory

    def begin(self, request: SandboxRequest, policy: PolicySnapshot) -> str:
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
        )
        scope = GucTenantScope(identity.tenant_id)
        with self.connect() as conn, conn.transaction():
            scope.apply(conn)
            conn.execute(
                "INSERT INTO sandbox_executions("
                "execution_id,tenant_id,run_id,request_id,policy_snapshot_hash,"
                "tool_registry_version,image_ref,authorization_digest,network_allowlist,"
                "credential_ref_hashes,limits,evidence_ref) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s) "
                "ON CONFLICT (tenant_id,run_id,request_id) DO NOTHING",
                values,
            )
            row = conn.execute(
                "SELECT execution_id::text,policy_snapshot_hash,tool_registry_version,image_ref,"
                "authorization_digest,network_allowlist::text,credential_ref_hashes::text,"
                "limits::text,evidence_ref FROM sandbox_executions "
                "WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
                (identity.tenant_id, identity.run_id, request.request_id),
            ).fetchone()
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
            )
            actual = (*row[:5], *(_normalize_json_text(str(item)) for item in row[5:8]), row[8])
            if actual != expected:
                raise SandboxContractError("sandbox request id collided with different authority")
        return execution_id

    def finish(
        self,
        execution_id: str,
        *,
        tenant_id: str,
        status: str,
        workspace_digest: str | None,
        output_refs: tuple[str, ...],
        error_code: str | None,
        teardown_attempted: bool,
        teardown_succeeded: bool,
        remote_teardown_ref: str | None,
    ) -> str:
        if status not in {"succeeded", "failed", "timed_out"}:
            raise SandboxContractError("sandbox terminal audit status is invalid")
        if any(
            not isinstance(item, str) or not item.startswith("artifact:") or len(item) > 2048
            for item in output_refs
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
        refs_json = _canonical_json(list(output_refs)).decode("utf-8")
        scope = GucTenantScope(tenant_id)
        with self.connect() as conn, conn.transaction():
            scope.apply(conn)
            row = conn.execute(
                "UPDATE sandbox_executions SET status=%s,workspace_digest=%s,"
                "output_refs=%s::jsonb,error_code=%s,teardown_attempted=%s,"
                "teardown_succeeded=%s,remote_teardown_ref=%s,completed_at=now() "
                "WHERE tenant_id=%s AND execution_id=%s AND status='running' "
                "RETURNING evidence_ref",
                (
                    status,
                    workspace_digest,
                    refs_json,
                    error_code,
                    teardown_attempted,
                    teardown_succeeded,
                    remote_teardown_ref,
                    tenant_id,
                    execution_id,
                ),
            ).fetchone()
            if row is None:
                existing = conn.execute(
                    "SELECT evidence_ref,status,workspace_digest,output_refs::text,error_code,"
                    "teardown_attempted,teardown_succeeded,remote_teardown_ref "
                    "FROM sandbox_executions WHERE tenant_id=%s AND execution_id=%s",
                    (tenant_id, execution_id),
                ).fetchone()
                expected = (
                    status,
                    workspace_digest,
                    _normalize_json_text(refs_json),
                    error_code,
                    teardown_attempted,
                    teardown_succeeded,
                    remote_teardown_ref,
                )
                if existing is None or (
                    existing[1],
                    existing[2],
                    _normalize_json_text(str(existing[3])),
                    existing[4],
                    existing[5],
                    existing[6],
                    existing[7],
                ) != expected:
                    raise SandboxContractError("sandbox terminal audit is missing or conflicting")
                return str(existing[0])
            return str(row[0])


@dataclass
class RemoteSandboxAdapter:
    """HTTP control-plane adapter for digest-pinned, ephemeral remote containers."""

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

    def execute(
        self,
        request: SandboxRequest,
        policy: PolicySnapshot,
        scope: TenantScope,
    ) -> SandboxResult:
        self._validate_request(request, policy, scope)
        execution_id = self.audit_store.begin(request, policy)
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
        headers: dict[str, str] = {}
        try:
            headers = self._headers(identity.tenant_id)
            create_attempted = True
            created = self._post(
                "/v1/workspaces",
                self._create_payload(request, policy),
                headers,
                timeout_ms=min(request.limits.timeout_ms, 30_000),
            )
            workspace_id = self._workspace(created, request)
            workspace_digest = _digest(workspace_id)
            executed = self._post(
                f"/v1/workspaces/{workspace_id}/execute",
                {
                    "api_version": self.api_version,
                    "tenant_id": identity.tenant_id,
                    "run_id": identity.run_id,
                    "request_id": request.request_id,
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
        except (TimeoutError, httpx.TimeoutException):
            timed_out = True
            error_code = "sandbox_timeout"
        except Exception as exc:
            error_code = (
                str(exc) if isinstance(exc, SandboxContractError) else "sandbox_remote_error"
            )
        finally:
            if create_attempted:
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
                except Exception:
                    teardown_succeeded = False
                    if error_code is None:
                        error_code = "sandbox_teardown_failed"
            terminal_status = (
                "timed_out" if timed_out else "succeeded" if error_code is None else "failed"
            )
            teardown_ref = self.audit_store.finish(
                execution_id,
                tenant_id=identity.tenant_id,
                status=terminal_status,
                workspace_digest=workspace_digest,
                output_refs=output_refs,
                error_code=error_code,
                teardown_attempted=teardown_attempted,
                teardown_succeeded=teardown_succeeded,
                remote_teardown_ref=remote_teardown_ref,
            )
        return SandboxResult(
            request_id=request.request_id,
            success=error_code is None and exit_code == 0 and teardown_succeeded,
            exit_code=exit_code,
            stdout_ref=stdout_ref,
            stderr_ref=stderr_ref,
            artifact_refs=output_refs,
            teardown_ref=teardown_ref,
            timed_out=timed_out,
            error_code=error_code,
        )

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
        body: Mapping[str, Any],
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> Any:
        """Read one control-plane response with a hard streaming byte ceiling."""

        url = f"{self.endpoint}{path}"
        stream = getattr(self.client, "stream", None)
        if callable(stream):
            with stream(
                method,
                url,
                json=dict(body),
                headers=dict(headers),
                timeout=timeout_seconds,
            ) as response:
                response.raise_for_status()
                encoded = self._bounded_response_bytes(response)
        else:  # deterministic injected test clients
            request = getattr(self.client, method.lower())
            response = request(
                url,
                json=dict(body),
                headers=dict(headers),
                timeout=timeout_seconds,
            )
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


def _normalize_json_text(value: str) -> str:
    return _canonical_json(json.loads(value)).decode("utf-8")


def _digest(value: str) -> str:
    return f"sha256:{hashlib.sha256(value.encode('utf-8')).hexdigest()}"
