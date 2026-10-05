"""Closed human Case REASSIGN proposals; metadata is not an execution grant.

Current membership, store, lifecycle and policy are resolved atomically by the
adapter. There is deliberately no public coordinator or resolution producer.
Original Case approval references are provenance, not newly approved scope.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from typing import Protocol
from uuid import UUID

from src.domain.errors import InvalidValue, ManagerContractConflict
from src.domain.interfaces.ports.manager_responsibilities import ManagerRepositoryActor
from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity
from src.domain.services.delegation_policy import CompiledDelegationPolicy
from src.domain.services.manager_authority import AuthorityPath, ManagerField
from src.domain.services.manager_instruction_conflicts import (
    CurrentInstructionAuthority,
    InstructionAction,
    InstructionConflictAssessment,
    InstructionRequest,
    InstructionTarget,
    assess_instruction_conflicts,
)
from src.domain.value_objects.manager import CaseOwnerKind

REASSIGN_ACTION = InstructionAction(ManagerField.ASSIGNEE, "reassign_case")
_ASSIGNEE_ROLES = frozenset(
    {CaseOwnerKind.OWNER, CaseOwnerKind.HQ_ADMIN, CaseOwnerKind.STORE_MANAGER}
)


def _uuid(value: str, name: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue(f"{name} requires a canonical UUID") from exc


def _bounded(value: str, name: str, minimum: int = 1, maximum: int = 512) -> None:
    if (
        not isinstance(value, str)
        or not minimum <= len(value.strip()) <= maximum
        or any(ord(c) < 32 for c in value)
    ):
        raise InvalidValue(f"{name} requires bounded nonempty text")


@dataclass(frozen=True, slots=True)
class CaseReassignCommand:
    case_id: str
    expected_case_version: int
    expected_head_version: int
    assignee_ref: str
    idempotency_key: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "case_id", _uuid(self.case_id, "Case"))
        object.__setattr__(self, "assignee_ref", _uuid(self.assignee_ref, "assignee"))
        for name, lower in (("expected_case_version", 1), ("expected_head_version", 0)):
            if type(getattr(self, name)) is not int or getattr(self, name) < lower:
                raise InvalidValue(f"{name} is outside the canonical version range")
        _bounded(self.idempotency_key, "idempotency key", 8, 200)


def reassignment_value_hash(owner_kind: CaseOwnerKind, owner_ref: str) -> str:
    if not isinstance(owner_kind, CaseOwnerKind) or owner_kind not in _ASSIGNEE_ROLES:
        raise InvalidValue("reassignment requires the existing manager assignee catalog")
    body = {
        "action": "reassign_case",
        "owner_kind": owner_kind.value,
        "owner_ref": _uuid(owner_ref, "assignee"),
    }
    return sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class CaseReassignRequest:
    request_id: str
    target: InstructionTarget
    actor: ManagerRepositoryActor
    owner_kind: CaseOwnerKind
    owner_ref: str
    goal_ref: str
    canonical_refs: tuple[str, ...]
    approval_refs: tuple[str, ...]
    source_hash: str
    created_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "request_id", _uuid(self.request_id, "request"))
        object.__setattr__(self, "owner_ref", _uuid(self.owner_ref, "assignee"))
        reassignment_value_hash(self.owner_kind, self.owner_ref)
        if (
            not isinstance(self.target, InstructionTarget)
            or not isinstance(self.actor, ManagerRepositoryActor)
            or self.actor.principal_kind != "human"
        ):
            raise InvalidValue("reassignment requires the canonical human Case command producer")
        self.actor.require_scope(self.target.scope)
        _bounded(self.goal_ref, "original goal")
        for refs in (self.canonical_refs, self.approval_refs):
            if not isinstance(refs, tuple) or len(refs) > 100:
                raise InvalidValue("original provenance must be a bounded immutable tuple")
            for ref in refs:
                _bounded(ref, "original provenance")
        if (
            not isinstance(self.source_hash, str)
            or len(self.source_hash) != 64
            or any(c not in "0123456789abcdef" for c in self.source_hash)
        ):
            raise InvalidValue("canonical command source hash required")
        for value in (self.created_at, self.expires_at):
            if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
                raise InvalidValue("reassignment retention timestamps must be timezone aware")
        if self.expires_at <= self.created_at:
            raise InvalidValue("reassignment retention must end after creation")

    @property
    def value_hash(self) -> str:
        return reassignment_value_hash(self.owner_kind, self.owner_ref)

    @property
    def reference(self) -> str:
        return self.instruction.reference

    @property
    def instruction(self) -> InstructionRequest:
        return InstructionRequest(
            self.request_id,
            1,
            "command",
            self.target,
            REASSIGN_ACTION,
            self.value_hash,
            self.actor,
            AuthorityPath.MANAGER_CASE_CAS,
        )


class ReassignHeadState(StrEnum):
    COMPATIBLE = "compatible"
    HOLD = "hold"
    APPLIED = "applied"


@dataclass(frozen=True, slots=True)
class ReassignHead:
    target: InstructionTarget
    revision: int
    state: ReassignHeadState
    requests: tuple[CaseReassignRequest, ...]

    def __post_init__(self) -> None:
        if (
            type(self.revision) is not int
            or self.revision < 1
            or not isinstance(self.state, ReassignHeadState)
            or not isinstance(self.requests, tuple)
            or not 1 <= len(self.requests) <= 100
        ):
            raise InvalidValue("bounded immutable reassignment head required")
        if any(
            not isinstance(r, CaseReassignRequest) or r.target != self.target for r in self.requests
        ) or len({r.request_id for r in self.requests}) != len(self.requests):
            raise ManagerContractConflict("reassignment head target or request identity differs")


def assess_reassign_requests(
    target: InstructionTarget,
    policy: CompiledDelegationPolicy,
    requests: tuple[CaseReassignRequest, ...],
    authorities: Mapping[str, CurrentInstructionAuthority],
) -> InstructionConflictAssessment:
    return assess_instruction_conflicts(
        current_target=target,
        current_policy=policy,
        requests=tuple(r.instruction for r in requests),
        current_authorities=authorities,
    )


def require_reassign_apply(
    head: ReassignHead, current_target: InstructionTarget, value_hash: str, now: datetime
) -> None:
    if (
        head.target != current_target
        or head.state is not ReassignHeadState.COMPATIBLE
        or any(r.expires_at <= now for r in head.requests)
        or {r.value_hash for r in head.requests} != {value_hash}
    ):
        raise ManagerContractConflict(
            "reassignment is held, stale, expired or differs from original requests"
        )


class ManagerInstructionConflictPort(Protocol):
    def record(self, identity: AuthoringIdentity, command: CaseReassignCommand) -> ReassignHead: ...

    def head(self, identity: AuthoringIdentity, case_id: str) -> ReassignHead | None: ...


__all__ = [
    "CaseReassignCommand",
    "CaseReassignRequest",
    "ManagerInstructionConflictPort",
    "REASSIGN_ACTION",
    "ReassignHead",
    "ReassignHeadState",
    "assess_reassign_requests",
    "reassignment_value_hash",
    "require_reassign_apply",
]
