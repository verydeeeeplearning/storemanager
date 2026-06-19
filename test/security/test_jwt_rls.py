import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_01 Phase 2 C5 direct path disabled; PLAN_08 future JWT direct path"),
]


def test_phase1_direct_postgrest_jwt_path_is_disabled_fail_closed():
    """Phase 1 tenant-owned table access must reject direct JWT/PostgREST paths."""
    raise NotImplementedError("Phase 1 direct tenant table path must be disabled/fail-closed")


def test_missing_tenant_context_fails_closed():
    """No GUC and no JWT tenant claim must return no tenant rows."""
    raise NotImplementedError("RLS must fail closed without tenant scope")


def test_plan08_future_backend_guc_and_jwt_direct_path_select_same_tenant_only():
    """PLAN_08 only: when direct path is enabled, GUC and JWT must resolve the same tenant semantics."""
    raise NotImplementedError("PLAN_08 must validate canonical GUC/JWT tenant helper before direct path opens")
