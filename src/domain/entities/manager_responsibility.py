"""Persistent responsibility contracts; Case and policy remain the authority (PLAN_68 K01)."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from src.domain.errors import (
    CrossTenantAccess,
    IllegalTransition,
    InvalidValue,
    ManagerContractConflict,
)


def _text(value: str, label: str) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise InvalidValue(f"{label} must be bounded nonempty text")
    if any(ord(char) < 32 for char in value):
        raise InvalidValue(f"{label} must not contain control characters")


def _uuid(value: str, label: str) -> None:
    _text(value, label)
    try:
        UUID(value)
    except (ValueError, AttributeError) as exc:
        raise InvalidValue(f"{label} must be a UUID") from exc


def _integer(value: int, label: str, minimum: int = 1) -> None:
    if type(value) is not int or value < minimum:
        raise InvalidValue(f"{label} must be an integer >= {minimum}")


def _aware(value: datetime, label: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{label} must be timezone-aware")


def _digest(value: str, label: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise InvalidValue(f"{label} must be a lowercase sha256 digest")


def _references(values: tuple[str, ...], label: str) -> None:
    if not isinstance(values, tuple):
        raise InvalidValue(f"{label} must be an immutable tuple")
    for value in values:
        _text(value, label)
    if len(values) != len(set(values)):
        raise InvalidValue(f"{label} must be unique")


@dataclass(frozen=True, slots=True)
class ManagerWorkScope:
    tenant_id: str
    store_id: str | None = None

    def __post_init__(self) -> None:
        _uuid(self.tenant_id, "tenant_id")
        if self.store_id is not None:
            _uuid(self.store_id, "store_id")


@dataclass(frozen=True, slots=True)
class ResponsibilityPolicyBinding:
    """A reference to a reviewed policy version, never a second policy definition."""

    policy_ref: str
    version: int
    content_hash: str

    def __post_init__(self) -> None:
        _text(self.policy_ref, "policy_ref")
        _integer(self.version, "policy version")
        _digest(self.content_hash, "policy content_hash")


class ResponsibilityState(StrEnum):
    PROPOSED = "PROPOSED"
    SCHEDULED = "SCHEDULED"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    STOP_REQUESTED = "STOP_REQUESTED"
    STOPPED = "STOPPED"
    COMPLETED = "COMPLETED"


@dataclass(frozen=True, slots=True)
class ManagerResponsibility:
    responsibility_id: str
    scope: ManagerWorkScope
    objective_ref: str
    success_contract_ref: str
    observation_scope_ref: str
    policy: ResponsibilityPolicyBinding
    recurring: bool
    state: ResponsibilityState
    version: int
    stop_epoch: int
    starts_at: datetime
    ends_at: datetime | None
    created_at: datetime
    updated_at: datetime
    acceptance_ref: str | None = None
    wakeup_ref: str | None = None
    control_ref: str | None = None
    completion_ref: str | None = None

    def __post_init__(self) -> None:
        _uuid(self.responsibility_id, "responsibility_id")
        if not isinstance(self.scope, ManagerWorkScope):
            raise InvalidValue("responsibility needs a ManagerWorkScope")
        if not isinstance(self.policy, ResponsibilityPolicyBinding):
            raise InvalidValue("responsibility needs a policy binding")
        if not isinstance(self.state, ResponsibilityState):
            raise InvalidValue("state must use ResponsibilityState")
        if type(self.recurring) is not bool:
            raise InvalidValue("recurring must be boolean")
        _integer(self.version, "version")
        _integer(self.stop_epoch, "stop_epoch", 0)
        for label in ("objective_ref", "success_contract_ref", "observation_scope_ref"):
            _text(getattr(self, label), label)
        for label in ("acceptance_ref", "wakeup_ref", "control_ref", "completion_ref"):
            value = getattr(self, label)
            if value is not None:
                _text(value, label)
        for label in ("starts_at", "created_at", "updated_at"):
            _aware(getattr(self, label), label)
        if self.updated_at < self.created_at:
            raise InvalidValue("updated_at cannot precede created_at")
        if self.ends_at is not None:
            _aware(self.ends_at, "ends_at")
            if self.ends_at <= self.starts_at:
                raise InvalidValue("ends_at must follow starts_at")
        if self.state in {ResponsibilityState.ACTIVE, ResponsibilityState.SCHEDULED}:
            if self.acceptance_ref is None or self.wakeup_ref is None:
                raise InvalidValue("accepted responsibility needs acceptance and registered wakeup")
            if self.state is ResponsibilityState.SCHEDULED and (
                self.starts_at <= self.updated_at or self.ends_at is None
            ):
                raise InvalidValue("scheduled responsibility needs a future finite window")
        elif self.wakeup_ref is not None:
            raise InvalidValue("inactive responsibility cannot advertise an active wakeup")
        if self.state in {ResponsibilityState.PAUSED, ResponsibilityState.STOPPED}:
            if self.control_ref is None:
                raise InvalidValue("settled control needs a control_ref")
        if self.state is ResponsibilityState.COMPLETED:
            if self.completion_ref is None:
                raise InvalidValue("completed responsibility needs canonical completion evidence")
            if self.recurring and (self.ends_at is None or self.updated_at < self.ends_at):
                raise InvalidValue("recurring responsibility has not reached its finite end")
        elif self.completion_ref is not None:
            raise InvalidValue("incomplete responsibility cannot claim completion evidence")


_TRANSITIONS = {
    ResponsibilityState.PROPOSED: frozenset(
        {
            ResponsibilityState.SCHEDULED,
            ResponsibilityState.ACTIVE,
            ResponsibilityState.STOP_REQUESTED,
        }
    ),
    ResponsibilityState.SCHEDULED: frozenset(
        {ResponsibilityState.ACTIVE, ResponsibilityState.PAUSED, ResponsibilityState.STOP_REQUESTED}
    ),
    ResponsibilityState.ACTIVE: frozenset(
        {
            ResponsibilityState.PAUSED,
            ResponsibilityState.STOP_REQUESTED,
            ResponsibilityState.COMPLETED,
        }
    ),
    ResponsibilityState.PAUSED: frozenset(
        {
            ResponsibilityState.SCHEDULED,
            ResponsibilityState.ACTIVE,
            ResponsibilityState.STOP_REQUESTED,
        }
    ),
    ResponsibilityState.STOP_REQUESTED: frozenset({ResponsibilityState.STOPPED}),
    ResponsibilityState.STOPPED: frozenset(
        {ResponsibilityState.SCHEDULED, ResponsibilityState.ACTIVE}
    ),
    ResponsibilityState.COMPLETED: frozenset(),
}


def transition_manager_responsibility(
    *,
    responsibility: ManagerResponsibility,
    scope: ManagerWorkScope,
    expected_version: int,
    expected_stop_epoch: int,
    target: ResponsibilityState,
    at: datetime,
    policy: ResponsibilityPolicyBinding | None = None,
    acceptance_ref: str | None = None,
    wakeup_ref: str | None = None,
    control_ref: str | None = None,
    completion_ref: str | None = None,
) -> ManagerResponsibility:
    """Pure transition; callers verify referenced authority and persist with CAS + audit.

    A control receipt must come from the existing Case control coordinator; a
    completion receipt must come from the canonical business completion predicate.
    This function validates their presence, not their existence in persistence.
    """
    if responsibility.scope != scope:
        raise CrossTenantAccess("responsibility scope mismatch")
    _integer(expected_version, "expected_version")
    _integer(expected_stop_epoch, "expected_stop_epoch", 0)
    if (
        expected_version != responsibility.version
        or expected_stop_epoch != responsibility.stop_epoch
    ):
        raise ManagerContractConflict("responsibility version or stop_epoch changed")
    _aware(at, "at")
    if at < responsibility.updated_at:
        raise InvalidValue("transition time cannot move backwards")
    if (
        not isinstance(target, ResponsibilityState)
        or target not in _TRANSITIONS[responsibility.state]
    ):
        raise IllegalTransition(f"{responsibility.state} -> {target} is not allowed")

    epoch = responsibility.stop_epoch
    selected_policy = responsibility.policy
    accepting = target in {ResponsibilityState.SCHEDULED, ResponsibilityState.ACTIVE}
    if accepting:
        if policy is None or acceptance_ref is None or wakeup_ref is None:
            raise IllegalTransition("activation requires current policy, acceptance and wakeup")
        selected_policy = policy
        if target is ResponsibilityState.SCHEDULED:
            if responsibility.starts_at <= at or responsibility.ends_at is None:
                raise IllegalTransition("scheduling requires a future finite window")
        elif responsibility.starts_at > at or (
            responsibility.ends_at is not None and at >= responsibility.ends_at
        ):
            raise IllegalTransition("activation is outside the responsibility window")
        if responsibility.state is ResponsibilityState.SCHEDULED:
            if acceptance_ref != responsibility.acceptance_ref:
                raise IllegalTransition("first activation must preserve the original acceptance")
        elif responsibility.state is not ResponsibilityState.PROPOSED:
            if acceptance_ref == responsibility.acceptance_ref:
                raise IllegalTransition("resume needs a new acceptance reference")
            epoch += 1
    if target in {ResponsibilityState.PAUSED, ResponsibilityState.STOP_REQUESTED}:
        epoch += 1
    if target in {ResponsibilityState.PAUSED, ResponsibilityState.STOPPED}:
        if control_ref is None:
            raise IllegalTransition("settled control requires a control reference")
    if target is ResponsibilityState.COMPLETED:
        if completion_ref is None:
            raise IllegalTransition("completion requires canonical completion evidence")
        if responsibility.recurring and (
            responsibility.ends_at is None or at < responsibility.ends_at
        ):
            raise IllegalTransition("one recurring cycle cannot complete the responsibility")

    return replace(
        responsibility,
        state=target,
        version=responsibility.version + 1,
        stop_epoch=epoch,
        updated_at=at,
        policy=selected_policy,
        acceptance_ref=acceptance_ref if accepting else responsibility.acceptance_ref,
        wakeup_ref=wakeup_ref if accepting else None,
        control_ref=control_ref,
        completion_ref=completion_ref if target is ResponsibilityState.COMPLETED else None,
    )
