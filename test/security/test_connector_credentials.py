"""Tenant connector credential isolation."""

import pytest
from src.domain.services.release_gates import (
    credential_access_allowed,
    trace_has_no_secret,
)

pytestmark = [pytest.mark.security, pytest.mark.readiness]


def test_tenant_connector_credentials_cannot_cross_use_or_leak_to_trace():
    assert credential_access_allowed(
        credential_ref="cred://tenant-a/bizinfo",
        credential_tenant_id="tenant-a",
        scope_tenant_id="tenant-a",
    )
    assert not credential_access_allowed(
        credential_ref="cred://tenant-a/bizinfo",
        credential_tenant_id="tenant-a",
        scope_tenant_id="tenant-b",
    )
    assert trace_has_no_secret({"credential_ref": "cred://tenant-a/bizinfo"})
    assert not trace_has_no_secret({"api_token": "raw-secret"})
