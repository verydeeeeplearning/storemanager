"""The canonical factory must freeze the same delegation reviewed in the draft."""

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.runtime.manager_instructions import require_manager_preview_policy
from test.builders import make_policy


def binding(policy):
    return {
        "manager_draft_policy_ref": policy.delegation_policy_ref,
        "manager_draft_policy_version": policy.delegation_policy_version,
        "manager_draft_policy_hash": policy.delegation_policy_hash,
        "manager_draft_authorization_digest": policy.compiled_authorization_digest,
    }


def test_matching_preview_policy_is_accepted():
    policy = make_policy()
    assert require_manager_preview_policy(binding(policy), policy) is None


@pytest.mark.security
@pytest.mark.parametrize(
    "field",
    [
        "manager_draft_policy_ref",
        "manager_draft_policy_version",
        "manager_draft_policy_hash",
        "manager_draft_authorization_digest",
    ],
)
@pytest.mark.parametrize("changed", [False, True])
def test_changed_or_missing_preview_policy_is_rejected(field, changed):
    policy = make_policy()
    metadata = binding(policy)
    if changed:
        metadata[field] = 999 if field.endswith("version") else "different"
    else:
        metadata.pop(field)
    with pytest.raises(InvalidValue, match="preview policy changed"):
        require_manager_preview_policy(metadata, policy)
