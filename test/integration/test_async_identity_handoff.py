import pytest
from src.domain.services.async_handoff import (
    VersionUnavailable,
    build_review_job,
    build_side_effect_job,
    freeze_replay_versions,
)

from test.builders import make_identity, make_policy_snapshot_ref

pytestmark = [pytest.mark.integration]


def test_outbox_job_carries_runtime_identity_and_policy_versions():
    """Workers must not dispatch with global/service-role-only identity."""
    identity = make_identity(
        tenant_id="tenant-a",
        actor_id="owner-1",
        run_id="run-1",
        graph_version="graph-v1",
        prompt_version="prompt-v1",
        agent_version="agent-v1",
        policy_version="policy-v1",
        tool_registry_version="tools-v1",
    )
    policy_ref = make_policy_snapshot_ref(
        tenant_id="tenant-a",
        snapshot_hash="policy-h1",
        policy_version="policy-v1",
        tool_registry_version="tools-v1",
    )

    job = build_side_effect_job(
        job_id="job-1",
        identity=identity,
        policy_snapshot_ref=policy_ref,
        proposer_actor_id=identity.actor_id,
        approver_actor_id="owner-2",
        tool_call_id="tool-1",
        approval_request_id="approval-1",
        action_risk_tier="R3",
        idempotency_key="tenant-a:approval-1",
        payload_ref="payload:1",
        target="notify:in-app",
    )

    assert job.identity == identity
    assert job.policy_snapshot_ref == policy_ref
    assert job.policy_version == policy_ref.policy_version
    assert job.identity.tenant_id == policy_ref.tenant_id

    with pytest.raises(VersionUnavailable, match="tenant_id"):
        build_side_effect_job(
            job_id="job-bad",
            identity=identity,
            policy_snapshot_ref=make_policy_snapshot_ref(tenant_id="tenant-b"),
            proposer_actor_id=identity.actor_id,
            approver_actor_id=None,
            tool_call_id="tool-bad",
            approval_request_id=None,
            action_risk_tier="R3",
            idempotency_key="bad",
            payload_ref="payload:bad",
            target="notify:in-app",
        )


def test_review_job_cannot_reopen_parent_run():
    """Async review/eval failures must not mutate terminal parent run state."""
    parent_identity = make_identity(tenant_id="tenant-a", run_id="parent-run")
    policy_ref = make_policy_snapshot_ref(tenant_id="tenant-a")

    review = build_review_job(
        parent_identity=parent_identity,
        review_run_id="review-run",
        policy_snapshot_ref=policy_ref,
        eval_dataset_ref="dataset:grant-matching",
        trace_refs=("trace:parent",),
    )

    assert review.parent_run_id == parent_identity.run_id
    assert review.review_run_id == "review-run"
    assert review.identity.run_id == "review-run"
    assert review.identity.thread_id == parent_identity.thread_id
    assert review.policy_snapshot_ref == policy_ref

    with pytest.raises(VersionUnavailable, match="model_policy_version"):
        build_review_job(
            parent_identity=parent_identity,
            review_run_id="review-bad",
            policy_snapshot_ref=make_policy_snapshot_ref(
                tenant_id="tenant-a", model_policy_version="different"
            ),
            eval_dataset_ref="dataset:grant-matching",
            trace_refs=(),
        )

    with pytest.raises(ValueError, match="review_run_id must differ"):
        build_review_job(
            parent_identity=parent_identity,
            review_run_id=parent_identity.run_id,
            policy_snapshot_ref=policy_ref,
            eval_dataset_ref="dataset:grant-matching",
            trace_refs=(),
        )


def test_resume_replays_with_original_versions():
    """Resume/retry must use graph/prompt/model/tool/OKF/ruleset versions pinned at run creation."""
    identity = make_identity(
        graph_version="graph-v1",
        prompt_version="prompt-v1",
        agent_version="agent-v1",
        model_policy_version="model-policy-v1",
        tool_registry_version="tools-v1",
        okf_commit_sha="okf-sha-1",
        ruleset_version="rules-v1",
        policy_version="policy-v1",
    )
    policy_ref = make_policy_snapshot_ref(
        policy_version="policy-v1",
        tool_registry_version="tools-v1",
        model_policy_version="model-policy-v1",
    )

    frozen = freeze_replay_versions(identity, policy_ref)

    assert frozen == {
        "graph_version": "graph-v1",
        "executable_digest": identity.executable_digest,
        "prompt_version": "prompt-v1",
        "agent_version": "agent-v1",
        "tool_registry_version": "tools-v1",
        "model_policy_version": "model-policy-v1",
        "okf_commit_sha": "okf-sha-1",
        "ruleset_version": "rules-v1",
        "policy_version": "policy-v1",
        "policy_snapshot_hash": policy_ref.snapshot_hash,
        "delegation_policy_ref": policy_ref.delegation_policy_ref,
        "delegation_policy_version": str(policy_ref.delegation_policy_version),
        "delegation_policy_hash": policy_ref.delegation_policy_hash,
        "compiled_authorization_digest": policy_ref.compiled_authorization_digest,
        "revocation_epoch": str(policy_ref.revocation_epoch),
    }

    with pytest.raises(VersionUnavailable) as exc:
        freeze_replay_versions(
            identity,
            policy_ref,
            available_versions={"okf_commit_sha": {"other-sha"}},
        )
    assert exc.value.failure_class == "version_unavailable"

    with pytest.raises(VersionUnavailable, match="graph_version"):
        freeze_replay_versions(
            make_identity(graph_version=""),
            make_policy_snapshot_ref(),
        )

    with pytest.raises(VersionUnavailable, match="policy_version"):
        freeze_replay_versions(
            identity,
            make_policy_snapshot_ref(policy_version="different-policy"),
        )
