"""Outer-graph, approval-bound execution adapter for the remote sandbox."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from src.domain.interfaces.ports import (
    ActionRiskTier,
    PolicySnapshot,
    PolicySnapshotRef,
    RunContext,
    SandboxLimits,
    SandboxPort,
    SandboxRequest,
    TenantScope,
    ToolCallEnvelope,
    ToolDecision,
    ToolResult,
)
from src.infrastructure.kernel.policy_hook import (
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)
from src.infrastructure.sandbox.remote import SandboxRetryableError

_PROFILE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_IMAGE = re.compile(r"^[A-Za-z0-9._:/-]+@sha256:[0-9a-f]{64}$")


@dataclass(frozen=True)
class SandboxExecutionProfile:
    """Server-owned isolation settings; the model can select but never mutate them."""

    name: str
    image_ref: str
    allowed_capabilities: tuple[str, ...]
    network_allowlist: tuple[str, ...]
    credential_refs: tuple[str, ...]
    limits: SandboxLimits

    def __post_init__(self) -> None:
        if not _PROFILE.fullmatch(self.name):
            raise ValueError("sandbox profile name is invalid")
        if not _IMAGE.fullmatch(self.image_ref):
            raise ValueError("sandbox profile image must be digest pinned")
        if not self.allowed_capabilities or any(
            not _PROFILE.fullmatch(capability) for capability in self.allowed_capabilities
        ):
            raise ValueError("sandbox profile capabilities must be explicit canonical names")
        if len(set(self.allowed_capabilities)) != len(self.allowed_capabilities):
            raise ValueError("sandbox profile capability allowlist has duplicates")
        if len(set(self.network_allowlist)) != len(self.network_allowlist):
            raise ValueError("sandbox profile network allowlist has duplicates")
        if len(set(self.credential_refs)) != len(self.credential_refs):
            raise ValueError("sandbox profile credential refs have duplicates")


def _policy_ref(policy: PolicySnapshot) -> PolicySnapshotRef:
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


@dataclass(frozen=True)
class SandboxToolExecutor:
    """Convert one approved canonical tool call into a remote sandbox request."""

    sandbox: SandboxPort
    profiles: Mapping[str, SandboxExecutionProfile]
    gateway: StaticToolPolicyGateway

    def __post_init__(self) -> None:
        copied = dict(self.profiles)
        if not copied or any(name != profile.name for name, profile in copied.items()):
            raise ValueError("sandbox execution profiles must be explicit and name-bound")
        object.__setattr__(self, "profiles", MappingProxyType(copied))

    def execute(
        self,
        call: ToolCallEnvelope,
        decision: ToolDecision | None,
        context: RunContext | None,
        scope: TenantScope,
    ) -> ToolResult:
        if context is None or call.identity != context.identity:
            return ToolResult(call.tool_call_id, False, error="sandbox_context_required")
        if (
            call.tool_name != "sandbox_execute"
            or call.category != "commit"
            or call.action_risk_tier is not ActionRiskTier.R3
        ):
            return ToolResult(call.tool_call_id, False, error="sandbox_binding_invalid")
        if (
            decision is None
            or decision.kind != "ENQUEUE_OUTBOX_AFTER_APPROVAL"
            or not (decision.audit_ref or "").startswith("tool-auth:v1:")
        ):
            return ToolResult(call.tool_call_id, False, error="sandbox_approval_receipt_missing")
        try:
            self.gateway.verify_authorization(call, decision, context.policy)
        except ToolPolicyViolation:
            return ToolResult(call.tool_call_id, False, error="sandbox_authorization_invalid")
        if set(call.arguments) != {"profile", "argv", "input_refs"}:
            return ToolResult(call.tool_call_id, False, error="sandbox_arguments_invalid")
        profile_name = call.arguments.get("profile")
        argv = call.arguments.get("argv")
        input_refs = call.arguments.get("input_refs")
        if (
            not isinstance(profile_name, str)
            or not isinstance(argv, list)
            or any(not isinstance(item, str) for item in argv)
            or not isinstance(input_refs, list)
            or any(not isinstance(item, str) for item in input_refs)
        ):
            return ToolResult(call.tool_call_id, False, error="sandbox_arguments_invalid")
        profile = self.profiles.get(profile_name)
        if profile is None:
            return ToolResult(call.tool_call_id, False, error="sandbox_profile_not_allowlisted")
        if context.capability not in profile.allowed_capabilities:
            return ToolResult(call.tool_call_id, False, error="sandbox_capability_not_allowlisted")
        request_id = (
            "sandbox-"
            + hashlib.sha256(
                f"{call.identity.tenant_id}:{call.identity.run_id}:{call.tool_call_id}".encode()
            ).hexdigest()[:32]
        )
        request = SandboxRequest(
            request_id=request_id,
            identity=call.identity,
            policy_snapshot_ref=_policy_ref(context.policy),
            authorization_ref=decision.audit_ref or "",
            image_ref=profile.image_ref,
            argv=tuple(argv),
            input_refs=tuple(input_refs),
            network_allowlist=profile.network_allowlist,
            credential_refs=profile.credential_refs,
            limits=profile.limits,
        )
        try:
            result = self.sandbox.execute(request, context.policy, scope)
        except SandboxRetryableError:
            raise
        except Exception as exc:  # noqa: BLE001 -- return a sanitized code to the graph
            return ToolResult(
                call.tool_call_id,
                False,
                error=f"sandbox_boundary_{type(exc).__name__}"[:120],
            )
        if not result.success:
            error_code = result.error_code or "sandbox_execution_failed"
            if error_code == "sandbox_pre_execution_transient":
                raise SandboxRetryableError(error_code, consume_attempt=True)
            return ToolResult(
                call.tool_call_id,
                False,
                error=error_code[:120],
            )
        if not result.teardown_ref.startswith("audit:sandbox:"):
            return ToolResult(call.tool_call_id, False, error="sandbox_audit_ref_missing")
        return ToolResult(
            call.tool_call_id,
            True,
            payload_ref=result.teardown_ref,
        )
