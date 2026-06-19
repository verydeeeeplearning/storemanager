"""실패 job 재시도(retryable/permanent 구분) + raw/normalized 분리 저장.

PLAN: PLAN_01 Phase 6. GREEN: 로컬 Postgres. DB 미가용 시 skip.
"""
import pytest
from src.infrastructure.outbox.worker import (
    PermanentDispatchError,
    RetryableDispatchError,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]


def test_retryable_failure_then_success(seed_tenants, outbox_service, pg_admin):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    oid = outbox_service.enqueue(idempotency_key="r1", job_type="notify",
                                 payload_ref="p", scope=scope)
    assert oid is not None

    def failing(_: str) -> str:
        raise RetryableDispatchError("transient")

    # 1차 dispatch 실패 → status='failed'(재시도 가능)
    assert outbox_service.dispatch(scope, failing) == 0
    assert outbox_service.status_of(oid, scope) == "failed"

    # include_failed로 재시도, 이번엔 성공 → dispatched + driver_calls raw/normalized 분리
    def ok(payload_ref: str) -> str:
        return f"raw:{payload_ref}"

    assert outbox_service.dispatch(scope, ok, include_failed=True) == 1
    assert outbox_service.status_of(oid, scope) == "dispatched"
    row = pg_admin.execute(
        "SELECT raw_response_ref, normalized_ref FROM driver_calls WHERE outbox_id=%s",
        (oid,)).fetchone()
    assert row["raw_response_ref"] == "raw:p" and row["normalized_ref"] == "norm:raw:p"


def test_permanent_failure_goes_dead_letter(seed_tenants, outbox_service):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    oid = outbox_service.enqueue(idempotency_key="r2", job_type="notify",
                                 payload_ref="p", scope=scope)
    assert oid is not None

    def permanent(_: str) -> str:
        raise PermanentDispatchError("invalid")

    assert outbox_service.dispatch(scope, permanent) == 0
    assert outbox_service.status_of(oid, scope) == "dead_letter"
    # dead_letter는 재시도 대상 아님
    assert outbox_service.dispatch(scope, permanent, include_failed=True) == 0
