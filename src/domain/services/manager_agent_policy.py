"""Manager internal authority is store-bound; external effects keep human approval."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ExternalEffect, RuntimeIdentity, ToolSpec


@dataclass(frozen=True, slots=True)
class ManagerInternalAuthority:
    delegation_policy_ref: str
    delegation_policy_version: int
    delegation_policy_hash: str
    compiled_authorization_digest: str
    revocation_epoch: int
    allowed_a0_actions: tuple[str, ...]
    forbidden_actions: tuple[str, ...] = ()


def compile_manager_internal_authority(
    identity: RuntimeIdentity, specs: Sequence[ToolSpec]
) -> ManagerInternalAuthority:
    acting_for = identity.authority_context.get("acting_for_actor_id")
    role = identity.authority_context.get("acting_for_role")
    if (
        identity.auth_type != "platform_service_account"
        or identity.actor_role != "platform_service_account"
        or not identity.store_id
        or not isinstance(acting_for, str)
        or not acting_for
        or identity.caller_actor_id != acting_for
        or role not in {"owner", "hq_admin", "store_manager"}
    ):
        raise InvalidValue("manager internal authority requires a service-owned acting_for store")
    if any(spec.external_effect is not ExternalEffect.NONE for spec in specs):
        raise InvalidValue("manager internal authority cannot grant external effects")
    source = {
        "tenant_id": identity.tenant_id,
        "store_id": identity.store_id,
        "acting_for_actor_id": acting_for,
        "acting_for_role": role,
        "tools": sorted(
            (spec.name, spec.input_schema_hash, spec.action_risk_tier.value) for spec in specs
        ),
    }
    digest = hashlib.sha256(
        json.dumps(source, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return ManagerInternalAuthority(
        "manager-internal-v1",
        1,
        digest,
        f"sha256:{digest}",
        0,
        tuple(sorted(spec.name for spec in specs)),
    )
