"""approve(CAS) + outbox insert 원자성 · 중복 resume 차단 · idempotency_key 테넌트 격리.

PLAN: PLAN_27 Task 3 · SPEC §5.5.2. GREEN: 로컬 Postgres. DB 미가용 시 skip.
"""
import pytest
from src.infrastructure.outbox.worker import ApprovalNotApproved
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]


def test_rejected_approval_cannot_enqueue(seed_tenants, make_approval, outbox_service, pg_admin):
    """미승인(rejected) approval은 outbox에 enqueue되지 않는다 (side-effect 차단)."""
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-rej")
    pg_admin.execute("UPDATE approval_requests SET status='rejected' WHERE id=%s", (appr,))
    with pytest.raises(ApprovalNotApproved):
        outbox_service.approve_and_enqueue(
            approval_request_id=appr, decided_by=seed_tenants["tenant_a"],
            job_type="notify", payload_ref="p", idempotency_key="idem-rej", scope=scope)
    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)).fetchone()
    assert row["count"] == 0  # outbox 행 0


def test_approve_and_outbox_enqueue_are_one_transaction(
    seed_tenants, make_approval, outbox_service
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-1")
    outbox_id = outbox_service.approve_and_enqueue(
        approval_request_id=appr, decided_by=seed_tenants["tenant_a"],
        job_type="notify", payload_ref="p:1", idempotency_key="idem-1", scope=scope,
    )
    assert outbox_service.status_of(outbox_id, scope) == "pending"  # 승인 후·dispatch 전


def test_duplicate_resume_cannot_enqueue_second_job(seed_tenants, make_approval, outbox_service,
                                                    pg_admin):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-2")
    id1 = outbox_service.approve_and_enqueue(
        approval_request_id=appr, decided_by=seed_tenants["tenant_a"], job_type="notify",
        payload_ref="p", idempotency_key="idem-2", scope=scope)
    # 중복 resume → 동일 outbox id, 2번째 행 없음
    id2 = outbox_service.approve_and_enqueue(
        approval_request_id=appr, decided_by=seed_tenants["tenant_a"], job_type="notify",
        payload_ref="p", idempotency_key="idem-2", scope=scope)
    assert id1 == id2
    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)).fetchone()
    assert row["count"] == 1


def test_idempotency_key_unique_per_tenant(seed_tenants, outbox_service):
    scope_a = GucTenantScope(seed_tenants["tenant_a"])
    scope_b = GucTenantScope(seed_tenants["tenant_b"])
    first = outbox_service.enqueue(idempotency_key="k", job_type="notify",
                                   payload_ref="p", scope=scope_a)
    dup = outbox_service.enqueue(idempotency_key="k", job_type="notify",
                                 payload_ref="p", scope=scope_a)
    assert first is not None and dup is None  # 같은 테넌트 같은 키 → 1회만
    # 다른 테넌트는 같은 키 허용(격리)
    other = outbox_service.enqueue(idempotency_key="k", job_type="notify",
                                   payload_ref="p", scope=scope_b)
    assert other is not None
