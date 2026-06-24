"""Cross-tenant isolation surfaces beyond database rows."""

import pytest
from src.domain.services.release_gates import (
    all_isolation_surfaces_scoped,
    tenant_scoped_key,
)

pytestmark = [pytest.mark.security, pytest.mark.readiness]


def test_storage_okf_search_cache_queue_trace_eval_budget_are_tenant_scoped():
    keys = {
        surface: tenant_scoped_key(surface, "tenant-a", "run-1")
        for surface in ("storage", "okf_search", "cache", "queue", "trace", "eval", "budget")
    }

    assert all_isolation_surfaces_scoped(keys, "tenant-a")
    keys["trace"] = tenant_scoped_key("trace", "tenant-b", "run-1")
    assert not all_isolation_surfaces_scoped(keys, "tenant-a")
