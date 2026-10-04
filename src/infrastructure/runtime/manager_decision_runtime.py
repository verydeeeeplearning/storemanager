"""Resolve planning pins from an actual frozen run, manifest and executable registry.

This is a deployment-binding reader. It neither executes tools nor makes a
tenant policy snapshot current; the decision repository must load and fence
current subject/source/policy state separately, and dispatch still uses the gateway.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256

from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import CrossTenantAccess, PermissionDenied
from src.domain.interfaces.ports import (
    ActionRiskTier,
    PolicySnapshot,
    RuntimeIdentity,
    ToolRegistryPort,
)
from src.domain.services.capability_catalog import risk_tier_exceeds
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    require_artifact_capability,
)
from src.infrastructure.runtime.manager_instructions import (
    require_private_plan_pins,
    require_private_reassess_pins,
)

# An R2/domain label alone is not proof of a pure computation. These names are
# reviewed deterministic computations; proposals/writes are not added implicitly.
_PURE_COMPUTATIONS = frozenset(
    {"schedule_validate", "manager_margin_compute", "manager_schedule_compute"}
)


@dataclass(frozen=True, slots=True)
class ManagerDecisionRuntimeBinding:
    runtime_artifact_ref: str
    executable_digest: str
    model_ref: str
    prompt_ref: str
    toolset_digest: str
    allowed_tool_names: frozenset[str]


class ManagerDecisionRuntimeResolver:
    def __init__(self, artifacts: RuntimeArtifactResolver, registry: ToolRegistryPort) -> None:
        self._artifacts, self._registry = artifacts, registry

    def resolve(
        self,
        identity: RuntimeIdentity,
        policy: PolicySnapshot,
        *,
        capability: str,
    ) -> ManagerDecisionRuntimeBinding:
        if policy.tenant_id != identity.tenant_id:
            raise CrossTenantAccess("decision runtime policy belongs to another tenant")
        definition = require_artifact_capability(capability)
        if capability == "mgr01":
            # PLAN68 K08-A: a reassessment run produces Case decisions through its own profile.
            if identity.authority_context.get("manager_stage") == "reassess":
                require_private_reassess_pins(identity, policy)
            else:
                require_private_plan_pins(identity, policy)
        artifact = self._artifacts.require(capability, identity)
        if (policy.policy_version, policy.tool_registry_version, policy.model_policy_version) != (
            identity.policy_version,
            identity.tool_registry_version,
            identity.model_policy_version,
        ):
            raise ManagerContractConflict("decision runtime policy pins differ from the frozen run")
        if identity.model_name not in policy.allowed_models:
            raise PermissionDenied("decision runtime model is outside the frozen policy")

        tools: list[dict[str, object]] = []
        for name, risk in sorted(policy.allowed_tools.items()):
            spec = self._registry.resolve(name, capability)
            if (
                spec is None
                or name not in definition.tool_names
                or risk != spec.action_risk_tier.value
            ):
                raise ManagerContractConflict(
                    "decision policy refers to an unavailable/rebound tool"
                )
            pure = spec.category in {"read", "context"} or (
                spec.category == "domain" and name in _PURE_COMPUTATIONS
            )
            if (
                not pure
                or risk_tier_exceeds(spec.action_risk_tier, ActionRiskTier.R2)
                or name in policy.forbidden_actions
            ):
                continue
            tools.append(
                {
                    "name": spec.name,
                    "category": spec.category,
                    "risk": spec.action_risk_tier.value,
                    "args_schema_ref": spec.args_schema_ref,
                    "input_schema_hash": spec.input_schema_hash,
                    "sanitizer_policy_ref": spec.sanitizer_policy_ref,
                    "allowed_capabilities": list(spec.allowed_capabilities),
                }
            )
        # Include the actual complete artifact digest, not just the coarse tool
        # registry label. Code/prompt/model/schema changes fence an old decision.
        encoded = json.dumps(
            {"artifact_digest": artifact.digest, "tools": tools},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return ManagerDecisionRuntimeBinding(
            runtime_artifact_ref=artifact.artifact_ref,
            executable_digest=artifact.executable_digest,
            model_ref=f"model:{artifact.model_name}",
            prompt_ref=f"prompt:{artifact.prompt_version}",
            toolset_digest=sha256(encoded).hexdigest(),
            allowed_tool_names=frozenset(str(item["name"]) for item in tools),
        )
