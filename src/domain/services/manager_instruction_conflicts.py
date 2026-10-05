"""Action-scoped instruction HOLD assessment, without execution authority (PLAN68 K08-B).

The caller supplies current canonical work/policy and freshly resolved human
authorities. Historical request actors do not grant access. Persistence must
revalidate and CAS these inputs before recording a conflict or applying a change.
No role ranking, conflict resolution, private text, or tool execution belongs here.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal
from uuid import UUID

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_next_action import NextActionSubjectKind, _authorization_digest
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
    _digest,
    _integer,
    _uuid,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_responsibilities import ManagerRepositoryActor
from src.domain.services.delegation_policy import CompiledDelegationPolicy
from src.domain.services.manager_authority import (
    AuthorityPath,
    ManagerField,
    require_write_authority,
)


@dataclass(frozen=True, slots=True)
class InstructionTarget:
    scope: ManagerWorkScope
    subject_kind: NextActionSubjectKind
    subject_id: str
    version: int
    stop_epoch: int
    policy: ResponsibilityPolicyBinding
    compiled_authorization_digest: str

    def __post_init__(self) -> None:
        if not isinstance(self.scope, ManagerWorkScope) or self.scope.store_id is None:
            raise InvalidValue("instruction target requires a canonical store work scope")
        if self.subject_kind is not NextActionSubjectKind.CASE:
            raise InvalidValue("instruction target requires the canonical Case field writer")
        _uuid(self.subject_id, "instruction subject")
        _integer(self.version, "instruction target version")
        _integer(self.stop_epoch, "instruction stop epoch", 0)
        if not isinstance(self.policy, ResponsibilityPolicyBinding):
            raise InvalidValue("instruction target requires a canonical policy binding")
        _authorization_digest(self.compiled_authorization_digest)


@dataclass(frozen=True, slots=True)
class InstructionAction:
    field: ManagerField
    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.field, ManagerField):
            raise InvalidValue("instruction action requires a canonical field")
        if not isinstance(self.name, str) or not re.fullmatch(r"[a-z][a-z0-9_.:]{0,95}", self.name):
            raise InvalidValue("instruction action requires a bounded machine code")


@dataclass(frozen=True, slots=True)
class CurrentInstructionAuthority:
    """Current resolver output; constructing this DTO is not membership verification."""

    actor: ManagerRepositoryActor
    access: ConversationAccess

    def __post_init__(self) -> None:
        if not isinstance(self.actor, ManagerRepositoryActor) or not isinstance(
            self.access, ConversationAccess
        ):
            raise InvalidValue("instruction authority requires typed current identity")
        if (
            self.actor.principal_kind != "human"
            or self.actor.principal_id != self.access.actor_id
            or self.actor.tenant_id != self.access.tenant_id
        ):
            raise PermissionDenied("instruction authority identity does not match")
        if not self.actor.authorization_ref.startswith("membership:"):
            raise InvalidValue("instruction authority requires a canonical membership reference")
        _uuid(self.actor.authorization_ref.removeprefix("membership:"), "instruction membership")


def _validate_request(
    request_id: str,
    request_version: int,
    target: InstructionTarget,
    action: InstructionAction,
    actor: ManagerRepositoryActor,
) -> None:
    _uuid(request_id, "instruction request")
    _integer(request_version, "instruction request version")
    if not isinstance(target, InstructionTarget) or not isinstance(action, InstructionAction):
        raise InvalidValue("instruction request requires typed target and action")
    if not isinstance(actor, ManagerRepositoryActor):
        raise InvalidValue("instruction request requires its historical authority reference")


@dataclass(frozen=True, slots=True)
class InstructionRequest:
    """Reviewed desired value, with its independent source reference.

    value_hash binds canonical desired action parameters, excluding actor and
    source metadata. A whole intent preview hash cannot substitute for it:
    different requesters can legitimately ask for the same desired value.
    """

    request_id: str
    request_version: int
    source: Literal["intent", "command"]
    target: InstructionTarget
    action: InstructionAction
    value_hash: str
    actor: ManagerRepositoryActor
    writer: AuthorityPath

    def __post_init__(self) -> None:
        _validate_request(
            self.request_id, self.request_version, self.target, self.action, self.actor
        )
        if not isinstance(self.source, str) or self.source not in {"intent", "command"}:
            raise InvalidValue("instruction source requires a reviewed intent or human command")
        _digest(self.value_hash, "instruction reviewed desired value hash")
        if not isinstance(self.writer, AuthorityPath):
            raise InvalidValue("instruction writer requires a canonical authority path")

    @property
    def reference(self) -> str:
        return f"{self.source}:{UUID(self.request_id)}:v{self.request_version}"


class StaffConstraintKind(StrEnum):
    UNAVAILABLE = "unavailable"
    OBJECTION = "objection"


@dataclass(frozen=True, slots=True)
class StaffConstraint:
    """Self-reported operational constraint; contains no private reason or override.

    The producer must verify the responding staff member's current assignment
    and response scope before supplying this DTO. Store membership alone is not
    permission to report on another employee's work.
    """

    request_id: str
    request_version: int
    target: InstructionTarget
    action: InstructionAction
    actor: ManagerRepositoryActor
    kind: StaffConstraintKind

    def __post_init__(self) -> None:
        _validate_request(
            self.request_id, self.request_version, self.target, self.action, self.actor
        )
        if not isinstance(self.kind, StaffConstraintKind):
            raise InvalidValue("staff constraint requires a typed operational state")

    @property
    def reference(self) -> str:
        return f"staff-constraint:{UUID(self.request_id)}:v{self.request_version}"


class InstructionHoldReason(StrEnum):
    INCOMPATIBLE_REQUESTS = "incompatible_requests"
    STAFF_CONSTRAINT = "staff_constraint"


@dataclass(frozen=True, slots=True)
class InstructionHold:
    action: InstructionAction
    request_refs: tuple[str, ...]
    constraint_refs: tuple[str, ...]
    constraint_states: tuple[tuple[str, StaffConstraintKind], ...]
    authority_bindings: tuple[tuple[str, str], ...]
    reasons: tuple[InstructionHoldReason, ...]

    @property
    def authority_refs(self) -> tuple[str, ...]:
        return tuple(sorted({authority for _, authority in self.authority_bindings}))


@dataclass(frozen=True, slots=True)
class InstructionConflictAssessment:
    """No lifecycle change or execution grant. READ/COMPUTE gates remain independent."""

    target: InstructionTarget
    request_refs: tuple[str, ...]
    holds: tuple[InstructionHold, ...]

    def holds_effect(self, action: InstructionAction) -> bool:
        return any(hold.action == action for hold in self.holds)


def _require_current_authority(
    actor: ManagerRepositoryActor,
    target: InstructionTarget,
    current_authorities: Mapping[str, CurrentInstructionAuthority],
) -> ConversationAccess:
    actor.require_scope(target.scope)
    current = current_authorities.get(actor.principal_id)
    if (
        not isinstance(current, CurrentInstructionAuthority)
        or current.actor.principal_id != actor.principal_id
        or current.actor.tenant_id != actor.tenant_id
        or actor.principal_kind != "human"
        or current.actor.authorization_ref != actor.authorization_ref
        or current.actor.revocation_epoch != actor.revocation_epoch
    ):
        raise PermissionDenied("instruction current authority is unavailable or changed")
    if target.scope.store_id not in current.access.authorized_store_ids:
        raise PermissionDenied("instruction current store scope is unavailable")
    return current.access


def _require_current_target(target: InstructionTarget, current: InstructionTarget) -> None:
    if target.scope.tenant_id != current.scope.tenant_id:
        raise CrossTenantAccess("instruction target and current tenant differ")
    if target.policy != current.policy or (
        target.compiled_authorization_digest != current.compiled_authorization_digest
    ):
        raise ManagerContractConflict("instruction policy no longer matches current work")
    if target != current:
        raise ManagerContractConflict("instruction target version or stop barrier changed")


def _unique_requests[T: (InstructionRequest, StaffConstraint)](
    values: tuple[T, ...],
) -> tuple[T, ...]:
    unique: dict[str, T] = {}
    for value in values:
        previous = unique.get(value.reference)
        if previous is not None and previous != value:
            raise ManagerContractConflict("instruction request reference was rebound")
        unique[value.reference] = value
    return tuple(unique[key] for key in sorted(unique))


def assess_instruction_conflicts(
    *,
    current_target: InstructionTarget,
    current_policy: CompiledDelegationPolicy,
    requests: tuple[InstructionRequest, ...],
    current_authorities: Mapping[str, CurrentInstructionAuthority],
    staff_constraints: tuple[StaffConstraint, ...] = (),
) -> InstructionConflictAssessment:
    """Assess compatible reviewed requests; never choose an automatic winner.

    Current policy denial rejects an override before comparison. A conflict only
    blocks its exact action; evidence reading and alternative preparation stay
    behind their existing authorization, privacy, tool and budget gates.
    """

    if not isinstance(current_target, InstructionTarget) or not isinstance(
        current_policy, CompiledDelegationPolicy
    ):
        raise InvalidValue("instruction assessment requires typed current work and policy")
    if (
        not isinstance(requests, tuple)
        or not isinstance(staff_constraints, tuple)
        or len(requests) + len(staff_constraints) > 100
        or any(not isinstance(value, InstructionRequest) for value in requests)
        or any(not isinstance(value, StaffConstraint) for value in staff_constraints)
        or not isinstance(current_authorities, Mapping)
    ):
        raise InvalidValue("instruction assessment requires bounded immutable request tuples")
    if current_policy.tenant_id != current_target.scope.tenant_id:
        raise CrossTenantAccess("instruction policy tenant differs from current work")
    binding = ResponsibilityPolicyBinding(
        current_policy.delegation_policy_ref,
        current_policy.delegation_policy_version,
        current_policy.delegation_policy_hash,
    )
    if (
        current_policy.store_id != current_target.scope.store_id
        or binding != current_target.policy
        or current_policy.compiled_authorization_digest
        != current_target.compiled_authorization_digest
    ):
        raise ManagerContractConflict("instruction policy differs from current work")

    requests = _unique_requests(requests)
    staff_constraints = _unique_requests(staff_constraints)
    groups: dict[InstructionAction, list[InstructionRequest]] = {}
    constraints: dict[InstructionAction, list[StaffConstraint]] = {}
    for request in requests:
        _require_current_target(request.target, current_target)
        access = _require_current_authority(request.actor, current_target, current_authorities)
        if access.role not in {"owner", "hq_admin", "store_manager"}:
            raise PermissionDenied("instruction current role cannot issue an operational change")
        require_write_authority(request.action.field, request.writer)
        if request.action.name in current_policy.forbidden_actions:
            raise PermissionDenied("instruction current policy forbids this action")
        groups.setdefault(request.action, []).append(request)
    for constraint in staff_constraints:
        _require_current_target(constraint.target, current_target)
        access = _require_current_authority(constraint.actor, current_target, current_authorities)
        if access.role != "staff":
            raise PermissionDenied("operational staff constraints require the current staff role")
        constraints.setdefault(constraint.action, []).append(constraint)

    holds = []
    for action in sorted(groups.keys() | constraints.keys(), key=lambda key: (key.field, key.name)):
        action_requests = groups.get(action, [])
        action_constraints = constraints.get(action, [])
        reasons = []
        if len({request.value_hash for request in action_requests}) > 1:
            reasons.append(InstructionHoldReason.INCOMPATIBLE_REQUESTS)
        if action_constraints:
            reasons.append(InstructionHoldReason.STAFF_CONSTRAINT)
        if reasons:
            all_requests: tuple[InstructionRequest | StaffConstraint, ...] = (
                *action_requests,
                *action_constraints,
            )
            holds.append(
                InstructionHold(
                    action=action,
                    request_refs=tuple(request.reference for request in action_requests),
                    constraint_refs=tuple(
                        constraint.reference for constraint in action_constraints
                    ),
                    constraint_states=tuple(
                        (constraint.reference, constraint.kind) for constraint in action_constraints
                    ),
                    authority_bindings=tuple(
                        (value.reference, value.actor.authorization_ref) for value in all_requests
                    ),
                    reasons=tuple(reasons),
                )
            )
    return InstructionConflictAssessment(
        target=current_target,
        request_refs=tuple(request.reference for request in requests),
        holds=tuple(holds),
    )
