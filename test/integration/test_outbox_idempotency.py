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


def test_outbox_claim_persists_started_call_before_dispatcher_io(
    seed_tenants, outbox_service, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    outbox_service.enqueue(
        idempotency_key="provider-k", job_type="notify", payload_ref="p", scope=scope
    )
    seen: list[tuple[str, str]] = []

    def dispatcher(payload_ref: str, idempotency_key: str) -> str:
        row = pg_admin.execute(
            "SELECT status FROM driver_calls WHERE tenant_id=%s AND idempotency_key=%s",
            (scope.tenant_id, idempotency_key),
        ).fetchone()
        assert row["status"] == "started"
        seen.append((payload_ref, idempotency_key))
        return "raw-provider"

    assert outbox_service.dispatch(scope, dispatcher) == 1
    assert seen == [("p", "provider-k")]
    row = pg_admin.execute(
        "SELECT status, raw_response_ref, normalized_ref FROM driver_calls "
        "WHERE tenant_id=%s AND idempotency_key='provider-k'",
        (scope.tenant_id,),
    ).fetchone()
    assert row["status"] == "ok"
    assert row["raw_response_ref"] == "raw-provider"
    assert row["normalized_ref"] == "norm:raw-provider"


def test_outbox_dispatcher_accepts_keyword_only_idempotency_key(seed_tenants, outbox_service):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    outbox_service.enqueue(
        idempotency_key="provider-keyword", job_type="notify", payload_ref="p", scope=scope
    )
    seen: list[tuple[str, str]] = []

    def dispatcher(payload_ref: str, *, idempotency_key: str) -> str:
        seen.append((payload_ref, idempotency_key))
        return "raw-keyword"

    assert outbox_service.dispatch(scope, dispatcher) == 1
    assert seen == [("p", "provider-keyword")]


def test_stale_worker_cannot_finalize_after_lease_reclaimed(
    seed_tenants, outbox_service, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    oid = outbox_service.enqueue(
        idempotency_key="lease-race", job_type="notify", payload_ref="p", scope=scope
    )
    assert oid is not None

    first_claim = outbox_service._claim_dispatch_jobs(
        scope, include_failed=False, worker_id="worker-a", lease_seconds=-1
    )
    second_claim = outbox_service._claim_dispatch_jobs(
        scope, include_failed=False, worker_id="worker-b", lease_seconds=300
    )

    assert [str(job["id"]) for job in first_claim] == [oid]
    assert [str(job["id"]) for job in second_claim] == [oid]
    assert outbox_service._finalize_dispatch(
        second_claim[0], scope, status="dispatched", raw_ref="raw-b"
    )
    assert not outbox_service._finalize_dispatch(
        first_claim[0], scope, status="dispatched", raw_ref="raw-a"
    )

    row = pg_admin.execute(
        "SELECT o.status AS outbox_status, d.raw_response_ref, d.normalized_ref, "
        "d.status AS driver_status FROM outbox o "
        "JOIN driver_calls d ON d.outbox_id=o.id WHERE o.id=%s",
        (oid,),
    ).fetchone()
    assert row["outbox_status"] == "dispatched"
    assert row["driver_status"] == "ok"
    assert row["raw_response_ref"] == "raw-b"
    assert row["normalized_ref"] == "norm:raw-b"
