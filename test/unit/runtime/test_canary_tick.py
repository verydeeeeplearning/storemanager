from dataclasses import dataclass

import pytest
from src.infrastructure.runtime.canary_tick import reconcile_runtime_canaries


@dataclass(frozen=True)
class _Result:
    tenant_id: str
    proposal_id: str
    capability: str = "mon03"
    candidate_version: str = "candidate-v2"
    evidence_ref: str = "canary-evidence:1"
    action: str = "hold"
    rollout_percent: int = 5


class _Reconciler:
    def reconcile_tenant(self, tenant_id: str):
        if tenant_id == "broken":
            raise RuntimeError("db unavailable")
        return (_Result(tenant_id, f"proposal:{tenant_id}"),)


def test_reconciliation_is_tenant_isolated_and_explicit() -> None:
    results, errors = reconcile_runtime_canaries(["tenant-a", "broken", "tenant-b"], _Reconciler())

    assert [item["tenant_id"] for item in results] == ["tenant-a", "tenant-b"]
    assert errors == ["broken"]


def test_cross_tenant_reconciler_output_is_rejected() -> None:
    class Bad:
        def reconcile_tenant(self, tenant_id: str):
            return (_Result("other", "proposal:bad"),)

    with pytest.raises(RuntimeError, match="cross-tenant"):
        reconcile_runtime_canaries(["tenant-a"], Bad())
