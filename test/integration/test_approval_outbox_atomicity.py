import pytest
from src.domain.entities.core import Actor
from src.infrastructure.outbox.worker import ApprovalNotApproved
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = [pytest.mark.integration]


def _actor(tenant_id: str, role: str = "tenant") -> Actor:
    return Actor(id=tenant_id, role=role, tenant_id=tenant_id)


def test_rejected_approval_cannot_enqueue(seed_tenants, make_approval, outbox_service, pg_admin):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-rej")
    pg_admin.execute("UPDATE approval_requests SET status='rejected' WHERE id=%s", (appr,))

    with pytest.raises(ApprovalNotApproved):
        outbox_service.approve_and_enqueue(
            approval_request_id=appr,
            approver=_actor(seed_tenants["tenant_a"]),
            job_type="notify",
            payload_ref="p",
            idempotency_key="idem-rej",
            scope=scope,
        )

    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)
    ).fetchone()
    assert row["count"] == 0


def test_approve_and_outbox_enqueue_are_one_transaction(
    seed_tenants, make_approval, outbox_service
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-1")

    outbox_id = outbox_service.approve_and_enqueue(
        approval_request_id=appr,
        approver=_actor(seed_tenants["tenant_a"]),
        job_type="notify",
        payload_ref="p:1",
        idempotency_key="idem-1",
        scope=scope,
    )

    assert outbox_service.status_of(outbox_id, scope) == "pending"


def test_wrong_role_cannot_approve_and_enqueue(
    seed_tenants, make_approval, outbox_service, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-role")

    with pytest.raises(ApprovalNotApproved):
        outbox_service.approve_and_enqueue(
            approval_request_id=appr,
            approver=_actor(seed_tenants["tenant_a"], role="staff"),
            job_type="notify",
            payload_ref="p",
            idempotency_key="idem-role",
            scope=scope,
        )

    approval = pg_admin.execute(
        "SELECT status, decided_by FROM approval_requests WHERE id=%s", (appr,)
    ).fetchone()
    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)
    ).fetchone()
    assert approval["status"] == "pending"
    assert approval["decided_by"] is None
    assert row["count"] == 0


def test_wrong_tenant_cannot_approve_and_enqueue(
    seed_tenants, make_approval, outbox_service, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-tenant")

    with pytest.raises(ApprovalNotApproved):
        outbox_service.approve_and_enqueue(
            approval_request_id=appr,
            approver=_actor(seed_tenants["tenant_b"]),
            job_type="notify",
            payload_ref="p",
            idempotency_key="idem-tenant",
            scope=scope,
        )

    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)
    ).fetchone()
    assert row["count"] == 0


def test_duplicate_resume_cannot_enqueue_second_job(
    seed_tenants, make_approval, outbox_service, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    approver = _actor(seed_tenants["tenant_a"])
    appr = make_approval(seed_tenants["tenant_a"], idem="idem-2")

    id1 = outbox_service.approve_and_enqueue(
        approval_request_id=appr,
        approver=approver,
        job_type="notify",
        payload_ref="p",
        idempotency_key="idem-2",
        scope=scope,
    )
    id2 = outbox_service.approve_and_enqueue(
        approval_request_id=appr,
        approver=approver,
        job_type="notify",
        payload_ref="p",
        idempotency_key="idem-2",
        scope=scope,
    )

    assert id1 == id2
    row = pg_admin.execute(
        "SELECT count(*) FROM outbox WHERE approval_request_id=%s", (appr,)
    ).fetchone()
    assert row["count"] == 1


def test_idempotency_key_unique_per_tenant(seed_tenants, outbox_service):
    scope_a = GucTenantScope(seed_tenants["tenant_a"])
    scope_b = GucTenantScope(seed_tenants["tenant_b"])

    first = outbox_service.enqueue(
        idempotency_key="k", job_type="notify", payload_ref="p", scope=scope_a
    )
    dup = outbox_service.enqueue(
        idempotency_key="k", job_type="notify", payload_ref="p", scope=scope_a
    )
    other = outbox_service.enqueue(
        idempotency_key="k", job_type="notify", payload_ref="p", scope=scope_b
    )

    assert first is not None and dup is None
    assert other is not None
