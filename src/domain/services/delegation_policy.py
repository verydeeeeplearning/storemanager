"""Deterministic, deny-wins compilation of user-facing delegation policy."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from src.domain.errors import InvalidValue
from src.domain.value_objects.identifiers import StoreId, TenantId

_FEATURE_RE = re.compile(r"F(?:0[1-9]|10)\Z")
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


class DelegationScope(StrEnum):
    TENANT = "TENANT"
    STORE = "STORE"
    FEATURE = "FEATURE"
    STORE_FEATURE = "STORE_FEATURE"


@dataclass(frozen=True)
class DelegationPolicyVersion:
    policy_id: str
    tenant_id: str
    scope_kind: DelegationScope
    store_id: str | None
    feature_id: str | None
    version: int
    goal: str
    thresholds: Mapping[str, int]
    digest_schedule: tuple[str, ...]
    escalation_chain: tuple[str, ...]
    allowed_a0_actions: tuple[str, ...]
    a1_bundle_limits: Mapping[str, int]
    forbidden_actions: tuple[str, ...]
    retention_days: int | None
    effective_from: datetime
    expires_at: datetime | None
    created_by: str
    approved_by: str | None
    supersedes_version: int | None
    canonical_json: Mapping[str, Any]
    canonical_hash: str

    def __post_init__(self) -> None:
        try:
            UUID(self.policy_id)
        except (TypeError, ValueError, AttributeError) as exc:
            raise InvalidValue("policy_id must be a UUID") from exc
        TenantId(self.tenant_id)
        if self.store_id is not None:
            StoreId(self.store_id)
        if self.feature_id is not None and not _FEATURE_RE.fullmatch(self.feature_id):
            raise InvalidValue("feature_id must be F01..F10")
        _validate_scope(self.scope_kind, self.store_id, self.feature_id)
        if self.version < 1:
            raise InvalidValue("delegation policy version must be positive")
        if self.supersedes_version is not None and not 1 <= self.supersedes_version < self.version:
            raise InvalidValue("supersedes_version must precede version")
        for value, label in ((self.goal, "goal"), (self.created_by, "created_by")):
            _text(value, label)
        if self.approved_by is not None:
            _text(self.approved_by, "approved_by")
        for values, label in (
            (self.digest_schedule, "digest_schedule"),
            (self.escalation_chain, "escalation_chain"),
            (self.allowed_a0_actions, "allowed_a0_actions"),
            (self.forbidden_actions, "forbidden_actions"),
        ):
            _unique_text(values, label)
        _nonnegative_mapping(self.thresholds, "thresholds")
        _nonnegative_mapping(self.a1_bundle_limits, "a1_bundle_limits")
        if self.retention_days is not None and self.retention_days < 1:
            raise InvalidValue("retention_days must be positive")
        _aware(self.effective_from, "effective_from")
        if self.expires_at is not None:
            _aware(self.expires_at, "expires_at")
            if self.expires_at <= self.effective_from:
                raise InvalidValue("expires_at must follow effective_from")
        if not _SHA256_RE.fullmatch(self.canonical_hash):
            raise InvalidValue("canonical_hash must be a lowercase sha256")
        expected = _canonical_policy_payload(self)
        if _canonical(self.canonical_json) != _canonical(expected):
            raise InvalidValue("canonical_json does not match delegation policy fields")
        if not hashlib.sha256(_canonical(expected)).hexdigest() == self.canonical_hash:
            raise InvalidValue("canonical_hash does not match canonical_json")

    def active_at(self, now: datetime) -> bool:
        _aware(now, "now")
        return self.effective_from <= now and (
            self.expires_at is None or now < self.expires_at
        )


@dataclass(frozen=True)
class SafetyDenyOverlay:
    forbidden_actions: tuple[str, ...]
    revocation_epoch: int

    def __post_init__(self) -> None:
        _unique_text(self.forbidden_actions, "forbidden_actions")
        if self.revocation_epoch < 0:
            raise InvalidValue("revocation_epoch cannot be negative")


@dataclass(frozen=True)
class CompiledDelegationPolicy:
    tenant_id: str
    store_id: str | None
    feature_id: str
    goal: str
    digest_schedule: tuple[str, ...]
    escalation_chain: tuple[str, ...]
    allowed_a0_actions: tuple[str, ...]
    a1_bundle_limits: Mapping[str, int]
    forbidden_actions: tuple[str, ...]
    thresholds: Mapping[str, int]
    retention_days: int | None
    policy_refs: tuple[str, ...]
    delegation_policy_ref: str
    delegation_policy_version: int
    delegation_policy_hash: str
    compiled_authorization_digest: str
    revocation_epoch: int
    compiled_diff: Mapping[str, Any]


def create_delegation_policy_version(
    *,
    policy_id: str,
    tenant_id: str,
    scope_kind: DelegationScope,
    store_id: str | None,
    feature_id: str | None,
    version: int,
    goal: str,
    thresholds: Mapping[str, int] | None,
    digest_schedule: tuple[str, ...],
    escalation_chain: tuple[str, ...],
    allowed_a0_actions: tuple[str, ...],
    a1_bundle_limits: Mapping[str, int] | None,
    forbidden_actions: tuple[str, ...],
    retention_days: int | None,
    effective_from: datetime,
    expires_at: datetime | None,
    created_by: str,
    approved_by: str | None,
    supersedes_version: int | None,
) -> DelegationPolicyVersion:
    values: dict[str, Any] = {
        "policy_id": policy_id,
        "tenant_id": tenant_id,
        "scope_kind": scope_kind,
        "store_id": store_id,
        "feature_id": feature_id,
        "version": version,
        "goal": goal,
        "thresholds": dict(thresholds or {}),
        "digest_schedule": digest_schedule,
        "escalation_chain": escalation_chain,
        "allowed_a0_actions": allowed_a0_actions,
        "a1_bundle_limits": dict(a1_bundle_limits or {}),
        "forbidden_actions": forbidden_actions,
        "retention_days": retention_days,
        "effective_from": effective_from,
        "expires_at": expires_at,
        "created_by": created_by,
        "approved_by": approved_by,
        "supersedes_version": supersedes_version,
    }
    payload = _canonical_policy_payload(values)
    return DelegationPolicyVersion(
        **values,
        canonical_json=payload,
        canonical_hash=hashlib.sha256(_canonical(payload)).hexdigest(),
    )


def compile_delegation_policy(
    *,
    tenant_id: str,
    store_id: str | None,
    feature_id: str,
    policies: Sequence[DelegationPolicyVersion],
    platform_hard_denies: frozenset[str],
    safety_overlay: SafetyDenyOverlay,
    now: datetime,
) -> CompiledDelegationPolicy:
    """Compile exact scope precedence with deny-wins and conservative defaults."""

    TenantId(tenant_id)
    if store_id is not None:
        StoreId(store_id)
    if not _FEATURE_RE.fullmatch(feature_id):
        raise InvalidValue("feature_id must be F01..F10")
    _aware(now, "now")
    if any(policy.tenant_id != tenant_id for policy in policies):
        raise InvalidValue("delegation policies cannot cross tenant scope")

    layers: list[DelegationPolicyVersion] = []
    for scope in DelegationScope:
        matches = [
            policy
            for policy in policies
            if policy.scope_kind is scope
            and policy.active_at(now)
            and _matches(policy, store_id, feature_id)
        ]
        if len(matches) > 1:
            raise InvalidValue(f"conflicting active {scope.value} delegation policies")
        layers.extend(matches)

    forbidden = set(platform_hard_denies) | set(safety_overlay.forbidden_actions)
    allowed: set[str] = set()
    thresholds: dict[str, int] = {}
    bundle_limits: dict[str, int] = {}
    retention_days: int | None = None
    goal = "Ask before acting; report only verified exceptions."
    digest_schedule: tuple[str, ...] = ()
    escalation_chain: tuple[str, ...] = ("owner",)
    refs: list[str] = []

    for policy in layers:
        refs.append(f"delegation-policy:{policy.policy_id}:v{policy.version}")
        goal = policy.goal
        if policy.digest_schedule:
            digest_schedule = policy.digest_schedule
        allowed.update(policy.allowed_a0_actions)
        forbidden.update(policy.forbidden_actions)
        _merge_min(thresholds, policy.thresholds)
        _merge_min(bundle_limits, policy.a1_bundle_limits)
        if policy.retention_days is not None:
            retention_days = (
                policy.retention_days
                if retention_days is None
                else min(retention_days, policy.retention_days)
            )
        escalation_chain = _stronger_escalation(
            escalation_chain, policy.escalation_chain
        )

    allowed.difference_update(forbidden)
    compiled_source = {
        "tenant_id": tenant_id,
        "store_id": store_id,
        "feature_id": feature_id,
        "goal": goal,
        "digest_schedule": digest_schedule,
        "escalation_chain": escalation_chain,
        "allowed_a0_actions": sorted(allowed),
        "a1_bundle_limits": bundle_limits,
        "forbidden_actions": sorted(forbidden),
        "thresholds": thresholds,
        "retention_days": retention_days,
        "policy_refs": refs,
        "revocation_epoch": safety_overlay.revocation_epoch,
    }
    conservative: dict[str, Any] = {
        "goal": "Ask before acting; report only verified exceptions.",
        "digest_schedule": (),
        "escalation_chain": ("owner",),
        "allowed_a0_actions": [],
        "a1_bundle_limits": {},
        "forbidden_actions": [],
        "thresholds": {},
        "retention_days": None,
        "policy_refs": [],
        "revocation_epoch": 0,
    }
    compiled_diff = {
        key: value
        for key, value in compiled_source.items()
        if key in conservative and value != conservative[key]
    }
    digest = hashlib.sha256(_canonical(compiled_source)).hexdigest()
    if layers:
        effective_policy = layers[-1]
        delegation_policy_ref = f"delegation-policy:{effective_policy.policy_id}"
        delegation_policy_version = effective_policy.version
        delegation_policy_hash = effective_policy.canonical_hash
    else:
        default_source = {
            "kind": "server-conservative-default",
            "tenant_id": tenant_id,
            "store_id": store_id,
            "feature_id": feature_id,
        }
        delegation_policy_ref = "delegation-policy:server-conservative-default"
        delegation_policy_version = 1
        delegation_policy_hash = hashlib.sha256(_canonical(default_source)).hexdigest()
    return CompiledDelegationPolicy(
        tenant_id=tenant_id,
        store_id=store_id,
        feature_id=feature_id,
        goal=goal,
        digest_schedule=digest_schedule,
        escalation_chain=escalation_chain,
        allowed_a0_actions=tuple(sorted(allowed)),
        a1_bundle_limits=dict(sorted(bundle_limits.items())),
        forbidden_actions=tuple(sorted(forbidden)),
        thresholds=dict(sorted(thresholds.items())),
        retention_days=retention_days,
        policy_refs=tuple(refs),
        delegation_policy_ref=delegation_policy_ref,
        delegation_policy_version=delegation_policy_version,
        delegation_policy_hash=delegation_policy_hash,
        compiled_authorization_digest=f"sha256:{digest}",
        revocation_epoch=safety_overlay.revocation_epoch,
        compiled_diff=compiled_diff,
    )


def _matches(
    policy: DelegationPolicyVersion, store_id: str | None, feature_id: str
) -> bool:
    if policy.scope_kind is DelegationScope.TENANT:
        return True
    if policy.scope_kind is DelegationScope.STORE:
        return policy.store_id == store_id
    if policy.scope_kind is DelegationScope.FEATURE:
        return policy.feature_id == feature_id
    return policy.store_id == store_id and policy.feature_id == feature_id


def _validate_scope(
    scope: DelegationScope, store_id: str | None, feature_id: str | None
) -> None:
    expected = {
        DelegationScope.TENANT: (False, False),
        DelegationScope.STORE: (True, False),
        DelegationScope.FEATURE: (False, True),
        DelegationScope.STORE_FEATURE: (True, True),
    }[scope]
    if (store_id is not None, feature_id is not None) != expected:
        raise InvalidValue("delegation policy scope fields do not match scope_kind")


def _canonical_policy_payload(
    source: DelegationPolicyVersion | Mapping[str, Any],
) -> dict[str, Any]:
    def value(name: str) -> Any:
        return source[name] if isinstance(source, Mapping) else getattr(source, name)

    scope = value("scope_kind")
    effective_from = value("effective_from")
    expires_at = value("expires_at")
    return {
        "policy_id": value("policy_id"),
        "tenant_id": value("tenant_id"),
        "scope_kind": scope.value if isinstance(scope, DelegationScope) else scope,
        "store_id": value("store_id"),
        "feature_id": value("feature_id"),
        "version": value("version"),
        "goal": value("goal"),
        "thresholds": dict(value("thresholds")),
        "digest_schedule": list(value("digest_schedule")),
        "escalation_chain": list(value("escalation_chain")),
        "allowed_a0_actions": list(value("allowed_a0_actions")),
        "a1_bundle_limits": dict(value("a1_bundle_limits")),
        "forbidden_actions": list(value("forbidden_actions")),
        "retention_days": value("retention_days"),
        "effective_from": effective_from.isoformat(),
        "expires_at": expires_at.isoformat() if expires_at is not None else None,
        "created_by": value("created_by"),
        "approved_by": value("approved_by"),
        "supersedes_version": value("supersedes_version"),
    }


def _merge_min(target: dict[str, int], incoming: Mapping[str, int]) -> None:
    for key, value in incoming.items():
        target[key] = min(target.get(key, value), value)


def _stronger_escalation(
    current: tuple[str, ...], candidate: tuple[str, ...]
) -> tuple[str, ...]:
    if not candidate:
        return current
    if len(candidate) == len(current) and candidate != current:
        raise InvalidValue("equally strong escalation chains conflict")
    return candidate if len(candidate) > len(current) else current


def _text(value: str, label: str) -> None:
    if not value or value != value.strip():
        raise InvalidValue(f"{label} must be non-empty canonical text")


def _unique_text(values: tuple[str, ...], label: str) -> None:
    for value in values:
        _text(value, label)
    if len(values) != len(set(values)):
        raise InvalidValue(f"{label} must be unique")


def _nonnegative_mapping(values: Mapping[str, int], label: str) -> None:
    if any(
        not isinstance(key, str)
        or not key
        or isinstance(value, bool)
        or not isinstance(value, int)
        or value < 0
        for key, value in values.items()
    ):
        raise InvalidValue(f"{label} must map names to non-negative integers")


def _aware(value: datetime, label: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{label} must be timezone-aware")


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode()


__all__ = [
    "CompiledDelegationPolicy",
    "DelegationPolicyVersion",
    "DelegationScope",
    "SafetyDenyOverlay",
    "compile_delegation_policy",
    "create_delegation_policy_version",
]
