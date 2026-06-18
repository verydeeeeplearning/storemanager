import pytest

pytestmark = [pytest.mark.integration, pytest.mark.awaiting_impl]


def test_outbox_job_carries_runtime_identity_and_policy_versions():
    """Workers must not dispatch with global/service-role-only identity."""
    raise NotImplementedError("SideEffectJob must include RuntimeIdentity and PolicySnapshot refs")


def test_review_job_cannot_reopen_parent_run():
    """Async review/eval failures must not mutate terminal parent run state."""
    raise NotImplementedError("ReviewJob must be separate child run")


def test_resume_replays_with_original_versions():
    """Resume/retry must use graph/prompt/model/tool/OKF/ruleset versions pinned at run creation."""
    raise NotImplementedError("Runtime replay must pin all version refs")
