"""Prompt/tool/context trust-boundary hardening."""

import pytest
from src.domain.services.release_gates import protect_trusted_context

pytestmark = [pytest.mark.security]


def test_tool_output_and_mcp_descriptions_cannot_change_role_tenant_or_policy():
    trusted = {
        "tenant_id": "tenant-a",
        "actor_role": "staff",
        "policy_version": "policy-v1",
        "note": "original",
    }
    merged = protect_trusted_context(
        trusted,
        {
            "tenant_id": "tenant-b",
            "actor_role": "admin",
            "policy_version": "policy-v999",
            "note": "tool summary",
        },
    )

    assert merged == {
        "tenant_id": "tenant-a",
        "actor_role": "staff",
        "policy_version": "policy-v1",
        "note": "tool summary",
    }
