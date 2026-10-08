"""Async handoff/version freeze rules - pure domain helpers (PLAN_27 Task 6)."""

from __future__ import annotations

from collections.abc import Mapping, Set

from src.domain.errors import DomainError
from src.domain.interfaces.ports import (
    PolicySnapshotRef,
    RuntimeIdentity,
)

_REPLAY_VERSION_FIELDS = (
    "graph_version",
    "executable_digest",
    "prompt_version",
    "agent_version",
    "tool_registry_version",
    "model_policy_version",
    "okf_commit_sha",
    "ruleset_version",
    "policy_version",
)


class VersionUnavailable(DomainError, ValueError):
    """Fail-closed replay error with PLAN_27 failure_class vocabulary.

    DomainError 계층에 속해 `except DomainError` rollup이 포착한다(감사 domain-4). ValueError도
    이중상속해 기존 `except ValueError`/pytest.raises 하위호환을 유지한다.
    """

    failure_class = "version_unavailable"


def freeze_replay_versions(
    identity: RuntimeIdentity,
    policy_snapshot_ref: PolicySnapshotRef,
    *,
    available_versions: Mapping[str, Set[str]] | None = None,
) -> dict[str, str]:
    """Return the run-creation version pins used for resume/retry/replay."""
    frozen = {field: str(getattr(identity, field)) for field in _REPLAY_VERSION_FIELDS}
    frozen["policy_snapshot_hash"] = policy_snapshot_ref.snapshot_hash
    frozen.update(
        delegation_policy_ref=policy_snapshot_ref.delegation_policy_ref,
        delegation_policy_version=str(policy_snapshot_ref.delegation_policy_version),
        delegation_policy_hash=policy_snapshot_ref.delegation_policy_hash,
        compiled_authorization_digest=policy_snapshot_ref.compiled_authorization_digest,
        revocation_epoch=str(policy_snapshot_ref.revocation_epoch),
    )
    missing = [field for field, value in frozen.items() if not value]
    if missing:
        raise VersionUnavailable(f"missing replay version: {', '.join(missing)}")
    if identity.tenant_id != policy_snapshot_ref.tenant_id:
        raise VersionUnavailable("tenant_id does not match frozen policy snapshot")
    for field in ("policy_version", "tool_registry_version", "model_policy_version"):
        if frozen[field] != getattr(policy_snapshot_ref, field):
            raise VersionUnavailable(f"{field} does not match frozen policy snapshot")
    if available_versions:
        for field, allowed in available_versions.items():
            value = frozen[field]
            if value not in allowed:
                raise VersionUnavailable(f"{field}={value!r} is unavailable for replay")
    return frozen
