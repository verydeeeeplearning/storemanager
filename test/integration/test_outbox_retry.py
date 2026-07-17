"""실패 job 재시도(retryable/permanent 구분) + raw/normalized 분리 저장.

PLAN: PLAN_01 Phase 6. GREEN: 로컬 Postgres. DB 미가용 시 skip.
"""
from datetime import UTC, datetime, timedelta

import pytest
from src.infrastructure.outbox.worker import (
    MAX_ATTEMPTS,
    DeferredDispatchError,
    PermanentDispatchError,
    RetryableDispatchError,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.tick import run_tick

pytestmark = [pytest.mark.integration]


class _EmptyQueue:
    def claim_due(self, worker_id, scope, *, limit, exclude_run_ids=()):
        return []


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


def test_reconciliation_wait_does_not_consume_attempt_or_hot_loop(
    seed_tenants, outbox_service, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    oid = outbox_service.enqueue(
        idempotency_key="sandbox-deferred-1",
        job_type="sandbox_execute",
        payload_ref="tool-authorization:sha256:deferred",
        scope=scope,
    )
    assert oid is not None
    calls = 0
    retry_after = datetime.now(UTC) + timedelta(minutes=5)

    def waiting(_: str) -> str:
        nonlocal calls
        calls += 1
        raise DeferredDispatchError(
            "sandbox_execution_in_progress",
            retry_after=retry_after,
        )

    assert outbox_service.dispatch(scope, waiting) == 0
    row = pg_admin.execute(
        "SELECT status,attempts,next_attempt_at FROM outbox WHERE id=%s", (oid,)
    ).fetchone()
    assert row["status"] == "failed"
    assert row["attempts"] == 0
    assert row["next_attempt_at"] == retry_after

    assert outbox_service.dispatch(scope, waiting, include_failed=True) == 0
    assert calls == 1

    pg_admin.execute(
        "UPDATE outbox SET next_attempt_at=statement_timestamp()-interval '1 second' "
        "WHERE id=%s",
        (oid,),
    )
    assert outbox_service.dispatch(
        scope,
        lambda payload_ref: f"raw:{payload_ref}",
        include_failed=True,
    ) == 1
    row = pg_admin.execute(
        "SELECT status,attempts,next_attempt_at FROM outbox WHERE id=%s", (oid,)
    ).fetchone()
    assert row["status"] == "dispatched"
    assert row["attempts"] == 1
    assert row["next_attempt_at"] is None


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


def test_tick_retries_failed_outbox_job_on_next_cycle(seed_tenants, outbox_service):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    oid = outbox_service.enqueue(
        idempotency_key="tick-retry-1",
        job_type="notify",
        payload_ref="p",
        scope=scope,
    )
    assert oid is not None
    calls = 0

    def flaky(payload_ref: str) -> str:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RetryableDispatchError("transient")
        return f"raw:{payload_ref}"

    kwargs = {
        "queue": _EmptyQueue(),
        "run_store": object(),
        "outbox": outbox_service,
        "driver": lambda *_: pytest.fail("empty queue must not call driver"),
        "dispatcher": flaky,
        "scope": scope,
        "worker_id": "tick-outbox-retry",
    }

    assert run_tick(**kwargs).dispatched == 0
    assert outbox_service.status_of(oid, scope) == "failed"
    assert run_tick(**kwargs).dispatched == 1
    assert outbox_service.status_of(oid, scope) == "dispatched"
    assert calls == 2


def test_tick_bounds_retryable_outbox_failures(seed_tenants, outbox_service):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    oid = outbox_service.enqueue(
        idempotency_key="tick-retry-bounded",
        job_type="notify",
        payload_ref="p",
        scope=scope,
    )
    assert oid is not None
    calls = 0

    def always_fails(_: str) -> str:
        nonlocal calls
        calls += 1
        raise RetryableDispatchError("transient")

    kwargs = {
        "queue": _EmptyQueue(),
        "run_store": object(),
        "outbox": outbox_service,
        "driver": lambda *_: pytest.fail("empty queue must not call driver"),
        "dispatcher": always_fails,
        "scope": scope,
        "worker_id": "tick-outbox-bounded",
    }

    for _ in range(MAX_ATTEMPTS):
        assert run_tick(**kwargs).dispatched == 0

    assert outbox_service.status_of(oid, scope) == "dead_letter"
    assert calls == MAX_ATTEMPTS
    assert run_tick(**kwargs).dispatched == 0
    assert calls == MAX_ATTEMPTS
