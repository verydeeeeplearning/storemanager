"""Async handoff/version freeze rules - pure domain helpers (PLAN_27 Task 6)."""

from __future__ import annotations

from collections.abc import Mapping, Set
from dataclasses import replace
from typing import Literal

from src.domain.errors import DomainError
from src.domain.interfaces.ports import (
    PolicySnapshot,
    PolicySnapshotRef,
    ReviewJob,
    RuntimeIdentity,
    SideEffectJob,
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


def to_policy_snapshot_ref(policy: PolicySnapshot) -> PolicySnapshotRef:
    """무거운 스냅샷 → 경계를 건너는 **가벼운 핀**.

    ⚠️ 같은 16필드 투사가 `src/` 안에 이미 **다섯 벌** 사설 함수로 있다
    (`sandbox/tool_executor._policy_ref` 등). 여섯 번째를 만드는 대신 여기 하나를 둔다 —
    필드가 늘 때 한 벌만 고치면 나머지가 조용히 낡는다([[sync-list-cannot-count-itself]]).
    기존 다섯 벌의 통합은 이 함수를 만든 변경의 몫이 아니다(각각 다른 소비자가 있다).
    """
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


def build_side_effect_job(
    *,
    job_id: str,
    identity: RuntimeIdentity,
    policy_snapshot_ref: PolicySnapshotRef,
    proposer_actor_id: str,
    approver_actor_id: str | None,
    tool_call_id: str,
    approval_request_id: str | None,
    action_risk_tier: str,
    idempotency_key: str,
    payload_ref: str,
    target: str,
    compensation_ref: str | None = None,
) -> SideEffectJob:
    """Create an outbox job carrying original runtime identity and frozen policy ref."""
    freeze_replay_versions(identity, policy_snapshot_ref)
    return SideEffectJob(
        job_id=job_id,
        identity=identity,
        proposer_actor_id=proposer_actor_id,
        approver_actor_id=approver_actor_id,
        tool_call_id=tool_call_id,
        approval_request_id=approval_request_id,
        action_risk_tier=action_risk_tier,
        policy_version=policy_snapshot_ref.policy_version,
        policy_snapshot_ref=policy_snapshot_ref,
        idempotency_key=idempotency_key,
        payload_ref=payload_ref,
        target=target,
        compensation_ref=compensation_ref,
    )


def build_review_job(
    *,
    parent_identity: RuntimeIdentity,
    review_run_id: str,
    policy_snapshot_ref: PolicySnapshotRef,
    eval_dataset_ref: str,
    trace_refs: tuple[str, ...],
    status: Literal["pending", "running", "completed", "failed"] = "pending",
) -> ReviewJob:
    """Create a child review run; reviews never reuse the terminal parent run id."""
    freeze_replay_versions(parent_identity, policy_snapshot_ref)
    if review_run_id == parent_identity.run_id:
        raise ValueError("review_run_id must differ from parent run_id")
    return ReviewJob(
        review_run_id=review_run_id,
        parent_run_id=parent_identity.run_id,
        identity=replace(parent_identity, run_id=review_run_id),
        eval_dataset_ref=eval_dataset_ref,
        trace_refs=trace_refs,
        policy_version=policy_snapshot_ref.policy_version,
        policy_snapshot_ref=policy_snapshot_ref,
        status=status,
    )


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
