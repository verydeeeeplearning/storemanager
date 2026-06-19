"""동일 idempotency_key는 1회만 enqueue → 1회 dispatch; 승인/dispatch 전 side-effect 0.

PLAN: PLAN_01 Phase 6 · 진단 S2. GREEN: 로컬 Postgres. DB 미가용 시 skip.
"""
import pytest
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]


def test_outbox_idempotent_single_dispatch(seed_tenants, outbox_service):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    calls: list[str] = []

    def dispatcher(payload_ref: str) -> str:
        calls.append(payload_ref)
        return f"raw:{payload_ref}"

    # 같은 키 2회 enqueue → outbox 1행
    outbox_service.enqueue(idempotency_key="k", job_type="notify", payload_ref="p", scope=scope)
    outbox_service.enqueue(idempotency_key="k", job_type="notify", payload_ref="p", scope=scope)
    # enqueue만으로는 외부호출 0 (interrupt 전 side-effect 0)
    assert calls == []
    # dispatch → 정확히 1회
    dispatched = outbox_service.dispatch(scope, dispatcher)
    assert dispatched == 1
    assert calls == ["p"]
    # 재dispatch → 이미 dispatched라 추가 호출 0
    assert outbox_service.dispatch(scope, dispatcher) == 0
    assert calls == ["p"]
