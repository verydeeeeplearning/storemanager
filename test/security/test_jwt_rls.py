import pytest

pytestmark = [pytest.mark.security, pytest.mark.awaiting_impl]


def test_backend_guc_and_jwt_direct_path_select_same_tenant_only():
    """When direct path is enabled, GUC and JWT must resolve the same tenant isolation semantics."""
    raise NotImplementedError("RLS helper must support canonical tenant source")


def test_missing_tenant_context_fails_closed():
    """No GUC and no JWT tenant claim must return no tenant rows."""
    raise NotImplementedError("RLS must fail closed without tenant scope")
